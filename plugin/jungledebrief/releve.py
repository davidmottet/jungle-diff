"""Le relevé : ce que la capture a mesuré, sans phrase ni jugement. Ici on l'écrit ; l'analyse le lit.

Le format est décrit champ par champ dans docs/RELEVE.md. `write` lit les fichiers d'une capture et désigne chaque joueur
par son champion : les pseudos sont retirés ici, à la source. `pack` relit tout une dernière fois avant l'envoi et
refuse de partir s'il reste un pseudo.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import math
import os
import re
import unicodedata

from . import __version__, rofl, settings

FORMAT = 2
MAX_GZIP = 4_000_000                    # limites du site : au-delà, il refuserait la partie
MAX_JSON = 24_000_000
MAX_MAP = 400_000
MAX_PORTRAIT = 100_000
#: le trajet brut écrit par la reconnaissance ; une capture plus ancienne n'a que tracks.json et analysis.json
POSITIONS = "positions.json"

CHAMPION_RE = re.compile(r"^[A-Za-z0-9]{1,30}$")
VERSION_RE = re.compile(r"^[0-9A-Za-z.+-]{1,20}$")
WORD_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
TARGET_RE = re.compile(r"^(?:Turret|Barracks|Inhib|HQ|Nexus|Obelisk)_[A-Za-z0-9_]{1,50}$")

TEAMS = ("blue", "red")
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
#: chiffres de fin d'un joueur, lus dans le fichier du replay
STATS = ("kills", "deaths", "assists", "cs", "jungle_cs", "gold", "gold_spent", "level", "vision", "damage_champions",
         "damage_objectives", "damage_turrets", "damage_taken", "heal", "wards_placed", "wards_killed", "control_wards",
         "time_dead", "minions", "jungle_cs_own", "jungle_cs_enemy", "objectives_stolen", "cc_time", "mitigated",
         "heal_team", "shield_team", "damage_total", "damage_physical", "damage_magic", "damage_true", "multikill",
         "spree", "dragons", "barons", "heralds", "horde", "atakhan", "turrets", "inhibitors", "xp")
ITEM_KEYS = ("name", "total", "completed", "boots_done", "trinket", "consumable")
#: ce qui part de la chronologie du client : ces champs, et rien d'autre. Jamais un nom, une icône ni un identifiant.
CLIENT_STATS = ("kills", "deaths", "assists", "win", "champLevel", "goldEarned", "goldSpent", "totalMinionsKilled",
                "neutralMinionsKilled", "neutralMinionsKilledTeamJungle", "neutralMinionsKilledEnemyJungle",
                "visionScore", "wardsPlaced", "wardsKilled", "visionWardsBoughtInGame", "sightWardsBoughtInGame",
                "totalDamageDealt", "totalDamageDealtToChampions", "physicalDamageDealtToChampions",
                "magicDamageDealtToChampions", "trueDamageDealtToChampions", "damageDealtToObjectives",
                "damageDealtToTurrets", "totalDamageTaken", "damageSelfMitigated", "totalHeal", "timeCCingOthers",
                "totalTimeCrowdControlDealt", "longestTimeSpentLiving", "largestMultiKill", "largestKillingSpree",
                "doubleKills", "tripleKills", "quadraKills", "pentaKills", "turretKills", "inhibitorKills",
                "firstBloodKill", "firstBloodAssist", "firstTowerKill", "firstTowerAssist", "gameEndedInSurrender",
                "gameEndedInEarlySurrender", "item0", "item1", "item2", "item3", "item4", "item5", "item6")
CLIENT_FRAME = ("participantId", "totalGold", "currentGold", "xp", "level", "minionsKilled", "jungleMinionsKilled",
                "position")
CLIENT_EVENT = ("timestamp", "type", "participantId", "killerId", "victimId", "creatorId", "killerTeamId", "teamId",
                "assistingParticipantIds", "position", "monsterType", "monsterSubType", "buildingType", "laneType",
                "towerType", "wardType", "itemId", "beforeId", "afterId", "level", "skillSlot", "levelUpType")
#: les mots du format et ceux du jeu : un pseudo identique à l'un d'eux ne peut pas être distingué, et ne dit rien
GAME_WORDS = frozenset(w.casefold() for w in """
choice name auto manual simulation rofl replay live minimap client blue red top jungle middle bottom utility
GameStart GameEnd MinionsSpawning FirstBrick FirstBlood FirstTurret ChampionKill TurretKilled InhibKilled InhibRespawned
InhibRespawningSoon DragonKill HeraldKill BaronKill HordeKill AtakhanKill Multikill Ace Air Earth Fire Water Hextech
Chemtech Elder CHAMPION_KILL ELITE_MONSTER_KILL BUILDING_KILL ITEM_PURCHASED ITEM_SOLD ITEM_DESTROYED ITEM_UNDO
SKILL_LEVEL_UP LEVEL_UP WARD_PLACED WARD_KILL TURRET_PLATE_DESTROYED PAUSE_END GAME_END DRAGON_SOUL_GIVEN
CHAMPION_SPECIAL_KILL OBJECTIVE_BOUNTY_PRESTART OBJECTIVE_BOUNTY_FINISH DRAGON BARON_NASHOR RIFTHERALD HORDE ATAKHAN
AIR_DRAGON EARTH_DRAGON FIRE_DRAGON WATER_DRAGON HEXTECH_DRAGON CHEMTECH_DRAGON ELDER_DRAGON _DRAGON TOWER_BUILDING
INHIBITOR_BUILDING TOP_LANE MID_LANE BOT_LANE OUTER_TURRET INNER_TURRET BASE_TURRET NEXUS_TURRET UNDEFINED_TURRET
YELLOW_TRINKET CONTROL_WARD SIGHT_WARD BLUE_TRINKET TEEMO_MUSHROOM UNDEFINED NORMAL EVOLVE
""".split())


class ReleveError(Exception):
    """Une capture dont on ne peut pas tirer de relevé, expliqué en clair."""


# ---------------------------------------------------------- petites lectures
def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _number(v):
    return v if type(v) in (int, float) and math.isfinite(v) else None


def _integer(v) -> int | None:
    v = _number(v)
    return int(v) if v is not None and v == int(v) else None


def _word(v, pattern=WORD_RE) -> str | None:
    return v if isinstance(v, str) and pattern.match(v) else None


def _dicts(rows) -> list[dict]:
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _within(v, lo: float, hi: float):
    v = _number(v)
    return v if v is not None and lo <= v <= hi else None


# ------------------------------------------------------------------- partie
def game_number(meta: dict) -> int | None:
    """Numéro de la partie chez Riot ; aucun pour une partie simulée (le sien est inventé)."""
    if meta.get("simulated"):
        return None
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    number = replay.get("game_id") or rofl.game_id_from_name(str(replay.get("file") or ""))
    try:
        return int(number) if number else None
    except (TypeError, ValueError):
        return None


def uid_for(sid: str, meta: dict) -> str:
    return hashlib.sha256(("jungle-diff:%s" % (game_number(meta) or sid)).encode("utf-8")).hexdigest()


def recognised(session_dir: str) -> dict | None:
    """Ce que la reconnaissance a écrit : trajets, part de temps vue, qualité. None si elle n'a jamais abouti.

    Une capture d'avant le relevé n'a pas de positions.json : ses trajets et sa qualité sont dans son ancien débrief."""
    read = lambda name: settings.read_json(os.path.join(session_dir, name))                      # noqa: E731
    saved, meta = read(POSITIONS), read("meta.json")
    if isinstance(saved, dict) and isinstance(saved.get("champions"), dict):
        return dict(saved, players=_dicts((meta or {}).get("players")))
    tracks, old = read("tracks.json"), read("analysis.json")
    if not isinstance(tracks, dict) or not isinstance(old, dict) or not _dicts(old.get("players")) \
            or not isinstance(tracks.get("champions"), dict):
        return None
    length = _number(tracks.get("length")) or _number((meta or {}).get("length"))
    if length is None:                               # captures des toutes premières versions
        length = max((len(t.get("x") or []) for t in tracks["champions"].values() if isinstance(t, dict)), default=0) - 1.0
    return {"length": length, "champions": tracks["champions"], "seen": old.get("seen") or {},
            "calibration": old.get("calibration") or {}, "frames": old.get("frames"), "players": _dicts(old["players"])}


def write(sid: str, session_dir: str, tables, portrait=None, images: bool = True) -> dict:
    """Le relevé d'une capture. ReleveError si ses champions n'ont pas encore été reconnus.

    `tables(meta)` rend (table des objets, numéro de champion → identifiant, nom des runes), vides si elles manquent ;
    `portrait(champion)` rend une image PNG ou None ; `images=False` laisse la carte et les portraits de côté.
    """
    meta = settings.read_json(os.path.join(session_dir, "meta.json"))
    base = recognised(session_dir)
    if not isinstance(meta, dict) or base is None or not base["length"] or base["length"] <= 0:
        raise ReleveError("Cette capture n'a pas encore été lue : relance l'analyse complète.")
    listed = [p for p in base["players"] if CHAMPION_RE.match(str(p.get("champion") or "")) and p.get("team") in TEAMS]
    names = {n.strip().casefold() for p in listed for n in (str(p.get("name") or ""), str(p.get("name") or "").split("#")[0])}
    players = [_player(p, names) for p in listed]
    known = [p["champion"] for p in players]
    if not players or len(set(known)) != len(known) or any(c not in base["champions"] for c in known):
        raise ReleveError("Les champions de cette capture n'ont pas été reconnus : relance l'analyse complète.")
    item_table, champion_keys, *more = tables(meta)
    for p, runes in zip(players, _runes(session_dir, meta, listed)):
        if runes:
            p["runes"] = runes
    me = next((p for p in listed if p.get("me")), None)
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    located = meta.get("minimap") if isinstance(meta.get("minimap"), dict) else {}
    created = _within(meta.get("created"), 1_230_768_000, 4_102_444_800)
    doc = {
        "format": FORMAT, "plugin": __version__, "uid": uid_for(sid, meta),
        "created": float(created if created is not None else os.path.getmtime(session_dir)),
        "order": game_number(meta), "simulated": bool(meta.get("simulated")),
        "capture": {
            "length": float(base["length"]), "game_version": _word(meta.get("game_version"), VERSION_RE),
            "game_length": _within(replay.get("game_length"), 0, 14400),
            "replay_length": _within(meta.get("replay_length"), 0, 14400),
            "captured_until": _within(meta.get("captured_until"), -60, 15000),
            "sample_dt": _within(meta.get("sample_dt"), 0, 600), "speed": _within(meta.get("speed"), 0, 1000),
            "mode": _word(meta.get("mode")), "frames": _integer(base.get("frames")),
            "players_source": _word(meta.get("players_source")),
            "still_spans": [[float(a), float(b)] for a, b in (
                s for s in meta.get("still_spans") or [] if isinstance(s, (list, tuple)) and len(s) == 2)
                if _number(a) is not None and _number(b) is not None],
            "minimap": {"verified": bool(located.get("verified")), "ambiguous": bool(located.get("ambiguous")),
                        "candidates": _integer(located.get("candidates")) or 0},
            "calibration": _calibration(base.get("calibration") or {}, known),
            "seen": {c: v for c, v in (base.get("seen") or {}).items() if c in known and _number(v) is not None}},
        "players": players,
        "me": {"champion": me["champion"], "source": "choice" if meta.get("me_source") == "choice" else "name"} if me else None,
        "end": _end(meta, listed),
        "tracks": {"step": 1.0, "champions": {c: _track(base["champions"][c]) for c in base["champions"] if c in known}},
        "buildings": _buildings(settings.read_json(os.path.join(session_dir, "structs.json"))),
        "live": _live(session_dir, listed),
        "client": _client(session_dir, listed, champion_keys)}
    doc["items"] = {str(i): {k: item_table[i].get(k) for k in ITEM_KEYS} for i in sorted(_used_items(doc)) if i in item_table} \
        if item_table else None
    chosen = {i for p in players for i in (p["runes"]["picks"] + p["runes"]["trees"] if p.get("runes") else [])}
    names_of_runes = {i: r for i, r in (more[0] if more else {}).items() if i in chosen and _word(r.get("key")) and "#" not in str(r["name"])}
    doc["runes"] = {str(i): {"name": str(r["name"])[:60], "key": r["key"]} for i, r in sorted(names_of_runes.items())} or None
    doc["map"] = doc["portraits"] = None
    if images:
        background = _file(os.path.join(session_dir, "map.jpg"), MAX_MAP, b"\xff\xd8\xff")
        doc["map"] = _b64(background) if background else None
        shown = {c: portrait(c) if portrait else None for c in known}
        doc["portraits"] = {c: _b64(d) for c, d in shown.items()
                            if d and len(d) <= MAX_PORTRAIT and d.startswith(b"\x89PNG\r\n\x1a\n")}
    return doc


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _file(path: str, limit: int, magic: bytes) -> bytes | None:
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
    except OSError:
        return None
    return data if data.startswith(magic) and len(data) <= limit else None


def _stats(row: dict) -> dict:
    out = {k: _number(row[k]) for k in STATS if k in row}
    if "win" in row:
        out["win"] = row["win"] if type(row["win"]) is bool else None
    if isinstance(row.get("items"), list):
        out["items"] = [i for i in map(_integer, row["items"]) if i is not None]
    return out


def _label(text, champion: str, names=()) -> str:
    """Le nom affiché d'un champion. S'il est aussi le pseudo de quelqu'un de la partie, on s'en tient à l'identifiant."""
    text = str(text or champion)[:40]
    return text if text.isprintable() and "#" not in text and text.casefold() not in names else champion


