"""Réception d'une partie : ce qui est accepté, et tout ce qui est refusé."""
from __future__ import annotations

import gzip
import json
import time
import zlib
from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from analyse import releve as reader
from parties import images, package as pack
from parties.models import Device, Game, Picture, Portrait, Releve, User

from .tools import LENGTH, SiteTest, analyse_all, b64, chunk, fake_digest, jpeg, old_package, packed, png, releve, segment


class Accepted(SiteTest):
    def test_new_game_then_same_game_again(self):
        first = self.send()
        self.assertEqual(first.status_code, 201)
        game = Game.objects.get()
        self.assertEqual(first.json(), {"ok": True, "id": str(game.pk), "url": f"/#/d/{game.pk}", "created": True})
        for state in ("waiting", "done"):                          # la liste est juste avant même l'analyse
            game.refresh_from_db()
            me = game.players.get(is_me=True)
            self.assertEqual((game.releve.state, game.user, me.champion, me.role, me.kills, game.win, game.length),
                             (state, self.me, "Evelynn", "JUNGLE", 3, True, LENGTH))
            analyse_all()
        self.assertEqual(Picture.objects.count(), 3)

        again = self.send(releve(win=False, map=b64(jpeg(80, 80)), portraits={}))
        self.assertEqual((again.status_code, again.json()["created"], again.json()["id"]), (200, False, str(game.pk)))
        analyse_all()
        game.refresh_from_db()
        self.assertIs(game.win, False)
        self.assertEqual(Picture.objects.get().width, 80)          # les anciennes images sont parties
        self.assertFalse(Portrait.objects.exists())

    def test_same_uid_in_two_accounts_stays_separate(self):
        mine, theirs = self.sent(), self.sent(token=self.other_token)
        self.assertNotEqual(mine, theirs)
        self.assertEqual(Game.objects.count(), 2)

    def test_pictures_are_shared_between_games_of_one_account_only(self):
        self.sent(releve(1))
        self.sent(releve(2))
        self.assertEqual(Picture.objects.filter(user=self.me).count(), 3)
        self.sent(releve(1), self.other_token)
        self.assertEqual(Picture.objects.count(), 6)

    def test_unknown_fields_and_names_are_left_out(self):
        """Le plugin retire les pseudos ; le site n'en garderait pas non plus, faute d'un champ où les mettre."""
        data = releve(pseudo="Quelqu'un#EUW", digest={"faux": 1})
        data["players"][0].update(name="Quelqu'un#EUW", riotId="Quelqu'un#EUW", puuid="x" * 40)
        data["capture"]["me"] = "Quelqu'un#EUW"
        self.sent(data)
        game = Game.objects.get()
        for text in (game.payload_bytes().decode(), gzip.decompress(bytes(game.releve.data)).decode()):
            for word in ("uelqu'un", "puuid", "faux"):
                self.assertNotIn(word, text)

    def test_the_releve_is_kept_without_its_pictures(self):
        self.sent()
        kept = reader.read(bytes(Game.objects.get().releve.data))
        self.assertEqual(kept, reader.without_images(reader.read(packed(releve()))))

    def test_the_same_releve_again_is_not_analysed_again(self):
        self.sent()
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(analyse_all(), 0)
        self.sent(releve(champion="LeeSin"), analysed=False)
        self.assertEqual(analyse_all(), 1)

    def test_digest_is_computed_here(self):
        with mock.patch("analyse.style.why_not", return_value=None), \
                mock.patch("analyse.style.digest", side_effect=fake_digest):
            self.sent()
        self.assertEqual(Game.objects.get().digest["order"], 5_000_000_001)

    def test_a_broken_digest_does_not_lose_the_game(self):
        with mock.patch("analyse.style.why_not", side_effect=RuntimeError("secret")), \
                self.assertLogs("parties.style", "ERROR") as logs:
            self.sent()
        self.assertIsNone(Game.objects.get().digest)
        self.assertNotIn("secret", "".join(logs.output))

    def test_list_and_ping(self):
        pk = self.sent()
        self.sent(releve(2), self.other_token)
        auth = {"Authorization": "Bearer " + self.token}
        listed = self.client.get("/api/v1/games", headers=auth).json()["games"]
        self.assertEqual([(g["id"], g["uid"], g["app_version"]) for g in listed], [(pk, releve()["uid"], "0.7.0")])
        self.assertEqual(self.client.get("/api/v1/ping", headers=auth).json(),
                         {"ok": True, "site": "Jungle Diff", "user": "moi", "device": "Mac"})


