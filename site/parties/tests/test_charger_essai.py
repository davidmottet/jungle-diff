"""La base d'essai : réservée au mode local, mêmes contrôles qu'un envoi, et seuls ses comptes sont touchés."""
from __future__ import annotations

import gzip
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import override_settings

from parties import package as package_module
from parties.management.commands import charger_essai
from parties.models import Game, PlayerStat, User

from .tools import SiteTest, package

SECRET = "une phrase d'essai"


def line(account: str, data: dict | None) -> bytes:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return b'{"compte":"%s","partie":%s}\n' % (account.encode(), text.encode())


def seen_by(champion: str, team: str, win: bool, n: int) -> dict:
    data = package(n, champion, win)
    data["analysis"]["me"]["team"] = data["meta"]["summary"]["team"] = team
    return data


#: la même partie vue par les deux junglers, une autre pour le premier seulement, et un compte vide
FILE = [line("joueur", seen_by("Evelynn", "blue", True, 1)), line("adverse-01", seen_by("LeeSin", "red", False, 1)),
        line("joueur", seen_by("Evelynn", "blue", True, 2)), line("vide", None)]


class LoadTest(SiteTest):
    def load(self, lines=FILE, *options, password=SECRET, raw=None) -> str:
        body = gzip.compress(b"".join(lines)) if raw is None else raw
        return self.run_with(password.encode() + b"\n" + body, "-", *options)

    def run_with(self, stdin: bytes, *options) -> str:
        out = self.err = io.StringIO()
        with mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")):
            call_command("charger_essai", *options, stdout=out, stderr=out)
        return out.getvalue()

    def refused(self, message: str, *args, **kwargs) -> None:
        before = list(User.objects.order_by("pk").values()), Game.objects.count()
        with self.assertRaisesRegex(CommandError, message):
            self.load(*args, **kwargs)
        self.assertEqual((list(User.objects.order_by("pk").values()), Game.objects.count()), before)

    def games(self, name: str, password=SECRET) -> list[dict]:
        self.client.logout()
        r = self.client.post("/connexion/", {"username": name, "password": password})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        return self.client.get("/api/games").json()["games"]


class Loading(LoadTest):
    def test_accounts_open_and_see_only_their_side(self):
        said = self.load()
        self.assertNotIn(SECRET, said)
        mine = self.games("joueur")
        self.assertEqual([g["champion"] for g in mine], ["Evelynn", "Evelynn"])
        self.assertEqual({g["win"] for g in mine}, {True})
        theirs = self.games("adverse-01")
        self.assertEqual([(g["champion"], g["win"]) for g in theirs], [("LeeSin", False)])
        self.assertEqual(self.games("vide"), [])
        # la même partie, rangée une fois par compte : chacun n'ouvre que la sienne
        same = Game.objects.filter(uid=package(1)["uid"])
        self.assertEqual(same.count(), 2)
        self.games("adverse-01")
        for game in same:
            status = 200 if game.user.username == "adverse-01" else 404
            for path in ("", "/map.jpg", "/portrait/LeeSin.png"):
                self.assertEqual(self.client.get(f"/api/session/{game.pk}{path}").status_code, status)
        told = self.client.get(f"/api/session/{theirs[0]['id']}").json()
        self.assertEqual(told["analysis"]["me"]["champion"], "LeeSin")
        verdicts = {g.user.username: list(g.moments.values_list("verdict", flat=True)) for g in same}
        self.assertEqual(verdicts, {"joueur": ["good", "bad"], "adverse-01": ["bad", "good"]})
        self.assertEqual(PlayerStat.objects.filter(game__in=same, is_me=True).count(), 2)

    def test_again_without_duplicates(self):
        self.load()
        users, games = User.objects.count(), set(Game.objects.values_list("pk", flat=True))
        said = self.load(password="une autre phrase d'essai")
        self.assertEqual((User.objects.count(), set(Game.objects.values_list("pk", flat=True))), (users, games))
        self.assertIn("gardent leur mot de passe", said)
        self.assertEqual(len(self.games("joueur")), 2)

    def test_same_checks_as_an_upload(self):
        bad = package(3)
        bad["analysis"]["players"][0]["champion"] = "../../etc"
        named = package(4)
        named["analysis"]["players"][0]["name"] = "Quelqu'un#1234"
        named["analysis"]["warnings"] = ["Avec Quelqu'un#1234."]
        with mock.patch.object(package_module, "read", wraps=package_module.read) as read:
            said = self.load([line("joueur", bad), line("joueur", {"format": 1}), line("joueur", named)])
        self.assertEqual(read.call_count, 3)
        self.assertEqual(said.count("partie refusée"), 2)
        game = Game.objects.get()
        self.assertNotIn("Quelqu'un", json.dumps(game.documents(), ensure_ascii=False))

    def test_from_a_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "essai.gz")
            path.write_bytes(gzip.compress(b"".join(FILE)))
            self.run_with(SECRET.encode() + b"\n", str(path))
        self.assertEqual(Game.objects.count(), 3)
        with self.assertRaisesRegex(CommandError, "illisible"):
            self.run_with(SECRET.encode() + b"\n", "/absent")


class Refusals(LoadTest):
    def test_only_locally(self):
        self.load()
        for env in ("lan", "production"):
            with override_settings(LOCAL=False, JD_ENV=env):
                self.refused("qu'en local")
                self.refused("qu'en local", FILE, "--vider")
                with self.assertRaisesRegex(CommandError, "qu'en local"):
                    call_command("charger_essai", "--vider")

    def test_password_follows_the_normal_rules(self):
        for password in ("", "essai", "123456789012345", "x" * 2000):
            self.refused("Mot de passe", password=password)

    def test_damaged_or_foreign_files(self):
        good = gzip.compress(b"".join(FILE))
        self.refused("abîmé", raw=good[:-30])
        self.refused("abîmé", raw=b"pas du gzip")
        self.refused("vide", [])
        self.refused("Ligne 2 illisible", FILE[:1] + [b'{"format":1}\n'])
        self.refused("illisible", [line("../joueur", None)])
        with self.assertRaisesRegex(CommandError, "Donne le fichier"):
            self.run_with(b"")

    def test_size_limits(self):
        with mock.patch.object(charger_essai, "MAX_LINES", 2):
            self.refused("trop gros")
        with mock.patch.object(charger_essai, "MAX_LINE", 1000):
            self.refused("trop gros")
        with mock.patch.object(charger_essai, "MAX_TOTAL", 5000):
            self.refused("trop gros")

    def test_a_real_account_is_never_taken_over(self):
        User.objects.create_user("joueur", password=SECRET)
        self.refused("n'est pas un compte d'essai")


class Clearing(LoadTest):
    def test_only_trial_accounts_go(self):
        kept = self.sent()                                  # la partie du compte « moi », qui n'est pas d'essai
        self.load()
        self.run_with(b"", "--vider")
        self.assertEqual(set(User.objects.values_list("username", flat=True)), {"moi", "autrui"})
        self.assertEqual([str(pk) for pk in Game.objects.values_list("pk", flat=True)], [kept])

    def test_clear_then_load(self):
        self.load()
        self.load(FILE[:1], "--vider", password="une autre phrase d'essai")
        self.assertEqual(len(self.games("joueur", "une autre phrase d'essai")), 1)
        self.assertFalse(User.objects.filter(username="vide").exists())

    def test_a_damaged_file_clears_nothing(self):
        self.load()
        self.refused("abîmé", None, "--vider", raw=gzip.compress(b"".join(FILE))[:-30])
        self.assertEqual(Game.objects.count(), 3)
