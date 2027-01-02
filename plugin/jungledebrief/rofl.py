"""Lecture des informations lisibles d'un fichier replay (.rofl).

Le contenu de la partie est chiffré ; seul un bloc JSON est en clair. Il donne
la durée, la version du jeu et les statistiques de fin de partie des 10 joueurs.
Plutôt que de dépendre de la structure exacte du fichier (elle a changé avec le
format ROFL2), on cherche ce bloc JSON directement.
"""
from __future__ import annotations

import json
import os

MARKERS = [b'{"gameLength"', b'"statsJson"']
POSITIONS = {"TOP": "TOP", "JUNGLE": "JUNGLE", "MIDDLE": "MIDDLE", "MID": "MIDDLE", "BOTTOM": "BOTTOM",
             "ADC": "BOTTOM", "UTILITY": "UTILITY", "SUPPORT": "UTILITY"}
# Un replay peut venir de n'importe qui : au-delà, le fichier est refusé au lieu de remplir la mémoire.
MAX_BLOCK = 2_000_000                   # octets lus pour le bloc JSON (une vraie partie en prend bien moins)
MAX_PLAYERS = 20
MAX_NAME = 60


class RoflError(Exception):
    pass


def _find_json(data: bytes) -> dict:
    decoder = json.JSONDecoder()
    starts: list[int] = []
    pos = data.rfind(MARKERS[0])
    while pos != -1 and len(starts) < 4:
        starts.append(pos)
        pos = data.rfind(MARKERS[0], 0, pos)
    pos = data.rfind(MARKERS[1])
    tries = 0
    while pos != -1 and tries < 4:
        brace = data.rfind(b"{", max(0, pos - 4096), pos)
        while brace != -1 and tries < 40:
            starts.append(brace)
            brace = data.rfind(b"{", max(0, pos - 4096), brace)
            tries += 1
        pos = data.rfind(MARKERS[1], 0, pos)
    for start in starts:
        text = data[start:start + MAX_BLOCK].decode("utf-8", errors="replace")
        try:
            obj, _ = decoder.raw_decode(text)
        except ValueError:
            continue
        if isinstance(obj, dict) and ("statsJson" in obj or "gameLength" in obj):
            return obj
    raise RoflError("bloc d'informations introuvable dans le fichier")


def _ci(lower: dict, *keys: str):
    """La première valeur connue parmi ces champs. `lower` : les champs du fichier, en minuscules."""
    for k in keys:
        v = lower.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def _name(lower: dict, *keys: str) -> str:
    return str(_ci(lower, *keys) or "")[:MAX_NAME]


def _num(v, default=None):
    try:
        return int(float(v))
    except (TypeError, ValueError, OverflowError):
        return default


# Statistiques de fin de partie reprises telles quelles quand le fichier les donne
# (nom dans l'appli : noms possibles dans le fichier, selon les versions du jeu).
EXTRA_STATS = {
    "gold_spent": ("GOLD_SPENT", "goldSpent"),
    "minions": ("MINIONS_KILLED", "totalMinionsKilled"),
    "xp": ("EXP", "champExperience"),
    "damage_champions": ("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions"),
    "damage_objectives": ("TOTAL_DAMAGE_DEALT_TO_OBJECTIVES", "damageDealtToObjectives"),
    "damage_turrets": ("TOTAL_DAMAGE_DEALT_TO_TURRETS", "damageDealtToTurrets"),
    "damage_taken": ("TOTAL_DAMAGE_TAKEN", "totalDamageTaken"),
    "heal": ("TOTAL_HEAL", "totalHeal"),
    "wards_placed": ("WARD_PLACED", "wardsPlaced"),
    "wards_killed": ("WARD_KILLED", "wardsKilled"),
    "control_wards": ("VISION_WARDS_BOUGHT_IN_GAME", "visionWardsBoughtInGame"),
    "time_dead": ("TOTAL_TIME_SPENT_DEAD", "totalTimeSpentDead"),
    "cc_time": ("TIME_CCING_OTHERS", "timeCCingOthers"),
    "mitigated": ("TOTAL_DAMAGE_SELF_MITIGATED", "damageSelfMitigated"),
    "heal_team": ("TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates"),
    "shield_team": ("TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES", "totalDamageShieldedOnTeammates"),
    "damage_total": ("TOTAL_DAMAGE_DEALT", "totalDamageDealt"),
    "damage_physical": ("PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS", "physicalDamageDealtToChampions"),
    "damage_magic": ("MAGIC_DAMAGE_DEALT_TO_CHAMPIONS", "magicDamageDealtToChampions"),
    "damage_true": ("TRUE_DAMAGE_DEALT_TO_CHAMPIONS", "trueDamageDealtToChampions"),
    "multikill": ("LARGEST_MULTI_KILL", "largestMultiKill"),
    "spree": ("LARGEST_KILLING_SPREE", "largestKillingSpree"),
    "dragons": ("DRAGON_KILLS", "dragonKills"),
    "heralds": ("RIFT_HERALD_KILLS", "riftHeraldKills"),
    "horde": ("HORDE_KILLS", "hordeKills"),
    "atakhan": ("ATAKHAN_KILLS", "atakhanKills"),
    "barons": ("BARON_KILLS", "baronKills"),
    "turrets": ("TURRETS_KILLED", "turretKills", "TURRET_TAKEDOWNS"),
    "inhibitors": ("BARRACKS_KILLED", "inhibitorKills"),
    "objectives_stolen": ("OBJECTIVES_STOLEN", "objectivesStolen"),
}


