"""Ce qui vaut pour tous les rôles : rester en vie, garder son avance, être là pour l'objectif, et les mots pour le dire.

Un rôle est une classe qui part de `Role`. Il donne :

- ses étapes, dans l'ordre (`LADDER`), et qui les juge (`JUDGES`) ;
- ses textes : conseils, titres, constats ;
- ce que le résumé d'une partie garde pour lui (`measures`, et la forme de chaque liste dans `ONE` et `MANY`).

`axes.py` fait le reste, pareil pour tout le monde : choisir l'étape, la suivre de partie en partie, assembler la page.
Chaque étape se juge sur le résumé gardé de la partie (`mes`), jamais sur l'analyse entière.
"""
from __future__ import annotations

from .. import avance, saison
from ..conseils import LEVELS, STATE_AT, VERDICT, cap
from ..geo import fmt_time
from ..jungle import EARLY_END
from ..story import _join, _pl, _po, _que

SEVERITY_MAX = 3.0           # une ampleur de 1 : juste au seuil ; un écart énorme ne compte pas plus de trois fois
# Les morts
DEATHS_GAP, DEATHS_FEW, DEATHS_MANY = 2, 3, 6
TIMES = 2                    # une cause compte à partir de deux fois
DEATHS_SHARE = 0.25          # …et, pour tes morts, si elle en explique au moins une sur quatre : deux sur dix-sept ne disent rien
# L'avance
FOLLOW_UP = avance.FOLLOW_UP # ce que devient un avantage se regarde pendant trois minutes
LEAD = avance.AHEAD          # po d'avance à partir desquels tu es devant
MELT = 600.0                 # po perdus dans une descente pour une ampleur de 1
NO_ADVANTAGE = {"all": 0, "lost": 0, "dug": 0, "caused": 0, "peak": None, "descent": None, "by": "rendus", "behind": 0, "per": {}}
KEPT_MOST = 1 / 3.0          # « tenu » : un avantage rendu sur trois, pas plus
SCENE_NEAR = 15.0            # une scène à moins de 15 s montre cet instant
# Les objectifs
OBJECTIVES_LOST, OBJECTIVES_KNOWN, IN_PLACE = 2, 3, 2 / 3.0
OBJECTIVES_AHEAD, IN_PLACE_AHEAD = 2, 0.5            # nettement plus que l'autre équipe : en place une fois sur deux suffit
UNSEEN = ("trop_peu_vu", "trop_court", "coupe")


# ---------------------------------------------------------------------------
# L'état d'une étape, et la lecture du résumé
# ---------------------------------------------------------------------------

def _row(state: str, severity: float = 0.0, cause: str | None = None, events: list | None = None, why: str | None = None,
         causes: list | None = None, **facts) -> dict:
    events = sorted(events or [], key=lambda e: e["t"])
    return {"state": state, "severity": round(min(SEVERITY_MAX, severity), 2) if state == "rate" else 0.0, "cause": cause,
            "causes": causes if causes is not None else [cause] if cause else [],
            "times": [e["t"] for e in events if not cause or cause in e.get("why", (cause,))],
            "events": events, "why": why, "facts": facts}


def _mute(why: str) -> dict:
    return _row("muet", why=why)


def _rows(mes: dict, key: str, size: int) -> list[list]:
    """Les lignes lisibles d'une liste du résumé : assez longues, et datées."""
    rows = mes.get(key)
    return [r for r in (rows if isinstance(rows, (list, tuple)) else ()) if isinstance(r, (list, tuple)) and len(r) >= size
            and isinstance(r[0], (int, float)) and not isinstance(r[0], bool)]


def _at(values, i: int):
    return values[i] if isinstance(values, (list, tuple)) and len(values) > i else None


def _top(counts: dict, order) -> list[str]:
    """Les causes, la plus fréquente d'abord ; à égalité, l'ordre du tableau des conseils."""
    order = list(order)
    return sorted((c for c in counts if counts[c]), key=lambda c: (-counts[c], order.index(c)))


def _why(mes: dict, key: str) -> str | None:
    why = mes.get("why")
    return why.get(key) if isinstance(why, dict) else None


def _blocked(mes: dict) -> str | None:
    """Partie trop courte, capture coupée ou figée : les étapes 1 à 3 et 7 ne se mesurent pas."""
    why = _why(mes, "camps")
    return why if why in ("trop_court", "coupe") else None


def _ratio(pair) -> float | None:
    if not pair or None in pair or max(pair) <= 0:
        return None
    return (pair[0] - pair[1]) / float(max(pair))


def _back(mes: dict) -> list[list]:
    return [r for r in _rows(mes, "behind", 3) if r[1] == "reparti" and r[0] < EARLY_END]


