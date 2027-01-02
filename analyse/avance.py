"""L'avance : quand tu la prends, ce que tu en fais dans les minutes qui suivent, et ce qui la fait fondre.

Un avantage est un fait daté (premier tour plus rapide, élimination, doublé, objectif, farm). On regarde ensuite trois
minutes : l'or face à l'autre jungler dit s'il est creusé, gardé ou rendu, et les faits disent avec quoi. Une avance d'or
bouge aussi toute seule d'une minute à l'autre : un verdict sans fait à côté ne prouve rien, et `cause` reste alors vide.

Le même suivi sert à tous les rôles. En lane, le farm est celui des sbires, et il n'y a ni tour de jungle ni camps qui attendent.
"""
from __future__ import annotations

from . import geo
from .jungle import _pl
from .mesures import GOLD_AGE, standing, up_at
from .story import Ctx, building_label, other

VERSION = 1
MERGE = 45.0                 # deux actions à moins de 45 s : le même avantage
FOLLOW_UP = 180.0            # ce que tu en fais : les trois minutes qui suivent
MOVE = 400                   # po : une élimination et un peu plus
SLIP = 200                   # po : de quoi passer de devant à derrière sans que ce soit du bruit
AHEAD, AHEAD_EARLY, EARLY = 500, 300, 480.0      # devant à partir de 500 po, 300 avant 8:00
TEAM_AHEAD = 1000            # po, toute l'équipe
CLEAR_AHEAD = 15             # premier tour fini au moins 15 s avant l'autre jungler
DEAD_GOLD = 1000             # mourir avec cet or en poche : l'avantage n'est pas dépensé
TAKE = 90.0                  # après un doublé, le temps de prendre quelque chose
TAKE_FROM = 300.0            # avant le premier dragon, il n'y a pas grand-chose à prendre : aucun reproche
COSTLY = (15.0, 10.0)        # ta mort de 15 s avant à 10 s après l'action : elle coûte cher
CAMPS_LESS = 0.75            # farm par minute sous les trois quarts de celui de l'autre jungler
CAMPS_GAP = 12               # …et au moins 12 monstres d'écart (environ trois camps)
CAMPS_UP = 3                 # camps qui attendent encore à la fin des trois minutes
KINDS = ("clear", "kill", "double", "objectif", "farm")
#: « camps » : le farm ne suit pas (les camps en jungle, les sbires en lane) ; « ganks_sans » : des passages sur une lane pour rien
CAUSES = ("mort_or", "mort", "rien_pris", "ganks_sans", "camps", "creux", "objectif_contre", "equipe")

_LANE_AT = {"top": "en haut", "mid": "au milieu", "bot": "en bas"}
_LABEL = {"clear": "premier tour plus rapide", "farm": "plus de camps que l'autre jungler"}
_COUNT = "jungle_cs"         # le farm d'un jungler ; `m["count"]` le remplace pour une lane


def _kills(ctx: Ctx, champ: str) -> list[dict]:
    """Les éliminations où ce champion compte, avec le lieu."""
    out = []
    for k in ctx.facts.get("kills") or []:
        if ctx.team_of.get(k["victim"]) == other(ctx.team_of[champ]) and (
                k.get("killer") == champ or champ in (k.get("assisters") or [])):
            p = (float(k["x"]), float(k["y"])) if k.get("x") is not None else ctx.pos(k["victim"], k["t"])
            out.append({"t": float(k["t"]), "p": p, "mine": k.get("killer") == champ, "victim": k["victim"]})
    return sorted(out, key=lambda k: k["t"])


def _where(p: tuple[float, float] | None) -> str | None:
    if p is None:
        return None
    lane = min(geo.LANES, key=lambda k: geo.dist_to_lane(p, k))
    return lane if geo.dist_to_lane(p, lane) <= 1800 else geo.zone(p)


def _reading(ctx: Ctx, t: float) -> int | None:
    """Le premier relevé d'or à partir de t."""
    ts = (ctx.minutes or {}).get("t") or []
    return next((i for i, x in enumerate(ts) if x >= t - 0.5), None)


def _lead(ctx: Ctx, me: str, rival: str | None) -> list[int] | None:
    gold = (ctx.minutes or {}).get("gold") or {}
    if not rival or me not in gold or rival not in gold or len(ctx.minutes["t"]) < 4:
        return None
    return [int(a - b) for a, b in zip(gold[me], gold[rival])]


