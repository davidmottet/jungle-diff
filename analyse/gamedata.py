"""Ce que l'on sait de la partie en dehors de la minimap, ramené à une seule forme.

Trois sources, de la plus riche à la plus simple ; chacune peut manquer :

1. la chronologie gardée par le client (or, expérience et sbires de chaque joueur minute par minute,
   achats d'objets, éliminations avec leur position, objectifs, bâtiments) ;
2. ce que le jeu sert pendant la lecture du replay (niveau, sbires et objets toutes les 5 secondes ;
   éliminations, objectifs et tourelles à la seconde près) ;
3. les statistiques de fin de partie du fichier replay.

Les heures sont en secondes de jeu, les joueurs sont désignés par leur champion.

Le plugin a lu ces sources, reconnu les joueurs et retiré les pseudos (docs/RELEVE.md) ; ici on les interprète.
"""
from __future__ import annotations

import re
import statistics

from . import geo

MONSTERS = {"DRAGON": "Dragon", "BARON_NASHOR": "Baron", "RIFTHERALD": "Herald", "HORDE": "Horde",
            "ATAKHAN": "Atakhan"}
LANES = {"TOP_LANE": "top", "MID_LANE": "mid", "BOT_LANE": "bot"}
TIERS = {"OUTER_TURRET": "outer", "INNER_TURRET": "inner", "BASE_TURRET": "base", "NEXUS_TURRET": "nexus"}
# Nom d'une tourelle dans les événements du jeu : « Turret_T1_C_05_A » (T1 : équipe bleue ; L, C, R : top, mid, bot).
TURRET_RE = re.compile(r"Turret_T(\d)_([LCR])_(\d+)", re.I)
INHIB_RE = re.compile(r"Barracks_T(\d)_([LCR])", re.I)
TURRET_TIERS = {"L": {3: "outer", 2: "inner", 1: "base"}, "R": {3: "outer", 2: "inner", 1: "base"},
                "C": {5: "outer", 4: "inner", 3: "base", 2: "nexus", 1: "nexus"}}
FINAL_KEYS = ("kills", "deaths", "assists", "cs", "jungle_cs", "gold", "gold_spent", "level", "vision", "items",
              "damage_champions", "damage_objectives", "damage_turrets", "damage_taken", "heal", "wards_placed",
              "wards_killed", "control_wards", "time_dead", "win", "minions", "jungle_cs_own", "jungle_cs_enemy",
              "objectives_stolen", "cc_time", "mitigated", "heal_team", "shield_team",
              "damage_total", "damage_physical", "damage_magic", "damage_true", "multikill", "spree",
              "dragons", "barons", "heralds", "horde", "atakhan", "turrets")


def _team_id(v) -> str | None:
    return {"100": "blue", "200": "red"}.get(str(v))


# ---------------------------------------------------------------------------
# 1. Chronologie du client
# ---------------------------------------------------------------------------