def _player(p: dict, names) -> dict:
    out = {"champion": p["champion"], "champion_name": _label(p.get("champion_name"), p["champion"], names), "team": p["team"],
           "position": p.get("position") if p.get("position") in ROLES else ""}
    if _number(p.get("identified_score")) is not None:
        out["identified_score"] = p["identified_score"]
    out.update(_stats(p))
    return out


def _calibration(cal: dict, known: list[str]) -> dict:
    out = {k: _number(cal[k]) for k in ("quality", "diameter", "zoom", "ring_radius", "ring_seen") if k in cal}
    if isinstance(cal.get("typical"), dict):
        out["typical"] = {c: v for c, v in cal["typical"].items() if c in known and _number(v) is not None}
    if isinstance(cal.get("tried"), list):
        out["tried"] = [[_number(v) for v in row] for row in cal["tried"] if isinstance(row, (list, tuple)) and len(row) == 3]
    return out


def _track(tr: dict) -> dict:
    xs, ys = list(tr.get("x") or []), list(tr.get("y") or [])
    xs, ys = [_number(v) for v in xs], [_number(v) for v in ys] + [None] * (len(xs) - len(ys))
    inf = [1 if v else 0 for v in tr.get("inf") or []]
    return {"x": [None if y is None else x for x, y in zip(xs, ys)], "y": [None if x is None else y for x, y in zip(xs, ys)],
            "inf": (inf + [0] * len(xs))[:len(xs)]}