def _groups(ctx: Ctx, m: dict, lead: list[int] | None) -> list[dict]:
    """Les avantages, dans l'ordre : les actions proches n'en font qu'un."""
    me = m["who"]
    kills = _kills(ctx, me)
    marks = [("kill", k["t"], k["p"], None) for k in kills]
    marks += [("objectif", o["t"], (o["x"], o["y"]), o["label"]) for o in m["objectives"]
              if o["ours"] and o["me"]["state"] in ("place", "retard")]
    marks.sort(key=lambda x: x[1])
    groups: list[dict] = []
    for kind, t, p, label in marks:
        if groups and t - groups[-1]["t1"] <= MERGE:
            g = groups[-1]
            g["t1"] = t
        else:
            g = {"t0": t, "t1": t, "kills": 0, "taken": [], "p": p}
            groups.append(g)
        if kind == "kill":
            g["kills"] += 1
            g["p"] = p or g["p"]
        else:
            g["taken"].append(label)
    for g in groups:
        g["from"] = "double" if g["kills"] >= 2 else "kill" if g["kills"] else "objectif"
        where = _where(g["p"])
        at = " " + _LANE_AT[where] if where in _LANE_AT else ""
        names = {1: "élimination", 2: "doublé", 3: "triplé"}
        parts = [names.get(g["kills"], "%d éliminations" % g["kills"]) + at] if g["kills"] else []
        parts += list(dict.fromkeys(x[0].lower() + x[1:] for x in g["taken"]))
        g.update(where=where, label=" et ".join(parts[:2]) if len(parts) < 3 else ", ".join(parts[:-1]) + " et " + parts[-1])
    gap, run = m["clear"]["gap"], m["clear"]["me"]
    if gap is not None and gap <= -CLEAR_AHEAD and run:
        groups.insert(0, {"from": "clear", "t0": run["t0"], "t1": run["t1"], "kills": 0, "taken": [], "p": None, "where": None,
                          "label": _LABEL["clear"]})
        groups.sort(key=lambda g: g["t1"])
    if lead:
        ts, i = ctx.minutes["t"], 0
        while i + 3 < len(ts):
            a, b = ts[i], ts[i + 3]
            if a >= 180 and lead[i + 3] - lead[i] >= MOVE and not any(
                    a < g["t1"] + FOLLOW_UP and g["t0"] <= b for g in groups):
                groups.append({"from": "farm", "t0": a, "t1": b, "kills": 0, "taken": [], "p": None, "where": None,
                               "label": m.get("farm_label") or _LABEL["farm"]})
                i += 3
            else:
                i += 1
        groups.sort(key=lambda g: g["t1"])
    return groups


def _down(ctx: Ctx, team: str, t: float) -> int:
    return sum(1 for c, tm in ctx.team_of.items() if tm == team and ctx.death_covering(c, t) is not None)


def _farm(ctx: Ctx, champ: str | None, t0: float, t1: float, count: str = _COUNT) -> int | None:
    """Monstres de jungle (ou sbires) pris entre deux instants, au relevé près."""
    if not champ:
        return None
    a = ctx._series(ctx.minutes, count, champ, t0, GOLD_AGE)
    b = ctx._series(ctx.minutes, count, champ, t1, GOLD_AGE)
    return None if a is None or b is None else int(b - a)