def from_client(client: dict, players: list[dict]) -> dict | None:
    """Séries par minute, éliminations, objectifs, bâtiments et achats lus dans la chronologie du client.

    None si le plugin n'a pas pu rattacher les dix participants aux champions de la partie."""
    ids = client["champions"]
    if not ids:
        return None
    team_of = {p["champion"]: p["team"] for p in players}
    champs = [p["champion"] for p in players]
    minutes = {"t": [], "gold": {c: [] for c in champs}, "gold_now": {c: [] for c in champs},
               "xp": {c: [] for c in champs}, "level": {c: [] for c in champs},
               "cs": {c: [] for c in champs}, "jungle_cs": {c: [] for c in champs}}
    kills, objectives, buildings = [], [], []
    purchases: dict[str, list[dict]] = {c: [] for c in champs}
    for frame in client["frames"]:
        frames = frame.get("participantFrames") or {}
        by_id = {}
        for key, pf in frames.items():
            if isinstance(pf, dict):
                by_id[int(pf.get("participantId") or key)] = pf
        if all(pid in by_id for pid in ids):
            minutes["t"].append(frame["timestamp"] / 1000.0)
            for pid, champ in ids.items():
                pf = by_id[pid]
                lane, jungle = int(pf.get("minionsKilled") or 0), int(pf.get("jungleMinionsKilled") or 0)
                minutes["gold"][champ].append(int(pf.get("totalGold") or 0))
                minutes["gold_now"][champ].append(int(pf.get("currentGold") or 0))
                minutes["xp"][champ].append(int(pf.get("xp") or 0))
                minutes["level"][champ].append(int(pf.get("level") or 1))
                minutes["cs"][champ].append(lane + jungle)
                minutes["jungle_cs"][champ].append(jungle)
        for e in frame.get("events") or []:
            if not isinstance(e, dict) or not isinstance(e.get("timestamp"), (int, float)):
                continue
            t, kind = e["timestamp"] / 1000.0, str(e.get("type") or "")
            pos = e.get("position") if isinstance(e.get("position"), dict) else {}
            x, y = pos.get("x"), pos.get("y")
            if not (isinstance(x, (int, float)) and isinstance(y, (int, float))) or (x == 0 and y == 0):
                x = y = None
            killer = ids.get(e.get("killerId"))
            assisters = [ids[a] for a in e.get("assistingParticipantIds") or [] if a in ids]
            if kind == "CHAMPION_KILL":
                victim = ids.get(e.get("victimId"))
                if victim:
                    kills.append({"t": t, "victim": victim, "killer": killer, "assisters": assisters,
                                  "x": x, "y": y, "source": "client"})
            elif kind == "ELITE_MONSTER_KILL":
                monster = MONSTERS.get(str(e.get("monsterType") or "").upper())
                if monster:
                    sub = str(e.get("monsterSubType") or "").upper().replace("_DRAGON", "").capitalize() or None
                    team = team_of.get(killer) or _team_id(e.get("killerTeamId"))
                    objectives.append({"t": t, "type": monster, "subtype": sub, "team": team, "killer": killer,
                                       "assisters": assisters, "stolen": False, "x": x, "y": y, "source": "client"})
            elif kind == "BUILDING_KILL":
                # Le bâtiment est toujours dans la moitié de carte de l'équipe qui le perd.
                lost = geo.team_half((x, y)) if x is not None else _team_id(e.get("teamId"))
                buildings.append({
                    "t": t, "team": lost,
                    "kind": "inhibitor" if "INHIBITOR" in str(e.get("buildingType") or "").upper() else "tower",
                    "lane": LANES.get(str(e.get("laneType") or "").upper()),
                    "tier": TIERS.get(str(e.get("towerType") or "").upper()),
                    "killer": killer, "assisters": assisters, "x": x, "y": y, "source": "client"})
            elif kind == "ITEM_PURCHASED":
                champ = ids.get(e.get("participantId"))
                if champ and e.get("itemId"):
                    purchases[champ].append({"t": t, "id": int(e["itemId"]), "approx": False})
            elif kind == "ITEM_UNDO":
                champ = ids.get(e.get("participantId"))
                undone = e.get("beforeId") or e.get("itemId")
                if champ and undone:
                    for i in range(len(purchases[champ]) - 1, -1, -1):
                        if purchases[champ][i]["id"] == int(undone):
                            del purchases[champ][i]
                            break
    if len(minutes["t"]) < 2:
        return None
    final = {}
    for part in client["participants"]:
        champ = ids.get(part.get("participantId"))
        st = part.get("stats") if isinstance(part.get("stats"), dict) else None
        if not champ or st is None:
            continue
        lane, jungle = st.get("totalMinionsKilled"), st.get("neutralMinionsKilled")
        final[champ] = {
            "kills": st.get("kills"), "deaths": st.get("deaths"), "assists": st.get("assists"),
            "gold": st.get("goldEarned"), "gold_spent": st.get("goldSpent"), "level": st.get("champLevel"),
            "minions": lane, "jungle_cs": jungle,
            "cs": (lane or 0) + (jungle or 0) if (lane is not None or jungle is not None) else None,
            "jungle_cs_own": st.get("neutralMinionsKilledTeamJungle"),
            "jungle_cs_enemy": st.get("neutralMinionsKilledEnemyJungle"),
            "vision": st.get("visionScore"), "damage_champions": st.get("totalDamageDealtToChampions"),
            "damage_objectives": st.get("damageDealtToObjectives"), "damage_turrets": st.get("damageDealtToTurrets"),
            "damage_taken": st.get("totalDamageTaken"), "heal": st.get("totalHeal"),
            "cc_time": st.get("timeCCingOthers"), "mitigated": st.get("damageSelfMitigated"),
            "damage_total": st.get("totalDamageDealt"), "multikill": st.get("largestMultiKill"),
            "damage_physical": st.get("physicalDamageDealtToChampions"),
            "damage_magic": st.get("magicDamageDealtToChampions"),
            "damage_true": st.get("trueDamageDealtToChampions"), "spree": st.get("largestKillingSpree"),
            "turrets": st.get("turretKills"),
            "wards_placed": st.get("wardsPlaced"), "wards_killed": st.get("wardsKilled"),
            "control_wards": st.get("visionWardsBoughtInGame"), "win": st.get("win"),
            "items": [int(st[k]) for k in ("item0", "item1", "item2", "item3", "item4", "item5", "item6")
                      if st.get(k)],
        }
    return {"minutes": minutes, "kills": sorted(kills, key=lambda k: k["t"]),
            "objectives": sorted(objectives, key=lambda o: o["t"]),
            "buildings": sorted(buildings, key=lambda b: b["t"]), "purchases": purchases, "final": final}


