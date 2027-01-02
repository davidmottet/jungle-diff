"""Les scènes : un instant de la partie, son explication en trois phrases au plus, et le trajet à montrer sur la carte.

Tout vient de l'analyse déjà faite (`measures`, `advantage`, moments clés, visites de camps) et des trajets. Un bloc absent ou
illisible retire ses scènes, rien d'autre. Une scène ne juge pas : elle montre ce que `axes.py` cite.
"""
from __future__ import annotations

from . import geo, roles, saison
from .conseils import LANE_AT, RESULT, STATE_AT, VERDICT, about, camps_wait, cap, ordinal, to
from .geo import fmt_time
from .roles.commun import carry
from .roles.lane import ROAM_COST
from .story import _join, _pl, _po, _que

VERSION = 1
MOST = 120                   # scènes au plus : une vraie partie de 38 minutes en a 73, et chacune pèse environ 1 Ko
BEFORE, AFTER = 90.0, 30.0   # trajet montré autour de l'instant
CLEAR_FROM = 85.0            # premier tour : depuis 1:25
LONG_BEFORE, LONG_AFTER, LONGEST = 60.0, 180.0, 240.0        # avantage et plus haut : ce qui suit compte plus
SAME_TIME, SAME_PLACE = 15.0, 2500.0         # deux scènes si proches n'en font qu'une
READ, READ_WORDS = 3, 25
STOPS, MARKS = 8, 8
WAITS = 3                    # camps qui attendent : les plus longues attentes seulement
BROKEN = (KeyError, TypeError, ValueError, IndexError, AttributeError)


def build(analysis: dict, tracks: dict | None, team: str | None = None) -> dict:
    """`tracks` : {champion : {x, y, inf}}, une position par seconde. `team` : l'équipe suivie (la tienne par défaut)."""
    a = analysis if isinstance(analysis, dict) else {}
    me = a.get("me") if isinstance(a.get("me"), dict) else {}
    s = _Scenes(a, tracks if isinstance(tracks, dict) else {}, team or me.get("team") or "blue")
    for family in (s.clear, s.ganks, s.behind, s.left, s.cover, s.objectives, s.deaths, s.idle, s.backs, s.waits, s.invasions, s.advantages, s.peak, s.moments):
        try:
            family()
        except BROKEN:                             # bloc absent ou d'une autre forme : ses scènes manquent, pas les autres
            continue
    return {"v": VERSION, "team": s.team, "list": _keep(_merge(s.rows))}


def _name(v) -> str | None:
    return v if isinstance(v, str) else None