def _far_behind(mes: dict, r: list) -> bool:
    """Celui d'en face était-il déjà devant quand tu prends cet avantage ? L'écart se creuse alors tout seul : ce n'est pas une
    avance que tu rends. Sans l'or de cet instant dans le résumé, on ne le dit que derrière à 14:00 et derrière à la fin."""
    if len(r) > 6 and r[6] is not None:
        return r[6] <= -LEAD
    lead, peak = mes.get("lead") or [None, None], mes.get("peak")
    return r[0] >= EARLY_END and None not in (_at(lead, 0), _at(lead, 1)) and max(lead[:2]) <= -LEAD and \
        (not peak or peak[0] < r[0])


def _block(analysis: dict, key: str, team: str | None) -> dict:
    block = analysis.get(key) if isinstance(analysis, dict) else None
    row = (block.get("teams") or {}).get(team) if isinstance(block, dict) else None
    return row if isinstance(row, dict) else {}


def _team(analysis: dict) -> str | None:
    me = analysis.get("me") if isinstance(analysis, dict) else None
    return me.get("team") if isinstance(me, dict) else None


def _control(digest: dict) -> tuple:
    wards = (digest.get("mes") or {}).get("wards")
    return _at(wards, 0), _at(wards, 1)


# ---------------------------------------------------------------------------
# Le rôle
# ---------------------------------------------------------------------------

