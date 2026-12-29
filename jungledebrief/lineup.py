"""Les dix joueurs, comparés rôle par rôle, et la conclusion : où ça s'est le plus joué.

Principe : chaque joueur est comparé à celui qui tient le même rôle en face, avec les mêmes règles pour
tout le monde, « toi » compris. Trois familles de faits :

- l'or : l'écart entre les deux équipes est exactement la somme des écarts par rôle, donc on peut dire
  d'où il vient ;
- les morts, relues avec les positions : seul, sous une tourelle adverse debout, premier à tomber ;
- les chiffres de fin de partie : participation, dégâts, contrôles, protection des alliés, vision.

Les points attribués à chaque écart ne servent qu'à classer les rôles entre eux ; le barème est expliqué dans la page « Règles ».
Quand rien ne ressort nettement, la conclusion le dit au lieu de désigner quelqu'un. Et ce que ni la
minimap ni le fichier du replay ne montrent (les sorts ratés, par exemple) est rappelé à chaque fois.
"""
from __future__ import annotations

import bisect

from . import buildings as bld
from . import duo as bot_lane
from . import geo
from .geo import fmt_time
from .structures import STRUCTURES
from .story import Ctx, _death_rows, _eta, _join, _secs, other, place_text

ROLES = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
ROLE_LABEL = {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "ADC", "UTILITY": "Support"}
SECTORS = [("top", "Top", ("TOP",)), ("jungle", "Jungle", ("JUNGLE",)), ("mid", "Mid", ("MIDDLE",)),
           ("bot", "Duo bot", ("BOTTOM", "UTILITY"))]
SECTOR_WHERE = {"top": "au top", "jungle": "dans la jungle", "mid": "au mid", "bot": "au bot"}
SECTOR_WHO = {"top": "le top", "jungle": "le jungler", "mid": "le mid", "bot": "le duo bot"}

TOWER_RANGE = 950.0        # portée d'une tourelle, plus la marge d'une lecture sur la minimap
ALONE = 2500.0             # pas d'allié vivant repéré à moins de cette distance : mort seul
DUO_NEAR = 1800.0          # support et ADC jouent ensemble
AWAY = 3000.0              # support vivant, mais trop loin pour intervenir
LANE_PHASE = (90.0, 840.0)
VISIT_GAP = 30.0           # deux actions du jungler à moins de ce délai : une seule venue
REACH = 18.0               # secondes de trajet : « à portée »
CLEAR = 1.5                # points à partir desquels un rôle ressort
THROW = 2500.0             # avance (po) à partir de laquelle on parle d'une partie qui était en main
NEVER_AHEAD = 700.0        # en dessous de cette avance, « jamais vraiment devant »

# Barème des duels. Ces points ne servent qu'à classer les postes entre eux ; la page « Règles » (rules.py)
# lit ces mêmes valeurs, donc ce qu'elle affiche est ce qui est appliqué.
COUNTS = {                 # écart de compte : points par unité, plafond ; ignoré sous 2 d'écart
    "deaths": {"each": 0.5, "cap": 3.0}, "deaths_tower": {"each": 0.6, "cap": 2.4},
    "deaths_alone": {"each": 0.4, "cap": 2.0}, "deaths_first": {"each": 0.4, "cap": 1.6},
    "away": {"each": 0.5, "cap": 2.0},
}
COUNT_LEAST = 2
RATIOS = {                 # l'un fait moins de `floor` × l'autre : `points` (ou `support`) à deux fois plus ; rien sous `least`
    "damage": {"floor": 0.7, "points": 0.6, "support": 0.0, "least": 4000},
    "cc": {"floor": 0.6, "points": 0.3, "support": 0.8, "least": 10},
    "protect": {"floor": 0.5, "points": 0.0, "support": 0.6, "least": 2000},
    "vision": {"floor": 0.7, "points": 0.3, "support": 0.7, "least": 10},
}
KP_RULE = {"step": 0.12, "points": 0.5, "cap": 1.5, "kills": 5}
NEAR_RULE = {"gap": 0.15, "points": 0.6}
DEATHS_CAP = 4.0           # toutes les lignes « morts » ensemble
GOLD_CAP = 5.0             # 1 point par 1 000 po, au plus
EARLY_GOLD = 1.6           # l'or à 14:00 pèse plus que l'or de la fin
SHARE_SOLO, SHARE_DUO = 0.6, 0.45      # part des duels ajoutée à l'or du poste
VERDICT = 1.0              # points à partir desquels un poste est « à l'avantage » de quelqu'un
END_MARGIN = 300           # po : un verdict ne contredit pas l'or de fin au-delà de cette marge
NET = 1.4                  # le premier poste pèse au moins 1,4 fois le deuxième : conclusion « nette »
FOCUS_MIN, FOCUS_RATIO = 1.0, 1.5      # pour désigner un seul des deux joueurs du bot


def _po(v: float) -> str:
    return "{:,}".format(int(round(abs(v)))).replace(",", "\u202f") + " po"


def _s(v: float) -> str:
    return "{:,}".format(int(round(v))).replace(",", "\u202f")


def _pct(v: float) -> str:
    return "%d %%" % round(100 * v)


def _times(n: int) -> str:
    return "1 fois" if n == 1 else "%d fois" % n


# ---------------------------------------------------------------------------
# Rôles
# ---------------------------------------------------------------------------

def assign_roles(ctx: Ctx) -> dict[str, str | None]:
    """Rôle de chaque champion : celui du fichier, sinon déduit des positions en début de partie.

    Sur la bot lane, sans fichier ni sbires pour les départager, les deux joueurs restent sans rôle précis.
    """
    out: dict[str, str | None] = {}
    final = ctx.facts.get("final") or {}
    for team in ("blue", "red"):
        members = [p for p in ctx.players if p["team"] == team]
        given = {p["champion"]: p.get("position") for p in members}
        if sorted(v or "" for v in given.values()) == sorted(ROLES):
            out.update(given)
            continue
        roles: dict[str, str | None] = {c: None for c in given}
        rest = list(given)
        jungler = ctx.junglers.get(team)
        if jungler in roles:
            roles[jungler] = "JUNGLE"
            rest.remove(jungler)
        time_on = {}
        for c in rest:
            tally = {"top": 0, "mid": 0, "bot": 0}
            for k in range(100, int(min(ctx.length, 600))):
                p = ctx.raw(c, k)
                lane = geo.lane_of(p) if p is not None and geo.in_base(p) is None else None
                if lane:
                    tally[lane] += 1
            time_on[c] = tally
        for lane, role in (("top", "TOP"), ("mid", "MIDDLE")):
            if rest:
                best = max(rest, key=lambda c: time_on[c][lane])
                if time_on[best][lane] >= 60:
                    roles[best] = role
                    rest.remove(best)
        if len(rest) == 2:
            cs = [(final.get(c) or {}).get("minions") or (final.get(c) or {}).get("cs") for c in rest]
            if None not in cs and abs(cs[0] - cs[1]) >= 30:
                hi, lo = (rest[0], rest[1]) if cs[0] > cs[1] else (rest[1], rest[0])
                roles[hi], roles[lo] = "BOTTOM", "UTILITY"
        out.update(roles)
    return out


