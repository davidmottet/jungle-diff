"""Repérage de la minimap dans une capture d'écran complète.

La méthode ne dépend pas du dessin de la carte : au début d'une partie, les
tourelles, inhibiteurs et nexus des deux équipes apparaissent sur la minimap
comme des icônes bleues et rouges à des emplacements connus. On cherche le carré
(position et taille) qui aligne le plus d'icônes avec ces emplacements.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from . import geo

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
WORK_W = 1600


@dataclass
class Located:
    x: float          # coin haut-gauche, en pixels de la capture
    y: float
    size: float       # côté du carré, en pixels de la capture
    matched: int      # bâtiments alignés (sur 30)
    method: str

    def as_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "size": self.size, "matched": self.matched, "method": self.method}


def _mask(hsv: np.ndarray, spec: dict) -> np.ndarray:
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    hue = np.zeros(h.shape, bool)
    for lo, hi in spec["h"]:
        hue |= (h >= lo) & (h <= hi)
    return (hue & (s >= spec["s_min"]) & (v >= spec["v_min"])).astype(np.uint8)


def _blobs(mask: np.ndarray, img_area: float) -> np.ndarray:
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        w, h = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        if area < 12 or area > img_area * 0.004:
            continue
        if max(w, h) > 5 * max(1, min(w, h)):
            continue                      # barres de vie, traits
        out.append(centroids[i])
    return np.array(out, np.float32).reshape(-1, 2)


def _fractions(team: str) -> np.ndarray:
    return np.array([geo.game_to_px(x, y, 1.0, 1.0) for x, y in STRUCTURES[team]], np.float32)


def find_minimap(screen: np.ndarray, min_matched: int = 12) -> Located | None:
    """Cherche la minimap dans une capture (BGR). Renvoie None si elle n'est pas trouvée."""
    H0, W0 = screen.shape[:2]
    k = WORK_W / W0 if W0 > WORK_W else 1.0
    img = cv2.resize(screen, (int(round(W0 * k)), int(round(H0 * k))), interpolation=cv2.INTER_AREA) if k != 1.0 else screen
    H, W = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    blobs = {team: _blobs(_mask(hsv, spec), H * W) for team, spec in TEAM_HSV.items()}
    fracs = {team: _fractions(team) for team in TEAM_HSV}
    if min(len(b) for b in blobs.values()) < 4:
        return None
    best = (0, 0.0, 0.0, 0.0)
    size = 0.10 * H
    while size <= 0.50 * H:
        q = max(2.0, size * 0.014)
        votes: dict[tuple[int, int], set] = {}
        for team in TEAM_HSV:
            b = blobs[team]
            f = fracs[team]
            # origine du carré qui placerait le bâtiment j sur la tache i
            ox = b[:, None, 0] - f[None, :, 0] * size
            oy = b[:, None, 1] - f[None, :, 1] * size
            ok = (ox > -size * 0.1) & (oy > -size * 0.1) & (ox + size < W + size * 0.1) & (oy + size < H + size * 0.1)
            ii, jj = np.nonzero(ok)
            kx = np.round(ox[ii, jj] / q).astype(int)
            ky = np.round(oy[ii, jj] / q).astype(int)
            for a, c, j in zip(kx.tolist(), ky.tolist(), jj.tolist()):
                votes.setdefault((a, c), set()).add((team, j))
        for (a, c), who in votes.items():
            if len(who) > best[0]:
                # on regroupe avec les cases voisines pour ne pas dépendre du découpage
                merged = set(who)
                for da in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        merged |= votes.get((a + da, c + dc), set())
                if len(merged) > best[0]:
                    best = (len(merged), a * q, c * q, size)
        size *= 1.012
    matched, ox, oy, size = best
    if matched < min_matched:
        return None
    # Affinage : moindres carrés sur les bâtiments appariés.
    for _ in range(3):
        rows, rhs = [], []
        tol = max(3.0, size * 0.025)
        used = 0
        for team in TEAM_HSV:
            b = blobs[team]
            for fx, fy in fracs[team]:
                px, py = ox + fx * size, oy + fy * size
                d = np.hypot(b[:, 0] - px, b[:, 1] - py)
                i = int(np.argmin(d))
                if d[i] <= tol:
                    used += 1
                    rows.append([1.0, 0.0, fx]); rhs.append(b[i, 0])
                    rows.append([0.0, 1.0, fy]); rhs.append(b[i, 1])
        if used < 6:
            break
        sol, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
        ox, oy, size = float(sol[0]), float(sol[1]), float(sol[2])
        matched = used
    return Located(ox / k, oy / k, size / k, int(matched), "batiments")


def count_structures(minimap: np.ndarray) -> int:
    """Nombre de bâtiments visibles aux bons endroits dans une image déjà cadrée sur la minimap.

    Sert à vérifier, pendant la capture, que c'est toujours bien la minimap qu'on enregistre.
    """
    h, w = minimap.shape[:2]
    if h < 40 or w < 40:
        return 0
    hsv = cv2.cvtColor(minimap, cv2.COLOR_BGR2HSV)
    tol = max(3.0, w * 0.03)
    count = 0
    for team, spec in TEAM_HSV.items():
        b = _blobs(_mask(hsv, spec), h * w * 16.0)
        if len(b) == 0:
            continue
        for fx, fy in _fractions(team):
            d = np.hypot(b[:, 0] - fx * w, b[:, 1] - fy * h)
            if float(d.min()) <= tol:
                count += 1
    return count


def default_guess(width: int, height: int) -> Located:
    """Emplacement habituel de la minimap en replay (mesuré sur une capture plein écran en 16:10)."""
    size = 0.2368 * height
    return Located(width - size - 0.006 * width, height - size - 0.0116 * height, size, 0, "defaut")


def looks_like_minimap(crop: np.ndarray) -> float:
    """Part des pixels aux couleurs d'équipe dans un extrait : une vraie minimap en contient toujours."""
    if crop.size == 0:
        return 0.0
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    total = 0.0
    for spec in TEAM_HSV.values():
        total += float(_mask(hsv, spec).mean())
    return total
