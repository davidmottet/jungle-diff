"""Le relevé : ce que le plugin a mesuré pendant une partie. Ici on le relit et on le contrôle, sans rien juger.

Le format est décrit champ par champ dans docs/RELEVE.md. Rien n'est cru sur parole : taille, forme, nombres et textes
sont vérifiés avant tout calcul. Ce module n'ouvre aucun fichier et n'appelle aucun réseau.

- `read(octets)` : le corps d'un envoi (gzip ou JSON) → un relevé propre, ou `Refused` ;
- `check(objet)` : la même chose à partir d'un objet déjà lu ;
- `with_me(relevé, champion)` : le même relevé, vu par un autre joueur.
"""
from __future__ import annotations

import base64
import binascii
import gzip
import json
import re
import zlib

FORMAT = 2                         # le seul format lu ici ; docs/RELEVE.md dit quand il change
MAX_BODY = 4 * 1024 * 1024         # corps compressé
MAX_JSON = 24 * 1024 * 1024        # une fois décompressé
MAX_NODES = 800_000                # valeurs dans le JSON (une partie d'une heure en compte de 270 000 à 390 000)
MAX_LENGTH = 4 * 3600.0            # secondes de jeu
MAX_FRAMES = 60_000                # images lues
MAX_EVENTS = 20_000                # événements du jeu ou du client
MAX_SAMPLES = 10_000               # relevés pris pendant la lecture (un toutes les 5 secondes)
MAX_ITEMS = 1000                   # objets décrits
MAX_RUNES = 300                    # runes nommées
MAX_HELD = 40                      # objets portés par un joueur
MAX_MAP = 400 * 1024               # octets de l'image, une fois décodée
MAX_PORTRAIT = 100 * 1024
MAX_PLAYERS = 10
BUILDINGS = 30                     # bâtiments suivis sur la minimap (15 par équipe, ordre de structures.STRUCTURES)

TEAMS = ("blue", "red")
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", "")
#: chiffres de fin d'un joueur, dans `players` et dans `end`
STATS = ("kills", "deaths", "assists", "cs", "jungle_cs", "gold", "gold_spent", "level", "vision", "damage_champions",
         "damage_objectives", "damage_turrets", "damage_taken", "heal", "wards_placed", "wards_killed", "control_wards",
         "time_dead", "minions", "jungle_cs_own", "jungle_cs_enemy", "objectives_stolen", "cc_time", "mitigated",
         "heal_team", "shield_team", "damage_total", "damage_physical", "damage_magic", "damage_true", "multikill",
         "spree", "dragons", "barons", "heralds", "horde", "atakhan", "turrets", "inhibitors", "xp")
ITEM_FLAGS = ("completed", "boots_done", "trinket", "consumable")

CHAMPION = re.compile(r"[A-Za-z0-9]{1,30}")
VERSION = re.compile(r"[0-9A-Za-z.+-]{1,20}")
UID = re.compile(r"[0-9a-f]{64}")
WORD = re.compile(r"[A-Za-z0-9_-]{1,60}")          # nom d'événement, de tourelle, de monstre…
FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,59}")   # nom d'un champ du client
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
BIG = 1e12


class Refused(ValueError):
    """Un relevé refusé. `code` sert au programme, le message est écrit pour la personne."""

    def __init__(self, message: str, code: str = "shape"):
        super().__init__(message)
        self.message, self.code = message, code


# ---------------------------------------------------------------- lecture
def read(body: bytes) -> dict:
    """Le corps d'un envoi, compressé ou non → un relevé contrôlé."""
    if len(body) > MAX_BODY and body[:2] == b"\x1f\x8b":
        raise Refused("Cette partie est trop lourde.", "too_big")
    return check(load(inflate(body) if body[:2] == b"\x1f\x8b" else body))