def _facts(ctx: Ctx, m: dict, j: dict, up: dict, t0: float, t1: float) -> dict:
    """Ce qui se passe entre deux instants : ce que tu encaisses, ce que tu laisses."""
    me, rival, team = m["who"], m["rival"], ctx.team_of[m["who"]]
    inside = lambda t: t0 < t <= t1                                                          # noqa: E731
    camps = [v for v in j.get("visits") or [] if v["clear"] and v["kind"] in ("camp", "buff") and inside(v["t_out"])]
    took, left = [], []
    if camps:
        took.append({"t": round(camps[0]["t_in"]), "kind": "camp", "text": _pl(len(camps), "camp", "camps")})
    for o in m["objectives"]:
        if inside(o["t"]):
            far = "" if o["ours"] or o["me"]["state"] in ("place", "inconnu") else \
                ", tu attendais de réapparaître" if o["me"]["state"] == "mort" else ", tu étais loin"
            (took if o["ours"] else left).append(
                {"t": round(o["t"]), "kind": "objective", "text": o["label"] + ("" if o["ours"] else " pour l'autre équipe" + far)})
    for b in ctx.facts.get("buildings") or []:
        if inside(b["t"]) and b.get("kind") in ("tower", "inhibitor") and b.get("team") in ("blue", "red"):
            mine = b["team"] != team
            (took if mine else left).append({"t": round(b["t"]), "kind": "tower",
                                             "text": building_label(b) + ("" if mine else " perdue" if b["kind"] == "tower" else " perdu")})
    paid = [k for k in _kills(ctx, me) if t0 + MERGE < k["t"] <= t1]
    if paid:
        took.append({"t": round(paid[0]["t"]), "kind": "kill", "text": _pl(len(paid), "élimination de plus", "éliminations de plus")})
    for b in m["backs"]:
        if inside(b["t"]):
            took.append({"t": round(b["t"]), "kind": "back", "text": "retour en base" + (
                ", environ %s po en poche" % "{:,}".format(b["gold"]).replace(",", "\u202f") if b["gold"] else "")})
    deaths = [d for d in m["deaths"] if t0 + COSTLY[1] < d["t"] <= t1]
    for d in deaths:
        left.append({"t": round(d["t"]), "kind": "death", "text": "tu meurs" + (
            " avec environ %s po en poche" % "{:,}".format(d["gold"]).replace(",", "\u202f")
            if (d["gold"] or 0) >= DEAD_GOLD else "")})           # moins que ça : l'or était dépensé, on n'en parle pas
    dry = [g for g in m["ganks"] or [] if inside(g["t0"]) and g["result"] == "sans" and not g.get("objective")]
    for g in dry:
        left.append({"t": round(g["t0"]), "kind": "gank", "text": "passage %s sans élimination" % _LANE_AT.get(g["lane"], "hors de ta lane")})
    idle = [i for i in m["idle"] if t0 <= i["t0"] < t1]
    for i in idle:
        left.append({"t": i["t0"], "kind": "idle", "text": "%d s sans camp ni combat" % (i["t1"] - i["t0"])})
    waiting = up_at(up, t1 - 1)
    if len(waiting) >= CAMPS_UP and ctx.death_covering(me, t1 - 1) is None:
        left.append({"t": round(t1), "kind": "camps", "text": "%d de tes camps attendent" % len(waiting)})
    for k in ctx.facts.get("kills") or []:
        if rival and inside(k["t"]) and ctx.team_of.get(k["victim"]) == team and k["victim"] != me and (
                k.get("killer") == rival or rival in (k.get("assisters") or [])):
            left.append({"t": round(k["t"]), "kind": "rival", "text": "%s participe à une élimination" % ctx.label[rival]})
    return {"took": sorted(took, key=lambda r: r["t"]), "left": sorted(left, key=lambda r: r["t"]), "camps": camps, "paid": paid,
            "deaths": deaths, "dry": dry, "idle": idle, "waiting": waiting,
            "cs": {"me": _farm(ctx, me, t0, t1, m.get("count", _COUNT)), "rival": _farm(ctx, rival, t0, t1, m.get("count", _COUNT))}}


def _slow_farm(cs: dict) -> bool:
    return cs["me"] is not None and cs["rival"] is not None and cs["me"] < CAMPS_LESS * cs["rival"] and \
        cs["rival"] - cs["me"] >= CAMPS_GAP


def _causes(ctx: Ctx, m: dict, g: dict | None, f: dict, t0: float, t1: float) -> list[str]:
    """Les faits qui vont avec une avance rendue, dans l'ordre où on les dit. Vide : aucun fait ne ressort."""
    team, out = ctx.team_of[m["who"]], []
    if any((d["gold"] or 0) >= DEAD_GOLD for d in f["deaths"]):
        out.append("mort_or")
    if f["deaths"]:
        out.append("mort")
    if g and g["from"] == "double" and _down(ctx, other(team), g["t1"] + 1) >= 2:
        until = g["t1"] + TAKE
        got = [r for r in f["took"] if r["kind"] in ("objective", "tower") and r["t"] <= until]
        theirs = [v for v in f["camps"] if v["enemy"] and v["t_in"] <= until]
        if not got and not theirs and not g["taken"] and TAKE_FROM <= until <= ctx.length:
            out.append("rien_pris")
    if len(f["dry"]) >= 2:
        out.append("ganks_sans")
    if _slow_farm(f["cs"]) or (g and any(r["kind"] == "camps" for r in f["left"])):
        out.append("camps")
    if len(f["idle"]) >= 2:
        out.append("creux")
    if any(not o["ours"] and t0 < o["t"] <= t1 and o["me"]["state"] == "loin" for o in m["objectives"]):
        out.append("objectif_contre")
    a, b = ctx.team_gold_diff(team, t0), ctx.team_gold_diff(team, t1)
    if a is not None and b is not None and b - a <= -TEAM_AHEAD:
        out.append("equipe")
    return out