def _buildings(structs) -> dict | None:
    """Les pixels comptés sur chaque image, rangés par bâtiment (une colonne se compresse bien mieux qu'une ligne)."""
    if not isinstance(structs, dict) or not structs.get("counts") or not isinstance(structs.get("times"), list):
        return None
    rows = [r for r in structs["counts"] if isinstance(r, list) and len(r) == 30]
    if len(rows) != len(structs["times"]) or len(rows) != len(structs["counts"]):
        return None
    return {"times": structs["times"], "pixels": [list(c) for c in zip(*rows)]}


# ------------------------------------------------------- fin de partie, relue
def _reread(meta: dict, players: list[dict]) -> dict[str, dict]:
    """Champion → sa ligne dans le fichier du replay, relu après coup. Vide si le fichier n'est plus là."""
    path = (meta.get("replay") or {}).get("path") if isinstance(meta.get("replay"), dict) else None
    if not path or not os.path.exists(path):
        return {}
    try:
        raw = rofl.read(path)
    except Exception:
        return {}
    by_norm = {_norm(p["champion"]): p["champion"] for p in players}
    by_norm.update({_norm(p.get("champion_name")): p["champion"] for p in players if p.get("champion_name")})
    by_name = {_norm(p.get("name")): p["champion"] for p in players if p.get("name")}
    rows = ((by_norm.get(_norm(rp.get("champion"))) or by_name.get(_norm(rp.get("name"))), rp) for rp in raw.get("players") or [])
    return {champ: rp for champ, rp in rows if champ}


