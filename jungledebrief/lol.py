"""Ce qui dépend de l'installation de League of Legends sur macOS.

Chemins de l'appli, du fichier game.cfg et des replays ; activation de l'API de
replay ; détection du replay en cours de lecture.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

APP_CANDIDATES = [
    "/Applications/League of Legends.app",
    "~/Applications/League of Legends.app",
]
CFG_RELATIVE = ["Contents/LoL/Config/game.cfg", "Contents/LoL/Game/Config/game.cfg", "Config/game.cfg"]
CFG_SEARCH_ROOTS = ["~/Library/Application Support/Riot Games", "/Users/Shared/Riot Games",
                    "~/Documents/League of Legends"]
REPLAY_DIRS = [
    "~/Documents/League of Legends/Replays",
    "~/Documents/League of Legends/Highlights",
]
BACKUP_SUFFIX = ".avant-jungledebrief"
_cfg_miss: dict = {"key": None, "until": 0.0}     # dernière recherche sans résultat, pour ne pas la refaire sans arrêt


def find_app(config: dict | None = None) -> str | None:
    candidates = []
    if config and config.get("lol_app"):
        candidates.append(config["lol_app"])
    candidates += APP_CANDIDATES
    for c in candidates:
        path = os.path.expanduser(c)
        if os.path.isdir(path):
            return path
    return None


def find_game_cfg(config: dict | None = None) -> str | None:
    if config and config.get("game_cfg"):
        path = os.path.expanduser(config["game_cfg"])
        if os.path.isfile(path):
            return path
    app = find_app(config)
    if app:
        for rel in CFG_RELATIVE:
            path = os.path.join(app, rel)
            if os.path.isfile(path):
                return path
    # Recherche limitée, au cas où Riot aurait déplacé le fichier.
    key = (app, (config or {}).get("game_cfg"))
    if _cfg_miss["key"] == key and time.time() < _cfg_miss["until"]:
        return None
    roots = [os.path.join(app, "Contents")] if app else []
    roots += [os.path.expanduser(r) for r in CFG_SEARCH_ROOTS]
    for root in roots:
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count(os.sep) - base_depth >= 4:
                dirnames[:] = []
            if "game.cfg" in filenames:
                return os.path.join(dirpath, "game.cfg")
    _cfg_miss.update(key=key, until=time.time() + 10.0)
    return None


def _read_text(path: str) -> str:
    with open(path, "rb") as f:
        return f.read().decode("utf-8", errors="surrogateescape")


def _section_bounds(lines: list[str], name: str) -> tuple[int, int] | None:
    start = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if start is not None:
                return start, i
            if s[1:-1].strip().lower() == name.lower():
                start = i
    if start is not None:
        return start, len(lines)
    return None


def replay_api_enabled_in(text: str) -> bool:
    lines = text.splitlines()
    bounds = _section_bounds(lines, "General")
    if not bounds:
        return False
    for line in lines[bounds[0] + 1:bounds[1]]:
        m = re.match(r"\s*EnableReplayApi\s*=\s*(\S+)", line, re.I)
        if m:
            return m.group(1).strip().lower() in ("1", "true")
    return False


def with_replay_api_enabled(text: str) -> str:
    """Renvoie le contenu de game.cfg avec EnableReplayApi=1 dans [General], sans toucher au reste."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(newline)
    bounds = _section_bounds(lines, "General")
    if not bounds:
        prefix = lines if (not lines or lines[-1] == "") else lines + [""]
        if prefix and prefix[-1] == "":
            prefix = prefix[:-1]
        return newline.join(prefix + ["[General]", "EnableReplayApi=1", ""])
    start, end = bounds
    for i in range(start + 1, end):
        if re.match(r"\s*EnableReplayApi\s*=", lines[i], re.I):
            lines[i] = "EnableReplayApi=1"
            return newline.join(lines)
    lines.insert(start + 1, "EnableReplayApi=1")
    return newline.join(lines)


