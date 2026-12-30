"""Un faux site qui note ce qu'il reçoit, et une partie minimale prête à partir."""
from __future__ import annotations

import gzip
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler

import pytest

from jungledebrief import __version__, settings
from jungledebrief.ecoute import LocalServer

TOKEN = "jd_" + "Ab-_9" * 8 + "xyz"
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPG = b"\xff\xd8\xff" + b"j" * 60


class FakeSite:
    """Un faux site : garde ce qu'il reçoit, et répond ce que le test demande (`answers`, consommées une à une)."""

    def __init__(self):
        self.posts, self.requests, self.answers, self.games, self.alive = [], [], [], {}, True
        self.asked: list[dict] = []             # demandes pour relier un ordinateur : ce que la page montrerait
        self.token = TOKEN                      # révoqué ou remplacé par un test
        self.unlinked = 0                       # ordinateurs retirés par « Délier » dans l'appli
        self.cut = 0                            # nombre de réponses à couper au milieu, comme une ligne qui lâche
        self.every = 0.05                       # intervalle demandé à l'appli entre deux questions
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, data, headers=None, raw=None):
                body = raw if raw is not None else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if site.cut:
                    site.cut -= 1
                    body = body[:len(body) // 2]
                self.wfile.write(body)

            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                site.requests.append((self.command, self.path, dict(self.headers)))
                if self.path == "/ailleurs" or (self.command == "GET" and site.answers and site.answers[0][0] == "GET"):
                    pass
                if not site.alive:              # éteint : la connexion se coupe sans réponse
                    return self.connection.close()
                if self.path.startswith("/api/v1/appairage/"):
                    return self.pair(json.loads(body))
                if self.headers.get("Authorization") != "Bearer " + site.token:
                    return self.reply(401, {"ok": False, "error": "Code refusé."})
                if site.answers and site.answers[0][0] == self.command:
                    _, status, data, headers = site.answers.pop(0)
                    raw = data if isinstance(data, bytes) else None
                    return self.reply(status, data, headers, raw)
                if self.path == "/api/v1/ping":
                    return self.reply(200, {"ok": True, "site": "Jungle Diff", "user": "compte", "device": "Mac"})
                if self.path == "/api/v1/delier" and self.command == "POST":
                    site.token = "jd_" + "0" * 43       # retiré : ce jeton ne vaut plus rien
                    site.unlinked += 1
                    return self.reply(200, {"ok": True})
                if self.path == "/api/v1/games" and self.command == "GET":
                    return self.reply(200, {"games": [{"uid": u, "id": g["id"], "app_version": "x", "sent_at": 1}
                                                      for u, g in site.games.items()]})
                if self.path == "/api/v1/games":
                    package = json.loads(gzip.decompress(body).decode("utf-8"))
                    site.posts.append(package)
                    known = site.games.setdefault(package["uid"], {"id": str(uuid.uuid4())})
                    return self.reply(201, {"ok": True, "id": known["id"], "url": "/#/d/" + known["id"],
                                            "created": True})
                return self.reply(404, {"error": "introuvable"})
            do_GET = do_POST = handle_any

            def pair(self, data):
                """Relier un ordinateur, comme le site le fera : un code à comparer, puis une réponse donnée une seule fois."""
                if site.answers and site.answers[0][0] == "PAIR":
                    _, status, answer, headers = site.answers.pop(0)
                    return self.reply(status, answer, headers)
                if self.path == "/api/v1/appairage/":
                    n = len(site.asked)
                    asked = {"demande": "secret-%d-" % n + "x" * 40, "code": "K7M%d-QX" % (n + 2), "etat": "attente", "corps": data}
                    site.asked.append(asked)
                    return self.reply(201, {"demande": asked["demande"], "code": asked["code"], "expire": 600,
                                            "page": "/relier/?code=" + asked["code"], "intervalle": site.every})
                asked = next((a for a in site.asked if a["demande"] == data.get("demande")), None)
                if self.path != "/api/v1/appairage/attente/" or asked is None:
                    return self.reply(404, {"error": "introuvable"})
                state = asked["etat"]
                if state == "accepte":
                    asked["etat"] = "expire"        # le code de connexion n'est donné qu'une fois
                    return self.reply(200, {"etat": state, "code_connexion": site.code})
                return self.reply(200, {"etat": state})

        self.httpd = LocalServer(("127.0.0.1", 0), Handler)
        self.url = "http://localhost:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def code(self) -> str:
        return self.url + "#" + self.token

    def decide(self, state: str) -> None:
        """Sur la page du site, la personne choisit « Autoriser » (accepte) ou « Refuser » (refuse)."""
        self.asked[-1]["etat"] = state

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def site():
    s = FakeSite()
    yield s
    s.stop()


def add_game(sid: str, simulated: bool = False, game_id: int | None = 7000000123, me: bool = True, **meta) -> str:
    """Un débrief minimal, comme l'appli en range (assez pour être envoyé)."""
    d = os.path.join(settings.sessions_dir(), sid)
    os.makedirs(d)
    players = [{"champion": "Evelynn", "champion_name": "Evelynn", "name": "MonPseudoSecret#EUW", "team": "blue",
                "position": "JUNGLE", "me": me},
               {"champion": "LeeSin", "champion_name": "Lee Sin", "name": "Rival Caché#1234", "team": "red",
                "position": "JUNGLE", "me": False}]
    settings.write_json(os.path.join(d, "analysis.json"), {
        "app_version": __version__, "players": players, "length": 60.0, "warnings": [],
        "me": {"champion": "Evelynn", "team": "blue", "source": "name"} if me else None,
        "lineup": {"players": {}}, "story": {"moments": []}, "scoreboard": {}})
    settings.write_json(os.path.join(d, "meta.json"), dict({
        "id": sid, "status": "done", "created": 1767261600.0, "simulated": simulated, "players": players,
        "me": "MonPseudoSecret#EUW", "length": 60.0, "processed": 1.0,
        "replay": {"game_id": game_id, "file": "x.rofl", "path": "/Users/prenom.nom/x.rofl", "players": players},
        "summary": {"champion": "Evelynn", "champion_name": "Evelynn", "team": "blue", "name": "MonPseudoSecret#EUW",
                    "win": True, "length": 60.0}}, **meta))
    settings.write_json(os.path.join(d, "tracks.json"), {"step": 1.0, "length": 60.0, "champions": {
        "Evelynn": {"x": [1, None, 3], "y": [1, None, 3], "inf": [0, 1, 0]},
        "LeeSin": {"x": [4], "y": [5], "inf": [0]}, "../autre": {"x": [1], "y": [1], "inf": [0]}}})
    with open(os.path.join(d, "map.jpg"), "wb") as f:
        f.write(JPG)
    with open(os.path.join(d, "screenshot.jpg"), "wb") as f:
        f.write(JPG + b"CAPTURE-ECRAN")
    os.makedirs(os.path.join(d, "frames"))
    with open(os.path.join(d, "frames", "000001.jpg"), "wb") as f:
        f.write(JPG + b"IMAGE-FILMEE")
    return d


def edit(d: str, name: str, change) -> None:
    path = os.path.join(d, name)
    data = settings.read_json(path)
    change(data)
    settings.write_json(path, data)


def wait_for(test, timeout: float = 15.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if test():
            return
        time.sleep(0.02)
    raise AssertionError("trop long")


def states(app) -> dict:
    return {s["id"]: (s["site"] or {}).get("state") for s in app.sessions()}