def _runes(session_dir: str, meta: dict, players: list[dict]) -> list[dict | None]:
    """Les runes de chaque joueur : celles du fichier du replay, sinon ce que le jeu en a dit (la clé de voûte et les arbres)."""
    found = {p["champion"]: _picks(p.get("runes")) for p in players}
    if not any(found.values()):
        found = {c: _picks(row.get("runes")) for c, row in _reread(meta, players).items()}
    if not any(found.values()):
        final = settings.read_json(os.path.join(session_dir, "live_final.json"))
        for champ, row in _by_player(_dicts(final.get("allPlayers")), players).items() if isinstance(final, dict) else ():
            runes = row.get("runes")
            if isinstance(runes, dict):
                number = lambda k: (runes.get(k) or {}).get("id") if isinstance(runes.get(k), dict) else None     # noqa: E731
                found[champ] = _picks({"picks": [number("keystone")], "trees": [number("primaryRuneTree"), number("secondaryRuneTree")],
                                       "shards": []})
    return [found.get(p["champion"]) for p in players]


def _picks(runes) -> dict | None:
    if not isinstance(runes, dict):
        return None
    out = {k: [n for n in map(_integer, runes.get(k) or []) if n and 0 < n < 10 ** 6][:most]
           for k, most in (("picks", 6), ("trees", 2), ("shards", 3))}
    return out if out["picks"] else None


