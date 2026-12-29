"""Le bilan de fin de partie : les chiffres du jeu, rangés selon ce qui compte pour un jungler.

Rien n'est calculé ici à partir de la minimap, sauf le temps passé mort quand le fichier du replay ne le donne
pas (c'est alors signalé). Chaque joueur suivi est comparé à celui qui tient le même rôle en face : l'appli n'a
aucune moyenne par rang, donc elle n'en invente pas.
"""
from __future__ import annotations

from .lineup import ROLE_LABEL
from .story import Ctx, _join, other

SAME = 0.05        # moins de 5 % d'écart : équivalent

# (clé, libellé, unité, sens, dépend du champion). Sens : 1 plus c'est haut mieux c'est, -1 l'inverse, 0 sans jugement.
GROUPS = [
    ("farm", "Farm et or", [
        ("jungle_cs", "Monstres de jungle tués", "", 1, False),
        ("jungle_cs_own", "… dans sa propre jungle", "", 1, False),
        ("jungle_cs_enemy", "… dans la jungle d'en face", "", 1, False),
        ("minions", "Sbires de lane tués", "", 0, False),
        ("csm", "Sbires et monstres par minute", "/min", 1, False),
        ("gold", "Or gagné", "po", 1, False),
        ("gpm", "Or par minute", "po", 1, False),
        ("gold_share", "Part de l'or de l'équipe", "%", 0, False),
        ("gold_spent", "Or dépensé", "po", 0, False),
        ("level", "Niveau", "", 1, False)]),
    ("fight", "Combats", [
        ("kills", "Éliminations", "", 1, False),
        ("assists", "Assistances", "", 1, False),
        ("kp", "Participation aux éliminations", "%", 1, False),
        ("damage_champions", "Dégâts aux champions", "", 1, True),
        ("damage_share", "Part des dégâts de l'équipe", "%", 0, True),
        ("damage_total", "Dégâts totaux (monstres et sbires compris)", "", 0, True),
        ("damage_taken", "Dégâts subis", "", 0, True),
        ("mitigated", "Dégâts réduits ou bloqués", "", 0, True),
        ("cc_time", "Temps de contrôle infligé", "s", 1, True),
        ("multikill", "Plus gros enchaînement d'éliminations", "", 0, False)]),
    ("objectives", "Objectifs", [
        ("damage_objectives", "Dégâts aux objectifs", "", 1, False),
        ("damage_turrets", "Dégâts aux tourelles", "", 1, True),
        ("epics", "Monstres épiques achevés", "", 0, False),
        ("objectives_stolen", "Objectifs volés", "", 1, False)]),
    ("vision", "Vision", [
        ("vision", "Score de vision", "", 1, False),
        ("vpm", "Vision par minute", "/min", 1, False),
        ("wards_placed", "Balises posées", "", 1, False),
        ("wards_killed", "Balises détruites", "", 1, False),
        ("control_wards", "Balises de contrôle achetées", "", 1, False)]),
    ("alive", "Survie", [
        ("deaths", "Morts", "", -1, False),
        ("time_dead", "Temps passé mort", "t", -1, False),
        ("dead_share", "Part de la partie passée mort", "%", -1, False)]),
]
ROWS = {key: (label, unit, sense, champion) for _g, _l, rows in GROUPS for key, label, unit, sense, champion in rows}