def inflate(body: bytes) -> bytes:
    """Décompresse sans jamais produire plus d'un octet au-delà de la limite."""
    engine = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        raw = engine.decompress(body, MAX_JSON + 1)
    except zlib.error:
        raise Refused("L'envoi n'est pas un gzip lisible.", "unreadable") from None
    if len(raw) > MAX_JSON:
        raise Refused("Cette partie est trop lourde une fois décompressée.", "too_big")
    if not engine.eof or engine.unused_data:
        raise Refused("L'envoi est incomplet ou suivi d'autre chose.", "unreadable")
    return raw


def load(raw: bytes) -> dict:
    if len(raw) > MAX_JSON:
        raise Refused("Cette partie est trop lourde.", "too_big")
    # Compté sur les octets, avant de lire : un JSON plein de listes vides prendrait des centaines de Mo.
    if sum(raw.count(c) for c in (b",", b"[", b"{")) > MAX_NODES:
        raise Refused("Cette partie contient trop de valeurs.", "too_big")

    def constant(name):
        raise ValueError(name)
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=constant)
    except (ValueError, RecursionError):
        raise Refused("Le contenu de l'envoi n'est pas un JSON valide.", "unreadable") from None
    if not isinstance(data, dict):
        raise _wrong("l'enveloppe")
    return data


# --------------------------------------------------------------- contrôles
def _wrong(what: str) -> Refused:
    return Refused("Ce relevé est mal formé : %s." % what)


def _num(v, what: str, lo: float = -BIG, hi: float = BIG):
    if type(v) not in (int, float) or not lo <= v <= hi:              # NaN échoue aussi à la comparaison
        raise _wrong(what)
    return v


def _opt(v, what: str, lo: float = -BIG, hi: float = BIG):
    return None if v is None else _num(v, what, lo, hi)


def _int(v, what: str, lo: int, hi: int) -> int:
    if type(v) is not int or not lo <= v <= hi:
        raise _wrong(what)
    return v


def _dict(v, what: str, most: int = 10_000) -> dict:
    if not isinstance(v, dict) or len(v) > most:
        raise _wrong(what)
    return v


def _list(v, what: str, most: int) -> list:
    if not isinstance(v, list) or len(v) > most:
        raise _wrong(what)
    return v


def _match(v, pattern: re.Pattern, what: str) -> str:
    if not isinstance(v, str) or not pattern.fullmatch(v):
        raise _wrong(what)
    return v


def _word(v, what: str) -> str | None:
    return None if v is None else _match(v, WORD, what)


def _label(v, what: str, most: int) -> str:
    """Un nom à montrer (champion, objet). Un « # » trahirait un pseudo complet : refusé."""
    if not isinstance(v, str) or not 1 <= len(v) <= most or _CONTROL.search(v) or "#" in v:
        raise _wrong(what)
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:                                       # un demi-caractère
        raise _wrong(what) from None
    return v


def _bool(v, what: str) -> bool:
    if type(v) is not bool:
        raise _wrong(what)
    return v


def _numbers(v, what: str, count: int, lo: float = -BIG, hi: float = BIG) -> list:
    """`count` nombres, ou null là où rien n'a été lu."""
    v = _list(v, what, count)
    if len(v) != count:
        raise _wrong(what)
    for x in v:
        if x is not None and (type(x) not in (int, float) or not lo <= x <= hi):
            raise _wrong(what)
    return v


def _times(v, what: str, most: int) -> list:
    v = _list(v, what, most)
    last = -1e9
    for t in v:
        if type(t) not in (int, float) or not -60 <= t <= MAX_LENGTH + 600 or t < last:
            raise _wrong(what)
        last = t
    return v