def _end(meta: dict, players: list[dict]) -> dict | None:
    """Les chiffres du fichier du replay, quand la capture a été faite par une version qui ne les lisait pas tous."""
    ours = [_stats(p) for p in players]
    if any(p.get("items") is not None or p.get("gold_spent") is not None for p in ours) and \
            any("damage_total" in p for p in players):
        return None
    return {c: {k: v for k, v in _stats(row).items() if v is not None} for c, row in _reread(meta, players).items()} or None


def score_of(session_dir: str, champion: str, players: list[dict], champion_keys: dict[int, str]) -> dict:
    """Résultat et score d'un joueur quand le fichier du replay ne les donnait pas : ceux du client, sinon du jeu."""
    game = settings.read_json(os.path.join(session_dir, "client_game.json"))
    ids = client_participants(game, players, champion_keys) if isinstance(game, dict) else None
    for part in _dicts(game.get("participants")) if ids else []:
        if ids.get(part.get("participantId")) == champion and isinstance(part.get("stats"), dict):
            return _pick(part["stats"], ("win", "kills", "deaths", "assists"))
    return ((_live(session_dir, players) or {}).get("final") or {}).get(champion) or {}


# --------------------------------------------- ce que le jeu a dit au replay
def _champion_of(row: dict, known: dict[str, str]) -> str | None:
    return known.get(_norm(str(row.get("rawChampionName") or row.get("championName") or row.get("champion") or "").rsplit("_", 1)[-1]))


def _name_of(name) -> str:
    """Un pseudo sans son « #tag », ses espaces ni ses majuscules."""
    return "".join(str(name or "").split("#")[0].split()).casefold()


def _by_player(rows: list[dict], players: list[dict]) -> dict[str, dict]:
    """Champion → sa ligne. Le pseudo passe avant le champion affiché : le jeu donne à Neeko déguisée et à Viego dans un
    corps le nom de l'autre champion, qui figure alors deux fois. Un pseudo porté par deux joueurs ne désigne personne."""
    known = {_norm(p["champion"]): p["champion"] for p in players}
    names = [_name_of(p.get("name")) for p in players]
    owner = {n: p["champion"] for n, p in zip(names, players) if n and names.count(n) == 1}
    out: dict[str, dict] = {}
    rest = []
    for row in rows:
        champ = owner.get(_name_of(row.get("riotIdGameName") or row.get("name") or row.get("summonerName")))
        if champ:
            out[champ] = row
        else:
            rest.append(row)
    for row in rest:
        champ = _champion_of(row, known)
        if champ:
            out.setdefault(champ, row)
    return out


def _live_names(live: dict, players: list[dict]) -> dict[str, str]:
    """Pseudo (en minuscules) → champion."""
    by_name: dict[str, str] = {}
    for champ, p in _by_player(_dicts(live.get("allPlayers")), players).items():
        riot = str(p.get("riotId") or "")
        for n in (p.get("riotIdGameName"), p.get("summonerName"), riot, riot.split("#")[0]):
            if n:
                by_name[str(n).lower()] = champ
    for p in players:
        if p.get("name"):
            by_name.setdefault(str(p["name"]).lower(), p["champion"])
    return by_name


