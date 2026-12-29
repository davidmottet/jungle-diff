"""Or, farm et objets : où en était le joueur suivi face au jungler adverse, et son équipe face à l'autre.

Selon ce que la capture a pu recueillir, on dispose :
- de l'or de chaque joueur minute par minute (chronologie du client) ;
- du niveau, des sbires et de la valeur des objets toutes les 5 secondes (données du jeu pendant le replay) ;
- des totaux de fin de partie (fichier replay).
Chaque chiffre affiché dit d'où il vient ; ce qui manque n'est pas remplacé par une estimation.
"""
from __future__ import annotations

import bisect

from .geo import fmt_time
from .story import Ctx, _join, _pl, _po, _secs, _signed, other

CHECKPOINTS = [300.0, 600.0, 840.0, 1200.0, 1500.0, 1800.0, 2400.0]
UNSPENT = 1300          # or non dépensé à partir duquel on le signale
UNSPENT_AT_DEATH = 1000
TRIP_GAP = 25.0         # achats à moins de 25 s d'écart : le même passage à la boutique


def _dec(v: float) -> str:
    return ("%.1f" % v).replace(".", ",")


def _at(block: dict | None, key: str, champ: str, t: float, max_age: float):
    if not block or key not in block or champ not in block[key]:
        return None
    ts = block["t"]
    i = bisect.bisect_right(ts, t + 0.5) - 1
    if i < 0 or t - ts[i] > max_age:
        return None
    return block[key][champ][i]


def _snapshot(ctx: Ctx, champ: str, t: float, final: dict | None = None) -> dict:
    """Ce qu'on sait d'un joueur à l'instant t (None pour ce qu'on n'a pas)."""
    m, s = ctx.minutes, ctx.samples
    row = {
        "gold": _at(m, "gold", champ, t, 35), "cs": _at(m, "cs", champ, t, 35),
        "jungle_cs": _at(m, "jungle_cs", champ, t, 35), "level": ctx.level(champ, t),
        "items_value": ctx.items_value(champ, t),
    }
    if row["cs"] is None:
        row["cs"] = _at(s, "cs", champ, t, 12)
    if final:
        for key in ("gold", "cs", "jungle_cs", "level"):
            if final.get(key) is not None:
                row[key] = final[key]
    return row


def _team_series(ctx: Ctx, team: str, block: dict | None, key: str) -> dict | None:
    if not block or key not in block:
        return None
    mine = [c for c, tm in ctx.team_of.items() if tm == team]
    theirs = [c for c, tm in ctx.team_of.items() if tm != team]
    values = []
    for i in range(len(block["t"])):
        a = [block[key][c][i] for c in mine]
        b = [block[key][c][i] for c in theirs]
        if any(v is None for v in a + b):
            values.append(None)
        else:
            values.append(sum(a) - sum(b))
    if sum(v is not None for v in values) < 2:
        return None
    return {"t": [round(t, 1) for t in block["t"]], "v": values}


def _kill_series(ctx: Ctx, team: str) -> dict | None:
    rows = sorted((d["t"], tm) for c, tm in ctx.team_of.items() for d in ctx.deaths.get(c) or [])
    if not rows:
        return None
    ts, vs, v = [0.0], [0], 0
    for t, victim_team in rows:
        v += 1 if victim_team != team else -1
        ts.append(round(t, 1))
        vs.append(v)
    ts.append(round(ctx.length, 1))
    vs.append(v)
    return {"t": ts, "v": vs, "step": True}


def _duel(block: dict | None, key: str, hero: str, rival: str) -> dict | None:
    if not block or key not in block or hero not in block[key] or rival not in block[key]:
        return None
    a, b = block[key][hero], block[key][rival]
    if sum(v is not None for v in a) < 2:
        return None
    return {"t": [round(t, 1) for t in block["t"]], "hero": a, "rival": b}