class _Scenes:
    def __init__(self, a: dict, tracks: dict, team: str) -> None:
        self.a, self.tracks, self.team, self.rows = a, tracks, team, []
        self.length = a.get("length") or 1e9
        j = (a.get("teams") or {}).get(team) if isinstance(a.get("teams"), dict) else None
        self.j = j if isinstance(j, dict) else {}
        rows = a.get("players") if isinstance(a.get("players"), list) else []
        names = {p.get("champion"): p.get("champion_name") or p.get("champion") for p in rows
                 if isinstance(p, dict)}
        self.names = names
        foe = "red" if team == "blue" else "blue"
        junglers = a.get("junglers") if isinstance(a.get("junglers"), dict) else {}
        # Le joueur suivi, pas forcément le jungler : si son rôle n'a pas ses mesures, celles-ci ne parlent pas de lui.
        told = a.get("me") if isinstance(a.get("me"), dict) else {}
        own = told.get("champion") if told.get("team") == team else None
        self.role = (roles.seen_in(a, own) if own else None) or roles.DEFAULT
        row = lambda key: self.role.block(a, key, team)                                                      # noqa: E731
        self.m, self.adv, self.inv, self.tab = row("measures"), row("advantage"), row("invasions"), self.role.TAB
        self.me = own or _name(self.m.get("who")) or _name(junglers.get(team))
        self.rival = _name(self.m.get("rival")) or _name(junglers.get(foe))
        self.foe = self.role.foe_name(names.get(self.rival) or self.rival)
        if self.m.get("who") and self.me != self.m["who"]:
            self.m, self.adv, self.inv, self.j = {}, {}, {}, {}

    # -- la carte
    def at(self, champ: str | None, t: float) -> tuple[float, float] | None:
        """La position vue à cet instant (six secondes en arrière au plus)."""
        tr = self.tracks.get(champ)
        if not isinstance(tr, dict):
            return None
        xs, ys = tr.get("x") or [], tr.get("y") or []
        for k in range(int(t), max(-1, int(t) - 7), -1):
            if 0 <= k < min(len(xs), len(ys)) and xs[k] is not None and ys[k] is not None:
                return float(xs[k]), float(ys[k])
        return None

    def stops(self, t0: float, t1: float) -> list[dict]:
        """Les camps faits en route, numérotés dans l'ordre."""
        out = []
        for v in self.j.get("visits") or []:
            camp = geo.camp_by_id(v.get("camp") or "")
            if camp and v.get("clear") and camp["kind"] in ("camp", "buff", "scuttle") and t0 <= v["t_in"] <= t1:
                out.append({"t": round(v["t_in"]), "x": camp["x"], "y": camp["y"], "label": camp["nom"]})
        return [dict(s, n=i + 1) for i, s in enumerate(out[-STOPS:])]

    def marks(self, t0: float, t1: float) -> list[dict]:
        """Les éliminations, objectifs et tourelles du passage, là où ils arrivent."""
        story = self.a.get("story") if isinstance(self.a.get("story"), dict) else {}
        out = []
        for m in story.get("moments") or []:
            for k in m.get("marks") or []:
                if t0 <= k["t"] <= t1 and k.get("x") is not None:
                    out.append({"t": round(k["t"]), "x": round(k["x"]), "y": round(k["y"]), "kind": k["kind"],
                                "team": k.get("team"), "champion": k.get("champion"), "label": k.get("label") or ""})
        return sorted(out, key=lambda k: k["t"])[:MARKS]

    def add(self, sid: str, kind: str, t: float, title: str, read: list, tone: str, weight: float, steps: tuple, tab: str,
            t0: float | None = None, t1: float | None = None, moment: int | None = None, place=None) -> None:
        start = max(0.0, t - BEFORE if t0 is None else t0)
        end = min(self.length, t + AFTER if t1 is None else t1)
        self.rows.append({
            "id": sid, "t": round(t), "from": round(start), "to": round(max(end, t)), "kind": kind, "tone": tone,
            "weight": round(weight, 2), "title": title, "read": [r for r in read if r][:READ],
            "paths": [c for c in (self.me, self.rival) if c and c in self.tracks],
            "stops": self.stops(start, t if kind not in ("avance", "pic") else end), "marks": self.marks(start, end),
            "moment": moment, "steps": list(steps), "tab": tab, "place": place or self.at(self.me, t)})

    # -- les familles
    def clear(self) -> None:
        c = self.m["clear"]
        run, gap = c["me"], c.get("gap")
        if not run or run.get("t1") is None:
            return
        rival = c.get("rival") or {}
        title = "Fin de ton premier tour à %s" % fmt_time(run["t1"])
        if gap is not None and abs(gap) >= 10:
            at = "au %s camp, " % ordinal(c["at"]) if c.get("at") and run["count"] != rival.get("count") else ""
            title += " : %senviron %d s %s %s" % (at, abs(gap), "après" if gap > 0 else "avant", self.foe)
        self.add("clear", "clear", run["t1"], title, [
            "%s fait%s." % (_pl(run["count"], "camp", "camps"), "s" if run["count"] > 1 else ""),
            "%s en fait %d et finit à %s." % (cap(self.foe), rival["count"], fmt_time(rival["t1"]))
            if rival.get("t1") and c.get("why") not in ("rival_non_vu", "coupe") else None,
            "Ton plus long trajet sans camp : environ %d s." % run["gap_max"] if (run.get("gap_max") or 0) > 12 else None],
            "even" if gap is None or abs(gap) < 10 else "good" if gap < 0 else "bad", 2.0, ("clear",), self.tab["clear"],
            min(CLEAR_FROM, run.get("t0") or CLEAR_FROM), run["t1"])

    def waiting(self, up: list) -> str | None:
        """« 2 camps t'attendent en bas. »"""
        if not up:
            return None
        sides = {(geo.camp_by_id(c) or {}).get("side") for c in up}
        return cap(camps_wait(len(up))) + (" " + LANE_AT[sides.pop()] if len(sides) == 1 and None not in sides else "") + "."

    def ganks(self) -> None:
        if self.m.get("lane"):
            return self.roams()
        back = {b["id"]: b for b in self.m.get("behind") or []}
        for g in self.m["ganks"]:
            up, after = g.get("up") or [], back.get(g.get("back"))
            good = g["result"] in ("elimination", "assistance")
            bad = g["result"] == "mort" or (g["result"] == "sans" and (len(up) >= 2 or after))
            stay = g["t1"] - g["t0"]
            self.add("g%d" % g["id"], "gank", g["t0"], "Gank %s, %s" % (LANE_AT.get(g["lane"], ""), RESULT[g["result"]]), [
                self.waiting(up),
                "%s arrive environ %d s après ton départ." % (cap(self.foe), after["left"])
                if after and after.get("left") else None,
                "Tu restes environ %d s sur place." % stay if stay > 25 and not good else None],
                "good" if good else "bad" if bad else "even",
                1.2 if good or g["result"] == "mort" else 0.8 + 0.3 * min(2, len(up)),
                ("ganks", "pister") if after else ("ganks",), self.tab["ganks"], t1=max(g["t0"] + AFTER, g["t1"]))

    def roams(self) -> None:
        """Les départs d'un joueur de lane. Un départ pour un objectif se montre avec l'objectif."""
        for g in self.m["ganks"] or []:
            if g["objective"]:
                continue
            good, stay, cost = g["result"] in ("elimination", "assistance"), g["t1"] - g["t0"], g["cost"] or 0
            self.add("g%d" % g["id"], "depart", g["t0"], "Départ %s, %s" % (LANE_AT.get(g["lane"], "hors de ta lane"), RESULT[g["result"]]), [
                "Ton ADC tombe dans la lane pendant ce temps." if g["mate"] and self.role.role == "UTILITY" else None,
                "Autour de ce départ, tu prends %s de moins %s." % (_pl(cost, "sbire", "sbires"), _que(self.foe)) if cost >= ROAM_COST else None,
                "Environ %d s hors de ta lane." % stay if stay > 25 else None],
                "good" if good else "bad" if g["result"] == "mort" or cost >= ROAM_COST or (g["mate"] and self.role.role == "UTILITY") else "even",
                1.2 if good or g["result"] == "mort" else 0.8 + min(0.6, max(0, cost) / 20.0), ("decale",), self.tab["decale"],
                t1=max(g["t0"] + AFTER, g["t1"]))

    def left(self) -> None:
        """Celui d'en face quitte la lane et un allié tombe ailleurs."""
        for r in self.m["left"] or []:
            if r["case"] not in ("reste", "ailleurs", "base"):
                continue
            who = _join([self.names.get(c) or c for c in r["victims"][:2]])
            self.add("p%d" % r["id"], "parti", r["t"], "%s part %s" % (cap(self.foe), LANE_AT.get(r["lane"], "ailleurs")), [
                "%s tombe%s." % (cap(who), "nt" if len(r["victims"]) > 1 else ""),
                "Sa lane est vide depuis environ %d s." % r["gone"] if (r["gone"] or 0) >= 10 else None,
                {"reste": "Tu es dans ta lane.", "base": "Tu es en base."}.get(r["case"], "Tu es ailleurs.")],
                "bad", 1.1, ("suivre",), self.tab["suivre"], t0=r["t"] - max(30.0, (r["gone"] or 0) + 15.0))

    def cover(self) -> None:
        """Le support : son ADC tombe dans la lane pendant qu'il est loin, sans rien prendre ailleurs."""
        for i, r in enumerate((self.m.get("cover") or {}).get("me") or []):
            if r["case"] == "loin":
                self.add("k%d" % i, "couvre", r["t"], "Ton ADC tombe, tu es loin", [
                    "%s tombe dans la lane." % cap(self.names.get(self.m["mate"]) or "ton ADC"),
                    "Rien n'est pris de ton côté dans les 30 secondes autour."], "bad", 1.3, ("adc",), self.tab["adc"], t0=r["t"] - 30.0)

    def behind(self) -> None:
        for b in self.m["behind"]:
            if b["case"] != "reparti":
                continue
            who = self.names.get(b.get("victim")) or "un allié"
            self.add("b%d" % b["id"], "derriere", b["t"], "%s passe après toi%s" % (
                cap(self.foe), " " + LANE_AT[b["lane"]] if b.get("lane") in LANE_AT else ""), [
                "%s tombe, environ %d s après ton départ." % (cap(who), b["left"]) if b.get("left") else
                "%s tombe après ton départ." % cap(who)],
                "bad", 1.3, ("pister",), self.tab["pister"])

    def objectives(self) -> None:
        for i, o in enumerate(self.m["objectives"]):
            state, alive = o["me"]["state"], o.get("alive") or {}
            missed = not o["ours"] and not o.get("shared") and state in ("mort", "retard", "loin")
            us, them = alive.get("us"), alive.get("them")
            title = "Larves du Néant partagées" if o.get("shared") else "%s pour %s" % (o["label"], "ton équipe" if o["ours"] else "l'autre équipe")
            self.add("o%d" % i, "objectif", o["t"], title, [
                cap(STATE_AT[state]) + ".",
                "Une demi-minute avant : %d en vie dans ton équipe, %d en face." % (us, them)
                if us is not None and them is not None else None],
                "bad" if missed else "good" if o["ours"] and state in ("place", "retard") else "even",
                saison.objective(o["type"])["scene"] + (0.5 if missed else 0.0), ("objectif",), self.tab["objectif"],
                place=(o["x"], o["y"]) if o.get("x") is not None and o.get("y") is not None else None)

    def deaths(self) -> None:
        falls = {round(f["t"]): f for f in (self.m.get("falls") or {}).get("me") or []}
        for i, d in enumerate(self.m["deaths"]):
            gold, fall = d.get("gold"), falls.get(round(d["t"]))
            self.add("d%d" % i, "mort", d["t"], "Tu meurs à %s" % fmt_time(d["t"]), [
                {"jungler": "Dans ta lane : leur jungler est là.", "autre": "Dans ta lane : quelqu'un arrive d'ailleurs.",
                 "duel": "Dans ta lane, en duel contre %s." % self.foe, "duo": "Dans ta lane, contre le duo d'en face."}.get(fall["by"], "Dans ta lane.") if fall else
                "Aucun allié à côté de toi." if d.get("alone") else None,
                "Tu es après la rivière." if fall and fall["forward"] else None,
                "C'est sous leur tourelle." if d.get("tower") else None,
                "Tu as environ %s po en poche." % _po(gold) if gold is not None and gold >= 1000 else None,
                "Tu tombes avant les autres." if d.get("first") else None],
                "bad", 1.0 + (0.3 if d.get("alone") else 0) + (0.5 if (gold or 0) >= 1000 else 0),
                ("lane", "vie") if fall else ("vie",), self.tab["vie"])

    def idle(self) -> None:
        for i, r in enumerate(self.m["idle"]):
            up, dur = r.get("up") or [], r["t1"] - r["t0"]
            self.add("i%d" % i, "creux", r["t0"], "Environ %d s sans camp ni combat" % dur, [self.waiting(up)],
                     "bad" if up else "even", 0.4 + 0.2 * min(3, len(up)), ("camps",), self.tab["camps"],
                     t1=max(r["t0"] + AFTER, r["t1"]))

    def backs(self) -> None:
        for i, r in enumerate(self.m["backs"]):
            if (r.get("missed") or 0) >= 2:
                self.add("r%d" % i, "creux", r["t"], "Retour en base, %d camps reviennent" % r["missed"], [
                    "Tu rentres avec environ %s po." % _po(r["gold"]) if r.get("gold") else None],
                    "bad", 0.6, ("camps",), self.tab["camps"])

    def waits(self) -> None:
        rows = sorted(enumerate(self.m["camps"]["waits"]), key=lambda p: p[1]["t0"] - p[1]["t1"])[:WAITS]
        for i, w in sorted(rows):
            camp = geo.camp_by_id(w["camp"]) or {}
            self.add("w%d" % i, "creux", w["t0"], "%s : %s d'attente" % (w["name"], about(w["t1"] - w["t0"])), [
                "Il est debout de %s à %s." % (fmt_time(w["t0"]), fmt_time(w["t1"]))], "even", 0.3, ("camps",), self.tab["camps"],
                t0=w["t0"], t1=min(w["t1"], w["t0"] + LONGEST), place=(camp["x"], camp["y"]) if camp else None)

    def invasions(self) -> None:
        """Il meurt : tes camps pris chez lui, ou ceux qui restent là. Le reste n'apprend rien sur une carte."""
        for r in self.inv["list"]:
            if r["case"] not in ("pris", "laisse"):
                continue
            good, names = r["case"] == "pris", lambda ids: _join([geo.camp_by_id(c)["nom"] for c in ids[:3]])           # noqa: E731
            self.add("v%d" % r["id"], "invasion", r["t"], "%s meurt : %s" % (
                cap(self.foe), "tu prends %s chez lui" % names(r["taken"]) if good else "ses camps restent là"), [
                None if good else "Le plus proche, sans doute debout : %s." % names(r["near"][:1]),
                "Il réapparaît vers %s." % fmt_time(r["back"]),
                "%d en vie dans ton équipe, %d en face." % (r["alive"]["us"], r["alive"]["them"])],
                "good" if good else "bad", 1.1, ("avance",), self.tab["avance"], t0=r["t"] - 30.0, t1=max(r["back"], r["t"]) + AFTER)

    def long(self, start: float, t: float) -> dict:
        t0 = max(0.0, start - LONG_BEFORE)
        return {"t0": t0, "t1": min(t + LONG_AFTER, t0 + LONGEST)}

    def advantages(self) -> None:
        said = lambda word, rows: "%s : %s." % (word, ", ".join(                                              # noqa: E731
            "%s %s" % (fmt_time(r["t"]), r["text"]) for r in rows[:2])) if rows else None
        for v in self.adv["list"]:
            gold = "%s po en trois minutes face %s." % (("+" if v["delta"] >= 0 else "−") + _po(abs(v["delta"])), to(self.foe)) \
                if v.get("delta") is not None else None
            self.add("a%d" % v["id"], "avance", v["t1"], "%s : avantage %s" % (cap(v["label"]), VERDICT[v["verdict"]])
                     if v["verdict"] != "inconnu" else cap(v["label"]), [
                said("Ensuite", v.get("took")), said("Laissé", v.get("left")), gold],
                {"creuse": "good", "rendu": "bad"}.get(v["verdict"], "even"), 1.6 + min(1.0, abs(v.get("delta") or 0) / 1000.0),
                ("avance",), self.tab["avance"], moment=v.get("moment"), **self.long(v["t0"], v["t1"]))

    def peak(self) -> None:
        p, fall = self.adv["peak"], self.adv.get("descent") or {}
        if not p:
            return
        self.add("pic", "pic", p["t"], "Ton plus haut : +%s po sur %s" % (_po(p["gold"]), self.foe), [
            carry([p["t"], p["gold"], p.get("team_gold"), 1]) if p.get("carry") else "Ton équipe est devant aussi.",
            "À %s, %s." % (fmt_time(fall["t1"]),
                           "il en reste %s" % _po(fall["gold1"]) if fall["gold1"] > 0 else "il n'en reste rien")
            if fall.get("t1") and fall.get("gold1") is not None else None],
            "bad" if fall else "good", 3.0, ("avance",), self.tab["avance"], **self.long(p["t"], p["t"]))

    def moments(self) -> None:
        for m in (self.a.get("story") or {})["moments"]:
            v = m["views"][self.team]
            case = "died" if (v.get("case") or "").startswith("died") else v.get("case")
            you = {"present": "Tu es sur place.", "died": "Tu y meurs.", "dead_before": "Tu attendais de réapparaître.",
                   "absent_far": "Tu es loin quand ça commence.", "absent_near": "Tu es assez près pour venir, sans y être."}
            self.add("m%d" % m["id"], "combat" if m["kind"] == "fight" else "objectif", m["t0"], v["title"], [you.get(case)],
                     v["verdict"], abs(v["swing"]), (), "moments", t1=max(m["t0"] + AFTER, m["t_end"]), moment=m["id"],
                     place=(m["x"], m["y"]) if m.get("x") is not None else None)


