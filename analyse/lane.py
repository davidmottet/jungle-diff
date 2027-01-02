"""Les mesures d'une lane : ce que l'on sait compter pour les deux joueurs qui se font face, avant de juger quoi que ce soit.

Sbires, temps passé en lane, retours en base, morts en lane, décalages, départs de celui d'en face. C'est le pendant de
`mesures.py`, qui fait la même chose pour la jungle : mêmes clés quand la mesure est la même (objectifs, morts, balises), pour
que `avance.py` et les étapes communes lisent les deux. Rien ici ne dit si c'est bien ou mal. Ce qu'on ne sait pas vaut None.

Le jeu ne dit ni quels sbires sont ratés, ni où en est la vague : on ne les invente pas.
"""
from __future__ import annotations

from . import avance, duo, geo
from .jungle import EARLY_END
from .mesures import GOLD_AGE, ME_SEEN, SHORT, _inferred, _objectives, _pit, _seen, pocket
from .story import Ctx, other

VERSION = 1
#: les rôles mesurés ici, et leur lane
LANE_OF = {"TOP": "top", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "bot"}
#: au bot, on est deux : l'autre moitié du duo
MATE = {"BOTTOM": "UTILITY", "UTILITY": "BOTTOM"}
#: un avantage d'or pris sans élimination. Un support ne prend pas les sbires : pour lui, c'est seulement de l'or
FARM_LABEL = {"TOP": "plus de sbires que le top d'en face", "MIDDLE": "plus de sbires que le mid d'en face",
              "BOTTOM": "plus de sbires que l'ADC d'en face", "UTILITY": "plus d'or que le support d'en face"}
START = 90.0                 # les sbires arrivent en lane
WIDE = 1800.0                # à cette distance du tracé de sa lane, on y est encore (buissons et entrées de la rivière compris)
AWAY_LEAST = 12              # secondes hors de sa lane pour que ce soit un départ
AWAY_JOIN = 6                # revenir moins longtemps que ça n'est pas un retour
NEAR = 2000.0                # un adversaire d'une autre lane à cette distance : on y joue
PLACES = 3000.0              # une autre lane, avec la rivière et la jungle juste à côté
PIT_NEAR, PIT_TIME = 3000.0, 20.0    # un départ pour un objectif se juge avec les objectifs, pas ici
SETTLE = 15.0                # le temps de reprendre la vague, avant de compter ce que le départ a coûté
FORWARD = 800.0              # plus loin que ça après la rivière (sur x + y) : avancé
THERE = 2500.0               # près de l'action
SAME_ACTION = 30.0           # deux éliminations si proches : la même action
HOME = 3000.0                # autour de la fontaine


def _cs(ctx: Ctx, champ: str | None, t: float, after: bool = False) -> int | None:
    """Les sbires et monstres de ce champion, au dernier relevé avant t, ou au premier après (`after`)."""
    for block, age in ((ctx.minutes, GOLD_AGE), (ctx.samples, 20.0)):
        row = ((block or {}).get("cs") or {}).get(champ or "")
        if not row:
            continue
        ts = block["t"]
        i = next((k for k, x in enumerate(ts) if x >= t - 0.5), None) if after else \
            max((k for k, x in enumerate(ts) if x <= t + 0.5), default=None)
        if i is not None and abs(ts[i] - t) <= age and row[i] is not None:
            return int(row[i])
    return None


def _counted(ctx: Ctx, champ: str) -> bool:
    """Les sbires sont-ils connus à l'unité ? Le direct du jeu ne les donne que de 10 en 10 : trop gros pour un petit écart."""
    return bool(((ctx.minutes or {}).get("cs") or {}).get(champ))


def _pair(ctx: Ctx, me: str, rival: str | None, t: float) -> dict:
    """Aucun chiffre si la partie s'arrête avant : le dernier relevé parlerait d'une autre heure."""
    known = ctx.length >= t - 1
    return {"me": _cs(ctx, me, t) if known else None, "rival": _cs(ctx, rival, t) if known else None}


def _in_lane(p: tuple[float, float] | None, lane: str) -> bool:
    return p is not None and geo.in_base(p) is None and geo.dist_to_lane(p, lane) <= WIDE


def _where(p: tuple[float, float], own: str) -> str | None:
    """L'autre lane où se passe l'action, ou None : rivière et jungle, loin de tout."""
    lane = min((n for n in geo.LANES if n != own), key=lambda n: geo.dist_to_lane(p, n))
    return lane if geo.dist_to_lane(p, lane) <= PLACES else None