def _items(ctx: Ctx, champ: str) -> dict:
    purchases = ((ctx.facts.get("purchases") or {}).get(champ)) if ctx.facts.get("purchases") else None
    final = (ctx.facts.get("final") or {}).get(champ) or {}
    out: dict = {"champion": champ, "final": final.get("items_named"), "trips": None, "milestones": {},
                 "approx": False}
    if purchases is None:
        return out
    rows = [p for p in sorted(purchases, key=lambda p: p["t"]) if not p.get("minor")]
    out["approx"] = any(p.get("approx") for p in rows)
    trips: list[dict] = []
    for p in rows:
        if trips and p["t"] - trips[-1]["t1"] <= TRIP_GAP:
            trips[-1]["items"].append({"name": p["name"], "completed": p["completed"] or p["boots_done"]})
            trips[-1]["t1"] = p["t"]
        else:
            trips.append({"t": round(p["t"], 1), "t1": p["t"],
                          "items": [{"name": p["name"], "completed": p["completed"] or p["boots_done"]}]})
    for trip in trips:
        del trip["t1"]
    out["trips"] = trips
    done = [p for p in rows if p["completed"]]
    boots = [p for p in rows if p["boots_done"]]
    if done:
        out["milestones"]["first_item"] = {"t": round(done[0]["t"], 1), "name": done[0]["name"]}
    if len(done) > 1:
        out["milestones"]["second_item"] = {"t": round(done[1]["t"], 1), "name": done[1]["name"]}
    if boots:
        out["milestones"]["boots"] = {"t": round(boots[0]["t"], 1), "name": boots[0]["name"]}
    return out


def _unspent(ctx: Ctx, champ: str) -> list[dict]:
    m = ctx.minutes
    if not m or champ not in m.get("gold_now", {}):
        return []
    out, run = [], None
    for t, v in zip(m["t"], m["gold_now"][champ]):
        if v >= UNSPENT:
            if run is None:
                run = {"t0": t, "t1": t, "max": v, "n": 1}
            else:
                run.update(t1=t, max=max(run["max"], v), n=run["n"] + 1)
        else:
            if run and run["n"] >= 2:
                out.append(run)
            run = None
    if run and run["n"] >= 2:
        out.append(run)
    return out


FINAL_ROWS = [
    ("kda", "Éliminations / morts / assistances"), ("gold", "Or gagné"), ("gold_spent", "Or dépensé"),
    ("cs", "Sbires (lanes et jungle)"), ("jungle_cs", "dont sbires de jungle"),
    ("jungle_cs_enemy", "dont pris dans la jungle d'en face"), ("level", "Niveau"),
    ("damage_champions", "Dégâts aux champions"), ("damage_objectives", "Dégâts aux objectifs"),
    ("damage_taken", "Dégâts subis"), ("vision", "Score de vision"), ("control_wards", "Balises de contrôle achetées"),
    ("wards_placed", "Balises posées"), ("wards_killed", "Balises détruites"), ("time_dead", "Temps passé mort"),
]


def _final_table(final: dict, hero: str, rival: str | None) -> list[dict]:
    fh, fr = final.get(hero) or {}, (final.get(rival) or {}) if rival else {}

    def val(f: dict, key: str):
        if key == "kda":
            if f.get("kills") is None:
                return None
            return "%s / %s / %s" % (f.get("kills"), f.get("deaths"), f.get("assists"))
        if key == "time_dead" and f.get(key) is not None:
            return _secs(f[key])
        return f.get(key)
    rows = []
    for key, label in FINAL_ROWS:
        a, b = val(fh, key), val(fr, key)
        if a is None and b is None:
            continue
        rows.append({"key": key, "label": label, "hero": a, "rival": b})
    return rows


def _tally(ctx: Ctx, team: str) -> dict | None:
    objectives, builds = ctx.facts.get("objectives"), ctx.facts.get("buildings")
    if objectives is None and builds is None:
        return None
    out = {"for": {}, "against": {}}
    for o in objectives or []:
        if o.get("team") in ("blue", "red"):
            side = "for" if o["team"] == team else "against"
            out[side][o["type"]] = out[side].get(o["type"], 0) + 1
    for b in builds or []:
        if b.get("team") in ("blue", "red"):
            side = "for" if b["team"] != team else "against"
            key = "Tourelles" if b["kind"] == "tower" else "Inhibiteurs"
            out[side][key] = out[side].get(key, 0) + 1
    return out


