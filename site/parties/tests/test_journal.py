"""Le journal de sécurité : ce qui y entre, ce qui n'y entre jamais, et combien de temps ça reste."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.test import Client, SimpleTestCase
from django.utils import timezone

from parties import journal
from parties.models import SecurityEvent

from .tools import PASSWORD, SiteTest


class Journal(SiteTest):
    def events(self, user=None):
        return list((user or self.me).events.order_by("at", "id").values_list("kind", "network", "detail"))

    def test_what_is_written(self):
        client, here = Client(REMOTE_ADDR="198.51.100.77"), "198.51.100.0/24"
        client.post("/connexion/", {"username": "moi", "password": "faux"})
        client.post("/connexion/", {"username": "moi", "password": PASSWORD})
        client.post("/appareils/", {"name": "Mac du salon"})
        client.post(f"/appareils/{self.me.devices.get(name='Mac du salon').pk}/revoquer/")
        client.post(f"/api/games/{self.sent()}/delete")
        client.post("/compte/export/")
        client.post(
            "/compte/mot-de-passe/",
            {
                "mdp-old_password": PASSWORD,
                "mdp-new_password": "encore une autre phrase",
                "mdp-again": "encore une autre phrase",
            },
        )
        self.assertEqual(
            self.events(),
            [
                ("login_failed", here, ""),
                ("login", here, ""),
                ("device_new", here, "Mac du salon"),
                ("device_off", here, "Mac du salon"),
                ("game_deleted", here, ""),
                ("export", here, ""),
                ("password", here, ""),
            ],
        )
        page = client.get("/compte/").content.decode()
        self.assertIn("Connexion refusée", page)
        self.assertNotIn("198.51.100.77", page)
        written = str(list(SecurityEvent.objects.values()))
        for secret in (PASSWORD, "encore une autre phrase", "faux", "jd_", "198.51.100.77"):
            self.assertNotIn(secret, written)
        self.assertEqual(self.events(self.other), [])

    def test_unknown_name_is_not_kept(self):
        Client().post("/connexion/", {"username": "mot de passe tapé au mauvais endroit", "password": "x"})
        self.assertEqual(
            list(SecurityEvent.objects.values_list("user", "kind", "detail")), [(None, "login_failed", "")]
        )

    def test_a_burst_does_not_hide_the_rest(self):
        now = timezone.now()
        add = lambda n, kind: SecurityEvent.objects.create(
            user=self.me, at=now - timedelta(minutes=n), kind=kind
        )  # noqa: E731
        add(200, "login")
        for n in range(100):
            add(n, "login_failed")
            SecurityEvent.objects.filter(kind="login_failed", network="").update(network=f"198.51.{n % 2}.0/24")
        self.assertEqual([(r["kind"], r["times"]) for r in journal.recent(self.me)], [("login", 1)])
        refused = journal.refused(self.me)
        self.assertEqual((refused["times"], refused["networks"], refused["at"]), (100, 2, now))
        self.assertIsNone(journal.refused(self.other))
        self.enter()
        page = self.client.get("/compte/").content.decode()
        self.assertRegex(page, r"Connexion refusée \(100 fois, depuis\s+2 réseaux\)")
        for n in range(300, 360):
            add(n, "login" if n % 2 else "export")
        self.assertEqual(len(journal.recent(self.me)), journal.SHOWN)

    def test_replaced_games_leave_one_line_a_day(self):
        self.sent()
        self.assertEqual(self.events(), [])
        for _ in range(3):
            self.sent()
        self.assertEqual(self.events(), [("replaced", "127.0.0.0/24", "Mac")])
        SecurityEvent.objects.update(at=timezone.now() - timedelta(days=1))
        self.sent()
        self.assertEqual(len(self.events()), 2)
        self.enter()
        self.assertContains(self.client.get("/compte/"), "Parties remplacées")

    def test_old_lines_go_away(self):
        for days in (89, 91):
            SecurityEvent.objects.create(user=self.me, at=timezone.now() - timedelta(days=days), kind="login")
        Client().post("/connexion/", {"username": "moi", "password": PASSWORD})
        self.assertEqual(SecurityEvent.objects.count(), 2)

    def test_the_admin_log_goes_away_too(self):
        for days in (89, 91):
            LogEntry.objects.create(user=self.other, object_repr="moi", action_flag=2,
                                    action_time=timezone.now() - timedelta(days=days))
        journal.purge()
        self.assertEqual(LogEntry.objects.count(), 1)


class Address(SimpleTestCase):
    def test_truncated(self):
        for full, short in (
            ("203.0.113.9", "203.0.113.0/24"),
            ("::ffff:203.0.113.9", "203.0.113.0/24"),
            ("2001:db8:1:2:3::4", "2001:db8:1::/48"),
            ("n'importe quoi", ""),
        ):
            self.assertEqual(journal.truncated(full), short)
