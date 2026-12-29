"""Capture d'écran (ce qui est propre au système est dans systeme.py).

Deux méthodes : la bibliothèque mss (rapide), et à défaut la commande
`screencapture` fournie avec macOS (plus lente, mais toujours présente). Les
zones sont exprimées en points d'écran ; les images renvoyées sont en pixels
réels, donc deux fois plus grandes sur un écran Retina.
"""
from __future__ import annotations

import os
import tempfile

import cv2
import numpy as np

from . import systeme


class CaptureError(Exception):
    pass


permission_state, request_permission = systeme.screen_permission, systeme.request_screen_permission


class MssCapturer:
    name = "mss"

    def __init__(self):
        import mss
        systeme.prepare_mss()
        factory = getattr(mss, "MSS", None) or getattr(mss, "mss")
        self._sct = factory()

    def monitors(self) -> list[dict]:
        return [dict(m) for m in self._sct.monitors[1:]]

    def grab(self, region: dict) -> np.ndarray:
        box = {"left": int(round(region["left"])), "top": int(round(region["top"])),
               "width": max(1, int(round(region["width"]))), "height": max(1, int(round(region["height"])))}
        try:
            shot = self._sct.grab(box)
        except Exception as e:
            raise CaptureError(f"capture impossible ({e})")
        img = np.asarray(shot)
        if img.ndim != 3 or img.shape[2] < 3:
            raise CaptureError("image de capture inattendue")
        return np.ascontiguousarray(img[:, :, :3])

    def close(self) -> None:
        try:
            self._sct.close()
        except Exception:
            pass


class ScreencaptureCapturer:
    """Capture avec la commande `screencapture` de macOS."""

    name = "screencapture"

    def __init__(self):
        if not systeme.can_screenshot():
            raise CaptureError("la commande screencapture n'existe que sur macOS")
        self._dir = tempfile.mkdtemp(prefix="jungledebrief-")
        self._file = os.path.join(self._dir, "shot.png")

    def monitors(self) -> list[dict]:
        try:
            found = systeme.displays()
        except Exception as e:
            raise CaptureError(f"taille de l'écran inconnue ({e})")
        if not found:
            raise CaptureError("aucun écran trouvé")
        return found

    def grab(self, region: dict) -> np.ndarray:
        try:
            systeme.screenshot(int(round(region["left"])), int(round(region["top"])), max(1, int(round(region["width"]))),
                               max(1, int(round(region["height"]))), self._file)
        except (OSError, systeme.CommandFailed) as e:
            raise CaptureError(f"capture impossible ({e})")
        img = cv2.imread(self._file, cv2.IMREAD_COLOR)
        if img is None:
            raise CaptureError("capture illisible")
        return img

    def close(self) -> None:
        try:
            if os.path.exists(self._file):
                os.remove(self._file)
            os.rmdir(self._dir)
        except OSError:
            pass


def _usable(capturer) -> bool:
    mons = capturer.monitors()
    if not mons:
        return False
    m = mons[0]
    img = capturer.grab({"left": m["left"], "top": m["top"], "width": min(400, m["width"]),
                         "height": min(300, m["height"])})
    return img.size > 0


def open_capturer():
    """Ouvre la meilleure méthode de capture disponible."""
    errors = []
    for cls in (MssCapturer, ScreencaptureCapturer):
        try:
            cap = cls()
            if _usable(cap):
                return cap
            cap.close()
            errors.append(f"{cls.name} : image vide")
        except Exception as e:
            errors.append(f"{getattr(cls, 'name', cls.__name__)} : {e}")
    raise CaptureError("aucune méthode de capture d'écran ne fonctionne (" + " ; ".join(errors) + ")")


def scale_of(image: np.ndarray, region: dict) -> float:
    """Nombre de pixels par point d'écran (2 sur un écran Retina)."""
    return image.shape[1] / max(1.0, float(region["width"]))
