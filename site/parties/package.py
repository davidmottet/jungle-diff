"""Lecture et contrôle d'une partie envoyée par l'appli Mac.

Rien n'est cru sur parole : taille, forme, nombres, textes et images sont vérifiés avant d'approcher la base.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import re
import threading
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import images

MAX_BODY = 4 * 1024 * 1024         # corps compressé
MAX_JSON = 24 * 1024 * 1024        # une fois décompressé
MAX_NODES = 500_000                # valeurs dans le JSON (une partie d'une heure en compte environ 150 000)
MAX_DEPTH = 16                     # une analyse en compte 9
MAX_TEXT = 4000
MAX_REREAD = 100_000               # caractères relus pour y chercher un pseudo : l'appli les a déjà retirés
MAX_KEY = 100
MAX_NUMBER = 1e15
MAX_LENGTH = 4 * 3600.0            # secondes de jeu
MAX_MAP, MAP_SIDE = 400 * 1024, 2048
MAX_PORTRAIT, PORTRAIT_SIDE, MAX_PORTRAITS = 100 * 1024, 512, 10

KEYS = {"format", "app_version", "uid", "created", "order", "simulated", "meta", "analysis", "tracks", "map",
        "portraits"}
META_KEYS = ("created", "app_version", "length", "captured_until", "game_version", "sample_dt", "speed", "mode",
             "simulated", "summary", "still_spans", "minimap")
SUMMARY_KEYS = ("length", "team", "jungler", "quality", "champion", "champion_name", "win", "kills", "deaths",
                "assists")
#: champs qui portent un pseudo ou un identifiant de joueur (comparés en minuscules)
PSEUDO_KEYS = {"riotid", "riot_id", "riotidgamename", "riotidtagline", "summonername", "gamename", "tagline",
               "killername", "victimname", "pseudo", "puuid", "summonerid", "accountid"}

CHAMPION = re.compile(r"[A-Za-z0-9]{1,30}")
VERSION = re.compile(r"[0-9A-Za-z.+-]{1,20}")
UID = re.compile(r"[0-9a-f]{64}")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
#: relire un gros JSON prend de la mémoire : un seul à la fois par processus
_PARSING = threading.BoundedSemaphore(1)


class Refused(Exception):
    """Un envoi refusé, avec le code HTTP et la phrase à montrer."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


@dataclass
class Package:
    uid: str
    app_version: str
    created: datetime
    order: int | None
    simulated: bool
    meta: dict
    analysis: dict
    tracks: dict
    win: bool | None
    length: float
    payload: bytes                 # JSON compressé, prêt à ranger
    map: images.Image | None
    portraits: dict[str, images.Image] = field(default_factory=dict)


def read(body: bytes) -> Package:
    with _PARSING:
        return _build(_load(_inflate(body)))


def _inflate(body: bytes) -> bytes:
    """Décompresse sans jamais produire plus d'un octet au-delà de la limite."""
    engine = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        raw = engine.decompress(body, MAX_JSON + 1)
    except zlib.error:
        raise Refused("L'envoi n'est pas un gzip lisible.") from None
    if len(raw) > MAX_JSON:
        raise Refused("Cette partie est trop lourde une fois décompressée.", 413)
    if not engine.eof or engine.unused_data:
        raise Refused("L'envoi est incomplet ou suivi d'autre chose.")
    return raw


def _load(raw: bytes) -> dict:
    # Compté sur les octets, avant de lire : un JSON plein de listes vides prendrait des centaines de Mo.
    if sum(raw.count(c) for c in (b",", b"[", b"{")) > MAX_NODES:
        raise Refused("Cette partie contient trop de valeurs.", 413)

    def constant(name):
        raise ValueError(name)

    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=constant)
    except (ValueError, RecursionError):
        raise Refused("Le contenu de l'envoi n'est pas un JSON valide.") from None
    if not isinstance(data, dict):
        raise Refused("L'envoi n'a pas la forme attendue.")
    return data


