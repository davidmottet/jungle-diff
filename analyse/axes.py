"""L'axe à travailler : le seul endroit qui choisit quoi montrer, pour une partie et de partie en partie.

Sept étapes, toujours dans le même ordre (`conseils.LADDER`). Pour chaque partie :

- `states` donne l'état de chaque étape : `tenu`, `egal`, `rate` (à travailler) ou `muet` (pas mesurable) ;
- `choose` en retient une, deux au plus ;
- `follow`, `trend`, `ladder` et `streak` regardent les parties d'avant ;
- `verdict` dit comment la partie s'est jouée, et `build` assemble tout pour la page.

Une étape se juge sur le résumé gardé de la partie (`mes`, et les chiffres de fin du même résumé), jamais sur l'analyse
entière : la partie du jour et les anciennes passent donc par la même règle. L'analyse ne sert qu'à mieux dire les moments.

L'idée de départ : à égalité avec l'autre jungler, on tient son rang, on ne monte pas. Il faut prendre une avance,
l'encaisser, recommencer. « À égalité » n'est donc jamais présenté comme une réussite.

Rien n'est enregistré : tout se recalcule en rejouant les parties dans l'ordre. Bibliothèque standard seulement.
"""
from __future__ import annotations

from . import avance, conseils, geo, mesures, style
from .conseils import LEVELS, NAME, NUMBER, STEPS, TAB
from .geo import fmt_time
from .jungle import EARLY_END
from .lineup import SECTOR_WHERE
from .story import _pl

VERSION = 1
AGAIN = 3                    # parties à revoir, sur la page de style
SEVERITY_MAX = 3.0           # une ampleur de 1 : juste au seuil ; un écart énorme ne compte pas plus de trois fois

# Étape 1 : le premier tour (secondes d'écart avec l'autre jungler)
CLEAR_SAME = 10              # la mesure est juste à 3 à 5 s près : en dessous de 10 s, c'est la même vitesse
CLEAR_BEHIND = 15            # à peu près un camp
CLEAR_UNDONE = 1.5           # ampleur, quand l'autre a ses six camps à 4:00 et pas toi
HOLE = 12                    # un trajet plus long que ça entre deux camps est un trou
SLOW = 1.2                   # des camps 1,2 fois plus longs que les siens
# Étape 2 : les camps
FARM_GAP = 0.15              # écart de monstres
STAND_LESS, STAND_MORE = 0.85, 1.15          # part du temps où tes camps attendent, face à la sienne
IDLE_LEAST, IDLE_TIMES = 25, 2
BACK_CAMPS, BACK_TIMES = 2, 2
CAMP_GANKS = 3               # passages sans élimination pendant que des camps attendent
ONE_SOURCE = 1.5             # farm de fin seul, sans rien pour confirmer : l'ampleur ne va pas plus haut
# Étape 3 : les passages en lane avant 14:00
GANKS_LEAST = 3
GANKS_BAD = 0.6              # part de passages sans élimination ou où tu meurs
GANKS_PAID = 0.5
GANK_UP = 2                  # camps qui attendent quand tu entres en lane
GANK_LONG = 25
# Étape 4 : les morts
DEATHS_GAP, DEATHS_FEW, DEATHS_MANY = 2, 3, 6
TIMES = 2                    # une cause compte à partir de deux fois
# Étape 5 : l'avance
FOLLOW_UP = avance.FOLLOW_UP # ce que devient un avantage se regarde pendant trois minutes
LEAD = avance.AHEAD          # po d'avance à partir desquels tu es devant
MELT = 600.0                 # po perdus dans une descente pour une ampleur de 1
NO_ADVANTAGE = {"all": 0, "lost": 0, "dug": 0, "caused": 0, "peak": None, "descent": None, "by": "rendus", "behind": 0, "per": {}}
KEPT_MOST = 1 / 3.0          # « tenu » : un avantage rendu sur trois, pas plus
# Étape 6 : les objectifs
OBJECTIVES_LOST, OBJECTIVES_KNOWN, IN_PLACE = 2, 3, 2 / 3.0
OBJECTIVES_AHEAD, IN_PLACE_AHEAD = 2, 0.5            # nettement plus que l'autre équipe : en place une fois sur deux suffit
# Étape 7 : l'autre jungler
RIVAL_SEEN = mesures.RIVAL_SEEN
BACK_REPEAT = 2

# Le choix
FLAGRANT, FLAGRANT_RATIO, FLAGRANT_TIMES = 2.0, 1.5, 2
# De partie en partie
WINDOW = 10                  # les dix dernières parties
JOB_MEASURED, JOB_HITS, JOB_SHARE = 3, 2, 0.4        # « ça revient » : 2 fois et 40 % des parties où ça se mesure
JOB_MORE = 0.3               # une étape plus haute passe devant si tu la rates dans 30 points de parties de plus
GOAL_STREAK, GOAL_TRIES, GOAL_BLIND = 3, 6, 3        # acquis ; on change de conseil ; on change d'étape
LEVEL_GAMES, LEVEL_LOW, LEVEL_MID = 5, 0.5, 1 / 3.0
TREND_LEAST = 5              # parties d'avant, pour comparer
STREAK_LOSSES, STREAK_EVEN = 3, 2
GOLD_GAP = 500               # po à 14:00 : devant ou derrière l'autre jungler
END_GAP = 0.05               # à la fin : 5 % de l'or
LAST_MINUTES = 120.0
LED_LEAST = 180.0            # « tu étais devant » : au moins trois minutes de suite
TEAM_LEAD = avance.TEAM_AHEAD             # po d'écart entre les équipes

RANK_LEVEL = {"iron": "debuter", "bronze": "debuter", "silver": "debuter", "gold": "consolider", "platinum": "consolider",
              "emerald": "consolider", "diamond": "pro", "master": "pro"}
UNSEEN = ("trop_peu_vu", "trop_court", "coupe")


# ---------------------------------------------------------------------------
# Les sept étapes d'une partie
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


def states(mes: dict | None, digest: dict | None = None) -> dict:
    """{étape : {state, severity, cause, times…}}. `digest` : le résumé qui contient `mes` (morts, farm de fin, durée)."""
    d = digest if isinstance(digest, dict) else {}
    if d and d.get("jungle") is not True:
        return {s: _mute("role") for s in STEPS}
    if not isinstance(mes, dict):
        return {s: _mute("ancienne") for s in STEPS}
    out: dict = {}
    # L'ordre du calcul n'est pas celui de l'échelle : une mort n'a qu'une étape, et ces deux-là passent avant « vie ».
    for step, judge in (("clear", _clear), ("camps", _camps), ("pister", _track), ("ganks", _ganks),
                        ("objectif", _objective), ("avance", _advantage), ("vie", _alive)):
        try:
            out[step] = judge(mes, d, out)
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, ZeroDivisionError):
            out[step] = _mute("illisible")
    return {s: out[s] for s in STEPS}


def _why(mes: dict, key: str) -> str | None:
    why = mes.get("why")
    return why.get(key) if isinstance(why, dict) else None


def _blocked(mes: dict) -> str | None:
    """Partie trop courte, capture coupée ou figée : les étapes 1 à 3 et 7 ne se mesurent pas."""
    why = _why(mes, "camps")
    return why if why in ("trop_court", "coupe") else None


