"""Portraits des champions, téléchargés depuis Data Dragon (le dépôt public d'images de Riot).

Les fichiers sont gardés sur le disque : on ne télécharge chaque portrait qu'une fois.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import threading
import time
import urllib.request

from . import __version__, settings

BASE = "https://ddragon.leagueoflegends.com"
USER_AGENT = "JungleDiff/" + __version__
ALIASES = {
    "wukong": "MonkeyKing", "nunuwillump": "Nunu", "nunuetwillump": "Nunu", "renataglasc": "Renata",
    "drmundo": "DrMundo", "fiddlesticks": "Fiddlesticks",
}


class DDragonError(Exception):
    pass


def _context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _fetch(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
            return resp.read()
    except Exception as e:
        raise DDragonError(f"téléchargement impossible ({url.rsplit('/', 1)[-1]}) : {e}")


def _cache_dir(*parts: str) -> str:
    path = os.path.join(settings.sub_dir("ddragon"), *parts)
    os.makedirs(path, exist_ok=True)
    return path


def _store(path: str, data: bytes) -> None:
    """Écrit d'un coup : deux parties peuvent demander le même fichier, et aucune ne doit en lire une moitié."""
    tmp = "%s.%d.tmp" % (path, threading.get_ident())
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def versions() -> list[str]:
    path = os.path.join(_cache_dir(), "versions.json")
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < 12 * 3600
    if not fresh:
        try:
            data = _fetch(f"{BASE}/api/versions.json")
            json.loads(data)
            _store(path, data)
        except (DDragonError, ValueError):
            if not os.path.exists(path):
                raise
    with open(path, encoding="utf-8") as f:
        return [v for v in json.load(f) if re.match(r"^\d+\.\d+\.\d+$", v)]


def pick_version(game_version: str | None, available: list[str] | None = None) -> str:
    """La version Data Dragon qui correspond à la version du jeu (« 16.24.123.456 » → « 16.24.1 »)."""
    available = available if available is not None else versions()
    if not available:
        raise DDragonError("aucune version disponible")
    if game_version:
        m = re.match(r"^(\d+)\.(\d+)", game_version)
        if m:
            major, minor = int(m.group(1)), int(m.group(2))
            # Les notes de patch disent « 26.24 » quand le jeu et Data Dragon disent « 16.24 ».
            for mj in (major, major - 10):
                prefix = f"{mj}.{minor}."
                for v in available:
                    if v.startswith(prefix):
                        return v
    return available[0]


def champions(version: str) -> dict[str, dict]:
    path = os.path.join(_cache_dir(version), "champion.json")
    if not os.path.exists(path):
        data = _fetch(f"{BASE}/cdn/{version}/data/fr_FR/champion.json")
        json.loads(data)
        _store(path, data)
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)["data"]
    return {cid: {"id": cid, "name": c.get("name", cid), "key": c.get("key")} for cid, c in raw.items()}


def champion_keys(champs: dict[str, dict]) -> dict[int, str]:
    """Numéro de champion (celui des historiques de partie) → identifiant Data Dragon."""
    out = {}
    for cid, c in champs.items():
        try:
            out[int(c.get("key"))] = cid
        except (TypeError, ValueError):
            continue
    return out


def item_info(raw: dict) -> dict:
    """Ce que l'appli retient d'un objet de Data Dragon."""
    gold = raw.get("gold") or {}
    tags = raw.get("tags") or []
    total = int(gold.get("total") or 0)
    consumable = "Consumable" in tags or bool(raw.get("consumed"))
    trinket = "Trinket" in tags
    boots = "Boots" in tags
    return {
        "name": str(raw.get("name") or "?"), "total": total,
        "consumable": consumable, "trinket": trinket, "boots": boots,
        # Bottes améliorées : des bottes fabriquées à partir d'autres bottes.
        "boots_done": boots and bool(raw.get("from")),
        # Objet terminé : il ne se transforme plus en rien et coûte le prix d'un objet complet.
        "completed": (not raw.get("into")) and total >= 1600 and not consumable and not trinket and not boots,
    }


def items(version: str) -> dict[int, dict]:
    """Table des objets de cette version : {identifiant: {name, total, completed, ...}}."""
    path = os.path.join(_cache_dir(version), "item.json")
    if not os.path.exists(path):
        data = _fetch(f"{BASE}/cdn/{version}/data/fr_FR/item.json")
        json.loads(data)
        _store(path, data)
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)["data"]
    out = {}
    for iid, it in raw.items():
        try:
            out[int(iid)] = item_info(it)
        except (TypeError, ValueError):
            continue
    return out


def runes(version: str) -> dict[int, dict]:
    """Nom des runes et des arbres de cette version : {numéro: {name, key}}. `key` ne dépend pas de la langue."""
    path = os.path.join(_cache_dir(version), "runes.json")
    if not os.path.exists(path):
        data = _fetch(f"{BASE}/cdn/{version}/data/fr_FR/runesReforged.json")
        json.loads(data)
        _store(path, data)
    with open(path, encoding="utf-8") as f:
        trees = json.load(f)
    out = {}
    for row in [r for tree in trees for r in (tree, *(r for slot in tree.get("slots") or [] for r in slot.get("runes") or []))]:
        try:
            out[int(row["id"])] = {"name": str(row["name"]), "key": str(row["key"])}
        except (TypeError, ValueError, KeyError):
            continue
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def resolve(name: str, champs: dict[str, dict]) -> str | None:
    """Retrouve l'identifiant Data Dragon d'un champion à partir du nom donné par le jeu."""
    if not name:
        return None
    if name in champs:
        return name
    n = _norm(name)
    if n in ALIASES and ALIASES[n] in champs:
        return ALIASES[n]
    for cid, c in champs.items():
        if _norm(cid) == n or _norm(c["name"]) == n:
            return cid
    return None


def portrait_path(version: str, champion_id: str) -> str:
    if not re.match(r"^[A-Za-z0-9]+$", champion_id):
        raise DDragonError("nom de champion invalide")
    path = os.path.join(_cache_dir(version, "champion"), champion_id + ".png")
    if not os.path.exists(path) or os.path.getsize(path) < 500:
        data = _fetch(f"{BASE}/cdn/{version}/img/champion/{champion_id}.png")
        _store(path, data)
    return path


def load_portraits(version: str, champion_ids: list[str]) -> dict:
    """Portraits (images BGR) des champions demandés."""
    import cv2
    out = {}
    for cid in champion_ids:
        img = cv2.imread(portrait_path(version, cid), cv2.IMREAD_COLOR)
        if img is None:
            raise DDragonError(f"portrait illisible : {cid}")
        out[cid] = img
    return out
