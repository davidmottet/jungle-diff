"""Durée de vie des images filmées.

Une fois l'analyse faite, les images de la minimap et la capture d'écran de contrôle ne servent plus qu'à refaire la
reconnaissance ou à remplir le fichier de diagnostic. On les efface après quelques jours, et on n'en garde jamais
que pour les derniers débriefs. Le reste (trajets, fond de carte, données de la partie, débrief) ne bouge pas.
"""
from __future__ import annotations

import os
import shutil
import time

from . import settings

KEEP_LAST = 2               # au plus ce nombre de débriefs gardent leurs images, et autant de captures ratées
DAYS_MIN, DAYS_MAX = 1, 60
DAY_S = 86400.0
EVERY_S = 3600.0            # tant que l'appli tourne, un passage par heure
SHOT = "screenshot.jpg"


def days(cfg: dict) -> int:
    """Nombre de jours pendant lesquels on garde les images, toujours dans les limites prévues."""
    try:
        value = int(cfg.get("frames_days"))
    except (TypeError, ValueError):
        value = settings.DEFAULTS["frames_days"]
    return max(DAYS_MIN, min(DAYS_MAX, value))


def has_frames(session_dir: str) -> bool:
    """Reste-t-il au moins une image filmée ? (un dossier vide ne compte pas)"""
    try:
        with os.scandir(os.path.join(session_dir, "frames")) as entries:
            return any(True for _ in entries)
    except OSError:
        return False


def has_images(session_dir: str) -> bool:
    return has_frames(session_dir) or os.path.exists(os.path.join(session_dir, SHOT))


def taken_at(session_dir: str, meta: dict | None) -> float:
    """Date de la capture ; à défaut, celle du dossier."""
    created = (meta or {}).get("created")
    if isinstance(created, (int, float)) and not isinstance(created, bool) and created > 0:
        return float(created)
    try:
        return os.path.getmtime(session_dir)
    except OSError:
        return time.time()


def info(session_dir: str, meta: dict | None, keep_days: int) -> dict:
    """Ce que l'interface affiche : images présentes ou non, date d'effacement prévue, date d'effacement passée."""
    present = has_images(session_dir)
    return {"present": present, "frames": has_frames(session_dir), "days": keep_days, "keep": KEEP_LAST,
            "expires": taken_at(session_dir, meta) + keep_days * DAY_S if present else None,
            "deleted": None if present else (meta or {}).get("frames_deleted")}


def delete_images(session_dir: str, now: float | None = None) -> bool:
    """Efface les images d'une capture et note la date dans meta.json. Vrai si plus rien ne reste."""
    if not has_images(session_dir):
        return True
    frames = os.path.join(session_dir, "frames")
    if os.path.islink(frames):
        os.unlink(frames)                       # un raccourci : on l'enlève sans toucher à ce qu'il désigne
    else:
        shutil.rmtree(frames, ignore_errors=True)
    try:
        os.remove(os.path.join(session_dir, SHOT))
    except OSError:
        pass
    if has_images(session_dir):
        return False
    path = os.path.join(session_dir, "meta.json")
    meta = settings.read_json(path)
    if isinstance(meta, dict):
        meta["frames_deleted"] = time.time() if now is None else now
        settings.write_json(path, meta)
    return True


def expired(root: str, keep_days: int, now: float | None = None) -> list[str]:
    """Captures dont les images doivent partir : trop vieilles, ou au-delà des dernières qu'on garde."""
    now = time.time() if now is None else now
    done, other = [], []
    for name in sorted(os.listdir(root), reverse=True):         # le nom du dossier est la date : récentes d'abord
        path = os.path.join(root, name)
        if os.path.islink(path) or not os.path.isdir(path) or not has_images(path):
            continue
        meta = settings.read_json(os.path.join(path, "meta.json"))
        meta = meta if isinstance(meta, dict) else {}
        late = now - taken_at(path, meta) >= keep_days * DAY_S
        # Un débrief sans images filmées (il ne reste que la capture d'écran) ne prend pas la place d'un autre.
        (done if meta.get("status") == "done" else other).append((name, late, has_frames(path)))
    out = []
    for group in (done, other):
        kept = 0
        for name, late, frames in group:
            if late or (kept >= KEEP_LAST):
                out.append(name)
            elif frames:
                kept += 1
    return out
