"""Le résumé à lire entre deux parties : pourquoi, un point réussi, un point raté, un objectif. Quarante secondes.

Tout sort de parties terminées : la tienne (débrief déjà calculé, ou le seul fichier du replay pour le premier jet)
et les résumés de tes parties précédentes (`style.digest`). Rien n'est lu dans la partie ou la draft en cours.

- `build` : le résumé complet, quand l'analyse est finie ;
- `first` : le premier jet, tiré des chiffres de fin que contient le fichier du replay ;
- `payload` : la réponse de /api/brief/<id>, premier jet ou résumé complet, avec la progression.

En jungle, ce que tu travailles vient d'`axes`, le seul endroit qui choisit. Dans un autre rôle, un objectif plus simple est
choisi ici. Ni l'un ni l'autre n'est enregistré : ils se recalculent en rejouant tes parties dans l'ordre, avec une règle qui
les empêche de changer à chaque fois. Les mêmes parties donnent donc toujours le même travail.

Bibliothèque standard et modules purs seulement : ce fichier sert aussi au site.
"""
from __future__ import annotations

import re

from . import axes, recit, roles, style
from .economy import UNSPENT
from .geo import fmt_time
from .jungle import EARLY_END
from .lineup import SECTOR_WHERE, THROW
from .scoreboard import SAME
from .story import _join, _pl, _po

FORMAT = 2
MAX_WORDS = 120            # le résumé, titres des blocs compris (la ligne de progression vient après)
WORDS_PER_MINUTE = 180     # lecture tranquille, un œil ailleurs
WINDOW = 10                # « d'habitude » : tes dix dernières parties dans ce rôle, sans celle-ci
QUICK = 1200.0             # en dessous de 20 minutes, la partie est dite rapide
LEAD = 1000                # po d'écart entre les équipes à partir desquels l'une est vraiment devant
LATE_BACK = 240.0          # dans ce cas, le moment qui pèse se cherche à partir de quatre minutes avant l'écart
BALANCE = 3                # sans l'or minute par minute : moments clés gagnés de plus que de perdus pour mener
LATE = 0.75                # écart creusé après les trois quarts de la partie : elle s'est jouée sur la fin
CLEARLY = 2                # deux points réussis de plus que de ratés (ou l'inverse) : ta partie penche d'un côté

# À partir de quel écart avec la personne d'en face un domaine est réussi ou raté
FARM_GAP = 0.15
PRESENCE_GAP = 0.15        # en points de participation (0,15 : quinze points)
PRESENCE_FINE = 0.6        # à partir de là, ta présence n'est jamais dite ratée, même si l'autre en a encore plus
PRESENCE_LOW = 0.35        # en dessous, elle n'est jamais dite réussie
OBJECTIVES_GAP = 0.30
VISION_GAP = 0.25
DEATHS_GAP = 2
DEATHS_FEW = 3             # jusque-là, « rester en vie » n'est jamais dit raté…
DEATHS_MANY = 6            # … et à partir de là, jamais réussi
GOLD_GAP = 500             # po à 14:00
GOLD_RATE_GAP = 0.12       # sans l'or à 14:00 : l'or par minute
UNSPENT_BAD = 3            # or gardé en poche : à partir de trois fois dans la partie
# La macro : être au bon endroit aux moments clés
MACRO_LEAST = 4            # moments clés où ta position est connue
MACRO_THERE = 2 / 3.0      # réussi : sur place dans au moins deux sur trois
MACRO_FAR = 0.5            # raté : trop loin dans au moins la moitié
SEVERITY_MAX = 3.0         # un écart énorme ne compte pas plus de trois fois le seuil

# L'objectif
GOAL_STREAK = 3            # tenu trois fois de suite : acquis, on passe à un autre
GOAL_TRIES = 6             # six parties sans y arriver trois fois de suite : on change d'angle
GOAL_BLIND = 3             # trois parties de suite où il ne se mesure pas : on change aussi
GOAL_FAR = 1 / 3.0         # objectif « macro » : trop loin dans un moment clé sur trois, pas plus
GOAL_UNSPENT = 1           # objectif « dépenser » : la moitié de tes oublis habituels, mais jamais moins d'un permis
RECENT = 3                 # « les dernières », dans la ligne de progression

#: le domaine d'avant qui montre le mieux une étape de `axes`, pour la ligne de progression
OF_STEP = {"clear": "farm", "camps": "farm", "farm": "farm", "ganks": "presence", "decale": "presence", "lane": "deaths",
           "vie": "deaths", "avance": "gold", "objectif": "objectives", "pister": "macro", "suivre": "macro",
           "adc": "deaths", "vision": "vision", "poids": "presence"}
DOMAINS = ("macro", "deaths", "farm", "objectives", "presence", "gold", "vision")     # et l'ordre en cas d'égalité
LABEL = {"macro": "Macro", "deaths": "Rester en vie", "farm": "Farm", "objectives": "Objectifs",
         "presence": "Ganks et présence", "gold": "Or et objets", "vision": "Vision"}
#: l'onglet du débrief où le point se vérifie
TAB = {"macro": "moments", "deaths": "duels", "farm": "bilan", "objectives": "bilan", "presence": "bilan", "gold": "or",
       "vision": "bilan"}
#: titres des blocs de la page : ils comptent dans les 120 mots
HEADS = {"made": "Ce qui a fait la partie", "good": "Réussi", "bad": "Raté", "watch": "À revoir",
         "figures": "Les chiffres de fin", "goal": "Ta prochaine partie",
         "last": "Cette partie", "before": "Objectif d'avant"}
THERE = ("present", "died")
NAMES = {"MonkeyKing": "Wukong", "JarvanIV": "Jarvan IV", "Khazix": "Kha'Zix", "Chogath": "Cho'Gath", "Kaisa": "Kai'Sa",
         "Velkoz": "Vel'Koz", "RekSai": "Rek'Sai", "KogMaw": "Kog'Maw", "KSante": "K'Sante", "Belveth": "Bel'Veth",
         "Leblanc": "LeBlanc", "DrMundo": "Dr. Mundo", "Nunu": "Nunu et Willump", "Renata": "Renata Glasc",
         "FiddleSticks": "Fiddlesticks"}


# ---------------------------------------------------------------------------
# Une partie : ce qui est réussi, ce qui est raté
# ---------------------------------------------------------------------------

def _placed(d: dict) -> list[str]:
    """Les moments clés où ta position est connue, hors attente de réapparition (ça, c'est la mort d'avant).

    En lane, on n'attend pas d'une personne qu'elle soit partout au début : seuls les moments perdus après 14:00
    comptent (le résumé d'une partie ne garde pas l'heure des moments gagnés).
    """
    if d.get("lost") is None:
        return []
    cases = [c for _t, c in d["lost"]] + list(d.get("won") or []) if d["jungle"] else \
        [c for t, c in d["lost"] if t >= EARLY_END]
    return [c for c in cases if c in THERE or c in ("absent_near", "absent_far")]


def _ratio(pair: list | None) -> float | None:
    if not pair or max(pair) <= 0:
        return None
    return (pair[0] - pair[1]) / float(max(pair))


def _count(d: dict, k: int) -> int | None:
    """Combien de tes morts cochent cette case (2 : sans allié à côté, 3 : sous une tourelle adverse) ?"""
    rows = d.get("deaths")
    if rows is None or d.get("cut") or not d.get("exact") or d.get("kda") is None or any(r[k] is None for r in rows):
        return None
    return sum(1 for r in rows if r[k])


def _judge(gap: float, step: float) -> tuple[str, float]:
    """(« good », « bad » ou « even », ampleur : 1 au seuil, SEVERITY_MAX au plus)."""
    size = abs(gap) / step
    if size < 1 - 1e-9:
        return "even", 0.0
    return ("good" if gap > 0 else "bad"), min(SEVERITY_MAX, size)


def marks(d: dict) -> dict:
    """{domaine : (« good » | « bad » | « even » | None si ça ne se voit pas, ampleur)} pour une partie."""
    ax, out = d["axes"], {}
    farm = _ratio(ax["farm" if d["jungle"] else "farm_all"])
    support = d.get("role") == "UTILITY"
    if farm is not None and not support:
        out["farm"] = _judge(farm, FARM_GAP)
    if ax["kp"]:
        out["presence"] = _judge(ax["kp"][0] - ax["kp"][1], PRESENCE_GAP)
    for key, step in (("objectives", OBJECTIVES_GAP), ("vision", VISION_GAP)):
        if _ratio(ax[key]) is not None:
            out[key] = _judge(_ratio(ax[key]), step)
    if ax["survival"]:
        out["deaths"] = _judge(ax["survival"][1] - ax["survival"][0], DEATHS_GAP)
    if not support:
        if ax["early"]:
            out["gold"] = _judge(ax["early"][0] - ax["early"][1], GOLD_GAP)
        elif _ratio(ax["gold"]) is not None:
            out["gold"] = _judge(_ratio(ax["gold"]), GOLD_RATE_GAP)
        kept = len(d.get("unspent") or [])
        if kept >= UNSPENT_BAD and out.get("gold", ("even",))[0] == "even":
            out["gold"] = ("bad", min(SEVERITY_MAX, kept / float(UNSPENT_BAD)))
    placed = _placed(d)
    if len(placed) >= MACRO_LEAST:
        there = sum(1 for c in placed if c in THERE) / float(len(placed))
        far = placed.count("absent_far") / float(len(placed))
        if far >= MACRO_FAR - 1e-9:
            out["macro"] = ("bad", 1 + 4 * (far - MACRO_FAR))
        elif there >= MACRO_THERE - 1e-9 and d["jungle"]:
            out["macro"] = ("good", 1 + 6 * (there - MACRO_THERE))
        else:
            out["macro"] = ("even", 0.0)
    # L'écart ne dit pas tout : 71 % de participation n'est pas un raté, six morts ne sont pas une réussite.
    if ax["kp"] and out["presence"][0] == ("bad" if ax["kp"][0] >= PRESENCE_FINE else
                                           "good" if ax["kp"][0] < PRESENCE_LOW else ""):
        out["presence"] = ("even", 0.0)
    if ax["survival"] and out["deaths"][0] == ("bad" if ax["survival"][0] <= DEATHS_FEW else
                                               "good" if ax["survival"][0] >= DEATHS_MANY else ""):
        out["deaths"] = ("even", 0.0)
    return {k: out.get(k, (None, 0.0)) for k in DOMAINS}