WHY = {
    "jungle_cs": "Ton revenu de base. Un jungler qui prend plus de camps que son vis-à-vis monte plus vite en niveau et en "
                 "objets, même sans gank.",
    "csm": "Ton revenu de base : ce qui rentre même quand il ne se passe rien.",
    "gpm": "Ce que tout le reste rapporte : camps, ganks, objectifs, tourelles.",
    "kp": "La part des éliminations de ton équipe où tu es dans le coup. C'est ce qui dit si tes déplacements tombent au "
          "bon endroit.",
    "damage_objectives": "Dragons, héraut, baron, tourelles : ce qui transforme un combat gagné en avance durable. C'est la "
                         "partie du travail qui revient surtout au jungler.",
    "vpm": "Voir l'autre jungler, c'est choisir le bon côté de la carte. Rapporté à la durée pour comparer des parties "
           "courtes et longues.",
    "time_dead": "Pendant ce temps, tes camps attendent et un objectif peut partir sans toi. Une mort tardive coûte bien "
                 "plus qu'une mort précoce.",
}
# Quand tu ne joues pas jungle, ces explications-là remplacent celles du jungler.
WHY_OTHER = {
    "gpm": "Ce que tout le reste rapporte : sbires, éliminations, objectifs, tourelles.",
    "damage_objectives": "Dragons, héraut, baron, tourelles : ce qui transforme un combat gagné en avance durable.",
    "vpm": "Voir arriver l'adversaire évite des morts. Rapporté à la durée pour comparer des parties courtes et longues.",
    "time_dead": "Pendant ce temps, ta lane avance sans toi et ton équipe joue avec un joueur de moins.",
}
KEYS_JUNGLE = ["jungle_cs", "gpm", "kp", "damage_objectives", "vpm", "time_dead"]
KEYS_OTHER = ["csm", "gpm", "kp", "damage_objectives", "vpm", "time_dead"]
SHORT = {"jungle_cs": "farm de jungle", "csm": "farm", "gpm": "or", "kp": "participation", "damage_objectives": "objectifs",
         "vpm": "vision", "time_dead": "temps en vie"}
EPICS = [("dragons", "Dragon", "Dragons"), ("horde", "Horde", "Larves du Néant"), ("heralds", "Herald", "Héraut"),
         ("atakhan", "Atakhan", "Atakhan"), ("barons", "Baron", "Baron")]
SUMMED = ("kills", "deaths", "assists", "gold", "gold_spent", "cs", "minions", "jungle_cs", "jungle_cs_own",
          "jungle_cs_enemy", "damage_champions", "damage_total", "damage_physical", "damage_magic", "damage_true",
          "damage_taken", "mitigated", "damage_objectives", "damage_turrets", "cc_time", "heal_team", "shield_team",
          "vision", "wards_placed", "wards_killed", "control_wards", "time_dead", "objectives_stolen", "epics")


def _all(values: list) -> float | None:
    values = list(values)
    return sum(values) if values and None not in values else None


def _stats(ctx: Ctx, champ: str, final: dict, row: dict) -> dict:
    minutes = max(1.0, ctx.whole / 60.0)
    f = {k: v for k, v in (final.get(champ) or {}).items() if k not in ("win", "items", "items_named")}
    out = dict(f)
    out["items"] = [{"name": i["name"], "completed": bool(i.get("completed"))}
                    for i in (final.get(champ) or {}).get("items_named") or [] if not i.get("trinket")]
    for key in ("kills", "deaths", "assists", "kp"):
        out[key] = row.get(key)
    out["dead_approx"] = out.get("time_dead") is None and row.get("dead_s") is not None
    if out["dead_approx"]:
        out["time_dead"] = row["dead_s"]
    if out.get("time_dead") is not None:
        out["dead_share"] = round(min(1.0, out["time_dead"] / max(
            1.0, ctx.length if out["dead_approx"] else ctx.whole)), 3)
    per = lambda key, digits: round(out[key] / minutes, digits) if out.get(key) is not None else None    # noqa: E731
    out.update(csm=per("cs", 1), gpm=per("gold", None), dpm=per("damage_champions", None), vpm=per("vision", 2),
               epics=_all(out.get(k) for k in ("dragons", "barons", "heralds")))
    return out


def _side(key: str, a, b) -> str | None:
    """Qui est devant : « a », « b », « even » (moins de 5 % d'écart) ou None quand la ligne ne se juge pas."""
    sense = ROWS[key][2]
    if not sense or a is None or b is None:
        return None
    if a == b or abs(a - b) <= SAME * max(abs(a), abs(b)):
        return "even"
    return "a" if (a > b) == (sense > 0) else "b"


def _line(key: str, a: dict, b: dict) -> dict | None:
    label, unit, _sense, champion = ROWS[key]
    va, vb = a.get(key), b.get(key)
    if va is None and vb is None:
        return None
    approx = key in ("time_dead", "dead_share") and bool(a.get("dead_approx") or b.get("dead_approx"))
    return {"key": key, "label": label, "unit": unit, "a": va, "b": vb, "better": _side(key, va, vb),
            "champion": champion, "approx": approx}