# ---------------------------------------------------------------------------
# Le tri
# ---------------------------------------------------------------------------

def _together(a: dict, b: dict) -> bool:
    if {"clear", "pic"} & {a["kind"], b["kind"]} or abs(a["t"] - b["t"]) >= SAME_TIME:
        return False                               # ces deux-là gardent leur scène : le résumé et la story y mènent toujours
    if a["place"] is None or b["place"] is None or (_story(a) and _story(b)):
        return False                               # chaque moment clé garde aussi la sienne
    return geo.dist(a["place"], b["place"]) <= SAME_PLACE


def _merge(rows: list[dict]) -> list[dict]:
    """Deux scènes au même endroit au même moment : la plus lourde reste, avec les phrases et les étapes des deux."""
    out: list[dict] = []
    for s in sorted(rows, key=lambda s: (s["t"], s["id"])):
        s = dict(s, also=[])
        i = next((k for k in range(len(out) - 1, -1, -1) if _together(out[k], s)), None)
        if i is None:
            out.append(s)
            continue
        big, small = (out[i], s) if out[i]["weight"] >= s["weight"] else (s, out[i])
        linked = [x["moment"] for x in sorted((big, small), key=lambda x: not _story(x)) if x["moment"] is not None]
        moment = linked[0] if linked else None
        out[i] = dict(big, read=_union(big["read"], small["read"])[:READ], steps=_union(big["steps"], small["steps"]),
                      also=big["also"] + [small["id"]] + small["also"], moment=moment)
    return out


def _story(s: dict) -> bool:
    return any(i[0] == "m" for i in [s["id"]] + s["also"])


def _union(a: list, b: list) -> list:
    return a + [x for x in b if x not in a]


def _keep(rows: list[dict]) -> list[dict]:
    """Au plus MOST scènes : le premier tour, le plus haut et les moments clés d'abord, puis ce qui est à revoir."""
    first = ("clear", "pic")
    rank = lambda s: (s["kind"] not in first, not _story(s), s["tone"] != "bad", -s["weight"], s["t"])       # noqa: E731
    kept = sorted(sorted(rows, key=rank)[:MOST], key=lambda s: (s["t"], s["id"]))
    return [{k: v for k, v in s.items() if k != "place"} for s in kept]