def _tally(m: dict) -> tuple[int, int]:
    """(réussis, ratés). Le farm et l'or racontent presque la même chose : ensemble, ils ne comptent qu'une fois."""
    kinds = [m[k][0] for k in DOMAINS if k != "gold" or m["gold"][0] != m["farm"][0]]
    return kinds.count("good"), kinds.count("bad")


def _against(d: dict) -> str:
    return "pour " + d["rival_name"] if d.get("rival_name") else "en face"


def _say(domain: str, kind: str, d: dict, at: float | None = None) -> str:
    """Le constat chiffré d'un domaine. `at` : l'heure du moment le plus lourd, quand on la connaît."""
    ax, foe = d["axes"], _against(d)
    if domain == "farm":
        if d["jungle"]:
            return "%s de jungle, contre %d %s." % (_pl(int(ax["farm"][0]), "monstre", "monstres"), ax["farm"][1], foe)
        return "%s sbires par minute, contre %s %s." % (
            style._dec(ax["farm_all"][0]), style._dec(ax["farm_all"][1]), foe)
    if domain == "presence":
        return "%s de participation aux éliminations, contre %s %s." % (
            style._pct(ax["kp"][0]), style._pct(ax["kp"][1]), foe)
    if domain == "objectives":
        return "%s dégâts aux objectifs, contre %s %s." % (_po(ax["objectives"][0]), _po(ax["objectives"][1]), foe)
    if domain == "vision":
        return "%s de vision par minute, contre %s %s." % (
            style._dec(ax["vision"][0], 2), style._dec(ax["vision"][1], 2), foe)
    if domain == "deaths":
        a, b = int(ax["survival"][0]), int(ax["survival"][1])
        text = _pl(a, "mort", "morts") if a else "Aucune mort"
        if kind == "bad":
            alone, tower, paid = _count(d, 2) or 0, _count(d, 3) or 0, len(d.get("paid") or [])
            if alone >= style.REPEAT:
                text += ", dont %d sans allié à côté" % alone
            elif tower >= style.REPEAT:
                text += ", dont %d sous leurs tourelles" % tower
            elif paid >= style.REPEAT:
                text += ", dont %d suivies d'un objectif ou d'une tourelle perdus" % paid
        return "%s, contre %s %s." % (text, b or "aucune", foe)
    if domain == "gold":
        gap = ax["early"][0] - ax["early"][1] if ax["early"] else None
        if gap is not None and abs(gap) >= GOLD_GAP:
            return "%s po %s sur %s à %s." % (_po(abs(gap)), "d'avance" if gap > 0 else "de retard",
                                              d.get("rival_name") or "la personne d'en face", fmt_time(EARLY_END))
        if gap is None and ax["gold"] and abs(_ratio(ax["gold"]) or 0) >= GOLD_RATE_GAP:
            return "%s po par minute, contre %s %s." % (_po(ax["gold"][0]), _po(ax["gold"][1]), foe)
        if kind == "bad":
            return "Trop d'or gardé en poche %d fois, dès %s." % (len(d["unspent"]), fmt_time(d["unspent"][0]))
        return "À égalité, ou presque."
    placed = _placed(d)
    what = "moments clés" if d["jungle"] else "moments perdus après %s" % fmt_time(EARLY_END)
    if kind == "good":
        return "Sur place dans %d des %d %s." % (sum(1 for c in placed if c in THERE), len(placed), what)
    return "Trop loin dans %d des %d %s%s." % (placed.count("absent_far"), len(placed), what,
                                               ", dont celui de " + fmt_time(at) if at is not None else "")


# ---------------------------------------------------------------------------
# Les parties précédentes : « d'habitude »
# ---------------------------------------------------------------------------

def _same_role(a: dict, b: dict) -> bool:
    return a["jungle"] if b["jungle"] else (not a["jungle"] and a.get("role") == b.get("role"))


def _past(history, d: dict | None) -> list[dict]:
    """Tes parties précédentes dans le même rôle, de la plus ancienne à la plus récente, avec leur « id »."""
    rows = []
    for h in history if isinstance(history, (list, tuple)) else []:
        clean = style._clean(h)
        if clean and (d is None or _same_role(clean, d)):
            rows.append(dict(clean, id=style._text(h.get("id")), marks=marks(clean)))
    if d is None and rows:                         # rôle de cette partie inconnu : celui que tu joues le plus
        jungle = sum(1 for r in rows if r["jungle"]) * 2 >= len(rows)
        rows = [r for r in rows if r["jungle"]] if jungle else [r for r in rows if _same_role(r, rows[-1])]
    return style._sorted(rows)


def habit(domain: str, past: list[dict]) -> dict | None:
    """Ce que tu fais d'habitude ici : « fort », « faible », « egal », « varie ». None : trop peu de parties."""
    known = [g["marks"][domain][0] for g in past[-WINDOW:] if g["marks"][domain][0]]
    n, good, bad = len(known), known.count("good"), known.count("bad")
    if n < style.MIN_GAMES:
        return None
    kind = "fort" if style._often(good, n) else "faible" if style._often(bad, n) else \
        "egal" if style._often(n - good - bad, n) else "varie"
    return {"kind": kind, "good": good, "bad": bad, "n": n, "all": n == len(past[-WINDOW:])}


def _times_in(hits: int, h: dict) -> str:
    n = h["n"]
    if not h["all"]:                               # certaines parties ne permettaient pas d'en juger : on le dit
        return ("dans les %d parties précédentes où ça se mesure" % n if hits == n else
                "dans %d des %d parties précédentes où ça se mesure" % (hits, n))
    if hits == n:
        return "dans tes %d parties précédentes" % n
    return "dans %d de tes %d parties précédentes" % (hits, n)


def _habit_text(h: dict | None, kind: str) -> str | None:
    """Toujours un compte, jamais « ça dépend » : c'est le compte qui apprend quelque chose."""
    if h is None:
        return None
    if kind == "good":
        if h["kind"] == "fort":
            return "Comme d'habitude : réussi %s." % _times_in(h["good"], h)
        if h["kind"] == "faible":
            return "C'est mieux que d'habitude : raté %s." % _times_in(h["bad"], h)
        return "Réussi aussi %s." % _times_in(h["good"], h) if h["good"] else \
            "Une première : jamais réussi %s." % _times_in(h["n"], h)
    if h["kind"] == "fort":
        return "D'habitude, c'est ton point fort : réussi %s." % _times_in(h["good"], h)
    if h["kind"] == "faible":
        return "Ça revient : raté %s." % _times_in(h["bad"], h)
    return "Raté aussi %s." % _times_in(h["bad"], h) if h["bad"] else \
        "C'est nouveau : jamais raté %s." % _times_in(h["n"], h)


# ---------------------------------------------------------------------------
# L'objectif d'un rôle sans module : choisi une fois, suivi de partie en partie
# ---------------------------------------------------------------------------

def _not_behind(pair: list | None) -> bool | None:
    return None if not pair or max(pair) <= 0 else pair[0] >= pair[1] * (1 - SAME)


def _contacts(d: dict) -> int | None:
    p = d.get("path")
    return sum(p["contacts"].values()) if p and p["early"] and p["contacts"] else None


def _far(d: dict) -> tuple[int, int] | None:
    placed = _placed(d)
    return (placed.count("absent_far"), len(placed)) if len(placed) >= MACRO_LEAST else None


def _versus(pair: list, write) -> str:
    return "%s contre %s en face" % (write(pair[0]), write(pair[1]).split(" ")[0])