def _live(session_dir: str, players: list[dict]) -> dict | None:
    told = settings.read_json(os.path.join(session_dir, "live_final.json"))
    told = told if isinstance(told, dict) else {}
    out: dict = {"events": None, "final": None, "samples": _samples(os.path.join(session_dir, "live.jsonl"), players)}
    events = (told.get("events") or {}).get("Events") if isinstance(told.get("events"), dict) else None
    if isinstance(events, list):
        by_name = _live_names(told, players)
        who = lambda name: by_name.get(str(name or "").lower())                                  # noqa: E731
        out["events"] = [_live_event(e, who) for e in _dicts(events)
                         if _number(e.get("EventTime")) is not None and _word(e.get("EventName"))]
        out["final"] = {}
        for champ, p in _by_player(_dicts(told.get("allPlayers")), players).items():
            scores = p.get("scores") if isinstance(p.get("scores"), dict) else {}
            row = {k: _number(scores.get(k)) for k in ("kills", "deaths", "assists")}
            row.update(cs=_number(scores.get("creepScore")), level=_number(p.get("level")))
            out["final"][champ] = {k: v for k, v in row.items() if v is not None}
            out["final"][champ]["items"] = [int(i["itemID"]) for i in _dicts(p.get("items")) if _integer(i.get("itemID"))]
    return out if any(v is not None for v in out.values()) else None


def _live_event(e: dict, who) -> dict:
    """Un événement du jeu, joueurs désignés par leur champion. « Recipient », « Acer » : des pseudos, laissés là."""
    out = {"name": e["EventName"], "t": float(e["EventTime"]), "killer": who(e.get("KillerName")),
           "assisters": [a for a in (who(x) for x in e.get("Assisters") or []) if a]}
    if who(e.get("VictimName")):
        out["victim"] = who(e["VictimName"])
    if _word(e.get(e["EventName"]), TARGET_RE):              # « TurretKilled » : « Turret_T1_C_05_A »
        out["target"] = e[e["EventName"]]
    if _word(e.get("DragonType")):
        out["dragon"] = e["DragonType"]
    if str(e.get("Stolen", "")).lower() == "true":
        out["stolen"] = True
    return out


