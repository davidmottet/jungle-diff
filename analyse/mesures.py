"""Les mesures de la jungle : ce que l'on sait compter, pour chaque jungler, avant de juger quoi que ce soit.

Premier tour, camps qui attendent, temps creux, retours en base, passages en lane, retours de l'autre jungler, objectifs,
morts. Rien ici ne dit si c'est bien ou mal : `avance.py` suit les avantages, d'autres modules en tirent des conseils.
Ce qu'on ne sait pas vaut None, et `why` dit pourquoi.
"""
from __future__ import annotations

from . import duo, geo
from .jungle import CLEAR_GAP, EARLY_END
from .story import Ctx, objective_label, other

VERSION = 1
CLEAR_LIMIT = 240.0          # les six camps faits à cette heure ?
CLEAR_LAST = 330.0           # un premier tour ne va pas plus loin
FULL = 6                     # camps d'une jungle
IDLE = 25.0                  # au moins ce temps sans camp, lane, combat, objectif ni base : un creux
IDLE_ENEMY = 1800.0          # un adversaire à cette distance : tu joues autour de lui, ce n'est pas un creux
WAITS = 60.0                 # un camp qui attend au moins ce temps est montré
BACK_BEFORE, BACK_AFTER = 8.0, 25.0  # un retour en base commence avant l'arrivée à la fontaine, et on n'en ressort pas d'un coup
VISIT_GAP = 30.0             # deux actions du jungler à moins de ce délai : une seule venue
WITH = 2000.0               # un laner à cette distance : vous y étiez ensemble
RESULT = 20.0                # ce qui arrive dans les 20 s après un passage en lane en fait partie
BEHIND_NEAR, BEHIND_WINDOW, BEHIND_LEFT = 2500.0, 45, 5
PLACE = 2500.0               # à cette distance de la fosse, tu es en place
BEFORE = 30.0                # l'état de chacun est regardé 30 s avant la prise
HORDE_GAP = 60.0             # deux prises de larves à moins d'une minute : le même groupe
ME_SEEN, RIVAL_SEEN = 0.6, 0.5       # part du temps où il faut voir l'icône pour parler des camps, puis de l'autre jungler
SHORT = 600.0                # partie trop courte pour ces mesures
GOLD_AGE = 75.0              # l'or en poche est relevé une fois par minute
FAST_BARON, FAST_HORDE = 1170.0, 930.0       # plus tôt, ou plus tard que ça : un mode de jeu plus rapide

_ROLE_LANE = {"TOP": "top", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "bot"}


def _inferred(ctx: Ctx, champ: str, t: float) -> bool:
    marks = ctx.tracks[champ].get("inf") or []
    return bool(0 <= int(t) < len(marks) and marks[int(t)])


def _seen(ctx: Ctx, champ: str | None, t0: float, t1: float) -> float | None:
    """Part du temps passé en vie, hors de la base, où l'icône est vraiment vue."""
    if not champ:
        return None
    seen = total = 0
    team = ctx.team_of[champ]
    for k in range(int(t0), int(t1)):
        p = ctx.raw(champ, k)
        if (p is not None and geo.in_base(p) == team) or ctx.death_covering(champ, k) is not None:
            continue
        total += 1
        seen += p is not None and not _inferred(ctx, champ, k)
    return round(seen / total, 2) if total else 0.0


def rhythm(ctx: Ctx) -> str:
    for o in ctx.facts.get("objectives") or []:
        if (o["type"] == "Baron" and o["t"] < FAST_BARON) or (o["type"] == "Horde" and o["t"] > FAST_HORDE):
            return "rapide"
    return "normal"


# ---------------------------------------------------------------------------
# Les camps
# ---------------------------------------------------------------------------

def _done(j: dict) -> list[dict]:
    """Les camps faits, des deux côtés : aller prendre ceux d'en face fait partie du tour."""
    return [v for v in j.get("visits") or [] if v["clear"] and v["kind"] in ("camp", "buff")]