# ---------------------------------------------------------------------------
# Les morts, relues avec les positions
# ---------------------------------------------------------------------------

def _towers(ctx: Ctx) -> dict[str, list[tuple[tuple[float, float], float]]] | None:
    """Pour chaque équipe, ses tourelles et l'heure de leur chute (infinie si elles tiennent)."""
    rows = ctx.facts.get("buildings")
    out: dict[str, list[tuple[tuple[float, float], float]]] = {}
    for team in ("blue", "red"):
        falls = {}
        for b in rows or []:
            if b.get("team") == team and b.get("kind") == "tower" and b.get("tier") != "nexus":
                falls[(b.get("lane"), b.get("tier"))] = float(b["t"])
        out[team] = []
        for k, (kind, lane, tier) in enumerate(bld.KINDS):
            if kind != "tower" or k >= len(STRUCTURES[team]):
                continue
            pos = tuple(float(v) for v in STRUCTURES[team][k])
            # Heures de chute inconnues : on ne se prononce que tant que les tourelles tiennent à coup sûr ou presque.
            fall = falls.get((lane, tier), float("inf")) if rows is not None else LANE_PHASE[1]
            out[team].append((pos, fall))
    return out


def _ally_near(ctx: Ctx, champ: str, point: tuple[float, float], t: float, radius: float) -> bool:
    team = ctx.team_of[champ]
    for c, tm in ctx.team_of.items():
        if tm != team or c == champ or ctx.death_covering(c, t - 3) is not None:
            continue
        for k in range(int(round(t)), int(round(t)) - 7, -1):
            p = ctx.raw(c, k)
            if p is not None and geo.dist(p, point) <= radius:
                return True
    return False


def read_deaths(ctx: Ctx, moments: list[dict]) -> dict[str, list[dict]]:
    towers = _towers(ctx)
    first_of: dict[tuple[str, float], int] = {}
    moment_of: dict[tuple[str, float], int] = {}
    for m in moments:
        marks = [k for k in m.get("marks") or [] if k["kind"] == "death"]
        for i, k in enumerate(sorted(marks, key=lambda k: k["t"])):
            moment_of[(k["champion"], k["t"])] = m["id"]
            if i == 0 and len(marks) >= 2:
                first_of[(k["champion"], k["t"])] = m["id"]
    out: dict[str, list[dict]] = {}
    for champ, team in ctx.team_of.items():
        rows = []
        for d in ctx.deaths.get(champ) or []:
            t = float(d["t"])
            point = (float(d["x"]), float(d["y"])) if d.get("x") is not None else None
            key = (champ, round(t, 1))
            alone = tower = None
            if point is not None:
                alone = not _ally_near(ctx, champ, point, t, ALONE)
                tower = any(t < fall and geo.dist(pos, point) <= TOWER_RANGE for pos, fall in towers[other(team)])
            tags = []
            if tower:
                tags.append("sous une tourelle adverse")
            if alone:
                tags.append("sans allié à proximité")
            if key in first_of:
                tags.append("en premier")
            rows.append({"t": round(t, 1), "x": d.get("x"), "y": d.get("y"), "exact": bool(d.get("exact")),
                         "zone": geo.zone(point) if point else None,
                         "place": {tm: place_text(point, tm) for tm in ("blue", "red")} if point else None,
                         "killer": d.get("killer") if d.get("killer") in ctx.team_of else None,
                         "alone": alone, "tower": tower, "first": key in first_of,
                         "moment": moment_of.get(key), "tags": tags})
        out[champ] = rows
    return out


# ---------------------------------------------------------------------------
# Fiche de chaque joueur
# ---------------------------------------------------------------------------

def player_rows(ctx: Ctx, roles: dict, deaths: dict[str, list[dict]]) -> dict[str, dict]:
    final = ctx.facts.get("final") or {}
    kills = ctx.facts.get("kills")
    minutes = max(1.0, ctx.whole / 60.0)
    out = {}
    for p in ctx.players:
        c, f = p["champion"], dict(final.get(p["champion"]) or {})
        if kills is not None:
            f.setdefault("kills", sum(1 for k in kills if k.get("killer") == c))
            f.setdefault("assists", sum(1 for k in kills if c in (k.get("assisters") or [])))
            f.setdefault("deaths", sum(1 for k in kills if k.get("victim") == c))
        ds = deaths.get(c) or []
        protect = [f.get(k) for k in ("heal_team", "shield_team")]
        row = {"champion": c, "label": ctx.label[c], "team": p["team"], "role": roles.get(c),
               "role_label": ROLE_LABEL.get(roles.get(c) or "", ""), "me": bool(p.get("me")),
               "kills": f.get("kills"), "assists": f.get("assists"),
               "deaths": f.get("deaths") if f.get("deaths") is not None else len(ds),
               "deaths_exact": f.get("deaths") is not None or kills is not None,
               "gold": f.get("gold"), "cs": f.get("cs"), "level": f.get("level"),
               "damage": f.get("damage_champions"), "taken": f.get("damage_taken"), "mitigated": f.get("mitigated"),
               "damage_objectives": f.get("damage_objectives"),
               "cc": f.get("cc_time"), "vision": f.get("vision"), "wards": f.get("wards_placed"),
               "control_wards": f.get("control_wards"),
               "protect": sum(v or 0 for v in protect) if any(v is not None for v in protect) else None,
               "deaths_list": ds}
        row["gpm"] = round(row["gold"] / minutes) if row["gold"] else None
        row["dpm"] = round(row["damage"] / minutes) if row["damage"] else None
        row["vpm"] = round(row["vision"] / minutes, 2) if row["vision"] is not None else None
        row["dead_s"] = round(sum(min(ctx.length, ctx.dead_until(c, d)) - d["t"] for d in ctx.deaths.get(c) or []))
        for key in ("alone", "tower", "first"):
            known = [d for d in ds if d[key] is not None]
            row["deaths_" + key] = sum(1 for d in known if d[key]) if (known or not ds) else None
        out[c] = row
    for team in ("blue", "red"):
        mine = [r for r in out.values() if r["team"] == team]
        tk = sum(r["kills"] or 0 for r in mine)
        td = sum(r["damage"] or 0 for r in mine)
        for r in mine:
            r["kp"] = round((r["kills"] + r["assists"]) / tk, 3) \
                if tk and r["kills"] is not None and r["assists"] is not None else None
            r["damage_share"] = round(r["damage"] / td, 3) if td and r["damage"] is not None else None
            r["team_kills"] = tk
    return out