# ------------------------------------------------------------------ contrôle
def check(doc) -> dict:
    """Une copie propre du relevé : un champ inconnu est laissé de côté, un champ facultatif absent vaut None.

    Lève `Refused` si le format n'est pas le bon ou si une valeur sort des bornes."""
    doc = _dict(doc, "l'enveloppe")
    fmt = doc.get("format")
    if type(fmt) is not int or fmt < 1:
        raise _wrong("numéro de format")
    if fmt < FORMAT:
        raise Refused("Cet envoi vient d'un plugin trop ancien : mets le plugin à jour, puis renvoie la partie.", "plugin_old")
    if fmt > FORMAT:
        raise Refused("Cet envoi vient d'un plugin plus récent que ce site : mets le site à jour.", "plugin_new")
    order = doc.get("order")
    players = _players(doc.get("players"))
    known = [p["champion"] for p in players]
    capture = _capture(doc.get("capture"), known)
    return {
        "format": FORMAT, "plugin": _match(doc.get("plugin"), VERSION, "version du plugin"),
        "uid": _match(doc.get("uid"), UID, "identifiant de partie"),
        "created": float(_num(doc.get("created"), "date de capture", 1_230_768_000, 4_102_444_800)),   # 2009 à 2099
        "order": None if order is None else _int(order, "numéro de partie", 0, 2 ** 53),
        "simulated": _bool(doc.get("simulated"), "partie simulée ou non"),
        "capture": capture, "players": players, "me": _me(doc.get("me"), known), "end": _end(doc.get("end"), known),
        "tracks": _tracks(doc.get("tracks"), known), "buildings": _buildings(doc.get("buildings")),
        "live": _live(doc.get("live"), known), "client": _client(doc.get("client"), known),
        "items": _items(doc.get("items")), "runes": _rune_names(doc.get("runes")), "map": _image(doc.get("map"), MAX_MAP, b"\xff\xd8\xff", "carte"),
        "portraits": _portraits(doc.get("portraits"), known)}


def _stats(row: dict, what: str) -> dict:
    out = {}
    for k in STATS:
        if k in row:
            out[k] = _opt(row[k], what, -1, BIG)
    if "win" in row:
        out["win"] = None if row["win"] is None else _bool(row["win"], what)
    if row.get("items") is not None:
        out["items"] = [_int(i, what, 0, 10 ** 9) for i in _list(row["items"], what, MAX_HELD)]
    return out


def _players(rows) -> list[dict]:
    out, seen = [], set()
    for p in _list(rows, "la liste des joueurs", MAX_PLAYERS):
        p = _dict(p, "un joueur")
        champion = _match(p.get("champion"), CHAMPION, "nom de champion")
        if champion in seen or p.get("team") not in TEAMS or (p.get("position") or "") not in ROLES:
            raise _wrong("un joueur")
        seen.add(champion)
        row = {"champion": champion, "champion_name": _label(p.get("champion_name") or champion, "nom de champion", 40),
               "team": p["team"], "position": p.get("position") or ""}
        if p.get("identified_score") is not None:
            row["identified_score"] = _num(p["identified_score"], "un joueur", 0, 10)
        row.update(_stats(p, "chiffres de fin d'un joueur"))
        if p.get("runes") is not None:
            runes = _dict(p["runes"], "les runes")
            row["runes"] = {k: [_int(i, "les runes", 0, 10 ** 6) for i in _list(runes.get(k) or [], "les runes", most)]
                            for k, most in (("picks", 6), ("trees", 2), ("shards", 3))}
        out.append(row)
    if not out:
        raise _wrong("la liste des joueurs")
    return out


def _me(me, known: list[str]) -> dict | None:
    if me is None:
        return None
    me = _dict(me, "le joueur choisi")
    if me.get("champion") not in known or me.get("source") not in ("choice", "name"):
        raise _wrong("le joueur choisi")
    return {"champion": me["champion"], "source": me["source"]}


