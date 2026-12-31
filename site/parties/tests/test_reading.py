"""Lecture : les formes attendues par l'interface, et l'isolation entre comptes sur chaque route."""
from __future__ import annotations

import gzip
import io
import json
import zipfile

from django.test import Client
from django.urls import URLPattern, get_resolver

from parties.models import Device, Game, Picture, Releve

from .tools import SiteTest, png, releve


class Reading(SiteTest):
    def setUp(self):
        super().setUp()
        self.pk = self.sent()
        self.enter()

    def test_session_has_the_shape_of_the_app(self):
        r = self.client.get(f"/api/session/{self.pk}")
        data = r.json()
        self.assertEqual(set(data), {"id", "readonly", "camps", "has_frames", "client", "version", "job", "site", "meta",
                                     "analysis", "tracks"})
        self.assertIs(data["readonly"], True)
        self.assertEqual(data["analysis"]["me"]["champion"], "Evelynn")
        self.assertGreater(len(data["camps"]), 10)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        small = self.client.get(f"/api/session/{self.pk}", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(json.loads(gzip.decompress(small.content)), data)

    def test_pictures(self):
        r = self.client.get(f"/api/session/{self.pk}/map.jpg")
        self.assertEqual((r.status_code, r["Content-Type"], r["X-Content-Type-Options"]), (200, "image/jpeg",
            "nosniff"))
        self.assertIn("private", r["Cache-Control"])
        r = self.client.get(f"/api/session/{self.pk}/portrait/LeeSin.png")
        self.assertEqual((r["Content-Type"], r.content), ("image/png", png(color=2)))
        for path in ("portrait/Zed.png", "portrait/..%2Fx.png", "portrait/%00.png", "screenshot.jpg", "diagnostic.zip"):
            self.assertEqual(self.client.get(f"/api/session/{self.pk}/{path}").status_code, 404)
        self.assertEqual(self.client.get("/api/session/" + "-" * 36 + "/portrait/Zed.png").status_code, 404)

    def test_list_filters_and_pages(self):
        for n in range(2, 24):
            self.sent(releve(n, champion="Zed" if n % 2 else "Evelynn", win=(n % 3 == 0) != (n % 2 == 1)),
                      analysed=False)
        first = self.client.get("/api/games").json()
        self.assertEqual((first["total"], first["all"], first["pages"], len(first["games"])), (23, 23, 2, 20))
        self.assertEqual(len(self.client.get("/api/games?page=2").json()["games"]), 3)
        dates = [g["created"] for g in first["games"]]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual({c["champion"]: c["games"] for c in first["champions"]}, {"Evelynn": 12, "Zed": 11})
        zed = self.client.get("/api/games?champion=Zed&win=1").json()
        self.assertEqual((zed["total"], {g["champion"] for g in zed["games"]}, {g["win"] for g in zed["games"]}),
                         (4, {"Zed"}, {True}))
        for query in ("page=-1", "page=999999", "page=x", "page=٣", "win=x", "champion=%00", "champion=' OR 1=1"):
            self.assertEqual(self.client.get("/api/games?" + query).status_code, 200)

    def test_each_game_says_what_to_work_on(self):
        """L'axe d'une partie et la tendance viennent de toutes tes parties, même avec un filtre, et du rang choisi."""
        lap = [225, 6, True, 200, 6, True, 25, 20, None, 6, 15, 15]          # fini 25 s après l'autre, trou de 20 s
        mes = {"v": 1, "src": ["minutes", 0.8, True], "clear": lap, "camps": [0.4, 0.4, 60, 60, 20, 20, None],
               "adv": [[310 + 200 * k, "kill", "garde", None, 100, 0, 0] for k in range(2)]}
        for n in range(2, 8):
            game = self.stored(n)
            game.digest = {"v": 2, "order": game.order, "created": 1.8e9 + n, "length": 1800.0, "champion": "LeeSin",
                           "champion_name": "Lee Sin", "role": "JUNGLE", "jungle": True, "win": False, "rival": "Vi",
                           "rival_name": "Vi", "exact": True, "cut": False, "kda": [4, 4, 6], "axes": {}, "mes": mes}
            game.save(update_fields=["digest"])
        data = self.client.get("/api/games").json()
        axis = {g["id"]: g["axis"] for g in data["games"]}
        self.assertEqual(axis[str(game.pk)], {"id": "clear", "name": "Ton premier tour"})
        self.assertIn(" 12 gardés", data["trend"]["text"])                   # la partie du départ en a un, sans suite visible
        few = self.client.get("/api/games?win=1").json()
        self.assertEqual(few["trend"], data["trend"])
        self.assertTrue(all(g["axis"] == axis[g["id"]] for g in few["games"]))

    def test_style_rules_version(self):
        style = self.client.get("/api/style?role=all").json()
        self.assertIn("style", style)
        self.assertIn("games", style)
        self.assertTrue(self.client.get("/api/rules").json()["sections"])
        self.assertIs(self.client.get("/api/version").json()["demo"], False)

    def test_delete(self):
        self.sent(releve(2))
        self.assertEqual(self.client.post(f"/api/games/{self.pk}/delete").json(), {"ok": True})
        self.assertEqual((Game.objects.count(), Picture.objects.count()), (1, 3))      # images encore utiles à l'autre
        self.client.post(f"/api/games/{Game.objects.get().pk}/delete")
        self.assertEqual((Game.objects.count(), Picture.objects.count()), (0, 0))
        self.assertEqual(self.client.get(f"/api/games/{self.pk}/delete").status_code, 405)

    def test_shell(self):
        page = self.client.get("/").content.decode()
        self.assertIn('data-site="1"', page)
        self.assertRegex(page, r'<meta name="csrf-token" content="\w{64}">')
        for name in ("app", "style", "carte", "resume", "site"):
            self.assertRegex(page, r'src="/static/%s\.\w+\.js"' % name)


class Isolation(SiteTest):
    """Chaque route, essayée par quelqu'un d'autre puis sans connexion."""

    def setUp(self):
        super().setUp()
        self.pk = self.sent()
        self.owned = [("get", f"/api/session/{self.pk}"), ("get", f"/api/session/{self.pk}/map.jpg"),
                      ("get", f"/api/session/{self.pk}/state"), ("get", f"/api/brief/{self.pk}"),
                      ("post", f"/api/session/{self.pk}/me"), ("post", f"/api/session/{self.pk}/analyse"),
                      ("get", f"/api/session/{self.pk}/portrait/Evelynn.png"), ("post", f"/api/games/{self.pk}/delete"),
                      ("post", f"/appareils/{self.device.pk}/revoquer/")]

    def test_someone_else_gets_404(self):
        self.enter(self.other)
        for method, path in self.owned:
            body = {"data": {"champion": "Zed"}, "content_type": "application/json"} if path.endswith("/me") else {}
            self.assertEqual(getattr(self.client, method)(path, **body).status_code, 404, path)
        self.assertEqual((Releve.objects.get().state, Releve.objects.get().chosen), ("done", ""))
        listed = self.client.get("/api/games").json()
        self.assertEqual((listed["games"], listed["all"], listed["champions"], listed["pending"]), ([], 0, [], 0))
        style = self.client.get("/api/style?role=all").json()
        self.assertEqual((style["games"], style["skipped"]), ([], []))
        self.assertNotContains(self.client.get("/appareils/"), self.device.prefix)
        archive = zipfile.ZipFile(io.BytesIO(b"".join(self.client.post("/compte/export/").streaming_content)))
        self.assertEqual(archive.namelist(), ["compte.json"])
        self.assertTrue(Game.objects.filter(pk=self.pk).exists())
        self.assertFalse(Device.objects.exclude(revoked=None).exists())

    def test_someone_else_cannot_replace_the_game(self):
        self.assertNotEqual(self.sent(releve(win=False), self.other_token), self.pk)
        self.assertIs(Game.objects.get(pk=self.pk).win, True)

    def test_every_route_is_closed_without_login(self):
        public = {"connexion/", "deconnexion/", "sante/", "api/v1/ping", "api/v1/games", "api/v1/delier",
                  "api/v1/appairage/", "api/v1/appairage/attente/", "sw.js", "app.webmanifest"}     # ces deux-là : sans rien d'un compte
        seen = 0
        for entry in get_resolver().url_patterns:
            self.assertIsInstance(entry, URLPattern)
            route = str(entry.pattern)
            if route in public:
                continue
            seen += 1
            path = "/" + route.replace("<uuid:pk>", self.pk).replace("<int:pk>", "1").replace("<str:champion>", "Zed")
            for method in ("get", "post"):
                r = getattr(Client(), method)(path)
                if path.startswith("/api/"):
                    self.assertEqual((r.status_code, r.json()["ok"]), (401, False), path)
                else:
                    self.assertEqual((r.status_code, r["Location"].split("?")[0]), (302, "/connexion/"), path)
        self.assertGreaterEqual(seen, 18)