def duo(ctx: Ctx, roles: dict, deaths: dict[str, list[dict]], team: str) -> dict | None:
    """Le support et son ADC : temps passé ensemble en lane, et où est le support quand l'ADC meurt."""
    adc = next((c for c, r in roles.items() if r == "BOTTOM" and ctx.team_of[c] == team), None)
    sup = next((c for c, r in roles.items() if r == "UTILITY" and ctx.team_of[c] == team), None)
    if not adc or not sup:
        return None
    both = near = 0
    for k in range(int(LANE_PHASE[0]), int(min(LANE_PHASE[1], ctx.length))):
        a, b = ctx.raw(adc, k), ctx.raw(sup, k)
        if a is None or b is None or geo.in_base(a) or geo.in_base(b):
            continue
        both += 1
        near += geo.dist(a, b) <= DUO_NEAR
    away, dead, there = [], [], []
    for d in deaths.get(adc) or []:
        if d["x"] is None:
            continue
        if ctx.death_covering(sup, d["t"] - 3) is not None:
            dead.append(d["t"])
            continue
        p = ctx.pos(sup, d["t"])
        if p is None:
            continue
        (away if geo.dist(p, (d["x"], d["y"])) > AWAY else there).append(d["t"])
    return {"adc": adc, "support": sup, "near": round(near / both, 3) if both >= 120 else None,
            "adc_deaths": len(deaths.get(adc) or []), "support_away": away, "support_dead": dead,
            "support_there": there}


# ---------------------------------------------------------------------------
# Comparaison de deux joueurs du même rôle
# ---------------------------------------------------------------------------

def _row(key, label, a, b, points=0.0, unit="", champion=False, lower=False, times_a=None, times_b=None) -> dict:
    """`points` : positif si l'écart est en défaveur de a. `champion` : le chiffre dépend du champion joué."""
    better = None
    if a is not None and b is not None and a != b:
        better = ("a" if a < b else "b") if lower else ("a" if a > b else "b")
    return {"key": key, "label": label, "a": a, "b": b, "points": round(points, 2), "unit": unit,
            "better": better, "champion": champion, "times_a": times_a or [], "times_b": times_b or []}


def _count_gap(key: str, a, b) -> float:
    if a is None or b is None or abs(a - b) < COUNT_LEAST:
        return 0.0
    rule = COUNTS[key]
    return max(-rule["cap"], min(rule["cap"], rule["each"] * (a - b)))


def _ratio_gap(key: str, a, b, support: bool) -> float:
    """Points quand l'un fait nettement moins que l'autre (rapport sous `floor`, et assez de matière)."""
    rule = RATIOS[key]
    floor, weight = rule["floor"], rule["support" if support else "points"]
    if not weight or a is None or b is None or max(a, b) < rule["least"]:
        return 0.0
    lo, hi = min(a, b), max(a, b)
    if hi <= 0 or lo / hi >= floor:
        return 0.0
    size = weight * (1.0 + (floor - lo / hi) / floor)
    return size if a < b else -size


def compare(a: dict, b: dict, role: str, duo_a: dict | None, duo_b: dict | None) -> list[dict]:
    when = lambda p, key: [d["t"] for d in p["deaths_list"] if key is None or d[key]]      # noqa: E731
    support = role == "UTILITY"
    rows = [
        _row("gold", "Or", a["gold"], b["gold"], unit="po"),
        _row("cs", "Sbires", a["cs"], b["cs"]),
        _row("kp", "Participation aux éliminations", a["kp"], b["kp"], unit="%"),
        _row("deaths", "Morts", a["deaths"], b["deaths"], _count_gap("deaths", a["deaths"], b["deaths"]), lower=True,
             times_a=when(a, None), times_b=when(b, None)),
        _row("deaths_tower", "… sous une tourelle adverse", a["deaths_tower"], b["deaths_tower"],
             _count_gap("deaths_tower", a["deaths_tower"], b["deaths_tower"]), lower=True,
             times_a=when(a, "tower"), times_b=when(b, "tower")),
        _row("deaths_alone", "… sans allié à proximité", a["deaths_alone"], b["deaths_alone"],
             _count_gap("deaths_alone", a["deaths_alone"], b["deaths_alone"]), lower=True,
             times_a=when(a, "alone"), times_b=when(b, "alone")),
        _row("deaths_first", "… en premier dans un combat", a["deaths_first"], b["deaths_first"],
             _count_gap("deaths_first", a["deaths_first"], b["deaths_first"]), lower=True,
             times_a=when(a, "first"), times_b=when(b, "first")),
        _row("damage", "Dégâts aux champions", a["damage"], b["damage"],
             _ratio_gap("damage", a["damage"], b["damage"], support), champion=True),
        _row("cc", "Temps de contrôle infligé", a["cc"], b["cc"],
             _ratio_gap("cc", a["cc"], b["cc"], support), unit="s", champion=True),
    ]
    if support or (a["protect"] or 0) + (b["protect"] or 0) >= 2000:
        rows.append(_row("protect", "Soins et boucliers aux alliés", a["protect"], b["protect"],
                         _ratio_gap("protect", a["protect"], b["protect"], support), champion=True))
    rows.append(_row("vision", "Score de vision", a["vision"], b["vision"],
                     _ratio_gap("vision", a["vision"], b["vision"], support)))
    if role == "JUNGLE":
        rows.append(_row("damage_objectives", "Dégâts aux objectifs", a["damage_objectives"], b["damage_objectives"]))
    if a["kp"] is not None and b["kp"] is not None and min(a["team_kills"], b["team_kills"]) >= KP_RULE["kills"] \
            and abs(a["kp"] - b["kp"]) >= KP_RULE["step"]:
        rows[2]["points"] = round(max(-KP_RULE["cap"], min(
            KP_RULE["cap"], (b["kp"] - a["kp"]) / KP_RULE["step"] * KP_RULE["points"])), 2)
    if support and duo_a and duo_b:
        gap = 0.0
        if duo_a["near"] is not None and duo_b["near"] is not None and abs(duo_a["near"] - duo_b["near"]) >= NEAR_RULE["gap"]:
            gap = NEAR_RULE["points"] if duo_a["near"] < duo_b["near"] else -NEAR_RULE["points"]
        rows.append(_row("near", "Temps à côté de l'ADC en lane", duo_a["near"], duo_b["near"], gap, unit="%"))
        rows.append(_row("away", "Morts de l'ADC avec le support loin", len(duo_a["support_away"]),
                         len(duo_b["support_away"]),
                         _count_gap("away", len(duo_a["support_away"]), len(duo_b["support_away"])), lower=True,
                         times_a=duo_a["support_away"], times_b=duo_b["support_away"]))
    # Une même mort peut être « seul », « sous tourelle » et « en premier » : on plafonne l'ensemble.
    dying = [r for r in rows if r["key"].startswith("deaths")]
    total = sum(r["points"] for r in dying)
    if abs(total) > DEATHS_CAP:
        for r in dying:
            r["points"] = round(r["points"] * DEATHS_CAP / abs(total), 2)
    return [r for r in rows if r["a"] is not None or r["b"] is not None]


