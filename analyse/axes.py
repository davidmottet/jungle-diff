"""L'axe à travailler : le seul endroit qui choisit quoi montrer, pour une partie et de partie en partie.

Ce fichier ne connaît aucun rôle : le module du rôle joué (`roles`) donne les étapes, les juge et fournit les mots.
Les étapes sont toujours dans le même ordre. Pour chaque partie :

- `states` donne l'état de chaque étape : `tenu`, `egal`, `rate` (à travailler) ou `muet` (pas mesurable) ;
- `choose` en retient une, deux au plus ;
- `follow`, `trend`, `ladder` et `streak` regardent les parties d'avant ;
- `verdict` dit comment la partie s'est jouée, et `build` assemble tout pour la page.

Une étape se juge sur le résumé gardé de la partie (`mes`, et les chiffres de fin du même résumé), jamais sur l'analyse
entière : la partie du jour et les anciennes passent donc par la même règle. L'analyse ne sert qu'à mieux dire les moments.

Les parties d'avant ne comptent que si elles ont été jouées dans le même rôle.

L'idée de départ : à égalité avec celui d'en face, on tient son rang, on ne monte pas. Il faut prendre une avance,
l'encaisser, recommencer. « À égalité » n'est donc jamais présenté comme une réussite.

Rien n'est enregistré : tout se recalcule en rejouant les parties dans l'ordre. Bibliothèque standard seulement.
"""
from __future__ import annotations

from . import avance, conseils, roles, style
from .conseils import LEVELS
from .geo import fmt_time
from .jungle import EARLY_END
from .lineup import SECTOR_WHERE
from .roles.commun import LEAD, _at, _far_behind, _ratio, _rows, _team, carry
from .story import _pl

VERSION = 1
AGAIN = 3                    # parties à revoir, sur la page de style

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
GOLD_GAP = 500               # po à 14:00 : devant ou derrière celui d'en face
END_GAP = 0.05               # à la fin : 5 % de l'or
LAST_MINUTES = 120.0
LED_LEAST = 180.0            # « tu étais devant » : au moins trois minutes de suite
TEAM_LEAD = avance.TEAM_AHEAD             # po d'écart entre les équipes

RANK_LEVEL = {"iron": "debuter", "bronze": "debuter", "silver": "debuter", "gold": "consolider", "platinum": "consolider",
              "emerald": "consolider", "diamond": "pro", "master": "pro"}


def states(mes: dict | None, digest: dict | None = None) -> dict:
    """{étape : {state, severity, cause, times…}}, jugées par le module du rôle."""
    return (roles.of(digest) or roles.DEFAULT).states(mes, digest)


# ---------------------------------------------------------------------------
# Le choix
# ---------------------------------------------------------------------------