def _clear(mes: dict, d: dict, _done: dict) -> dict:
    row = mes.get("clear")
    if _blocked(mes) or not row:
        return _mute(_blocked(mes) or "trop_peu_vu")
    end, count, done, r_end, r_count, r_done, gap, hole, stopped, at, mine, theirs = (list(row) + [None] * 12)[:12]
    told = _why(mes, "clear")                      # pourquoi les deux tours ne se comparent pas
    if stopped == "capture" or told == "coupe":
        return _mute("coupe")
    if end is None or count is None:
        return _mute("trop_peu_vu")
    facts = {"end": end, "count": count, "rival_count": r_count, "rival_done": r_done, "gap": gap, "hole": hole,
             "stopped": stopped, "rival_end": r_end, "late": False, "at": at if count != r_count else None}
    event = [{"t": end, "kind": "clear", "gap": gap, "count": count, "at": facts["at"]}]
    # Ton icône trop peu vue : un tour qui paraît incomplet ne prouve rien.
    if gap is None and (told or _why(mes, "camps")) in UNSEEN:
        return _mute(told or _why(mes, "camps"))
    # Devant au même camp : s'arrêter là est un choix, pas un tour raté. Mourir avant la fin, si.
    ahead = gap is not None and gap <= -CLEAR_SAME and not (stopped == "mort" and count < mesures.FULL)
    late = done is False and r_done is True and not ahead and (gap is not None or abs(count - (r_count or 0)) > 1)
    behind = gap is not None and gap >= CLEAR_BEHIND
    if behind or late:
        facts["late"] = not behind
        paid = any(r[2] in ("elimination", "assistance", "echange") and r[0] <= end + 60 for r in _rows(mes, "ganks", 5))
        slow = mine is not None and theirs is not None and hole is not None and hole <= HOLE and mine > SLOW * theirs
        proven = [c for c, ok in (
            ("mort_avant", stopped == "mort" and count < mesures.FULL),
            ("interrompu", stopped in ("lane", "combat") and count < mesures.FULL and not paid),
            ("trou", hole is not None and hole > HOLE),
            ("lent", slow)) if ok]
        return _row("rate", max(gap / float(CLEAR_BEHIND) if behind else 0.0, CLEAR_UNDONE if late else 0.0),
                    proven[0] if proven else None, event, causes=proven, **facts)
    if gap is None:
        unseen = r_end is None or told == "rival_non_vu"
        if done and (unseen or r_done is False):   # l'autre pas assez vu : on ne dit rien de son tour, seulement du tien
            return _row("tenu", events=event, **dict(facts, rival_done=None if unseen else r_done))
        return _mute("rival_non_vu" if unseen else "camps_differents")
    if ahead and (count >= mesures.FULL or (count == mesures.FULL - 1 and gap <= -CLEAR_BEHIND)):
        return _row("tenu", events=event, **facts)
    return _row("egal", events=event, **facts)


def _ratio(pair) -> float | None:
    if not pair or None in pair or max(pair) <= 0:
        return None
    return (pair[0] - pair[1]) / float(max(pair))


def _early_ganks(mes: dict) -> list[list]:
    return [r for r in _rows(mes, "ganks", 5) if r[0] < EARLY_END]


def _gank(r: list, **more) -> dict:
    return dict({"t": r[0], "kind": "gank", "lane": r[1], "result": r[2], "up": r[3] or 0, "dur": round(r[4] or 0)}, **more)


def _camps(mes: dict, d: dict, _done: dict) -> dict:
    why = _why(mes, "camps")
    if why in UNSEEN or why == "rythme":
        return _mute(why)
    row = list(mes.get("camps") or []) + [None] * 7
    stand, rival_stand, side = row[0], row[1], row[6]
    farm, whole = [row[2], row[3]], False          # au relevé de 14:00, ou de 10:00 si la partie s'arrête avant
    if None in farm:
        farm, whole = (d.get("axes") or {}).get("farm"), True
    ratio = _ratio(farm)
    share = None if stand is None or rival_stand is None else stand / max(rival_stand, 0.01)
    if ratio is None and share is None:
        return _mute(why or "sans_farm")
    length = d.get("length") or EARLY_END
    until = min(EARLY_END, length)
    start = _at(mes.get("clear"), 0) or 200
    span = max(0.0, until - start)
    idle = [{"t": r[0], "kind": "creux", "dur": round(r[1]), "up": r[2], "why": ("creux",)} for r in _rows(mes, "idle", 3)
            if r[1] >= IDLE_LEAST and r[2] and r[0] < EARLY_END]
    backs = [{"t": r[0], "kind": "retour", "missed": r[2], "why": ("retour",)} for r in _rows(mes, "backs", 3)
             if (r[2] or 0) >= BACK_CAMPS and r[0] < EARLY_END]
    dry = [_gank(r, why=("ganks_trop",)) for r in _early_ganks(mes) if r[2] == "sans" and r[3]]
    facts = {"farm": farm if ratio is not None else None, "whole": whole, "ratio": ratio, "until": until, "side": side,
             "when": None if whole else EARLY_END if length >= EARLY_END else 600 if length < EARLY_END - 60 else 0,
             "wait": None if share is None else stand * span, "rival_wait": None if share is None else rival_stand * span,
             "sure": True, "ahead": ratio is not None and ratio >= FARM_GAP, "behind": ratio is not None and ratio <= -FARM_GAP,
             "stand": [stand, rival_stand]}
    if facts["behind"]:
        less = share is not None and share <= STAND_LESS       # moins de monstres, mais des camps moins en attente : rien de net
        backed = share is not None and share >= STAND_MORE or len(idle) >= IDLE_TIMES
        alone = share is None and not backed       # l'autre jungler pas assez vu : le farm est seul à parler
        if (backed and not less) or alone:
            counts = {"creux": len(idle) if len(idle) >= IDLE_TIMES else 0,
                      "retour": len(backs) if len(backs) >= BACK_TIMES else 0,
                      "ganks_trop": len(dry) if len(dry) >= CAMP_GANKS else 0, "cote": 0.5 if side in ("top", "bot") else 0}
            proven = _top(counts, conseils.CONSEILS["camps"])
            cause = proven[0] if proven else None
            size = -ratio / FARM_GAP
            return _row("rate", min(size, ONE_SOURCE) if alone else size, cause, idle + backs + dry, causes=proven,
                        **dict(facts, per=counts, sure=not alone))
        return _row("egal", events=idle, **facts)
    if facts["ahead"] or (share is not None and share <= STAND_LESS):
        return _row("tenu", **facts)
    return _row("egal", events=idle, **facts)


def _back(mes: dict) -> list[list]:
    return [r for r in _rows(mes, "behind", 3) if r[1] == "reparti" and r[0] < EARLY_END]


def _track(mes: dict, d: dict, _done: dict) -> dict:
    seen = _at(mes.get("src"), 1)
    if _blocked(mes) or _why(mes, "rival") or seen is None or seen < RIVAL_SEEN:
        return _mute(_blocked(mes) or "rival_non_vu")
    ganks, back = _early_ganks(mes), _back(mes)
    events = [{"t": r[0], "kind": "derriere", "left": round(r[2]) if r[2] else None, "why": ("reparti",)} for r in back]
    facts = {"back": len(back), "passes": len(ganks)}
    if len(back) >= BACK_REPEAT:
        return _row("rate", len(back) / float(BACK_REPEAT), "reparti", events, **facts)
    if back:
        return _row("egal", events=events, **facts)
    return _row("tenu", **facts) if len(ganks) >= GANKS_LEAST else _mute("peu_de_passages")