def _flip(rows: list[dict]) -> list[dict]:
    swap = {"a": "b", "b": "a", None: None}
    return [dict(r, a=r["b"], b=r["a"], points=-r["points"] if r["points"] else 0.0, better=swap[r["better"]],
                 times_a=r["times_b"], times_b=r["times_a"]) for r in rows]


def _value(r: dict, v) -> str:
    if v is None:
        return "?"
    if r["unit"] == "%":
        return _pct(v)
    if r["unit"] == "s":
        return "%d s" % v
    return _s(v)


def _sentence(r: dict, a: dict, b: dict) -> str:
    """Un écart en une phrase. a : le joueur dont on parle, b : son vis-à-vis."""
    you = a["me"]
    name = "Tu" if you else a["label"]
    foe = "toi" if b["me"] else b["label"]
    va, vb = _value(r, r["a"]), _value(r, r["b"])
    verb = lambda second, third: second if you else third        # noqa: E731
    k = r["key"]
    if k.startswith("deaths") and r["a"] == 0:
        what = {"deaths": "", "deaths_tower": " sous une tourelle adverse", "deaths_alone": " sans allié à proximité",
                "deaths_first": " en premier dans un combat"}[k]
        return "%s ne %s jamais%s (%s : %s)." % (name, verb("meurs", "meurt"), what, foe, vb)
    if k == "deaths":
        return "%s %s %s, contre %s pour %s." % (name, verb("meurs", "meurt"), _times(r["a"]), vb, foe)
    if k == "deaths_tower":
        return "%s %s sous une tourelle adverse encore debout (%s : %s)." % (
            name, verb("meurs ", "meurt ") + _times(r["a"]), foe, vb)
    if k == "deaths_alone":
        return "%s %s sans allié à proximité (%s : %s)." % (name, verb("meurs ", "meurt ") + _times(r["a"]), foe, vb)
    if k == "deaths_first":
        return "%s %s en premier dans un combat (%s : %s)." % (
            name, verb("tombes ", "tombe ") + _times(r["a"]), foe, vb)
    if k == "kp":
        return "%s %s des éliminations de %s équipe, contre %s pour %s." % (
            name, verb("participes à ", "participe à ") + va, verb("ton", "son"), vb, foe)
    if k == "damage":
        return "%s : %s dégâts aux champions, contre %s pour %s." % ("Toi" if you else name, va, vb, foe)
    if k == "cc":
        return "%s : %s de contrôle infligé aux adversaires, contre %s pour %s." % ("Toi" if you else name, va, vb, foe)
    if k == "protect":
        return "%s : %s de soins et de boucliers donnés aux alliés, contre %s pour %s." % (
            "Toi" if you else name, va, vb, foe)
    if k == "vision":
        return "%s : score de vision de %s, contre %s pour %s." % ("Toi" if you else name, va, vb, foe)
    if k == "near":
        return "%s %s %s de la phase de lane à côté de l'ADC, %s %s." % (
            name, verb("passes", "passe"), va, foe, vb)
    if k == "away":
        if not r["a"]:
            return "L'ADC ne meurt jamais avec %s au loin ; en face, c'est arrivé %s." % (
                "toi" if you else a["label"], _times(r["b"]))
        return "L'ADC meurt %s pendant que %s en vie mais loin (en face : %s)." % (
            _times(r["a"]), "tu es" if you else a["label"] + " est", vb)
    return "%s : %s contre %s." % (r["label"], va, vb)


# ---------------------------------------------------------------------------
# L'or, rôle par rôle
# ---------------------------------------------------------------------------

def _gold_at(ctx: Ctx, champs: list[str], t: float) -> float | None:
    m = ctx.minutes
    if not m or len(m["t"]) < 2 or not champs:
        return None
    ts = m["t"]
    t = max(ts[0], min(ts[-1], t))
    j = min(len(ts) - 1, max(1, bisect.bisect_left(ts, t)))
    k = 0.0 if ts[j] == ts[j - 1] else (t - ts[j - 1]) / (ts[j] - ts[j - 1])
    one = lambda n: sum(m["gold"][c][n] for c in champs)       # noqa: E731
    return one(j - 1) + k * (one(j) - one(j - 1))


def _gold_gap(ctx: Ctx, us: list[str], them: list[str], t: float) -> int | None:
    a, b = _gold_at(ctx, us, t), _gold_at(ctx, them, t)
    return None if a is None or b is None else int(round(a - b))


def _final_gap(rows: dict, us: list[str], them: list[str]) -> int | None:
    a, b = [rows[c]["gold"] for c in us], [rows[c]["gold"] for c in them]
    if not a or len(a) != len(b) or None in a or None in b:
        return None
    return int(sum(a) - sum(b))


# ---------------------------------------------------------------------------
# Rôles et conclusion, du point de vue d'une équipe
# ---------------------------------------------------------------------------

