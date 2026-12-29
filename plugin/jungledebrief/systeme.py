"""Tout ce qui dépend du système de l'ordinateur, et rien d'autre. Aujourd'hui : macOS.

Aucun autre fichier du plugin ne regarde `sys.platform`, n'appelle une commande du système ni ne nomme un dossier de
macOS (un test le vérifie). Porter le plugin sur Windows, c'est compléter ce fichier : CONTRIBUTING.md dit quoi.
Sous Linux, où tournent les tests, presque tout répond « je ne sais pas ».
"""
from __future__ import annotations

import os
import subprocess
import sys

# ---- où sont les fichiers de League of Legends
LOL_APPS = ["/Applications/League of Legends.app", "~/Applications/League of Legends.app"]
LOL_INSIDE = "Contents"                 # sous-dossier de l'appli où chercher game.cfg s'il a été déplacé
CFG_RELATIVE = ["Contents/LoL/Config/game.cfg", "Contents/LoL/Game/Config/game.cfg", "Config/game.cfg"]
CFG_SEARCH_ROOTS = ["~/Library/Application Support/Riot Games", "/Users/Shared/Riot Games",
                    "~/Documents/League of Legends"]
REPLAY_DIRS = ["~/Documents/League of Legends/Replays", "~/Documents/League of Legends/Highlights"]
LOCKFILE_RELATIVE = ["Contents/LoL/lockfile", "Contents/LoL/Game/lockfile", "lockfile"]
#: ce que contient la ligne de commande du jeu (pas celle du client), en minuscules
GAME_COMMAND = "leagueoflegends.app/contents/macos/leagueoflegends"

NAME = sys.platform
CommandFailed = subprocess.SubprocessError         # une commande du système a échoué ou n'a pas répondu


def data_dir(name: str) -> str:
    """Le dossier où le plugin range ses captures et ses réglages."""
    return os.path.expanduser("~/Library/Application Support/" + name if sys.platform == "darwin" else "~/.jungledebrief")


def about() -> dict:
    """Ce qu'il faut savoir de cet ordinateur pour comprendre un problème : jamais son nom ni celui du compte."""
    out = {"python": sys.version, "platform": sys.platform}
    try:
        import platform
        out["mac_ver"], out["machine"] = platform.mac_ver()[0], platform.machine()
    except Exception:
        pass
    return out


# ---- programmes ouverts
def processes() -> list[tuple[int | None, str]]:
    """(numéro, ligne de commande) des programmes ouverts ; vide si on ne sait pas les lister."""
    if sys.platform not in ("darwin", "linux"):
        return []
    try:
        # Deux options -o : sur macOS, « pid=,command= » en une seule serait lu comme un titre de colonne.
        out = subprocess.run(["ps", "-axww", "-o", "pid=", "-o", "command="], capture_output=True, text=True,
                             timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if command:
            found.append((int(pid) if pid.isdigit() else None, command))
    return found


PRIO_DARWIN_PROCESS, PRIO_DARWIN_BG = 4, 0x1000        # sys/resource.h (os ne les nomme qu'à partir de Python 3.12)


def set_background(on: bool) -> bool:
    """Priorité basse (processeur, disque, réseau) pour toute l'appli, le temps d'une partie. Vrai si c'est fait.

    Sur macOS seulement : c'est le seul réglage qui se reprend sans droits particuliers une fois la partie finie.
    """
    if sys.platform != "darwin":
        return False
    try:
        os.setpriority(PRIO_DARWIN_PROCESS, 0, PRIO_DARWIN_BG if on else 0)
        return True
    except (OSError, AttributeError):
        return False


def notify(title: str, message: str, speak: str | None = None) -> None:
    """Notification (et phrase lue à voix haute) ; ne fait rien là où on ne sait pas faire."""
    if sys.platform != "darwin":
        return

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')
    try:
        subprocess.Popen(["osascript", "-e",
                          f'display notification "{esc(message)}" with title "{esc(title)}" sound name "Glass"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if speak:
            subprocess.Popen(["say", speak], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


# ---- écran
def core_graphics():
    import ctypes
    return ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")


def _screen_access(function: str) -> bool | None:
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        ask = getattr(core_graphics(), function)
        ask.restype = ctypes.c_bool
        return bool(ask())
    except Exception:
        return None


def screen_permission() -> bool | None:
    """True si le système autorise la capture d'écran, False sinon, None si on ne sait pas."""
    return _screen_access("CGPreflightScreenCaptureAccess")


def request_screen_permission() -> bool | None:
    """Demande l'autorisation : macOS affiche sa fenêtre si elle n'a jamais été donnée."""
    return _screen_access("CGRequestScreenCaptureAccess")


def displays(cg=None) -> list[dict]:
    """Tous les écrans allumés, le principal d'abord, en points (un écran à gauche du principal a des
    coordonnées négatives). `cg` est la bibliothèque CoreGraphics de macOS."""
    import ctypes
    cg = cg or core_graphics()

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
    return out


def prepare_mss() -> None:
    """Sans « résolution nominale », l'image est prise en pixels réels (écran Retina)."""
    if sys.platform != "darwin":
        return
    try:
        import mss.darwin as mss_darwin
        mss_darwin.IMAGE_OPTIONS = (mss_darwin.kCGWindowImageBoundsIgnoreFraming
                                    | mss_darwin.kCGWindowImageShouldBeOpaque)
    except Exception:
        pass


def can_screenshot() -> bool:
    """Le système a-t-il sa propre commande de capture ? (secours quand mss ne marche pas)"""
    return sys.platform == "darwin"


def screenshot(left: int, top: int, width: int, height: int, path: str) -> None:
    """Écrit cette zone de l'écran dans un fichier PNG. OSError ou SubprocessError si ça échoue."""
    subprocess.run(["screencapture", "-x", "-R%d,%d,%d,%d" % (left, top, width, height), "-t", "png", path],
                   check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
