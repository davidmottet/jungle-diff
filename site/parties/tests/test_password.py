"""Le mot de passe provisoire : il n'ouvre que la page pour en choisir un vrai, quel que soit le chemin essayé."""

from __future__ import annotations

import io
from unittest import mock

from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.test import Client, override_settings
from django.urls import get_resolver

from parties.models import Device, Game, User

from .tools import SiteTest

TEMPORARY = "abc"  # trop faible pour les règles normales : c'est justement le cas à couvrir
NEW = "une phrase rien qu'à moi"


def create(name="nouveau", password=TEMPORARY, *options) -> str:
    out = io.StringIO()
    with mock.patch("sys.stdin", io.StringIO(password + "\n")):
        call_command("create_account", name, *options, stdout=out)
    return out.getvalue()


class CreateAccount(SiteTest):
    def test_new_account(self):
        said = create()
        user = User.objects.get(username="nouveau")
        self.assertTrue(user.must_change_password and user.check_password(TEMPORARY))
        self.assertFalse(user.is_superuser or user.is_staff)
        self.assertNotIn(TEMPORARY, said)
        create("chef", TEMPORARY, "--superuser")
        self.assertTrue(User.objects.get(username="chef").is_superuser)

    def test_existing_account_is_left_alone(self):
        before = User.objects.filter(username="moi").values().get()
        self.assertIn("existe déjà", create("moi", "autre chose", "--superuser"))
        self.assertEqual(User.objects.filter(username="moi").values().get(), before)

    def test_forgotten_password(self):
        """Le mot de passe redonné par la personne qui gère le site est provisoire, et se voit dans l'activité."""
        self.enter()
        said = create("moi", TEMPORARY, "--remplacer")
        self.assertNotIn(TEMPORARY, said)
        self.me.refresh_from_db()
        self.assertTrue(self.me.must_change_password and self.me.check_password(TEMPORARY))
        self.assertEqual(self.client.get("/api/games").status_code, 401)  # les navigateurs connectés tombent
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(list(self.me.events.values_list("kind", "network")), [("password", "")])
        with self.assertRaises(CommandError):
            create("personne", TEMPORARY, "--remplacer")
        self.assertFalse(User.objects.filter(username="personne").exists())

    def test_nothing_on_stdin_and_bad_names(self):
        for name, password in (("nouveau", ""), ("nouveau", "x" * 2000), ("deux mots", TEMPORARY), ("", TEMPORARY)):
            with self.assertRaises(CommandError):
                create(name, password)
        self.assertEqual(User.objects.count(), 2)