def clear_run(ctx: Ctx, j: dict) -> dict | None:
    """Le premier tour : tes camps enchaînés sans trou, jusqu'aux six ou à ce qui l'arrête."""
    run: list[dict] = []
    cuts = [d["t"] for d in ctx.deaths.get(j["champion"]) or []] + [r["t"] for r in j.get("recalls") or []]
    for v in _done(j):
        if v["t_in"] > CLEAR_LAST or len({x["camp"] for x in run}) == FULL or (run and (
                v["t_in"] - run[-1]["t_out"] > CLEAR_GAP or any(run[-1]["t_out"] <= t <= v["t_in"] for t in cuts))):
            break
        run.append(v)
    if not run:
        return None
    ends: dict[str, float] = {}                    # chaque camp compte une fois, même si on y repasse
    for v in run:
        ends.setdefault(v["camp"], v["t_out"])
    ids = list(ends)
    end, champ = run[-1]["t_out"], j["champion"]
    stopped = None
    if len(ids) < FULL:
        after = min([v["t_in"] for v in _done(j) if v["t_in"] > end] + [end + 60.0])
        marks = [("mort", d["t"]) for d in ctx.deaths.get(champ) or []]
        marks += [("base", r["t"]) for r in j.get("recalls") or []]
        marks += [("lane", p["t_in"]) for p in j.get("lanes") or []]
        marks += [("combat", k["t"]) for k in ctx.facts.get("kills") or []
                  if champ == k.get("killer") or champ in (k.get("assisters") or [])]
        marks = sorted((t, name) for name, t in marks if run[0]["t_in"] <= t <= after)
        if marks:
            stopped = marks[0][1]
        elif (_seen(ctx, champ, end, min(ctx.length, end + 30)) or 0) < ME_SEEN:
            stopped = "capture"
    done = {v["camp"] for v in _done(j) if v["t_out"] <= CLEAR_LIMIT}
    return {"t0": run[0]["t_in"], "t1": list(ends.values())[-1], "camps": ids, "count": len(ids), "done4": len(done) == FULL,
            "gap_max": round(max([b["t_in"] - a["t_out"] for a, b in zip(run, run[1:])] or [0.0])),
            "camp_time": round(sum(v["t_out"] - v["t_in"] for v in run) / len(run), 1),
            "ends": list(ends.values()), "stopped_by": stopped}


def _clear(ctx: Ctx, j: dict, e: dict | None) -> dict:
    mine, theirs = clear_run(ctx, j), clear_run(ctx, e) if e else None
    out = {"me": mine, "rival": theirs, "gap": None, "at": None, "why": None}
    limit = min(ctx.length, CLEAR_LIMIT)
    if (_seen(ctx, j["champion"], 60, limit) or 0) < ME_SEEN or mine is None:
        out["why"] = "trop_peu_vu"
    elif theirs is None or (_seen(ctx, e["champion"], 60, limit) or 0) < ME_SEEN:
        out["why"] = "rival_non_vu"
    elif "capture" in (mine["stopped_by"], theirs["stopped_by"]):
        out["why"] = "coupe"
    elif abs(mine["count"] - theirs["count"]) > 1 or min(mine["count"], theirs["count"]) < 3:
        out["why"] = "camps_differents"
    else:                                          # au même camp : le cinquième contre le cinquième si l'un en saute un
        at = min(len(mine["ends"]), len(theirs["ends"]))
        out["gap"], out["at"] = round(mine["ends"][at - 1] - theirs["ends"][at - 1]), at
    for run in (mine, theirs):
        if run:
            run.pop("ends")
    return out


def standing(team: str, visits: list[dict], length: float) -> dict[str, list[tuple[float, float]]]:
    """Pour chaque camp de cette équipe, les périodes où il est là. `visits` : les camps faits par les deux junglers."""
    out = {}
    for c in geo.load_camps():
        if c["team"] != team or c["kind"] not in ("camp", "buff"):
            continue
        up, since = [], float(c["spawn"])
        for t in sorted(v["t_out"] for v in visits if v["camp"] == c["id"] and v["clear"]):
            if t > since:
                up.append((since, t))
            since = t + c["respawn"]
        if since < length:
            up.append((since, length))
        out[c["id"]] = up
    return out


def up_at(up: dict[str, list[tuple[float, float]]], t: float) -> list[str]:
    return [cid for cid, spans in up.items() if any(a <= t < b for a, b in spans)]


def _share_up(ctx: Ctx, champ: str, up: dict, t0: float, t1: float) -> float | None:
    """Part du temps où tes camps attendent, moyenne des six, sans compter quand tu attends de réapparaître."""
    alive = [k for k in range(int(t0), int(t1)) if ctx.death_covering(champ, k) is None]
    if len(alive) < 60:
        return None
    return round(sum(len(up_at(up, k)) for k in alive) / (FULL * len(alive)), 2)


