"""Ce qui entoure chaque page (logo, menu, version), et les réglages de jeu du compte."""
from __future__ import annotations

import io
import json
import zipfile

from django.db import IntegrityError, transaction
from django.test import Client

from config import __version__
from parties.models import RANKS, User

from .tools import SiteTest


class Shell(SiteTest):
    def test_menu_and_version_on_every_page(self):
        self.enter()
        for path in ("/", "/compte/", "/appareils/", "/appli/", "/nulle-part/"):
            page = self.client.get(path).content.decode()
            for wanted in ('id="user-menu"', 'href="/compte/"', 'href="/appareils/"', 'href="/#/style"', 'href="/#/regles"',
                           'action="/deconnexion/"', "menu.", f"version {__version__}"):
                self.assertIn(wanted, page, path)
            self.assertEqual(page.count('id="version"'), 1, path)

    def test_a_visitor_has_the_logo_and_no_menu(self):
        page = Client().get("/connexion/").content.decode()
        self.assertIn('class="logo"', page)
        self.assertNotIn("user-menu", page)

    def test_a_temporary_password_only_lets_you_leave(self):
        User.objects.filter(pk=self.me.pk).update(must_change_password=True)
        self.enter()
        page = self.client.get("/compte/mot-de-passe/").content.decode()
        self.assertIn('action="/deconnexion/"', page)
        for closed in ('href="/compte/"', 'href="/appareils/"', 'href="/#/style"'):
            self.assertNotIn(closed, page)
        self.assertEqual(self.client.post("/compte/jeu/", {"jeu-rank": "gold"})["Location"],
                         "/compte/mot-de-passe/?next=%2Fcompte%2Fjeu%2F")

    def test_the_name_is_escaped(self):
        User.objects.filter(pk=self.me.pk).update(username="<b>x")
        self.enter()
        page = self.client.get("/compte/").content.decode()
        self.assertNotIn("<b>x", page)
        self.assertIn("&lt;b&gt;x", page)


class Rank(SiteTest):
    def rank(self):
        return User.objects.get(pk=self.me.pk).rank

    def test_choose_change_and_forget(self):
        self.enter()
        self.assertEqual(self.rank(), "")
        for value in ("silver", "gold", ""):
            self.assertRedirects(self.client.post("/compte/jeu/", {"jeu-rank": value}), "/compte/")
            self.assertEqual(self.rank(), value)
        self.assertEqual(User.objects.get(pk=self.other.pk).rank, "")

    def test_the_page_shows_it_and_marks_the_ready_role(self):
        User.objects.filter(pk=self.me.pk).update(rank="silver")
        self.enter()
        page = self.client.get("/compte/").content.decode()
        self.assertInHTML('<option value="silver" selected>Argent</option>', page)
        self.assertEqual((page.count("pas encore disponible"), page.count("le tien")), (4, 1))

    def test_anything_else_is_refused(self):
        self.enter()
        for value in ("challenger++", "SILVER", "x" * 500):
            r = self.client.post("/compte/jeu/", {"jeu-rank": value})
            self.assertEqual(r.status_code, 400)
            self.assertContains(r, "Choisis un rang de la liste.", status_code=400)
        self.assertEqual(self.client.get("/compte/jeu/").status_code, 405)
        self.assertEqual(Client().post("/compte/jeu/", {"jeu-rank": "gold"})["Location"], "/connexion/?next=/compte/jeu/")
        self.assertEqual(self.rank(), "")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.me.pk).update(rank="autre")

    def test_it_leaves_with_the_export(self):
        User.objects.filter(pk=self.me.pk).update(rank=RANKS[2][0])
        self.enter()
        archive = b"".join(self.client.post("/compte/export/").streaming_content)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(json.loads(z.read("compte.json"))["rang"], "silver")