def _text(keys: list[dict], rival: str) -> str | None:
    judged = [k for k in keys if k["better"]]
    if len(judged) < 3:
        return None
    pick = lambda side: [SHORT[k["key"]] for k in judged if k["better"] == side]      # noqa: E731
    ahead, behind, even = pick("a"), pick("b"), pick("even")
    parts = []
    if ahead:
        parts.append("devant %s sur %d (%s)" % (rival, len(ahead), _join(ahead)))
    if behind:
        parts.append("derrière%s sur %d (%s)" % ("" if ahead else " " + rival, len(behind), _join(behind)))
    if even:
        parts.append("à égalité sur %d (%s)" % (len(even), _join(even)))
    return "Sur ces %d repères, tu es %s." % (len(judged), _join(parts))


def _objectives(ctx: Ctx, team: str, stats: dict) -> list[dict]:
    """Monstres épiques par équipe : d'après les événements si on les a, sinon d'après qui les a achevés."""
    events = ctx.facts.get("objectives")
    out = []
    for key, kind, label in EPICS:
        if events is not None:
            us = sum(1 for o in events if o.get("type") == kind and o.get("team") == team)
            them = sum(1 for o in events if o.get("type") == kind and o.get("team") == other(team))
        else:
            us = _all(stats[c].get(key) for c, t in ctx.team_of.items() if t == team)
            them = _all(stats[c].get(key) for c, t in ctx.team_of.items() if t != team)
        if us is not None and them is not None and us + them > 0:
            out.append({"key": key, "label": label, "us": us, "them": them})
    towers = [b for b in ctx.facts.get("buildings") or [] if b.get("kind") == "tower"]
    if towers:
        lost = sum(1 for b in towers if b.get("team") == team)
        out.append({"key": "towers", "label": "Tourelles", "us": len(towers) - lost, "them": lost})
    return out


def build(players: list[dict], tracks: dict, length: float, deaths: dict, junglers: dict, facts: dict, line: dict,
          heroes: dict) -> dict:
    ctx = Ctx(players, tracks, length, deaths, junglers, facts)
    final = facts.get("final") or {}
    stats = {c: _stats(ctx, c, final, line["players"].get(c) or {}) for c in ctx.team_of}
    totals = {}
    for team in ("blue", "red"):
        mates = [c for c, t in ctx.team_of.items() if t == team]
        totals[team] = {k: _all(stats[c].get(k) for c in mates) for k in SUMMED}
        for c in mates:
            for share, key in (("gold_share", "gold"), ("damage_share", "damage_champions")):
                whole = totals[team][key]
                stats[c][share] = round(stats[c][key] / whole, 3) if whole and stats[c].get(key) is not None else None
    out = {"players": stats, "totals": totals, "teams": {},
           "complete": any(s.get("gold") is not None and s.get("damage_champions") is not None for s in stats.values())}
    for team in ("blue", "red"):
        hero = heroes.get(team)
        if not hero:
            out["teams"][team] = None
            continue
        role = line["roles"].get(hero)
        rival = next((c for c, r in line["roles"].items() if role and r == role and ctx.team_of[c] != team), None) \
            or junglers.get(other(team))
        a, b = stats[hero], stats.get(rival) or {}
        jungle = role == "JUNGLE" or (role is None and junglers.get(team) == hero)
        keys = [dict(row, why=WHY[row["key"]] if jungle else WHY_OTHER.get(row["key"], WHY[row["key"]])) for row in (
            _line(k, a, b) for k in (KEYS_JUNGLE if jungle else KEYS_OTHER)) if row]
        groups = []
        for key, label, rows in GROUPS:
            lines = [r for r in (_line(k[0], a, b) for k in rows) if r]
            if lines:
                groups.append({"key": key, "label": label, "rows": lines})
        out["teams"][team] = {"hero": hero, "rival": rival, "jungle": jungle, "role_label": ROLE_LABEL.get(role or "", ""),
                              "keys": keys, "groups": groups, "objectives": _objectives(ctx, team, stats),
                              "text": _text(keys, ctx.label[rival]) if rival else None}
    return out