def _verdict(points: float, end: float | None) -> str:
    """Avantage, désavantage ou équilibre. Un verdict ne contredit jamais l'or de fin de partie affiché à côté."""
    if points >= VERDICT and (end is None or end <= END_MARGIN):
        return "bad"
    if points <= -VERDICT and (end is None or end >= -END_MARGIN):
        return "good"
    return "even"


def sectors(ctx: Ctx, rows: dict, roles: dict, duels: dict, team: str) -> list[dict]:
    out = []
    lane_end = LANE_PHASE[1]
    for key, label, wanted in SECTORS:
        pick = lambda tm: [c for r in wanted for c in roles if roles[c] == r and ctx.team_of[c] == tm]   # noqa: E731
        us, them = pick(team), pick(other(team))
        if key == "bot":               # rôles non départagés : les deux joueurs restants, pris ensemble
            for tm, got in ((team, us), (other(team), them)):
                if len(got) != 2:
                    got[:] = [c for c in roles if ctx.team_of[c] == tm and roles[c] in (None,) + wanted]
        if not us or len(us) != len(them) or (key == "bot" and len(us) != 2):
            continue
        g14 = _gold_gap(ctx, us, them, lane_end) if ctx.length >= lane_end else None
        end = _gold_gap(ctx, us, them, ctx.length)
        if end is None:
            end = _final_gap(rows, us, them)
        points = 0.0
        if g14 is not None and end is not None:
            points += max(-GOLD_CAP, min(GOLD_CAP, -(0.5 * g14 * EARLY_GOLD + 0.5 * end) / 1000.0))
        elif end is not None:
            points += max(-GOLD_CAP, min(GOLD_CAP, -end / 1000.0))
        players = []
        for role in wanted:
            d = duels[team].get(role)
            if d:
                players.append({"role": role, "us": d["us"], "them": d["them"],
                                "points": round(sum(r["points"] for r in d["rows"]), 2)})
        extra = sum(p["points"] for p in players)
        points += extra * (SHARE_DUO if len(players) == 2 else SHARE_SOLO)
        if not players:                # pas de duel possible : au moins le compte des morts
            points += max(-3.0, min(3.0, 0.5 * (sum(rows[c]["deaths"] for c in us)
                                                - sum(rows[c]["deaths"] for c in them))))
        out.append({"key": key, "label": label, "us": us, "them": them, "gold_14": g14, "gold_end": end,
                    "deaths": [sum(rows[c]["deaths"] for c in us), sum(rows[c]["deaths"] for c in them)],
                    "players": players, "points": round(points, 2),
                    "verdict": _verdict(points, end)})
    return out


def _scenario(ctx: Ctx, team: str, win: bool | None) -> dict | None:
    """L'allure de la partie, d'après l'or : jamais devant, avance perdue, retour…"""
    m = ctx.minutes
    if not m or len(m["t"]) < 4:
        return None
    lead = [(t, ctx.team_gold_diff(team, t)) for t in m["t"]]
    peak = max(lead, key=lambda v: v[1])
    low = min(lead, key=lambda v: v[1])
    out = {"peak_t": peak[0], "peak": round(peak[1]), "low_t": low[0], "low": round(low[1]), "kind": "other",
           "t0": None, "t1": None}
    if win is False and peak[1] >= THROW:
        lost = next((t for t, v in lead if t > peak[0] and v <= 0), None)
        out.update({"kind": "throw", "t0": peak[0], "t1": lost if lost is not None else ctx.length,
                    "text": "Ton équipe menait de %s à %s. L'avance %s." % (
                        _po(peak[1]), fmt_time(peak[0]),
                        "a disparu à %s" % fmt_time(lost) if lost is not None else "n'a pas suffi à finir la partie")})
    elif win is False and peak[1] < NEVER_AHEAD:
        out.update({"kind": "never", "text": "Ton équipe n'a jamais vraiment été devant à l'or."})
    elif win is False:
        out["text"] = "Au mieux, ton équipe a eu %s d'avance, à %s." % (_po(peak[1]), fmt_time(peak[0]))
    elif win and low[1] <= -THROW:
        out.update({"kind": "comeback", "text": "Ton équipe a eu jusqu'à %s de retard, à %s, avant de revenir."
                                                % (_po(low[1]), fmt_time(low[0]))})
    elif win and low[1] > -NEVER_AHEAD:
        out.update({"kind": "always", "text": "Ton équipe n'a jamais vraiment été derrière à l'or."})
    elif win:
        out["text"] = "Au pire, ton équipe a eu %s de retard, à %s." % (_po(low[1]), fmt_time(low[0]))
    else:
        return None
    return out


def _gold_line(ctx: Ctx, sec: dict, team: str, total_end: float | None, me_in: bool) -> str | None:
    who = "Tu as" if me_in and len(sec["us"]) == 1 else SECTOR_WHO[sec["key"]].capitalize() + " de ton équipe a"
    face = "ton vis-à-vis" if me_in and len(sec["us"]) == 1 else "celui d'en face"
    word = lambda v: "%s %s" % (_po(v), "d'avance" if v > 0 else "de retard")       # noqa: E731
    g14, end = sec["gold_14"], sec["gold_end"]
    if g14 is None and end is None:
        return None
    if g14 is not None and end is not None:
        text = "%s %s sur %s à 14:00, et %s à la fin." % (who, word(g14), face, word(end))
    elif end is not None:
        text = "%s %s sur %s à la fin de la partie." % (who, word(end), face)
    else:
        text = "%s %s sur %s à 14:00." % (who, word(g14), face)
    if end is not None and total_end and end * total_end > 0 and abs(total_end) >= 1500:
        share = end / total_end
        if 0.25 <= share <= 1.0:
            text += " C'est %s de l'écart d'or entre les deux équipes." % _pct(share)
        elif share > 1.0:
            text += " À lui seul, ce poste pèse plus que l'écart total entre les deux équipes."
    return text


def _reach(ctx: Ctx, hero: str, deaths: list[dict]) -> dict:
    """Où était le joueur suivi quand ces alliés sont morts ?"""
    out = {"there": 0, "near": [], "far": 0, "dead": 0, "n": 0}
    for d in deaths:
        if d["x"] is None:
            continue
        out["n"] += 1
        if ctx.death_covering(hero, d["t"] - 3) is not None:
            out["dead"] += 1
            continue
        p = ctx.pos(hero, d["t"] - 8)
        if p is None:
            out["n"] -= 1
            continue
        away = geo.dist(p, (d["x"], d["y"]))
        if away <= 2800:
            out["there"] += 1
        elif _eta(away) <= REACH:
            out["near"].append(d["t"])
        else:
            out["far"] += 1
    return out