def _notes(ctx: Ctx, team: str, hero: str, rival: str | None, checkpoints: list[dict], items: dict) -> list[dict]:
    notes: list[dict] = []
    final = ctx.facts.get("final") or {}
    fh, fr = final.get(hero) or {}, (final.get(rival) or {}) if rival else {}
    rname = ctx.label[rival] if rival else None
    # Photo à un instant : le dernier point de passage avant 14:00 (ou la fin, si la partie est courte).
    early = [c for c in checkpoints if c["t"] <= 840 and not c.get("end")]
    cp = early[-1] if early else None
    if cp and rival:
        h, r = cp["hero"], cp["rival"]
        parts = []
        if h["gold"] is not None and r["gold"] is not None:
            parts.append("%s po contre %s pour %s (%s)" % (_po(h["gold"]), _po(r["gold"]), rname,
                                                           _signed(h["gold"] - r["gold"])))
        if h["cs"] is not None and r["cs"] is not None:
            parts.append("%d sbires contre %d" % (h["cs"], r["cs"]))
        if h["level"] is not None and r["level"] is not None:
            parts.append("niveau %d contre %d" % (h["level"], r["level"]))
        if h["items_value"] is not None and r["items_value"] is not None:
            parts.append("%s po d'objets contre %s" % (_po(h["items_value"]), _po(r["items_value"])))
        if parts:
            notes.append({"type": "duel", "t": cp["t"], "texte": "À %s : %s." % (cp["label"], ", ".join(parts))})
    # Objets
    mh = items["hero"]["milestones"]
    mr = items["rival"]["milestones"] if items.get("rival") else {}
    for key, label in (("first_item", "Premier objet terminé"), ("second_item", "Deuxième objet terminé"),
                       ("boots", "Bottes améliorées")):
        a, b = mh.get(key), mr.get(key)
        if a and b:
            gap = a["t"] - b["t"]
            who = "%s plus tôt pour toi" % _secs(-gap) if gap < -5 else (
                "%s plus tard pour toi" % _secs(gap) if gap > 5 else "au même moment")
            notes.append({"type": "item", "t": a["t"],
                          "texte": "%s : toi à %s (%s), %s à %s (%s) — %s." % (
                              label, fmt_time(a["t"]), a["name"], rname, fmt_time(b["t"]), b["name"], who)})
        elif a:
            notes.append({"type": "item", "t": a["t"],
                          "texte": "%s : %s à %s%s." % (label, a["name"], fmt_time(a["t"]),
                                                       (" ; %s n'en a pas terminé" % rname) if rival and
                                                       items["rival"]["trips"] is not None else "")})
        elif b and items["hero"]["trips"] is not None and key != "second_item":
            notes.append({"type": "item", "t": b["t"],
                          "texte": "%s : %s l'a à %s (%s) ; toi, pas pendant cette partie." % (
                              label, rname, fmt_time(b["t"]), b["name"])})
    # Or gardé sur soi
    for run in _unspent(ctx, hero):
        notes.append({"type": "unspent", "t": run["t0"],
                      "texte": "Tu gardes plus de %s po non dépensés de %s à %s (jusqu'à %s po) : c'est de la "
                               "puissance qui reste à la boutique." % (_po(UNSPENT), fmt_time(run["t0"]),
                                                                       fmt_time(run["t1"]), _po(run["max"]))})
    m = ctx.minutes
    if m and hero in m.get("gold_now", {}):
        for d in ctx.deaths.get(hero) or []:
            i = bisect.bisect_right(m["t"], d["t"]) - 1
            if i >= 0 and d["t"] - m["t"][i] <= 60 and m["gold_now"][hero][i] >= UNSPENT_AT_DEATH:
                notes.append({"type": "unspent", "t": d["t"],
                              "texte": "À ta mort de %s, tu avais environ %s po non dépensés (relevé de %s)." % (
                                  fmt_time(d["t"]), _po(m["gold_now"][hero][i]), fmt_time(m["t"][i]))})
    # Fin de partie
    minutes = max(1.0, ctx.length / 60.0)
    team_gold = [(final.get(c) or {}).get("gold") for c, tm in ctx.team_of.items() if tm == team]
    foe_gold = [(final.get(c) or {}).get("gold") for c, tm in ctx.team_of.items() if tm != team]
    if fh.get("gold") and all(team_gold):
        text = "Tu termines avec %s po gagnés, soit %d %% de l'or de ton équipe" % (
            _po(fh["gold"]), round(100.0 * fh["gold"] / sum(team_gold)))
        if rival and fr.get("gold") and all(foe_gold):
            text += " (%s : %s po, %d %% de la sienne)" % (rname, _po(fr["gold"]),
                                                          round(100.0 * fr["gold"] / sum(foe_gold)))
        notes.append({"type": "share", "t": None, "texte": text + "."})
    if fh.get("cs") is not None:
        text = "Farm : %d sbires, soit %s par minute" % (fh["cs"], _dec(fh["cs"] / minutes))
        if rival and fr.get("cs") is not None:
            text += " (%s : %d, soit %s)" % (rname, fr["cs"], _dec(fr["cs"] / minutes))
        if fh.get("jungle_cs_enemy") is not None:
            text += " ; %d pris dans la jungle d'en face" % fh["jungle_cs_enemy"]
            if rival and fr.get("jungle_cs_enemy") is not None:
                text += " (%s : %d dans la tienne)" % (rname, fr["jungle_cs_enemy"])
        notes.append({"type": "farm", "t": None, "texte": text + "."})
    team_kills = [(final.get(c) or {}).get("kills") for c, tm in ctx.team_of.items() if tm == team]
    if fh.get("kills") is not None and all(k is not None for k in team_kills) and sum(team_kills) > 0:
        mine = (fh.get("kills") or 0) + (fh.get("assists") or 0)
        notes.append({"type": "kp", "t": None,
                      "texte": "Tu participes à %d des %d éliminations de ton équipe (%d %%)." % (
                          mine, sum(team_kills), round(100.0 * mine / sum(team_kills)))
                      if sum(team_kills) > 1 else
                      ("Tu participes à la seule élimination de ton équipe." if mine else
                       "Tu ne participes pas à la seule élimination de ton équipe.")})
    dead = fh.get("time_dead")
    exact_dead = dead is not None
    if dead is None and ctx.deaths.get(hero):
        dead = sum(ctx.dead_until(hero, d) - d["t"] for d in ctx.deaths[hero])
    if dead:
        notes.append({"type": "dead", "t": None,
                      "texte": "Temps passé mort : %s%s, soit %d %% de la partie." % (
                          "" if exact_dead else "environ ", _secs(dead), round(100.0 * dead / max(1.0, ctx.length)))})
    if fh.get("damage_objectives") is not None and rival and fr.get("damage_objectives") is not None:
        notes.append({"type": "objectives", "t": None,
                      "texte": "Dégâts aux objectifs : %s pour toi, %s pour %s." % (
                          _po(fh["damage_objectives"]), _po(fr["damage_objectives"]), rname)})
    return notes