class Refused(SiteTest):
    def refused(self, data=None, status=400, raw=None, **headers):
        r = self.send(data, raw=raw, **headers)
        self.assertEqual(r.status_code, status, r.content)
        self.assertIs(r.json()["ok"], False)
        self.assertTrue(r.json()["error"])
        self.assertFalse(Game.objects.exists())
        self.assertFalse(Picture.objects.exists())

    def test_token(self):
        for value in (None, "", "Bearer", "Bearer jd_court", "Basic " + self.token, "Bearer jd_" + "A" * 43,
                      "Bearer " + self.token + "x", "Bearer " + self.device.token_hash):
            self.refused(status=401, Authorization=value)
        for path in ("/api/v1/ping", "/api/v1/games"):
            self.assertEqual(self.client.get(path).status_code, 401)

    def test_revoked_token_and_closed_account(self):
        Device.objects.filter(pk=self.device.pk).update(revoked=timezone.now())
        self.refused(status=401)
        self.assertEqual(self.client.get("/api/v1/ping",
            headers={"Authorization": "Bearer " + self.token}).status_code, 401)
        self.other.is_active = False
        self.other.save()
        self.assertEqual(self.send(token=self.other_token).status_code, 401)

    def test_code_revoked_while_the_game_is_arriving(self):
        """Le corps peut finir d'arriver longtemps après le contrôle du code."""
        self.sent()
        read = pack.read
        for change in (lambda: Device.objects.filter(pk=self.device.pk).update(revoked=timezone.now()),
                       lambda: User.objects.filter(pk=self.me.pk).update(is_active=False),
                       lambda: User.objects.filter(pk=self.me.pk).update(must_change_password=True)):
            Device.objects.update(revoked=None)
            User.objects.update(is_active=True, must_change_password=False)
            for n in (1, 2):                                  # remplacer une partie, ou en ajouter une
                with mock.patch.object(pack, "read", side_effect=lambda body: (change(), read(body))[1]):
                    self.assertEqual(self.send(releve(n, win=False)).status_code, 401)
                Device.objects.update(revoked=None)
                User.objects.update(is_active=True, must_change_password=False)
        self.assertIs(Game.objects.get().win, True)

    def test_a_browser_session_does_not_open_the_upload(self):
        self.enter()
        self.refused(status=401, Authorization=None)

    def test_a_token_does_not_open_the_site(self):
        pk = self.sent()
        auth = {"Authorization": "Bearer " + self.token}
        for path in ("/api/games", "/api/style", f"/api/session/{pk}"):
            self.assertEqual(self.client.get(path, headers=auth).status_code, 401)

    def test_content_type_and_encoding(self):
        self.refused(status=415, content_type="text/plain")
        self.refused(status=415, **{"Content-Encoding": None})
        self.refused(status=415, **{"Content-Encoding": "br"})

    def test_body_too_big(self):
        self.refused(raw=b"\x1f\x8b" + b"0" * pack.MAX_BODY, status=413)

    def test_bomb_is_not_inflated(self):
        bomb = gzip.compress(b"[" + b" " * (60 * 1024 * 1024))
        self.assertLess(len(bomb), 100_000)
        with mock.patch.object(reader, "load", side_effect=AssertionError("jamais lu")):
            self.refused(raw=bomb, status=413)

    def test_broken_gzip(self):
        good = gzip.compress(json.dumps(releve()).encode())
        for raw in (b"\x1f", b"pas du gzip", good[:-20], good + b"suite", good + good, zlib.compress(b"{}")):
            self.refused(raw=raw)

    def test_hostile_json(self):
        for text in ("[1]", "null", "{", "[" * 200_000, '{"a":' * 5000 + "1" + "}" * 5000, '{"format":NaN}',
                     '{"format":' + "9" * 5000 + "}", "\ud83d"):
            self.refused(raw=gzip.compress(text.encode("utf-8", "surrogatepass")))
        self.refused(raw=gzip.compress(b"[" + b"[]," * 1_100_000 + b"1]"), status=413)

    def test_hostile_values(self):
        """Le contrôle champ par champ est éprouvé dans analyse/tests ; ici, qu'il protège bien l'envoi."""
        for value in (float("nan"), float("inf"), 1e300, 10 ** 30, "x" * 5000, "nul\0", "\ud800", [[[]]], {"a": 1}):
            for where in ("players", "tracks", "live"):
                data = releve()
                if where == "players":
                    data["players"][0]["champion_name" if isinstance(value, str) else "gold"] = value
                elif where == "tracks":
                    data["tracks"]["champions"]["Zed"]["x"][5] = value
                else:
                    data["live"]["events"][0]["t"] = value
                self.refused(data)

    def test_top_level(self):
        for change in ({"format": True}, {"format": None}, {"uid": "A" * 64}, {"uid": "a" * 63}, {"uid": 5},
                       {"uid": "a" * 64 + "\n"}, {"plugin": "<script>"}, {"created": "hier"}, {"created": -1},
                       {"created": True}, {"order": 1.5}, {"order": -1}, {"simulated": None}, {"capture": []},
                       {"capture": {"length": 0}}, {"tracks": {}}, {"players": []}, {"players": None},
                       {"players": [{"champion": "Zed", "team": "vert"}]}, {"me": {"champion": "Teemo", "source": "choice"}},
                       {"me": "Evelynn"}, {"portraits": [1]}, {"map": 5}):
            self.refused(releve(**change))

    def test_old_and_new_plugins(self):
        """403 : le vieux plugin montre alors la phrase telle quelle, et garde ses parties « à renvoyer »."""
        self.refused(old_package(), status=403)
        answer = self.send(old_package()).json()
        said = answer["error"]
        self.assertEqual(answer["code"], "plugin_old")          # la petite appli demande alors sa mise à jour
        self.assertIn("plus récente de l'appli", said)
        self.assertIn("Rien n'est perdu", said)
        self.assertLess(len(said), 200)
        self.refused(releve(format=3), status=403)
        newer = self.send(releve(format=3)).json()
        self.assertIn("mets le site à jour", newer["error"])
        self.assertNotIn("code", newer)                         # ici, ce n'est pas l'appli qui est en retard

    def test_an_old_plugin_does_not_touch_the_game_already_there(self):
        game = self.stored()
        self.assertEqual(self.send(old_package()).status_code, 403)
        kept = Game.objects.get()
        self.assertEqual((kept.pk, kept.app_version, kept.payload_bytes()), (game.pk, "0.6.0", game.payload_bytes()))

    def test_simulated_games_only_locally(self):
        with override_settings(LOCAL=False):
            self.refused(releve(simulated=True))
        with override_settings(LOCAL=True):
            self.sent(releve(simulated=True))

    def test_images(self):
        for change in ({"map": b64(png())}, {"map": "pas du base64 !"}, {"map": b64(jpeg(5000, 64))},
                       {"map": b64(b"<svg onload=alert(1)>")}, {"portraits": {"Evelynn": b64(jpeg())}},
                       {"portraits": {"Teemo": b64(png())}}, {"portraits": {"../x": b64(png())}},
                       {"portraits": {"Evelynn": b64(png(9000, 9000))}}):
            self.refused(releve(**change))
        self.refused(releve(map=b64(jpeg(body=b"0" * reader.MAX_MAP))), status=413)
        self.refused(releve(portraits={"Evelynn": b64(png(extra=chunk(b"tEXt", b"0" * reader.MAX_PORTRAIT)))}), status=413)

    def test_other_methods(self):
        auth = {"Authorization": "Bearer " + self.token}
        for method in ("put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)("/api/v1/games", headers=auth).status_code, 405)


class Limits(SiteTest):
    @override_settings(JD_UPLOADS_PER_HOUR=2)
    def test_uploads_per_device(self):
        self.assertEqual([self.send(releve(n)).status_code for n in (1, 2, 3)], [201, 201, 429])
        self.assertGreater(int(self.send().headers["Retry-After"]), 3000)
        self.assertEqual(self.send(token=self.other_token).status_code, 201)

    @override_settings(JD_MAX_GAMES=2)
    def test_number_of_games(self):
        self.sent(releve(1))
        self.sent(releve(2))
        self.assertEqual(self.send(releve(3, portraits={"Zed": b64(png(color=9))})).status_code, 413)
        self.assertEqual((Game.objects.count(), Picture.objects.count()), (2, 3))      # rien n'est resté du refus
        self.assertEqual(self.send(releve(2)).status_code, 200)                       # remplacer reste possible
        self.assertEqual(self.send(releve(3), self.other_token).status_code, 201)

    def test_space(self):
        self.sent(releve(1))
        with override_settings(JD_MAX_BYTES=self.me.usage()["bytes"] + 10):
            self.assertEqual(self.send(releve(2)).status_code, 413)
        self.assertEqual(Game.objects.count(), 1)


class Images(SimpleTestCase):
    def test_extras_are_dropped(self):
        photo = images.jpeg(jpeg(extra=segment(0xE1, b"Exif\0\0secret") + segment(0xFE, b"secret")), 2048)
        icon = images.png(png(extra=chunk(b"tEXt", b"Author\0secret")), 512)
        self.assertEqual((photo.data, icon.data), (jpeg(), png()))
        self.assertEqual((photo.mime, photo.width, photo.height, icon.mime), ("image/jpeg", 64, 64, "image/png"))

    def test_broken_images(self):
        good = png()
        for data in (good[:-5], good + b"<script>", good[:40] + b"\0" + good[41:], good[:8] + chunk(b"IEND", b""),
                     good[:8] + good[8:33] * 2 + good[33:], png(8, 8), b"", good[:8],
                     good[:8] + b"\xff\xff\xff\xffIHDR"):
            with self.assertRaises(images.BadImage):
                images.png(data, 512)
        for data in (jpeg()[:-2], jpeg(8, 64), b"\xff\xd8\xff\xd9", b"\xff\xd8\xff\xe0\xff\xff\xff\xd9",
                     b"\xff\xd8" + segment(0xDA, b"") + b"\xff\xd9", b"\xff\xd8\xff\xe0\0\0\xff\xd9",
                     jpeg(extra=segment(0xC0, b"\x08\0\x40\0\x40\1"))):
            with self.assertRaises(images.BadImage):
                images.jpeg(data, 2048)
