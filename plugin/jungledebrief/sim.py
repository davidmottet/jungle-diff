"""Simulateur de replay, pour tester toute la chaîne sans League of Legends.

Il fournit une partie scénarisée (trajectoires connues), un rendu de minimap
synthétique, une fausse API de replay et un faux écran. Rien ici ne ressemble
assez au vrai jeu pour valider la détection sur un vrai replay : ça ne sert
qu'à vérifier la mécanique de l'appli.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler

import cv2
import numpy as np

from . import carte
from .carte import STRUCTURES
from .ecoute import LocalServer

# ---------------------------------------------------------------------------
# Partie scénarisée
# ---------------------------------------------------------------------------

BLUE_F = carte.FOUNTAIN["blue"]
RED_F = carte.FOUNTAIN["red"]

#: numéro de champion utilisé par les historiques de partie
CHAMPION_KEYS = {"Evelynn": 28, "LeeSin": 64, "Garen": 86, "Darius": 122, "Ahri": 103, "Zed": 238,
                 "Jinx": 222, "Thresh": 412, "Caitlyn": 51, "Lulu": 117}


def _item(name: str, total: int, kind: str = "") -> dict:
    return {"name": name, "total": total, "consumable": kind == "consumable", "trinket": kind == "trinket",
            "boots": kind in ("boots", "boots_done"), "boots_done": kind == "boots_done",
            "completed": kind == "completed"}


#: table d'objets du simulateur (les prix sont indicatifs)
ITEMS = {
    3340: _item("Balise furtive", 0, "trinket"), 2003: _item("Potion de soin", 50, "consumable"),
    1101: _item("Bébé Brûlegriffe", 450), 1102: _item("Bébé Marchebrise", 450),
    1054: _item("Bouclier de Doran", 450), 1055: _item("Lame de Doran", 450), 1056: _item("Anneau de Doran", 400),
    3865: _item("Atlas mondial", 400), 1001: _item("Bottes", 300, "boots"), 1036: _item("Épée longue", 350),
    1052: _item("Tome d'amplification", 400), 1026: _item("Baguette explosive", 850),
    3020: _item("Chaussures du sorcier", 1100, "boots_done"),
    3142: _item("Lame spectrale de Youmuu", 2800, "completed"),
}


#: runes du simulateur : clé de voûte, puis les autres ; les noms sont ceux du jeu, les choix sont inventés
RUNES = {8000: {"name": "Précision", "key": "Precision"}, 8100: {"name": "Domination", "key": "Domination"},
         8008: {"name": "Tempo mortel", "key": "LethalTempo"}, 8112: {"name": "Électrocution", "key": "Electrocute"}}


def _runes(index: int) -> dict:
    picks, trees = ([8008, 9111, 9104, 8014], [8000, 8100]) if index % 2 else ([8112, 8143, 8140, 8106], [8100, 8000])
    return {"picks": picks + [0, 0], "trees": trees, "shards": [5005, 5008, 5001]}


def _camp(cid: str) -> tuple[float, float]:
    c = carte.camp_by_id(cid)
    return float(c["x"]), float(c["y"])


class Path:
    """Trajectoire par morceaux : points de passage (t, x, y) et périodes cachées."""

    def __init__(self, start: tuple[float, float]):
        self.pts: list[tuple[float, float, float]] = [(0.0, start[0], start[1])]
        self.hidden: list[tuple[float, float]] = []
        self.wobble: list[tuple[float, float, float]] = []  # (t0, t1, rayon)

    @property
    def t(self) -> float:
        return self.pts[-1][0]

    @property
    def pos(self) -> tuple[float, float]:
        return self.pts[-1][1], self.pts[-1][2]

    def stay(self, until: float, wobble: float = 0.0) -> "Path":
        t0 = self.t
        x, y = self.pos
        self.pts.append((until, x, y))
        if wobble:
            self.wobble.append((t0, until, wobble))
        return self

    def go(self, to: tuple[float, float], arrive: float) -> "Path":
        self.pts.append((arrive, to[0], to[1]))
        return self

    def jump(self, to: tuple[float, float], at: float | None = None) -> "Path":
        at = self.t if at is None else at
        x, y = self.pos
        self.pts.append((at, x, y))
        self.pts.append((at + 0.01, to[0], to[1]))
        return self

    def die(self, at: float, respawn: float, fountain: tuple[float, float]) -> "Path":
        x, y = self.pos
        self.pts.append((at, x, y))
        self.hidden.append((at, respawn))
        self.pts.append((respawn, fountain[0], fountain[1]))
        return self

    def at(self, t: float) -> tuple[float, float] | None:
        for h0, h1 in self.hidden:
            if h0 <= t < h1:
                return None
        pts = self.pts
        if t <= pts[0][0]:
            x, y = pts[0][1], pts[0][2]
        elif t >= pts[-1][0]:
            x, y = pts[-1][1], pts[-1][2]
        else:
            x = y = 0.0
            for i in range(len(pts) - 1):
                t0, x0, y0 = pts[i]
                t1, x1, y1 = pts[i + 1]
                if t0 <= t <= t1:
                    k = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
                    x, y = x0 + k * (x1 - x0), y0 + k * (y1 - y0)
                    break
        for w0, w1, r in self.wobble:
            if w0 <= t <= w1:
                x += r * math.cos(t * 0.9)
                y += r * math.sin(t * 1.3)
        return x, y


def _laner(start, lane_pos, length, amp=350.0, phase=0.0, arrive=38.0) -> Path:
    p = Path(start).stay(12).go(lane_pos, arrive)
    t = arrive
    dx, dy = amp * 0.7, amp * 0.7
    k = 0
    while t < length:
        t += 9.0
        s = math.sin(phase + k * 1.1)
        p.go((lane_pos[0] + dx * s, lane_pos[1] + dy * math.cos(phase + k * 0.7)), t)
        k += 1
    return p


class SimGame:
    """Une partie de 7 minutes avec des trajectoires connues."""

    def __init__(self, length: float = 420.0):
        self.length = float(length)
        self.players: list[dict] = []
        self._build()

    def _add(self, name, champ, team, position, path, me=False):
        self.players.append({
            "name": name, "champion": champ, "team": team, "position": position,
            "path": path, "me": me,
        })

    def _build(self):
        L = self.length
        # --- Jungler bleu (le joueur) : départ côté bot, clear complet, gank top,
        #     2e clear, gank mid, invasion et mort dans la jungle adverse.
        me = Path(BLUE_F).stay(15).go(_camp("blue_red"), 52)
        me.stay(70, wobble=140).go(_camp("blue_krugs"), 77).stay(93, wobble=140)
        me.go(_camp("blue_raptors"), 103).stay(116, wobble=140)
        me.go(_camp("blue_wolves"), 131).stay(143, wobble=140)
        me.go(_camp("blue_blue"), 150).stay(164, wobble=140)
        me.go(_camp("blue_gromp"), 171).stay(183, wobble=120)
        me.go(_camp("scuttle_top"), 196).stay(206, wobble=160)
        me.go((2500, 11700), 216).go((1900, 12500), 222).stay(236, wobble=200)
        me.go((2600, 9000), 250).go(_camp("blue_wolves"), 262).stay(274, wobble=140)
        me.go(_camp("blue_raptors"), 290).stay(302, wobble=140)
        me.go((7000, 6400), 314).go((7500, 7500), 322).stay(335, wobble=220)
        me.go(_camp("red_raptors"), 350).stay(362, wobble=140)
        me.die(362, 376, BLUE_F).stay(380).go(_camp("blue_blue"), max(L, 421))
        self._add("Moi#EUW", "Evelynn", "blue", "JUNGLE", me, me=True)

        # --- Jungler rouge : départ sur son bleu, clear complet, crabe bas, gank bot,
        #     vol de mes krugs, puis retour et kill sur ses raptors.
        ej = Path(RED_F).stay(15).go(_camp("red_blue"), 52)
        ej.stay(69, wobble=140).go(_camp("red_gromp"), 77).stay(90, wobble=120)
        ej.go(_camp("red_wolves"), 99).stay(111, wobble=140)
        ej.go(_camp("red_raptors"), 127).stay(139, wobble=140)
        ej.go(_camp("red_red"), 147).stay(161, wobble=140)
        ej.go(_camp("red_krugs"), 168).stay(183, wobble=140)
        ej.go((8600, 8300), 199).go(_camp("scuttle_bot"), 215).stay(226, wobble=160)
        ej.go((12300, 2900), 236).stay(250, wobble=220)
        ej.go(_camp("blue_krugs"), 275).stay(288, wobble=140)
        ej.go((9800, 5600), 302).go(_camp("red_wolves"), 318).stay(330, wobble=140)
        ej.go(_camp("red_raptors"), 346).stay(366, wobble=150)
        ej.go(_camp("dragon"), 381).stay(394, wobble=150).go((9000, 6500), max(L, 421))
        self._add("Adverse#EUW", "LeeSin", "red", "JUNGLE", ej)

        # --- Laners
        top_b = _laner(BLUE_F, (1500, 12000), L, phase=0.3)
        top_r = _laner(RED_F, (2500, 13100), 232, phase=1.7)
        top_r.die(232, 244, RED_F).go((2500, 13100), 300)
        t = 300.0
        k = 0
        while t < L:
            t += 9.0
            top_r.go((2500 + 250 * math.sin(k), 13100 + 200 * math.cos(k * 0.8)), t)
            k += 1
        self._add("TopBleu#1", "Garen", "blue", "TOP", top_b)
        self._add("TopRouge#1", "Darius", "red", "TOP", top_r)
        # Le mid bleu meurt juste après moi, puis revient sur sa lane.
        mid_b = _laner(BLUE_F, (6900, 6950), 368, phase=2.1)
        mid_b.die(368, 383, BLUE_F).go((6900, 6950), 405)
        t, k = 405.0, 0
        while t < L:
            t += 9.0
            mid_b.go((6900 + 250 * math.sin(k), 6950 + 200 * math.cos(k * 0.8)), t)
            k += 1
        self._add("MidBleu#1", "Ahri", "blue", "MIDDLE", mid_b)
        self._add("MidRouge#1", "Zed", "red", "MIDDLE", _laner(RED_F, (7950, 8000), L, phase=0.9))
        self._add("AdcBleu#1", "Jinx", "blue", "BOTTOM", _laner(BLUE_F, (11900, 1500), L, phase=1.2))
        self._add("SupBleu#1", "Thresh", "blue", "UTILITY", _laner(BLUE_F, (12300, 1900), L, phase=2.9))
        self._add("AdcRouge#1", "Caitlyn", "red", "BOTTOM", _laner(RED_F, (13100, 2700), L, phase=0.2))
        self._add("SupRouge#1", "Lulu", "red", "UTILITY", _laner(RED_F, (12700, 2600), L, phase=3.3))

    #: éliminations de la partie scénarisée (heure, tueur, victime, assistants)
    KILLS = [
        {"t": 232.0, "killer": "Garen", "victim": "Darius", "assisters": ["Evelynn"]},
        {"t": 362.0, "killer": "LeeSin", "victim": "Evelynn", "assisters": ["Zed"]},
        {"t": 368.0, "killer": "Zed", "victim": "Ahri", "assisters": []},
    ]
    #: objectifs pris et bâtiments détruits (index : rang du bâtiment dans locate.STRUCTURES)
    OBJECTIVES = [{"t": 390.0, "type": "Dragon", "subtype": "Fire", "killer": "LeeSin", "assisters": []}]
    BUILDINGS = [{"t": 400.0, "team": "blue", "lane": "mid", "tier": "outer", "index": 1, "killer": "Zed"}]
    GAME_ID = 7000000042

    #: achats (heure, objet) ; tout le monde prend en plus une balise et une potion au départ
    PURCHASES = {
        "Evelynn": [(4, 1101), (377, 1026), (377, 1052), (377, 1001)],
        "LeeSin": [(4, 1102)],
        "Garen": [(4, 1054)], "Darius": [(4, 1055), (245, 1036), (245, 1001)],
        "Ahri": [(4, 1056), (384, 1026), (384, 1001)], "Zed": [(4, 1055)],
        "Jinx": [(4, 1055)], "Caitlyn": [(4, 1055)],
        "Thresh": [(4, 3865)], "Lulu": [(4, 3865)],
    }
    #: fin de chaque camp fait par les junglers (4 sbires de jungle et 100 po par camp)
    JUNGLE_CLEARS = {
        "Evelynn": [70, 93, 116, 143, 164, 183, 206, 274, 302],
        "LeeSin": [69, 90, 111, 139, 161, 183, 226, 288, 330, 366, 390],
    }
    _LEVELS = {"JUNGLE": [92, 141, 184, 262, 372], "TOP": [100, 160, 215, 300, 385],
               "MIDDLE": [100, 160, 215, 300, 385], "BOTTOM": [115, 195, 275, 365], "UTILITY": [115, 195, 275, 365]}
    _XP = [0, 280, 660, 1140, 1720, 2400, 3180, 4060]
    _CS_RATE = {"TOP": 6.6, "MIDDLE": 6.9, "BOTTOM": 6.3, "UTILITY": 0.8}

    def positions(self, t: float) -> dict[str, tuple[float, float] | None]:
        return {p["champion"]: p["path"].at(t) for p in self.players}

    def player(self, champion: str) -> dict:
        return next(p for p in self.players if p["champion"] == champion)

    # --- ce que le jeu saurait de chaque joueur à l'instant t
    def _level_marks(self, champion: str) -> list[float]:
        # Le jungler rouge prend de l'avance : il passe ses niveaux un peu plus tôt.
        shift = (-4, -4, -6, -20, -40) if champion == "LeeSin" else (0, 0, 0, 0, 0)
        return [m + shift[i % 5] for i, m in enumerate(self._LEVELS[self.player(champion)["position"]])]

    def level(self, champion: str, t: float) -> int:
        return 1 + sum(1 for m in self._level_marks(champion) if t >= m)

    def xp(self, champion: str, t: float) -> int:
        marks = [0] + self._level_marks(champion)
        lv = self.level(champion, t)
        lo, hi = self._XP[lv - 1], self._XP[lv]
        if lv - 1 >= len(marks) - 1:
            return lo
        a, b = marks[lv - 1], marks[lv]
        return int(lo + (hi - lo) * max(0.0, min(1.0, (t - a) / max(1.0, b - a))))

    def creeps(self, champion: str, t: float) -> tuple[int, int]:
        """(sbires de lane, sbires de jungle)."""
        role = self.player(champion)["position"]
        if role == "JUNGLE":
            return 0, 4 * sum(1 for c in self.JUNGLE_CLEARS.get(champion, []) if t >= c)
        dead = sum(max(0.0, min(t, h1) - h0) for h0, h1 in self.player(champion)["path"].hidden if t > h0)
        return int(max(0.0, t - 95 - dead) / 60.0 * self._CS_RATE[role]), 0

    def kda(self, champion: str, t: float) -> tuple[int, int, int]:
        done = [k for k in self.KILLS if k["t"] <= t]
        return (sum(1 for k in done if k["killer"] == champion), sum(1 for k in done if k["victim"] == champion),
                sum(1 for k in done if champion in k["assisters"]))

    def purchases(self, champion: str) -> list[tuple[float, int]]:
        return [(4.0, 3340), (4.0, 2003)] + [(float(t), i) for t, i in self.PURCHASES.get(champion, [])]

    def gold(self, champion: str, t: float) -> tuple[int, int]:
        """(or gagné depuis le début, or pas encore dépensé)."""
        minions, jungle = self.creeps(champion, t)
        kills, _deaths, assists = self.kda(champion, t)
        total = 500 + max(0.0, t - 65) * 2.04 + minions * 21 + jungle * 25 + kills * 300 + assists * 150
        total += sum(250 for b in self.BUILDINGS if b["killer"] == champion and t >= b["t"])
        spent = sum(ITEMS[i]["total"] for when, i in self.purchases(champion) if when <= t)
        return int(total), int(total) - spent

    def items(self, champion: str, t: float) -> list[int]:
        """Objets en inventaire (la potion du départ est bue au bout d'une minute et demie)."""
        return [i for when, i in self.purchases(champion) if when <= t and not (i == 2003 and t >= 95)]

    def final_stats(self, champion: str) -> dict:
        t = self.length
        p = self.player(champion)
        minions, jungle = self.creeps(champion, t)
        kills, deaths, assists = self.kda(champion, t)
        total, left = self.gold(champion, t)
        dead = sum(h1 - h0 for h0, h1 in p["path"].hidden)
        return {"kills": kills, "deaths": deaths, "assists": assists, "cs": minions + jungle, "minions": minions,
                "jungle_cs": jungle, "gold": total, "gold_spent": total - left, "level": self.level(champion, t),
                "items": self.items(champion, t), "win": p["team"] == "red", "time_dead": int(dead),
                "damage_champions": 900 + 700 * kills + 350 * assists + 40 * minions // 10,
                "damage_objectives": 5200 if champion == "LeeSin" else (1400 if champion == "Zed" else 300),
                "damage_total": 9000 + 150 * (minions + jungle), "damage_turrets": 0, "wards_killed": 0,
                "jungle_cs_own": jungle, "jungle_cs_enemy": 0, "multikill": min(kills, 2), "spree": kills,
                "damage_physical": 0, "damage_magic": 900 + 700 * kills + 350 * assists + 40 * minions // 10,
                "damage_true": 0, "dragons": 1 if champion == "LeeSin" else 0, "barons": 0, "heralds": 0,
                "vision": 4 + (6 if p["position"] == "UTILITY" else 0), "wards_placed": 2, "control_wards": 0,
                "cc_time": 6 + 3 * assists, "mitigated": 2400, "damage_taken": 5000 + 800 * deaths,
                "heal_team": 1500 if p["position"] == "UTILITY" else 0,
                "shield_team": 900 if p["position"] == "UTILITY" else 0}

    def metadata(self) -> dict:
        """Ce que renverrait la lecture du fichier .rofl de cette partie."""
        return {
            "game_length": self.length,
            "game_version": "16.24.1",
            "game_id": self.GAME_ID,
            "players": [
                dict({"name": p["name"], "champion": p["champion"], "team": p["team"],
                      "position": p["position"], "me": p["me"], "runes": _runes(i)}, **self.final_stats(p["champion"]))
                for i, p in enumerate(self.players)
            ],
        }


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------

def synthetic_portrait(name: str, size: int = 120) -> np.ndarray:
    """Un faux portrait de champion, distinct pour chaque nom (BGR)."""
    seed = int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    base = rng.integers(40, 200, size=3)
    img = np.zeros((size, size, 3), np.uint8)
    yy, xx = np.mgrid[0:size, 0:size]
    g = (xx * rng.uniform(-1, 1) + yy * rng.uniform(-1, 1)) / size
    for c in range(3):
        img[:, :, c] = np.clip(base[c] + 60 * g, 0, 255)
    for _ in range(7):
        color = tuple(int(v) for v in rng.integers(20, 255, size=3))
        center = (int(rng.integers(15, size - 15)), int(rng.integers(15, size - 15)))
        axes = (int(rng.integers(8, 38)), int(rng.integers(8, 38)))
        cv2.ellipse(img, center, axes, float(rng.uniform(0, 180)), 0, 360, color, -1, cv2.LINE_AA)
    for _ in range(4):
        color = tuple(int(v) for v in rng.integers(0, 255, size=3))
        p1 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        p2 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        cv2.line(img, p1, p2, color, int(rng.integers(2, 6)), cv2.LINE_AA)
    return cv2.GaussianBlur(img, (3, 3), 0)


def make_map_art(size: int = 512) -> np.ndarray:
    """Un fond de carte schématique (lanes, rivière, bases), en BGR."""
    rng = np.random.default_rng(11)
    img = np.zeros((size, size, 3), np.uint8)
    img[:] = (45, 62, 38)
    # texture de jungle
    for _ in range(260):
        c = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        shade = int(rng.integers(-14, 14))
        cv2.circle(img, c, int(rng.integers(4, 22)), (45 + shade, 62 + shade, 38 + shade), -1, cv2.LINE_AA)

    def P(x, y):
        u, v = carte.game_to_px(x, y, size, size)
        return int(round(u)), int(round(v))

    # rivière
    river = [(1700, 13200), (4300, 10600), (6300, 8600), (7400, 7450), (8600, 6300),
             (10600, 4300), (13200, 1700)]
    pts = np.array([P(*p) for p in river], np.int32)
    cv2.polylines(img, [pts], False, (120, 82, 40), max(2, int(size * 0.045)), cv2.LINE_AA)
    # fosses
    for cid in ("dragon", "baron"):
        c = carte.camp_by_id(cid)
        cv2.circle(img, P(c["x"], c["y"]), int(size * 0.035), (105, 70, 45), -1, cv2.LINE_AA)
    # lanes
    for name, lane in carte.LANES.items():
        full = [(700, 700)] + list(lane) + [(14100, 14100)] if name == "mid" else list(lane)
        if name == "top":
            full = [(900, 1500)] + full + [(13200, 13700)]
        if name == "bot":
            full = [(1500, 900)] + full + [(13700, 13200)]
        pts = np.array([P(*p) for p in full], np.int32)
        cv2.polylines(img, [pts], False, (88, 118, 128), max(2, int(size * 0.038)), cv2.LINE_AA)
    # bases
    cv2.circle(img, P(1200, 1200), int(size * 0.17), (120, 104, 70), -1, cv2.LINE_AA)
    cv2.circle(img, P(13600, 13700), int(size * 0.17), (70, 80, 125), -1, cv2.LINE_AA)
    # camps (petits repères fixes)
    for c in carte.load_camps():
        if c["kind"] in ("camp", "buff"):
            cv2.circle(img, P(c["x"], c["y"]), max(2, int(size * 0.012)), (60, 90, 70), -1, cv2.LINE_AA)
    noise = rng.normal(0, 3.0, img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return cv2.GaussianBlur(img, (3, 3), 0)


TEAM_RING = {"blue": (235, 160, 60), "red": (60, 60, 225)}  # BGR


class Renderer:
    def __init__(self, game: SimGame, minimap_px: int = 560, icon_frac: float = 0.085,
                 icon_zoom: float = 0.9, noise: float = 3.0, clutter: bool = True):
        self.game = game
        self.size = int(minimap_px)
        self.icon_d = max(8, int(round(icon_frac * self.size)))
        self.icon_zoom = icon_zoom
        self.noise = noise
        self.clutter = clutter
        self.art = cv2.resize(make_map_art(512), (self.size, self.size), interpolation=cv2.INTER_AREA)
        self.portraits = {p["champion"]: synthetic_portrait(p["champion"]) for p in game.players}
        self._icons = {p["champion"]: self._make_icon(p) for p in game.players}

    def _make_icon(self, player) -> tuple[np.ndarray, np.ndarray]:
        d = self.icon_d
        src = self.portraits[player["champion"]]
        s = src.shape[0]
        k = int(round(s * self.icon_zoom))
        o = (s - k) // 2
        crop = cv2.resize(src[o:o + k, o:o + k], (d, d), interpolation=cv2.INTER_AREA)
        icon = crop.copy()
        cv2.circle(icon, (d // 2, d // 2), d // 2 - 1, TEAM_RING[player["team"]], max(2, d // 14), cv2.LINE_AA)
        mask = np.zeros((d, d), np.float32)
        cv2.circle(mask, (d // 2, d // 2), d // 2, 1.0, -1, cv2.LINE_AA)
        return icon, mask

    def minimap(self, t: float) -> np.ndarray:
        img = self.art.copy()
        rng = np.random.default_rng(int(t * 10) + 5)
        S = self.size
        if self.clutter:
            # sbires
            for lane in carte.LANES.values():
                for _ in range(5):
                    i = int(rng.integers(0, len(lane) - 1))
                    k = rng.uniform()
                    x = lane[i][0] + k * (lane[i + 1][0] - lane[i][0])
                    y = lane[i][1] + k * (lane[i + 1][1] - lane[i][1])
                    u, v = carte.game_to_px(x, y, S, S)
                    col = (230, 170, 80) if rng.uniform() < 0.5 else (70, 70, 230)
                    cv2.circle(img, (int(u), int(v)), max(1, S // 220), col, -1, cv2.LINE_AA)
            # cadre de la caméra
            cx, cy = int(rng.integers(S // 5, 4 * S // 5)), int(rng.integers(S // 5, 4 * S // 5))
            cv2.rectangle(img, (cx - S // 9, cy - S // 14), (cx + S // 9, cy + S // 14), (235, 235, 235), 1)
        # bâtiments des deux équipes (ils servent à repérer la minimap à l'écran)
        half = max(3, int(S * 0.016))
        gone = {(b["team"], b["index"]) for b in self.game.BUILDINGS if t >= b["t"]}
        for team, places in STRUCTURES.items():
            for k, (x, y) in enumerate(places):
                if (team, k) in gone:
                    continue                      # bâtiment détruit : son icône disparaît de la minimap
                u, v = carte.game_to_px(x, y, S, S)
                pts = np.array([[u - half, v - half], [u + half, v - half], [u + half, v + half * 0.4],
                                [u, v + half * 1.3], [u - half, v + half * 0.4]], np.int32)
                cv2.fillPoly(img, [pts], TEAM_RING[team], cv2.LINE_AA)
        pos = self.game.positions(t)
        d = self.icon_d
        for p in self.game.players:
            xy = pos[p["champion"]]
            if xy is None:
                continue
            u, v = carte.game_to_px(xy[0], xy[1], S, S)
            x0, y0 = int(round(u - d / 2)), int(round(v - d / 2))
            icon, mask = self._icons[p["champion"]]
            ax0, ay0 = max(0, x0), max(0, y0)
            ax1, ay1 = min(S, x0 + d), min(S, y0 + d)
            if ax1 <= ax0 or ay1 <= ay0:
                continue
            sub = img[ay0:ay1, ax0:ax1].astype(np.float32)
            ic = icon[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0].astype(np.float32)
            m = mask[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0][:, :, None]
            img[ay0:ay1, ax0:ax1] = (sub * (1 - m) + ic * m).astype(np.uint8)
        if self.clutter and rng.uniform() < 0.15:
            # un ping qui peut recouvrir une icône
            c = (int(rng.integers(0, S)), int(rng.integers(0, S)))
            cv2.circle(img, c, d // 2, (40, 220, 240), 2, cv2.LINE_AA)
        if self.noise:
            img = np.clip(img.astype(np.float32) + rng.normal(0, self.noise, img.shape), 0, 255).astype(np.uint8)
        return img


class SimScreen:
    """Un faux écran Retina : 1440x900 points, 2 pixels par point, minimap en bas à droite."""

    def __init__(self, game: SimGame, scale: int = 2, points=(1440, 900), minimap_points: int = 280,
                 margin_points: int = 8, **render_kw):
        self.scale = scale
        self.points = points
        self.renderer = Renderer(game, minimap_px=minimap_points * scale, **render_kw)
        W, H = points[0] * scale, points[1] * scale
        rng = np.random.default_rng(3)
        bg = np.zeros((H, W, 3), np.uint8)
        yy = np.linspace(0, 1, H)[:, None]
        bg[:] = (np.stack([30 + 40 * yy, 45 + 50 * yy, 35 + 30 * yy], axis=-1) * np.ones((1, W, 1))).astype(np.uint8)
        for _ in range(400):
            c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
            col = tuple(int(v) for v in rng.integers(20, 140, size=3))
            cv2.circle(bg, c, int(rng.integers(6, 60)), col, -1, cv2.LINE_AA)
        bg = cv2.GaussianBlur(bg, (9, 9), 0)
        # barre d'interface avec des portraits (leurres)
        x = 40 * scale
        for p in game.players:
            ph = cv2.resize(self.renderer.portraits[p["champion"]], (44 * scale, 44 * scale))
            bg[H - 60 * scale:H - 16 * scale, x:x + 44 * scale] = ph
            x += 52 * scale
        self.background = bg
        m = minimap_points * scale
        self.minimap_rect_px = (W - m - margin_points * scale, H - m - margin_points * scale, m, m)

    def frame(self, t: float, minimap: bool = True) -> np.ndarray:
        img = self.background.copy()
        if minimap:                      # le jeu peut masquer sa minimap (réglage « interfaceMinimap »)
            x, y, w, h = self.minimap_rect_px
            img[y:y + h, x:x + w] = self.renderer.minimap(t)
        return img


# ---------------------------------------------------------------------------
# Fausse API de replay
# ---------------------------------------------------------------------------

class SimClock:
    def __init__(self, length: float):
        self.length = float(length)
        self._time = 0.0
        self._wall = time.monotonic()
        self.speed = 1.0
        self.paused = False
        self.lock = threading.Lock()

    def now(self) -> float:
        with self.lock:
            return self._now()

    def _now(self) -> float:
        if self.paused:
            return self._time
        t = self._time + (time.monotonic() - self._wall) * self.speed
        if t >= self.length:
            self._time, self.paused = self.length, True
            return self.length
        return t

    def update(self, data: dict):
        with self.lock:
            cur = self._now()
            self._time, self._wall = cur, time.monotonic()
            if "time" in data:
                self._time = max(0.0, min(self.length, float(data["time"])))
            if "speed" in data:
                self.speed = float(data["speed"])
            if "paused" in data:
                self.paused = bool(data["paused"])

    def state(self) -> dict:
        with self.lock:
            return {"length": self.length, "paused": self.paused, "seeking": False,
                    "speed": self.speed, "time": self._now()}


TURRET_NAMES = {("top", "outer"): "L_03", ("top", "inner"): "L_02", ("top", "base"): "L_01",
                ("mid", "outer"): "C_05", ("mid", "inner"): "C_04", ("mid", "base"): "C_03",
                ("bot", "outer"): "R_03", ("bot", "inner"): "R_02", ("bot", "base"): "R_01"}


def live_payload(game: SimGame, t: float) -> dict:
    """Ce que renverrait /liveclientdata/allgamedata à l'instant t (mêmes champs que le jeu)."""
    names = {p["champion"]: p["name"].split("#")[0] for p in game.players}
    raw: list[tuple[float, dict]] = [(0.0, {"EventName": "GameStart"})]
    for k in game.KILLS:
        raw.append((k["t"], {"EventName": "ChampionKill", "KillerName": names[k["killer"]],
                             "VictimName": names[k["victim"]], "Assisters": [names[a] for a in k["assisters"]]}))
    for o in game.OBJECTIVES:
        raw.append((o["t"], {"EventName": o["type"] + "Kill", "DragonType": o.get("subtype", ""), "Stolen": "False",
                             "KillerName": names[o["killer"]], "Assisters": [names[a] for a in o["assisters"]]}))
    for b in game.BUILDINGS:
        turret = "Turret_T%d_%s_A" % (1 if b["team"] == "blue" else 2, TURRET_NAMES[(b["lane"], b["tier"])])
        raw.append((b["t"], {"EventName": "TurretKilled", "TurretKilled": turret,
                             "KillerName": names[b["killer"]], "Assisters": []}))
    events = []
    for when, e in sorted(raw, key=lambda r: r[0]):
        if when <= t:
            events.append(dict(e, EventID=len(events), EventTime=when))
    players = []
    for p in game.players:
        champ = p["champion"]
        minions, jungle = game.creeps(champ, t)
        kills, deaths, assists = game.kda(champ, t)
        hidden = next(((h0, h1) for h0, h1 in p["path"].hidden if h0 <= t < h1), None)
        items = []
        for slot, item_id in enumerate(game.items(champ, t)):
            items.append({"itemID": item_id, "displayName": ITEMS[item_id]["name"], "count": 1, "slot": slot,
                          "price": ITEMS[item_id]["total"], "canUse": False, "consumable": ITEMS[item_id]["consumable"]})
        players.append({
            "championName": champ, "riotId": p["name"], "riotIdGameName": names[champ],
            "rawChampionName": "game_character_displayname_" + champ,
            "team": "ORDER" if p["team"] == "blue" else "CHAOS", "position": p["position"],
            "level": game.level(champ, t), "isDead": hidden is not None,
            "respawnTimer": round(hidden[1] - t, 1) if hidden else 0.0, "items": items,
            "scores": {"creepScore": minions + jungle, "kills": kills, "deaths": deaths, "assists": assists,
                       "wardScore": round(t / 120.0, 1)}})
    return {"activePlayer": {"error": "Spectator mode doesn't currently support this feature"},
            "allPlayers": players, "events": {"Events": events},
            "gameData": {"gameTime": t, "mapName": "Map11", "gameMode": "CLASSIC"}}


def client_game(game: SimGame) -> dict:
    """Le résumé de la partie tel que le client le sert (/lol-match-history/v1/games/…)."""
    identities, participants = [], []
    for i, p in enumerate(game.players):
        st = game.final_stats(p["champion"])
        stats = {"kills": st["kills"], "deaths": st["deaths"], "assists": st["assists"], "goldEarned": st["gold"],
                 "goldSpent": st["gold_spent"], "champLevel": st["level"], "totalMinionsKilled": st["minions"],
                 "neutralMinionsKilled": st["jungle_cs"], "win": st["win"], "visionScore": st["vision"],
                 "totalDamageDealtToChampions": st["damage_champions"],
                 "damageDealtToObjectives": st["damage_objectives"], "wardsPlaced": st["wards_placed"],
                 "visionWardsBoughtInGame": st["control_wards"]}
        for slot in range(7):
            stats["item%d" % slot] = st["items"][slot] if slot < len(st["items"]) else 0
        name, _, tag = p["name"].partition("#")
        identities.append({"participantId": i + 1, "player": {
            "gameName": name, "tagLine": tag, "summonerName": name, "puuid": "puuid-simule-%d" % i,
            "accountId": 1000 + i, "summonerId": 2000 + i, "profileIcon": 7, "platformId": "SIM1"}})
        participants.append({"participantId": i + 1, "teamId": 100 if p["team"] == "blue" else 200,
                             "championId": CHAMPION_KEYS[p["champion"]], "stats": stats,
                             "timeline": {"lane": p["position"], "participantId": i + 1}})
    return {"gameId": game.GAME_ID, "gameDuration": int(game.length), "gameVersion": "16.24.1", "mapId": 11,
            "queueId": 420, "gameMode": "CLASSIC", "participantIdentities": identities, "participants": participants,
            "teams": [{"teamId": 100, "win": "Fail"}, {"teamId": 200, "win": "Win"}]}


def client_timeline(game: SimGame) -> dict:
    """La chronologie telle que le client la sert : une image par minute, et les événements entre deux images."""
    ids = {p["champion"]: i + 1 for i, p in enumerate(game.players)}
    events: list[dict] = []
    for p in game.players:
        for when, item_id in game.purchases(p["champion"]):
            events.append({"type": "ITEM_PURCHASED", "timestamp": int(when * 1000),
                           "participantId": ids[p["champion"]], "itemId": item_id})
    for k in game.KILLS:
        x, y = game.player(k["victim"])["path"].at(k["t"] - 0.1)
        events.append({"type": "CHAMPION_KILL", "timestamp": int(k["t"] * 1000), "killerId": ids[k["killer"]],
                       "victimId": ids[k["victim"]], "assistingParticipantIds": [ids[a] for a in k["assisters"]],
                       "position": {"x": int(x), "y": int(y)}})
    for o in game.OBJECTIVES:
        pit = carte.camp_by_id("dragon" if o["type"] == "Dragon" else "baron")
        events.append({"type": "ELITE_MONSTER_KILL", "timestamp": int(o["t"] * 1000), "killerId": ids[o["killer"]],
                       "monsterType": {"Dragon": "DRAGON", "Baron": "BARON_NASHOR", "Herald": "RIFTHERALD"}[o["type"]],
                       "monsterSubType": (o.get("subtype", "") + "_DRAGON").upper(),
                       "position": {"x": pit["x"], "y": pit["y"]}})
    for b in game.BUILDINGS:
        x, y = STRUCTURES[b["team"]][b["index"]]
        events.append({"type": "BUILDING_KILL", "timestamp": int(b["t"] * 1000), "killerId": ids[b["killer"]],
                       "teamId": 100 if b["team"] == "blue" else 200, "buildingType": "TOWER_BUILDING",
                       "laneType": b["lane"].upper() + "_LANE", "towerType": b["tier"].upper() + "_TURRET",
                       "assistingParticipantIds": [], "position": {"x": x, "y": y}})
    marks = list(range(0, int(game.length) + 1, 60))
    if marks[-1] < game.length:
        marks.append(int(game.length))
    frames = []
    for n, t in enumerate(marks):
        since = marks[n - 1] if n else -1
        frame = {"timestamp": t * 1000, "participantFrames": {}, "events": sorted(
            (e for e in events if since * 1000 < e["timestamp"] <= t * 1000), key=lambda e: e["timestamp"])}
        for p in game.players:
            champ = p["champion"]
            total, left = game.gold(champ, t)
            minions, jungle = game.creeps(champ, t)
            pos = p["path"].at(float(t)) or carte.FOUNTAIN[p["team"]]
            frame["participantFrames"][str(ids[champ])] = {
                "participantId": ids[champ], "totalGold": total, "currentGold": left, "xp": game.xp(champ, t),
                "level": game.level(champ, t), "minionsKilled": minions, "jungleMinionsKilled": jungle,
                "position": {"x": int(pos[0]), "y": int(pos[1])}}
        frames.append(frame)
    return {"frames": frames}


class SimClientServer:
    """Imite l'interface locale du client League of Legends (historique d'une partie), avec son mot de passe."""

    def __init__(self, game: SimGame, password: str = "mot-de-passe-simule"):
        import base64
        self.game = game
        self.password = password
        expected = "Basic " + base64.b64encode(("riot:" + password).encode()).decode()
        outer = self
        self.requests: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                outer.requests.append(self.path)
                if self.headers.get("Authorization") != expected:
                    return self._send(401, {"errorCode": "RPC_ERROR", "message": "Unauthorized"})
                if self.path == "/lol-match-history/v1/games/%d" % outer.game.GAME_ID:
                    return self._send(200, client_game(outer.game))
                if self.path == "/lol-match-history/v1/game-timelines/%d" % outer.game.GAME_ID:
                    return self._send(200, client_timeline(outer.game))
                if self.path == "/lol-summoner/v1/current-summoner":
                    me = next(p for p in outer.game.players if p["me"])
                    return self._send(200, {"gameName": me["name"].split("#")[0], "tagLine": "EUW", "accountId": 1000, "puuid": "x"})
                if self.path.startswith("/lol-match-history/v1/products/lol/current-summoner/matches"):
                    mine = {"gameId": outer.game.GAME_ID, "gameDuration": int(outer.game.length)}
                    other = {"gameId": outer.game.GAME_ID - 1, "gameDuration": int(outer.game.length) + 900}
                    return self._send(200, {"accountId": 1000, "games": {"gameCount": 2, "games": [other, mine]}})
                self._send(404, {"errorCode": "RESOURCE_NOT_FOUND"})

        self.httpd = LocalServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def lockfile(self) -> str:
        """Le contenu du fichier que le client écrit à son lancement."""
        return "LeagueClient:%d:%d:%s:http" % (os.getpid(), self.port, self.password)

    def start(self) -> "SimClientServer":
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class SimApiServer:
    """Imite /replay/* et /liveclientdata/* sur 127.0.0.1.

    En HTTP simple par défaut ; avec `tls=(certificat, clé)`, en HTTPS avec un certificat
    auto-signé, comme le fait le jeu.
    """

    def __init__(self, game: SimGame, live_ok: bool = False, tls: tuple | None = None):
        self.game = game
        self.clock = SimClock(game.length)
        self.render = {"fogOfWar": True, "interfaceAll": True, "interfaceMinimap": True,
                       "selectionName": "", "cameraAttached": False}
        self.hand: dict | None = None               # le joueur choisi à la main dans la liste du replay
        self.picks_after: float | None = None       # la personne choisit son champion au début, après ce temps
        self._since: float | None = None
        self._camera = (7400.0, 7400.0)
        self.render_posts: list[dict] = []          # ce que l'appli a demandé de changer à l'affichage
        self.render_frozen = False                  # vrai : le jeu ignore ces demandes
        self.live_ok = live_ok
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n) or b"{}") if n else {}

            def do_GET(self):
                if self.path == "/replay/playback":
                    return self._send(200, outer.clock.state())
                if self.path == "/replay/render":
                    outer._pick_later()
                    return self._send(200, dict(outer.render, cameraPosition=outer.camera()))
                if self.path == "/replay/game":
                    return self._send(200, {"processID": os.getpid()})
                if self.path.startswith("/liveclientdata/allgamedata"):
                    if not outer.live_ok:
                        return self._send(404, {"errorCode": "RESOURCE_NOT_FOUND"})
                    return self._send(200, live_payload(outer.game, outer.clock.now()))
                self._send(404, {"errorCode": "RESOURCE_NOT_FOUND"})

            def do_POST(self):
                data = self._body()
                if self.path == "/replay/playback":
                    outer.clock.update(data)
                    if "time" in data:              # comme le vrai jeu : un saut dans le temps efface le joueur choisi
                        outer.choose(None)
                        outer._since = None
                    return self._send(200, outer.clock.state())
                if self.path == "/replay/render":
                    outer.render_posts.append(dict(data))
                    if not outer.render_frozen:
                        outer.render.update(data)
                    return self._send(200, outer.render)
                self._send(404, {"errorCode": "RESOURCE_NOT_FOUND"})

        self.httpd = LocalServer(("127.0.0.1", 0), Handler)
        scheme = "http"
        if tls:
            import ssl
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(tls[0], tls[1])
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
            scheme = "https"
        self.port = self.httpd.server_address[1]
        self.base_url = f"{scheme}://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def camera(self) -> dict:
        """Où regarde la caméra. Comme dans le vrai jeu, un nom écrit par l'API ne la fait pas bouger : seul le choix fait
        à la main compte."""
        if self.hand:
            self._camera = self.hand["path"].at(self.clock.now()) or self._camera
        return {"x": self._camera[0], "y": 1900.0, "z": self._camera[1]}

    def choose(self, player: dict | None) -> None:
        """Ce que fait un clic dans la liste de la caméra, en bas à gauche du replay."""
        self.hand = player
        self.render["selectionName"] = player["name"].split("#")[0] if player else ""
        if player:
            self.render["cameraAttached"] = True

    def _pick_later(self) -> None:
        state = self.clock.state()
        if self.picks_after is None or self.hand or state["paused"] or state["speed"] != 1.0:
            self._since = None
            return
        self._since = self._since or time.monotonic()
        if time.monotonic() - self._since >= self.picks_after:
            self.choose(next(p for p in self.game.players if p["me"]))

    def start(self) -> "SimApiServer":
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class SimCapturer:
    """Faux écran branché sur l'horloge du faux replay.

    `render` : les réglages d'affichage du faux jeu (SimApiServer.render) ; s'il masque sa minimap, elle
    disparaît de l'écran, comme dans le vrai jeu.
    `other` : l'image fixe d'un second écran de même taille, posé à côté. Avec `game_main` faux, c'est ce
    second écran qui est l'écran principal (listé en premier, origine 0,0) et le jeu est sur l'écran de
    gauche, aux coordonnées négatives.
    """

    name = "simulation"

    def __init__(self, screen: SimScreen, clock: SimClock, render: dict | None = None,
                 other: np.ndarray | None = None, game_main: bool = True):
        self.screen = screen
        self.clock = clock
        self.render = render
        self.other = other
        w, h = screen.points
        game = {"left": 0, "top": 0, "width": w, "height": h}
        if other is None:
            self._monitors = [game]
        elif game_main:
            self._monitors = [game, {"left": -w, "top": 0, "width": w, "height": h}]
        else:
            self._monitors = [{"left": 0, "top": 0, "width": w, "height": h}, dict(game, left=-w)]
        self.game_monitor = self._monitors[0] if (other is None or game_main) else self._monitors[1]

    def monitors(self) -> list[dict]:
        return [dict(m) for m in self._monitors]

    def _minimap_shown(self) -> bool:
        r = self.render or {}
        return r.get("interfaceMinimap") is not False and r.get("interfaceAll") is not False

    def other_image(self) -> np.ndarray:
        return self.other

    def grab(self, region: dict) -> np.ndarray:
        g = self.game_monitor
        on_game = g["left"] <= region["left"] < g["left"] + g["width"]
        if on_game:
            img, origin = self.screen.frame(self.clock.now(), minimap=self._minimap_shown()), g["left"]
        else:
            img = self.other_image()
            origin = [m for m in self._monitors if m is not g][0]["left"]
        s = img.shape[1] / float(self.screen.points[0])            # pixels par point de cet écran
        x0, y0 = int((region["left"] - origin) * s), int(region["top"] * s)
        x1, y1 = x0 + int(region["width"] * s), y0 + int(region["height"] * s)
        return img[max(0, y0):y1, max(0, x0):x1].copy()

    def close(self):
        pass
