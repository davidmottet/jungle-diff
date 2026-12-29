"""De quoi fabriquer des envois : images minuscules, partie inventée, compte et appareil.

`releve` est ce que le plugin envoie (docs/RELEVE.md). `debrief` est un débrief déjà fait, tel que le site en gardait
avant la version 0.7 : `SiteTest.stored` le range directement, comme l'aurait fait l'ancienne version.
"""
from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import json
import logging
import struct
import zlib
from datetime import datetime, timezone as tz
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from parties import analyses, calcul, tables
from parties.models import Device, Game, User

logging.getLogger("parties").setLevel(logging.ERROR)      # seuls les échecs comptent ici
PASSWORD = "une phrase assez longue"
LENGTH = 900                        # secondes : juste assez pour compter dans le style de jeu
CHAMPIONS = ["Evelynn", "Garen", "Ahri", "Jinx", "Thresh", "LeeSin", "Darius", "Zed", "Caitlyn", "Lulu"]


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width=32, height=32, color=0, extra=b"") -> bytes:
    rows = b"".join(b"\0" + bytes([color]) * width for _ in range(min(height, 600)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def segment(marker: int, data: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(data) + 2) + data


def jpeg(width=64, height=64, extra=b"", body=b"\x12\x34") -> bytes:
    """Un JPEG dont seule la structure est juste : le site ne décode pas l'image."""
    return (b"\xff\xd8" + segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0") + extra
            + segment(0xC0, struct.pack(">BHHB", 8, height, width, 1) + b"\1\x11\0")
            + segment(0xDA, b"\1\1\0\0\x3f\0") + body + b"\xff\xd9")


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


POSITIONS = ("JUNGLE", "TOP", "MIDDLE", "BOTTOM", "UTILITY")


def uid(n: int) -> str:
    return hashlib.sha256(b"partie %d" % n).hexdigest()


def releve(n: int = 1, champion: str | None = "Evelynn", win: bool | None = True, **changes) -> dict:
    """La partie `n` : dix joueurs qui marchent, quatre éliminations, et les chiffres de fin. `win` : pour les bleus."""
    side = lambda i: "blue" if i < 5 else "red"                                                 # noqa: E731
    players = [{"champion": c, "champion_name": c, "team": side(i), "position": POSITIONS[i % 5], "kills": 3, "deaths": 1,
                "assists": 7, "gold": 9000 + 100 * i, "cs": 150, "vision": 20, "damage_champions": 12000,
                "win": None if win is None else win == (i < 5)} for i, c in enumerate(CHAMPIONS)]
    kills = [("Evelynn", "Darius", 200), ("LeeSin", "Ahri", 380), ("Jinx", "Caitlyn", 520), ("Zed", "Garen", 700)]
    walk = lambda i, t: 1500 + (i * 1300 + t * 11 + n * 40) % 11000                                     # noqa: E731
    data = {
        "format": 2, "plugin": "0.7.0", "uid": uid(n), "created": 1_700_000_000.5 + n * 3600,
        "order": 5_000_000_000 + n, "simulated": False,
        "capture": {"length": float(LENGTH), "game_length": float(LENGTH), "game_version": "15.1.1", "speed": 8.0,
                    "mode": "auto", "minimap": {"verified": True}, "calibration": {"quality": 0.9},
                    "seen": {c: 0.9 for c in CHAMPIONS}},
        "players": players, "me": champion and {"champion": champion, "source": "choice"},
        "tracks": {"step": 1, "champions": {c: {"x": [walk(i, t) for t in range(LENGTH + 1)],
                                                "y": [walk(i + 3, t) for t in range(LENGTH + 1)],
                                                "inf": [0] * (LENGTH + 1)} for i, c in enumerate(CHAMPIONS)}},
        "live": {"events": [{"name": "ChampionKill", "t": float(t), "killer": k, "victim": v, "assisters": []}
                            for k, v, t in kills], "final": {}},
        "map": b64(jpeg()), "portraits": {"Evelynn": b64(png(color=1)), "LeeSin": b64(png(color=2))}}
    data.update(copy.deepcopy(changes))
    return data


def debrief(n: int = 1, champion: str = "Evelynn", win: bool | None = True) -> dict:
    players = [{"champion": c, "champion_name": c, "team": "blue" if i < 5 else "red", "me": c == champion}
               for i, c in enumerate(CHAMPIONS)]
    return copy.deepcopy({
        "meta": {"created": 1_700_000_000.5 + n * 3600, "length": 1500.0, "simulated": False,
            "minimap": {"verified": True},
                 "summary": {"champion": champion, "champion_name": champion, "win": win, "kills": 3, "deaths": 1,
                             "assists": 7, "team": "blue"}},
        "analysis": {"length": 1500.0, "players": players, "me": {"champion": champion, "team": "blue"},
                     "lineup": {"roles": {champion: "JUNGLE"}, "players": {champion: {"kp": 0.5, "dead_s": 40}}},
                     "scoreboard": {"players": {champion: {"kills": 3, "deaths": 1, "assists": 7, "gold": 9000,
                                                           "cs": 150, "jungle_cs": 120, "level": 14}}},
                     "story": {"moments": [
                         {"id": 0, "kind": "fight", "t0": 200.0, "t1": 210.0,
                          "views": {"blue": {"verdict": "good", "case": "present", "swing": 2.0},
                                    "red": {"verdict": "bad", "case": "absent_far", "swing": -2.0}}},
                         {"id": 1, "kind": "objective", "t0": 600.0, "t1": 600.0,
                          "views": {"blue": {"verdict": "bad", "case": "absent_far", "swing": -1.3},
                                    "red": {"verdict": "good", "case": None, "swing": 1.3}}}]},
                     "warnings": ["Partie numéro %d." % n]},
        "tracks": {"step": 1.0, "champions": {champion: {"x": [1.0, None, 3], "y": [1.0, None, 3], "inf": [0, 0, 1]}}}})


def old_package(n: int = 1) -> dict:
    """Ce qu'envoyait le plugin jusqu'à la version 0.6 : le débrief déjà fait."""
    return {"format": 1, "app_version": "0.6.0", "uid": uid(n), "created": 1_700_000_000.5 + n * 3600,
            "order": 5_000_000_000 + n, "simulated": False, **debrief(n), "map": b64(jpeg()), "portraits": {}}


def packed(data: dict) -> bytes:
    return gzip.compress(json.dumps(data).encode(), 1)


def fake_digest(meta, analysis):
    return {"v": 1, "champion": analysis["me"]["champion"], "order": meta["order"]}


def here(data: bytes, me: str) -> dict:
    """L'analyse sans processus à part : bien plus rapide. test_analyses.py essaie le vrai."""
    return json.loads(calcul.debrief(data, me))


def analyse_all() -> int:
    """Vide la file, comme le service d'analyse."""
    with mock.patch.object(analyses, "compute", here):
        return analyses.drain()


class SiteTest(TestCase):
    """Deux comptes, chacun avec un appareil."""

    def setUp(self):
        self.me = User.objects.create_user("moi", password=PASSWORD)
        self.other = User.objects.create_user("autrui", password=PASSWORD)
        self.device, self.token = Device.issue(self.me, "Mac")
        self.other_device, self.other_token = Device.issue(self.other, "Autre Mac")

    def send(self, data=None, token=None, raw=None, **headers):
        body = raw if raw is not None else packed(releve() if data is None else data)
        headers = {"Authorization": "Bearer " + (token or self.token), "Content-Encoding": "gzip", **headers}
        return self.client.post("/api/v1/games", body, content_type=headers.pop("content_type", "application/json"),
                                headers={k: v for k, v in headers.items() if v is not None})

    def sent(self, data=None, token=None, analysed=True) -> str:
        r = self.send(data, token)
        self.assertIn(r.status_code, (200, 201), r.content)
        if analysed:
            analyse_all()
        return r.json()["id"]

    def stored(self, n: int = 1, docs: dict | None = None, user=None) -> Game:
        """Une partie reçue avant la version 0.7 : un débrief, et pas de relevé."""
        docs = docs or debrief(n)
        payload = analyses.pack(docs)
        game = Game.objects.create(
            user=user or self.me, uid=uid(n), order=5_000_000_000 + n, received=timezone.now(), app_version="0.6.0",
            created=datetime.fromtimestamp(docs["meta"]["created"], tz.utc), win=docs["meta"]["summary"]["win"],
            length=docs["analysis"]["length"], payload=payload, size=len(payload))
        tables.fill(game, docs["meta"], docs["analysis"], "0.6.0")
        return game

    def enter(self, user=None):
        self.client.force_login(user or self.me)