# ---------------------------------------------------------------------------
# 2. Données servies par le jeu pendant le replay
# ---------------------------------------------------------------------------

def parse_turret(name: str) -> dict | None:
    m = TURRET_RE.search(str(name or ""))
    if m:
        lane = m.group(2).upper()
        return {"kind": "tower", "team": "blue" if m.group(1) == "1" else "red",
                "lane": None if TURRET_TIERS[lane].get(int(m.group(3))) == "nexus" else
                {"L": "top", "C": "mid", "R": "bot"}[lane],
                "tier": TURRET_TIERS[lane].get(int(m.group(3)))}
    m = INHIB_RE.search(str(name or ""))
    if m:
        return {"kind": "inhibitor", "team": "blue" if m.group(1) == "1" else "red",
                "lane": {"L": "top", "C": "mid", "R": "bot"}[m.group(2).upper()], "tier": None}
    return None


def events_from_live(events: list[dict], players: list[dict]) -> dict:
    """Éliminations, objectifs et bâtiments annoncés par le jeu."""
    team_of = {p["champion"]: p["team"] for p in players}
    kills, objectives, buildings = [], [], []
    for e in events:
        name, t, killer, assisters = e["name"], float(e["t"]), e["killer"], list(e["assisters"])
        if name == "ChampionKill":
            if e.get("victim"):
                kills.append({"t": t, "victim": e["victim"], "killer": killer, "assisters": assisters,
                              "x": None, "y": None, "source": "live"})
        elif name in ("TurretKilled", "InhibKilled"):
            b = parse_turret(e.get("target"))
            if b:
                b.update({"t": t, "killer": killer, "assisters": assisters, "x": None, "y": None, "source": "live"})
                buildings.append(b)
        elif name.endswith("Kill") and name != "Multikill":
            objectives.append({"t": t, "type": name[:-4], "subtype": e.get("dragon"),
                               "team": team_of.get(killer) if killer else None, "killer": killer,
                               "assisters": assisters, "stolen": bool(e.get("stolen")),
                               "x": None, "y": None, "source": "live"})
    return {"kills": kills, "objectives": objectives, "buildings": buildings}


def samples_from_live(samples: dict | None, players: list[dict], item_table: dict[int, dict]) -> dict | None:
    """Niveau, sbires, score et valeur des objets de chaque joueur, relevés toutes les 5 secondes."""
    if not samples or len(samples["t"]) < 3:
        return None
    champs = [p["champion"] for p in players]
    out = {"t": [float(t) for t in samples["t"]], "level": {}, "cs": {}, "kda": {}, "dead": {}, "items_value": {}, "items": {}}
    has_items = approx_value = False
    for champ in champs:
        row = samples["champions"][champ]
        out["level"][champ], out["cs"][champ], out["dead"][champ] = list(row["level"]), list(row["cs"]), list(row["dead"])
        out["kda"][champ] = [list(v) for v in zip(row["kills"], row["deaths"], row["assists"])]
        values, series, changes = [], [], dict((at, items) for at, items in row["items"])
        value = held = None
        for i in range(len(out["t"])):
            if i in changes:
                value, held = None, None
                if changes[i] is not None:
                    has_items = True
                    value, held = 0, {}
                    for item_id, count, price in changes[i]:
                        info = item_table.get(item_id)
                        if info is None:
                            approx_value = True    # objet inconnu : on n'a que le prix donné par le jeu
                            value += int(price or 0) * count
                        elif not info["trinket"]:
                            value += info["total"] * count
                        if item_id:
                            held[item_id] = held.get(item_id, 0) + count
            values.append(value)
            series.append(held)
        out["items_value"][champ], out["items"][champ] = values, series
    out["has_items"] = has_items
    out["approx_value"] = approx_value
    return out


