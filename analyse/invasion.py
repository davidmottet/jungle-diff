"""Quand l'autre jungler meurt : ses camps sont-ils à ta portée, et y vas-tu ?

Sa mort laisse sa jungle sans personne jusqu'à son retour. On regarde où tu es, quels camps à lui sont sans doute debout, et si
tu as le temps d'en faire un avant qu'il revienne dessus. Ne pas y aller n'est compté que si rien ne l'explique : ni ta mort, ni
la distance, ni le nombre, ni une autre prise, ni un retour en base. Ta vie et tes sorts ne se lisent pas sur la minimap : une
occasion laissée est un passage à revoir, pas une faute.
"""
from __future__ import annotations

from . import geo
from .mesures import RIVAL_SEEN, up_at, standing
from .story import Ctx, _eta, building_label, other

VERSION = 1
LATE = 1500.0                # après 25:00, sa mort sert d'abord à prendre un objectif ou une tourelle : on ne compte plus
CAMP = 12.0                  # le temps de faire un camp
MARGIN = 5.0                 # et de repartir
DIES = 10.0                  # tu meurs dans les 10 s qui suivent : le combat n'était pas fini
LEAST = 60.0                 # une autre prise compte pendant au moins une minute
NEAR = 2500.0                # une tourelle tombe à cette distance de toi : tu y étais
GUARDED = 2                  # autant d'adversaires près du camp : trop risqué
KINDS = ("camp", "buff")
#: ce que tu fais de sa mort ; seule « laisse » est une occasion laissée
CASES = ("pris", "laisse", "mort", "inferieur", "risque", "loin", "vide", "autre", "base", "tes_camps", "inconnu")
STATES = {"place", "retard"}


def _window(camp: dict, back: float) -> float:
    """L'heure où il peut être de nouveau sur ce camp, à pied depuis sa fontaine."""
    return back + _eta(geo.dist(geo.FOUNTAIN[camp["team"]], (camp["x"], camp["y"])))


def _else(ctx: Ctx, m: dict, me: str, t: float, until: float) -> str | None:
    """Ce que tu prends d'autre pendant ce temps : un objectif, une tourelle, une élimination."""
    for o in m["objectives"]:
        if t < o["t"] <= until and o["me"]["state"] in STATES:
            return "tu es sur l'objectif : " + o["label"]
    for b in ctx.facts.get("buildings") or []:
        here = ctx.pos(me, b["t"], back=8) if t < b["t"] <= until and b.get("team") == other(ctx.team_of[me]) else None
        if here and b.get("x") is not None and geo.dist(here, (float(b["x"]), float(b["y"]))) <= NEAR:
            return "vous prenez une construction : " + building_label(b)
    for k in ctx.facts.get("kills") or []:
        if t + 1 < k["t"] <= until and ctx.team_of.get(k["victim"]) == other(ctx.team_of[me]) and (
                k.get("killer") == me or me in (k.get("assisters") or [])):
            return "une autre élimination"
    return None


def _one(ctx: Ctx, m: dict, j: dict, d: dict, up: dict | None) -> dict:
    me, rival, t = m["who"], m["rival"], float(d["t"])
    team = ctx.team_of[me]
    theirs = [c for c in geo.load_camps() if c["team"] == other(team) and c["kind"] in KINDS]
    back = ctx.dead_until(rival, d)
    there = {c["id"]: _window(c, back) for c in theirs}
    until = max(back, t + LEAST)
    taken = list(dict.fromkeys(v["camp"] for v in j.get("visits") or []
                               if v["clear"] and v["camp"] in there and v["t_out"] > t and v["t_in"] <= there[v["camp"]]))
    alive = {tm: sum(1 for c, x in ctx.team_of.items() if x == tm and ctx.death_covering(c, t + 1) is None) for tm in ("blue", "red")}
    mine = next((k for k in ctx.facts.get("kills") or [] if k["victim"] == rival and abs(k["t"] - t) <= 1), {})
    row = {"t": round(t), "back": round(back), "mine": mine.get("killer") == me or me in (mine.get("assisters") or []),
           "up": [], "near": [], "taken": taken, "did": None, "alive": {"us": alive[team], "them": alive[other(team)]}}
    here = ctx.pos(me, t, back=8)
    guarded = False
    if up is not None:
        row["up"] = up_at(up, t)
        if here is not None:
            reach = []
            for c in theirs:
                p = (c["x"], c["y"])
                at = t + _eta(geo.dist(here, p))
                if at + CAMP + MARGIN <= there[c["id"]] and c["id"] in up_at(up, at):
                    if len(ctx.around(p, t, NEAR)[other(team)]) >= GUARDED:
                        guarded = True
                    else:
                        reach.append((at, c["id"]))
            row["near"] = [c for _at, c in sorted(reach)]
    camps = [v for v in j.get("visits") or [] if v["clear"] and v["kind"] in KINDS and not v["enemy"] and t < v["t_out"] and v["t_in"] <= back]
    row["did"] = did = None if taken else _else(ctx, m, me, t, until)
    if taken:
        case = "pris"
    elif ctx.death_covering(me, t + 1) is not None or any(t < x["t"] <= t + DIES for x in ctx.deaths.get(me) or []):
        case = "mort"
    elif did:
        case = "autre"
    elif here is None or up is None:
        case = "inconnu"
    elif alive[team] < alive[other(team)]:
        case = "inferieur"
    elif not row["near"]:
        case = "risque" if guarded else "loin" if row["up"] else "vide"
    elif any(p is not None and geo.in_base(p) == team for p in (ctx.raw(me, k) for k in range(int(t), int(until) + 1))):
        case = "base"
    else:
        case = "tes_camps" if camps else "laisse"
    return dict(row, case=case)


def _team(ctx: Ctx, m: dict, j: dict, visits: list[dict], rhythm: str) -> dict:
    out = {"who": m["who"], "rival": m["rival"], "why": None, "list": [], "taken": 0, "left": 0}
    if not m["rival"] or ctx.facts.get("kills") is None:
        return dict(out, why="sans_evenements")
    # Ses camps ne se devinent que si on l'a vu les faire, et si leur retour suit l'horloge normale.
    out["why"] = "rythme" if rhythm != "normal" else "rival_non_vu" if (m["seen"]["rival"] or 0) < RIVAL_SEEN else None
    up = standing(other(ctx.team_of[m["who"]]), visits, ctx.length) if out["why"] is None else None
    for d in ctx.deaths.get(m["rival"]) or []:
        if d["t"] < min(LATE, ctx.length - LEAST):
            out["list"].append(dict(_one(ctx, m, j, d, up), id=len(out["list"])))
    out["taken"] = sum(1 for r in out["list"] if r["case"] == "pris")
    out["left"] = sum(1 for r in out["list"] if r["case"] == "laisse")
    return out


def build(ctx: Ctx, measures: dict, jungle_teams: dict) -> dict:
    """`measures` : ce que rend `mesures.build`. Une fiche par équipe, vue de son jungler."""
    visits = [v for j in jungle_teams.values() for v in j.get("visits") or []]
    return {"v": VERSION, "teams": {team: _team(ctx, m, jungle_teams[team], visits, measures["rhythm"])
                                    for team, m in measures["teams"].items()}}