class TemporaryPassword(SiteTest):
    def setUp(self):
        super().setUp()
        create()
        self.new = User.objects.get(username="nouveau")
        self.client = Client()
        r = self.client.post("/connexion/", {"username": "nouveau", "password": TEMPORARY, "next": "/appareils/"})
        self.assertEqual(r.status_code, 302)

    def change(self, client=None, old=TEMPORARY, new=NEW, again=None):
        return (client or self.client).post(
            "/compte/mot-de-passe/", {"mdp-old_password": old, "mdp-new_password": new, "mdp-again": again or new}
        )

    def test_every_route_leads_to_the_change(self):
        """Toutes les adresses du site, une par une : une nouvelle vue oubliée ici ferait échouer ce test."""
        allowed = {"connexion/", "deconnexion/", "compte/mot-de-passe/", "sante/", "sw.js", "app.webmanifest"}
        closed = 0
        for entry in get_resolver().url_patterns:
            route = str(entry.pattern)
            if route in allowed:
                continue
            path = "/" + route.replace("<uuid:pk>", "0" * 8 + "-0000-4000-8000-" + "0" * 12).replace(
                "<int:pk>", "1"
            ).replace("<str:champion>", "Zed")
            for method in ("get", "post"):
                r = getattr(self.client, method)(path)
                if path.startswith("/api/"):
                    self.assertEqual(
                        (r.status_code, r.json()["change_password"], r.json()["ok"]), (403, True, False), path
                    )
                    self.assertIn("provisoire", r.json()["error"])
                else:
                    self.assertEqual((r.status_code, r["Location"].split("?")[0]), (302, "/compte/mot-de-passe/"), path)
                closed += 1
        self.assertGreaterEqual(closed, 30)
        self.assertFalse(self.new.devices.exists())
        self.assertTrue(User.objects.filter(pk=self.new.pk).exists())

    @override_settings(JD_ADMIN=True, ROOT_URLCONF="parties.tests.urls_admin")
    def test_admin_is_closed_too(self):
        User.objects.filter(pk=self.new.pk).update(is_staff=True, is_superuser=True)
        for path in ("/admin/", "/admin/password_change/", f"/admin/parties/user/{self.new.pk}/password/"):
            for method in ("get", "post"):
                sent = getattr(self.client, method)(path)["Location"]
                self.assertEqual(sent.split("?")[0], "/compte/mot-de-passe/", path)

    def test_no_upload_even_with_a_device(self):
        """Un compte remis en « provisoire » alors qu'un Mac y est déjà relié."""
        _device, token = Device.issue(self.new, "Mac")
        r = self.send(token=token)
        self.assertEqual((r.status_code, r.json()["change_password"]), (403, True))
        auth = {"Authorization": "Bearer " + token}
        for path in ("/api/v1/ping", "/api/v1/games"):
            self.assertEqual(self.client.get(path, headers=auth).status_code, 403)
            self.assertEqual(Client().get(path, headers=auth).status_code, 403)
        self.assertFalse(Game.objects.exists())
        self.change()
        self.assertEqual(self.send(token=token).status_code, 201)

    def test_the_new_password_follows_the_rules_and_differs(self):
        create("autre", "assez-long-et-solide-7")
        client = Client()
        client.post("/connexion/", {"username": "autre", "password": "assez-long-et-solide-7"})
        self.assertEqual(self.change(client, "assez-long-et-solide-7", "assez-long-et-solide-7").status_code, 400)
        for new, again in (
            (TEMPORARY, None),
            ("court", None),
            ("123456789012", None),
            (NEW, NEW + "x"),
            ("nouveau12345", None),
        ):
            self.assertEqual(self.change(new=new, again=again).status_code, 400, new)
        self.assertEqual(self.change(old="faux").status_code, 400)
        for name in ("autre", "nouveau"):
            self.assertTrue(User.objects.get(username=name).must_change_password)
        self.assertEqual(self.client.get("/")["Location"], "/compte/mot-de-passe/")

    def test_after_the_change(self):
        elsewhere = Client()
        elsewhere.post("/connexion/", {"username": "nouveau", "password": TEMPORARY})
        page = self.client.get("/compte/mot-de-passe/")
        self.assertContains(page, "provisoire")
        self.assertNotContains(page, "/appareils/")
        r = self.change()
        self.assertEqual((r.status_code, r["Location"]), (302, "/"))
        self.new.refresh_from_db()
        self.assertFalse(self.new.must_change_password)
        self.assertEqual([self.client.get(p).status_code for p in ("/", "/api/games", "/appareils/")], [200] * 3)
        self.assertEqual(elsewhere.get("/api/games").status_code, 401)
        self.assertEqual(Client().post("/connexion/", {"username": "nouveau", "password": TEMPORARY}).status_code, 400)
        self.assertEqual(Session.objects.count(), 1)  # celle d'ailleurs a été effacée
        self.assertEqual(self.client.get("/compte/mot-de-passe/")["Location"], "/compte/")

    def test_leaving_is_possible(self):
        self.assertEqual(self.client.post("/deconnexion/")["Location"], "/connexion/")
        self.assertEqual(self.client.get("/api/games").status_code, 401)

    def test_unknown_address_shows_nothing_more(self):
        self.assertEqual(self.client.get("/rien/").status_code, 404)