def _ganks(mes: dict, d: dict, done: dict) -> dict:
    rows = _early_ganks(mes)
    if _blocked(mes) or len(rows) < GANKS_LEAST:
        return _mute(_blocked(mes) or "peu_de_passages")
    bad = [r for r in rows if r[2] in ("sans", "mort")]
    paid = sum(1 for r in rows if r[2] in ("elimination", "assistance"))
    dry = [r for r in bad if r[2] == "sans"]
    after = {}                                     # passage → secondes entre ton départ et l'arrivée de l'autre jungler
    for r in _back(mes):
        near = [g for g in bad if r[2] is not None and abs(g[0] + (g[4] or 0) - (r[0] - r[2])) <= 10]
        if near:
            after[min(near, key=lambda g: abs(g[0] + (g[4] or 0) - (r[0] - r[2])))[0]] = round(r[2])
    left = [r for r in bad if (r[3] or 0) >= GANK_UP]
    long = [r for r in dry if (r[4] or 0) > GANK_LONG]
    lanes = [r[1] for r in dry]
    lane = max(conseils.LANE_AT, key=lanes.count)
    facts = {"all": len(rows), "bad": len(bad), "paid": paid, "lane": lane}

    def events(cause: str | None = None) -> list[dict]:
        return [_gank(r, after=after.get(r[0]) if cause in (None, "suivi") else None, why=tuple(c for c, ok in (
            ("camps_laisses", r in left), ("trop_longtemps", r in long), ("meme_lane", r[2] == "sans" and r[1] == lane),
            ("suivi", r[0] in after), ("inconnue", True)) if ok)) for r in bad]
    if len(bad) >= GANKS_LEAST and len(bad) >= GANKS_BAD * len(rows) - 1e-9:
        counts = {"camps_laisses": len(left) if 2 * len(left) >= len(bad) else 0,
                  "trop_longtemps": len(long) if len(long) >= TIMES else 0,
                  "meme_lane": lanes.count(lane) if lanes.count(lane) >= GANKS_LEAST else 0}
        proven = _top(counts, conseils.CONSEILS["ganks"])
        if len(after) >= BACK_REPEAT and done["pister"]["state"] == "rate":
            proven.insert(0, "suivi")              # c'est l'autre jungler qui en profite : ce conseil-là passe devant
            counts["suivi"] = len(after)
        cause = proven[0] if proven else "inconnue"
        return _row("rate", len(bad) / float(GANKS_LEAST), cause, events(cause), causes=proven or ["inconnue"],
                    **dict(facts, per=counts))
    good = paid >= GANKS_PAID * len(rows) - 1e-9 and sum(1 for r in dry if (r[3] or 0) >= GANK_UP) < 2
    return _row("tenu" if good else "egal", events=events(), **facts)


def _objective(mes: dict, d: dict, _done: dict) -> dict:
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
    proven = _top(counts, conseils.CONSEILS["objectif"])
    if len(bad) >= OBJECTIVES_LOST and 2 * len(bad) >= len(lost):
        if max(counts.values()) < TIMES:           # une raison différente chaque fois : aucune ne donne le titre
            return _row("rate", len(bad) / float(OBJECTIVES_LOST), None, [e for e in events if e["state"] != "place"], causes=[], **facts)
        return _row("rate", len(bad) / float(OBJECTIVES_LOST), proven[0], events, causes=proven, **facts)
    if len(known) >= OBJECTIVES_KNOWN and there >= (IN_PLACE_AHEAD if ahead else IN_PLACE) * len(known) - 1e-9 and taken >= against:
        return _row("tenu", **facts)
    # Là, et perdu quand même : ce n'est pas « à travailler », mais le conseil n'est pas le même que pour un retard.
    held = [c for c in proven if c in ("inferieur", "place_perdu") and counts[c] >= TIMES]
    return _row("egal", 0, held[0] if held else None, events, causes=held, **facts)


def _far_behind(mes: dict, r: list) -> bool:
    """L'autre jungler était-il déjà devant quand tu prends cet avantage ? L'écart se creuse alors tout seul : ce n'est pas une
    avance que tu rends. Sans l'or de cet instant dans le résumé, on ne le dit que derrière à 14:00 et derrière à la fin."""
    if len(r) > 6 and r[6] is not None:
        return r[6] <= -LEAD
    lead, peak = mes.get("lead") or [None, None], mes.get("peak")
    return r[0] >= EARLY_END and None not in (_at(lead, 0), _at(lead, 1)) and max(lead[:2]) <= -LEAD and \
        (not peak or peak[0] < r[0])


def _advantage(mes: dict, d: dict, done: dict) -> dict:
    """Ce que deviennent tes avantages. Rien à y corriger, mais ses camps laissés quand il meurt : c'est là que tu peux passer devant."""
    row, seen = _kept(mes, d, done), _rows(mes, "inv", 4)
    left, taken = [r for r in seen if r[1] == "laisse"], sum(1 for r in seen if r[1] == "pris")
    if len(left) < TIMES or len(left) <= taken or not (
            row["state"] == "egal" or row["why"] in ("sans_avantage", "un_avantage")):
        return row
    events = [{"t": r[0], "kind": "chez_lui", "weight": r[2], "why": ("chez_lui",)} for r in left]
    return _row("egal", 0, "chez_lui", events + row["events"], **dict(row["facts"] or NO_ADVANTAGE, left=len(left), taken=taken))


def _kept(mes: dict, d: dict, _done: dict) -> dict:
    every, back = _rows(mes, "adv", 4), _back(mes)
    rows = [r for r in every if not _far_behind(mes, r)]
    lost = [r for r in rows if r[2] == "rendu"]
    dug = sum(1 for r in rows if r[2] == "creuse")
    known = [r for r in rows if r[2] in ("creuse", "garde", "rendu")]
    # L'autre jungler est passé derrière : ce retour est déjà compté dans « pister », on y renvoie seulement.
    behind = [r for r in lost if r[3] in (None, "inconnue", "suivi") and any(r[0] <= b[0] <= r[0] + FOLLOW_UP for b in back)]
    caused = [r for r in lost if r[3] in conseils.LOST_WITH]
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
                       "why": (fall[4],) if fall and fall[4] in conseils.LOST_WITH else ()})
    facts = {"all": len(rows), "lost": len(lost), "dug": dug, "caused": len(caused), "peak": list(peak) if peak else None,
             "descent": list(fall) if fall else None, "by": "rendus", "behind": len(behind),
             "per": {c: sum(1 for r in caused if r[3] == c) for c in conseils.LOST_WITH}}
    melted = bool(fall and fall[4] in conseils.LOST_WITH)
    often = len(caused) >= TIMES and 2 * len(caused) >= len(rows)
    if often or melted:
        by_list, by_fall = len(caused) / 2.0 if often else 0.0, (fall[2] - fall[3]) / MELT if melted else 0.0
        counts = dict(facts["per"]) if often else {}
        facts["by"] = "rendus" if often and by_list >= by_fall else "descente"
        if melted and (counts.get(fall[4]) or facts["by"] == "descente"):
            counts[fall[4]] = counts.get(fall[4], 0) + 1
        proven = _top(counts, conseils.CONSEILS["avance"])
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