def _spot(ctx: Ctx, k: dict) -> tuple[float, float] | None:
    return (float(k["x"]), float(k["y"])) if k.get("x") is not None else ctx.pos(k["victim"], k["t"])


def _share(ctx: Ctx, champ: str | None, lane: str, end: float) -> float | None:
    """Part du temps passé dans sa lane avant 14:00. La base et la mort comptent comme des absences."""
    if not champ:
        return None
    there = known = 0
    for k in range(int(START), int(end)):
        dead = ctx.death_covering(champ, k) is not None
        p = ctx.raw(champ, k)
        if p is None and not dead:
            continue
        known += 1
        there += not dead and _in_lane(p, lane)
    return round(there / known, 2) if known >= 120 else None


def _backs(ctx: Ctx, champ: str | None, lane: str, end: float) -> list[dict]:
    """Les retours en base voulus, avant 14:00. `out` : secondes avant de revoir ce champion dans sa lane."""
    if not champ:
        return []
    team, out, away = ctx.team_of[champ], [], False
    for k in range(int(START), int(end)):
        p = ctx.raw(champ, k)
        if ctx.death_covering(champ, k) is not None:
            away = False                               # réapparaître à la fontaine n'est pas un retour choisi
        elif p is not None and geo.dist(p, geo.FOUNTAIN[team]) <= HOME:
            if away:
                again = next((n for n in range(k, min(int(ctx.length), k + 180)) if _in_lane(ctx.raw(champ, n), lane)), None)
                out.append({"t": float(k), "gold": pocket(ctx, champ, k - 8.0, fresh=False), "out": None if again is None else again - k})
            away = False
        elif p is not None and geo.in_base(p) is None:
            away = True
    return out


def _deaths_in_lane(ctx: Ctx, champ: str | None, rival: str | None, lane: str, backs: list[dict], second: str | None = None) -> list[dict] | None:
    """Les morts dans sa lane avant 14:00, et qui y prend part. None si le jeu n'a pas donné les éliminations.
    `second` : au bot, l'autre moitié du duo d'en face."""
    kills = ctx.facts.get("kills")
    if not champ or kills is None:
        return None
    team, out = ctx.team_of[champ], []
    jungler = ctx.junglers.get(other(team))
    for k in sorted(kills, key=lambda k: k["t"]):
        p = _spot(ctx, k) if k["victim"] == champ and k["t"] < EARLY_END else None
        if p is None or not _in_lane(p, lane):
            continue
        foes = {c for c in [k.get("killer")] + list(k.get("assisters") or []) if ctx.team_of.get(c) == other(team)}
        past = (p[0] + p[1] - geo.RIVER_CENTER) * (1 if team == "blue" else -1)
        out.append({"t": float(k["t"]), "by": "jungler" if jungler in foes else "autre" if foes - {rival, second} else
                    "duo" if foes and second else "duel" if foes else "sbires",
                    "forward": past > FORWARD, "gold": pocket(ctx, champ, k["t"], backs=backs)})
    return out


def _away(ctx: Ctx, champ: str, lane: str, end: float) -> list[tuple[int, int]]:
    """Les passages hors de sa lane, en vie et hors de la base."""
    spans: list[list[int]] = []
    for k in range(int(START), int(end)):
        p = ctx.raw(champ, k)
        if p is None or geo.in_base(p) is not None or _in_lane(p, lane) or ctx.death_covering(champ, k) is not None:
            continue
        if spans and k - spans[-1][1] <= AWAY_JOIN:
            spans[-1][1] = k
        else:
            spans.append([k, k])
    return [(a, b) for a, b in spans if b - a >= AWAY_LEAST]