class Role:
    #: nom du rôle dans les données, puis celui qui tient le même rôle en face, et le secteur de la conclusion
    role, foe, sector = "", "ton vis-à-vis", ""
    #: les étapes dans l'ordre : identifiant, nom à l'écran, question, onglet qui le prouve
    LADDER: tuple = ()
    #: (étape, méthode qui la juge). L'ordre du calcul n'est pas celui de l'échelle : une mort n'a qu'une étape, et elle
    #: revient d'abord à l'objectif manqué, puis à l'avantage rendu.
    JUDGES: tuple = ()
    #: CONSEILS[étape][cause] : une phrase par niveau, dans l'ordre de LEVELS. L'ordre des causes départage les égalités.
    CONSEILS: dict = {}
    #: le conseil d'une étape quand aucune cause ne ressort : la première ligne de son tableau. Pour l'avance, celle qui creuse.
    GENERAL: dict = {}
    #: le titre de l'axe : ce qu'il y a à faire, en quelques mots
    TITLES: dict = {}
    EVEN_TITLES: dict = {}
    #: à égalité sans qu'il y ait vraiment égalité
    UNEVEN_TITLES: dict = {}
    #: rien à corriger : ce qui est réussi, dit comme tel. Le conseil qui suit s'appelle `conseils.MORE`
    HELD_TITLES: dict = {}
    AHEAD_OBJECTIVES = "Ton équipe prend les objectifs, arrive plus tôt"
    #: ce qui va avec une avance rendue, dit comme un constat, puis à la suite d'un moment
    LOST_WITH: dict = {}
    THEN: dict = {}
    ADVANTAGE: dict = {}
    #: pourquoi une étape ne se mesure pas
    SILENT: dict = {}
    #: le genre de scène qui montre chaque genre d'événement
    SCENES = {"mort": "mort", "avantage": "avance", "pic": "pic", "objectif": "objectif"}
    ALONE = ("pic",)             # montrés seulement par une scène du même genre
    #: l'étape qui passe toujours devant une étape plus loin, même énorme ; celles trop petites pour devenir un travail à égalité
    SOLID: tuple = ()
    #: étape → causes prouvées par les chiffres comparés sous le constat : elles tiennent sans aucun fait daté
    BY_NUMBERS: dict = {}
    MINOR: tuple = ()
    #: la cause à utiliser quand deux étapes donneraient le même conseil
    OTHER: dict = {}
    #: la forme de ce que le résumé garde : des bornes, des mots permis ou un oui/non, case par case
    ONE: dict = {}
    #: les listes de listes : longueur la plus grande, cases, et celles sans lesquelles une ligne ne vaut rien
    MANY: dict = {}
    NEEDED: tuple = ("src",)      # sans elles, les mesures ne valent rien
    WHY_OF: tuple = ("or",)      # ce qui peut manquer, et les raisons possibles
    WHYS: tuple = ("rival_non_vu", "trop_peu_vu", "coupe", "trop_court", "sans_or", "sans_evenements")
    WARDS = "Le replay ne montre pas où sont les balises. On sait seulement que tu en as acheté %s de contrôle sur la partie."
    WARDS_UNKNOWN = "Le replay ne montre pas où sont les balises."
    REFERRAL = ""
    #: la story : le nom du farm, ce que devient un avantage rendu ({foe}, {que}), et le titre de l'écran où ton avance s'en va
    THINGS = "monstres"
    STORY_AFTER: dict = {}
    STORY_TURN: dict = {}
    UNSEEN_OF: dict = {}
    MONSTERS = "Sbires et monstres"
    FARM = "farm"                # le farm du rôle dans les chiffres de fin
    ELSEWHERE = "Presque toutes suivent un avantage ou font manquer un objectif."

    def __init__(self) -> None:
        self.STEPS = tuple(r[0] for r in self.LADDER)
        self.NAME = {r[0]: r[1] for r in self.LADDER}
        self.NUMBER = {r[0]: i + 1 for i, r in enumerate(self.LADDER)}
        self.TAB = {r[0]: r[3] for r in self.LADDER}

    def holds(self, digest) -> bool:
        """Cette partie a-t-elle été jouée dans ce rôle ?"""
        return isinstance(digest, dict) and digest.get("role") == self.role

    def block(self, analysis: dict, key: str, team: str | None) -> dict:
        """Une section mesurée pour ce rôle dans l'analyse entière : `measures` ou `advantage`, pour cette équipe."""
        return _block(analysis, key, team)

    def claimed(self, done: dict) -> list[float]:
        """Les heures des morts déjà comptées par une étape propre à ce rôle."""
        return []

    def measures(self, analysis: dict, me: str, team: str) -> dict | None:
        """Ce que le résumé garde pour juger les étapes, tiré de l'analyse entière."""
        raise NotImplementedError

    def states(self, mes: dict | None, digest: dict | None = None) -> dict:
        """{étape : {state, severity, cause, times…}}. `digest` : le résumé qui contient `mes` (morts, farm de fin, durée)."""
        d = digest if isinstance(digest, dict) else {}
        if d and not self.holds(d):
            return {s: _mute("role") for s in self.STEPS}
        if not isinstance(mes, dict):
            return {s: _mute("ancienne") for s in self.STEPS}
        out: dict = {}
        for step, judge in self.JUDGES:
            try:
                out[step] = getattr(self, judge)(mes, d, out)
            except (TypeError, ValueError, KeyError, IndexError, AttributeError, ZeroDivisionError):
                out[step] = _mute("illisible")
        return {s: out[s] for s in self.STEPS}

    def nudge(self, rows: dict) -> str | None:
        """À égalité partout : l'étape à montrer quand même, s'il y en a une qui donne une façon concrète de passer devant."""
        return None

    # ------------------------------------------------------------ les étapes communes
    def _objective(self, mes: dict, d: dict, _done: dict) -> dict:
        every = _rows(mes, "obj", 6)
        rows = [r for r in every if r[2] != 2]         # une larve chacun : ni pris, ni perdu
        known = [r for r in rows if r[3] in ("mort", "place", "retard", "loin")]
        if len(known) < 2:
            return _mute("sans_evenements" if _why(mes, "or") == "sans_evenements" else "peu_objectifs")
        lost, taken = [r for r in known if not r[2]], sum(1 for r in rows if r[2])
        against = len(rows) - taken
        bad = [r for r in lost if r[3] != "place"]
        fewer = [r for r in lost if r[3] == "place" and r[4] is not None and r[5] is not None and r[4] < r[5]]
        equal = [r for r in lost if r[3] == "place" and r not in fewer]
        counts = {k: sum(1 for r in bad if r[3] == k) for k in ("mort", "retard", "loin")}
        counts.update(inferieur=len(fewer), place_perdu=len(equal))
        there = sum(1 for r in known if r[3] == "place")
        label = lambda r: "place_perdu" if r in equal else "inferieur" if r in fewer else r[3]                 # noqa: E731
        events = [{"t": r[0], "kind": "objectif", "type": r[1], "state": r[3], "ours": bool(r[2]), "us": r[4], "them": r[5],
                   "died": _at(r, 6), "why": (label(r),)} for r in lost]
        ahead = taken >= against + OBJECTIVES_AHEAD
        facts = {"known": len(known), "lost": against, "taken": taken, "there": there, "bad": len(bad), "per": counts, "ahead": ahead,
                 "shared": len(every) - len(rows),
                 "first": {label(r): [r[1], r[0], r[3]] for r in reversed(lost)}}
        proven = _top(counts, self.CONSEILS["objectif"])
        if len(bad) >= OBJECTIVES_LOST and 2 * len(bad) >= len(lost):
            if max(counts.values()) < TIMES:           # une raison différente chaque fois : aucune ne donne le titre
                return _row("rate", len(bad) / float(OBJECTIVES_LOST), None, [e for e in events if e["state"] != "place"], causes=[], **facts)
            return _row("rate", len(bad) / float(OBJECTIVES_LOST), proven[0], events, causes=proven, **facts)
        if len(known) >= OBJECTIVES_KNOWN and there >= (IN_PLACE_AHEAD if ahead else IN_PLACE) * len(known) - 1e-9 and taken >= against:
            return _row("tenu", **facts)
        # Là, et perdu quand même : ce n'est pas « à travailler », mais le conseil n'est pas le même que pour un retard.
        held = [c for c in proven if c in ("inferieur", "place_perdu") and counts[c] >= TIMES]
        return _row("egal", 0, held[0] if held else None, events, causes=held, **facts)

    def _kept(self, mes: dict, d: dict, _done: dict) -> dict:
        every, back = _rows(mes, "adv", 4), _back(mes)
        rows = [r for r in every if not _far_behind(mes, r)]
        lost = [r for r in rows if r[2] == "rendu"]
        dug = sum(1 for r in rows if r[2] == "creuse")
        known = [r for r in rows if r[2] in ("creuse", "garde", "rendu")]
        # L'autre jungler est passé derrière : ce retour est déjà compté dans « pister », on y renvoie seulement.
        behind = [r for r in lost if r[3] in (None, "inconnue", "suivi") and any(r[0] <= b[0] <= r[0] + FOLLOW_UP for b in back)]
        caused = [r for r in lost if r[3] in self.LOST_WITH]
        dead = [x[0] for x in d.get("deaths") or [] if d.get("exact")]
        events = [{"t": r[0], "kind": "avantage", "from": r[1], "verdict": r[2], "cause": r[3] if r in caused else None,
                   "delta": _at(r, 4), "weight": max(0, -(_at(r, 4) or 0)), "costly": bool(_at(r, 5)),
                   "died": next((t for t in dead if r[0] < t <= r[0] + FOLLOW_UP), None),
                   "why": (r[3],) if r in caused else ("inconnue",) if r in lost else ()} for r in rows]
        peak, fall = _at([mes.get("peak")], 0), mes.get("descent")
        peak = peak if isinstance(peak, (list, tuple)) and len(peak) >= 4 and (peak[1] or 0) >= LEAD else None
        fall = fall if isinstance(fall, (list, tuple)) and len(fall) >= 5 and fall[2] >= LEAD and 2 * fall[3] <= fall[2] else None
        if peak:
            events.append({"t": peak[0], "kind": "pic", "gold": peak[1], "until": fall[1] if fall else None,
                           "left": fall[3] if fall else None, "weight": fall[2] - fall[3] if fall else 0,
                           "why": (fall[4],) if fall and fall[4] in self.LOST_WITH else ()})
        facts = {"all": len(rows), "lost": len(lost), "dug": dug, "caused": len(caused), "peak": list(peak) if peak else None,
                 "descent": list(fall) if fall else None, "by": "rendus", "behind": len(behind),
                 "per": {c: sum(1 for r in caused if r[3] == c) for c in self.LOST_WITH}}
        melted = bool(fall and fall[4] in self.LOST_WITH)
        often = len(caused) >= TIMES and 2 * len(caused) >= len(rows)
        if often or melted:
            by_list, by_fall = len(caused) / 2.0 if often else 0.0, (fall[2] - fall[3]) / MELT if melted else 0.0
            counts = dict(facts["per"]) if often else {}
            facts["by"] = "rendus" if often and by_list >= by_fall else "descente"
            if melted and (counts.get(fall[4]) or facts["by"] == "descente"):
                counts[fall[4]] = counts.get(fall[4], 0) + 1
            proven = _top(counts, self.CONSEILS["avance"])
            if facts["by"] == "descente":              # la phrase raconte la descente : sa cause d'abord
                proven = [fall[4]] + [c for c in proven if c != fall[4]]
            return _row("rate", max(1.0, by_list, by_fall), proven[0], events, causes=proven,
                        **facts)
        if not rows:
            unknown = _at(mes.get("src"), 0) == "none" or _why(mes, "or") == "sans_evenements"
            return _mute("deja_derriere" if every else "sans_evenements" if unknown else "sans_avantage")
        if len(known) < 2:
            return _mute("un_avantage")
        if 2 * dug >= len(rows) and len(lost) <= KEPT_MOST * len(rows) + 1e-9:
            return _row("tenu", events=events, **facts)
        lone = len(lost) - len(caused) - len(behind)
        if fall or (lone >= TIMES and 2 * len(lost) >= len(rows)):
            return _row("egal", 0, "inconnue", events, **dict(facts, by="descente" if fall else "rendus"))
        return _row("egal", events=events, **facts)

    def _alive(self, mes: dict, d: dict, done: dict) -> dict:
        pair = (d.get("axes") or {}).get("survival")
        if not pair or None in pair:
            return _mute("sans_morts")
        mine, theirs = int(pair[0]), int(pair[1])
        rows = [r for r in d.get("deaths") or [] if len(r) >= 5] if d.get("exact") and not d.get("cut") else None
        # Une mort n'a qu'une étape : l'objectif manqué d'abord, puis l'avantage rendu, si ces étapes-là sont à travailler.
        taken = list(self.claimed(done))
        if done["objectif"]["state"] == "rate":
            taken += [e["died"] for e in done["objectif"]["events"] if e["state"] == "mort" and e["died"] is not None]
        after = [e["t"] for e in done["avance"]["events"] if e["kind"] == "avantage" and e["verdict"] == "rendu"] \
            if done["avance"]["state"] == "rate" else []
        own = [r for r in rows or [] if not any(abs(r[0] - t) <= 2 for t in taken)
               and not any(t < r[0] <= t + FOLLOW_UP for t in after)]
        # L'or en poche, au dernier relevé avant la mort. Connue sans montant : tu es passé par la base entre-temps, on ne dit rien.
        # Les oublis du résumé ne servent que pour une mort que les mesures ne connaissent pas.
        gold = {round(r[0]): r[1] for r in _rows(mes, "deaths", 2)}
        rich = lambda t: (gold[round(t)] or 0) >= 1000 if round(t) in gold else any(                                  # noqa: E731
            abs(u - t) <= 1 for u in d.get("unspent") or [])
        events = [{"t": r[0], "kind": "mort", "alone": r[2], "tower": r[3], "first": r[4], "gold": rich(r[0]),
                   "weight": gold.get(round(r[0])) or (1000 if rich(r[0]) else 0),
                   "why": tuple(c for c, ok in (("seul", r[2]), ("tourelle", r[3]), ("or", rich(r[0])), ("premier", r[4])) if ok)}
                  for r in own]
        facts = {"mine": mine, "theirs": theirs, "elsewhere": False}
        if mine - theirs >= DEATHS_GAP and mine > DEATHS_FEW:
            if rows is not None and len(rows) >= mine and len(own) < TIMES:
                return _row("egal", events=events, **dict(facts, elsewhere=True))
            counts = {c: sum(1 for e in events if c in e["why"]) for c in self.CONSEILS["vie"]}
            proven = _top({c: n for c, n in counts.items() if n >= TIMES and n >= DEATHS_SHARE * mine}, self.CONSEILS["vie"])
            cause = proven[0] if proven else None
            return _row("rate", (mine - theirs) / float(DEATHS_GAP), cause, events, causes=proven,
                        **dict(facts, per=counts))
        good = theirs - mine >= DEATHS_GAP and mine < DEATHS_MANY
        return _row("tenu" if good else "egal", events=events, **facts)

    # ------------------------------------------------------------ les mots
    def foe_name(self, name: str | None) -> str:
        return name or self.foe

    def advice(self, step: str, cause: str | None, level: str) -> str:
        """Le conseil d'une cause à ce niveau. Cause inconnue ou absente : le conseil général de l'étape."""
        rows = self.CONSEILS[step].get(cause or "") or self.CONSEILS[step][self.GENERAL[step]]
        return rows[LEVELS.index(level) if level in LEVELS else 0]

    def title(self, step: str, cause: str | None, state: str, facts: dict | None = None) -> str:
        if state == "egal" and not cause:
            f = facts or {}
            uneven = self.uneven(step, f)
            if step == "objectif" and f.get("ahead"):
                return self.AHEAD_OBJECTIVES
            return self.UNEVEN_TITLES[step] if uneven else self.EVEN_TITLES[step]
        return self.TITLES[step].get(cause) or self.TITLES[step][None]

    def silent(self, step: str, why: str | None, foe: str | None) -> str:
        if why == "rival_non_vu":
            return "%s n'est pas assez visible sur la minimap de cette partie : on ne dit rien de son %s." % (
                cap(self.foe_name(foe)), self.UNSEEN_OF.get(step, "trajet"))
        return self.SILENT.get(why or "", self.SILENT["illisible"]).format(foe=self.foe_name(foe))

    def say(self, step: str, row: dict, foe: str | None = None, win: bool | None = None) -> str:
        """`row` : l'état rendu par `axes.states`. `win` : pour une avance rendue dans une partie gagnée."""
        if row["state"] == "muet":
            return self.silent(step, row.get("why"), foe)
        f = row["facts"]
        f = dict(f, n=(f.get("per") or {}).get(row["cause"], 0))       # combien de fois cette cause-là est vue
        foe = self.foe_name(foe)
        return self._say_avance(row, f, foe, win) if step == "avance" else getattr(self, "_say_" + step)(row, f, foe)

    def _say_vie(self, row: dict, f: dict, foe: str) -> str:
        a, b = f["mine"], f["theirs"]
        end = "contre %s pour %s" % (b or "aucune", foe)
        if row["state"] == "rate":
            more = {"seul": ", dont %d sans allié à côté" % f["n"], "tourelle": ", dont %d sous leurs tourelles" % f["n"],
                    "or": ", dont %d avec au moins 1\u202f000 po en poche" % f["n"],
                    "premier": ", dont %d en tombant avant les autres" % f["n"]}.get(row["cause"] or "", "")
            return "%s, %s%s." % (_deaths(a), end, more)
        if row["state"] == "tenu":
            return "%s%s, %s." % (_deaths(a), " seulement" if a else "", end)
        if f["elsewhere"]:
            return "%s, %s. %s" % (_deaths(a), end, self.ELSEWHERE)
        return "Autant de morts %s : %d." % (_que(foe), a) if a == b else "%s, %s." % (_deaths(a), end)

    def _say_avance(self, row: dict, f: dict, foe: str, win: bool | None = None) -> str:
        lead = _descent_text(f, foe) if f["descent"] else None
        lone = bool(f["peak"] and f["peak"][3])        # toi devant, ton équipe non
        if row["state"] == "rate":
            when = self.LOST_WITH.get(row["cause"] or "")
            if _melts(row, f):
                return _descent_text(f, foe, lone) + (" : %s." % when if when else ".")
            text = "%s sont rendus dans les 3 minutes." % _of(f["lost"], f["all"], "avantages")
            if win:
                text = "Même en gagnant, %s%s" % (text[0].lower(), text[1:])
            if when:
                often = "À chaque fois" if f["n"] >= f["lost"] else "Le plus souvent" if 2 * f["n"] > f["lost"] else \
                    "%d fois" % f["n"] if f["n"] > 1 else "Une fois"
                text += " %s, %s." % (often, when)
            return (carry(f["peak"]) + " " if lone else "") + text
        if row["state"] == "tenu":
            return "Sur %s, %s et %s." % (_pl(f["all"], "avantage pris", "avantages pris"),
                                          "%d creusé%s" % (f["dug"], "s" if f["dug"] > 1 else "") if f["dug"] else "aucun creusé",
                                          "%d rendu%s" % (f["lost"], "s" if f["lost"] > 1 else "") if f["lost"] else "aucun rendu")
        if row["cause"] == "inconnue":
            return lead + ", sans cause nette." if f["by"] == "descente" and lead else \
                "%s repartent dans les 3 minutes, sans cause nette." % _of(f["lost"], f["all"], "avantages")
        if 3 * f["lost"] > f["all"]:
            return "%s sur %d repart%s dans les 3 minutes : pas assez pour en faire une habitude." % (
                _pl(f["lost"], "avantage", "avantages"), f["all"], "" if f["lost"] < 2 else "ent")
        return "Tu prends l'avantage et tu le gardes, tu ne le creuses pas encore."

    def _say_objectif(self, row: dict, f: dict, foe: str) -> str:
        if row["state"] == "rate":
            if max(f["per"].values()) < 2:
                return "%s objectifs perdus : tu n'étais pas en place à temps, chaque fois pour une autre raison." % (
                    "Les %d" % f["lost"] if f["bad"] == f["lost"] else "%d des %d" % (f["bad"], f["lost"]))
            kind, t, state = f["first"][row["cause"]]
            now = {"inferieur": "tu y étais, avec une personne de moins",
                   "place_perdu": "tu étais en place, et c'est perdu quand même"}
            what = now.get(row["cause"] or "") or STATE_AT[state]
            return "%s de %s : %s. C'est le cas pour %s objectifs perdus." % (
                cap(saison.objective(kind)["court"]), fmt_time(t), what,
                "les %d" % f["n"] if f["n"] == f["lost"] else "%d des %d" % (f["n"], f["lost"]))
        if f.get("ahead"):
            score = "%s pour ton équipe, %s pour l'autre." % (_pl(f["taken"], "objectif", "objectifs"), f["lost"] or "aucun")
            if f.get("shared"):
                score = score[:-1] + ", des larves partagées."
            return score + (" Tu es en place à temps pour %d sur %d." % (f["there"], f["known"]) if row["state"] == "tenu" else
                            " Mais tu n'es en place à temps que pour %d sur %d." % (f["there"], f["known"]) if f["there"] else
                            " Mais tu n'es jamais en place à temps.")
        if row["state"] == "tenu":
            return "En place pour %d des %d objectifs." % (f["there"], f["known"])
        if row["cause"] == "place_perdu":
            return "%d objectifs perdus alors que tu étais en place, en vie et à égalité." % f["n"]
        if row["cause"] == "inferieur":
            return "%d objectifs perdus alors que tu étais là, avec une personne de moins en vie." % f["n"]
        if f["taken"] == f["lost"]:
            return "%s chacun. Pour prendre le prochain, sois sur place une minute avant." % _pl(f["taken"], "objectif", "objectifs")
        return "%s pour ton équipe, %d pour l'autre. Pour prendre le prochain, sois sur place une minute avant." % (
            _pl(f["taken"], "objectif", "objectifs") if f["taken"] else "Aucun objectif", f["lost"])

    def moment(self, e: dict, foe: str | None = None) -> str:
        """`e` : un événement daté de `axes.states` (sa clé `kind` dit lequel), complété si possible par l'analyse."""
        at, kind = fmt_time(e["t"]), e["kind"]
        if kind == "mort":
            parts = [say for ok, say in ((e.get("alone"), "sans allié à côté"), (e.get("tower"), "sous leur tourelle"),
                                         (e.get("gold"), "avec au moins 1\u202f000 po en poche"),
                                         (e.get("first"), "avant les autres")) if ok]
            return "%s, tu meurs%s." % (at, " : " + _join(parts[:2]) if parts else "")
        if kind == "avantage":
            what = e.get("label") or self.ADVANTAGE.get(e["from"], "avantage")
            then = {"mort_or": "tu meurs%s avec ton or en poche", "mort": "tu meurs%s"}.get(e["cause"] or "")
            if then:
                then = then % (" à " + fmt_time(e["died"]) if e.get("died") else " dans les 3 minutes")
            then = then or self.THEN.get(e["cause"] or "")
            verdict = "avantage " + VERDICT[e["verdict"]] if e["verdict"] != "inconnu" else VERDICT["inconnu"]
            return "%s, %s : %s." % (at, what, then or verdict)
        if kind == "pic":
            text = "%s, ton plus haut : +%s po" % (at, _po(e["gold"]))
            return text + (", %s à %s." % ("il en reste %s" % _po(e["left"]) if e["left"] > 0 else "plus rien", fmt_time(e["until"]))
                           if e.get("until") else ".")
        what = saison.objective(e["type"])["court"]
        say = "tu étais là, à %d contre %d" % (e["us"], e["them"]) if e["state"] == "place" and e["us"] is not None \
            and e["them"] is not None and e["us"] < e["them"] else STATE_AT[e["state"]]
        return "%s, %s %s : %s." % (at, what, "pour ton équipe" if e["ours"] else "pour l'autre équipe", say)

    # ------------------------------------------------------------ la page
    def enrich(self, e: dict, analysis: dict, team: str | None) -> dict:
        """Les détails que le résumé ne garde pas : par exemple le lieu d'un doublé."""
        e = dict(e)
        if e["kind"] == "avantage":
            row = next((r for r in self.block(analysis, "advantage", team).get("list") or []
                        if abs(r.get("t1", -99) - e["t"]) <= 1 and r.get("from") == e["from"]), None)
            e["label"] = (row or {}).get("label")
        return e

    def scene(self, analysis: dict, step: str, e: dict) -> str | None:
        """La scène de cet instant : la plus proche, d'abord parmi celles du même genre."""
        block, want = analysis.get("scenes") if isinstance(analysis, dict) else None, self.SCENES[e["kind"]]
        rows = [s for s in (block.get("list") if isinstance(block, dict) else None) or []
                if isinstance(s, dict) and isinstance(s.get("t"), (int, float)) and abs(s["t"] - e["t"]) <= SCENE_NEAR]
        if e["kind"] in self.ALONE:
            rows = [s for s in rows if s.get("kind") == e["kind"]]
        return min(rows, key=lambda s: (s.get("kind") != want, step not in (s.get("steps") or []),
                                        abs(s["t"] - e["t"])))["id"] if rows else None

    def shown(self, step: str, row: dict, analysis: dict, team: str | None) -> list[dict]:
        """Les événements qui montrent cette étape, avant le tri."""
        return [e for e in row["events"] if not row["cause"] or row["cause"] in e.get("why", (row["cause"],))]

    def events(self, step: str, row: dict, analysis: dict, team: str | None) -> list[dict]:
        """Un à trois événements, dans l'ordre de l'heure : ceux de la cause. S'il y en a trop, d'abord ceux qui ont une scène à
        montrer, puis les plus lourds."""
        cause = row["cause"]
        order = lambda e: (self.scene(analysis, step, e) is None, -e.get("weight", 0), e["t"])                        # noqa: E731
        rows = self.shown(step, row, analysis, team)
        if step == "avance":
            if row["state"] == "rate":                 # chaque avantage rendu dit sa propre cause : la principale d'abord
                rows += [e for e in row["events"] if e["kind"] == "avantage" and e["cause"] and e not in rows]
            elif not cause:                            # rien n'est à travailler : les avantages pris, sans insister
                rows = [e for e in rows if e["kind"] == "avantage" and e["verdict"] != "inconnu"]
            first = [e for e in row["events"] if e["kind"] == "pic"
                     and row["state"] == "rate" and (row["facts"]["by"] == "descente" or row["facts"]["peak"][3])]
            rows = first + sorted((e for e in rows if e["kind"] != "pic" or not first),
                                  key=lambda e: (bool(cause) and cause not in e["why"],) + order(e))
        else:
            if step == "objectif" and row["state"] == "rate" and len(rows) < 2:      # une raison différente chaque fois : toutes
                rows += [e for e in row["events"] if e["state"] != "place" and e not in rows]
            rows = sorted(rows, key=order)
        return sorted(rows[:3], key=lambda e: e["t"])

    def compare(self, step: str, row: dict, analysis: dict, digest: dict, team: str | None) -> list[dict]:
        """Les chiffres face à face sous le constat. Un chiffre inconnu des deux côtés ne se montre pas."""
        out = [] if not row["facts"] else self.pairs(step, row["facts"], analysis, digest, team)
        return [{"label": label, "me": "–" if me is None else str(me), "rival": "–" if rival is None else str(rival)}
                for label, me, rival in out if me is not None or rival is not None]

    def pairs(self, step: str, f: dict, analysis: dict, digest: dict, team: str | None) -> list[tuple]:
        if step == "vie":
            return [("Morts", f["mine"], f["theirs"])]
        if step == "avance" and f["descent"]:
            fall = self.block(analysis, "advantage", team).get("descent") or {}
            when = ", de %s à %s" % (fmt_time(f["descent"][0]), fmt_time(f["descent"][1]))
            return [(label + when, (fall.get(key) or {}).get("me"), (fall.get(key) or {}).get("rival"))
                    for key, label in (("cs", self.MONSTERS), ("per_min", "Or par minute"), ("kills", "Éliminations"))]
        if step == "objectif":
            return [("Objectifs, ton équipe puis l'autre", f["taken"], f["lost"]),
                    ("Balises de contrôle achetées", *_control(digest))]
        return []

    def note(self, step: str, row: dict, digest: dict) -> str | None:
        if step == "objectif" and row["cause"] == "place_perdu":
            n = _control(digest)[0]
            return self.WARDS_UNKNOWN if n is None else self.WARDS % n
        if step == "avance" and row["facts"].get("behind"):
            return self.REFERRAL
        return None

    def level_with(self, step: str, f: dict) -> bool:
        """Vraiment à égalité avec celui d'en face, ou seulement « rien de net » ? La phrase « ça tient ton rang » en dépend."""
        if step == "vie":
            return abs(f["mine"] - f["theirs"]) < DEATHS_GAP
        if step == "objectif":
            return abs(f["lost"] - f["taken"]) < OBJECTIVES_AHEAD
        return True

    def uneven(self, step: str, f: dict) -> bool:
        """Rien de net, mais pas vraiment à égalité : le titre ne dit pas « à égalité »."""
        return abs(f.get("mine", 0) - f.get("theirs", 0)) > 1 if step == "vie" else \
            f.get("lost", 0) > f.get("taken", 0) + 1 if step == "objectif" else False

    def tone(self, e: dict) -> str:
        if e["kind"] == "avantage":
            return {"creuse": "good", "rendu": "bad"}.get(e["verdict"], "even")
        if e["kind"] == "pic":
            return "bad" if e.get("until") else "good"
        return "bad"