def _build(data: dict) -> Package:
    if set(data) - KEYS:
        raise Refused("L'envoi contient des champs inconnus : mets le site à jour.")
    if data.get("format") != 1 or isinstance(data.get("format"), bool):
        raise Refused("Format d'envoi inconnu : mets le site à jour.")
    uid, version = data.get("uid"), data.get("app_version")
    if not isinstance(uid, str) or not UID.fullmatch(uid):
        raise Refused("Identifiant de partie invalide.")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise Refused("Version de l'appli invalide.")
    order = data.get("order")
    if order is not None and (type(order) is not int or not 0 <= order < 2 ** 53):
        raise Refused("Numéro de partie invalide.")
    if type(data.get("simulated")) is not bool:
        raise Refused("L'envoi ne dit pas si la partie est simulée.")
    created = _number(data.get("created"), "date de capture", 1_230_768_000, 4_102_444_800)      # 2009 à 2099

    raw_map, raw_portraits = data.pop("map", None), data.pop("portraits", None) or {}
    meta, analysis, tracks = (_dict(data.get(k), k) for k in ("meta", "analysis", "tracks"))
    meta = {k: meta[k] for k in META_KEYS if k in meta}
    if not isinstance(meta.get("summary", {}), dict):
        raise Refused("Résumé de la partie invalide.")
    meta["summary"] = {k: v for k, v in meta.get("summary", {}).items() if k in SUMMARY_KEYS}
    if "minimap" in meta:
        minimap = _dict(meta["minimap"], "minimap")
        meta["minimap"] = {k: minimap[k] for k in ("verified", "ambiguous") if k in minimap}
    docs = {"meta": meta, "analysis": analysis, "tracks": tracks}
    _clean(docs)
    _check_simulated(data["simulated"], meta)

    players = _players(analysis)
    length = _number(analysis.get("length"), "durée", 1, MAX_LENGTH)
    _check_tracks(tracks)
    win = meta["summary"].get("win")
    try:
        text = json.dumps(docs, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except ValueError:                          # dont un demi-caractère Unicode (UnicodeEncodeError)
        raise Refused("L'envoi contient un texte illisible.") from None
    return Package(
        uid=uid, app_version=version, created=datetime.fromtimestamp(created, timezone.utc), order=order,
        simulated=data["simulated"], meta=meta, analysis=analysis, tracks=tracks,
        win=win if isinstance(win, bool) else None, length=length, payload=zlib.compress(text, 6),
        map=_map(raw_map), portraits=_portraits(raw_portraits, players))


def _dict(value, what: str) -> dict:
    if not isinstance(value, dict):
        raise Refused(f"Il manque une partie de l'envoi ({what}).")
    return value


def _number(value, what: str, low: float, high: float) -> float:
    if type(value) not in (int, float) or not low <= value <= high:
        raise Refused(f"Valeur invalide ({what}).")
    return float(value)


def _check_simulated(announced: bool, meta: dict) -> None:
    from django.conf import settings
    if (announced or meta.get("simulated")) and not settings.LOCAL:
        raise Refused("C'est une partie simulée : le site ne garde que de vraies parties.")


def _clean(docs: dict) -> None:
    """Vérifie chaque valeur et retire les pseudos, sur place et sans récursion."""
    names: set[str] = set()
    todo = [(docs, 1, False)]                   # (objet, profondeur, sous une liste d'objets du jeu ?)
    texts = []                                  # endroits où un texte est rangé, pour le second passage
    while todo:
        obj, depth, items = todo.pop()
        if depth > MAX_DEPTH:
            raise Refused("L'envoi est imbriqué trop profondément.")
        if isinstance(obj, dict):
            for k in list(obj):
                if len(k) > MAX_KEY or _CONTROL.search(k):
                    raise Refused("L'envoi contient un nom de champ invalide.")
                low = k.lower()
                # « name » est aussi le nom des objets achetés : celui-là reste.
                if low in PSEUDO_KEYS or (low == "name" and (not items or "champion" in obj)):
                    value = obj.pop(k)
                    if isinstance(value, str) and "#" in value and 5 <= len(value) <= 60:
                        names.add(value)
                elif low == "champion" and isinstance(obj[k], str) and obj[k] and not CHAMPION.fullmatch(obj[k]):
                    raise Refused("Nom de champion invalide.")
            pairs = obj.items()
        else:
            pairs = enumerate(obj)
        for k, value in pairs:
            kind = type(value)
            if kind is dict or kind is list:
                todo.append((value, depth + 1, items or k == "items"))
            elif kind is str:
                if len(value) > MAX_TEXT or _CONTROL.search(value):
                    raise Refused("L'envoi contient un texte trop long ou illisible.")
                texts.append((obj, k))
            elif kind is float:
                if not math.isfinite(value) or abs(value) > MAX_NUMBER:
                    raise Refused("L'envoi contient un nombre hors limites.")
            elif kind is int and abs(value) > MAX_NUMBER:
                raise Refused("L'envoi contient un nombre hors limites.")
    if names:
        pattern = re.compile("|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)[:20]), re.I)
        texts = [(obj, k) for obj, k in texts if "#" in obj[k]]
        if sum(len(obj[k]) for obj, k in texts) > MAX_REREAD:      # des pseudos bien choisis bloqueraient le site
            raise Refused("Cette partie contient trop de textes où chercher des pseudos.", 413)
        for obj, k in texts:
            obj[k] = pattern.sub("Joueur", obj[k])


def _players(analysis: dict) -> dict:
    listed = analysis.get("players")
    if not isinstance(listed, list) or not 1 <= len(listed) <= 10:
        raise Refused("La liste des joueurs est absente ou invalide.")
    players = {}
    for p in listed:
        if not isinstance(p, dict) or not isinstance(p.get("champion"), str) or not CHAMPION.fullmatch(p["champion"]) \
                or p.get("team") not in ("blue", "red"):
            raise Refused("Un joueur de la partie est mal décrit.")
        players[p["champion"]] = p
    me = analysis.get("me") or {}
    if not isinstance(me, dict) or (me and (not isinstance(me.get("champion"), str) or me["champion"] not in players)):
        raise Refused("Le joueur choisi ne fait pas partie de la partie.")
    return players


def _check_tracks(tracks: dict) -> None:
    champions = tracks.get("champions")
    if not isinstance(champions, dict) or len(champions) > 10:
        raise Refused("Les trajets sont absents ou invalides.")
    for name, track in champions.items():
        if not CHAMPION.fullmatch(name) or not isinstance(track, dict) \
                or not all(isinstance(track.get(axis), list) for axis in ("x", "y")) \
                or len(track["x"]) != len(track["y"]) or len(track["x"]) > MAX_LENGTH + 60:
            raise Refused("Un trajet est mal décrit.")


def _decode(value, limit: int, what: str) -> bytes:
    if not isinstance(value, str):
        raise Refused(f"Image invalide ({what}).")
    if len(value) > limit * 4 // 3 + 4:
        raise Refused(f"Image trop lourde ({what}).", 413)
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise Refused(f"Image invalide ({what}).") from None
    if len(data) > limit:
        raise Refused(f"Image trop lourde ({what}).", 413)
    return data


def _map(value) -> images.Image | None:
    if value is None:
        return None
    try:
        return images.jpeg(_decode(value, MAX_MAP, "carte"), MAP_SIDE)
    except images.BadImage as e:
        raise Refused(f"Image refusée (carte) : {e}.") from None


def _portraits(value, players: dict) -> dict:
    if not isinstance(value, dict) or len(value) > MAX_PORTRAITS:
        raise Refused("Les portraits sont invalides.")
    out = {}
    for champion, data in value.items():
        if champion not in players:
            raise Refused("Un portrait ne correspond à aucun joueur de la partie.")
        try:
            out[champion] = images.png(_decode(data, MAX_PORTRAIT, "portrait"), PORTRAIT_SIDE)
        except images.BadImage as e:
            raise Refused(f"Image refusée (portrait) : {e}.") from None
    return out