def _measure(key: str, target, d: dict) -> tuple[bool | None, str]:
    """(tenu ?, ce qui a été mesuré). None : cette partie ne permet pas de le dire."""
    ax = d["axes"]
    if key == "farm":
        pair = ax["farm" if d["jungle"] else "farm_all"]
        ok = _not_behind(pair)
        unit = "%s monstres" if d["jungle"] else "%s sbires par minute"
        return ok, "" if ok is None else _versus(pair, lambda v: unit % style._dec(v))
    if key in ("objectives", "vision"):
        ok = _not_behind(ax[key])
        return ok, "" if ok is None else _versus(
            ax[key], lambda v: _po(v) + " dégâts" if key == "objectives" else
            style._dec(v, 2) + " de vision par minute")
    if key == "ganks":
        n = _contacts(d)
        return (None, "") if n is None else (n >= target, "%s avant %s" % (
            _pl(n, "gank", "ganks"), fmt_time(EARLY_END)))
    if key == "kp":
        return (None, "") if not ax["kp"] else (ax["kp"][0] >= target - 0.005,
                                               style._pct(ax["kp"][0]) + " de participation")
    if key == "deaths":
        n = d["kda"][1] if d.get("kda") else None
        return (None, "") if n is None else (n <= target, _pl(n, "mort", "morts"))
    if key in ("alone", "tower"):
        n = _count(d, 2 if key == "alone" else 3)
        return (None, "") if n is None else (n <= target, "%s %s" % (
            _pl(n, "mort", "morts") if n else "aucune mort",
            "sans allié à côté" if key == "alone" else "sous leurs tourelles"))
    if key == "unspent":
        rows = d.get("unspent")
        return (None, "") if rows is None else (len(rows) <= target, "trop d'or en poche %d fois" % len(rows)
                                                if rows else "jamais trop d'or en poche")
    far = _far(d)
    return (None, "") if far is None else (far[0] <= GOAL_FAR * far[1] + 1e-9,
                                           "trop loin dans %d des %d moments" % far)


def goal_text(goal: dict, jungle: bool) -> str:
    """L'objectif, dit comme une action, avec ce qui permet de vérifier."""
    foe, n = "l'autre jungler" if jungle else "ton vis-à-vis", goal["target"]
    until = fmt_time(EARLY_END)
    return {
        "farm": ("Entre deux ganks, prends un camp" if jungle else "Ne laisse pas filer une vague")
        + " : au moins autant de farm que %s." % foe,
        "objectives": "Sois en place avant le dragon, le héraut et le baron : tape-les au moins autant que %s." % foe,
        "vision": "Pose une balise avant chaque objectif : au moins autant de vision que %s." % foe,
        "ganks": "Avant %s, tente au moins %s ganks." % (until, n),
        "kp": "Quand ça se bat à ta portée, vas-y : au moins %s de participation aux éliminations." % (
            style._pct(n) if isinstance(n, float) else n),
        "deaths": "Vie basse, tu rentres : %s morts au plus." % n,
        "alone": "Sans allié à côté, tu recules : une seule mort isolée au plus.",
        "tower": "Aucune mort sous leurs tourelles : n'y entre que si tu peux en sortir.",
        "unspent": "Dès %s po en poche, rentre dépenser : %s au plus." % (_po(UNSPENT), _pl(n or 0, "oubli", "oublis")),
        "macro": "Avant chaque %s, regarde où ça va se battre : trop loin une fois sur %d, pas plus." % (
            "camp" if jungle else "vague", round(1 / GOAL_FAR)),
    }[goal["key"]]