def purchases_from_samples(samples: dict, item_table: dict[int, dict]) -> dict[str, list[dict]]:
    """Achats repérés quand un objet apparaît dans l'inventaire entre deux relevés (à 5 secondes près)."""
    out: dict[str, list[dict]] = {}
    for champ, series in samples["items"].items():
        found: list[dict] = []
        prev: dict | None = None
        for t, held in zip(samples["t"], series):
            if held is None:
                continue
            if prev is not None or t <= 20:
                for item_id, count in held.items():
                    for _ in range(count - (prev or {}).get(item_id, 0)):
                        found.append({"t": float(t) if prev is not None else 0.0, "id": int(item_id), "approx": True})
            prev = held
        out[champ] = found
    return out


# ---------------------------------------------------------------------------
# 3. Fin de partie
# ---------------------------------------------------------------------------

def _final_from_players(players: list[dict]) -> dict[str, dict]:
    return {p["champion"]: {k: p[k] for k in FINAL_KEYS if p.get(k) is not None} for p in players}


# ---------------------------------------------------------------------------

def estimate_offset(kills: list[dict], reference: dict[str, list[float]]) -> float:
    """Décalage à ajouter aux heures du client pour retrouver l'horloge du replay.

    `reference` : pour chaque champion, les heures de ses morts sur l'horloge du replay (annoncées par le
    jeu, ou déduites de la minimap). On ne corrige que si l'écart est net et le même pour toutes.
    """
    diffs = []
    for k in kills:
        cands = reference.get(k["victim"]) or []
        if not cands:
            continue
        best = min(cands, key=lambda t: abs(t - k["t"]))
        if abs(best - k["t"]) <= 25:
            diffs.append(best - k["t"])
    if len(diffs) < 4:
        return 0.0
    med = statistics.median(diffs)
    spread = statistics.median(abs(d - med) for d in diffs)
    if abs(med) < 4 or abs(med) > 20 or spread > 4:
        return 0.0
    return float(round(med))


def _shift(rows: list[dict], offset: float) -> None:
    for r in rows:
        r["t"] = max(0.0, r["t"] + offset)


def name_items(ids: list[int], item_table: dict[int, dict]) -> list[dict]:
    out = []
    for item_id in ids or []:
        info = item_table.get(int(item_id))
        out.append({"id": int(item_id), "name": info["name"] if info else "objet n° %d" % int(item_id),
                    "total": info["total"] if info else None,
                    "completed": bool(info and info["completed"]), "boots_done": bool(info and info["boots_done"]),
                    "trinket": bool(info and info["trinket"]), "consumable": bool(info and info["consumable"])})
    return out


def empty(item_table: dict | None = None, players: list[dict] | None = None) -> dict:
    """Ce qu'on sait quand aucune source ne parle : rien (le débrief s'appuie alors sur la minimap seule)."""
    final = {}
    if players:
        try:
            final = _final_from_players(players)
        except Exception:
            final = {}
    return {"sources": {"client": False, "live": False, "live_items": False, "rofl": False, "items": item_table is not None},
            "kills": None, "objectives": None, "buildings": None, "minutes": None, "samples": None,
            "purchases": None, "final": final, "offset": 0.0, "notes": []}


