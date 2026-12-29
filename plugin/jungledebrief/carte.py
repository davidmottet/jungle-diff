"""La carte vue par le plugin : coordonnées, camps, tracé des lanes, bâtiments et leurs couleurs.

Ce sont des données du jeu, gardées ici en double exprès : le plugin doit marcher sans l'analyse. Un test à la racine
du dépôt vérifie que les deux côtés disent la même chose.

Toutes les positions sont en unités de jeu (celles de l'API Riot) : x vers la droite, y vers le haut, la base bleue
en bas à gauche.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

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

# Bâtiments de chaque équipe, en unités de jeu.
STRUCTURES = {
    "blue": [
        (981, 10441), (5846, 6396), (10504, 1029),        # tourelles extérieures
        (1512, 6699), (5048, 4812), (6919, 1483),         # tourelles intérieures
        (1169, 4287), (3651, 3696), (4281, 1253),         # tourelles d'inhibiteur
        (1748, 2270), (2177, 1807),                        # tourelles du nexus
        (1171, 3571), (3203, 3208), (3452, 1236),         # inhibiteurs
        (1551, 1659),                                      # nexus
    ],
    "red": [
        (4318, 13875), (8955, 8510), (13866, 4505),
        (7943, 13411), (9767, 10113), (13327, 8226),
        (10481, 13650), (11134, 11207), (13624, 10572),
        (12611, 13084), (13052, 12612),
        (11261, 13676), (11598, 11667), (13604, 11316),
        (13142, 12964),
    ],
}

# Couleurs d'équipe, en HSV d'OpenCV (H sur 0..180) ; plus larges que pour les anneaux.
TEAM_HSV = {
    "blue": {"h": [(85, 120)], "s_min": 95, "v_min": 80},
    "red": {"h": [(160, 180), (0, 10)], "s_min": 95, "v_min": 80},
}
# Le sol des bases est d'un bleu-vert pâle (saturation ≈ 100) : les icônes sont bien plus saturées (≥ 140).
STRUCT_HSV = {team: dict(spec, s_min=128) for team, spec in TEAM_HSV.items()}
HALF = 7                 # demi-fenêtre autour d'un bâtiment, en pixels de l'image de détection (384 de large)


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


@lru_cache(maxsize=1)
def load_camps() -> list[dict]:
    path = os.path.join(os.path.dirname(__file__), "data", "camps.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)["camps"]


def camp_by_id(camp_id: str) -> dict | None:
    for c in load_camps():
        if c["id"] == camp_id:
            return c
    return None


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


def windows(width: int) -> list[tuple[str, int, int, int]]:
    """(équipe, rang, colonne, ligne) du centre de chaque fenêtre dans une image de cette largeur."""
    out = []
    for team in ("blue", "red"):
        for k, (x, y) in enumerate(STRUCTURES[team]):
            u, v = game_to_px(x, y, width, width)
            out.append((team, k, int(round(u)), int(round(v))))
    return out