def view(ctx: Ctx, team: str, hero: str | None, rival: str | None) -> dict | None:
    if not hero:
        return None
    final = ctx.facts.get("final") or {}
    checkpoints = []
    for t in CHECKPOINTS:
        if t <= ctx.length - 20:
            row = {"t": t, "label": fmt_time(t), "hero": _snapshot(ctx, hero, t),
                   "rival": _snapshot(ctx, rival, t) if rival else None}
            g = ctx.team_gold_diff(team, t)
            row["team_gold"] = None if g is None else round(g)
            checkpoints.append(row)
    end = {"t": round(ctx.length, 1), "label": "Fin", "end": True,
           "hero": _snapshot(ctx, hero, ctx.length, final.get(hero)),
           "rival": _snapshot(ctx, rival, ctx.length, final.get(rival)) if rival else None}
    g = ctx.team_gold_diff(team, ctx.length)
    end["team_gold"] = None if g is None else round(g)
    checkpoints.append(end)
    checkpoints = [c for c in checkpoints
                   if any(v is not None for v in c["hero"].values())]
    lead = {}
    for key, block, label, unit in (("gold", ctx.minutes, "Or total de l'équipe", "po"),
                                    ("items", ctx.samples, "Valeur des objets de l'équipe", "po")):
        series = _team_series(ctx, team, block, "gold" if key == "gold" else "items_value")
        if series:
            lead[key] = dict(series, label=label, unit=unit)
    kills = _kill_series(ctx, team)
    if kills:
        exact = all(d.get("exact") for ds in ctx.deaths.values() for d in ds)
        lead["kills"] = dict(kills, label="Éliminations" if exact else "Morts probables (minimap)", unit="")
    duel = {}
    if rival:
        for key, block, field, label, unit in (
                ("gold", ctx.minutes, "gold", "Or gagné", "po"),
                ("items", ctx.samples, "items_value", "Valeur des objets", "po"),
                ("cs", ctx.minutes if ctx.minutes else ctx.samples, "cs", "Sbires tués", ""),
                ("xp", ctx.minutes, "xp", "Expérience", "")):
            series = _duel(block, field, hero, rival)
            if series:
                duel[key] = dict(series, label=label, unit=unit)
    items = {"hero": _items(ctx, hero), "rival": _items(ctx, rival) if rival else None}
    return {
        "hero": hero, "rival": rival, "checkpoints": checkpoints, "lead": lead, "duel": duel, "items": items,
        "final": _final_table(final, hero, rival), "tally": _tally(ctx, team),
        "notes": _notes(ctx, team, hero, rival, checkpoints, items),
    }


def build(players: list[dict], tracks: dict, length: float, deaths: dict[str, list[dict]], junglers: dict,
          facts: dict, heroes: dict) -> dict:
    ctx = Ctx(players, tracks, length, deaths, junglers, facts)
    return {team: view(ctx, team, heroes.get(team), junglers.get(other(team))) for team in ("blue", "red")}
