"""Dessine l'icône de l'appli : une minimap, ses trois lanes, et le trajet de ton jungler.

    python icone.py DOSSIER        écrit « Jungle Diff.icns » (Mac) et « icone.png »

Rien n'est repris du jeu : ce sont les formes de web/petite.js. Tout est dessiné quatre fois trop grand puis réduit, pour
des bords nets. Les proportions suivent la grille des icônes de macOS : un carré arrondi de 824 points sur 1024.
"""
from __future__ import annotations

import os
import struct
import sys

import cv2
import numpy as np

SIDE, FINE = 1024, 4
#: ce que contient un .icns : type de l'image → côté en pixels (les types « @2x » sont ceux des écrans Retina)
SIZES = {b"ic11": 32, b"ic12": 64, b"ic07": 128, b"ic13": 256, b"ic08": 256, b"ic14": 512, b"ic09": 512, b"ic10": 1024}


def color(text: str) -> tuple:
    return tuple(int(text[i:i + 2], 16) for i in (5, 3, 1)) + (255,)            # OpenCV range bleu, vert, rouge


MAP, LANE, ROUTE = color("#1d5c46"), color("#3f7d66"), color("#ffd35c")
BLUE, RED, RIM = color("#4b91f7"), color("#ef5a5a"), color("#f4f8f5")


def at(*points) -> np.ndarray:
    return np.array([[round(x * FINE), round(y * FINE)] for x, y in points], np.int32)


def stroke(img: np.ndarray, points: np.ndarray, paint: tuple, width: float) -> None:
    cv2.polylines(img, [points], False, paint, round(width * FINE), cv2.LINE_AA)
    for x, y in (points[0], points[-1]):
        cv2.circle(img, (int(x), int(y)), round(width * FINE / 2), paint, -1, cv2.LINE_AA)


def curve(a, b, c, d, steps: int = 60) -> list:
    """Une courbe de Bézier, comme dans les dessins de la page."""
    t = np.linspace(0, 1, steps)[:, None]
    a, b, c, d = (np.array(p, float) for p in (a, b, c, d))
    return list((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d)


def square() -> np.ndarray:
    """Le carré arrondi (une « superellipse », plus douce qu'un coin en arc de cercle)."""
    axis = (np.arange(SIDE * FINE) + 0.5) / FINE - SIDE / 2
    x, y = np.meshgrid(np.abs(axis) / 412, np.abs(axis) / 412)
    return x ** 5 + y ** 5 <= 1


def draw() -> np.ndarray:
    img = np.zeros((SIDE * FINE, SIDE * FINE, 4), np.uint8)
    img[:] = MAP
    low, high = 232, 792
    for lane in (((low, high), (low, low), (high, low)), ((low, high), (high, high), (high, low)), ((low, high), (high, low))):
        stroke(img, at(*lane), LANE, 60)
    start, end = (322, 560), (706, 470)
    route = curve(start, (430, 720), (560, 690), (520, 540)) + curve((520, 540), (480, 390), (610, 320), end)
    stroke(img, at(*route), ROUTE, 46)
    for (x, y), paint in ((start, BLUE), (end, RED)):
        cv2.circle(img, (x * FINE, y * FINE), 78 * FINE, RIM, -1, cv2.LINE_AA)
        cv2.circle(img, (x * FINE, y * FINE), 56 * FINE, paint, -1, cv2.LINE_AA)
    img[~square()] = 0
    return shrink(img, SIDE)


def shrink(img: np.ndarray, side: int) -> np.ndarray:
    """Réduit sans liseré sombre : la couleur est pesée par la transparence, puis rendue."""
    data = img.astype(np.float32)
    data[..., :3] *= data[..., 3:] / 255
    data = cv2.resize(data, (side, side), interpolation=cv2.INTER_AREA)
    data[..., :3] /= np.maximum(data[..., 3:] / 255, 1e-6)
    return np.clip(np.rint(data), 0, 255).astype(np.uint8)


def png(img: np.ndarray) -> bytes:
    done, out = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if not done:
        raise SystemExit("L'icône n'a pas pu être écrite.")
    return out.tobytes()


def icns(img: np.ndarray) -> bytes:
    """Le format de macOS : un en-tête, puis des images PNG, chacune précédée de son type et de sa taille."""
    body = b""
    for kind, side in SIZES.items():
        image = png(img if side == SIDE else shrink(img, side))
        body += kind + struct.pack(">I", len(image) + 8) + image
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def write(folder: str) -> dict:
    os.makedirs(folder, exist_ok=True)
    img, out = draw(), {"mac": os.path.join(folder, "Jungle Diff.icns"), "png": os.path.join(folder, "icone.png")}
    for name, data in (("mac", icns(img)), ("png", png(img))):
        with open(out[name], "wb") as f:
            f.write(data)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print("\n".join(write(sys.argv[1]).values()))