def cfg_state(config: dict | None = None) -> dict:
    path = find_game_cfg(config)
    state = {"path": path, "exists": bool(path), "enabled": False, "writable": False, "error": None}
    if not path:
        return state
    try:
        state["enabled"] = replay_api_enabled_in(_read_text(path))
        state["writable"] = os.access(path, os.W_OK)
    except OSError as e:
        state["error"] = str(e)
    return state


def enable_replay_api(config: dict | None = None) -> dict:
    """Ajoute EnableReplayApi=1 à game.cfg, après en avoir gardé une copie."""
    path = find_game_cfg(config)
    if not path:
        raise FileNotFoundError("game.cfg introuvable")
    if os.path.basename(path).lower() != "game.cfg":
        raise ValueError("Ce fichier n'est pas un game.cfg.")
    text = _read_text(path)
    if replay_api_enabled_in(text):
        return cfg_state(config)
    backup = path + BACKUP_SUFFIX
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    new_text = with_replay_api_enabled(text)
    tmp = path + ".tmp-jungledebrief"
    with open(tmp, "wb") as f:
        f.write(new_text.encode("utf-8", errors="surrogateescape"))
    try:
        shutil.copymode(path, tmp)
    except OSError:
        pass
    os.replace(tmp, path)
    state = cfg_state(config)
    state["backup"] = backup
    return state


def replay_dirs(config: dict | None = None) -> list[str]:
    dirs = []
    if config and config.get("replays_dir"):
        dirs.append(os.path.expanduser(config["replays_dir"]))
    dirs += [os.path.expanduser(d) for d in REPLAY_DIRS]
    seen, out = set(), []
    for d in dirs:
        if d not in seen and os.path.isdir(d):
            seen.add(d)
            out.append(d)
    return out


def list_replays(config: dict | None = None, limit: int = 30) -> list[dict]:
    found = []
    for d in replay_dirs(config):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(".rofl"):
                continue
            path = os.path.join(d, name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            found.append({"path": path, "name": name, "mtime": st.st_mtime, "size": st.st_size})
    found.sort(key=lambda r: -r["mtime"])
    return found[:limit]


def _rofl_in_command(cmd: str) -> str | None:
    """Retrouve le chemin d'un fichier .rofl dans une ligne de commande (les chemins peuvent contenir des espaces)."""
    for m in re.finditer(r"\.rofl\b", cmd, re.I):
        end = m.end()
        starts = [i for i in range(end) if cmd[i] == "/" and (i == 0 or cmd[i - 1] in " \"'=")]
        for i in starts:
            candidate = cmd[i:end]
            if os.path.isfile(candidate):
                return candidate
    return None


def games() -> list[dict]:
    """Les fenêtres de jeu ouvertes (pas le client), avec le replay que chacune lit s'il est visible.

    Une vraie partie n'a pas de fichier .rofl dans sa ligne de commande ; un replay, si.
    """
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
        line = line.strip()
        if not line:
            continue
        pid_s, _, cmd = line.partition(" ")
        low = cmd.lower()
        is_game = "leagueoflegends.app/contents/macos/leagueoflegends" in low
        has_rofl = ".rofl" in low
        if not (is_game or has_rofl) or "jungledebrief" in low:
            continue
        found.append({"pid": int(pid_s) if pid_s.isdigit() else None, "rofl": _rofl_in_command(cmd),
                      "is_game": is_game, "replay": has_rofl})
    return found


def running_game() -> dict | None:
    """Le processus du jeu (pas le client) s'il tourne, avec le replay qu'il lit s'il est visible."""
    best = None
    for info in games():
        if best is None or (info["rofl"] and not best["rofl"]) or (info["is_game"] and not best["is_game"]):
            best = info
    return best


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
    """Notification macOS (et phrase lue à voix haute) ; ne fait rien ailleurs."""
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