def _minute(ctx: Ctx, key: str, champ: str | None, t: float, age: float = 35.0) -> int | None:
    v = ctx._series(ctx.minutes, key, champ, t, age) if champ else None
    return None if v is None else int(v)


def _camps(ctx: Ctx, j: dict, e: dict | None, up: dict, clear: dict, seen: dict, pace: str) -> dict:
    me, rival = j["champion"], e["champion"] if e else None
    end = min(ctx.length, EARLY_END)
    visible = {"me": (seen["me"] or 0) >= ME_SEEN, "rival": (seen["rival"] or 0) >= ME_SEEN}
    why = "trop_court" if ctx.length < SHORT else "rythme" if pace != "normal" else None if visible["me"] else "trop_peu_vu"
    share, done = {"me": None, "rival": None}, {"me": None, "rival": None}
    for who, side, run in (("me", j, clear["me"]), ("rival", e, clear["rival"])):
        if side is None or not visible[who]:
            continue
        done[who] = sum(1 for v in side["visits"] if v["clear"] and v["kind"] in ("camp", "buff") and v["t_in"] < end)
        if why is None:
            team = ctx.team_of[side["champion"]]
            share[who] = _share_up(ctx, side["champion"], up[team], min(CLEAR_LAST, run["t1"] if run else CLEAR_LIMIT), end)
    waits, t0 = [], clear["me"]["t1"] if clear["me"] else CLEAR_LIMIT
    if why is None:
        for cid, spans in up[ctx.team_of[me]].items():
            camp = geo.camp_by_id(cid)
            for a, b in spans:
                a, b = max(a, t0), min(b, end)
                if b - a >= WAITS:
                    waits.append({"camp": cid, "name": camp["nom"], "side": camp["side"], "t0": round(a), "t1": round(b)})
    return {"standing": share, "done": done, "waits": sorted(waits, key=lambda w: w["t0"]), "why": why,
            "cs10": {"me": _minute(ctx, "jungle_cs", me, 600), "rival": _minute(ctx, "jungle_cs", rival, 600)},
            "cs14": {"me": _minute(ctx, "jungle_cs", me, 840), "rival": _minute(ctx, "jungle_cs", rival, 840)}}