def _capture(c, known: list[str]) -> dict:
    c = _dict(c, "la capture")
    located = _dict(c.get("minimap") or {}, "la minimap")
    spans = []
    for s in _list(c.get("still_spans") or [], "les passages figés", 1000):
        spans.append(_numbers(s, "les passages figés", 2, -60, MAX_LENGTH + 600))
        if None in spans[-1]:
            raise _wrong("les passages figés")
    cal = _dict(c.get("calibration") or {}, "la qualité de la lecture")
    quality = {k: _opt(cal[k], "la qualité de la lecture", -1e6, 1e6) for k in
               ("quality", "diameter", "zoom", "ring_radius", "ring_seen") if k in cal}
    if "typical" in cal:
        quality["typical"] = _by_champion(cal["typical"], known, "la qualité de la lecture", -1e6, 1e6)
    if "tried" in cal:
        quality["tried"] = [_numbers(t, "la qualité de la lecture", 3, -1e6, 1e6)
                            for t in _list(cal["tried"], "la qualité de la lecture", 500)]
    version, frames = c.get("game_version"), c.get("frames")
    return {
        "length": float(_num(c.get("length"), "la durée filmée", 1, MAX_LENGTH)),
        "game_version": None if version is None else _match(version, VERSION, "version du jeu"),
        "game_length": _opt(c.get("game_length"), "la durée de la partie", 0, MAX_LENGTH),
        "replay_length": _opt(c.get("replay_length"), "la durée du replay", 0, MAX_LENGTH),
        "captured_until": _opt(c.get("captured_until"), "la fin de la capture", -60, MAX_LENGTH + 600),
        "sample_dt": _opt(c.get("sample_dt"), "le pas de lecture", 0, 600),
        "speed": _opt(c.get("speed"), "la vitesse de lecture", 0, 1000), "mode": _word(c.get("mode"), "le mode de capture"),
        "frames": None if frames is None else _int(frames, "le nombre d'images", 0, MAX_FRAMES),
        "players_source": _word(c.get("players_source"), "l'origine de la liste des joueurs"),
        "still_spans": spans,
        "minimap": {"verified": bool(located.get("verified")), "ambiguous": bool(located.get("ambiguous")),
                    "candidates": _int(located.get("candidates") or 0, "la minimap", 0, 1000)},
        "calibration": quality, "seen": _by_champion(c.get("seen") or {}, known, "la part de temps vue", 0, 1)}


def _by_champion(rows, known: list[str], what: str, lo: float, hi: float) -> dict:
    return {k: _num(v, what, lo, hi) for k, v in _dict(rows, what, 100).items() if k in known}


def _end(rows, known: list[str]) -> dict | None:
    if rows is None:
        return None
    return {k: _stats(_dict(v, "les chiffres de fin"), "les chiffres de fin")
            for k, v in _dict(rows, "les chiffres de fin", 100).items() if k in known}


def _tracks(tracks, known: list[str]) -> dict:
    what = "les trajets"
    tracks = _dict(tracks, what)
    if tracks.get("step") not in (1, None):
        raise _wrong("le pas des trajets")
    rows = _dict(tracks.get("champions"), what, MAX_PLAYERS)
    if set(rows) != set(known):
        raise _wrong("un trajet par joueur est attendu")
    out, count = {}, None
    for champion in rows:                                     # l'ordre du relevé est gardé
        tr = _dict(rows[champion], what)
        xs = _list(tr.get("x"), what, int(MAX_LENGTH) + 60)
        count = len(xs) if count is None else count
        xs, ys = _numbers(xs, what, count, -5000, 20000), _numbers(tr.get("y"), what, count, -5000, 20000)
        inf = [0] * count if tr.get("inf") is None else _numbers(tr["inf"], what, count, 0, 1)
        if any((x is None) != (y is None) for x, y in zip(xs, ys)) or None in inf:
            raise _wrong(what)
        out[champion] = {"x": xs, "y": ys, "inf": inf}
    if not count:
        raise _wrong(what)
    return {"step": 1.0, "champions": out}


def _buildings(b) -> dict | None:
    if b is None:
        return None
    what = "la lecture des bâtiments"
    b = _dict(b, what)
    times = _times(b.get("times"), what, MAX_FRAMES)
    columns = _list(b.get("pixels"), what, BUILDINGS)
    if len(columns) != BUILDINGS:
        raise _wrong(what)
    columns = [_numbers(c, what, len(times), 0, 1e6) for c in columns]
    if any(None in c for c in columns):
        raise _wrong(what)
    return {"times": times, "pixels": columns}


def _names(rows, known: list[str], what: str) -> list[str]:
    return [a for a in _list(rows or [], what, 50) if isinstance(a, str) and a in known]