def lane_visits(ctx: Ctx, sec: dict, jungle: dict, team: str) -> list[float]:
    """Heures où le jungler de cette équipe vient sur cette lane avant 14:00 : au contact d'un adversaire sur la lane, ou dans une
    élimination avec un joueur de cette lane, rivière et jungle proches comprises."""
    champ = ctx.junglers.get(team)
    seen = [(v["t_in"], v["t_out"]) for v in ((jungle.get(team) or {}).get("lanes") or [])
            if v["lane"] == sec["key"] and v["gank"] and v["t_in"] < LANE_PHASE[1]]
    out, laners = [a for a, _b in seen], set(sec["us"]) | set(sec["them"])
    for d in _death_rows(ctx):
        there = {d["champion"], d["killer"]} | set(d["assisters"])
        if d["t"] >= LANE_PHASE[1] or d["x"] is None or champ not in there or not there & laners:
            continue
        p = (d["x"], d["y"])
        near = min(geo.LANES, key=lambda k: geo.dist_to_lane(p, k))
        if near != sec["key"] or geo.dist_to_lane(p, near) > bot_lane.RIVER_AREA or geo.in_base(p):
            continue
        if not any(a - VISIT_GAP <= d["t"] <= b + VISIT_GAP for a, b in seen):
            out.append(d["t"])
            seen.append((d["t"], d["t"]))
        elif seen[-1][0] <= d["t"] <= seen[-1][1] + VISIT_GAP:
            seen[-1] = (seen[-1][0], d["t"])
    return sorted(out)


def _your_part(ctx: Ctx, rows: dict, duels: dict, sec: dict, secs: list[dict], jungle: dict, team: str,
               hero: str | None, win: bool | None) -> list[dict]:
    """La place du joueur suivi dans cette histoire : ce qu'il pouvait, ou non, y changer."""
    if not hero or not rows[hero]["me"]:
        return []
    out = []
    mine = next((s for s in secs if hero in s["us"]), None)
    rival = ctx.junglers.get(other(team))
    is_jungler = ctx.junglers.get(team) == hero
    if hero not in sec["us"]:
        if is_jungler and sec["key"] in ("top", "mid", "bot"):
            a, b = lane_visits(ctx, sec, jungle, team), lane_visits(ctx, sec, jungle, other(team))
            where = SECTOR_WHERE[sec["key"]]
            text = "Avant 14:00, tu viens %s %s ou juste à côté, face à un adversaire" % (_times(len(a)), where) if a else \
                "Avant 14:00, tu ne viens jamais %s ni juste à côté, face à un adversaire" % where
            if rival:
                text += " (%s : %s)" % (ctx.label[rival], _times(len(b)) if b else "jamais")
            out.append({"kind": "info", "text": text + ".", "times": a})
        fallen = [] if win else [d for c in sec["us"] for d in rows[c]["deaths_list"]]
        r = _reach(ctx, hero, fallen)
        if r["n"] >= 2:
            parts = []
            if r["there"]:
                parts.append("sur place %s" % _times(r["there"]))
            if r["near"]:
                parts.append("à moins de %s de trajet %s" % (_secs(REACH), _times(len(r["near"]))))
            if r["far"]:
                parts.append("trop loin %s" % _times(r["far"]))
            if r["dead"]:
                parts.append("en attente de réapparition %s" % _times(r["dead"]))
            out.append({"kind": "info", "times": sorted(r["near"]),
                        "text": "Sur les %d morts de ce poste, tu étais %s." % (r["n"], _join(parts))})
        if mine and (mine["gold_14"] is not None or mine["gold_end"] is not None):
            g = mine["gold_14"] if mine["gold_14"] is not None else mine["gold_end"]
            out.append({"kind": "good" if g >= 300 else "bad" if g <= -300 else "info", "times": [],
                        "text": "Ton propre duel : %s %s %s." % (
                            _po(g), "d'avance" if g >= 0 else "de retard",
                            "à 14:00" if mine["gold_14"] is not None else "à la fin")})
    role = rows[hero]["role"]
    duel = duels[team].get(role) if role else None
    if duel and hero not in sec["us"]:
        sign = -1.0 if win else 1.0
        own = sorted((r for r in duel["rows"] if sign * r["points"] >= 0.6), key=lambda r: -sign * r["points"])[:2]
        for r in own:
            out.append({"kind": "good" if win else "bad", "times": r["times_a"],
                        "text": _sentence(r, rows[hero], rows[duel["them"]])})
    return out


def _next_time(ctx: Ctx, rows: dict, sec: dict, focus: list[str], hero: str | None, team: str,
               moments: list[dict]) -> list[str]:
    """Une ou deux idées pour la prochaine partie, tirées de ce qui s'est répété (jamais d'une seule action)."""
    out = []
    if hero and hero in focus:
        r = rows[hero]
        if (r["deaths_tower"] or 0) >= 3:
            out.append("Tes morts sous tourelle se répètent : revois-les en priorité, c'est ce qui dépend le plus de toi.")
        if (r["deaths_alone"] or 0) >= 3:
            out.append("Tu meurs souvent sans allié à proximité : regarde où était %s juste avant." % (
                ctx.label.get(ctx.junglers.get(other(team)) or "", "le jungler adverse")))
        return out[:2]
    for c in focus:
        r = rows[c]
        towers = [d for d in r["deaths_list"] if d["tower"]]
        if len(towers) >= 3:
            taken = 0
            for d in towers:
                for m in moments:
                    if m["t0"] <= d["t"] + 60 and m["t_end"] >= d["t"] - 5 and any(
                            k["team"] == team and k["kind"] != "death" and -5 <= k["t"] - d["t"] <= 60
                            for k in m.get("marks") or []):
                        taken += 1
                        break
            got = "%s seulement, ton équipe prend un objectif ou une tourelle dans la minute" % _times(taken) if taken \
                else "ton équipe n'en tire jamais un objectif ou une tourelle dans la minute"
            out.append("%s meurt %s sous une tourelle adverse ; %s. Tu ne peux pas empêcher un allié d'y aller, mais tu "
                       "peux prendre quelque chose ailleurs pendant ce temps : un camp, un objectif, l'autre côté de la carte."
                       % (r["label"], _times(len(towers)), got))
            break
    if sec["key"] == "bot" and not out:
        away = [d for c in focus for d in rows[c]["deaths_list"] if d["t"] < LANE_PHASE[1]]
        if len(away) >= 3:
            out.append("%d morts de ce côté avant 14:00 : venir plus tôt au bot, ou assumer l'échange au top, sont "
                       "deux pistes à tester." % len(away))
    return out[:2]