def _roams(ctx: Ctx, champ: str, rival: str | None, lane: str, end: float, mate: str | None = None, second: str | None = None) -> list[dict] | None:
    """Les départs vers une autre lane, la rivière ou la jungle, quand il s'y passe quelque chose. None sans les éliminations."""
    kills = ctx.facts.get("kills")
    if kills is None:
        return None
    team, out = ctx.team_of[champ], []
    others = [c for c, tm in ctx.team_of.items() if tm != team and c not in (rival, second)]
    pits = [(float(o["t"]), pit) for o in ctx.facts.get("objectives") or [] for pit in (_pit(o),) if pit is not None]
    for a, b in _away(ctx, champ, lane, end):
        path = [(k, p) for k in range(a, b + 1) for p in (ctx.raw(champ, k),) if p is not None]
        met = [(k, p, c) for k, p in path for c in others for q in (ctx.raw(c, k),) if q is not None and geo.dist(p, q) <= NEAR]
        mine = [(k, p) for k in kills if a - 2 <= k["t"] <= b + 4 for p in (_spot(ctx, k),) if p is not None and not _in_lane(p, lane)
                and champ in [k["victim"], k.get("killer")] + list(k.get("assisters") or [])]
        if not met and not mine:
            continue
        died = any(k["victim"] == champ for k, _p in mine)
        won = "elimination" if any(k.get("killer") == champ for k, _p in mine) else \
            "assistance" if any(champ in (k.get("assisters") or []) for k, _p in mine) else None
        at = mine[0][1] if mine else met[len(met) // 2][1]
        before, after = ((_cs(ctx, champ, t, late), _cs(ctx, rival, t, late)) for t, late in ((a, False), (b + SETTLE, True)))
        cost = None if not _counted(ctx, champ) or None in before or None in after else (after[1] - before[1]) - (after[0] - before[0])
        out.append({"id": len(out), "t0": float(a), "t1": float(b), "lane": _where(at, lane), "cost": cost,
                    "result": "echange" if won and died else won or ("mort" if died else "sans"),
                    "objective": any(a - PIT_TIME <= t <= b + PIT_TIME and any(geo.dist(p, pit) <= PIT_NEAR for _k, p in path)
                                     for t, pit in pits),
                    # Au bot : l'autre moitié du duo est-elle tombée dans la lane pendant ce temps ?
                    "mate": bool(mate) and any(k["victim"] == mate and a <= k["t"] <= b + SETTLE and _in_lane(_spot(ctx, k), lane) for k in kills),
                    "enemies": sorted({c for _k, _p, c in met}), "up": []})
    return out


def _left(ctx: Ctx, champ: str, rival: str | None, lane: str) -> list[dict] | None:
    """Celui d'en face quitte la lane et un de tes alliés tombe ailleurs, avant 14:00 : où étais-tu ?"""
    kills = ctx.facts.get("kills")
    if kills is None or not rival:
        return None
    team, out = ctx.team_of[champ], []
    for k in sorted(kills, key=lambda k: k["t"]):
        t, ally = float(k["t"]), k["victim"]
        if t >= EARLY_END or ally == champ or ctx.team_of.get(ally) != team or rival not in [k.get("killer")] + list(k.get("assisters") or []):
            continue
        p = _spot(ctx, k)
        if p is None or _in_lane(p, lane):
            continue
        if out and t - out[-1]["t"] <= SAME_ACTION:    # un doublé : une seule fois
            out[-1]["victims"].append(ally)
            continue
        here = ctx.pos(champ, t, back=8)
        gone = next((s for s in range(0, 91) for q in (ctx.raw(rival, int(t) - s),)
                     if q is not None and not _inferred(ctx, rival, int(t) - s) and _in_lane(q, lane)), None)
        case = "mort" if ctx.death_covering(champ, t) is not None else "inconnu" if here is None else \
            "sur_place" if geo.dist(here, p) <= THERE else "base" if geo.in_base(here) == team else \
            "reste" if _in_lane(here, lane) else "ailleurs"
        out.append({"id": len(out), "t": t, "lane": _where(p, lane), "case": case, "gone": gone, "victims": [ally]})
    return out


def _cover(ctx: Ctx, champ: str | None, mate: str | None, lane: str) -> list[dict] | None:
    """Ton ADC tombe dans la lane avant 14:00 : où étais-tu ? Une place déduite, ou une raison d'être ailleurs, ne t'accuse pas."""
    kills = ctx.facts.get("kills")
    if not champ or not mate or kills is None:
        return None
    team, out = ctx.team_of[champ], []
    for k in sorted(kills, key=lambda k: k["t"]):
        t, p = float(k["t"]), _spot(ctx, k) if k["victim"] == mate and k["t"] < EARLY_END else None
        if p is None or not _in_lane(p, lane):
            continue
        here = next((q for s in range(0, 4) for q in (ctx.raw(champ, int(t) - s),)
                     if q is not None and not _inferred(ctx, champ, int(t) - s)), None)
        far = None if here is None else geo.dist(here, p)
        case = "mort" if ctx.death_covering(champ, t - 0.5) is not None else "inconnu" if far is None else "pres" if far < duo.APART else \
            "base" if geo.in_base(here) == team else "aide" if duo.elsewhere(ctx, champ, t) else "loin"
        out.append({"t": t, "case": case, "dist": None if far is None else int(round(far))})
    return out


def _part(ctx: Ctx, champ: str | None) -> float | None:
    """La part des éliminations de l'équipe où ce joueur est pour quelque chose, d'après les chiffres de fin."""
    final = ctx.facts.get("final") or {}
    own = final.get(champ or "") or {}
    kills = [(final.get(c) or {}).get("kills") for c, tm in ctx.team_of.items() if champ and tm == ctx.team_of[champ]]
    if None in kills or not sum(kills) or own.get("assists") is None:
        return None
    return round((own["kills"] + own["assists"]) / float(sum(kills)), 2)


def _sheet(ctx: Ctx, role: str, me: str, rival: str | None, rows: dict, mate: str | None = None, second: str | None = None) -> dict:
    lane, end, final = LANE_OF[role], min(ctx.length, EARLY_END), ctx.facts.get("final") or {}
    seen = {"me": _seen(ctx, me, START, end), "rival": _seen(ctx, rival, START, end)}
    backs, his = _backs(ctx, me, lane, end), _backs(ctx, rival, lane, end)
    stat = lambda champ, key: (final.get(champ or "") or {}).get(key)                                       # noqa: E731
    both = lambda key: {"me": stat(me, key), "rival": stat(rival, key)}                                     # noqa: E731
    alone = role == "UTILITY"
    return {
        "who": me, "rival": rival, "role": role, "lane": lane, "seen": seen, "mate": mate, "second": second,
        "why": "trop_court" if ctx.length < SHORT else None if (seen["me"] or 0) >= ME_SEEN else "trop_peu_vu",
        "farm": {"cs10": _pair(ctx, me, rival, 600.0), "cs14": _pair(ctx, me, rival, EARLY_END), "exact": _counted(ctx, me)},
        "there": {"me": _share(ctx, me, lane, end), "rival": _share(ctx, rival, lane, end)},
        "backs": backs, "rival_backs": len(his),
        "falls": {"me": _deaths_in_lane(ctx, me, rival, lane, backs, second), "rival": _deaths_in_lane(ctx, rival, me, lane, his, mate)},
        "ganks": _roams(ctx, me, rival, lane, end, mate, second), "left": None if mate else _left(ctx, me, rival, lane),
        # Le support, et son ADC ; puis ce que chacun pèse dans les combats.
        "cover": {"me": _cover(ctx, me, mate, lane), "rival": _cover(ctx, rival, second, lane)} if alone else None,
        "hits": {"damage": both("damage_champions"), "gold": both("gold"), "part": {"me": _part(ctx, me), "rival": _part(ctx, rival)}},
        "objectives": _objectives(ctx, me, rival),
        "deaths": [{"t": d["t"], "gold": pocket(ctx, me, d["t"], backs=backs), "alone": d["alone"], "tower": d["tower"],
                    "first": d["first"]} for d in (rows.get(me) or {}).get("deaths_list") or []],
        "wards": {"control": both("control_wards"), "placed": both("wards_placed"), "score": both("vision")},
        # Ce que `avance` demande et qui n'existe qu'en jungle.
        "clear": {"gap": None, "me": None}, "idle": [],
    }


def build(ctx: Ctx, line: dict | None, told: dict | None) -> dict:
    """{rôle : {"measures", "advantage"}}, chacun par équipe comme pour la jungle. `line` : la section `lineup`."""
    rows = (line or {}).get("players") or {}
    roles, out = {c: r.get("role") for c, r in rows.items()}, {}
    for role in LANE_OF:
        who = {team: [c for c, tm in ctx.team_of.items() if tm == team and roles.get(c) == role] for team in ("blue", "red")}
        pair = {team: [c for c, tm in ctx.team_of.items() if tm == team and roles.get(c) == MATE.get(role, "-")] for team in ("blue", "red")}
        one = lambda found: found[0] if len(found) == 1 else None                                           # noqa: E731
        teams = {team: _sheet(ctx, role, mine[0], one(who[other(team)]), rows, one(pair[team]), one(pair[other(team)]))
                 for team, mine in who.items() if len(mine) == 1}
        if teams:
            out[role] = {"measures": {"v": VERSION, "teams": teams},
                         "advantage": avance.build_lane(ctx, teams, told, FARM_LABEL[role], None if role == "UTILITY" else "cs")}
    return out