def choose(rows: dict, follow: dict | None = None, role: roles.Role = roles.DEFAULT) -> dict:
    """{main, second, rule, more} : l'étape à montrer. `follow` : le travail en cours (ce que rend `follow`)."""
    STEPS = role.STEPS
    work = [s for s in STEPS if rows[s]["state"] == "rate"]
    out = {"main": None, "second": None, "rule": 7, "more": False}
    if work:
        first = work[0]
        base = rows[first]["severity"]
        flagrant = [] if first in role.SOLID else [
            h for h in work[1:] if rows[h]["severity"] >= FLAGRANT and rows[h]["severity"] >= FLAGRANT_RATIO * base - 1e-9
            and len(rows[h]["times"]) >= FLAGRANT_TIMES]
        if flagrant:
            return dict(out, main=flagrant[0], second=first, rule=2)
        job = (follow or {}).get("id")
        main = job if job in work else first
        return dict(out, main=main, second=next((s for s in work if s != main), None), rule=3 if main != first else 1)
    even = [s for s in STEPS if rows[s]["state"] == "egal"]
    held = [s for s in STEPS if rows[s]["state"] == "tenu"]
    nudge = role.nudge(rows)
    if nudge:                                      # à égalité ailleurs : une façon concrète de passer devant
        return dict(out, main=nudge, rule=5)
    if even and (even != list(role.MINOR) or not held):      # un petit détail n'est pas un travail quand tout le reste est tenu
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

    def __init__(self, role: roles.Role) -> None:
        self.role = role
        self.games: list[dict] = []                # {"d", "rows", "states", "main"}
        self.job: dict | None = None
        self.acquired: dict[str, int] = {}
        self.runs = dict.fromkeys(role.STEPS, 0)
        self.last: dict | None = None

    def add(self, d: dict) -> None:
        rows = self.role.states(d.get("mes"), d)
        now = {s: rows[s]["state"] for s in self.role.STEPS}
        self.games.append({"d": d, "rows": rows, "states": now, "main": None})
        for s in self.role.STEPS:
            if now[s] != "muet":
                self.runs[s] = self.runs[s] + 1 if now[s] == "tenu" else 0
            if self.runs[s] >= GOAL_STREAK and now[s] == "tenu":
                self.acquired[s] = len(self.games) - 1
            elif s in self.acquired and self.stuck(s):
                del self.acquired[s]
        self._step(now)
        self.games[-1]["main"] = choose(rows, self.shot(), self.role)["main"]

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
        for s in self.role.STEPS:
            if s != avoid and self.stuck(s) and (found is None or self.missed(s) >= self.missed(found) + JOB_MORE - 1e-9):
                found = s
        return {"id": found, "kept": 0, "of": 0, "blind": 0, "angle": 0} if found else None

    def shot(self) -> dict:
        job = self.job or {"id": None, "kept": 0, "of": 0, "angle": 0}
        return {"id": job["id"], "kept": job["kept"], "of": job["of"], "angle": job["angle"],
                "acquired": [s for s in self.role.STEPS if s in self.acquired], "last": self.last}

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


def _walk(games, role: roles.Role = roles.DEFAULT) -> _Walk:
    walk = _Walk(role)
    for d in games if isinstance(games, (list, tuple)) else []:
        if roles.of(d) is role:
            walk.add(d)
    return walk


def follow(past: list[dict], role: roles.Role = roles.DEFAULT) -> dict:
    """Le travail en cours après ces parties (de la plus ancienne à la plus récente). `id` vaut None s'il n'y en a pas."""
    return _walk(past, role).shot()


def mains(past: list[dict]) -> list[dict | None]:
    """L'axe de chaque partie, dans le même ordre : ce que montre la liste des parties."""
    games = list(past) if isinstance(past, (list, tuple)) else []
    found = {role.role: iter(g["main"] for g in _walk(games, role).games) for role in roles.ALL}
    out = []
    for role in map(roles.of, games):
        step = next(found[role.role]) if role else None
        out.append({"id": step, "name": role.NAME[step]} if step else None)
    return out


def _shown(walk: _Walk, current: bool) -> dict | None:
    """Le travail en cours tel qu'il s'affiche. `current` : la dernière partie est celle qu'on regarde."""
    f, last, NAME = walk.shot(), walk.last, walk.role.NAME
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


def ladder(past: list[dict], current: bool = False, role: roles.Role = roles.DEFAULT) -> list[dict]:
    """Où tu en es, étape par étape. `current` : la dernière partie est celle qu'on regarde, son état est ajouté."""
    return _ladder(_walk(past, role), current)