def _items(raw: dict) -> list[int]:
    """Objets en inventaire à la fin de la partie (identifiants du jeu), dans l'ordre des emplacements."""
    out = []
    for slot in range(7):
        v = _num(_ci(raw, "ITEM%d" % slot, "item%d" % slot))
        if v:
            out.append(v)
    return out


def _runes(raw: dict) -> dict | None:
    """Les runes choisies : six runes (la clé de voûte d'abord), les deux arbres, les trois fragments."""
    take = lambda *keys: [_num(_ci(raw, k), 0) or 0 for k in keys]                              # noqa: E731
    out = {"picks": take(*("PERK%d" % i for i in range(6))), "trees": take("PERK_PRIMARY_STYLE", "PERK_SUB_STYLE"),
           "shards": take(*("STAT_PERK_%d" % i for i in range(3)))}
    return out if out["picks"][0] > 0 else None


def _player(raw: dict, index: int) -> dict:
    raw = {str(k).lower(): v for k, v in raw.items()}
    team_raw = str(_ci(raw, "TEAM", "teamId") or "")
    if team_raw in ("100", "ORDER", "blue"):
        team = "blue"
    elif team_raw in ("200", "CHAOS", "red"):
        team = "red"
    else:
        team = "blue" if index < 5 else "red"
    position = str(_ci(raw, "TEAM_POSITION", "INDIVIDUAL_POSITION", "teamPosition", "position") or "").upper()
    win = _ci(raw, "WIN", "win")
    minions = _num(_ci(raw, "MINIONS_KILLED", "totalMinionsKilled"), 0) or 0
    neutral = _num(_ci(raw, "NEUTRAL_MINIONS_KILLED", "neutralMinionsKilled"), 0) or 0
    return {
        "name": _name(raw, "RIOT_ID_GAME_NAME", "riotIdGameName", "NAME", "SUMMONER_NAME", "summonerName"),
        "tag": _name(raw, "RIOT_ID_TAG_LINE", "riotIdTagline", "riotIdTagLine"),
        "champion": _name(raw, "SKIN", "championName", "CHAMPION"),
        "team": team,
        "position": POSITIONS.get(position, ""),
        "win": (str(win).lower() in ("win", "true", "1")) if win is not None else None,
        "kills": _num(_ci(raw, "CHAMPIONS_KILLED", "kills")),
        "deaths": _num(_ci(raw, "NUM_DEATHS", "deaths")),
        "assists": _num(_ci(raw, "ASSISTS", "assists")),
        "cs": minions + neutral,
        "jungle_cs": neutral,
        "jungle_cs_own": _num(_ci(raw, "NEUTRAL_MINIONS_KILLED_YOUR_JUNGLE")),
        "jungle_cs_enemy": _num(_ci(raw, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE")),
        "gold": _num(_ci(raw, "GOLD_EARNED", "goldEarned")),
        "level": _num(_ci(raw, "LEVEL", "champLevel")),
        "vision": _num(_ci(raw, "VISION_SCORE", "visionScore")),
        "items": _items(raw),
        "runes": _runes(raw),
        **{name: _num(_ci(raw, *keys)) for name, keys in EXTRA_STATS.items()},
    }


def parse_metadata(obj: dict) -> dict:
    stats = obj.get("statsJson")
    if isinstance(stats, str):
        try:
            stats = json.loads(stats)
        except ValueError:
            stats = None
    players_raw = stats if isinstance(stats, list) else []
    if len(players_raw) > MAX_PLAYERS:
        raise RoflError("trop de joueurs dans le fichier : ce n'est pas un replay normal")
    players = [_player(p, i) for i, p in enumerate(players_raw) if isinstance(p, dict)]
    length_ms = _num(obj.get("gameLength"))
    return {
        "game_length": (length_ms / 1000.0) if length_ms else None,
        "game_version": str(obj.get("gameVersion") or "") or None,
        "players": players,
        "raw_keys": sorted({str(k) for p in players_raw if isinstance(p, dict) for k in p})[:400],
    }


def game_id_from_name(name: str) -> int | None:
    """Le numéro de la partie, lu dans le nom du fichier (« EUW1-7000000001.rofl » → 7000000001)."""
    import re
    m = re.search(r"(\d{6,})", os.path.basename(str(name or "")))
    return int(m.group(1)) if m else None


def read(path: str) -> dict:
    """Lit un fichier .rofl et renvoie {game_length, game_version, players, ...}."""
    size = os.path.getsize(path)
    if size > 400_000_000:
        raise RoflError("fichier trop volumineux pour un replay")
    with open(path, "rb") as f:
        data = f.read()
    meta = parse_metadata(_find_json(data))
    meta["file"] = os.path.basename(path)
    meta["game_id"] = game_id_from_name(meta["file"])
    meta["path"] = path
    meta["size"] = size
    meta["mtime"] = os.path.getmtime(path)
    return meta