def _alive(mes: dict, d: dict, done: dict) -> dict:
    pair = (d.get("axes") or {}).get("survival")
    if not pair or None in pair:
        return _mute("sans_morts")
    mine, theirs = int(pair[0]), int(pair[1])
    rows = [r for r in d.get("deaths") or [] if len(r) >= 5] if d.get("exact") and not d.get("cut") else None
    # Une mort n'a qu'une étape : l'objectif manqué d'abord, puis l'avantage rendu, si ces étapes-là sont à travailler.
    taken = []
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
        counts = {c: sum(1 for e in events if c in e["why"]) for c in conseils.CONSEILS["vie"]}
        proven = _top({c: n for c, n in counts.items() if n >= TIMES}, conseils.CONSEILS["vie"])
        cause = proven[0] if proven else None
        return _row("rate", (mine - theirs) / float(DEATHS_GAP), cause, events, causes=proven,
                    **dict(facts, per=counts))
    good = theirs - mine >= DEATHS_GAP and mine < DEATHS_MANY
    return _row("tenu" if good else "egal", events=events, **facts)


# ---------------------------------------------------------------------------
# Le choix
# ---------------------------------------------------------------------------

def choose(rows: dict, follow: dict | None = None) -> dict:
    """{main, second, rule, more} : l'étape à montrer. `follow` : le travail en cours (ce que rend `follow`)."""
    work = [s for s in STEPS if rows[s]["state"] == "rate"]
    out = {"main": None, "second": None, "rule": 7, "more": False}
    if work:
        first = work[0]
        base = rows[first]["severity"]
        flagrant = [] if first == "clear" else [
            h for h in work[1:] if rows[h]["severity"] >= FLAGRANT and rows[h]["severity"] >= FLAGRANT_RATIO * base - 1e-9
            and len(rows[h]["times"]) >= FLAGRANT_TIMES]
        if flagrant:
            return dict(out, main=flagrant[0], second=first, rule=2)
        job = (follow or {}).get("id")
        main = job if job in work else first
        return dict(out, main=main, second=next((s for s in work if s != main), None), rule=3 if main != first else 1)
    even = [s for s in STEPS if rows[s]["state"] == "egal"]
    held = [s for s in STEPS if rows[s]["state"] == "tenu"]
    if rows["avance"]["cause"] == "chez_lui":      # à égalité ailleurs : ces camps-là sont une façon concrète de passer devant
        return dict(out, main="avance", rule=5)
    if even and (even != ["pister"] or not held):  # un seul passage derrière toi n'est pas un travail quand tout le reste est tenu
        return dict(out, main=even[0], rule=5)
    if held:                                       # rien à corriger : ce que tu travailles d'abord, si c'est réussi cette fois
        known, job = (follow or {}).get("acquired") or [], (follow or {}).get("id")
        return dict(out, main=job if job in held else next((s for s in held if s not in known), "avance" if "avance" in held else held[-1]), rule=6, more=True)
    return out


# ---------------------------------------------------------------------------
# De partie en partie
# ---------------------------------------------------------------------------

class _Walk:
    """Rejoue les parties dans l'ordre et retient l'étape en cours, celles qui sont acquises, et l'axe de chaque partie."""

    def __init__(self) -> None:
        self.games: list[dict] = []                # {"d", "rows", "states", "main"}
        self.job: dict | None = None
        self.acquired: dict[str, int] = {}
        self.runs = dict.fromkeys(STEPS, 0)
        self.last: dict | None = None

    def add(self, d: dict) -> None:
        rows = states(d.get("mes"), d)
        now = {s: rows[s]["state"] for s in STEPS}
        self.games.append({"d": d, "rows": rows, "states": now, "main": None})
        for s in STEPS:
            if now[s] != "muet":
                self.runs[s] = self.runs[s] + 1 if now[s] == "tenu" else 0
            if self.runs[s] >= GOAL_STREAK and now[s] == "tenu":
                self.acquired[s] = len(self.games) - 1
            elif s in self.acquired and self.stuck(s):
                del self.acquired[s]
        self._step(now)
        self.games[-1]["main"] = choose(rows, self.shot())["main"]

    def _step(self, now: dict) -> None:
        self.last = None
        if self.job is None:
            self.job = self.pick(None)
            return
        job, here = self.job, now[self.job["id"]]
        if here == "muet":
            job["blind"] += 1
        else:
            job.update(blind=0, of=job["of"] + 1, kept=job["kept"] + (here == "tenu"))
        end = "acquis" if here == "tenu" and job["id"] in self.acquired else "aveugle" if job["blind"] >= GOAL_BLIND else \
            "use" if job["of"] >= GOAL_TRIES else None
        self.last = {"id": job["id"], "here": here, "end": end, "kept": job["kept"], "of": job["of"]}
        if end in ("acquis", "aveugle"):
            self.job = self.pick(job["id"])
        elif end == "use":                         # on garde l'étape, on change de conseil
            job.update(of=0, kept=0, angle=job["angle"] + 1)

    def window(self, step: str) -> list[str]:
        """Les états mesurés de cette étape dans les dernières parties, depuis qu'elle a été acquise."""
        start = max(len(self.games) - WINDOW, self.acquired.get(step, -1) + 1, 0)
        return [g["states"][step] for g in self.games[start:] if g["states"][step] != "muet"]

    def missed(self, step: str) -> float:
        seen = self.window(step)
        return seen.count("rate") / float(len(seen))

    def stuck(self, step: str) -> bool:
        seen = self.window(step)
        bad = seen.count("rate")
        return len(seen) >= JOB_MEASURED and bad >= JOB_HITS and bad >= JOB_SHARE * len(seen) - 1e-9

    def pick(self, avoid: str | None) -> dict | None:
        """La première étape qui coince. Une étape plus haute ne passe devant que si tu la rates nettement plus souvent."""
        found = None
        for s in STEPS:
            if s != avoid and self.stuck(s) and (found is None or self.missed(s) >= self.missed(found) + JOB_MORE - 1e-9):
                found = s
        return {"id": found, "kept": 0, "of": 0, "blind": 0, "angle": 0} if found else None

    def shot(self) -> dict:
        job = self.job or {"id": None, "kept": 0, "of": 0, "angle": 0}
        return {"id": job["id"], "kept": job["kept"], "of": job["of"], "angle": job["angle"],
                "acquired": [s for s in STEPS if s in self.acquired], "last": self.last}

    def level(self, step: str, rank: str | None) -> dict:
        """Le niveau du conseil : d'après tes parties, sinon le rang choisi à la main, sinon le plus simple."""
        seen = [g["states"][step] for g in self.games[-WINDOW:] if g["states"][step] != "muet"]
        if len(seen) >= LEVEL_GAMES:
            share = seen.count("rate") / float(len(seen))
            name = "debuter" if share > LEVEL_LOW else "consolider" if share >= LEVEL_MID - 1e-9 else "pro"
            return {"id": name, "from": "mesure"}
        if rank in RANK_LEVEL:
            return {"id": RANK_LEVEL[rank], "from": "rang"}
        return {"id": "debuter", "from": "defaut"}


def _walk(games) -> _Walk:
    walk = _Walk()
    for d in games if isinstance(games, (list, tuple)) else []:
        if isinstance(d, dict) and d.get("jungle") is True:
            walk.add(d)
    return walk


def follow(past: list[dict]) -> dict:
    """Le travail en cours après ces parties (de la plus ancienne à la plus récente). `id` vaut None s'il n'y en a pas."""
    return _walk(past).shot()


def mains(past: list[dict]) -> list[dict | None]:
    """L'axe de chaque partie, dans le même ordre : ce que montre la liste des parties."""
    games = list(past) if isinstance(past, (list, tuple)) else []
    found = iter(g["main"] for g in _walk(games).games)
    rows = [next(found) if isinstance(d, dict) and d.get("jungle") is True else None for d in games]
    return [{"id": s, "name": NAME[s]} if s else None for s in rows]