def _ladder(walk: _Walk, current: bool) -> list[dict]:
    out, job, waiting = [], walk.job["id"] if walk.job else None, False
    for s in walk.role.STEPS:
        seen = [g["states"][s] for g in walk.games[-WINDOW:] if g["states"][s] != "muet"]
        state = "en_cours" if s == job else "acquis" if s in walk.acquired else "non_mesure" if not seen else \
            "presque" if seen.count("rate") < JOB_SHARE * len(seen) else "plus_tard" if waiting else "ensuite"
        waiting = waiting or state == "ensuite"
        text = "pas mesuré" if not seen else "tenu %d fois sur %d" % (seen.count("tenu"), len(seen)) if "tenu" in seen else \
            "pas encore tenu, sur %s" % _pl(len(seen), "partie", "parties")
        if state == "acquis":
            text = "tenu %d fois de suite" % GOAL_STREAK
        out.append({"id": s, "n": walk.role.NUMBER[s], "name": walk.role.NAME[s], "state": state, "text": text,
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


def trend(past: list[dict], role: roles.Role = roles.DEFAULT) -> dict | None:
    """Tes avantages sur les dix dernières parties, et sur les dix d'avant. None si aucune ne permet de les compter."""
    games = [d for d in past if roles.of(d) is role and isinstance(d.get("mes"), dict)] \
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


def recurring(past: list[dict], last: int = 5, role: roles.Role = roles.DEFAULT) -> dict | None:
    """L'axe qui revient dans les dernières parties, pour l'en-tête de la liste."""
    return _recurring(_walk(past, role), last)


def _recurring(walk: _Walk, last: int) -> dict | None:
    games = [g for g in walk.games[-last:] if g["main"]]
    hits = [g["main"] for g in games if g["states"][g["main"]] == "rate"]
    job = walk.job["id"] if walk.job else None
    if not hits:
        return None
    NAME, NUMBER = walk.role.NAME, walk.role.NUMBER
    top = max(walk.role.STEPS, key=lambda s: (hits.count(s), s == job, -NUMBER[s]))
    if hits.count(top) < JOB_HITS:
        return None
    return {"kind": "axe", "id": top, "name": NAME[top], "hits": hits.count(top), "games": len(games),
            "text": "Ce qui revient : « %s », dans %d de tes %d dernières parties." % (NAME[top], hits.count(top), len(games))}


def _lead(d: dict, end: bool = False) -> str | None:
    """Toi face à celui qui tient ton rôle en face, à l'or : à 14:00, ou à la fin. None si on ne le sait pas."""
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


def streak(past: list[dict], role: roles.Role = roles.DEFAULT) -> dict | None:
    """Plusieurs défaites de suite : ce que l'or dit de ton niveau, et l'axe qui revient. Rien sur le moral."""
    return _streak(_walk(past, role))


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
        text += ", et dans %s tu tiens tête %s. Ce n'est pas ton niveau qui baisse." % (
            {2: "deux", 3: "trois", 4: "quatre"}.get(even, str(even)), conseils.to(walk.role.foe))
    else:
        text += "."
    if back:
        text += " Ce qui revient : « %s »." % back["name"]
    if even < STREAK_EVEN and not back:
        return None                                # rien à dire de plus que le nombre de défaites
    return {"games": run, "even": even, "axis": back["id"] if back else None, "text": text}


def overview(past: list[dict], role: roles.Role = roles.DEFAULT) -> dict:
    """Ce que la page de style et la liste des parties montrent, avec les mêmes calculs que le résumé d'une partie."""
    walk = _walk(past, role)
    job = walk.job["id"] if walk.job else None
    hits = [g["d"].get("id") for g in reversed(walk.games) if job and g["states"][job] == "rate"]
    return {"follow": _shown(walk, False), "again": [i for i in hits if i][:AGAIN], "trend": trend(past, role), "ladder": _ladder(walk, False), "streak": _streak(walk),
            "recurring": _recurring(walk, 5)}


# ---------------------------------------------------------------------------
# Le verdict
# ---------------------------------------------------------------------------

def _team_lead(role: roles.Role, analysis: dict, team: str | None) -> list[float] | None:
    """L'avance d'or de ton équipe, minute par minute."""
    series = (role.block(analysis, "advantage", team).get("series") or {}).get("team")
    if not series:
        eco = analysis.get("economy") if isinstance(analysis.get("economy"), dict) else {}
        series = (((eco.get(team) or {}).get("lead") or {}).get("gold") or {}).get("v")
    rows = [v for v in series or [] if isinstance(v, (int, float))]
    return rows if len(rows) >= 4 else None


def _ahead_until(role: roles.Role, analysis: dict, team: str | None, mes: dict) -> tuple[float | None, bool]:
    """(heure, « jusqu'à » ?) : la fin de ton plus long passage devant ; sans le détail, l'heure de ton plus haut."""
    peak = mes.get("peak")
    if not isinstance(peak, (list, tuple)) or len(peak) < 4 or (peak[1] or 0) < LEAD:
        return None, False
    phases = role.block(analysis, "advantage", team).get("phases")
    if phases:
        led = max((p for p in phases if p.get("state") == "devant"), key=lambda p: (p["t1"] - p["t0"], p["t1"]), default=None)
        # Devant deux minutes, ce n'est pas mener ; et devant jusque dans les dernières minutes, rien n'est « parti ».
        if led is None or led["t1"] - led["t0"] < LED_LEAST or led["t1"] >= (analysis.get("length") or 1e9) - LAST_MINUTES:
            return None, False
        return led["t1"], True
    return peak[0], False


def _passed_at(role: roles.Role, analysis: dict, team: str | None) -> float | None:
    """L'heure où celui d'en face passe devant : le début de son plus long passage, s'il dure."""
    rows = [p for p in role.block(analysis, "advantage", team).get("phases") or [] if p.get("state") == "derriere"
            and p["t1"] - p["t0"] >= LED_LEAST]
    return max(rows, key=lambda p: p["t1"] - p["t0"])["t0"] if rows else None


def _no_gold(role: roles.Role, d: dict) -> str | None:
    """Sans l'or : le farm et la participation, s'ils ne se contredisent pas."""
    ax = d.get("axes") or {}
    ratios = [r for r in (_ratio(ax.get(role.FARM)), _ratio(ax.get("kp"))) if r is not None]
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
    role = roles.of(d) or roles.DEFAULT
    other, foe, win = role.foe, role.foe_name(d.get("rival_name")), d.get("win")
    early, end = _lead(d), _lead(d, True)
    if early is None and end is None:
        end = _no_gold(role, d)
    known = [s for s in (early, end) if s]
    clash = early and end and early != end
    state = None if not known else known[0] if len(set(known)) == 1 else \
        end if "egal" not in known else next(s for s in known if s != "egal")
    line = ((a.get("lineup") or {}).get("teams") or {}).get(team) or {}
    told = line.get("conclusion") or {}
    sector = told.get("sector") if told.get("confidence") in ("clear", "shared") and told.get("sector") != role.sector else None
    where = SECTOR_WHERE.get(sector or "")
    lead = _team_lead(role, a, team)
    last, until = _ahead_until(role, a, team, mes)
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
                       "egal": ("gagne_egal", "Victoire, à égalité avec %s." % other),
                       "derriere": ("gagne_derriere", "Victoire, même avec %s devant." % other)}[state]
        if clash and "egal" not in known:
            case, title = "gagne_partage", "Victoire. Tu étais devant, puis %s revient." % other if early == "devant" else \
                "Victoire. %s était devant, puis tu passes." % conseils.cap(other)
        put(case, "good" if state == "devant" else "even", title, hours)
    elif last is not None and end in ("egal", "derriere"):
        put("avance_rendue", "bad",
            "Tu étais devant %s %s. Après, l'avance s'en va." % ("jusqu'à" if until else "à", fmt_time(last)),
            ("La partie se perd surtout %s." % where if where else "") + after)
    elif where and "derriere" not in known:
        put("ailleurs", "even", "%s %s. La partie se perd %s." % (
            "Tu es devant" if state == "devant" else "Tu tiens tête", other if state == "devant" else conseils.to(other), where),
            "Ça n'explique pas tout%s" % (", mais voilà ce qui dépend de toi :" if main else "."))
    elif state == "devant" and lead is not None and max(lead) < TEAM_LEAD:
        put("equipe_seule", "even", "Tu étais devant, ton équipe non.", (hours or "") + after)
    elif state == "derriere":
        since = _passed_at(role, a, team)
        when = " vers %s" % fmt_time(since) if since else " avant %s" % fmt_time(EARLY_END) if early == "derriere" else \
            " après %s" % fmt_time(EARLY_END) if early else ""
        put("derriere", "bad", "%s a pris l'avantage%s." % (conseils.cap(other), when), (hours or "") + after)
    elif lead is not None and max(abs(v) for v in lead) < TEAM_LEAD:
        put("serree", "even", "Partie serrée jusqu'au bout.", after)
    else:                                          # pas derrière, et aucun endroit ne ressort : on le dit tel quel
        put("sans_lieu", "even", "%s %s. La partie se perd sans endroit précis." % (
            "Tu es devant" if state == "devant" else "Tu tiens tête", other if state == "devant" else conseils.to(other)), (hours or "") + after)
    gaps = mes.get("lead") or [None, None]
    for label, gap, s in (("à %s" % fmt_time(EARLY_END), _at(gaps, 0), early), ("à la fin", _at(gaps, 1), end)):
        if gap is not None:
            out["figures"].append({"label": "Toi face %s, %s" % (conseils.to(foe), label), "value": _short(gap),
                                   "tone": {"devant": "good", "derriere": "bad"}.get(s or "", "even")})
    return out


_AT = {"devant": "devant", "egal": "à égalité", "derriere": "derrière", None: ""}


# ---------------------------------------------------------------------------
# L'assemblage
# ---------------------------------------------------------------------------



def _axis(step: str, rows: dict, walk: _Walk, analysis: dict, digest: dict, rank: str | None, more: bool) -> dict:
    """Une étape prête à afficher : constat, conseil, moments."""
    R, row, team = walk.role, rows[step], _team(analysis)
    level, job, easier = walk.level(step, rank), walk.job or {}, 0
    if row["state"] == "rate" and job.get("id") == step and job.get("angle"):
        # Même étape depuis longtemps : la cause suivante si une autre est prouvée, sinon un conseil plus simple.
        if len(row["causes"]) > 1:
            row = dict(row, cause=row["causes"][job["angle"] % len(row["causes"])])
        else:
            easier = job["angle"]
    events = [R.enrich(e, analysis, team) for e in R.events(step, row, analysis, team)]
    if row["cause"] and not events and row["cause"] not in R.BY_NUMBERS.get(step, ()):         # une cause sans aucun fait daté à montrer : on garde le constat seul
        row = dict(row, cause=None, causes=[])
        events = [R.enrich(e, analysis, team) for e in R.events(step, row, analysis, team)]
    cause, used = row["cause"], LEVELS[max(0, LEVELS.index(level["id"]) - easier)]
    if row["state"] in ("egal", "tenu") or more:   # à égalité, le conseil est celui du niveau au-dessus
        used = "pro" if more else LEVELS[min(2, LEVELS.index(used) + 1)]
    foe = digest.get("rival_name")
    why = R.say(step, row, foe, digest.get("win"))
    if row["state"] == "egal" and cause != "inconnue" and R.level_with(step, row["facts"]):
        why += " " + conseils.HOLDS
    return {"id": step, "n": R.NUMBER[step], "name": R.NAME[step], "state": row["state"], "cause": cause, "severity": row["severity"],
            "title": R.HELD_TITLES[step] if more else R.title(step, cause, row["state"], row["facts"]), "why": why,
            "do": {"text": R.advice(step, cause, used), "level": used, "rule": "avance" if step == "avance" else "echelle",
                   "label": conseils.MORE if more else "La prochaine fois" if cause and cause != "inconnue" else "À essayer"},
            "moments": [{"t": e["t"], "text": R.moment(e, foe), "scene": R.scene(analysis, step, e),
                         "tone": R.tone(e)} for e in events],
            "compare": R.compare(step, row, analysis, digest, team), "tab": R.TAB[step], "note": R.note(step, row, digest),
            "more": more}


def _line(R: roles.Role, step: str, rows: dict, analysis: dict, digest: dict) -> dict:
    row, team = rows[step], _team(analysis)
    events = R.events(step, row, analysis, team)
    return {"id": step, "text": R.say(step, row, digest.get("rival_name"), digest.get("win")),
            "scene": next((s for s in (R.scene(analysis, step, e) for e in events) if s), None), "tab": R.TAB[step]}


def _pace(R: roles.Role, mes: dict, analysis: dict) -> dict | None:
    """Toi devant, ton équipe non : le moment où c'est à toi de donner le rythme. Il s'affiche quel que soit l'axe."""
    peak = mes.get("peak") if isinstance(mes, dict) else None
    if not isinstance(peak, (list, tuple)) or len(peak) < 4 or not peak[3] or (peak[1] or 0) < LEAD:
        return None
    return {"t": peak[0], "text": carry(peak), "scene": R.scene(analysis, "avance", {"t": peak[0], "kind": "pic"})}


def build(meta: dict | None, analysis: dict | None, digest: dict | None, past: list[dict], rank: str | None = "") -> dict | None:
    """Le bloc `axes` du résumé d'une partie. `past` : les résumés des parties d'avant, de la plus ancienne à la plus récente.

    None si la partie n'a pas de résumé (trop courte, incomplète, joueur inconnu).
    """
    if not isinstance(digest, dict):
        return None
    a = analysis if isinstance(analysis, dict) else {}
    games = list(past if isinstance(past, (list, tuple)) else [])
    here = roles.of(digest)                        # None : pas encore de module pour ce rôle, les étapes restent muettes
    R = here or roles.DEFAULT
    STEPS, rows = R.STEPS, R.states(digest.get("mes"), digest)
    walk = _walk(games + [digest], R)
    pick = choose(rows, walk.shot(), R)
    main, second = pick["main"], pick["second"]
    first = _axis(main, rows, walk, a, digest, rank, pick["more"]) if main else None
    other = _axis(second, rows, walk, a, digest, rank, False) if second else None
    if other and other["do"]["text"] == first["do"]["text"] and second in R.OTHER:       # pas deux fois le même conseil
        level = LEVELS.index(other["do"]["level"])
        other["do"] = dict(other["do"], text=R.advice(second, R.OTHER[second], LEVELS[level]), label="À essayer")
    at = lambda state: [s for s in STEPS if rows[s]["state"] == state and s != main]                          # noqa: E731
    foe, silent = digest.get("rival_name"), at("muet")
    shared = {rows[s]["why"] for s in STEPS} if len(silent) == len(STEPS) else set()
    reason = R.silent(STEPS[0], shared.copy().pop(), foe) if len(shared) == 1 else \
        "Aucune étape ne se mesure dans cette partie." if shared else None
    return {
        "v": VERSION, "verdict": verdict(meta, a, digest, main), "main": first, "second": other,
        # Les objectifs pris nettement passent d'abord ; rien à corriger : la liste va plus loin.
        "good": [_line(R, s, rows, a, digest) for s in sorted(at("tenu"), key=lambda s: not rows[s]["facts"].get("ahead") or s != "objectif")]
        [:5 if pick["more"] else 3],
        "bad": [_line(R, s, rows, a, digest) for s in sorted(at("rate"), key=lambda s: s != second)][:2]
        # Bien plus de morts qu'en face, déjà comptées dans une autre étape : l'écart se dit quand même ici.
        + [_line(R, s, rows, a, digest) for s in STEPS if rows[s]["facts"].get("elsewhere")],
        "even": [{"id": s, "text": R.say(s, rows[s], foe)} for s in at("egal")
                 if not rows[s]["facts"].get("elsewhere")],
        "carry": _pace(R, digest.get("mes") or {}, a) if here else None,
        "ladder": _ladder(walk, here is not None), "follow": _shown(walk, here is not None), "trend": trend(games + [digest], R),
        "streak": _streak(walk), "level": walk.level(main, rank) if main else None, "reason": reason,
        "silent": [] if reason and len(shared) == 1 else
        [{"id": s, "text": R.silent(s, rows[s]["why"], foe)} for s in silent]}