LIMITS = ("Ce que l'appli ne voit pas : les sorts ratés ou réussis, le placement au millimètre et ce que l'équipe se disait. "
          "Ni la minimap ni le fichier du replay ne les donnent. Pour les combos, regarde les moments cités dans le replay.")


def conclusion(ctx: Ctx, rows: dict, duels: dict, secs: list[dict], jungle: dict, moments: list[dict], team: str,
               hero: str | None, win: bool | None, turn: dict | None, lane: dict | None = None) -> dict:
    looking = "good" if win else "bad"                # victoire : ce qui a fait gagner ; sinon, ce qui a coûté
    sign = -1.0 if win else 1.0
    order = sorted(secs, key=lambda s: -sign * s["points"])
    scenario = _scenario(ctx, team, win)
    known_gold = any(s["gold_14"] is not None or s["gold_end"] is not None for s in secs)
    out = {"win": win, "looking": looking, "sector": None, "confidence": "none", "focus": [], "headline": "",
           "sub": "", "evidence": [], "against": [], "you": [], "next": [], "scenario": scenario,
           "second": None, "approx": False, "limits": LIMITS}
    if not order or not any(s["players"] or s["gold_end"] is not None for s in order):
        out["headline"] = "Pas assez de données pour dire où ça s'est joué."
        out["sub"] = "Les rôles des joueurs n'ont pas pu être établis pour cette partie."
        return out
    top = order[0]
    second = order[1] if len(order) > 1 else None
    score, next_score = sign * top["points"], sign * second["points"] if second else 0.0
    if score < CLEAR:
        out["confidence"] = "none"
        out["headline"] = "Aucun poste ne sort du lot : %s se joue sur l'ensemble." % (
            "la victoire" if win else "la défaite" if win is False else "la partie")
        out["sub"] = "Les duels sont proches : regarde plutôt les moments clés." \
            if all(s["verdict"] == "even" for s in secs) else \
            "Il y a des écarts à certains postes, mais aucun n'explique la partie à lui seul : regarde plutôt les moments clés."
    else:
        out["confidence"] = "clear" if score >= NET * max(next_score, 0.01) and known_gold else "shared"
        out["sector"] = top["key"]
        focus = list(top["us"])
        name = unsure = None                          # unsure : ses chiffres ressortent, mais la lane ne tranche pas
        told = lane["cause"] if lane and top["key"] == "bot" else None        # ce que dit la lane, voir duo.py
        if len(top["players"]) == 2:
            pa, pb = sorted(top["players"], key=lambda p: -sign * p["points"])
            if sign * pa["points"] >= FOCUS_MIN and sign * pa["points"] >= FOCUS_RATIO * max(sign * pb["points"], 0.0) \
                    and sign * (pa["points"] - pb["points"]) >= FOCUS_MIN:
                # La lane montre une autre cause, ou quelqu'un qui tombe en tenant pour l'autre : on parle du duo, sans désigner.
                if not win and lane and pa["us"] in lane["excused"]:
                    pass
                elif not win and told == "open":
                    unsure = pa
                elif told not in bot_lane.BLAMES or told == {"UTILITY": "support", "BOTTOM": "adc"}[pa["role"]] \
                        or lane["side"] != team:
                    focus = [pa["us"]]
                    name = pa
        out["focus"] = focus
        me_there = any(rows[c]["me"] for c in focus)
        where = SECTOR_WHERE[top["key"]]
        lead = "C'est %s que la partie s'est gagnée" if win else "C'est %s que ça a le plus foiré" \
            if win is False else "C'est %s que ça a le plus coûté"
        text = lead % where
        if name:
            text += ", surtout au poste %s (%s)" % (
                "de support" if name["role"] == "UTILITY" else "d'ADC",
                "toi" if me_there else ctx.label[name["us"]])
        elif me_there and len(top["us"]) == 1:
            text += ", donc à ton poste"
        elif len(top["us"]) == 1:
            text += " (%s)" % ctx.label[top["us"][0]]
        out["headline"] = text + "."
        if out["confidence"] == "shared":
            if second and next_score >= VERDICT:
                out["second"] = second["key"]
                yours = any(rows[c]["me"] for c in second["us"])
                who = "ton propre poste (%s)" % ROLE_LABEL[rows[second["us"][0]]["role"]].lower() \
                    if yours and len(second["us"]) == 1 else SECTOR_WHO[second["key"]]
                out["sub"] = ("%s a aussi beaucoup compté." % who if win else
                              "Mais ce n'est pas le seul problème : %s pèse aussi." % who)
                out["sub"] = out["sub"][0].upper() + out["sub"][1:]
            else:
                out["sub"] = "C'est un indice, pas une certitude : l'or de chaque joueur n'est pas connu pour cette partie." \
                    if not known_gold else "L'écart avec les autres postes est réel, mais pas énorme."
        else:
            out["sub"] = "L'écart avec les autres postes est net."
        out["approx"] = any(not d["exact"] for c in focus for d in rows[c]["deaths_list"])
        # -- preuves
        total_end = None
        gaps = [s["gold_end"] for s in secs]
        if len(gaps) == 4 and None not in gaps:
            total_end = float(sum(gaps))
        line = _gold_line(ctx, top, team, total_end, me_there)
        if line:
            out["evidence"].append({"text": line, "times": [], "champion": None, "depends": False})
        pool, back = [], []
        for p in top["players"]:
            if p["us"] not in focus:
                continue
            d = duels[team][p["role"]]
            for r in d["rows"]:
                w = sign * r["points"]
                item = {"text": _sentence(r, rows[p["us"]], rows[p["them"]]), "champion": p["us"],
                        "times": r["times_a"] if r["times_a"] else [], "depends": r["champion"]}
                (pool if w > 0 else back).append((abs(w), item)) if w else None
        if told in bot_lane.BLAMES:
            out["evidence"].append({"text": " ".join([lane["headline"]] + [e["text"] for e in lane["evidence"][:1]]),
                                    "times": lane["evidence"][0]["times"] if lane["evidence"] else [],
                                    "champion": None, "depends": False})
        pool.sort(key=lambda v: -v[0])
        back.sort(key=lambda v: -v[0])
        out["evidence"] += [i for _w, i in pool[:5]]
        out["against"] = [i for _w, i in back[:3]]
        if told == "open":
            out["against"].insert(0, {"text": "Pour la lane elle-même, avant %s : %s%s" % (
                fmt_time(bot_lane.WINDOW[1]), lane["headline"][0].lower(), lane["headline"][1:]),
                "times": [], "champion": None, "depends": False})
        # Séparer la façon de jouer du rôle que l'assemblage des champions laissait à l'ADC.
        adc = name or unsure
        if not win and lane and lane.get("hard") and adc and adc["role"] == "BOTTOM":
            whose = "Ton rôle" if rows[adc["us"]]["me"] else "Son rôle" if name else "Le rôle de l'ADC (%s)" % ctx.label[adc["us"]]
            out["against"].insert(0, {"text": "%s était peut-être plus difficile dans cet assemblage. %s" % (
                whose, lane["hard"]), "times": [], "champion": adc["us"], "depends": True})
        if len(top["players"]) == 2 and len(focus) == 1:
            mate = next(p for p in top["players"] if p["us"] not in focus)
            if sign * mate["points"] >= 0.8:
                d = duels[team][mate["role"]]
                r = max(d["rows"], key=lambda r: sign * r["points"])
                out["against"].append({"text": "L'autre moitié du duo compte aussi. " + _sentence(
                    r, rows[mate["us"]], rows[mate["them"]]), "champion": mate["us"],
                    "times": r["times_a"], "depends": r["champion"]})
        out["you"] = _your_part(ctx, rows, duels, top, secs, jungle, team, hero, win)
        if not win:
            out["next"] = _next_time(ctx, rows, top, focus, hero, team, moments)
    if scenario and scenario["kind"] == "throw":
        # La partie était gagnable : ce qui compte d'abord, c'est le moment où l'avance s'en va.
        inside = [m["id"] for m in moments if scenario["t0"] <= m["t0"] <= scenario["t1"]
                  and m["views"][team]["verdict"] == "bad"][:4]
        scenario["moments"] = inside
        costly = " (%s)" % _join([ctx.label[c] for c in out["focus"]]) if len(out["focus"]) == 1 else ""
        out["headline"] = "La partie était en main, elle se perd %s." % (
            "entre %s et %s" % (fmt_time(scenario["t0"]), fmt_time(scenario["t1"])))
        out["sub"] = scenario["text"] + (" Sur l'ensemble de la partie, c'est %s que ça a le plus coûté%s." % (
            SECTOR_WHERE[out["sector"]], costly) if out["sector"] else "")
        if out["confidence"] == "clear":
            out["confidence"] = "shared"
    return out