def trim(facts: dict, teams: dict[str, str], last: float, whole: float | None) -> dict | None:
    """Ne garde que les événements de la partie filmée : au-delà, aucune position n'est connue.

    `last` : dernière seconde filmée ; `whole` : durée de la partie si la capture s'est arrêtée bien avant (sinon None).
    Renvoie alors l'écart d'or des bleus sur toute la partie, s'il est connu : lui ne dépend pas de l'image.
    """
    for key in ("kills", "objectives", "buildings"):
        if facts.get(key):
            facts[key] = [r for r in facts[key] if r["t"] <= last]
    if not whole:
        return None
    if facts["sources"]["rofl"] or facts["sources"]["client"]:
        facts["whole"] = whole                       # les chiffres de fin portent sur toute la partie
    if facts.get("purchases"):
        facts["purchases"] = {c: [r for r in rows if r["t"] <= last] for c, rows in facts["purchases"].items()}
    m, lead = facts.get("minutes"), None
    if m and m.get("gold"):
        rows = [(t, [(teams.get(c), v[i]) for c, v in m["gold"].items()]) for i, t in enumerate(m["t"])]
        rows = [(t, sum(g if tm == "blue" else -g for tm, g in row)) for t, row in rows
                if all(g is not None and tm for tm, g in row)]
        lead = {"t": [r[0] for r in rows], "v": [r[1] for r in rows]} if len(rows) >= 4 else None
    if m:
        n = sum(1 for t in m["t"] if t <= last)
        facts["minutes"] = {k: v[:n] if k == "t" else {c: row[:n] for c, row in v.items()} if isinstance(v, dict) else v
                            for k, v in m.items()} if n else None
    return lead


def collect(releve: dict, probable: dict[str, list[float]] | None = None, log=lambda m: None) -> dict:
    """Rassemble les trois sources du relevé. Voir en tête de fichier la forme de ce qui est renvoyé."""
    players, item_table = releve["players"], releve["items"] or {}
    facts = empty(releve["items"])
    final = _final_from_players(players)
    for champ, row in (releve["end"] or {}).items():        # relu dans le replay, pour une capture ancienne
        final.setdefault(champ, {}).update({k: v for k, v in row.items() if k in FINAL_KEYS and v is not None})
    facts["sources"]["rofl"] = any(v.get("gold") is not None for v in final.values())

    live = releve["live"] or {"events": None, "final": None, "samples": None}
    live_events = events_from_live(live["events"], players) if live["events"] is not None else None
    if live_events is not None:
        facts["sources"]["live"] = True
        facts.update({k: live_events[k] for k in ("kills", "objectives", "buildings")})
        for champ, row in (live["final"] or {}).items():
            merged = {k: v for k, v in row.items() if v is not None}
            merged.update(final.get(champ, {}))
            final[champ] = merged
    samples = samples_from_live(live["samples"], players, item_table)
    if samples:
        facts["sources"]["live"] = True
        facts["sources"]["live_items"] = bool(samples.pop("has_items"))
        facts["samples"] = samples
        if facts["sources"]["live_items"]:
            facts["purchases"] = purchases_from_samples(samples, item_table)

    if releve["client"]:
        try:
            client = from_client(releve["client"], players)
        except Exception as e:                 # forme inattendue : on s'en passe plutôt que d'échouer
            client = None
            log("Chronologie du client illisible (%s) : on s'en passe." % type(e).__name__)
        if client is None:
            facts["notes"].append("La chronologie lue dans le client ne correspond pas aux champions de cette "
                                  "partie : elle n'a pas été utilisée.")
        else:
            facts["sources"]["client"] = True
            reference = probable or {}
            if live_events is not None and live_events["kills"]:
                reference = {}
                for k in live_events["kills"]:
                    reference.setdefault(k["victim"], []).append(k["t"])
            offset = estimate_offset(client["kills"], reference)
            if offset:
                log("Heures du client décalées de %+.0f s pour suivre l'horloge du replay." % offset)
                for key in ("kills", "objectives", "buildings"):
                    _shift(client[key], offset)
                for rows in client["purchases"].values():
                    _shift(rows, offset)
                client["minutes"]["t"] = [max(0.0, t + offset) for t in client["minutes"]["t"]]
            facts["offset"] = offset
            facts.update({k: client[k] for k in ("kills", "objectives", "buildings", "minutes", "purchases")})
            for champ, row in client["final"].items():
                merged = dict(final.get(champ, {}))
                merged.update({k: v for k, v in row.items() if v is not None and v != []})
                final[champ] = merged
    if facts["purchases"] is not None:
        for champ, rows in facts["purchases"].items():
            for r in rows:
                info = item_table.get(r["id"])
                r.update({"name": info["name"] if info else "objet n° %d" % r["id"],
                          "total": info["total"] if info else None,
                          "completed": bool(info and info["completed"]),
                          "boots_done": bool(info and info["boots_done"]),
                          "minor": bool(info and (info["trinket"] or info["consumable"]))})
    for champ, row in final.items():
        if row.get("items"):
            row["items_named"] = name_items(row["items"], item_table)
    facts["final"] = final
    return facts
