"""En-têtes, CSRF, adresse du visiteur et refus de démarrer sans secrets."""
from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import sys
from unittest import mock

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, SimpleTestCase, override_settings

from config import env
from parties import limits
from parties.middleware import visitor_address
from parties.models import Game

from .tools import PASSWORD, SiteTest

GOOD_KEY = "k9F2xQ7vLm3ZpR8tYw4NsB6cHj1DgE5aUoXiVfTqKrWyMhCePz0J"
GOOD_DB = "9f3c1ab27de84605b1c2d7e8"


class Headers(SiteTest):
    def test_everywhere(self):
        self.enter()
        paths = ["/", "/connexion/", "/compte/", "/appareils/", "/api/games", "/api/version", "/rien", "/api/rien",
            "/sante/"]
        for client in (self.client, Client()):
            for path in paths:
                r = client.get(path)
                csp = r["Content-Security-Policy"]
                self.assertTrue(csp.startswith("default-src 'none'"), path)
                self.assertNotIn("unsafe", csp)
                self.assertNotIn("*", csp)
                self.assertEqual((r["X-Content-Type-Options"], r["X-Frame-Options"], r["Referrer-Policy"],
                                  r["Cross-Origin-Opener-Policy"], r["Cross-Origin-Resource-Policy"]),
                                 ("nosniff", "DENY", "same-origin", "same-origin", "same-origin"), path)
                self.assertIn("no-store", r["Cache-Control"], path)

    def test_pages_have_nothing_inline(self):
        self.enter()
        for path in ("/", "/compte/", "/appareils/", "/rien"):
            page = self.client.get(path).content.decode()
            self.assertNotRegex(page, r"<style|\sstyle=|\son\w+=|<script>|https?://")

    def test_admin_is_off(self):
        self.me.is_superuser = self.me.is_staff = True
        self.me.save()
        self.enter()
        self.assertEqual(self.client.get("/admin/").status_code, 404)

    @override_settings(JD_ADMIN=True, ROOT_URLCONF="parties.tests.urls_admin")
    def test_admin_has_no_login_form_of_its_own(self):
        attempt = {"username": "moi", "password": PASSWORD}
        for path in ("/admin/", "/admin/login/", "/admin/parties/user/"):
            client = Client()
            for r in (client.get(path, follow=True), client.post(path, attempt, follow=True)):
                self.assertEqual(r.redirect_chain[-1][0].split("?")[0], "/connexion/", path)
                self.assertNotIn("_auth_user_id", client.session)
        self.enter()                                        # un compte ordinaire n'y entre pas
        self.assertEqual(self.client.get("/admin/", follow=True).status_code, 404)

    def test_wrong_host(self):
        self.assertEqual(Client().get("/connexion/", headers={"Host": "ailleurs.example"}).status_code, 400)


class Csrf(SiteTest):
    def test_every_write_needs_the_token(self):
        pk = self.sent()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.me)
        for path in (f"/api/games/{pk}/delete", "/compte/mot-de-passe/", "/compte/export/", "/compte/supprimer/",
            "/appareils/",
                     f"/appareils/{self.device.pk}/revoquer/", "/deconnexion/", "/connexion/"):
            self.assertEqual(client.post(path).status_code, 403, path)
        self.assertTrue(Game.objects.exists())

    def test_with_the_token(self):
        pk = self.sent()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.me)
        token = client.get("/").content.decode().split('name="csrf-token" content="')[1].split('"')[0]
        r = client.post(f"/api/games/{pk}/delete", headers={"X-CSRFToken": token})
        self.assertEqual(r.json(), {"ok": True})

    def test_upload_needs_none(self):
        self.client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.send().status_code, 201)


class Visitor(SimpleTestCase):
    def test_header_is_ignored_without_a_proxy(self):
        with override_settings(JD_TRUSTED_PROXIES=[]):
            self.assertEqual(visitor_address("203.0.113.5", "1.2.3.4"), "203.0.113.5")

    def test_header_behind_the_proxy(self):
        nets = [ipaddress.ip_network("172.30.0.0/16"), ipaddress.ip_network("fd00::/64")]
        with override_settings(JD_TRUSTED_PROXIES=nets):
            for remote, header, expected in (
                    ("172.30.0.2", "198.51.100.7", "198.51.100.7"),
                    ("172.30.0.2", "1.1.1.1, 198.51.100.7", "198.51.100.7"),           # ajouté par le visiteur
                    ("172.30.0.2", "172.30.0.9, 198.51.100.7", "198.51.100.7"),
                    ("172.30.0.2", "198.51.100.7, 172.30.0.3", "198.51.100.7"),        # deux proxys à nous
                    ("172.30.0.2", "", "172.30.0.2"),
                    ("172.30.0.2", "n'importe quoi", "172.30.0.2"),
                    ("203.0.113.5", "1.1.1.1", "203.0.113.5"),                          # pas passé par le proxy
                    ("::ffff:172.30.0.2", "198.51.100.7:4711", "198.51.100.7"),
                    ("fd00::1", "[2001:db8::1]:443", "2001:db8::1"),
                    ("", "1.1.1.1", "0.0.0.0")):
                self.assertEqual(visitor_address(remote, header), expected)

    def test_network(self):
        self.assertEqual(limits.network("2001:db8:1:2:aaaa::1"), "2001:db8:1:2::/64")
        self.assertEqual(limits.network("::ffff:192.0.2.1"), "192.0.2.1")


