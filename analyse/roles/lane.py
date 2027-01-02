"""Ce qui vaut pour un joueur de lane : ses sbires, ses morts en lane, ses départs, ceux de la personne d'en face.

Le mid est le premier à s'en servir. Un autre rôle de lane part de `Lane`, avec ses propres mots et ses propres seuils.
Les mesures viennent de `analyse/lane.py`.
"""
from __future__ import annotations

from .. import avance, saison
from ..conseils import LANE_AT, RESULT, cap
from ..geo import fmt_time
from ..jungle import EARLY_END
from ..mesures import RIVAL_SEEN
from ..story import _pl, _po, _que
from .commun import TIMES, Role, _at, _block, _mute, _ratio, _row, _rows, _top, _why

# Étape 1 : les sbires
FARM_GAP = 0.15              # écart de sbires à 14:00 : environ deux vagues
FARM_LEAST = 10
FARM_ROUGH = 20              # …sans le relevé minute par minute : le direct compte les sbires de 10 en 10, de chaque côté
THERE_LESS = 0.06            # part du temps en lane en moins que la personne d'en face
THERE_SHARE = 1 / 3.0        # …et ce temps, au rythme de l'autre, doit expliquer au moins cette part de l'écart de sbires
BACKS_MORE = 1               # retours en base de plus
# Étape 2 : les morts en lane, avant 14:00
FALLS = 2
# Étape 3 : les décalages, avant 14:00
ROAMS_LEAST = 2
ROAMS_BAD = 0.6              # part de départs sans élimination ou où tu meurs
ROAMS_PAID = 0.5
ROAM_COST = 6                # sbires perdus sur la personne d'en face : une vague
ROAM_LONG = 45               # secondes
# Étape 7 : ses départs à lui
LEFT_REPEAT = 2
_T = (0, 36000)
LANES = ("top", "mid", "bot")
FALL_BY = ("jungler", "autre", "duel", "duo", "sbires")
LEFT_CASES = ("reste", "ailleurs", "base", "sur_place", "mort", "inconnu")