def _judge(ctx: Ctx, m: dict, j: dict, g: dict, up: dict, lead: list[int] | None) -> dict:
    t1 = min(ctx.length, g["t1"] + FOLLOW_UP)
    f = _facts(ctx, m, j, up, g["t1"], t1)
    costly = any(g["t0"] - COSTLY[0] <= d["t"] <= g["t1"] + COSTLY[1] for d in m["deaths"])
    gold0 = gold1 = delta = None
    if lead:
        i = _reading(ctx, g["t1"])
        if i is not None and i + 3 < len(lead):
            gold0, gold1 = lead[i], lead[i + 3]
            delta = gold1 - gold0
    verdict = "inconnu"
    if delta is not None:
        if delta <= -MOVE or (f["deaths"] and delta < 0) or (gold0 > 0 > gold1 and delta <= -SLIP):
            verdict = "rendu"
        elif delta >= MOVE or (f["paid"] and delta > 0):
            verdict = "creuse"
        else:
            verdict = "garde"
    elif not lead and t1 - g["t1"] >= FOLLOW_UP - 1:
        if f["deaths"] and not f["paid"]:
            verdict = "rendu"
        elif f["paid"] and not f["deaths"]:
            verdict = "creuse"
        elif len(f["camps"]) >= 2 or any(r["kind"] == "back" for r in f["took"]):
            verdict = "garde"
    if costly and verdict == "creuse":
        verdict = "garde"
    causes = _causes(ctx, m, g, f, g["t1"], t1) if verdict == "rendu" else []
    return {"t0": round(g["t0"]), "t1": round(g["t1"]), "from": g["from"], "label": g["label"], "where": g["where"],
            "gold0": gold0, "gold1": gold1, "delta": delta, "until": round(t1), "costly": costly, "verdict": verdict,
            "cause": causes[0] if causes else None, "causes": causes, "took": f["took"], "left": f["left"],
            "camps": {"done": len(f["camps"]), "up": len(f["waiting"])}}


def _phases(ts: list[float], lead: list[int]) -> list[dict]:
    """Devant, à égalité, derrière : un état ne change que s'il tient deux relevés."""
    def state(i: int) -> str:
        edge = AHEAD_EARLY if ts[i] < EARLY else AHEAD
        return "devant" if lead[i] >= edge else "derriere" if lead[i] <= -edge else "egal"
    raw = [state(i) for i in range(len(ts))]
    out = [{"t0": ts[0], "t1": ts[0], "state": raw[0], "move": None, "a": 0}]
    for i in range(1, len(ts)):
        last = out[-1]
        if raw[i] != last["state"] and (i + 1 == len(ts) or raw[i + 1] == raw[i]):
            last["t1"] = ts[i]
            out.append({"t0": ts[i], "t1": ts[i], "state": raw[i], "move": None, "a": i})
        else:
            last["t1"] = ts[i]
    for n, p in enumerate(out):
        end = out[n + 1]["a"] if n + 1 < len(out) else len(lead) - 1
        if p["state"] == "devant":
            p["move"] = "creusee" if lead[end] - lead[p["a"]] >= MOVE else "prise" if n + 1 == len(out) or end - p["a"] < 3 else "gardee"
        elif n and out[n - 1]["state"] == "devant":
            p["move"] = "perdue"
    for p in out:
        p.pop("a")
        p["t0"], p["t1"] = round(p["t0"]), round(p["t1"])
    return out


def _peak(ctx: Ctx, m: dict, lead: list[int]) -> dict | None:
    i = max(range(len(lead)), key=lambda k: lead[k])
    if lead[i] < AHEAD:
        return None
    t = ctx.minutes["t"][i]
    team = round(ctx.team_gold_diff(ctx.team_of[m["who"]], t) or 0)
    state = "devant" if team >= TEAM_AHEAD else "derriere" if team <= -TEAM_AHEAD else "egalite"
    return {"t": round(t), "gold": lead[i], "team_gold": team, "team_state": state, "carry": state != "devant"}


