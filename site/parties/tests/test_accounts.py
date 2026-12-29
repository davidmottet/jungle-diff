"""Connexion, limitation des essais, compte et appareils."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import timedelta

from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.contrib.sessions.models import Session
from django.test import Client, override_settings
from django.utils import timezone

from analyse import releve as reader
from parties import limits
from parties.models import Device, Game, Moment, Picture, PlayerStat, SecurityEvent, Throttle, User

from .tools import PASSWORD, SiteTest, releve


class Login(SiteTest):
    def attempt(self, name="moi", password="faux", client=None, address="198.51.100.1", **data):
        return (client or Client()).post("/connexion/", {"username": name, "password": password, **data},
                                         REMOTE_ADDR=address)

    def test_good_and_bad(self):
        client = Client()
        self.assertEqual(self.attempt(client=client).status_code, 400)
        r = self.attempt(password=PASSWORD, client=client)
        self.assertEqual((r.status_code, r["Location"]), (302, "/"))
        self.assertEqual(client.get("/api/games").status_code, 200)
        client.post("/deconnexion/")
        self.assertEqual(client.get("/api/games").status_code, 401)

    def test_unknown_account_looks_the_same(self):
        text = [re.sub(r'value="[^"]*"', "", self.attempt(name).content.decode()) for name in ("moi", "personne")]
        self.assertEqual(text[0], text[1])

    def test_no_open_redirect(self):
        for target in ("https://ailleurs.example/", "//ailleurs.example", "javascript:alert(1)", "/\\ailleurs.example"):
            self.assertEqual(self.attempt(password=PASSWORD, next=target)["Location"], "/")
        self.assertEqual(self.attempt(password=PASSWORD, next="/compte/")["Location"], "/compte/")

    def test_same_address_same_account(self):
        codes = [self.attempt().status_code for _ in range(9)]
        self.assertEqual(codes, [400] * 8 + [429])
        r = self.attempt(password=PASSWORD)                       # même le bon mot de passe attend
        self.assertEqual(r.status_code, 429)
        self.assertLessEqual(int(r["Retry-After"]), 900)
        self.assertEqual(self.attempt("MOI").status_code, 429)    # les majuscules ne contournent rien
        self.assertEqual(self.attempt(password=PASSWORD, address="198.51.100.2").status_code, 302)

    def test_unknown_accounts_are_limited_too(self):
        self.assertEqual([self.attempt("personne").status_code for _ in range(9)][-1], 429)

    def test_one_address_many_accounts(self):
        codes = [self.attempt(f"compte{n}").status_code for n in range(31)]
        self.assertEqual(codes, [400] * 30 + [429])

    def test_ipv6_neighbours_count_as_one(self):
        codes = [self.attempt(f"compte{n}", address=f"2001:db8:1:2::{n:x}").status_code for n in range(31)]
        self.assertEqual(codes[-1], 429)

    def test_an_attack_cannot_lock_out_a_known_browser(self):
        mine = Client()
        self.attempt(password=PASSWORD, client=mine)
        mine.post("/deconnexion/")
        for n in range(101):                                      # une centaine d'adresses différentes
            last = self.attempt(address=f"203.0.113.{n}")
        self.assertEqual(last.status_code, 429)
        self.assertEqual(self.attempt(password=PASSWORD, address="192.0.2.9").status_code, 429)
        self.assertEqual(self.attempt(password=PASSWORD, client=mine).status_code, 302)
        # Ce privilège ne vaut que pour ce compte, et il a sa propre limite.
        mine.post("/deconnexion/")
        self.assertEqual(self.attempt("autrui", client=mine, address="203.0.113.1").status_code, 400)
        self.assertEqual([self.attempt(client=mine).status_code for _ in range(11)], [400] * 10 + [429])

    def test_a_known_browser_is_forgotten_when_the_password_changes(self):
        """Des cookies mis de côté avec l'ancien mot de passe ne donnent pas d'essais en plus sur le nouveau."""
        old = []
        for _ in range(3):
            client = Client()
            self.assertEqual(self.attempt(password=PASSWORD, client=client).status_code, 302)
            old.append(client.cookies[settings.JD_KNOWN_COOKIE_NAME].value)
        mine = client
        new = "encore une autre phrase"
        self.assertEqual(mine.post("/compte/mot-de-passe/", {
            "mdp-old_password": PASSWORD, "mdp-new_password": new, "mdp-again": new}).status_code, 302)
        codes = []
        for cookie in old:
            thief = Client()
            thief.cookies[settings.JD_KNOWN_COOKIE_NAME] = cookie
            codes += [self.attempt(client=thief, address="198.51.100.66").status_code for _ in range(4)]
        self.assertEqual(codes, [400] * 8 + [429] * 4)              # comme n'importe quel inconnu
        mine.post("/deconnexion/")                                   # le navigateur du changement, lui, reste connu
        self.assertEqual(self.attempt(password=new, client=mine, address="198.51.100.66").status_code, 302)

    def test_a_block_always_ends(self):
        for _ in range(20):
            self.attempt()
        ends = Throttle.objects.get(key=limits.key("couple", "198.51.100.1", "moi")).expires
        self.attempt()
        self.assertEqual(Throttle.objects.get(key=limits.key("couple", "198.51.100.1", "moi")).expires, ends)
        Throttle.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.attempt(password=PASSWORD).status_code, 302)

    def test_counters_hold_nothing_readable(self):
        self.attempt("mot de passe tapé au mauvais endroit")
        for t in Throttle.objects.all():
            self.assertRegex(t.key, r"^[0-9a-f]{64}$")

    def test_forged_cookie_and_nul(self):
        client = Client()
        client.cookies[settings.JD_KNOWN_COOKIE_NAME] = "n'importe:quoi"
        self.assertEqual(self.attempt(client=client).status_code, 400)
        self.assertEqual(self.attempt("nul\0").status_code, 400)


class Account(SiteTest):
    def change(self, client, old=PASSWORD, new="encore une autre phrase", again=None):
        return client.post("/compte/mot-de-passe/", {"mdp-old_password": old, "mdp-new_password": new,
                                                     "mdp-again": again or new})

    def test_password_change_closes_other_sessions(self):
        here, elsewhere = Client(), Client()
        for c in (here, elsewhere):
            c.post("/connexion/", {"username": "moi", "password": PASSWORD})
        self.assertEqual(self.change(here).status_code, 302)
        self.assertEqual(here.get("/api/games").status_code, 200)
        self.assertEqual(elsewhere.get("/api/games").status_code, 401)
        self.assertTrue(User.objects.get(pk=self.me.pk).check_password("encore une autre phrase"))

    def test_password_rules(self):
        self.enter()
        for kwargs in ({"old": "faux"}, {"new": "court"}, {"new": PASSWORD}, {"new": "123456789012"},
                       {"again": "autre chose encore"}):
            self.assertEqual(self.change(self.client, **kwargs).status_code, 400)
        self.assertTrue(User.objects.get(pk=self.me.pk).check_password(PASSWORD))

    def test_guessing_from_an_open_session_is_limited(self):
        self.enter()
        codes = [self.change(self.client, old="faux").status_code for _ in range(11)]
        self.assertEqual(codes, [400] * 10 + [429])

    def test_a_stolen_session_cannot_keep_its_owner_from_closing_it(self):
        thief, owner = Client(), Client()
        for c in (thief, owner):
            c.post("/connexion/", {"username": "moi", "password": PASSWORD})
        self.assertEqual([self.change(thief, old="faux").status_code for _ in range(12)], [400] * 10 + [429] * 2)
        self.assertEqual(thief.post("/compte/supprimer/", {"fin-password": "faux"}).status_code, 429)
        self.assertEqual(self.change(owner).status_code, 302)
        self.assertEqual(thief.get("/api/games").status_code, 401)

    def test_delete_account_leaves_no_name_in_the_admin_log(self):
        for user in (self.me, self.other):
            LogEntry.objects.create(user=self.other, content_type=ContentType.objects.get_for_model(User),
                                    object_id=str(user.pk), object_repr=user.username, action_flag=2)
        self.enter()
        self.client.post("/compte/supprimer/", {"fin-password": PASSWORD, "fin-sure": "on"})
        self.assertEqual(list(LogEntry.objects.values_list("object_repr", flat=True)), ["autrui"])

    def test_delete_account(self):
        self.sent()
        self.sent(releve(1), self.other_token)
        self.enter()
        for data in ({"fin-password": "faux", "fin-sure": "on"}, {"fin-password": PASSWORD}, {}):
            self.assertEqual(self.client.post("/compte/supprimer/", data).status_code, 400)
        self.assertContains(self.client.post("/compte/supprimer/", {"fin-password": PASSWORD, "fin-sure": "on"}),
                            "Compte supprimé")
        self.assertEqual(list(User.objects.values_list("username", flat=True)), ["autrui"])
        self.assertEqual({g.user for g in Game.objects.all()} | {p.user for p in Picture.objects.all()}
                         | {d.user for d in Device.objects.all()}, {self.other})
        self.assertEqual({x.game.user for x in [*PlayerStat.objects.all(), *Moment.objects.all()]}, {self.other})
        self.assertFalse(SecurityEvent.objects.filter(user__isnull=False).exclude(user=self.other).exists())
        self.assertFalse(Session.objects.exists())
        self.assertEqual(self.client.get("/api/games").status_code, 401)
        self.assertEqual(self.send().status_code, 401)

    def test_export(self):
        self.sent()
        self.enter()
        r = self.client.post("/compte/export/")
        z = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
        self.assertIsNone(z.testzip())
        names = {n.split("/", 2)[-1] for n in z.namelist()}
        self.assertEqual(names, {"compte.json", "partie.json", "meta.json", "analysis.json", "tracks.json", "releve.json",
                                 "map.jpg", "portraits/Evelynn.png", "portraits/LeeSin.png"})
        self.assertNotIn(self.device.token_hash, z.read("compte.json").decode())
        again = next(n for n in z.namelist() if n.endswith("releve.json"))
        self.assertEqual(reader.read(z.read(again))["uid"], releve()["uid"])       # il se relit comme un envoi


class Devices(SiteTest):
    def test_code_is_shown_once_and_works(self):
        self.enter()
        page = self.client.post("/appareils/", {"name": "Mac du salon"}).content.decode()
        token = re.search(r'value="http://testserver#(jd_[\w-]{43})"', page).group(1)
        self.assertNotIn(token, self.client.get("/appareils/").content.decode())
        self.assertFalse(Device.objects.filter(token_hash__contains=token).exists())
        self.assertEqual(self.send(token=token).status_code, 201)
        device = Device.objects.get(name="Mac du salon")
        self.assertIsNotNone(device.last_used)
        self.client.post(f"/appareils/{device.pk}/revoquer/")
        self.assertEqual(self.send(token=token).status_code, 401)

    @override_settings(JD_MAX_DEVICES=2)
    def test_number_of_devices(self):
        self.enter()
        self.assertEqual(self.client.post("/appareils/", {"name": "deux"}).status_code, 200)
        self.assertEqual(self.client.post("/appareils/", {"name": "trois"}).status_code, 400)

    def test_names_are_escaped(self):
        self.enter()
        page = self.client.post("/appareils/", {"name": "<img src=x onerror=1>"}).content.decode()
        self.assertNotIn("<img", page)