def _shown(walk: _Walk, current: bool) -> dict | None:
    """Le travail en cours tel qu'il s'affiche. `current` : la dernière partie est celle qu'on regarde."""
    f, last = walk.shot(), walk.last
    if last and last["end"] == "acquis":
        text = "« %s » : acquis, tenu %d fois de suite." % (NAME[last["id"]], GOAL_STREAK)
        if f["id"] is None:
            return {"id": last["id"], "name": NAME[last["id"]], "kept": last["kept"], "of": last["of"], "here": "tenu",
                    "text": text}
        text += " Ensuite : « %s »." % NAME[f["id"]]
    elif f["id"] is None:
        return None
    elif last and last["end"] == "aveugle":
        text = "« %s » ne se mesurait plus. Tu passes à « %s »." % (NAME[last["id"]], NAME[f["id"]])
    elif last and last["end"] == "use":
        text = "%s : on garde cette étape, on change de conseil." % (
            "Tenu %d fois sur %d" % (last["kept"], last["of"]) if last["kept"] else "Pas encore tenu en %d parties" % last["of"])
    elif not last:
        seen = walk.window(f["id"])
        text = "Ton travail en cours : ça revient dans %d de tes %d dernières parties mesurées." % (seen.count("rate"), len(seen))
    elif last["here"] == "muet":
        text = "Ton travail en cours : pas mesurable %s." % ("cette fois" if current else "la dernière fois")
    elif current:
        text = "Ton travail en cours, %s cette fois : %d sur %d." % (
            {"tenu": "tenu", "egal": "à égalité", "rate": "pas tenu"}[last["here"]], f["kept"], f["of"])
    else:
        text = "Ton travail en cours : tenu %d fois sur %d." % (f["kept"], f["of"])
    here = last["here"] if last and last["id"] == f["id"] else walk.games[-1]["states"][f["id"]] if walk.games else None
    return {"id": f["id"], "name": NAME[f["id"]], "kept": f["kept"], "of": f["of"], "here": here, "text": text}


def ladder(past: list[dict], current: bool = False) -> list[dict]:
    """Où tu en es, étape par étape. `current` : la dernière partie est celle qu'on regarde, son état est ajouté."""
    return _ladder(_walk(past), current)


def _ladder(walk: _Walk, current: bool) -> list[dict]:
    out, job, waiting = [], walk.job["id"] if walk.job else None, False
    for s in STEPS:
        seen = [g["states"][s] for g in walk.games[-WINDOW:] if g["states"][s] != "muet"]
        state = "en_cours" if s == job else "acquis" if s in walk.acquired else "non_mesure" if not seen else \
            "presque" if seen.count("rate") < JOB_SHARE * len(seen) else "plus_tard" if waiting else "ensuite"
        waiting = waiting or state == "ensuite"
        text = "pas mesuré" if not seen else "tenu %d fois sur %d" % (seen.count("tenu"), len(seen)) if "tenu" in seen else \
            "pas encore tenu, sur %s" % _pl(len(seen), "partie", "parties")
        if state == "acquis":
            text = "tenu %d fois de suite" % GOAL_STREAK
        out.append({"id": s, "n": NUMBER[s], "name": NAME[s], "state": state, "text": text,
                    "game": walk.games[-1]["states"][s] if current and walk.games else None})
    return out


def _sums(games: list[dict]) -> dict:
    kinds = [r[2] for d in games for r in _rows(d["mes"], "adv", 4) if not _far_behind(d["mes"], r)]
    return {"taken": len(kinds), "creuse": kinds.count("creuse"), "garde": kinds.count("garde"), "rendu": kinds.count("rendu"),
            "games": len(games)}


def _became(s: dict) -> str:
    return ", ".join("%d %s%s" % (s[key], word, "s" if s[key] > 1 else "")
                     for key, word in (("creuse", "creusé"), ("garde", "gardé"), ("rendu", "rendu")))


def _sum_text(s: dict) -> str:
    rest = s["taken"] - s["creuse"] - s["garde"] - s["rendu"]
    return "%s, %s%s" % (_pl(s["taken"], "avantage pris", "avantages pris"), _became(s),
                         " (et %d dont on ne voit pas la suite)" % rest if rest else "")


def trend(past: list[dict]) -> dict | None:
    """Tes avantages sur les dix dernières parties, et sur les dix d'avant. None si aucune ne permet de les compter."""
    games = [d for d in past if isinstance(d, dict) and d.get("jungle") is True and isinstance(d.get("mes"), dict)] \
        if isinstance(past, (list, tuple)) else []
    new, old = games[-WINDOW:], games[-2 * WINDOW:-WINDOW]
    now = _sums(new)
    if not now["taken"]:
        return None
    text = "Sur %s : %s." % ("tes %d dernières parties" % len(new) if len(new) > 1 else "ta dernière partie", _sum_text(now))
    before = _sums(old) if len(old) >= TREND_LEAST else None
    way = None
    if before:
        text += " Avant : %s." % _sum_text(before)
        part = lambda rows: [s["creuse"] / float(s["taken"]) for s in (_sums([d]) for d in rows) if s["taken"]]     # noqa: E731
        a, b = part(new), part(old)
        if style._apart(a, b):
            way = "monte" if style._median(a) > style._median(b) else "baisse"
    moves = {"monte": " Ça monte.", "baisse": " Ça baisse."}.get(way or "")
    short = "%s sur %s : %s.%s" % (_pl(now["taken"], "avantage", "avantages"), _pl(len(new), "partie", "parties"), _became(now),
                                   moves or "")
    text += moves or " Pas assez de parties pour dire si ça bouge."
    return dict(now, kind="avantages", text=text, short=short, before=before, way=way)


def recurring(past: list[dict], last: int = 5) -> dict | None:
    """L'axe qui revient dans les dernières parties, pour l'en-tête de la liste."""
    return _recurring(_walk(past), last)


def _recurring(walk: _Walk, last: int) -> dict | None:
    games = [g for g in walk.games[-last:] if g["main"]]
    hits = [g["main"] for g in games if g["states"][g["main"]] == "rate"]
    job = walk.job["id"] if walk.job else None
    if not hits:
        return None
    top = max(STEPS, key=lambda s: (hits.count(s), s == job, -NUMBER[s]))
    if hits.count(top) < JOB_HITS:
        return None
    return {"kind": "axe", "id": top, "name": NAME[top], "hits": hits.count(top), "games": len(games),
            "text": "Ce qui revient : « %s », dans %d de tes %d dernières parties." % (NAME[top], hits.count(top), len(games))}


def _lead(d: dict, end: bool = False) -> str | None:
    """Toi face à l'autre jungler, à l'or : à 14:00, ou à la fin. None si on ne le sait pas."""
    ax, lead = d.get("axes") or {}, (d.get("mes") or {}).get("lead") or [None, None]
    if end:
        ratio = _ratio(ax.get("gold"))
        if ratio is not None:
            return "egal" if abs(ratio) <= END_GAP else "devant" if ratio > 0 else "derriere"
        gap = _at(lead, 1)
    else:
        early = ax.get("early")
        gap = _at(lead, 0) if _at(lead, 0) is not None else early[0] - early[1] if early else None
    return None if gap is None else "egal" if abs(gap) < GOLD_GAP else "devant" if gap > 0 else "derriere"


def streak(past: list[dict]) -> dict | None:
    """Plusieurs défaites de suite : ce que l'or dit de ton niveau, et l'axe qui revient. Rien sur le moral."""
    return _streak(_walk(past))