def _descent(ctx: Ctx, m: dict, j: dict, up: dict, lead: list[int], peak: dict) -> dict | None:
    """Du plus haut jusqu'à ce que la moitié soit partie : c'est là qu'une avance fond, même sans une seule mort."""
    ts, me, rival = ctx.minutes["t"], m["who"], m["rival"]
    i = next(k for k, t in enumerate(ts) if round(t) == peak["t"])
    k = next((n for n in range(i + 1, len(ts)) if lead[n] <= peak["gold"] / 2), None)
    if k is None:
        return None
    t0, t1 = ts[i], ts[k]
    f, gold = _facts(ctx, m, j, up, t0, t1), ctx.minutes["gold"]
    minutes = max(1.0, (t1 - t0) / 60)
    inside = [x for x in ctx.facts.get("kills") or [] if t0 < x["t"] <= t1]
    team = ctx.team_of[me]
    rivals = sum(1 for x in inside if ctx.team_of.get(x["victim"]) == team and
                 (x.get("killer") == rival or rival in (x.get("assisters") or [])))
    causes = _causes(ctx, m, None, f, t0, t1)
    if "camps" in causes and len(f["deaths"]) < 2:         # peu de morts et beaucoup moins de monstres : ce sont eux qui manquent
        causes.sort(key=lambda c: c != "camps")
    return {"t0": round(t0), "t1": round(t1), "gold0": lead[i], "gold1": lead[k], "cause": causes[0] if causes else None,
            "causes": causes, "per_min": {"me": round((gold[me][k] - gold[me][i]) / minutes),
                                          "rival": round((gold[rival][k] - gold[rival][i]) / minutes)},
            "kills": {"me": sum(1 for x in _kills(ctx, me) if t0 < x["t"] <= t1), "rival": rivals},
            "deaths": sum(1 for d in m["deaths"] if t0 < d["t"] <= t1), "cs": f["cs"], "camps": len(f["camps"]),
            "took": f["took"], "left": f["left"]}


def _team(ctx: Ctx, m: dict, j: dict, up: dict, moments: list[dict]) -> dict:
    me, rival = m["who"], m["rival"]
    lead = _lead(ctx, me, rival)
    known = ctx.facts.get("kills") is not None
    out = {"source": "minutes" if lead else "events" if known else "none",
           "why": None if lead else "sans_or" if known else "sans_evenements",
           "series": None, "phases": None, "list": [], "peak": None, "descent": None,
           "counts": {"all": 0, "creuse": 0, "garde": 0, "rendu": 0, "inconnu": 0}}
    if lead:
        ts, team = ctx.minutes["t"], ctx.team_of[me]
        cs = ctx.minutes.get(m.get("count", _COUNT)) or {}
        out["series"] = {"t": [round(t) for t in ts], "gold": lead, "team": [round(ctx.team_gold_diff(team, t) or 0) for t in ts],
                         "cs": [int(a - b) for a, b in zip(cs[me], cs[rival])] if me in cs and rival in cs else None}
        out["phases"], out["peak"] = _phases(ts, lead), _peak(ctx, m, lead)
        if out["peak"]:
            out["descent"] = _descent(ctx, m, j, up, lead, out["peak"])
    if not known:
        return out
    for g in _groups(ctx, m, lead):
        row = dict(_judge(ctx, m, j, g, up, lead), id=len(out["list"]))
        row["moment"] = next((x["id"] for x in moments if x["t0"] - 30 <= row["t1"] and row["t0"] <= x["t1"] + 30), None)
        out["list"].append(row)
        out["counts"]["all"] += 1
        out["counts"][row["verdict"]] += 1
    return out


def build(ctx: Ctx, measures: dict, jungle_teams: dict, told: dict | None) -> dict:
    """`measures` : ce que rend `mesures.build` ; `told` : la section des moments clés, si elle existe."""
    visits = [v for j in jungle_teams.values() for v in j.get("visits") or []]
    moments = (told or {}).get("moments") or []
    return {"v": VERSION, "teams": {
        team: _team(ctx, m, jungle_teams[team], standing(team, visits, ctx.length), moments)
        for team, m in measures["teams"].items()}}


def build_lane(ctx: Ctx, teams: dict, told: dict | None, farm_label: str, count: str | None = "cs") -> dict:
    """La même chose pour une lane. `teams` : les fiches de `lane.py`, par équipe. `count` : ce qui se farme, None pour un support."""
    moments = (told or {}).get("moments") or []
    return {"v": VERSION, "teams": {team: _team(ctx, dict(m, count=count or "", farm_label=farm_label), {}, {}, moments) for team, m in teams.items()}}