def _samples(path: str, players: list[dict]) -> dict | None:
    """Niveau, score, sbires et objets de chaque joueur, relevés toutes les 5 secondes, rangés par joueur."""
    if not os.path.exists(path):
        return None
    champs = [p["champion"] for p in players]
    columns = ("level", "cs", "kills", "deaths", "assists", "dead")
    times: list[float] = []
    rows: dict[str, dict] = {c: {**{k: [] for k in columns}, "items": []} for c in champs}
    held: dict = {c: None for c in champs}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            seen = _by_player(_dicts(row.get("players")), players)
            # Un champion non reconnu (nom inattendu) ne doit pas faire perdre le relevé des neuf autres.
            if len(seen) < max(2, (len(champs) + 1) // 2) or _number(row.get("t")) is None:
                continue
            if times and row["t"] <= times[-1]:
                continue                       # retour en arrière du replay : on garde le premier passage
            times.append(float(row["t"]))
            for champ in champs:
                p, out = seen.get(champ) or {}, rows[champ]
                scores = p.get("scores") if isinstance(p.get("scores"), dict) else {}
                values = (p.get("level"), scores.get("creepScore"), scores.get("kills"), scores.get("deaths"),
                          scores.get("assists"))
                for k, v in zip(columns, values):
                    out[k].append(_number(v))
                out["dead"].append(1 if p.get("dead") else 0)
                items = [_held(i) for i in p["items"] if isinstance(i, list) and i and _integer(i[0]) is not None] \
                    if isinstance(p.get("items"), list) else None
                if len(times) == 1 or items != held[champ]:
                    out["items"].append([len(times) - 1, items])
                    held[champ] = items
    return {"t": times, "champions": rows} if times else None


def _held(item: list) -> list:
    """[numéro de l'objet, nombre, prix donné par le jeu]"""
    count, price = (item + [None, None])[1:3]
    return [int(item[0]), max(0, _integer(count) or 1), _within(price, 0, 1e6)]


# ------------------------------------------------------ chronologie du client
def client_participants(game: dict, players: list[dict], champion_keys: dict[int, str]) -> dict[int, str] | None:
    """Numéro de participant → champion, d'après le numéro de champion puis, à défaut, le pseudo."""
    known = {p["champion"] for p in players}
    by_name = {_norm(p.get("name")): p["champion"] for p in players if p.get("name")}
    names = {}
    for ident in _dicts(game.get("participantIdentities")):
        player = ident.get("player") if isinstance(ident.get("player"), dict) else {}
        names[ident.get("participantId")] = _norm(player.get("gameName") or player.get("summonerName"))
    out: dict[int, str] = {}
    for part in _dicts(game.get("participants")):
        pid = _integer(part.get("participantId"))
        champ = champion_keys.get(part.get("championId"))
        if champ not in known:
            champ = by_name.get(names.get(pid) or "")
        if champ and pid is not None:
            out[pid] = champ
    if len(out) != len(known) or len(set(out.values())) != len(known):
        return None
    return out


def _client(session_dir: str, players: list[dict], champion_keys: dict[int, str]) -> dict | None:
    """La chronologie gardée par le client : les mêmes champs que chez lui, réduits à ce qui décrit le jeu."""
    game = settings.read_json(os.path.join(session_dir, "client_game.json"))
    timeline = settings.read_json(os.path.join(session_dir, "client_timeline.json"))
    if not isinstance(game, dict) or not isinstance(timeline, dict):
        return None
    ids = client_participants(game, players, champion_keys)
    participants = []
    for part in _dicts(game.get("participants")):
        if _integer(part.get("participantId")) is not None:
            participants.append({"participantId": int(part["participantId"]), "stats":
                                 _pick(part["stats"], CLIENT_STATS) if isinstance(part.get("stats"), dict) else None})
    frames = []
    for f in _dicts(timeline.get("frames")):
        if _number(f.get("timestamp")) is None:
            continue
        rows = f.get("participantFrames") if isinstance(f.get("participantFrames"), dict) else {}
        frames.append({"timestamp": f["timestamp"],
                       "participantFrames": {str(k): _pick(v, CLIENT_FRAME) for k, v in rows.items()
                                             if isinstance(v, dict) and re.match(r"^\d{1,3}$", str(k))},
                       "events": [_pick(e, CLIENT_EVENT) for e in _dicts(f.get("events"))
                                  if _number(e.get("timestamp")) is not None]})
    return {"champions": {str(k): v for k, v in ids.items()} if ids else None, "participants": participants, "frames": frames}


def _pick(row: dict, keys) -> dict:
    out = {}
    for k in keys:
        v = row.get(k)
        if type(v) is bool or _number(v) is not None or (isinstance(v, str) and (v == "" or WORD_RE.match(v))):
            out[k] = v
        elif isinstance(v, dict):
            out[k] = {a: _number(v.get(a)) for a in ("x", "y")}
        elif isinstance(v, list):
            out[k] = [int(i) for i in v if _integer(i) is not None]
    return out


def _used_items(doc: dict) -> set[int]:
    """Les objets cités dans ce relevé : seuls ceux-là sont décrits."""
    found: set[int] = set()
    live, client = doc["live"] or {}, doc["client"] or {}
    for row in doc["players"] + list((doc["end"] or {}).values()) + list((live.get("final") or {}).values()):
        found.update(row.get("items") or [])
    for row in ((live.get("samples") or {}).get("champions") or {}).values():
        found.update(i[0] for _at, items in row["items"] for i in items or [])
    for part in client.get("participants") or []:
        found.update(v for k, v in (part["stats"] or {}).items() if k.startswith("item") and _integer(v))
    for frame in client.get("frames") or []:
        for e in frame["events"]:
            found.update(e[k] for k in ("itemId", "beforeId", "afterId") if _integer(e.get(k)))
    return found


# ------------------------------------------------------------------- pseudos
def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _flat(key) -> str:
    return str(key).replace("_", "").lower()


def _is_player(obj: dict) -> bool:
    return any(_flat(k) in ("champion", "championname", "championid", "team", "teamid", "position", "riotid")
               for k in obj)


def collect_names(*docs) -> set[str]:
    """Tous les pseudos cités dans ces fichiers, d'après les champs qui servent à ça.

    Une tourelle qui tue un champion est écrite comme un joueur, dans « KillerName ». Son nom part aussi dans le relevé quand elle tombe :
    le prendre pour un pseudo bloquerait la partie. Dans les événements seulement : le même nom dans la liste des joueurs reste un pseudo."""
    out: set[str] = set()

    def add(value) -> None:
        if isinstance(value, str) and value.strip():
            out.add(_nfc(value.strip()))

    def add_actor(value) -> None:
        if not _word(value, TARGET_RE):
            add(value)

    def walk(obj) -> None:
        if isinstance(obj, dict):
            player = _is_player(obj)
            flat = {_flat(k): v for k, v in obj.items()}
            for name, tag in (("gamename", "tagline"), ("riotidgamename", "riotidtagline")):
                if isinstance(flat.get(name), str) and isinstance(flat.get(tag), str) and flat[tag].strip():
                    add("%s#%s" % (flat[name].strip(), flat[tag].strip()))
            for k, v in obj.items():
                key = _flat(k)
                if key in ("riotid", "riotidgamename", "gamename", "summonername", "playername", "pseudo", "nickname",
                           "me") or (key == "name" and player):
                    add(v)
                elif key in ("killername", "victimname", "recipient", "acer"):
                    add_actor(v)
                elif key == "assisters" and isinstance(v, list):
                    for n in v:
                        add_actor(n)
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
    for doc in docs:
        walk(doc)
    return out


def names_of(session_dir: str, my_name=None) -> set[str]:
    """Les pseudos cités par une capture : ceux qu'on cherche dans le relevé avant de l'envoyer."""
    docs: list = [{"pseudo": my_name}]
    for name in ("meta.json", "analysis.json", "client_game.json", "live_final.json"):
        docs.append(settings.read_json(os.path.join(session_dir, name)))
    try:
        with open(os.path.join(session_dir, "live.jsonl"), encoding="utf-8", errors="replace") as f:
            docs += [json.loads(line) for line in f if line.lstrip().startswith("{") and line.rstrip().endswith("}")]
    except (OSError, ValueError):
        pass
    return collect_names(*docs)


def leaks(doc: dict, names) -> bool:
    """Reste-t-il un pseudo dans ce relevé ? Tout texte est relu, noms de champs compris.

    Un pseudo qui est aussi un nom de champion de la partie, un nom d'objet ou un mot du jeu ne prouve rien : écarté."""
    ordinary = set(GAME_WORDS)
    for p in doc["players"]:
        ordinary.update((p["champion"].casefold(), p["champion_name"].casefold()))
    ordinary.update(str(i["name"]).casefold() for i in (doc["items"] or {}).values())
    ordinary.update(str(r[k]).casefold() for r in (doc.get("runes") or {}).values() for k in ("name", "key"))
    exact, free = set(), set()
    for full in names:
        full = _nfc(str(full)).strip()
        short = full.split("#")[0].strip()
        for n in {full, short, "".join(full.split()), "".join(short.split())}:
            if n and n.casefold() not in ordinary:
                exact.add(n.casefold())
                if "#" in n or len(n) >= 4:          # plus court, il se retrouverait dans des mots ordinaires
                    free.add(n)
    pattern = re.compile("|".join(re.escape(n) if "#" in n else r"(?<!\w)%s(?!\w)" % re.escape(n)
                                  for n in sorted(free, key=len, reverse=True)), re.IGNORECASE) if free else None
    for text, is_field in _texts({k: v for k, v in doc.items() if k not in ("map", "portraits")}):
        text = _nfc(text)
        if text.casefold() in ordinary or (is_field and (text in _FIELDS or text.isdigit())):
            continue
        if text.strip().casefold() in exact or "#" in text or (pattern and pattern.search(text)):
            return True
    return False


#: les noms de champs du format, écrits par ce module : ils ne viennent d'aucun fichier
_FIELDS = frozenset(STATS + ITEM_KEYS + CLIENT_STATS + CLIENT_FRAME + CLIENT_EVENT) | frozenset("""
format plugin uid created order simulated capture players me end tracks buildings live client items map portraits length
game_version game_length replay_length captured_until sample_dt speed mode frames players_source still_spans minimap
calibration seen verified ambiguous candidates quality diameter zoom ring_radius ring_seen typical tried champion
champion_name team position identified_score win source step champions x y inf times pixels events final samples name t
killer victim assisters target dragon stolen dead participants participantFrames stats runes picks trees shards key
""".split())


def _texts(obj):
    """(texte, est-ce un nom de champ), partout. Pas les nombres : « 12345 » y serait un chiffre de jeu, pas un pseudo."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k), True
            yield from _texts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v)
    elif isinstance(obj, str):
        yield obj, False


def pack(doc: dict, names) -> bytes:
    """Le corps compressé. Dernière relecture avant l'envoi : s'il reste un pseudo, rien ne part."""
    if leaks(doc, names):
        raise ReleveError("Un pseudo n'a pas pu être retiré de cette partie : rien n'a été envoyé.")
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    body = gzip.compress(raw, 6, mtime=0)
    if len(raw) > MAX_JSON or len(body) > MAX_GZIP:
        raise ReleveError("Cette partie est trop lourde pour le site.")
    return body