# ---------------------------------------------------------------------------

def build(players: list[dict], tracks: dict, length: float, deaths: dict, junglers: dict, facts: dict,
          teams: dict, story: dict | None, heroes: dict) -> dict:
    """Fiches des dix joueurs, duels par rôle, provenance de l'écart d'or et conclusion pour chaque équipe."""
    ctx = Ctx(players, tracks, length, deaths, junglers, facts)
    moments = (story or {}).get("moments") or []
    roles = assign_roles(ctx)
    dying = read_deaths(ctx, moments)
    rows = player_rows(ctx, roles, dying)
    duos = {team: duo(ctx, roles, dying, team) for team in ("blue", "red")}
    duels: dict[str, dict] = {"blue": {}, "red": {}}
    for role in ROLES:
        a = next((c for c, r in roles.items() if r == role and ctx.team_of[c] == "blue"), None)
        b = next((c for c, r in roles.items() if r == role and ctx.team_of[c] == "red"), None)
        if not a or not b:
            continue
        table = compare(rows[a], rows[b], role, duos["blue"], duos["red"])
        for team, us, them, rs in (("blue", a, b, table), ("red", b, a, _flip(table))):
            g14 = _gold_gap(ctx, [us], [them], LANE_PHASE[1]) if ctx.length >= LANE_PHASE[1] else None
            duels[team][role] = {"role": role, "label": ROLE_LABEL[role], "us": us, "them": them, "rows": rs,
                                 "gold_14": g14}
    out = {"players": rows, "roles": roles, "duos": duos, "teams": {}}
    secs_of = {team: sectors(ctx, rows, roles, duels, team) for team in ("blue", "red")}
    lanes = bot_lane.build(ctx, rows, roles, {t: next((s for s in secs_of[t] if s["key"] == "bot"), None) for t in secs_of},
                           _towers(ctx), tower_range=TOWER_RANGE, lane_end=LANE_PHASE[1], reach=REACH)
    for team in ("blue", "red"):
        secs = secs_of[team]
        summary = ((story or {}).get("summary") or {}).get(team) or {}
        win = summary.get("win")
        if win is None:
            win = next(((facts.get("final") or {}).get(c, {}).get("win") for c, t in ctx.team_of.items()
                        if t == team and (facts.get("final") or {}).get(c, {}).get("win") is not None), None)
        for role, d in duels[team].items():
            pts = sum(r["points"] for r in d["rows"])
            gap = d["gold_14"] if d["gold_14"] is not None else _final_gap(rows, [d["us"]], [d["them"]])
            if gap is not None and role != "UTILITY":
                pts += max(-3.0, min(3.0, -gap / 1000.0))
            alone = next((s for s in secs if s["us"] == [d["us"]]), None)     # un poste d'un seul joueur, c'est son duel
            d["verdict"] = alone["verdict"] if alone else _verdict(
                pts, None if role == "UTILITY" else _final_gap(rows, [d["us"]], [d["them"]]))
        gold = None
        if ctx.minutes and len(secs) == 4:
            gold = {"t": [round(t) for t in ctx.minutes["t"]],
                    "roles": {s["key"]: [_gold_gap(ctx, s["us"], s["them"], t) for t in ctx.minutes["t"]] for s in secs}}
        end = conclusion(ctx, rows, duels, secs, teams or {}, moments, team, heroes.get(team), win, summary.get("turn"),
                         lanes[team])
        if lanes[team]:
            lanes[team]["note"] = bot_lane.note(lanes[team], end, rows)
        out["teams"][team] = {
            "sectors": secs, "duels": [duels[team][r] for r in ROLES if r in duels[team]], "gold_series": gold,
            "duo": lanes[team], "conclusion": end}
    return out