class Lane(Role):
    #: les objectifs à l'autre bout de la carte pendant la lane : avant 14:00, en être loin est normal
    OPPOSITE: tuple = ()
    DUEL = " %d fois, {foe} te bat en duel."
    #: « le mid d'en face » : tous les textes s'en servent quand le nom du champion manque
    FARM = "farm_all"
    THINGS = "sbires"
    STORY_AFTER = {"ganks_sans": "Ensuite, des départs sans élimination", "camps": "Beaucoup moins de sbires {que} ensuite"}
    STORY_TURN = {"camps": "Puis tes vagues passent sans toi.", "ganks_sans": "Puis des départs sans élimination."}
    ELSEWHERE = "Presque toutes sont déjà comptées plus haut : en lane, après un avantage ou avant un objectif."
    LADDER = (
        ("farm", "Tes sbires", "À 14:00, en as-tu autant que {foe} ?", "lane"),
        ("lane", "Tenir ta lane", "Tes morts en lane : un duel perdu, ou quelqu'un qui arrive ?", "lane"),
        ("decale", "Décaler au bon moment", "Quand tu quittes ta lane, ça rapporte plus que ta vague ?", "lane"),
        ("vie", "Rester en vie", "Tes morts sont-elles évitables, et que coûtent-elles ?", "moments"),
        ("avance", "Transformer ton avance", "Une fois devant, tu creuses ou tu rends ?", "or"),
        ("objectif", "Être là pour l'objectif", "En vie et en place une minute avant ?", "moments"),
        ("suivre", "Répondre à ses départs", "{foe} quitte la lane : que fais-tu ?", "lane"),
    )
    JUDGES = (("farm", "_farm"), ("lane", "_falls"), ("decale", "_roams"), ("objectif", "_objective"), ("avance", "_kept"),
              ("vie", "_alive"), ("suivre", "_left"))
    GENERAL = {"farm": "rates", "lane": "gank", "decale": "sbires", "vie": "seul", "avance": "camps", "objectif": "retard",
               "suivre": "reste"}
    LOST_WITH = {
        "mort_or": "tu meurs avec ton or en poche", "mort": "tu meurs juste après", "rien_pris": "rien n'est pris ensuite",
        "ganks_sans": "tu enchaînes des départs sans élimination", "camps": "tu prends beaucoup moins de sbires",
        "objectif_contre": "l'objectif se joue loin de toi", "equipe": "ton équipe recule ailleurs"}
    THEN = {"rien_pris": "rien de pris ensuite", "ganks_sans": "puis des départs sans élimination",
            "camps": "puis beaucoup moins de sbires", "objectif_contre": "puis un objectif part loin de toi",
            "equipe": "puis ton équipe recule ailleurs"}
    # Une mort en lane est aussi une mort : même scène.
    SCENES = dict(Role.SCENES, chute="mort", depart="depart", parti="parti")
    MINOR = ("suivre",)
    BY_NUMBERS = {"farm": ("base", "absent", "rates")}
    OTHER: dict = {}
    NEEDED, WHY_OF = ("src", "farm"), ("lane", "rival", "or")
    ONE = {
        # d'où vient l'or, part du temps où l'autre est vu, morts exactes, sbires comptés à l'unité
        "src": [("minutes", "events", "none"), (0, 1), bool, bool],
        # sbires à 10:00 puis à 14:00, part du temps en lane, retours en base : toi, puis en face
        "farm": [(0, 2000), (0, 2000), (0, 2000), (0, 2000), (0, 1), (0, 1), (0, 60), (0, 60)],
        "foe_falls": [(0, 60)],
        "peak": [_T, (0, 1e5), (-2e5, 2e5), (0, 1)], "descent": [_T, _T, (-1e5, 1e5), (-1e5, 1e5), avance.CAUSES],
        "lead": [(-1e5, 1e5), (-1e5, 1e5)], "wards": [(0, 200), (0, 200)],
    }
    MANY = {
        "falls": (12, [_T, FALL_BY, (0, 1), (0, 1e5)], 3),
        # … et au bot, l'autre moitié du duo est-elle tombée pendant ce temps ?
        "roams": (16, [_T, LANES, ("elimination", "assistance", "echange", "mort", "sans"), (-200, 200), _T, (0, 1)], 1),
        "left": (12, [_T, LEFT_CASES, LANES, _T], 2),
        "deaths": (24, [_T, (0, 1e5)], 1),
        "obj": (14, [_T, saison.kinds(), (0, 2), ("place", "retard", "loin", "mort", "inconnu"), (0, 5), (0, 5), _T], 4),
        "adv": (16, [_T, avance.KINDS, ("creuse", "garde", "rendu", "inconnu"), avance.CAUSES, (-1e5, 1e5), (0, 1), (-1e5, 1e5)], 3),
    }
    SILENT = {
        "role": "Ces étapes ne sont pas celles du rôle joué dans cette partie.",
        "ancienne": "Cette partie a été lue avec une ancienne version : les étapes ne s'y mesurent pas.",
        "trop_court": "Moins de 10 minutes de jeu : trop court pour mesurer cette étape.",
        "trop_peu_vu": "Ton icône n'est pas assez visible sur la minimap de cette partie : on ne dit rien de ta lane.",
        "sans_farm": "Le nombre de sbires manque dans cette partie.",
        "peu_de_departs": "Tu quittes trop peu ta lane pour en dire quelque chose.",
        "sans_morts": "Le nombre exact de morts n'est pas connu pour cette partie.",
        "sans_evenements": "Les éliminations et les objectifs manquent dans cette partie.",
        "sans_avantage": "Aucun avantage pris sur {foe} : il faut d'abord en prendre un, avec les étapes 1 à 3.",
        "deja_derriere": "Tes avantages arrivent quand {foe} est déjà devant : le premier travail est de rester au contact, avec les "
                         "étapes 1 à 3.",
        "un_avantage": "Un seul avantage à suivre : trop peu pour en dire quelque chose.",
        "peu_objectifs": "Trop peu d'objectifs où ta position est connue.",
        "illisible": "Cette mesure n'a pas pu être lue.",
    }

    def __init__(self) -> None:
        self.LADDER = tuple((step, name, cap(ask.format(foe=self.foe)), tab) for step, name, ask, tab in self.LADDER)
        super().__init__()

    # ------------------------------------------------------------ où sont les mesures
    def block(self, analysis: dict, key: str, team: str | None) -> dict:
        lanes = analysis.get("lanes") if isinstance(analysis, dict) else None
        own = lanes.get(self.role) if isinstance(lanes, dict) else None
        return _block(own, key, team) if isinstance(own, dict) else {}

    def measures(self, a: dict, me: str, team: str) -> dict | None:
        m, v = self.block(a, "measures", team), self.block(a, "advantage", team)
        if m.get("who") != me:
            return None
        series, peak, fall = v.get("series"), v.get("peak"), v.get("descent")
        lead = [None, None]
        if series:
            at = [g for t, g in zip(series["t"], series["gold"]) if t <= EARLY_END + 1]
            lead = [at[-1] if series["t"][-1] >= EARLY_END - 1 else None, series["gold"][-1]]
        farm, falls, early = m["farm"], m["falls"], [b for b in m["backs"] if b["t"] < EARLY_END]
        return {
            "v": 1, "src": [v.get("source") or "none", m["seen"]["rival"], bool(a.get("exact_deaths")), bool(farm["exact"])],
            "farm": [farm["cs10"]["me"], farm["cs10"]["rival"], farm["cs14"]["me"], farm["cs14"]["rival"],
                     m["there"]["me"], m["there"]["rival"], len(early), m["rival_backs"] if m["rival"] else None],
            "foe_falls": [None if falls["rival"] is None else len(falls["rival"])],
            "falls": [[d["t"], d["by"], int(d["forward"]), d["gold"]] for d in falls["me"] or []][:12],
            "roams": [[g["t0"], g["lane"], g["result"], g["cost"], round(g["t1"] - g["t0"]), int(g["mate"])] for g in m["ganks"] or [] if not g["objective"]][:16],
            "left": [[r["t"], r["case"], r["lane"], r["gone"]] for r in m["left"] or []][:12],
            "deaths": [[d["t"], d["gold"]] for d in m["deaths"]][:24],
            "obj": [[o["t"], o["type"], 2 if o.get("shared") else int(o["ours"]), o["me"]["state"], o["alive"]["us"], o["alive"]["them"], o["me"]["died"]]
                    for o in m["objectives"]][:14],
            "adv": [[g["t1"], g["from"], g["verdict"], g["cause"], g["delta"], int(g["costly"]), g["gold0"]] for g in v.get("list") or []][:16],
            "peak": [peak["t"], peak["gold"], peak["team_gold"], int(peak["carry"])] if peak else None,
            "descent": [fall["t0"], fall["t1"], fall["gold0"], fall["gold1"], fall["cause"]] if fall else None,
            "lead": lead, "wards": [m["wards"]["control"]["me"], m["wards"]["control"]["rival"]],
            "why": {"lane": m["why"], "rival": None if (m["seen"]["rival"] or 0) >= RIVAL_SEEN else "rival_non_vu", "or": v.get("why")},
        }

    # ------------------------------------------------------------ les étapes
    def _stuck(self, mes: dict) -> str | None:
        """Partie trop courte, ou ton icône trop peu vue : la lane ne se raconte pas."""
        return _why(mes, "lane")

    def _events_known(self, mes: dict) -> bool:
        return bool(_at(mes.get("src"), 2))

    def _farm(self, mes: dict, d: dict, _done: dict) -> dict:
        row = list(mes.get("farm") or []) + [None] * 8
        if _why(mes, "lane") == "trop_court":
            return _mute("trop_court")
        pair, at = (row[2:4], EARLY_END) if None not in row[2:4] else (row[0:2], 600)
        ratio = _ratio(pair)
        if ratio is None:
            return _mute("sans_farm")
        gap, exact = pair[0] - pair[1], bool(_at(mes.get("src"), 3))
        least = FARM_LEAST if exact else FARM_ROUGH
        there, backs = (row[4:6] if None not in row[4:6] else None), (row[6:8] if None not in row[6:8] else None)
        seen = not _why(mes, "lane") and not _why(mes, "rival")
        falls, foes = _rows(mes, "falls", 3), _at(mes.get("foe_falls"), 0)
        lost = [r for r in _rows(mes, "roams", 5) if (r[3] or 0) >= ROAM_COST and r[2] in ("sans", "mort")]
        facts = {"farm": pair, "at": at, "there": there if seen else None, "backs": backs if seen else None,
                 "behind": ratio <= -FARM_GAP and -gap >= least, "ahead": ratio >= FARM_GAP and gap >= least, "exact": exact}
        if facts["behind"]:
            less = bool(facts["there"] and there[1] - there[0] >= THERE_LESS - 1e-9)
            # Ce que ce temps en moins a pu coûter, au rythme de l'autre quand il est en lane.
            facts["away"] = round(pair[1] * (there[1] - there[0]) / there[1]) if less else 0
            less = less and facts["away"] >= THERE_SHARE * -gap
            counts = {"mort": len(falls) if len(falls) >= FALLS and len(falls) > (foes or 0) else 0,
                      "decale": len(lost) if len(lost) >= TIMES else 0,
                      "base": backs[0] if facts["backs"] and less and backs[0] - backs[1] >= BACKS_MORE else 0,
                      # Moins de temps en lane, sans que l'une des raisons d'au-dessus l'explique à elle seule.
                      "absent": 0.5 if less else 0,
                      # Autant de temps en lane que l'autre, ou presque, et moins de sbires : ils étaient là, tu ne les as pas eus.
                      "rates": 0.5 if facts["there"] and not less else 0}
            proven = _top(counts, self.CONSEILS["farm"])
            events = [self._fall(r, ("mort", "absent")) for r in falls] + [
                self._roam(r, ("decale", "absent") if r in lost else ("absent",)) for r in _rows(mes, "roams", 5)]
            return _row("rate", -ratio / FARM_GAP, proven[0] if proven else None, events, causes=proven, **dict(facts, per=counts))
        return _row("tenu" if facts["ahead"] else "egal", **facts)

    @staticmethod
    def _fall(r: list, why: tuple = ()) -> dict:
        return {"t": r[0], "kind": "chute", "by": r[1], "forward": bool(r[2]), "gold": _at(r, 3), "weight": _at(r, 3) or 0, "why": why}

    @staticmethod
    def _roam(r: list, why: tuple = ()) -> dict:
        return {"t": r[0], "kind": "depart", "lane": r[1], "result": r[2], "cost": r[3], "dur": round(r[4] or 0), "mate": bool(_at(r, 5)),
                "weight": r[3] or 0, "why": why}

    def _falls(self, mes: dict, d: dict, _done: dict) -> dict:
        foes = _at(mes.get("foe_falls"), 0)
        if self._stuck(mes) == "trop_court" or foes is None or not self._events_known(mes):
            return _mute("trop_court" if self._stuck(mes) == "trop_court" else "sans_evenements")
        rows = _rows(mes, "falls", 3)
        label = lambda r: ("avance" if r[2] else "gank") if r[1] in ("jungler", "autre") else "duel" if r[1] in ("duel", "duo") else "sbires"     # noqa: E731
        events = [self._fall(r, (label(r),)) for r in rows]
        facts = {"mine": len(rows), "theirs": foes}
        if len(rows) >= FALLS and len(rows) > foes:
            counts = {c: sum(1 for r in rows if label(r) == c) for c in self.CONSEILS["lane"]}
            if counts["avance"] + counts["gank"] >= TIMES and max(counts["avance"], counts["gank"]) < TIMES:
                counts = dict(counts, gank=counts["avance"] + counts["gank"], avance=0)         # une fois avancé, une fois non : des ganks
                events = [dict(e, why=("gank",)) if e["why"] == ("avance",) else e for e in events]
            proven = _top({c: n for c, n in counts.items() if n >= TIMES}, self.CONSEILS["lane"])
            return _row("rate", float(len(rows) - foes), proven[0] if proven else None, events, causes=proven, **dict(facts, per=counts))
        return _row("tenu" if not rows or foes > len(rows) else "egal", events=events, **facts)

    def _roams(self, mes: dict, d: dict, _done: dict) -> dict:
        if self._stuck(mes) or not self._events_known(mes):
            return _mute(self._stuck(mes) or "sans_evenements")
        rows = _rows(mes, "roams", 5)
        if len(rows) < ROAMS_LEAST:
            return _mute("peu_de_departs")
        bad = [r for r in rows if r[2] in ("sans", "mort")]
        paid = sum(1 for r in rows if r[2] in ("elimination", "assistance"))
        causes = self.CONSEILS["decale"]
        label = lambda r: tuple(c for c, ok in (("adc", _at(r, 5)), ("sbires", (r[3] or 0) >= ROAM_COST), ("mort", r[2] == "mort"),          # noqa: E731
                                                ("long", r[2] == "sans" and (r[4] or 0) >= ROAM_LONG), ("inconnue", True)) if ok and c in causes)
        events = [self._roam(r, label(r)) for r in bad]
        facts = {"all": len(rows), "bad": len(bad), "paid": paid, "cost": sum(max(0, r[3] or 0) for r in bad)}
        if len(bad) >= ROAMS_LEAST and len(bad) >= ROAMS_BAD * len(rows) - 1e-9:
            counts = {c: n if n >= TIMES else 0 for c in causes if c != "inconnue" for n in (sum(1 for r in bad if c in label(r)),)}
            proven = _top(counts, causes)
            return _row("rate", len(bad) / float(ROAMS_LEAST), proven[0] if proven else "inconnue", events, causes=proven or ["inconnue"],
                        **dict(facts, per=counts))
        return _row("tenu" if paid >= ROAMS_PAID * len(rows) - 1e-9 else "egal", events=events, **facts)

    def _left(self, mes: dict, d: dict, _done: dict) -> dict:
        if self._stuck(mes) or _why(mes, "rival") or not self._events_known(mes):
            return _mute(self._stuck(mes) or _why(mes, "rival") or "sans_evenements")
        rows = [r for r in _rows(mes, "left", 2) if r[1] != "inconnu"]
        stay = [r for r in rows if r[1] in ("reste", "ailleurs", "base")]
        events = [{"t": r[0], "kind": "parti", "case": r[1], "lane": _at(r, 2), "gone": _at(r, 3),
                   "why": ("reste",)} for r in stay]
        facts = {"all": len(rows), "stay": len(stay)}
        if len(stay) >= LEFT_REPEAT:
            return _row("rate", len(stay) / float(LEFT_REPEAT), "reste", events, **dict(facts, per={"reste": len(stay)}))
        return _row("egal" if stay else "tenu", events=events, **facts)

    def _objective(self, mes: dict, d: dict, done: dict) -> dict:
        """Comme pour tous, sauf les objectifs de l'autre côté de la carte pendant la lane : ils comptent pour l'équipe, pas contre toi."""
        rows = [r[:3] + ["inconnu"] + r[4:] if r[1] in self.OPPOSITE and r[0] < EARLY_END and r[3] in ("loin", "retard") else r
                for r in map(list, _rows(mes, "obj", 6))]
        return super()._objective(dict(mes, obj=rows), d, done)

    def claimed(self, done: dict) -> list[float]:
        return [e["t"] for e in done["lane"]["events"]] if done["lane"]["state"] == "rate" else []

    # ------------------------------------------------------------ les mots
    def _say_farm(self, row: dict, f: dict, foe: str) -> str:
        a, b = int(f["farm"][0]), int(f["farm"][1])
        text = "%s%s à %s, contre %d pour %s." % ("" if f["exact"] else "Environ ", _pl(a, "sbire", "sbires"), fmt_time(f["at"]), b, foe)
        if row["state"] == "rate":
            share = lambda v: "%d %%" % round(100 * v)                                                                     # noqa: E731
            more = {"mort": "%d fois, tu meurs en lane, et tes vagues passent sans toi." % f["n"],
                    "decale": "%d départs sans élimination te coûtent chacun environ une vague." % f["n"],
                    "base": "Tu rentres %d fois en base avant 14:00, contre %s." % tuple(f["backs"]) if f["backs"] else "",
                    "absent": "Tu passes moins de temps dans ta lane : %s, contre %s." % tuple(map(share, f["there"])) if f["there"] else "",
                    "rates": "" if not f["there"] else
                    "Tu passes moins de temps en lane (%s, contre %s), mais ça n'explique qu'environ %s." % (
                        *map(share, f["there"]), _pl(f["away"], "sbire", "sbires")) if f.get("away")
                    else "Tu passes autant de temps en lane : ces sbires étaient à ta portée." if abs(f["there"][0] - f["there"][1]) < THERE_LESS
                    else "Tu passes même plus de temps en lane (%s, contre %s)." % tuple(map(share, f["there"]))}
            return text + (" " + more[row["cause"]] if row["cause"] else "")
        if row["state"] == "tenu":
            return text
        return text + (" C'est proche." if a != b else "")

    def _say_lane(self, row: dict, f: dict, foe: str) -> str:
        a, b = f["mine"], f["theirs"]
        if row["state"] == "rate":
            more = {"gank": " %d fois, quelqu'un arrive d'ailleurs." % f["n"],
                    "avance": " %d fois, tu es de l'autre côté de la rivière quand quelqu'un arrive." % f["n"],
                    "duel": self.DUEL.format(foe=foe) % f["n"]}.get(row["cause"] or "", "")
            return "Tu meurs %d fois dans ta lane avant 14:00, %s %s.%s" % (a, foe, _times(b), more)
        if not a and not b:
            return "Personne ne meurt dans ta lane avant 14:00."
        if row["state"] == "tenu":
            return "%s %s dans la lane avant 14:00, toi %s." % (cap(foe), "meurt " + _times(b), _times(a)) if b else "Tu ne meurs pas dans ta lane avant 14:00."
        return "Avant 14:00, tu meurs %s dans ta lane, %s %s." % (_times(a), foe, _times(b))

    def _say_decale(self, row: dict, f: dict, foe: str) -> str:
        if row["state"] == "rate":
            text = "%s finissent sans élimination." % ("Tes %d départs" % f["all"] if f["bad"] == f["all"] else "%d de tes %d départs" % (f["bad"], f["all"]))
            more = {"adc": " %d fois, ton ADC tombe dans la lane pendant ce temps." % f["n"],
                    "sbires": " %d fois, tu y laisses au moins une vague d'écart." % f["n"], "mort": " %d fois, tu y meurs." % f["n"],
                    "long": " %d fois, tu restes au moins %d s hors de ta lane." % (f["n"], ROAM_LONG)}.get(row["cause"] or "", "")
            return text + more
        if row["state"] == "tenu":
            return "%s rapporte%s une élimination." % ("Tes %d départs" % f["all"] if f["paid"] == f["all"] else "%d de tes %d départs" % (
                f["paid"], f["all"]), "nt" if f["paid"] > 1 else "")
        if not f["paid"]:
            return "Aucun de tes %d départs ne rapporte une élimination." % f["all"]
        return "%s sur %d rapporte%s une élimination." % (_pl(f["paid"], "départ", "départs"), f["all"], "nt" if f["paid"] > 1 else "")

    def _say_suivre(self, row: dict, f: dict, foe: str) -> str:
        if row["state"] == "rate":
            return "%d fois, %s quitte la lane et un de tes alliés tombe. Tu n'y es pas." % (f["stay"], foe)
        if row["state"] == "egal":
            return "Une seule fois, %s fait tomber un allié ailleurs sans toi : c'est un moment, pas une habitude." % foe
        return "%s ne prend rien ailleurs avant 14:00 sans que tu sois là." % cap(foe)

    def moment(self, e: dict, foe: str | None = None) -> str:
        kind = e["kind"]
        if kind in Role.SCENES:
            return super().moment(e, foe)
        foe, at = self.foe_name(foe), fmt_time(e["t"])
        if kind == "chute":
            who = {"jungler": "leur jungler est là", "autre": "quelqu'un arrive d'une autre lane", "duel": "en duel contre %s" % foe,
                   "duo": "contre le duo d'en face"}.get(e["by"])
            more = [x for x in (who, "tu es après la rivière" if e["forward"] else None,
                                "environ %s po en poche" % _po(e["gold"]) if (e["gold"] or 0) >= avance.DEAD_GOLD else None) if x]
            return "%s, tu meurs dans ta lane%s." % (at, " : " + ", ".join(more[:2]) if more else "")
        where = LANE_AT.get(e.get("lane") or "", "hors de ta lane")
        if kind == "depart":
            cost = ", ton ADC tombe dans la lane" if e["mate"] else ", %s de moins %s au retour" % (_pl(int(e["cost"]), "sbire", "sbires"), _que(foe)) if (e["cost"] or 0) >= ROAM_COST else \
                ", environ %d s hors de ta lane" % e["dur"] if e["dur"] >= ROAM_LONG else ""
            return "%s, départ %s : %s%s." % (at, where, RESULT.get(e["result"], ""), cost)
        you = {"reste": "tu es dans ta lane", "base": "tu es en base"}.get(e["case"], "tu es ailleurs")
        left = ", parti depuis environ %d s" % e["gone"] if e.get("gone") and e["gone"] >= 10 else ""
        return "%s, %s est %s%s, un allié tombe : %s." % (at, foe, where, left, you)

    # ------------------------------------------------------------ la page
    def pairs(self, step: str, f: dict, analysis: dict, digest: dict, team: str | None) -> list[tuple]:
        share = lambda v: "%d %%" % round(100 * v)                                                            # noqa: E731
        if step == "farm":
            return [("Sbires et monstres à %s" % fmt_time(f["at"]), int(f["farm"][0]), int(f["farm"][1]))] + (
                [("Temps passé en lane avant 14:00", *map(share, f["there"]))] if f["there"] else []) + (
                [("Retours en base avant 14:00", *f["backs"])] if f["backs"] else [])
        if step == "lane":
            return [("Morts dans la lane avant 14:00", f["mine"], f["theirs"])]
        return super().pairs(step, f, analysis, digest, team)

    def level_with(self, step: str, f: dict) -> bool:
        if step == "decale":
            return f["paid"] > 0
        return step != "suivre" and super().level_with(step, f)

    def tone(self, e: dict) -> str:
        return "even" if e["kind"] == "depart" and e["result"] == "sans" and (e["cost"] or 0) < ROAM_COST else super().tone(e)


def _times(n: int) -> str:
    return "jamais" if not n else "une fois" if n == 1 else "%d fois" % n