def _aim(domain: str, games: list[dict]) -> tuple[str, object]:
    """L'objectif précis d'un domaine et sa cible, réglée sur tes propres parties. `games` finit par la dernière."""
    d, window = games[-1], games[-WINDOW:]
    if domain == "deaths":
        for key, k, target in (("alone", 2, 1), ("tower", 3, 0)):
            if (_count(d, k) or 0) >= style.REPEAT:
                return key, target
        usual = style._median([g["kda"][1] for g in window if g.get("kda")])
        return "deaths", max(2, int(usual) - 1) if usual is not None else 4
    if domain == "presence":
        mine, theirs = _contacts(d), (d.get("path") or {}).get("rival_contacts")
        if mine is not None and theirs is not None and mine < theirs:
            usual = style._median([_contacts(g) for g in window])
            return "ganks", int(min(8, max(3, int(usual) + 1)))
        usual = style._median([g["axes"]["kp"][0] for g in window if g["axes"]["kp"]]) or 0.45
        return "kp", min(0.7, max(0.4, round(20 * usual) / 20.0 + 0.05))
    if domain == "gold":
        kept = [len(g["unspent"]) for g in window if g.get("unspent") is not None]
        if len(d.get("unspent") or []) > GOAL_UNSPENT:
            return "unspent", max(GOAL_UNSPENT, int(style._median(kept)) // 2)
        return "farm", None                        # l'or se gagne d'abord dans les camps et les vagues
    return domain, None


def _choose(games: list[dict], avoid: str | None) -> dict:
    """Le point raté le plus souvent dans tes dernières parties, celle-ci comprise, et mesurable dans celle-ci.

    Un point aussi souvent réussi que raté passe après, et un point fort en dernier. À égalité, le plus marqué dans
    cette partie, puis un domaine où l'objectif n'est pas déjà atteint. `avoid` : l'objectif qu'on vient de quitter.
    """
    d, window = games[-1], games[-WINDOW:]
    best, best_rank = None, None
    for i, domain in enumerate(DOMAINS):
        key, target = _aim(domain, games)
        ok = _measure(key, target, d)[0]
        if ok is None:
            continue
        kinds = [g["marks"][domain][0] for g in window]
        now, bad, good = d["marks"][domain], kinds.count("bad"), kinds.count("good")
        shown = "farm" if key == "farm" else domain       # le même objectif ne doit pas revenir sous un autre nom
        rank = (shown != avoid, not style._often(good, len(kinds) - kinds.count(None)), 2 * bad - good,
                now[1] if now[0] == "bad" else 0.0, not ok, -i)
        if best_rank is None or rank > best_rank:
            best, best_rank = {"domain": shown, "key": key, "target": target}, rank
    best = best or {"domain": "deaths", "key": "deaths", "target": 4}
    return dict(best, tries=0, kept=0, streak=0, blind=0)


def _step(goal: dict | None, games: list[dict]) -> tuple[dict, dict | None]:
    """Une partie de plus : (objectif pour la suivante, ce qu'est devenu le précédent)."""
    if goal is None:
        return _choose(games, None), None
    ok, seen = _measure(goal["key"], goal["target"], games[-1])
    goal = dict(goal)
    if ok is None:
        goal["blind"] += 1
    else:
        goal.update(blind=0, tries=goal["tries"] + 1, kept=goal["kept"] + ok, streak=goal["streak"] + 1 if ok else 0)
    end = "done" if goal["streak"] >= GOAL_STREAK else "worn" if goal["tries"] >= GOAL_TRIES else \
        "blind" if goal["blind"] >= GOAL_BLIND else None
    last = {"status": "inconnu" if ok is None else "tenu" if ok else "rate", "seen": seen, "end": end, "goal": goal,
            "near": _near(goal["key"], games[-1])}
    return (_choose(games, goal["domain"]) if end else goal), last


def _follow(past: list[dict], d: dict | None) -> tuple[dict | None, dict | None]:
    """Rejoue l'objectif depuis ta première partie. `d` : celle-ci (None : elle ne compte pas)."""
    goal, last = None, None
    for i in range(len(past)):
        goal, _ = _step(goal, past[:i + 1])
    if d is not None:
        goal, last = _step(goal, past + [d])
    return goal, last


def _goal_block(goal: dict, last: dict | None, jungle: bool) -> dict:
    out = {"domain": goal["domain"], "label": LABEL[goal["domain"]], "key": goal["key"], "target": goal["target"],
           "text": goal_text(goal, jungle), "tries": goal["tries"], "kept": goal["kept"], "new": goal["tries"] == 0}
    before = last["goal"] if last else None
    if last and last["end"]:
        out["new"] = True
        if (goal["key"], goal["target"]) == (before["key"], before["target"]):       # rien d'autre à te proposer
            out["follow"] = "On garde le même : c'est le seul point mesuré."
            return out
        out["follow"] = {"done": "Nouvel objectif.",
                         "worn": "On change d'angle : l'ancien a été tenu %d fois sur %d." % (
                             before["kept"], before["tries"]) if before["kept"] else
                         "On change d'angle : %d essais sans le tenir." % before["tries"],
                         "blind": "On change : l'ancien ne se mesurait plus."}[last["end"]]
    elif goal["streak"]:
        left = GOAL_STREAK - goal["streak"]
        out["follow"] = "Encore %s et c'est acquis." % ("une fois" if left == 1 else "%d fois de suite" % left)
    elif goal["tries"]:
        out["follow"] = "On garde le même : tenu %d fois sur %d." % (goal["kept"], goal["tries"]) if goal["kept"] \
            else "On garde le même : pas encore tenu."
    else:
        out["follow"] = "On garde le même." if before else "Premier objectif."
        out["new"] = not before
    return out


def _kept_text(ok: bool, seen: str, near: bool) -> str:
    return "%s : %s." % ("Tenu, à peu de chose près" if ok and near else "Tenu" if ok else "Pas tenu", seen)


def _near(key: str, d: dict) -> bool:
    """« Au moins autant », tenu à la marge du bilan près (5 %) : « tenu » avec un chiffre plus bas surprendrait."""
    pair = d["axes"].get("farm_all" if key == "farm" and not d["jungle"] else key)
    return key in ("farm", "objectives", "vision") and bool(pair) and pair[0] < pair[1]


def _last_block(last: dict | None, jungle: bool) -> dict | None:
    if not last:
        return None
    goal = last["goal"]
    if last["end"] == "done":
        text = "Acquis : tenu %d fois de suite." % GOAL_STREAK
    elif last["status"] == "inconnu":
        text = "Pas mesurable cette fois."
    else:
        text = _kept_text(last["status"] == "tenu", last["seen"], last["near"])
    return {"status": last["status"], "end": last["end"], "domain": goal["domain"], "label": LABEL[goal["domain"]],
            "head": HEADS["before" if last["end"] else "last"], "text": text, "goal": goal_text(goal, jungle)}


# ---------------------------------------------------------------------------
# Ce qui a fait la partie
# ---------------------------------------------------------------------------

def _thing(label: str, count: int) -> str:
    """« Dragon infernal » → « un dragon », « tourelle extérieure top » deux fois → « 2 tourelles »."""
    low = label.lower()
    for word, one, many in (("dragon ancestral", "le dragon ancestral", "%d dragons ancestraux"),
                            ("dragon", "un dragon", "%d dragons"), ("tourelle", "une tourelle", "%d tourelles"),
                            ("inhibiteur", "un inhibiteur", "%d inhibiteurs"), ("larve", "les larves", "les larves"),
                            ("baron", "le baron", "%d barons"), ("héraut", "le héraut", "%d hérauts")):
        if low.startswith(word):
            return one if count < 2 else many.replace("%d", str(count))
    return label


def _word(label: str) -> str:
    low = label.lower()
    return low if low.startswith("dragon ancestral") else low.split(" ")[0]


def _moment(m: dict, team: str, good: bool) -> tuple[str, str]:
    """(heure, ce qui se passe) : « 23:34 », « 4 morts dans ton équipe, puis le baron pour eux »."""
    foe = "red" if team == "blue" else "blue"
    won, lost = m["kills"][team], m["kills"][foe]
    taken: dict[str, list] = {}
    for k in m.get("marks") or []:
        if k["kind"] != "death" and (k["team"] == team) == good and k.get("label"):
            taken.setdefault(_word(k["label"]), []).append(k["label"])
    things = [_thing(v[0], len(v)) for v in list(taken.values())[:2]]
    main, back = (won, lost) if good else (lost, won)
    text = ""
    if main:
        text = _pl(main, "élimination", "éliminations") if good else _pl(main, "mort", "morts") + " dans ton équipe"
        if back:
            text += " pour " + (_pl(back, "mort", "morts") if good else _pl(back, "élimination", "éliminations"))
    if things:
        text += (", puis " if text else "") + " et ".join(things) + (" pour ton équipe" if good else " pour eux")
    if not text:
        text = "un combat " + ("gagné" if good else "perdu")
    return ("" if m.get("exact", True) else "vers ") + fmt_time(m["t0"]), text


def _lead(a: dict, team: str) -> list[tuple[float, float]]:
    """L'écart d'or de ton équipe, minute par minute, sur toute la partie (vide si on ne l'a pas en entier)."""
    if a.get("whole"):                             # capture coupée : l'or de la partie filmée ne dit pas la suite
        blue = a["whole"].get("lead") or {}
        return [(t, v if team == "blue" else -v) for t, v in zip(blue.get("t") or [], blue.get("v") or [])]
    series = (((a.get("economy") or {}).get(team) or {}).get("lead") or {}).get("gold") or {}
    return [(t, v) for t, v in zip(series.get("t") or [], series.get("v") or []) if v is not None]


def _despite(win: bool, gap: float) -> str:
    return "%s à l'or : encore %s po %s à la fin." % (
        "Partie gagnée en étant derrière" if win else "Partie perdue en étant devant", _po(gap),
        "de retard" if win else "d'avance")


def _course(lead: list[tuple[float, float]], win: bool | None) -> tuple[str | None, str, float, float]:
    """Le déroulé lu dans l'or : (phrase, sorte, début et fin du passage où chercher le moment qui pèse)."""
    end = lead[-1][0] if lead else 1e9
    if len(lead) < 4 or win is None:
        return None, "inconnu", 0.0, 1e9
    sign = 1 if win else -1
    own = [(t, sign * v) for t, v in lead]                    # vu de l'équipe qui gagne
    low_t, low = min(own, key=lambda p: p[1])
    turn = next((i for i in range(len(own) - 1, -1, -1) if own[i][1] <= 0), -1) + 1      # après, plus jamais rejointe
    since, lead_by = next(((t, v) for t, v in own[turn:] if v >= LEAD), (None, 0))
    if own[-1][1] <= -LEAD:
        return _despite(win, -own[-1][1]), "contre", 0.0, end
    if low <= -THROW:
        back = own[turn][0] if turn < len(own) else end
        if turn >= len(own) - 1:
            text = "%s po %s à %s, %s dans les dernières minutes." % (
                _po(-low), "de retard" if win else "d'avance", fmt_time(low_t), "rattrapés" if win else "perdus")
        elif win:
            text = "%s po de retard à %s, puis ton équipe repasse devant à %s pour de bon." % (
                _po(-low), fmt_time(low_t), fmt_time(back))
        else:
            text = "%s po d'avance à %s, plus rien à %s." % (_po(-low), fmt_time(low_t), fmt_time(back))
        return text, "retournee", low_t, back
    # Avant l'écart définitif, une équipe a-t-elle déjà été vraiment devant ? Alors la partie n'était pas « serrée ».
    swung = any(abs(v) >= LEAD for t, v in own if since is None or t < since)
    if since is None:
        if swung:
            return "Aucune équipe ne garde longtemps l'avantage à l'or.", "partagee", 0.0, end
        return "Partie serrée à l'or jusqu'au bout : jamais %s po d'écart." % _po(LEAD), "serree", 0.0, end
    late = since > LATE * end
    at = ("dès " if since <= EARLY_END else "à ") + fmt_time(since)
    if late:
        text = "%s : %s po %s à %s seulement." % (
            "L'écart se fait sur la fin" if swung else "Partie longtemps serrée", _po(lead_by),
            "d'avance" if win else "de retard", fmt_time(since))
    elif win:
        text = "Ton équipe a %s po d'avance %s et reste devant jusqu'au bout." % (_po(lead_by), at)
    else:
        text = "Ton équipe se fait distancer : %s po de retard %s, jamais rattrapés." % (_po(lead_by), at)
    return (text, "tardive" if late else "gardee" if win else "distancee",
            max(0.0, since - LATE_BACK) if late else 0.0, end)


def _balance(moments: list[dict], team: str, win: bool | None, length: float) -> tuple[str | None, str, float, float]:
    """Le même déroulé, sans l'or minute par minute : on compte les moments clés gagnés et perdus, dans l'ordre."""
    sign = {"good": 1, "bad": -1}
    row = [(m["t0"], sign[m["views"][team]["verdict"]] * (1 if win else -1)) for m in moments
           if m["views"][team]["verdict"] in sign]
    if win is None or len(row) < MACRO_LEAST:
        return None, "inconnu", 0.0, 1e9
    sums, total = [], 0
    for _t, v in row:
        total += v
        sums.append(total)
    first, second = ("perd", "gagne") if win else ("gagne", "perd")
    won, k = sum(1 for _t, v in row if v > 0), sums.index(min(sums)) + 1
    if sums[k - 1] <= -BALANCE and total - sums[k - 1] >= BALANCE:      # un vrai creux, puis un vrai retour
        text = "Ton équipe %s %d des %d premiers moments clés, puis en %s %d des %d suivants, à partir de %s." % (
            first, sum(1 for _t, v in row[:k] if v < 0), k, second, sum(1 for _t, v in row[k:] if v > 0), len(row) - k,
            fmt_time(row[k][0]))
        return text, "retournee", row[k - 1][0], 1e9
    since = next((i for i in range(len(row) - 1, -1, -1) if sums[i] <= 0), -1) + 1
    text = "Ton équipe %s %d des %d moments clés" % (second, won, len(row))
    if total < BALANCE:
        return text + ".", "serree", 0.0, 1e9
    late = row[since][0] > LATE * length
    return "%s et %s à partir de %s." % (text, "mène" if win else "court après", fmt_time(row[since][0])), \
        "tardive" if late else "gardee" if win else "distancee", 0.0, 1e9


def _made(a: dict, team: str, win: bool | None, carried: bool, meta: dict | None = None) -> dict:
    """Une ou deux phrases avec heure et chiffre, et le moment à ouvrir. `meta` : les totaux, si le déroulé manque."""
    moments = (a.get("story") or {}).get("moments") or []
    text, course, t0, t1 = _course(_lead(a, team), win)
    if text is None and not a.get("whole"):
        text, course, t0, t1 = _balance(moments, team, win, a["length"])
    if not _lead(a, team) and win is not None:       # l'or de la fin a le dernier mot sur le compte des moments
        gap = _gap(_total(meta or {}, team, "gold")) or 0
        if gap * (1 if win else -1) <= -LEAD:
            text, course, t0, t1 = _despite(win, abs(gap)), "contre", 0.0, 1e9
        elif course == "serree" and abs(gap) >= LEAD:
            text, course = None, "simple"
    text = text or _totals(meta or {}, team)
    said = [text] if text else []
    if carried and not a.get("whole"):
        line = ((a.get("lineup") or {}).get("teams") or {}).get(team) or {}
        end = line.get("conclusion") or {}           # le même poste que la conclusion du débrief
        sector = next((s for s in line.get("sectors") or [] if s["key"] == end.get("sector")), None)
        if sector and (a.get("me") or {}).get("champion") not in sector["us"] and (sector.get("gold_end") or 0) >= LEAD:
            said = ["C'est %s que ton équipe s'est le plus détachée : %s po d'avance à la fin." % (
                SECTOR_WHERE[sector["key"]], _po(sector["gold_end"]))]
    good = win is not False
    wanted = "good" if good else "bad"
    pool = [m for m in moments if m["views"][team]["verdict"] == wanted]
    if win is None and not pool:
        good = False
        pool = [m for m in moments if m["views"][team]["verdict"] == "bad"]
    inside = [m for m in pool if t0 - 60 <= m["t0"] <= t1 + 60] or pool
    top = max(inside, key=lambda m: abs(m["views"][team]["swing"])) if inside else None
    if top and sum(top["kills"].values()) < 2 and not any(k["kind"] != "death" for k in top["marks"]):
        top = None                                   # une élimination isolée n'a pas « fait la partie »
    if top:
        when, what = _moment(top, team, good)
        said.append("Le moment qui pèse le plus%s : %s, %s." % (
            ", dans la partie filmée" if a.get("whole") else "", when, what))
    if not said:
        said = ["Aucun moment clé n'a été repéré : le déroulé manque."]
    return {"head": HEADS["made"], "parts": said, "text": " ".join(said), "course": course,
            "t": top["t0"] if top else None, "moment": top["id"] if top else None, "tab": "moments"}


def _other_moment(a: dict, team: str, good: bool, skip: int | None) -> dict | None:
    """Quand aucun chiffre ne ressort : un moment précis à garder, ou à revoir."""
    told = a.get("story") or {}
    order = ((told.get("summary") or {}).get(team) or {}).get("best" if good else "worst") or []
    by = {m["id"]: m for m in told.get("moments") or []}
    rows = [by[i] for i in order if i in by]
    if good:
        rows = [m for m in rows if m["views"][team].get("case") in ("present",)]
    rows = [m for m in rows if m["id"] != skip] or rows
    if not rows:
        return None
    m = rows[0]
    when, what = _moment(m, team, good)
    case = "died" if (m["views"][team].get("case") or "").startswith("died") else m["views"][team].get("case")
    say = "tu y es" if case == "present" else style.CASE_SAY.get(case)
    text = "%s, %s%s." % (when[0].upper() + when[1:], what, " ; " + say if say else "")
    if m["id"] == skip and say:                    # déjà raconté juste au-dessus : on ne dit que ta place
        text = "Au moment qui pèse le plus, %s%s, %s." % ("" if when.startswith("vers") else "à ", when, say)
    return {"domain": None, "label": "Un moment", "text": text, "habit": None, "t": m["t0"], "moment": m["id"],
        "tab": "moments", "times": []}


# ---------------------------------------------------------------------------
# Assemblage
# ---------------------------------------------------------------------------

def _heaviest(a: dict | None, team: str | None, case: str) -> dict | None:
    rows = [m for m in ((a or {}).get("story") or {}).get("moments") or []
            if m["views"][team].get("case") == case and m["views"][team]["verdict"] in ("good", "bad")]
    weigh = lambda m: (m["views"][team]["verdict"] == "bad", abs(m["views"][team]["swing"]))      # noqa: E731
    return max(rows, key=weigh) if rows else None


def _point(domain: str, kind: str, d: dict, habits: dict, a: dict | None = None, team: str | None = None) -> dict:
    h, t, moment, times = habits.get(domain), None, None, []
    if domain == "macro" and kind == "bad":
        times = [x for x, c in d["lost"] if c == "absent_far" and (d["jungle"] or x >= EARLY_END)]
        m = _heaviest(a, team, "absent_far")
        if m and (d["jungle"] or m["t0"] in times):
            t, moment = m["t0"], m["id"]
    elif domain == "deaths" and kind == "bad":
        k = next((k for k in (2, 3) if (_count(d, k) or 0) >= style.REPEAT), None)
        times = [r[0] for r in d.get("deaths") or [] if k is None or r[k]]
    elif domain == "gold" and kind == "bad":
        said = _say(domain, kind, d, t)                # le lien mène à l'heure dite dans la phrase
        times = [EARLY_END] if fmt_time(EARLY_END) in said else list(d.get("unspent") or []) if "poche" in said else []
    tab = TAB[domain]
    return {"domain": domain, "label": LABEL[domain], "text": _say(domain, kind, d, t),
            "habit": dict(h, text=_habit_text(h, kind)) if h else None,
            "t": t if t is not None else (times or [None])[0], "moment": moment, "tab": tab, "times": times[:6]}


#: deux façons de mesurer si tu es dans les coups : « réussi » pour l'une et « raté » pour l'autre se contrediraient
TWINS = {"macro": "presence", "presence": "macro"}


def _pick(m: dict, kind: str, habits: dict, goal_domain: str | None, other: str | None = None) -> str | None:
    """Le domaine à montrer : le plus marqué, avec un point de plus s'il sort de tes habitudes (ou, côté raté, s'il
    y revient), et un de plus, côté raté, si c'est celui de ton objectif. `other` : le point déjà choisi en face."""
    news = ("faible",) if kind == "good" else ("fort", "faible")
    rows = [(m[k][1] + (1 if (habits.get(k) or {}).get("kind") in news else 0)
             + (1 if kind == "bad" and k == goal_domain else 0), -i, k)
            for i, k in enumerate(DOMAINS) if m[k][0] == kind and (other is None or TWINS.get(k) != other)]
    return max(rows)[2] if rows else None


def _both(m: dict, habits: dict, goal_domain: str | None) -> tuple[str | None, str | None]:
    """(point réussi, point raté) : le raté d'abord, c'est lui qui se travaille."""
    bad = _pick(m, "bad", habits, goal_domain)
    return _pick(m, "good", habits, None, bad), bad


TITLES = {
    "avance_perdue": "Défaite : une avance perdue.", "fort_lache": "Défaite : ton point fort a lâché.",
    "faiblesse": "Défaite : ton point faible est revenu.", "bien_joue": "Défaite, mais tu as fait ta part.",
    "distancee": "Défaite : l'écart ne s'est pas refermé.", "portee": "Victoire, surtout grâce à ton équipe.",
    "retournee": "Victoire : partie retournée.", "malgre": "Victoire malgré ton point faible.",
    "serree_v": "Victoire dans une partie serrée.", "serree_d": "Défaite dans une partie serrée.",
    "gardee": "Victoire : avantage pris, puis gardé.", "derriere": "Victoire, avec moins d'or qu'en face.",
    "devant": "Défaite, avec plus d'or qu'en face.", "sur_la_fin": " : ça s'est joué sur la fin.",
}


def _case(win: bool | None, course: str, tally: tuple[int, int], bad: dict | None, length: float) -> str:
    """Le scénario de la partie. Le premier qui convient l'emporte."""
    good_n, bad_n = tally
    habit_kind = ((bad or {}).get("habit") or {}).get("kind")
    if win is None:
        return "inconnu"
    if win:
        if bad_n - good_n >= CLEARLY:
            return "portee"
        rows = [("retournee", course == "retournee"), ("malgre", habit_kind == "faible"),
                ("rapide", length < QUICK), ("gardee", course == "gardee"), ("sur_la_fin", course == "tardive"),
                ("derriere", course == "contre"), ("serree_v", course == "serree")]
    else:
        rows = [("avance_perdue", course == "retournee"), ("bien_joue", good_n - bad_n >= CLEARLY),
                ("fort_lache", habit_kind == "fort"), ("faiblesse", habit_kind == "faible"),
                ("rapide", length < QUICK), ("distancee", course == "distancee"), ("sur_la_fin", course == "tardive"),
                ("devant", course == "contre"), ("serree_d", course == "serree")]
    return next((k for k, ok in rows if ok), "simple")


def _title(case: str, win: bool | None, length: float) -> str:
    word = "Victoire" if win else "Défaite"
    if win is None:
        return "Partie finie, résultat non connu."
    if case == "sur_la_fin":
        return word + TITLES[case]
    if case == "rapide":
        return "%s rapide, en %d minutes." % (word, length // 60)
    return TITLES.get(case) or word + "."


def _words(text: str | None) -> int:
    return sum(1 for w in (text or "").split() if re.search(r"\w", w))


def spoken(b: dict) -> list[str]:
    """Le texte du résumé tel que la page l'affiche, titres des blocs compris."""
    out = [b.get("title"), b.get("sub")]
    if b.get("made"):
        out += [b["made"]["head"], b["made"]["text"]]
    for key in ("good", "bad"):
        p = b.get(key)
        if p:
            out += [HEADS["watch" if key == "bad" and not p["domain"] else key], p["label"] if p["domain"] else None,
                    p["text"], (p["habit"] or {}).get("text")]
    if b.get("goal"):
        out += [b["goal"].get("head") or HEADS["goal"], b["goal"]["text"], b["goal"].get("follow")]
    if b.get("last"):
        out += [b["last"]["head"], b["last"]["text"]]
    return [t for t in out + [b.get("note"), b.get("missing")] if t]


def _finish(b: dict) -> dict:
    """Ramène le résumé sous MAX_WORDS en enlevant ce qui apprend le moins, puis donne le temps de lecture."""
    def drop_habit(key):
        p = b.get(key)
        if p and p["habit"] and p["habit"]["kind"] in ("egal", "varie"):
            p["habit"]["text"] = None

    def shorter():
        if b.get("made") and len(b["made"]["parts"]) > 1:
            b["made"]["text"] = b["made"]["parts"][0]
    last, shown = b.get("last"), [p["domain"] for p in (b.get("good"), b.get("bad")) if p]
    if last and not last["end"] and last["domain"] in shown and " contre " in last["text"]:
        last["text"] = last["text"].split(" :")[0] + "."            # le chiffre est déjà écrit juste au-dessus

    def quiet_goal():
        if last and b.get("goal") and not b["goal"]["new"]:
            b["goal"]["follow"] = None                    # l'objectif et « tenu » ou « pas tenu » suffisent
    cuts = [lambda: drop_habit("good"), lambda: drop_habit("bad"), lambda: b.update(note=None), quiet_goal,
            lambda: b["good"]["habit"].update(text=None) if b.get("good") and b["good"]["habit"] else None, shorter]
    count = lambda: sum(_words(t) for t in spoken(b))                          # noqa: E731
    slots = [(b[k].get("habit") if k != "made" else b[k], "text") for k in ("bad", "made", "good") if b.get(k)]
    full = [(slot, key, slot[key]) for slot, key in slots if slot]
    for cut in cuts:
        if count() <= MAX_WORDS:
            break
        cut()
    for slot, key, text in full:               # une longue phrase enlevée laisse parfois de la place
        short, slot[key] = slot[key], text
        if count() > MAX_WORDS:
            slot[key] = short
    b["words"] = count()
    b["seconds"] = int(5 * round(b["words"] * 60.0 / WORDS_PER_MINUTE / 5.0)) or 5
    b["heads"] = HEADS
    return b


def _sub(d: dict) -> str:
    text = _name(d["champion"], d.get("champion_name"))
    if d.get("rival_name"):
        text += " contre " + d["rival_name"]
    return text + ", " + fmt_time(d["length"])


def _few(past: list[dict], counted: bool) -> str | None:
    """Trop peu de parties pour parler d'habitude : on le dit, et on dit combien il en manque."""
    left = style.MIN_GAMES - len(past) - (1 if counted else 0)
    if len(past) >= style.MIN_GAMES:
        return None
    if left <= 0:
        return "Dès la prochaine, comparaison avec tes habitudes."
    return "Encore %s avant de comparer avec tes habitudes." % _pl(left, "partie", "parties")


def _details(d: dict, m: dict, habits: dict, stats: tuple[dict, dict] | None) -> dict:
    """Ce qui est replié sous le résumé : chaque domaine avec son chiffre, et le duel de fin de partie."""
    rows = []
    for k in DOMAINS:
        kind = m[k][0]
        text = None if kind is None else _even(k, d) if kind == "even" else _say(k, kind, d)
        h = habits.get(k)
        usual = {"fort": "point fort", "faible": "point faible", "egal": "entre les deux", "varie": "ça varie"}
        rows.append({"domain": k, "label": LABEL[k], "mark": kind, "text": text, "tab": TAB[k],
                     "habit": usual[h["kind"]] if h else None})
    return {"points": rows, "duel": _duel_rows(d, *stats) if stats else None}


def _even(domain: str, d: dict) -> str:
    if domain == "macro":
        placed = _placed(d)
        return "Sur place dans %d des %d moments, trop loin dans %d." % (
            sum(1 for c in placed if c in THERE), len(placed), placed.count("absent_far"))
    return _say(domain, "even", d)


def _duel_rows(d: dict, mine: dict, theirs: dict) -> dict | None:
    kda = lambda s: None if s.get("kills") is None or s.get("deaths") is None else "%s / %s / %s" % (       # noqa: E731
        s["kills"], s["deaths"], s.get("assists") if s.get("assists") is not None else "–")
    rows = [["Éliminations / morts / assistances", kda(mine), kda(theirs)]]
    for key, label in (("gold", "Or gagné"), ("jungle_cs" if d["jungle"] else "cs",
                                              "Monstres de jungle" if d["jungle"] else "Sbires et monstres"),
                       ("damage_champions", "Dégâts aux champions"), ("damage_objectives", "Dégâts aux objectifs"),
                       ("vision", "Score de vision"), ("level", "Niveau")):
        pair = [style._num(s.get(key), 0, 1e8) for s in (mine, theirs)]
        rows.append([label] + [None if v is None else _po(v) for v in pair])
    rows = [[r[0]] + [v or "–" for v in r[1:]] for r in rows if r[1] or r[2]]
    if not rows or not theirs:
        return None
    return {"me": _name(d["champion"], d.get("champion_name")), "rival": d.get("rival_name") or "En face", "rows": rows}


def _blank(meta: dict, stage: str) -> dict:
    return {"v": FORMAT, "id": meta.get("id"), "stage": stage, "case": None, "result": None, "title": None, "sub": None,
            "made": None, "good": None, "bad": None, "axes": None, "story": None, "goal": None, "last": None, "note": None, "missing": None,
            "action": None, "details": None, "pending": False, "full": None, "simulated": bool(meta.get("simulated"))}


def _result(win: bool | None) -> str | None:
    return None if win is None else "victoire" if win else "defaite"


def _role(d: dict | None, past: list[dict]) -> roles.Role | None:
    """Le module du rôle joué : celui de cette partie, sinon de la dernière. None : ce rôle n'en a pas encore."""
    return roles.of(d) if d else roles.of(past[-1]) if past else roles.DEFAULT


def _keep_goal(b: dict, past: list[dict], role: roles.Role | None) -> None:
    """Partie qui ne compte pas, ou pas encore analysée : l'objectif en cours ne bouge pas."""
    if role:
        work = axes.overview(past, role)["follow"]
        b["goal"] = _work(work["id"], work["name"], work["name"] + ".", None, work, "Travail en cours") if work else None
        return
    goal, _ = _follow(past, None)
    if goal:
        b["goal"] = dict(_goal_block(goal, None, False), head="Objectif en cours", follow=None)


def _work(step: str, label: str, text: str, follow: str | None, work: dict | None, head: str | None = None) -> dict:
    """L'étape d'`axes`, dans la forme de l'objectif."""
    of = work["of"] if work and work["id"] == step else 0
    return {"domain": OF_STEP[step], "step": step, "label": label, "text": text, "tries": of,
            "kept": work["kept"] if of else 0, "new": not of, "follow": follow, "head": head}


def build(meta: dict, analysis: dict, history: list[dict], rank: str = "") -> dict:
    """Le résumé d'une partie analysée. `history` : les digests des parties précédentes, avec leur « id »."""
    return _compose(meta if isinstance(meta, dict) else {}, analysis if isinstance(analysis, dict) else {}, history, rank)[0]


def _compose(meta: dict, a: dict, history, rank: str = "") -> tuple[dict, list[dict], dict | None]:
    """(résumé, parties précédentes du même rôle, celle-ci) : la progression se sert des deux derniers."""
    b = _blank(meta, "complet")
    why = style.why_not(meta, a)
    whole = style.cut(meta, a)
    if whole:                                      # capture arrêtée avant la fin de la partie
        a = dict(a, whole=dict(a.get("whole") or {}, length=whole))
        if why == "short" and whole >= style.MIN_LENGTH:
            why = "cut"
    d = style.digest(meta, a) if why is None else None
    if d is None:
        return _partial(b, why or "failed", meta, a, history)
    team = a["me"]["team"]
    d["marks"] = marks(d)
    past = _past(history, d)
    habits = {k: habit(k, past) for k in DOMAINS}
    d["rival_name"] = _name(d["rival"], d["rival_name"]) if d["rival"] else None
    b["axes"] = x = axes.build(meta, a, d, past, rank)
    role = roles.of(d)
    if role:
        main, last, before = x and x["main"], None, None
        if main:
            b["goal"] = _work(main["id"], main["name"], main["do"]["text"], x["follow"] and x["follow"]["text"], x["follow"])
        else:                                      # rien à juger dans cette partie : ton travail en cours ne bouge pas
            _keep_goal(b, past, role)
    else:
        before = (_follow(past, None)[0] or {}).get("domain")
        goal, last = _follow(past, d)
        b["goal"] = _goal_block(goal, last, False) if goal else None
    return _fill(b, d, past, habits, before, last, a, team, meta), past, d


def _fill(b: dict, d: dict, past: list[dict], habits: dict, before: str | None, last: dict | None, a: dict,
          team: str, meta: dict) -> dict:
    m, win = d["marks"], d["win"]
    tally = _tally(m)
    made = _made(a, team, win, bool(win) and tally[1] - tally[0] >= CLEARLY, meta)
    good, bad = _both(m, habits, before)
    good = _point(good, "good", d, habits, a, team) if good else _other_moment(a, team, True, made["moment"])
    bad = _point(bad, "bad", d, habits, a, team) if bad else _other_moment(a, team, False, made["moment"])
    case = _case(win, made["course"], tally, bad, d["length"])
    stats = (a.get("scoreboard") or {}).get("players") or {}
    b.update(case=case, result=_result(win), title=_title(case, win, d["length"]), sub=_sub(d), made=made,
             good=good, bad=bad, champion=d["champion"], champion_name=_name(d["champion"], d["champion_name"]),
             last=_last_block(last, d["jungle"]),
             note=_few(past, True), details=_details(d, m, habits, (stats.get(d["champion"]) or {},
                                                                    stats.get(d.get("rival")) or {})))
    known = sum(1 for k in DOMAINS if m[k][0])
    if all(d["axes"][k] is None for k in ("gold", "farm", "farm_all", "kp")):
        b["missing"] = "Les chiffres de fin manquent : seule la minimap a parlé."
    elif known < 3 and good is None and bad is None:
        b["missing"] = "Trop peu de données pour juger cette partie."
    if d["cut"]:
        b["missing"] = _filmed(a) + " ; les chiffres de fin portent sur toute la partie."
    return _finish(b)


def _filmed(a: dict) -> str:
    return "Seules les %d premières minutes sont enregistrées" % (a["length"] // 60)


def _partial(b: dict, why: str, meta: dict, a: dict, history) -> tuple[dict, list[dict], dict | None]:
    """L'analyse est finie, mais cette partie ne compte pas : courte, incomplète, ancienne, ou sans joueur choisi."""
    d = file_digest(meta, a.get("me"))
    past = _past(history, d)
    role = _role(d, past)
    length = style._num(a.get("length"), 0, 36000) or (d["length"] if d else None) or 0
    if a.get("whole"):
        length = a["whole"]["length"]
    b["case"] = {"short": "courte", "no_player": "qui"}.get(why, "incomplet")
    if d:
        b.update(result=_result(d["win"]), sub=_sub(dict(d, length=length)), champion=d["champion"],
                 champion_name=d["champion_name"])
    word = {"victoire": "Victoire", "defaite": "Défaite"}.get(b["result"], "Partie")
    if why == "no_player":
        b.update(title="Dis-moi qui tu es dans cette partie.", made=_plain(
            "Le résumé se lit de ton point de vue. Choisis ton champion dans le débrief : il s'écrit aussitôt."),
            action={"text": "Choisir mon champion", "tab": "conclusion"})
        return _finish(b), past, None
    if why == "short":
        _too_short(b, length, past, role)
        return _finish(b), past, None
    # Analyse ancienne ou incomplète : on dit ce que donnent les chiffres de fin, sans le déroulé.
    if d:
        _figures(b, d, past, meta)
    else:
        b.update(title=word + " analysée en partie.", made=_plain("Il manque trop de données pour un résumé."))
        _keep_goal(b, past, role)
    b["last"] = None                               # cette partie ne compte pas : on ne dit pas « tenu »
    b["missing"] = _filmed(a) + ". C'est trop peu : cette partie ne compte pas dans tes habitudes." \
        if why == "cut" else \
        "Analyse incomplète : relance-la depuis le débrief." if why == "failed" else \
        "Analyse d'une ancienne version : relance-la depuis le débrief."
    b["action"] = {"text": "Ouvrir le débrief", "tab": "conclusion"}
    return _finish(b), past, None


def _too_short(b: dict, length: float, past: list[dict], role: roles.Role | None) -> None:
    b.update(title="Partie trop courte : %s." % fmt_time(length), made=_plain(
        "Moins de %d minutes : trop court pour en tirer une leçon. Cette partie ne compte pas dans tes habitudes."
        % (style.MIN_LENGTH // 60)))
    _keep_goal(b, past, role)


def _plain(text: str, head: str | None = None) -> dict:
    return {"head": head, "parts": [text], "text": text, "course": None, "t": None, "moment": None, "tab": None}


# ---------------------------------------------------------------------------
# Le premier jet : le fichier du replay, sans rien d'autre
# ---------------------------------------------------------------------------

def _name(champion: str | None, shown: str | None = None) -> str:
    """Le fichier du replay donne « LeeSin » : on écrit « Lee Sin »."""
    champion = champion or ""
    if shown and shown != champion:
        return shown
    return NAMES.get(champion) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", champion)


def _pseudo(text) -> tuple[str, str]:
    name, _, tag = str(text or "").partition("#")
    return "".join(name.split()).lower(), tag.strip().lower()


def _players(meta: dict) -> list[dict]:
    """Les dix joueurs, avec leurs chiffres de fin : ceux de la capture, sinon ceux du fichier du replay."""
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    lists = [v for v in (meta.get("players"), replay.get("players")) if isinstance(v, list)]
    lists = [[p for p in v if isinstance(p, dict) and isinstance(p.get("champion"), str) and p["champion"]
              and p.get("team") in ("blue", "red")] for v in lists]
    lists.sort(key=lambda v: -sum(1 for p in v if p.get("gold") is not None))
    return lists[0] if lists else []


def _find_me(meta: dict, players: list[dict], me: dict | None) -> dict | None:
    """Toi : le joueur du débrief, sinon celui qui porte le pseudo retenu. Deux possibles : on ne devine pas."""
    if isinstance(me, dict) and me.get("champion"):
        return next((p for p in players if p["champion"] == me["champion"] and p["team"] == me.get("team")), None)
    flagged = [p for p in players if p.get("me")]
    if len(flagged) == 1:
        return flagged[0]
    name, tag = _pseudo(meta.get("me")) if isinstance(meta.get("me"), str) else ("", "")
    if not name:
        return None
    found = []
    for p in players:
        n, t = _pseudo(p.get("name"))
        t = t or _pseudo("#%s" % (p.get("tag") or ""))[1]
        if n == name and (not tag or not t or tag == t):
            found.append(p)
    return found[0] if len(found) == 1 else None


def file_digest(meta: dict, me: dict | None = None) -> dict | None:
    """Les chiffres de fin rangés comme un `style.digest`, pour les juger avec les mêmes règles. None sans joueur.

    Ce que le fichier ne dit pas (moments, camps, or minute par minute, circonstances des morts) reste None.
    """
    players = _players(meta)
    mine = _find_me(meta, players, me)
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    length = next((v for v in (style._num(x, 1, 36000) for x in (
        replay.get("game_length"), meta.get("game_length"), meta.get("replay_length"), meta.get("length"))) if v), None)
    if not mine or length is None:
        return None
    role = mine.get("position") if mine.get("position") in style.ROLES else None
    rivals = [p for p in players if p["team"] != mine["team"] and role and p.get("position") == role]
    rival = rivals[0] if len(rivals) == 1 else {}
    num = lambda p, key: style._num(p.get(key), 0, 1e8)                                        # noqa: E731
    minutes = max(1.0, length / 60.0)

    def pair(key: str, rate: bool = False) -> list | None:
        a, b = num(mine, key), num(rival, key)
        return None if a is None or b is None else [a / minutes, b / minutes] if rate else [a, b]

    def share(p: dict) -> float | None:
        kills = [num(q, "kills") for q in players if q["team"] == p.get("team")]
        if not p or None in kills or not sum(kills) or num(p, "assists") is None:
            return None
        return (p["kills"] + p["assists"]) / float(sum(kills))
    kp = [share(mine), share(rival)]
    kda = [style._int(mine.get(k), 0, 500) for k in ("kills", "deaths", "assists")]
    win = mine.get("win") if isinstance(mine.get("win"), bool) else None
    return {
        "order": style.game_order(meta), "created": style._num(meta.get("created"), 0, 1e11), "length": length,
        "champion": mine["champion"], "champion_name": _name(mine["champion"], mine.get("champion_name")), "role": role,
        "jungle": role == "JUNGLE", "win": win, "rival": rival.get("champion"),
        "rival_name": _name(rival["champion"], rival.get("champion_name")) if rival else None, "exact": True,
        "kda": None if None in kda else kda, "team": mine["team"], "stats": (mine, rival),
        "axes": {"farm": pair("jungle_cs"), "farm_all": pair("cs", True), "gold": pair("gold", True), "early": None,
                 "kp": None if None in kp else kp, "objectives": pair("damage_objectives"),
                 "vision": pair("vision", True), "survival": pair("deaths"), "counter": pair("jungle_cs_enemy")},
        "deaths": None, "rival_deaths": None, "rival_lost": None, "lost": None, "won": None, "paid": None,
        "rival_paid": None, "unspent": None, "path": None, "cut": False}


def _total(meta: dict, team: str, key: str) -> tuple[float, float] | None:
    """Un total de fin de partie, d'après le fichier du replay : (ton équipe, l'autre). None s'il manque un joueur."""
    rows = _players(meta)
    if not rows or any(style._num(p.get(key), 0, 1e8) is None for p in rows):
        return None
    ours = sum(p[key] for p in rows if p["team"] == team)
    return ours, sum(p[key] for p in rows) - ours


def _gap(pair: tuple[float, float] | None) -> float | None:
    return pair[0] - pair[1] if pair else None


def _totals(meta: dict, team: str) -> str | None:
    """L'or et les éliminations des deux équipes à la fin."""
    gap, kills, said = _gap(_total(meta, team, "gold")), _total(meta, team, "kills"), []
    if gap is not None:
        said.append("Ton équipe finit avec %s po %s" % (_po(abs(gap)), "d'avance" if gap > 0 else "de retard") if gap
                    else "Les deux équipes finissent avec autant d'or")
    if kills:
        said.append("%s à %s aux éliminations" % (_po(kills[0]), _po(kills[1])))
    return ", ".join(said) + "." if said else None


def _figures(b: dict, d: dict, past: list[dict], meta: dict) -> None:
    """Remplit le résumé avec les seuls chiffres de fin. L'objectif ne bouge pas avant l'analyse complète."""
    d["marks"] = m = marks(d)
    habits = {k: habit(k, past) for k in DOMAINS}
    role = roles.of(d)
    goal = None if role else _follow(past, None)[0]
    good, bad = _both(m, habits, goal["domain"] if goal else None)
    text = _totals(meta, d["team"]) or "Les chiffres de fin des équipes ne sont pas dans le fichier du replay."
    b.update(result=_result(d["win"]), title=_title("simple", d["win"], d["length"]), sub=_sub(d),
             champion=d["champion"], champion_name=d["champion_name"], made=_plain(text, HEADS["figures"]),
             good=_point(good, "good", d, habits) if good else None, bad=_point(bad, "bad", d, habits) if bad else None,
             details=_details(d, m, habits, d["stats"]))
    _keep_goal(b, past, role)
    if goal:
        ok, seen = _measure(goal["key"], goal["target"], d)
        if ok is not None:
            b["last"] = {"status": "tenu" if ok else "rate", "end": None, "domain": goal["domain"],
                         "label": LABEL[goal["domain"]], "head": HEADS["last"],
                         "text": _kept_text(ok, seen, _near(goal["key"], d)),
                         "goal": goal_text(goal, d["jungle"])}


def first(meta: dict, history: list[dict] | None = None) -> dict | None:
    """Le premier jet, tiré du seul fichier du replay. None s'il ne contient pas les chiffres de fin.

    `meta` : le meta.json d'une capture, ou ce que renvoie `rofl.read` avec en plus « me » (le pseudo retenu).
    """
    meta = meta if isinstance(meta, dict) else {}
    if not any(p.get("gold") is not None or p.get("win") is not None for p in _players(meta)):
        return None
    return _first(meta, history)[0]


def _first(meta: dict, history) -> tuple[dict, list[dict], dict | None]:
    b = _blank(meta, "premier")
    d = file_digest(meta)
    past = _past(history, d)
    if d is None:
        b.update(case="qui", title="Le replay est lu, mais je ne sais pas qui tu es.", made=_plain(
            "Le résumé complet arrive avec l'analyse. Tu pourras alors choisir ton champion."),
            missing="Écris ton pseudo sur l'accueil pour l'avoir dès la prochaine.")
        return _finish(b), past, None
    if d["length"] < style.MIN_LENGTH:
        b.update(case="courte", result=_result(d["win"]), sub=_sub(d), champion=d["champion"],
                 champion_name=d["champion_name"])
        _too_short(b, d["length"], past, roles.of(d))
        return _finish(b), past, None
    b["case"] = "premier"
    _figures(b, d, past, meta)
    b["note"] = _few(past, True)
    b["missing"] = "Il manque encore le déroulé, les moments clés%s." % (
        " et ta macro" if b["goal"] else ", ta macro et ton objectif")
    return _finish(b), past, d


# ---------------------------------------------------------------------------
# La progression
# ---------------------------------------------------------------------------

def _split(marks_: list[str]) -> str:
    """« 4 réussies, 3 ratées, 3 entre les deux »."""
    return _join(["%d %s" % (k, one if k < 2 else many) for k, one, many in (
        (marks_.count("good"), "réussie", "réussies"), (marks_.count("bad"), "ratée", "ratées"),
        (marks_.count("even"), "entre les deux", "entre les deux")) if k])


def _profile(strong: list[str], weak: list[str]) -> str | None:
    """Ce que tu sais faire et ce qui revient, en une ligne, d'après ces mêmes parties."""
    said = []
    for names, one, many in ((strong, "Ton point fort", "Tes points forts"),
                             (weak, "Ton point faible", "Tes points faibles")):
        if names:
            said.append("%s : %s." % (one if len(names) == 1 else many, ", ".join(x.lower() for x in names)))
    return " ".join(said) or None


def progress(past: list[dict], d: dict | None, sid: str | None, domain: str | None) -> dict | None:
    """Tes dernières parties, domaine par domaine. `domain` : celui de l'objectif, mis en avant."""
    games = (past + [dict(d, id=sid, now=True)] if d and d.get("marks") else past)[-WINDOW:]
    if len(games) < 2:
        return None
    domain = domain or "deaths"
    known = [g["marks"][domain][0] for g in games if g["marks"][domain][0]]
    n = len(known)
    par = domain in ("farm", "objectives", "vision")
    if n:
        text = "Sur %s : %s." % (_pl(n, "partie", "parties"), _split(known))
        if n >= 2 * RECENT:
            text += " Les %d dernières : %s." % (RECENT, _split(known[-RECENT:]))
    else:
        text = "Pas encore mesuré dans ces parties."
    habits = {k: habit(k, games) for k in DOMAINS}
    pick = lambda kind: [LABEL[k] for k in DOMAINS if habits[k] and habits[k]["kind"] == kind]       # noqa: E731
    strong, weak = pick("fort"), pick("faible")
    return {"domain": domain, "label": LABEL[domain], "text": text, "strong": strong, "weak": weak,
            "profile": _profile(strong, weak) if len(games) >= style.MIN_GAMES else None,
            "hint": "Réussi veut un net écart avec la personne d'en face ; l'objectif, lui, demande juste de faire jeu "
                    "égal."
            if par else "Ici, c'est surtout l'écart d'or à 14:00 ; l'objectif, lui, compte l'or gardé en poche."
            if domain == "gold" else None,
            "enough": len(games) >= style.MIN_GAMES,
            "domains": [{"key": k, "label": LABEL[k]} for k in DOMAINS if any(g["marks"][k][0] for g in games)],
            "games": [{"id": g.get("id"), "win": g["win"], "champion": g["champion"],
                       "champion_name": _name(g["champion"], g["champion_name"]), "rival_name": g["rival_name"],
                       "created": g["created"], "now": bool(g.get("now")),
                       "marks": {k: g["marks"][k][0] for k in DOMAINS}} for g in games]}


# ---------------------------------------------------------------------------
# La route
# ---------------------------------------------------------------------------

def _before(rows, meta: dict, sid: str) -> list[dict]:
    """Les digests des parties jouées avant celle-ci. `rows` : digests avec « id », ou lignes {"id", "digest"}.

    Une partie capturée deux fois ne compte qu'une fois (la dernière capture), et jamais comme sa propre précédente.
    """
    order = None if meta.get("simulated") else style.game_order(meta)       # simulées : toutes le même numéro
    created = style._num(meta.get("created"), 0, 1e11)
    late = lambda c, other: (c, str(other)) >= (created, sid)                                   # noqa: E731
    kept: dict = {}
    for r in rows if isinstance(rows, (list, tuple)) else []:
        if not isinstance(r, dict):
            continue
        d = dict(r["digest"], id=r.get("id")) if isinstance(r.get("digest"), dict) else r
        if d.get("id") == sid:
            continue
        o, c = style._int(d.get("order"), 1, 10 ** 15), style._num(d.get("created"), 0, 1e11)
        if order is not None and o is not None:
            if o >= order:
                continue
        elif created is None or c is None or late(c, d.get("id")):
            continue
        key = ("game", o) if o is not None and order is not None else ("id", d.get("id"))
        if key not in kept or (kept[key].get("created") or 0) <= (c or 0):
            kept[key] = d
    if order is None:                      # l'ordre ne tient alors qu'à la date de capture
        return [dict(d, order=None) for d in kept.values()]
    return list(kept.values())


def _same_game(rows, meta: dict, sid: str) -> str | None:
    """L'autre capture de cette partie, si elle a un résumé complet : c'est elle qu'il faut lire."""
    order = None if meta.get("simulated") else style.game_order(meta)
    found = [r for r in rows if isinstance(r, dict) and isinstance(r.get("digest"), dict) and r.get("id") != sid
             and order is not None and r["digest"].get("order") == order] if isinstance(rows, (list, tuple)) else []
    return max(found, key=lambda r: r["digest"].get("created") or 0)["id"] if found else None


def payload(sid: str, meta: dict | None, analysis: dict | None, history_rows: list[dict], rank: str = "") -> dict:
    """La réponse de GET /api/brief/<id> : {"stage", "brief", "progress"}.

    `meta` et `analysis` : ceux de cette partie (None s'ils n'existent pas encore) ; `history_rows` : les lignes
    {"id", "digest"} des autres parties.

    `rank` : le rang du compte, s'il est dit ; il ne choisit que le niveau des conseils.
    `brief["pending"]` dit si une version plus complète va suivre : la page ne redemande que dans ce cas.
    `brief["full"]` : la capture qui a le résumé complet, si celle-ci n'était que le premier jet de la même partie.
    """
    meta = dict(meta, id=sid) if isinstance(meta, dict) else {"id": sid, "status": "recording"}
    status = meta.get("status")
    history = _before(history_rows, meta, sid)
    if status == "done":
        b, past, d = _compose(meta, analysis if isinstance(analysis, dict) else {}, history, rank)
        b["story"] = recit.build(analysis, d, b["axes"])
        return _answer("complet", b, past, d, sid)
    pending = status in ("recording", "captured")
    if any(p.get("gold") is not None or p.get("win") is not None for p in _players(meta)):
        b, past, d = _first(meta, history)
        b["pending"] = pending
        if not pending:
            b["full"] = _same_game(history_rows, meta, sid)
            b["missing"] = "Premier jet seulement. Pour le reste, enregistre le replay de cette partie."
            _finish(b)
        return _answer("premier", b, past, d if d and d["length"] >= style.MIN_LENGTH else None, sid)
    b = _blank(meta, "attente")
    past = _past(history, None)
    _keep_goal(b, past, _role(None, past))
    if pending:
        title, text = "Le résumé arrive.", "Dès que le replay est lu, tes chiffres de fin s'affichent ici."
    else:
        title = "Pas de résumé pour cette partie."
        text = "La capture n'est pas allée au bout. Relance le replay et enregistre-le à nouveau."
    b.update(case="attente", pending=pending, title=title, made=_plain(text))
    return _answer("attente", _finish(b), past, None, sid)


def _answer(stage: str, b: dict, past: list[dict], d: dict | None, sid: str) -> dict:
    return {"stage": stage, "brief": b, "progress": progress(past, d, sid, (b.get("goal") or {}).get("domain"))}
