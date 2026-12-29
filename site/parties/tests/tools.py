"""De quoi fabriquer des envois : images minuscules, partie inventée, compte et appareil."""
from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import json
import logging
import struct
import zlib

from django.test import TestCase

from parties.models import Device, User

logging.getLogger("parties").setLevel(logging.ERROR)      # seuls les échecs comptent ici
PASSWORD = "une phrase assez longue"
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


def package(n: int = 1, champion: str = "Evelynn", win: bool | None = True, **changes) -> dict:
    players = [{"champion": c, "champion_name": c, "team": "blue" if i < 5 else "red", "me": c == champion}
               for i, c in enumerate(CHAMPIONS)]
    data = {
        "format": 1, "app_version": "0.5.0", "uid": hashlib.sha256(b"partie %d" % n).hexdigest(),
        "created": 1_700_000_000.5 + n * 3600, "order": 5_000_000_000 + n, "simulated": False,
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
        "tracks": {"step": 1.0, "champions": {champion: {"x": [1.0, None, 3], "y": [1.0, None, 3], "inf": [0, 0, 1]}}},
        "map": b64(jpeg()), "portraits": {champion: b64(png(color=1)), "LeeSin": b64(png(color=2))}}
    data = copy.deepcopy(data)
    data.update(changes)
    return data


def fake_digest(meta, analysis):
    return {"v": 1, "champion": analysis["me"]["champion"], "order": meta["order"]}


class SiteTest(TestCase):
    """Deux comptes, chacun avec un appareil."""

    def setUp(self):
        self.me = User.objects.create_user("moi", password=PASSWORD)
        self.other = User.objects.create_user("autrui", password=PASSWORD)
        self.device, self.token = Device.issue(self.me, "Mac")
        self.other_device, self.other_token = Device.issue(self.other, "Autre Mac")

    def send(self, data=None, token=None, raw=None, **headers):
        body = raw if raw is not None else gzip.compress(json.dumps(package() if data is None else data).encode())
        headers = {"Authorization": "Bearer " + (token or self.token), "Content-Encoding": "gzip", **headers}
        return self.client.post("/api/v1/games", body, content_type=headers.pop("content_type", "application/json"),
                                headers={k: v for k, v in headers.items() if v is not None})

    def sent(self, data=None, token=None) -> str:
        r = self.send(data, token)
        self.assertIn(r.status_code, (200, 201), r.content)
        return r.json()["id"]

    def enter(self, user=None):
        self.client.force_login(user or self.me)