# ---------------------------------------------------------------------------
# Petits morceaux de phrases
# ---------------------------------------------------------------------------

def _deaths(n: int) -> str:
    return _pl(n, "mort", "morts") if n else "Aucune mort"


def _of(n: int, whole: int, many: str) -> str:
    """« Tes 3 avantages » si tous y passent, sinon « 3 avantages sur 5 »."""
    return "Tes %d %s" % (n, many) if n == whole else "%d %s sur %d" % (n, many, whole)


def _melts(row: dict, f: dict) -> bool:
    """La phrase raconte la descente après ton plus haut, et non la liste des avantages rendus."""
    return bool(f["descent"]) and f["by"] == "descente" and row["cause"] in (None, "inconnue", f["descent"][4])


def _descent_text(f: dict, foe: str, lone: bool = False) -> str:
    t0, t1, g0, g1 = f["descent"][:4]
    team = " et ton équipe est %s : c'est toi qui donnes le rythme" % _team_is(f["peak"]) if lone else ""
    return "À %s, tu as %s po d'avance sur %s%s. À %s, %s" % (
        fmt_time(t0), _po(g0), foe, team, fmt_time(t1), "il en reste %s" % _po(g1) if g1 > 0 else "il n'en reste rien")


def carry(peak: list) -> str:
    """Toi devant, ton équipe non : c'est le moment où tu peux donner le rythme."""
    return "À %s, tu es devant et ton équipe est %s : c'est toi qui donnes le rythme." % (
        fmt_time(peak[0]), _team_is(peak))


def _team_is(peak: list) -> str:
    return "derrière" if (peak[2] or 0) <= -1000 else "à égalité"