def _idle(ctx: Ctx, j: dict, up: dict, t0: float) -> list[dict]:
    """Les passages sans rien : ni camp, ni lane, ni base, ni combat, ni objectif, ni adversaire à côté."""
    champ, team = j["champion"], ctx.team_of[j["champion"]]
    busy = [(v["t_in"], v["t_out"]) for v in j.get("visits") or [] if not v["empty"]]
    busy += [(p["t_in"], p["t_out"]) for p in j.get("lanes") or []]
    busy += [(o["t"] - 45, o["t"] + 10) for o in ctx.facts.get("objectives") or []]
    busy += [(b["t"] - 30, b["t"] + 10) for b in ctx.facts.get("buildings") or []]
    fights = [(d["t"], d["x"], d["y"]) for ds in ctx.deaths.values() for d in ds if d.get("x") is not None]
    foes = [c for c, tm in ctx.team_of.items() if tm != team]
    free = []
    for k in range(int(t0), int(ctx.length)):
        p = ctx.raw(champ, k)
        free.append(p is not None and geo.in_base(p) is None and ctx.death_covering(champ, k) is None
                    and not any(a <= k <= b for a, b in busy)
                    and not any(abs(k - t) <= 15 and geo.dist(p, (x, y)) <= 3500 for t, x, y in fights)
                    and not any(q is not None and geo.dist(p, q) <= IDLE_ENEMY for q in (ctx.raw(c, k) for c in foes)))
    out, start = [], None
    for i, ok in enumerate(free + [False]):
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            a, b = int(t0) + start, int(t0) + i
            if b - a >= IDLE:
                p = ctx.raw(champ, (a + b) // 2)
                out.append({"t0": a, "t1": b, "zone": geo.zone(p), "up": up_at(up, a)})
            start = None
    return out


def _backs(ctx: Ctx, j: dict, up: dict) -> list[dict]:
    out = []
    for r in j.get("recalls") or []:
        t = float(r["t"])
        end = t + BACK_AFTER
        out.append({"t": t, "gold": pocket(ctx, j["champion"], t - BACK_BEFORE, fresh=False), "up": up_at(up, t),
                    "missed": sum(1 for spans in up.values() for a, _b in spans if t - BACK_BEFORE <= a <= end)})
    return out


def pocket(ctx: Ctx, champ: str, t: float, fresh: bool = True, backs: list[dict] | None = None) -> int | None:
    """L'or en poche au dernier relevé avant t. Un retour en base entre-temps : on ne sait plus."""
    v = _minute(ctx, "gold_now", champ, t, GOLD_AGE)
    if v is None or not fresh:
        return v
    last = max([m for m in ctx.minutes["t"] if m <= t + 0.5] or [0.0])
    team = ctx.team_of[champ]
    if any(last < b["t"] <= t for b in backs or []) or any(
            geo.in_base(p) == team for p in (ctx.raw(champ, k) for k in range(int(last), int(t))) if p):
        return None
    return v


# ---------------------------------------------------------------------------
# Les passages en lane, et l'autre jungler
# ---------------------------------------------------------------------------

def passages(ctx: Ctx, lanes: list[dict], champ: str, roles: dict | None = None) -> list[dict]:
    """Toutes les venues d'un jungler face à un adversaire : sur la lane, ou dans une élimination juste à côté
    (rivière et jungle proches) avec quelqu'un de cette lane. Une seule liste pour toutes les pages."""
    out = [{"t0": float(v["t_in"]), "t1": float(v["t_out"]), "lane": v["lane"], "enemies": list(v["enemies"]), "seen": v}
           for v in lanes or [] if v["gank"]]
    roles = roles or {}
    rows = sorted((dict(d, victim=c) for c, ds in ctx.deaths.items() for d in ds if d.get("x") is not None),
                  key=lambda d: d["t"])
    for d in rows:
        there = {d["victim"], d.get("killer")} | set(d.get("assisters") or [])
        p = (float(d["x"]), float(d["y"]))
        if champ not in there or geo.in_base(p):
            continue
        lane = min(geo.LANES, key=lambda k: geo.dist_to_lane(p, k))
        laners = {c for c, r in roles.items() if _ROLE_LANE.get(r or "") == lane}
        if geo.dist_to_lane(p, lane) > duo.RIVER_AREA or (laners and not there & laners):
            continue
        near = [v for v in out if v["lane"] == lane and v["t0"] - VISIT_GAP <= d["t"] <= v["t1"] + VISIT_GAP]
        foes = [c for c in there if c in ctx.team_of and ctx.team_of[c] != ctx.team_of[champ]]
        if near:
            if near[-1]["seen"] is None:
                near[-1]["t1"] = max(near[-1]["t1"], float(d["t"]))
            near[-1]["enemies"] += [c for c in foes if c not in near[-1]["enemies"]]
        elif d["victim"] != champ or any(          # tomber seul à côté d'une lane n'est pas y venir
                ctx.team_of.get(c) == ctx.team_of[champ] and q and geo.dist(q, p) <= WITH
                for c in laners for q in [ctx.pos(c, d["t"], back=8)]):
            out.append({"t0": float(d["t"]), "t1": float(d["t"]), "lane": lane, "enemies": foes, "seen": None})
    return sorted(out, key=lambda v: v["t0"])


def _result(ctx: Ctx, champ: str, v: dict) -> str:
    a, b = v["t0"] - 2, v["t1"] + RESULT
    kills = ctx.facts.get("kills")
    died = any(a <= d["t"] <= b for d in ctx.deaths.get(champ) or [])
    if kills is None:                              # morts déduites de la minimap : on sait qu'il y en a une, pas à qui elle revient
        won = "assistance" if v["seen"] and v["seen"]["kills"] else None
    else:
        won = None
        for k in kills:
            if a <= k["t"] <= b and ctx.team_of.get(k["victim"]) == other(ctx.team_of[champ]):
                if k.get("killer") == champ:
                    won = "elimination"
                elif champ in (k.get("assisters") or []) and won is None:
                    won = "assistance"
    return "echange" if won and died else won or ("mort" if died else "sans")


def _behind(ctx: Ctx, champ: str, rival: str | None) -> list[dict]:
    """Un allié tombe et l'autre jungler y est : où étais-tu juste avant ?"""
    out: list[dict] = []
    team = ctx.team_of[champ]
    for k in sorted(ctx.facts.get("kills") or [], key=lambda k: k["t"]):
        t, ally = float(k["t"]), k["victim"]
        role = "tueur" if k.get("killer") == rival else "assistant" if rival in (k.get("assisters") or []) else None
        if rival is None or role is None or t >= EARLY_END or ally == champ or ctx.team_of.get(ally) != team:
            continue
        p = (float(k["x"]), float(k["y"])) if k.get("x") is not None else ctx.pos(ally, t)
        if p is None:
            continue
        left = next((s for s in range(0, BEHIND_WINDOW + 1)
                     for q in (ctx.raw(champ, int(t) - s),) if q is not None and geo.dist(p, q) <= BEHIND_NEAR), None)
        if ctx.death_covering(champ, t) is not None:
            case = "mort"
        elif left is not None:
            case = "sur_place" if left <= BEHIND_LEFT else "reparti"
        else:
            case = "inconnu" if ctx.pos(champ, t, back=8) is None else "pas_venu"
        lane = min(geo.LANES, key=lambda n: geo.dist_to_lane(p, n))
        out.append({"id": len(out), "t": t, "lane": lane if geo.dist_to_lane(p, lane) <= duo.RIVER_AREA else None,
                    "victim": ally, "case": case, "left": left if case == "reparti" else None, "rival": role, "gank": None})
    return out


def _ganks(ctx: Ctx, j: dict, rival: str | None, up: dict, roles: dict, behind: list[dict]) -> list[dict]:
    out = []
    for v in passages(ctx, j.get("lanes") or [], j["champion"], roles):
        row = {"id": len(out), "t0": v["t0"], "t1": v["t1"], "lane": v["lane"], "result": _result(ctx, j["champion"], v),
               "up": up_at(up, v["t0"]), "enemies": v["enemies"], "rival_in": None, "rival_after": None, "back": None}
        here = ctx.pos(j["champion"], v["t1"], back=8)
        if rival and here:
            for back in range(0, 31):
                q = ctx.raw(rival, int(v["t0"]) - back)
                if q is not None and not _inferred(ctx, rival, int(v["t0"]) - back):
                    row["rival_in"] = {"zone": geo.zone(q), "d": round(geo.dist(q, here)), "seen": back}
                    break
            for t in range(int(v["t1"]) + 1, int(v["t1"]) + BEHIND_WINDOW + 1):
                q = ctx.raw(rival, t)
                if q is not None and not _inferred(ctx, rival, t) and geo.dist(q, here) <= BEHIND_NEAR:
                    row["rival_after"] = {"t": t, "d": round(geo.dist(q, here))}
                    break
        for b in behind:
            if b["gank"] is None and b["case"] == "reparti" and b["lane"] == v["lane"] and 0 <= b["t"] - v["t1"] <= BEHIND_WINDOW + 5:
                row["back"], b["gank"] = b["id"], row["id"]
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# Les objectifs
# ---------------------------------------------------------------------------

def _pit(o: dict) -> tuple[float, float] | None:
    if o.get("x") is not None and o.get("y") is not None:
        return float(o["x"]), float(o["y"])
    camp = geo.camp_by_id({"Dragon": "dragon", "Baron": "baron", "Herald": "baron", "Horde": "baron"}.get(o["type"], ""))
    return (float(camp["x"]), float(camp["y"])) if camp else None


def _known(ctx: Ctx, champ: str, t: float, pit: tuple[float, float]) -> int | None:
    if t < 0 or ctx.death_covering(champ, t) is not None or _inferred(ctx, champ, t):
        return None
    p = ctx.pos(champ, t, back=6)
    return None if p is None else round(geo.dist(p, pit))


def _state(ctx: Ctx, champ: str | None, o: dict, pit: tuple[float, float]) -> dict:
    out = {"state": "inconnu", "died": None, "until": None, "d60": None, "d30": None, "d0": None}
    if champ is None:
        return out
    t = o["t"]
    out.update(d60=_known(ctx, champ, t - 60, pit), d30=_known(ctx, champ, t - BEFORE, pit), d0=_known(ctx, champ, t, pit))
    took = any(champ == r.get("killer") or champ in (r.get("assisters") or []) for r in o["rows"])
    down = ctx.death_covering(champ, t)
    if down is not None and not took:
        out.update(state="mort", died=round(down["t"]), until=round(ctx.dead_until(champ, down)))
    elif out["d30"] is not None and out["d30"] <= PLACE:
        out["state"] = "place"
    elif took or (out["d0"] is not None and out["d0"] <= PLACE):
        out["state"] = "retard" if out["d30"] is not None or ctx.death_covering(champ, t - BEFORE) else "place"
    elif out["d30"] is not None and out["d0"] is not None:
        out["state"] = "loin"
    return out


def _objectives(ctx: Ctx, champ: str, rival: str | None) -> list[dict]:
    team, groups = ctx.team_of[champ], []
    for o in sorted(ctx.facts.get("objectives") or [], key=lambda o: o["t"]):
        if o.get("team") not in ("blue", "red") or _pit(o) is None:
            continue
        last = groups[-1] if groups else None
        if last and o["type"] == last["type"] == "Horde" and o["t"] - last["rows"][-1]["t"] < HORDE_GAP:
            last["rows"].append(o)
        else:
            groups.append({"type": o["type"], "rows": [o]})
    out = []
    for g in groups:
        rows = g["rows"]
        ours = sum(1 for o in rows if o["team"] == team)
        g["t"] = float(rows[0]["t"])
        pit, at = _pit(rows[0]), g["t"] - BEFORE
        alive = {tm: sum(1 for c, x in ctx.team_of.items() if x == tm and ctx.death_covering(c, at) is None)
                 for tm in ("blue", "red")}
        out.append({"t": g["t"], "type": g["type"], "label": objective_label(rows[0]) if len(rows) == 1 else "Larves du Néant",
                    "ours": ours * 2 > len(rows), "shared": ours * 2 == len(rows),       # une larve chacun : à personne
                    "count": len(rows), "taken": ours, "x": pit[0], "y": pit[1],
                    "me": _state(ctx, champ, g, pit), "rival": {"state": _state(ctx, rival, g, pit)["state"]},
                    "alive": {"us": alive[team], "them": alive[other(team)]}})
    return out


# ---------------------------------------------------------------------------

def build(ctx: Ctx, jungle_teams: dict, line: dict | None) -> dict:
    """Une fiche par équipe, vue de son jungler. `line` : la section `lineup` (rôles, morts relues avec les positions)."""
    rows = (line or {}).get("players") or {}
    roles = {c: r.get("role") for c, r in rows.items()}
    final = ctx.facts.get("final") or {}
    pace, end = rhythm(ctx), min(ctx.length, EARLY_END)
    visits = [v for j in jungle_teams.values() for v in j.get("visits") or []]
    up = {team: standing(team, visits, ctx.length) for team in ("blue", "red")}
    teams = {}
    for team, j in jungle_teams.items():
        e = jungle_teams.get(other(team))
        me, rival = j["champion"], e["champion"] if e else None
        seen = {"me": _seen(ctx, me, 60, end), "rival": _seen(ctx, rival, 60, end)}
        clear = _clear(ctx, j, e)
        backs, behind = _backs(ctx, j, up[team]), _behind(ctx, me, rival)
        teams[team] = {
            "who": me, "rival": rival, "seen": seen, "clear": clear,
            "camps": _camps(ctx, j, e, up, clear, seen, pace),
            "idle": _idle(ctx, j, up[team], clear["me"]["t1"] if clear["me"] else CLEAR_LIMIT),
            "backs": backs, "ganks": _ganks(ctx, j, rival, up[team], roles, behind), "behind": behind,
            "objectives": _objectives(ctx, me, rival),
            "deaths": [{"t": d["t"], "gold": pocket(ctx, me, d["t"], backs=backs), "alone": d["alone"], "tower": d["tower"],
                        "first": d["first"]} for d in (rows.get(me) or {}).get("deaths_list") or []],
            "wards": {"control": {"me": (final.get(me) or {}).get("control_wards"),
                                  "rival": (final.get(rival) or {}).get("control_wards")},
                      "placed": {"me": (final.get(me) or {}).get("wards_placed"),
                                 "rival": (final.get(rival) or {}).get("wards_placed")}},
        }
    return {"v": VERSION, "end": end, "rhythm": pace, "teams": teams}