class Startup(SimpleTestCase):
    def refused(self, function, *args, **variables):
        with mock.patch.dict(os.environ, variables), self.assertRaises(ImproperlyConfigured) as caught:
            function(*args)
        for value in variables.values():
            if len(value) > 15:
                self.assertNotIn(value, str(caught.exception))

    def test_secrets(self):
        for value in ("", "court", "a" * 60, env.LOCAL_SECRET, "changer-moi-" + GOOD_KEY):
            self.refused(env.secret_key, "production", JD_SECRET_KEY=value)
        for value in ("", env.LOCAL_DB_PASSWORD, "password" * 5):
            self.refused(env.db_password, "lan", JD_DB_PASSWORD=value)

    def test_hosts_and_proxy(self):
        for value in ("", "*", ".exemple.fr", "https://jeu.exemple.fr", "jeu.exemple.fr:443"):
            self.refused(env.hosts, "production", JD_HOSTS=value)
        self.refused(env.hosts, "local", JD_HOSTS="jeu.exemple.fr")
        for value in ("", "0.0.0.0/0", "::/0", "proxy"):
            self.refused(env.trusted_proxies, "lan", JD_TRUSTED_PROXY=value)
        self.refused(env.mode, JD_ENV="prod")

    def start(self, **variables):
        code = ("import django, json; django.setup(); from django.conf import settings as s; from django.test import Client\n"
                "def get(proto, **k): return Client().get('/connexion/', REMOTE_ADDR='172.30.0.2', headers={'Host':"
                " 'jeu.exemple.fr', 'X-Forwarded-Proto': proto}, **k)\n"
                "r, plain = get('https'), get('http')\n"
                "fake = Client().get('/connexion/', REMOTE_ADDR='172.31.0.2', headers={'Host': 'jeu.exemple.fr',"
                " 'X-Forwarded-Proto': 'https'})\n"
                "print(json.dumps({'cookies': [s.SESSION_COOKIE_NAME, s.CSRF_COOKIE_NAME, s.JD_KNOWN_COOKIE_NAME],"
                " 'secure': [s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE], 'debug': s.DEBUG, 'status': r.status_code,"
                " 'hsts': r.get('Strict-Transport-Security'), 'plain': [plain.status_code, fake.status_code]}))")
        clean = {k: v for k, v in os.environ.items() if not k.startswith("JD_")}
        return subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, capture_output=True, text=True,
                              env={**clean, "DJANGO_SETTINGS_MODULE": "config.settings", **variables})

    def test_whole_start(self):
        good = {"JD_ENV": "production", "JD_SECRET_KEY": GOOD_KEY, "JD_DB_PASSWORD": GOOD_DB,
            "JD_HOSTS": "jeu.exemple.fr",
                "JD_TRUSTED_PROXY": "172.30.0.0/16"}
        r = self.start(**good)
        self.assertEqual(r.returncode, 0, r.stderr)
        seen = json.loads(r.stdout)
        self.assertEqual(seen["cookies"], ["__Host-jd_session", "__Host-jd_csrf", "__Host-jd_connu"])
        self.assertEqual((seen["secure"], seen["debug"], seen["status"]), ([True, True], False, 200))
        self.assertIn("max-age=31536000", seen["hsts"])
        self.assertEqual(seen["plain"], [301, 301])               # HTTP, ou « HTTPS » annoncé par un inconnu
        self.assertIsNone(json.loads(self.start(**{**good, "JD_ENV": "lan"}).stdout)["hsts"])
        for name in ("JD_SECRET_KEY", "JD_DB_PASSWORD", "JD_HOSTS", "JD_TRUSTED_PROXY"):
            r = self.start(**{k: v for k, v in good.items() if k != name})
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(name, r.stderr)


class Passwords(SiteTest):
    def test_argon2id(self):
        self.assertTrue(self.me.password.startswith("argon2$argon2id$"))
        self.assertTrue(self.me.check_password(PASSWORD))