def _streak(walk: _Walk) -> dict | None:
    run = 0
    for g in reversed(walk.games):
        if g["d"].get("win") is not False:
            break
        run += 1
    if run < STREAK_LOSSES:
        return None
    lost = walk.games[-run:]
    even = sum(1 for g in lost if _lead(g["d"]) in ("egal", "devant"))
    back = _recurring(walk, run)
    many = {3: "Trois", 4: "Quatre", 5: "Cinq", 6: "Six"}.get(run, str(run))
    text = "%s défaites de suite" % many
    if even >= STREAK_EVEN:
        text += ", et dans %s tu tiens tête à l'autre jungler. Ce n'est pas ton niveau qui baisse." % (
            {2: "deux", 3: "trois", 4: "quatre"}.get(even, str(even)))
    else:
        text += "."
    if back:
        text += " Ce qui revient : « %s »." % back["name"]
    if even < STREAK_EVEN and not back:
        return None                                # rien à dire de plus que le nombre de défaites
    return {"games": run, "even": even, "axis": back["id"] if back else None, "text": text}


def overview(past: list[dict]) -> dict:
    """Ce que la page de style et la liste des parties montrent, avec les mêmes calculs que le résumé d'une partie."""
    walk = _walk(past)
    job = walk.job["id"] if walk.job else None
    hits = [g["d"].get("id") for g in reversed(walk.games) if job and g["states"][job] == "rate"]
    return {"follow": _shown(walk, False), "again": [i for i in hits if i][:AGAIN], "trend": trend(past), "ladder": _ladder(walk, False), "streak": _streak(walk),
            "recurring": _recurring(walk, 5)}


# ---------------------------------------------------------------------------
# Le verdict
# ---------------------------------------------------------------------------

def _block(analysis: dict, key: str, team: str | None) -> dict:
    block = analysis.get(key) if isinstance(analysis, dict) else None
    row = (block.get("teams") or {}).get(team) if isinstance(block, dict) else None
    return row if isinstance(row, dict) else {}


def _team(analysis: dict) -> str | None:
    me = analysis.get("me") if isinstance(analysis, dict) else None
    return me.get("team") if isinstance(me, dict) else None


def _team_lead(analysis: dict, team: str | None) -> list[float] | None:
    """L'avance d'or de ton équipe, minute par minute."""
    series = (_block(analysis, "advantage", team).get("series") or {}).get("team")
    if not series:
        eco = analysis.get("economy") if isinstance(analysis.get("economy"), dict) else {}
        series = (((eco.get(team) or {}).get("lead") or {}).get("gold") or {}).get("v")
    rows = [v for v in series or [] if isinstance(v, (int, float))]
    return rows if len(rows) >= 4 else None


def _ahead_until(analysis: dict, team: str | None, mes: dict) -> tuple[float | None, bool]:
    """(heure, « jusqu'à » ?) : la fin de ton plus long passage devant ; sans le détail, l'heure de ton plus haut."""
    peak = mes.get("peak")
    if not isinstance(peak, (list, tuple)) or len(peak) < 4 or (peak[1] or 0) < LEAD:
        return None, False
    phases = _block(analysis, "advantage", team).get("phases")
    if phases:
        led = max((p for p in phases if p.get("state") == "devant"), key=lambda p: (p["t1"] - p["t0"], p["t1"]), default=None)
        # Devant deux minutes, ce n'est pas mener ; et devant jusque dans les dernières minutes, rien n'est « parti ».
        if led is None or led["t1"] - led["t0"] < LED_LEAST or led["t1"] >= (analysis.get("length") or 1e9) - LAST_MINUTES:
            return None, False
        return led["t1"], True
    return peak[0], False


def _passed_at(analysis: dict, team: str | None) -> float | None:
    """L'heure où l'autre jungler passe devant : le début de son plus long passage, s'il dure."""
    rows = [p for p in _block(analysis, "advantage", team).get("phases") or [] if p.get("state") == "derriere"
            and p["t1"] - p["t0"] >= LED_LEAST]
    return max(rows, key=lambda p: p["t1"] - p["t0"])["t0"] if rows else None


def _no_gold(d: dict) -> str | None:
    """Sans l'or : le farm et la participation, s'ils ne se contredisent pas."""
    ax = d.get("axes") or {}
    ratios = [r for r in (_ratio(ax.get("farm")), _ratio(ax.get("kp"))) if r is not None]
    signs = [0 if abs(r) <= END_GAP else 1 if r > 0 else -1 for r in ratios]
    if not signs:
        return None
    return "egal" if min(signs) < 0 < max(signs) or not any(signs) else "devant" if max(signs) > 0 else "derriere"


def _short(v: float) -> str:
    return "%s%sk" % ("+" if v > 0 else "−" if v < 0 else "", ("%.1f" % (abs(v) / 1000.0)).replace(".", ",")) \
        if abs(v) >= 100 else "%s%d" % ("+" if v > 0 else "−" if v < 0 else "", abs(v))


def verdict(meta: dict | None, analysis: dict | None, digest: dict, main: str | None = None) -> dict:
    """Comment la partie s'est jouée, dit en premier. `main` : l'étape choisie, pour savoir si un axe suit."""
    a, team = analysis if isinstance(analysis, dict) else {}, _team(analysis)
    d, mes = digest, digest.get("mes") or {}
    foe, win = conseils.foe_name(d.get("rival_name")), d.get("win")
    early, end = _lead(d), _lead(d, True)
    if early is None and end is None:
        end = _no_gold(d)
    known = [s for s in (early, end) if s]
    clash = early and end and early != end
    state = None if not known else known[0] if len(set(known)) == 1 else \
        end if "egal" not in known else next(s for s in known if s != "egal")
    line = ((a.get("lineup") or {}).get("teams") or {}).get(team) or {}
    told = line.get("conclusion") or {}
    sector = told.get("sector") if told.get("confidence") in ("clear", "shared") and told.get("sector") != "jungle" else None
    where = SECTOR_WHERE.get(sector or "")
    lead = _team_lead(a, team)
    last, until = _ahead_until(a, team, mes)
    after = " Voilà ce qui dépend de toi." if main else ""
    hours = "À %s, tu es %s ; à la fin, %s." % (fmt_time(EARLY_END), _AT[early], _AT[end]) if clash else None
    out = {"case": "inconnu", "tone": "even", "title": "Voici ce qu'on sait de cette partie.", "sub": hours, "state": state,
           "figures": []}

    def put(case: str, tone: str, title: str, sub: str | None) -> None:
        out.update(case=case, tone=tone, title=title, sub=(sub or "").strip() or None)
    if win is None or state is None:
        tight = lead is not None and max(abs(v) for v in lead) < TEAM_LEAD
        if tight and win is not None:
            put("serree", "even", "Partie serrée jusqu'au bout.", None)
    elif win:
        case, title = {"devant": ("gagne_devant", "Tu prends l'avantage et la partie avec."),
                       "egal": ("gagne_egal", "Victoire, à égalité avec l'autre jungler."),
                       "derriere": ("gagne_derriere", "Victoire, même avec l'autre jungler devant.")}[state]
        if clash and "egal" not in known:
            case, title = "gagne_partage", "Victoire. Tu étais devant, puis l'autre jungler revient." if early == "devant" else \
                "Victoire. L'autre jungler était devant, puis tu passes."
        put(case, "good" if state == "devant" else "even", title, hours)
    elif last is not None and end in ("egal", "derriere"):
        put("avance_rendue", "bad",
            "Tu étais devant %s %s. Après, l'avance s'en va." % ("jusqu'à" if until else "à", fmt_time(last)),
            ("La partie se perd surtout %s." % where if where else "") + after)
    elif where and "derriere" not in known:
        put("ailleurs", "even", "%s l'autre jungler. La partie se perd %s." % (
            "Tu es devant" if state == "devant" else "Tu tiens tête à", where),
            "Ça n'explique pas tout%s" % (", mais voilà ce qui dépend de toi :" if main else "."))
    elif state == "devant" and lead is not None and max(lead) < TEAM_LEAD:
        put("equipe_seule", "even", "Tu étais devant, ton équipe non.", (hours or "") + after)
    elif state == "derriere":
        since = _passed_at(a, team)
        when = " vers %s" % fmt_time(since) if since else " avant %s" % fmt_time(EARLY_END) if early == "derriere" else \
            " après %s" % fmt_time(EARLY_END) if early else ""
        put("derriere", "bad", "L'autre jungler a pris l'avantage%s." % when, (hours or "") + after)
    elif lead is not None and max(abs(v) for v in lead) < TEAM_LEAD:
        put("serree", "even", "Partie serrée jusqu'au bout.", after)
    else:                                          # pas derrière, et aucun endroit ne ressort : on le dit tel quel
        put("sans_lieu", "even", "%s l'autre jungler. La partie se perd sans endroit précis." % (
            "Tu es devant" if state == "devant" else "Tu tiens tête à"), (hours or "") + after)
    gaps = mes.get("lead") or [None, None]
    for label, gap, s in (("à %s" % fmt_time(EARLY_END), _at(gaps, 0), early), ("à la fin", _at(gaps, 1), end)):
        if gap is not None:
            out["figures"].append({"label": "Toi face à %s, %s" % (foe, label), "value": _short(gap),
                                   "tone": {"devant": "good", "derriere": "bad"}.get(s or "", "even")})
    return out


