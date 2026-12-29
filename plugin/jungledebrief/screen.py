"""Capture d'écran sur macOS.

Deux méthodes : la bibliothèque mss (rapide), et à défaut la commande
`screencapture` fournie avec macOS (plus lente, mais toujours présente). Les
zones sont exprimées en points d'écran ; les images renvoyées sont en pixels
réels, donc deux fois plus grandes sur un écran Retina.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np


class CaptureError(Exception):
    pass


def _core_graphics():
    import ctypes
    return ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")


def permission_state() -> bool | None:
    """True si macOS autorise la capture d'écran, False sinon, None si on ne sait pas."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        cg = _core_graphics()
        cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        return bool(cg.CGPreflightScreenCaptureAccess())
    except Exception:
        return None


def request_permission() -> bool | None:
    """Demande l'autorisation : macOS affiche sa fenêtre si elle n'a jamais été donnée."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        cg = _core_graphics()
        cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        return bool(cg.CGRequestScreenCaptureAccess())
    except Exception:
        return None


def display_list(cg) -> list[dict]:
    """Tous les écrans allumés, le principal d'abord, en points (un écran à gauche du principal a des
    coordonnées négatives). `cg` est la bibliothèque CoreGraphics de macOS."""
    import ctypes

    class CGPoint(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    class CGSize(ctypes.Structure):
        _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

    class CGRect(ctypes.Structure):
        _fields_ = [("origin", CGPoint), ("size", CGSize)]

    cg.CGMainDisplayID.restype = ctypes.c_uint32
    cg.CGDisplayBounds.restype = CGRect
    cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
    main = int(cg.CGMainDisplayID())
    ids = [main]
    try:
        most = 16
        found = (ctypes.c_uint32 * most)()
        count = ctypes.c_uint32(0)
        cg.CGGetActiveDisplayList.restype = ctypes.c_int32
        cg.CGGetActiveDisplayList.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                              ctypes.POINTER(ctypes.c_uint32)]
        if cg.CGGetActiveDisplayList(most, found, ctypes.byref(count)) == 0:
            ids += [int(found[i]) for i in range(min(most, int(count.value))) if int(found[i]) != main]
    except Exception:
        pass                                  # à défaut, l'écran principal seul
    out = []
    for display in ids:
        r = cg.CGDisplayBounds(display)
        if r.size.width > 0 and r.size.height > 0:
            out.append({"left": int(r.origin.x), "top": int(r.origin.y),
                        "width": int(r.size.width), "height": int(r.size.height)})
    if not out:
        raise CaptureError("aucun écran trouvé")
    return out


class MssCapturer:
    name = "mss"

    def __init__(self):
        import mss
        if sys.platform == "darwin":
            try:
                import mss.darwin as mss_darwin
                # Sans « résolution nominale », l'image est prise en pixels réels (Retina).
                mss_darwin.IMAGE_OPTIONS = (mss_darwin.kCGWindowImageBoundsIgnoreFraming
                                            | mss_darwin.kCGWindowImageShouldBeOpaque)
            except Exception:
                pass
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
        if sys.platform != "darwin":
            raise CaptureError("la commande screencapture n'existe que sur macOS")
        self._dir = tempfile.mkdtemp(prefix="jungledebrief-")
        self._file = os.path.join(self._dir, "shot.png")

    def monitors(self) -> list[dict]:
        try:
            return display_list(_core_graphics())
        except Exception as e:
            raise CaptureError(f"taille de l'écran inconnue ({e})")

    def grab(self, region: dict) -> np.ndarray:
        rect = "{},{},{},{}".format(int(round(region["left"])), int(round(region["top"])),
                                    max(1, int(round(region["width"]))), max(1, int(round(region["height"]))))
        try:
            subprocess.run(["screencapture", "-x", "-R" + rect, "-t", "png", self._file],
                           check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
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