def _live(live, known: list[str]) -> dict | None:
    if live is None:
        return None
    live = _dict(live, "les données du jeu")
    out: dict = {"events": None, "final": None, "samples": None}
    if live.get("events") is not None:
        what, events = "les événements du jeu", []
        for e in _list(live["events"], what, MAX_EVENTS):
            e = _dict(e, what)
            row = {"name": _match(e.get("name"), WORD, what), "t": _num(e.get("t"), what, -600, MAX_LENGTH + 600),
                   "killer": e.get("killer") if e.get("killer") in known else None,
                   "assisters": _names(e.get("assisters"), known, what)}
            if e.get("victim") in known:
                row["victim"] = e["victim"]
            for k in ("target", "dragon"):
                if e.get(k) is not None:
                    row[k] = _word(e[k], what)
            if e.get("stolen"):
                row["stolen"] = True
            events.append(row)
        out["events"] = events
        out["final"] = _end(live.get("final") or {}, known)
    if live.get("samples") is not None:
        out["samples"] = _samples(live["samples"], known)
    return out


def _samples(s, known: list[str]) -> dict:
    what = "les relevés pris pendant la lecture"
    s = _dict(s, what)
    times = _times(s.get("t"), what, MAX_SAMPLES)
    n, champions = len(times), {}
    for champion, row in _dict(s.get("champions"), what, 100).items():
        if champion not in known:
            continue
        row = _dict(row, what)
        kept = {k: _numbers(row.get(k), what, n, -1, BIG) for k in ("level", "cs", "kills", "deaths", "assists")}
        kept["dead"] = _numbers(row.get("dead"), what, n, 0, 1)
        held, last = [], -1
        for change in _list(row.get("items"), what, n):       # [rang du relevé, objets portés à partir de là]
            if not isinstance(change, list) or len(change) != 2:
                raise _wrong(what)
            last = _int(change[0], what, last + 1, n - 1)
            items = None if change[1] is None else [_held(i, what) for i in _list(change[1], what, MAX_HELD)]
            held.append([last, items])
        kept["items"] = held
        champions[champion] = kept
    if set(champions) != set(known):
        raise _wrong(what)
    return {"t": times, "champions": champions}


def _held(item, what: str) -> list:
    """[numéro de l'objet, nombre, prix donné par le jeu]"""
    if not isinstance(item, list) or len(item) != 3:
        raise _wrong(what)
    return [_int(item[0], what, 0, 10 ** 9), _int(item[1], what, 0, 1000), _opt(item[2], what, 0, 1e6)]


def _figures(row: dict, what: str) -> dict:
    """Des chiffres du client, et parfois une position. Un texte ou une liste à la place d'un chiffre ne sert à rien."""
    return {k: v for k, v in _flat(row, what).items()
            if v is None or (type(v) is dict if k == "position" else not isinstance(v, (str, list, dict)))}


def _flat(row: dict, what: str) -> dict:
    """Un objet du client : des nombres, des oui/non, des mots fixes du jeu, une position, une liste de numéros."""
    out = {}
    for k, v in _dict(row, what, 300).items():
        _match(k, FIELD, what)
        if v is None or type(v) is bool:
            out[k] = v
        elif isinstance(v, str):
            out[k] = v if v == "" else _match(v, WORD, what)
        elif isinstance(v, dict):
            out[k] = {a: _opt(v.get(a), what) for a in ("x", "y")}
        elif isinstance(v, list):
            out[k] = [_int(i, what, 0, 10 ** 9) for i in _list(v, what, MAX_HELD)]
        else:
            out[k] = _num(v, what, -1e15, 1e15)
    return out