_AT = {"devant": "devant", "egal": "à égalité", "derriere": "derrière", None: ""}


# ---------------------------------------------------------------------------
# L'assemblage
# ---------------------------------------------------------------------------

_KIND = {"clear": "clear", "creux": "creux", "retour": "creux", "attente": "creux", "gank": "gank", "mort": "mort",
         "avantage": "avance", "pic": "pic", "chez_lui": "invasion", "objectif": "objectif", "derriere": "derriere"}
SCENE_NEAR = 15.0


def _scene(analysis: dict, step: str, e: dict) -> str | None:
    """La scène de cet instant : la plus proche, d'abord parmi celles du même genre."""
    block = analysis.get("scenes") if isinstance(analysis, dict) else None
    rows = [s for s in (block.get("list") if isinstance(block, dict) else None) or []
            if isinstance(s, dict) and isinstance(s.get("t"), (int, float)) and abs(s["t"] - e["t"]) <= SCENE_NEAR]
    if e["kind"] in ("clear", "pic"):
        rows = [s for s in rows if s.get("kind") == e["kind"]]
    return min(rows, key=lambda s: (s.get("kind") != _KIND[e["kind"]], step not in (s.get("steps") or []),
                                    abs(s["t"] - e["t"])))["id"] if rows else None


def _enrich(e: dict, analysis: dict, team: str | None) -> dict:
    """Les détails que le résumé ne garde pas : le lieu d'un doublé, l'allié tombé derrière toi."""
    e = dict(e)
    if e["kind"] == "avantage":
        row = next((r for r in _block(analysis, "advantage", team).get("list") or []
                    if abs(r.get("t1", -99) - e["t"]) <= 1 and r.get("from") == e["from"]), None)
        e["label"] = (row or {}).get("label")
    elif e["kind"] == "chez_lui":
        row = next((r for r in _block(analysis, "invasions", team).get("list") or [] if abs(r.get("t", -99) - e["t"]) <= 1), None) or {}
        e["camps"] = [c["nom"] for c in (geo.camp_by_id(x) for x in row.get("near") or []) if c]
    elif e["kind"] == "derriere":
        row = next((r for r in _block(analysis, "measures", team).get("behind") or []
                    if abs(r.get("t", -99) - e["t"]) <= 1), None)
        names = {p.get("champion"): p.get("champion_name") for p in analysis.get("players") or [] if isinstance(p, dict)}
        if row:
            e.update(victim=names.get(row.get("victim")) or row.get("victim"), lane=row.get("lane"))
    return e


def _events(step: str, row: dict, analysis: dict, team: str | None) -> list[dict]:
    """Un à trois événements, dans l'ordre de l'heure : ceux de la cause. S'il y en a trop, d'abord ceux qui ont une scène à
    montrer, puis les plus lourds."""
    cause = row["cause"]
    order = lambda e: (_scene(analysis, step, e) is None, -e.get("weight", 0), e["t"])                        # noqa: E731
    rows = [e for e in row["events"] if not cause or cause in e.get("why", (cause,))]
    if step == "camps" and cause == "cote":
        rows = [{"t": w["t0"], "kind": "attente", "name": w["name"], "side": w["side"], "dur": w["t1"] - w["t0"],
                 "weight": w["t1"] - w["t0"]} for w in (_block(analysis, "measures", team).get("camps") or {}).get("waits") or []
                if w.get("side") == row["facts"]["side"]]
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


def _compare(step: str, row: dict, analysis: dict, digest: dict, team: str | None) -> list[dict]:
    f, rows = row["facts"], []

    def add(label, me, rival):
        if me is not None or rival is not None:
            rows.append({"label": label, "me": "–" if me is None else str(me), "rival": "–" if rival is None else str(rival)})
    share = lambda v: None if v is None else "%d %%" % round(100 * v)                                         # noqa: E731
    if step == "clear" and f:
        add("Fin du premier tour", fmt_time(f["end"]), None if f["rival_end"] is None else fmt_time(f["rival_end"]))
        add("Camps du premier tour", f["count"], f["rival_count"])
    elif step == "camps" and f:
        if f["farm"]:
            add("Monstres de jungle, %s" % conseils.farm_when(f), int(f["farm"][0]), int(f["farm"][1]))
        add("Temps où tes camps attendent, puis les siens", share(f["stand"][0]), share(f["stand"][1]))
    elif step == "ganks" and f:
        add("Passages en lane avant %s" % fmt_time(EARLY_END), f["all"], (digest.get("path") or {}).get("rival_contacts"))
    elif step == "vie" and f:
        add("Morts", f["mine"], f["theirs"])
    elif step == "avance" and f and f["descent"]:
        fall = _block(analysis, "advantage", team).get("descent") or {}
        when = ", de %s à %s" % (fmt_time(f["descent"][0]), fmt_time(f["descent"][1]))
        for key, label in (("cs", "Monstres"), ("per_min", "Or par minute"), ("kills", "Éliminations")):
            pair = fall.get(key) or {}
            add(label + when, pair.get("me"), pair.get("rival"))
    elif step == "objectif" and f:
        add("Objectifs, ton équipe puis l'autre", f["taken"], f["lost"])
        add("Balises de contrôle achetées", *(_control(digest)))
    return rows


def _control(digest: dict) -> tuple:
    wards = (digest.get("mes") or {}).get("wards")
    return _at(wards, 0), _at(wards, 1)


def _note(step: str, row: dict, digest: dict) -> str | None:
    if step == "objectif" and row["cause"] == "place_perdu":
        n = _control(digest)[0]
        return conseils.WARDS_UNKNOWN if n is None else conseils.WARDS % n
    if step == "avance" and row["facts"].get("behind"):
        return conseils.REFERRAL
    return None


