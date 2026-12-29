"""Géométrie de la Faille de l'invocateur : coordonnées, camps, lanes et zones.

Toutes les positions sont en unités de jeu (celles de l'API Riot) : x vers la
droite, y vers le haut, la base bleue en bas à gauche.
"""
from __future__ import annotations

import json
import math
import os

# Étendue de la carte (carte 11) en unités de jeu.
MAP_MIN = (-120.0, -120.0)
MAP_MAX = (14870.0, 14980.0)
MAP_W = MAP_MAX[0] - MAP_MIN[0]
MAP_H = MAP_MAX[1] - MAP_MIN[1]

# Centre des fontaines (point de réapparition).
FOUNTAIN = {"blue": (400.0, 460.0), "red": (14340.0, 14390.0)}

# Tracé des lanes hors des bases (suit les tourelles).
LANES = {
    "top": [(1169, 4287), (1512, 6699), (981, 10441), (1800, 12800),
            (4318, 13875), (7943, 13411), (10481, 13650)],
    "mid": [(3651, 3696), (5048, 4812), (5846, 6396), (7400, 7450),
            (8955, 8510), (9767, 10113), (11134, 11207)],
    "bot": [(4281, 1253), (6919, 1483), (10504, 1029), (12900, 2000),
            (13866, 4505), (13327, 8226), (13624, 10572)],
}
LANE_HALF_WIDTH = 900.0
RIVER_CENTER = 14900.0      # la rivière suit à peu près x + y = 14900
RIVER_HALF_BAND = 1500.0    # demi-largeur, mesurée sur x + y
BASE_SIZE = 4700.0

LANE_NAMES = {"top": "top", "mid": "mid", "bot": "bot"}

ZONE_LABELS = {
    "base_blue": "Base bleue",
    "base_red": "Base rouge",
    "top": "Top lane",
    "mid": "Mid lane",
    "bot": "Bot lane",
    "river_top": "Rivière haute",
    "river_bot": "Rivière basse",
    "jungle_blue_top": "Jungle bleue, côté top",
    "jungle_blue_bot": "Jungle bleue, côté bot",
    "jungle_red_top": "Jungle rouge, côté top",
    "jungle_red_bot": "Jungle rouge, côté bot",
}


def px_to_game(u: float, v: float, w: float, h: float) -> tuple[float, float]:
    """Pixel de la minimap (origine en haut à gauche) vers unités de jeu."""
    x = MAP_MIN[0] + (u / w) * MAP_W
    y = MAP_MIN[1] + (1.0 - v / h) * MAP_H
    return x, y


def game_to_px(x: float, y: float, w: float, h: float) -> tuple[float, float]:
    """Unités de jeu vers pixel de la minimap."""
    u = (x - MAP_MIN[0]) / MAP_W * w
    v = (1.0 - (y - MAP_MIN[1]) / MAP_H) * h
    return u, v


def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _dist_point_segment(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    den = dx * dx + dy * dy
    if den <= 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def dist_to_lane(p: tuple[float, float], lane: str) -> float:
    pts = LANES[lane]
    return min(_dist_point_segment(p, pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def in_base(p: tuple[float, float]) -> str | None:
    x, y = p
    if x < BASE_SIZE and y < BASE_SIZE and x + y < 7700:
        return "blue"
    rx, ry = MAP_MAX[0] - 50 - x, MAP_MAX[1] - 100 - y
    if rx < BASE_SIZE and ry < BASE_SIZE and rx + ry < 7700:
        return "red"
    return None


def lane_of(p: tuple[float, float]) -> str | None:
    """La lane sur laquelle se trouve le point, ou None."""
    best, best_d = None, LANE_HALF_WIDTH
    for name in LANES:
        d = dist_to_lane(p, name)
        if d < best_d:
            best, best_d = name, d
    return best


def zone(p: tuple[float, float]) -> str:
    """Classe un point dans une grande zone de la carte."""
    base = in_base(p)
    if base:
        return f"base_{base}"
    lane = lane_of(p)
    if lane:
        return lane
    x, y = p
    s = x + y
    top_side = y > x
    if abs(s - RIVER_CENTER) < RIVER_HALF_BAND:
        return "river_top" if top_side else "river_bot"
    team = "blue" if s < RIVER_CENTER else "red"
    return f"jungle_{team}_{'top' if top_side else 'bot'}"


def side_of(p: tuple[float, float]) -> str:
    """'top' ou 'bot' : de quel côté de la mid lane se trouve le point."""
    return "top" if p[1] > p[0] else "bot"


def team_half(p: tuple[float, float]) -> str:
    """'blue' ou 'red' : de quel côté de la rivière se trouve le point."""
    return "blue" if p[0] + p[1] < RIVER_CENTER else "red"


with open(os.path.join(os.path.dirname(__file__), "data", "camps.json"), encoding="utf-8") as _f:
    _CAMPS = json.load(_f)["camps"]             # lu au chargement : le calcul, lui, n'ouvre aucun fichier


def load_camps() -> list[dict]:
    return _CAMPS


def camp_by_id(camp_id: str) -> dict | None:
    for c in load_camps():
        if c["id"] == camp_id:
            return c
    return None


def nearest_camp(p: tuple[float, float]) -> tuple[dict | None, float]:
    """Le camp dont le rayon contient le point (le plus proche s'il y en a plusieurs)."""
    best, best_d = None, float("inf")
    for c in load_camps():
        d = math.hypot(p[0] - c["x"], p[1] - c["y"])
        if d <= c["r"] and d < best_d:
            best, best_d = c, d
    return best, best_d


# Niveau typique d'un champion selon l'heure de jeu, et durée de réapparition par niveau.
_LEVEL_AT = [(0, 1), (100, 2), (160, 3), (210, 4), (300, 5), (390, 6), (480, 7), (570, 8), (660, 9), (750, 10),
             (870, 11), (990, 12), (1110, 13), (1260, 14), (1410, 15), (1560, 16), (1740, 17), (1920, 18)]
_RESPAWN = [10, 10, 12, 12, 14, 16, 20, 25, 28, 32.5, 35, 37.5, 40, 42.5, 45, 47.5, 50, 52.5]


def respawn_seconds(game_time: float, level: int | None = None) -> float:
    """Durée approximative d'une réapparition pour une mort vers cet instant de la partie."""
    if level is None:
        level = 1
        for t, lv in _LEVEL_AT:
            if game_time >= t:
                level = lv
    base = _RESPAWN[max(1, min(18, int(level))) - 1]
    minutes = game_time / 60.0
    factor = 0.0
    if minutes > 15:
        factor += min(minutes, 30) - 15
        factor *= 0.0085
    if minutes > 30:
        factor += (min(minutes, 45) - 30) * 0.006
    if minutes > 45:
        factor += (min(minutes, 55) - 45) * 0.029
    return base * (1.0 + factor)


def fmt_time(seconds: float | None) -> str:
    if seconds is None:
        return "–"
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"