def _client(c, known: list[str]) -> dict | None:
    if c is None:
        return None
    what = "la chronologie du client"
    c = _dict(c, what)
    ids = c.get("champions")
    if ids is not None:
        ids = {int(_match(str(k), re.compile(r"[0-9]{1,3}"), what)): v for k, v in _dict(ids, what, 20).items()}
        if sorted(ids.values(), key=str) != sorted(known):
            raise _wrong(what)
    participants = []
    for p in _list(c.get("participants") or [], what, 20):
        p = _dict(p, what)
        participants.append({"participantId": _int(p.get("participantId"), what, 0, 1000),
                             "stats": None if p.get("stats") is None else _figures(p["stats"], what)})
    frames, events = [], 0
    for f in _list(c.get("frames") or [], what, 2000):
        f = _dict(f, what)
        rows = {}
        for k, v in _dict(f.get("participantFrames") or {}, what, 20).items():
            rows[_match(k, re.compile(r"[0-9]{1,3}"), what)] = _figures(v, what)
        told = [_flat(e, what) for e in _list(f.get("events") or [], what, MAX_EVENTS)]
        events += len(told)
        frames.append({"timestamp": _num(f.get("timestamp"), what, -1e6, 1e9), "participantFrames": rows, "events": told})
    if events > MAX_EVENTS:
        raise _wrong(what)
    return {"champions": ids, "participants": participants, "frames": frames}


def _items(rows) -> dict | None:
    if rows is None:
        return None
    what, out = "la table des objets", {}
    for k, v in _dict(rows, what, MAX_ITEMS).items():
        v = _dict(v, what)
        out[int(_match(str(k), re.compile(r"[0-9]{1,9}"), what))] = {
            "name": _label(v.get("name"), what, 80), "total": _int(v.get("total"), what, 0, 10 ** 6),
            **{f: bool(v.get(f)) for f in ITEM_FLAGS}}
    return out


def _rune_names(rows) -> dict | None:
    if rows is None:
        return None
    what = "le nom des runes"
    return {int(_match(str(k), re.compile(r"[0-9]{1,6}"), what)): {
        "name": _label(_dict(v, what).get("name"), what, 60), "key": _match(v.get("key"), WORD, what)}
        for k, v in _dict(rows, what, MAX_RUNES).items()}


def _image(value, most: int, magic: bytes, what: str) -> bytes | None:
    """L'image décodée. Son contenu reste à contrôler par qui la sert : seuls le début et la taille sont vus ici."""
    if value is None:
        return None
    if isinstance(value, bytes):
        data = value
    else:
        if not isinstance(value, str):
            raise _wrong("image (%s)" % what)
        if len(value) > most * 4 // 3 + 4:
            raise Refused("Image trop lourde (%s)." % what, "too_big")
        try:
            data = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise _wrong("image (%s)" % what) from None
    if len(data) > most:
        raise Refused("Image trop lourde (%s)." % what, "too_big")
    if not data.startswith(magic):
        raise _wrong("image (%s)" % what)
    return data


def _portraits(rows, known: list[str]) -> dict[str, bytes]:
    rows = _dict(rows or {}, "les portraits", MAX_PLAYERS)
    if set(rows) - set(known):
        raise _wrong("un portrait ne correspond à aucun joueur")
    return {k: _image(v, MAX_PORTRAIT, b"\x89PNG\r\n\x1a\n", "portrait") for k, v in rows.items() if v is not None}


# ------------------------------------------------------------------- outils
def with_me(releve: dict, champion: str | None) -> dict:
    """Le même relevé, raconté à un autre joueur (« Qui es-tu ? »). Rien d'autre ne change."""
    if champion is None:
        return dict(releve, me=None)
    if champion not in [p["champion"] for p in releve["players"]]:
        raise Refused("Ce champion n'est pas dans cette partie.")
    return dict(releve, me={"champion": champion, "source": "choice"})


def without_images(releve: dict) -> dict:
    """Ce qui suffit pour refaire l'analyse : tout, sauf la carte et les portraits (à ranger à part)."""
    return dict(releve, map=None, portraits={})


def dump(releve: dict) -> bytes:
    """Un relevé contrôlé → les octets à ranger (JSON compressé), que `read` saura relire à l'identique."""
    code = lambda data: None if data is None else base64.b64encode(data).decode("ascii")            # noqa: E731
    doc = dict(releve, map=code(releve["map"]), portraits={k: code(v) for k, v in releve["portraits"].items()})
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return gzip.compress(raw, 6, mtime=0)