def _level_with(step: str, f: dict) -> bool:
    """Vraiment à égalité avec l'autre jungler, ou seulement « rien de net » ? La phrase « ça tient ton rang » en dépend."""
    if step == "camps":
        return not f["behind"]
    if step == "vie":
        return abs(f["mine"] - f["theirs"]) < DEATHS_GAP
    if step == "objectif":
        return abs(f["lost"] - f["taken"]) < OBJECTIVES_AHEAD
    return step != "ganks" or f["paid"] > 0


def _axis(step: str, rows: dict, walk: _Walk, analysis: dict, digest: dict, rank: str | None, more: bool) -> dict:
    """Une étape prête à afficher : constat, conseil, moments."""
    row, team = rows[step], _team(analysis)
    level, job, easier = walk.level(step, rank), walk.job or {}, 0
    if row["state"] == "rate" and job.get("id") == step and job.get("angle"):
        # Même étape depuis longtemps : la cause suivante si une autre est prouvée, sinon un conseil plus simple.
        if len(row["causes"]) > 1:
            row = dict(row, cause=row["causes"][job["angle"] % len(row["causes"])])
        else:
            easier = job["angle"]
    events = [_enrich(e, analysis, team) for e in _events(step, row, analysis, team)]
    if row["cause"] and not events:                # une cause sans aucun fait daté à montrer : on garde le constat seul
        row = dict(row, cause=None, causes=[])
        events = [_enrich(e, analysis, team) for e in _events(step, row, analysis, team)]
    cause, used = row["cause"], LEVELS[max(0, LEVELS.index(level["id"]) - easier)]
    if row["state"] in ("egal", "tenu") or more:   # à égalité, le conseil est celui du niveau au-dessus
        used = "pro" if more else LEVELS[min(2, LEVELS.index(used) + 1)]
    foe = digest.get("rival_name")
    why = conseils.say(step, row, foe, digest.get("win"))
    if row["state"] == "egal" and cause != "inconnue" and _level_with(step, row["facts"]):
        why += " " + conseils.HOLDS
    return {"id": step, "n": NUMBER[step], "name": NAME[step], "state": row["state"], "cause": cause, "severity": row["severity"],
            "title": conseils.HELD_TITLES[step] if more else conseils.title(step, cause, row["state"], row["facts"]), "why": why,
            "do": {"text": conseils.advice(step, cause, used), "level": used, "rule": "avance" if step == "avance" else "echelle",
                   "label": conseils.MORE if more else "La prochaine fois" if cause and cause != "inconnue" else "À essayer"},
            "moments": [{"t": e["t"], "text": conseils.moment(e, foe), "scene": _scene(analysis, step, e),
                         "tone": _tone(e)} for e in events],
            "compare": _compare(step, row, analysis, digest, team), "tab": TAB[step], "note": _note(step, row, digest),
            "more": more}


def _tone(e: dict) -> str:
    if e["kind"] == "avantage":
        return {"creuse": "good", "rendu": "bad"}.get(e["verdict"], "even")
    if e["kind"] == "clear":
        gap = e.get("gap")
        return "even" if gap is None or abs(gap) < CLEAR_SAME else "bad" if gap > 0 else "good"
    if e["kind"] == "pic":
        return "bad" if e.get("until") else "good"
    if e["kind"] == "gank":
        return "bad" if e["result"] == "mort" or e["up"] >= GANK_UP or e.get("after") else "even"
    return "bad"


def _line(step: str, rows: dict, analysis: dict, digest: dict) -> dict:
    row, team = rows[step], _team(analysis)
    events = _events(step, row, analysis, team)
    return {"id": step, "text": conseils.say(step, row, digest.get("rival_name"), digest.get("win")),
            "scene": next((s for s in (_scene(analysis, step, e) for e in events) if s), None), "tab": TAB[step]}


def _pace(mes: dict, analysis: dict) -> dict | None:
    """Toi devant, ton équipe non : le moment où c'est à toi de donner le rythme. Il s'affiche quel que soit l'axe."""
    peak = mes.get("peak") if isinstance(mes, dict) else None
    if not isinstance(peak, (list, tuple)) or len(peak) < 4 or not peak[3] or (peak[1] or 0) < LEAD:
        return None
    return {"t": peak[0], "text": conseils.carry(peak), "scene": _scene(analysis, "avance", {"t": peak[0], "kind": "pic"})}


def build(meta: dict | None, analysis: dict | None, digest: dict | None, past: list[dict], rank: str | None = "") -> dict | None:
    """Le bloc `axes` du résumé d'une partie. `past` : les résumés des parties d'avant, de la plus ancienne à la plus récente.

    None si la partie n'a pas de résumé (trop courte, incomplète, joueur inconnu).
    """
    if not isinstance(digest, dict):
        return None
    a = analysis if isinstance(analysis, dict) else {}
    games = list(past if isinstance(past, (list, tuple)) else [])
    rows = states(digest.get("mes"), digest)
    walk = _walk(games + [digest])
    pick = choose(rows, walk.shot())
    main, second = pick["main"], pick["second"]
    first = _axis(main, rows, walk, a, digest, rank, pick["more"]) if main else None
    other = _axis(second, rows, walk, a, digest, rank, False) if second else None
    if other and other["do"]["text"] == first["do"]["text"]:     # « ganks » renvoie déjà à « pister » : pas deux fois
        level = LEVELS.index(other["do"]["level"])
        other["do"] = dict(other["do"], text=conseils.advice(second, "meme_cote", LEVELS[level]), label="À essayer")
    at = lambda state: [s for s in STEPS if rows[s]["state"] == state and s != main]                          # noqa: E731
    foe, silent = digest.get("rival_name"), at("muet")
    shared = {rows[s]["why"] for s in STEPS} if len(silent) == len(STEPS) else set()
    reason = conseils.silent("clear", shared.copy().pop(), foe) if len(shared) == 1 else \
        "Aucune étape ne se mesure dans cette partie." if shared else None
    jungle = digest.get("jungle") is True
    return {
        "v": VERSION, "verdict": verdict(meta, a, digest, main), "main": first, "second": other,
        # Les objectifs pris nettement passent d'abord ; rien à corriger : la liste va plus loin.
        "good": [_line(s, rows, a, digest) for s in sorted(at("tenu"), key=lambda s: not rows[s]["facts"].get("ahead") or s != "objectif")]
        [:5 if pick["more"] else 3],
        "bad": [_line(s, rows, a, digest) for s in sorted(at("rate"), key=lambda s: s != second)][:2]
        # Bien plus de morts que l'autre jungler, déjà comptées dans une autre étape : l'écart se dit quand même ici.
        + [_line(s, rows, a, digest) for s in STEPS if rows[s]["facts"].get("elsewhere")],
        "even": [{"id": s, "text": conseils.say(s, rows[s], foe)} for s in at("egal")
                 if not rows[s]["facts"].get("elsewhere")],
        "carry": _pace(digest.get("mes") or {}, a) if jungle else None,
        "ladder": _ladder(walk, jungle), "follow": _shown(walk, jungle), "trend": trend(games + [digest]),
        "streak": _streak(walk), "level": walk.level(main, rank) if main else None, "reason": reason,
        "silent": [] if reason and len(shared) == 1 else
        [{"id": s, "text": conseils.silent(s, rows[s]["why"], foe)} for s in silent]}
