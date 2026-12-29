"""Le duo bot : ce qui s'est passé en lane, et si on peut dire à cause de quoi elle s'est perdue.

Trois étages, du plus sûr au plus fragile :

1. les combats au bot en début de partie : qui est là, les niveaux, la distance entre le support et l'ADC, qui
   s'avance, qui tombe et dans quel ordre, ce qui est pris ensuite ;
2. la draft, comme contexte : les chiffres de fin d'abord, puis un petit fichier de profils écrit à la main
   (data/profils.json) ;
3. un verdict : le support, l'ADC, les deux, les ganks, l'assemblage des champions, ou « rien ne permet de trancher ».

Le dernier est le cas normal. Deux personnes se partagent une lane, et ni les sorts ni les points de vie ne se voient. Pour
désigner quelqu'un il faut donc une même situation, plusieurs fois, dans la plupart des combats perdus, et nettement plus
souvent que chez le duo d'en face.

Une icône cachée sous une autre a une position déduite, qui peut se tromper d'environ 1 000 unités : elle ne sert
jamais à dire qu'un joueur était loin, seul ou devant. Elle peut par contre l'excuser (l'autre était peut-être là).
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache

from . import buildings as bld
from . import geo
from .geo import fmt_time
from .story import PITS, Ctx, _eta, _group_fights, _death_rows, _join, _secs, building_label, objective_label, other
from .structures import STRUCTURES

# Combats
WINDOW = (90.0, 600.0)      # les combats de début de partie : de 1:30 à 10:00
BOT_AREA = 1800.0           # distance à la bot lane jusqu'où un combat est « au bot »
RIVER_AREA = 3000.0         # …ou jusqu'ici, rivière et jungle, quand les deux duos y prennent part
PRESENT = 2200.0            # vu à moins de cette distance du combat : présent
ARRIVE = 6.0                # secondes avant la première mort où l'on regarde qui est là
TOGETHER = 1200.0           # support et ADC côte à côte
APART = 2000.0              # trop loin l'un de l'autre pour s'aider tout de suite
AHEAD = 1000.0              # plus avancé que l'autre sur la lane d'au moins cette distance
STEP_UP = 500.0             # « s'avance » : au moins cette distance vers l'adversaire dans les 10 s
STEP_TIME = 10.0
FOLLOW_TIME = 4.0           # « suit » : s'avance aussi dans ce délai
PARTED = 15.0               # ensemble il y a moins longtemps que ça : on regarde qui s'est éloigné de l'autre
BACK_FROM_BASE = 45.0       # sorti de la base depuis moins longtemps : il revient, il n'est pas « ailleurs »
HELPING = 2500.0            # à cette distance d'une élimination ou d'un objectif de son équipe : il y aide
AFTER = 75.0                # ce qui est pris dans ce délai est la suite du combat
NEAR_TOWER = 2500.0
VISIT_NEAR = 1800.0         # un joueur d'une autre lane vient au contact du duo…
VISIT_STAY = 4.0            # …pendant au moins ce temps
# Verdict
LEAST = 2.0                 # la même situation doit coûter au moins ce nombre de combats…
LEAST_APPROX = 3.0          # …ou celui-ci quand les morts sont seulement lues sur la minimap
SHARE = 0.6                 # …dans au moins cette part des combats perdus
MARGIN = 2.0                # …et au moins autant de fois de plus que chez le duo d'en face, et que l'autre moitié du duo
HALF = 0.5                  # poids, pour le duo, d'une mort de l'ADC dans sa moitié pendant que le support est ailleurs
LANE_LOST = 500.0           # retard d'or du duo à 14:00 à partir duquel la lane est perdue
LANE_DEATHS = 2             # sans l'or : écart de morts du duo avant 14:00
# Draft
DAMAGE_PER_GOLD = 0.75      # dégâts de l'ADC par pièce d'or, face à l'autre ADC
PROTECT_LOW, CC_LOW = 0.5, 0.6     # soins, boucliers et contrôle du support, face à l'autre support
ONE_KIND = 0.85             # part d'un seul type de dégâts dans l'équipe
DIVE_SHARE, DIVE_DEATHS, DIVERS = 0.6, 3, 2
FRONT = 2                   # à partir de ce nombre de champions solides devant, ils gênent un ADC qui vise
DRAFT_SIGNS = 3             # signes à réunir, dont les dégâts par pièce d'or et un signe venu des profils

CAUTION = ("Deux personnes se partagent la lane, et l'appli ne voit ni les sorts, ni les points de vie, ni ce qu'elles se "
           "disaient. Ces heures sont à revoir dans le replay, pas une preuve de faute.")
PROFILES = os.path.join(os.path.dirname(__file__), "data", "profils.json")
CAUSES = ("support", "adc", "both", "gank", "draft", "open", "even")
BLAMES = ("support", "adc", "both", "gank", "draft")


def _s(v: float) -> str:
    return "{:,}".format(int(round(v))).replace(",", "\u202f")


def _pct(v: float) -> str:
    return "%d %%" % round(100 * v)


def _times(n: int) -> str:
    return "%d fois" % n


def _de(name: str) -> str:
    return ("d'" if name[:1].lower() in "aeiouéèêâîôû" else "de ") + name


def _fights(n: int, word: str = "perdu") -> str:
    return "%d combat%s %s%s" % (n, "s" if n > 1 else "", word, "s" if n > 1 else "")


# ------------------------------------------------------------------ profils de champions
def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


@lru_cache(maxsize=1)
def profiles() -> dict:
    """{champion normalisé: traits}. Fichier absent ou illisible : aucun profil, donc aucune phrase."""
    try:
        with open(PROFILES, encoding="utf-8") as f:
            rows = json.load(f)["champions"]
        return {_norm(k): frozenset(v) for k, v in rows.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


profiles()                 # lus tout de suite : une analyse n'ouvre aucun fichier


def traits(champion: str) -> frozenset | None:
    return profiles().get(_norm(champion))


# ------------------------------------------------------------------ la lane
def _arcs() -> list[tuple[tuple, tuple, float, float]]:
    out, at = [], 0.0
    pts = geo.LANES["bot"]
    for a, b in zip(pts, pts[1:]):
        out.append((a, b, at, geo.dist(a, b)))
        at += geo.dist(a, b)
    return out


ARCS = _arcs()
LANE_LENGTH = ARCS[-1][2] + ARCS[-1][3]


def progress(p: tuple[float, float], team: str) -> float:
    """Chemin parcouru le long de la bot lane depuis la base de cette équipe, en unités."""
    best = None
    for a, b, start, size in ARCS:
        k = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (size * size)))
        d = geo.dist(p, (a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])))
        if best is None or d < best[0]:
            best = (d, start + k * size)
    return best[1] if team == "blue" else LANE_LENGTH - best[1]


def at_bot(p: tuple[float, float]) -> bool:
    return geo.in_base(p) is None and geo.side_of(p) == "bot" and geo.dist_to_lane(p, "bot") <= BOT_AREA


def near_bot(p: tuple[float, float]) -> bool:
    """Au bot, ou dans la rivière et la jungle juste à côté."""
    return at_bot(p) or (geo.in_base(p) is None and geo.side_of(p) == "bot" and geo.dist_to_lane(p, "bot") <= RIVER_AREA)


class Lane:
    """Les deux duos et ce qu'on sait lire de leurs positions."""

    def __init__(self, ctx: Ctx, roles: dict, towers: dict, tower_range: float, rows: dict):
        self.ctx, self.towers, self.tower_range = ctx, towers, tower_range
        self.duo = {}
        for team in ("blue", "red"):
            who = {r: c for c, r in roles.items() if ctx.team_of.get(c) == team}
            self.duo[team] = (who.get("BOTTOM"), who.get("UTILITY"))
        self.known = all(c for pair in self.duo.values() for c in pair)
        #: équipes dont les rôles du duo sont contredits par les sbires (le « support » en a plus que l'« ADC »)
        self.doubt = {t for t, (a, s) in self.duo.items() if a and s
                      and ((rows.get(s) or {}).get("cs") or 0) > ((rows.get(a) or {}).get("cs") or 0)}
        self.members = {c for pair in self.duo.values() for c in pair}
        #: morts dont le lieu est donné par le jeu
        self.placed = {(k["victim"], float(k["t"])) for k in ctx.facts.get("kills") or [] if k.get("x") is not None}

    def seen(self, champ: str, t: float, back: int = 3) -> tuple[float, float] | None:
        """Position vraiment vue (jamais déduite) à cet instant, ou dans les secondes d'avant."""
        inferred = (self.ctx.tracks.get(champ) or {}).get("inf") or []
        k0 = int(round(t))
        for k in range(k0, k0 - back - 1, -1):
            p = self.ctx.raw(champ, k)
            if p is not None and not (k < len(inferred) and inferred[k]):
                return p
        return None

    def spot(self, d: dict) -> tuple[float, float] | None:
        """Le lieu d'une mort, s'il est sûr : donné par le jeu, ou là où l'icône était vraiment vue."""
        sure = (d["champion"], d["t"]) in self.placed or self.seen(d["champion"], d["t"]) is not None
        return (d["x"], d["y"]) if sure else None

    def under(self, p: tuple[float, float], t: float, team: str) -> bool:
        """Sous une tourelle debout de l'équipe `team` ?"""
        return any(t < fall and geo.dist(pos, p) <= self.tower_range for pos, fall in self.towers[team])

    def gap(self, team: str, t: float) -> int | None:
        a, b = (self.seen(c, t) for c in self.duo[team])
        return None if a is None or b is None else int(round(geo.dist(a, b)))

    def levels(self, team: str, t: float) -> list[int | None]:
        return [self.ctx.level(c, t) for c in self.duo[team]]

    def level_gap(self, team: str, t: float) -> int | None:
        """Niveaux du duo moins ceux du duo d'en face. Lu minute par minute, l'écart doit tenir avant et après."""
        def at(when: float) -> int | None:
            mine, theirs = self.levels(team, when), self.levels(other(team), when)
            return None if None in mine + theirs else sum(mine) - sum(theirs)
        now = at(t)
        if now is None or (self.ctx.samples and self.ctx._series(self.ctx.samples, "level", self.duo[team][0], t, 12)):
            return now
        after = at(t + 60)
        if after is None or now * after <= 0:
            return 0 if after is not None else None
        return min(now, after, key=abs)


# ------------------------------------------------------------------ un combat
def find_fights(lane: Lane) -> list[dict]:
    rows = [r for r in _death_rows(lane.ctx) if r["x"] is not None and WINDOW[0] <= r["t"] and near_bot((r["x"], r["y"]))]
    out = []
    for f in _group_fights(rows):
        if f["t0"] > WINDOW[1]:                      # un combat commencé avant la fin se lit jusqu'au bout
            continue
        f["river"] = not any(at_bot((d["x"], d["y"])) for d in f["deaths"])
        acting = {c for d in f["deaths"] for c in [d["champion"], d["killer"]] + d["assisters"] if c}
        if f["river"] and not all(acting & set(pair) for pair in lane.duo.values()):
            continue
        here = _who(lane, f["c"], f["t0"], f["deaths"])
        if any(c in lane.members for team in here["early"].values() for c in team):
            out.append(dict(f, **here))
    return sorted(out, key=lambda f: f["t0"])


def _who(lane: Lane, centre, t0: float, deaths: list[dict]) -> dict:
    """Qui est là quand ça commence, qui arrive ensuite, et qui était peut-être là sans qu'on ait pu le lire."""
    ctx = lane.ctx
    first = deaths[0]
    actors = {c for d in deaths for c in [d["champion"], d["killer"]] + d["assisters"] if c}
    starters = {c for c in [first["champion"], first["killer"]] + first["assisters"] if c}
    early, late, maybe = ({"blue": [], "red": []} for _ in range(3))

    def close(champ: str, a: float, b: float, seen: bool) -> bool:
        spots = [lane.seen(champ, k, 0) if seen else ctx.raw(champ, k) for k in range(int(a), int(b) + 1)]
        spots = [p for p in spots if p is not None]
        # Quelqu'un qui vient de rentrer à la base n'est plus là.
        return bool(spots) and geo.in_base(spots[-1]) is None and any(geo.dist(p, centre) <= PRESENT for p in spots)
    for champ, team in ctx.team_of.items():
        if ctx.death_covering(champ, t0 - 1) is not None and champ != first["champion"]:
            continue
        p = ctx.pos(champ, t0)
        # un sort lancé de l'autre bout de la carte n'est pas une présence
        lost = p is None or geo.dist(p, centre) <= 2 * PRESENT
        # Pour quelqu'un d'une autre lane, seule une position vue compte : c'est lui qui fait le surnombre.
        sure = champ not in lane.members
        if close(champ, t0 - ARRIVE, t0 + 1, sure) or (champ in starters and lost):
            early[team].append(champ)
        elif close(champ, t0 + 1, deaths[-1]["t"] + 1, sure) or (champ in actors and lost):
            late[team].append(champ)
        elif sure and close(champ, t0 - ARRIVE, t0 + 1, False):
            maybe[team].append(champ)
    order = lambda c: (c not in lane.members, c not in [p[0] for p in lane.duo.values()])      # noqa: E731
    return {"early": {k: sorted(v, key=order) for k, v in early.items()},
            "late": {k: sorted(v, key=order) for k, v in late.items()}, "maybe": maybe}


def _partner(lane: Lane, victim: dict) -> dict:
    """Où est l'autre moitié du duo quand ce joueur tombe ?"""
    team, champ, t = victim["team"], victim["champion"], victim["t"]
    adc, sup = lane.duo[team]
    mate = sup if champ == adc else adc
    if lane.ctx.death_covering(mate, t - 0.5) is not None:
        return {"champion": mate, "state": "dead", "dist": None, "ahead": None}
    here = lane.spot(victim)
    p, before = lane.seen(mate, t), lane.seen(mate, t - 4)
    if p is None or here is None:
        return {"champion": mate, "state": "unknown", "dist": None, "ahead": None}
    d = geo.dist(p, here)
    if geo.in_base(p) == team:
        state = "base"
    elif d >= APART and (before is None or geo.dist(before, here) >= APART):
        state = "far"
    else:
        state = "near" if d <= TOGETHER else "mid"
    return {"champion": mate, "state": state, "dist": int(round(d)),
            "ahead": int(round(progress(here, team) - progress(p, team)))}


def _exposed(lane: Lane, victim: dict, mate: dict) -> bool:
    """Tombé devant : sous une tourelle adverse, ou dans la moitié adverse et nettement plus avancé que l'autre."""
    p = lane.spot(victim)
    if p is None:
        return False
    if lane.under(p, victim["t"], other(victim["team"])):
        return True
    return mate["ahead"] is not None and mate["ahead"] >= AHEAD \
        and progress(p, victim["team"]) >= LANE_LENGTH / 2


def _stayed(lane: Lane, victim: dict, mate: str) -> bool | None:
    """Étaient-ils ensemble juste avant, et est-ce surtout l'autre qui est parti ? None : illisible.

    Quelqu'un qui tient pendant que l'autre recule n'est pas « seul devant ». Une position déduite suffit pour en douter.
    """
    ctx, champ, t, team = lane.ctx, victim["champion"], victim["t"], victim["team"]
    here, there = lane.spot(victim), lane.seen(mate, t)
    if here is None or there is None:
        return None
    ks = [k for k in range(int(t), int(t - PARTED) - 1, -1)]
    was = {k: progress(p, team) for k in ks for p in [lane.seen(mate, k, 0)] if p is not None}
    if any(k <= t - PARTED / 2 for k in was) and max(was.values()) - progress(there, team) < STEP_UP:
        return False                                 # l'autre n'a pas reculé
    ks = [k for k in ks if ctx.raw(champ, k) is not None and ctx.raw(mate, k) is not None]
    if not any(k <= t - 5 for k in ks):
        return None
    k = next((k for k in ks if geo.dist(ctx.raw(champ, k), ctx.raw(mate, k)) <= TOGETHER), None)
    if k is None:
        return False
    a, b = progress(ctx.raw(champ, k), team), progress(ctx.raw(mate, k), team)
    if b - progress(there, team) <= progress(here, team) - a:
        return False
    return True if lane.seen(champ, k, 0) and lane.seen(mate, k, 0) else None       # position déduite : le doute, pas plus


def _elsewhere(lane: Lane, champ: str, t: float) -> bool:
    """Ce joueur avait-il une raison d'être ailleurs : il revient de la base, ou il aide son équipe dans les 30 s autour ?
    Vrai aussi quand on ne peut pas le savoir."""
    ctx, team = lane.ctx, lane.ctx.team_of[champ]
    if ctx.facts.get("kills") is None:
        return True
    for k in range(int(t - BACK_FROM_BASE), int(t) + 1):
        p = ctx.raw(champ, k)
        if (p is not None and geo.in_base(p) == team) or ctx.death_covering(champ, k) is not None:
            return True
    for r in (ctx.facts.get("kills") or []) + (ctx.facts.get("objectives") or []) + (ctx.facts.get("buildings") or []):
        if abs(r["t"] - t) > 30 or r.get("victim") == champ:
            continue
        if champ in [r.get("killer")] + list(r.get("assisters") or []):
            return True
        # Pas cité par le jeu, mais juste à côté de ce que son équipe prend.
        ours = ctx.team_of.get(r["victim"]) == other(team) if "victim" in r else \
            r.get("team") == (other(team) if r.get("kind") else team)
        pit = geo.camp_by_id(PITS.get(r.get("type")) or "") or {}
        x, y = (r["x"], r["y"]) if r.get("x") is not None else (pit.get("x"), pit.get("y"))
        p = ctx.pos(champ, r["t"])
        if ours and x is not None and p is not None and geo.dist(p, (x, y)) <= HELPING:
            return True
    return False


def ahead_alone(lane: Lane, f: dict, victim: dict, mate: dict) -> bool | None:
    """Ce joueur du duo est-il tombé seul devant ? None : une position manque pour le dire."""
    team = victim["team"]
    if mate["state"] != "far" or f["river"] or not _exposed(lane, victim, mate):
        return False
    if any(c not in lane.members for c in f["early"][team] + f["late"][team] + f["maybe"][team]):
        return False                                 # quelqu'un d'une autre lane est avec lui
    stayed = _stayed(lane, victim, mate["champion"])
    if stayed:
        return False
    return None if stayed is None or f["maybe"][other(team)] else True


def cause_of(lane: Lane, f: dict, team: str) -> str | None:
    """Ce qui explique un combat perdu par cette équipe ; None s'il n'est pas perdu, « plain » si rien ne se voit."""
    foe = other(team)
    ours = [d for d in f["deaths"] if d["team"] == team]
    if len(ours) <= len(f["deaths"]) - len(ours):
        return None
    victim = next((d for d in ours if d["champion"] in lane.duo[team]), None)
    if victim is None:
        return "plain"                               # seul quelqu'un d'une autre lane est tombé
    mate = _partner(lane, victim)
    who = "adc" if victim["champion"] == lane.duo[team][0] else "support"
    here = lane.spot(victim)
    tower = here is not None and lane.under(here, victim["t"], foe)
    outnumbered = _thirds(lane, f, foe) > _thirds(lane, f, team)
    alone = ahead_alone(lane, f, victim, mate)
    if alone and (tower or not outnumbered):
        return who
    if outnumbered:
        return "gank"
    if mate["state"] == "far":
        if alone is None:
            return "unknown"
        exposed = _exposed(lane, victim, mate)
        if exposed and _stayed(lane, victim, mate["champion"]):
            return "covered"
        return "absent" if who == "adc" and not exposed and not f["river"] \
            and not _elsewhere(lane, mate["champion"], victim["t"]) else "plain"
    if mate["state"] in ("near", "mid"):
        behind = lane.level_gap(team, f["t0"] - 1)
        if tower or (behind is not None and behind <= -1):
            return "both"
    return "plain" if mate["state"] != "unknown" else "unknown"


def _thirds(lane: Lane, f: dict, team: str) -> int:
    return sum(1 for c in f["early"][team] if c not in lane.members)


# ------------------------------------------------------------------ qui s'avance
def _steps_up(lane: Lane, champ: str, t0: float) -> float | None | bool:
    """Heure à laquelle ce joueur s'avance nettement avant le combat ; False : il ne le fait pas ; None : illisible."""
    team = lane.ctx.team_of[champ]
    low, seen, at = None, 0, False
    for k in range(int(t0 - STEP_TIME), int(t0) + 1):
        p = lane.seen(champ, k, 0)
        if p is None or geo.in_base(p):
            continue
        seen += 1
        v = progress(p, team)
        if low is None or v < low[1]:
            low, at = (k, v), False
        elif at is False and v - low[1] >= STEP_UP:
            at = float(k)
    return at if seen >= STEP_TIME * 0.6 else None


def _first_step(lane: Lane, f: dict) -> dict:
    steps = {c: _steps_up(lane, c, f["t0"]) for c in lane.members
             if c in f["early"]["blue"] + f["early"]["red"]}
    moved = sorted((v, c) for c, v in steps.items() if v not in (None, False))
    if not moved:
        return {"champion": None, "t": None, "mate": None, "follow": None, "unread": None in steps.values()}
    t, champ = moved[0]
    adc, sup = lane.duo[lane.ctx.team_of[champ]]
    mate = sup if champ == adc else adc
    v = steps.get(mate, None if mate in f["early"][lane.ctx.team_of[champ]] else False)
    follow = None if v is None else v is not False and v - t <= FOLLOW_TIME
    return {"champion": champ, "t": t, "mate": mate, "follow": follow, "unread": False}


# ------------------------------------------------------------------ un combat, en phrases
def _tower_near(lane: Lane, p, t: float, team: str) -> str | None:
    rows = lane.ctx.facts.get("buildings")
    falls = {(b.get("team"), b.get("tier")): b["t"] for b in rows or []
             if b.get("kind") == "tower" and b.get("lane") == "bot"}
    best = None
    for owner in ("blue", "red"):
        for k, (kind, where, tier) in enumerate(bld.KINDS):
            if kind == "tower" and where == "bot" and t < falls.get((owner, tier), float("inf")):
                d = geo.dist(STRUCTURES[owner][k], p)
                if d <= NEAR_TOWER and (best is None or d < best[0]):
                    best = (d, owner, tier)
    if best is None:
        return None
    word = {"outer": "tourelle extérieure", "inner": "tourelle intérieure", "base": "tourelle d'inhibiteur"}[best[2]]
    return ("près de ta %s" % word) if best[1] == team else ("près de la %s adverse" % word)


def _next(lane: Lane, f: dict, team: str) -> list[str]:
    facts, out = lane.ctx.facts, []
    inside = lambda r: f["t0"] < r["t"] <= f["t1"] + AFTER       # noqa: E731
    for b in facts.get("buildings") or []:
        if inside(b) and b.get("lane") == "bot" and b.get("team") in ("blue", "red"):
            out.append((b["t"], b["team"] != team, building_label(b)))
    for o in facts.get("objectives") or []:
        if inside(o) and o.get("team") in ("blue", "red") and o["type"] == "Dragon":
            out.append((o["t"], o["team"] == team, objective_label(o)))
    return ["%s : %s, à %s" % ("ton équipe" if won else "l'équipe d'en face", what, fmt_time(t))
            for t, won, what in sorted(out)]


CAUSE_TAG = {"support": "support seul devant", "adc": "ADC seul devant", "gank": "en infériorité",
             "absent": "ADC sans son support", "both": "le duo ensemble", "covered": "l'un tient, l'autre recule"}


def tell(lane: Lane, f: dict, team: str) -> dict:
    """Un combat raconté pour cette équipe : des lignes courtes, chacune tirée d'une position ou d'un événement."""
    ctx, foe = lane.ctx, other(team)
    name = lambda c: "toi" if c == ctx.me else ctx.label[c]        # noqa: E731
    ours = sum(1 for d in f["deaths"] if d["team"] == team)
    theirs = len(f["deaths"]) - ours
    cause = cause_of(lane, f, team) if ours > theirs else cause_of(lane, f, foe)
    rows = [{"label": "Là au début", "text": "%s contre %s" % (
        _join([name(c) for c in f["early"][team]]) or "personne de ton équipe",
        _join([name(c) for c in f["early"][foe]]) or "personne de repéré en face")}]
    late = f["late"][team] + f["late"][foe]
    if late:
        rows[0]["text"] += ", puis " + _join([name(c) for c in late])
    maybe = f["maybe"][team] + f["maybe"][foe]
    if maybe:
        rows[0]["text"] += " ; peut-être aussi %s (icône cachée)" % _join([name(c) for c in maybe])
    mine, them = lane.levels(team, f["t0"] - 1), lane.levels(foe, f["t0"] - 1)
    if None not in mine + them:
        gap = lane.level_gap(team, f["t0"] - 1)
        rows.append({"label": "Niveaux", "text": "%d et %d contre %d et %d (ADC et support)%s" % (
            mine[0], mine[1], them[0], them[1],
            "" if gap or sum(mine) == sum(them) else ", relevés à la minute : l'écart n'est pas sûr")})
    before, during = lane.gap(team, f["t0"] - 5), lane.gap(team, f["t0"])
    gone = []
    for c in lane.duo[team]:
        p = lane.seen(c, f["t0"])
        if ctx.death_covering(c, f["t0"] - 0.5) is not None:
            gone.append("tu attends de réapparaître" if c == ctx.me else "%s attend de réapparaître" % ctx.label[c])
        elif p is not None and geo.in_base(p) == team:
            gone.append("tu es à la base" if c == ctx.me else "%s est à la base" % ctx.label[c])
    if not gone and before is None and during is None:
        apart = "distance non lue : une icône en cachait une autre, ou l'un des deux n'était pas là"
    elif gone:
        apart = " ; ".join(gone)
    else:
        apart = " ; ".join("%s unités %s" % (_s(v), when) for v, when in (
            (before, "5 s avant"), (during, "au début du combat")) if v is not None)
    rows.append({"label": "Ton ADC et ton support", "text": apart})
    step = _first_step(lane, f)
    if step["champion"]:
        who, mate = step["champion"], step["mate"]
        verb, no = (("suis", "tu ne suis pas") if mate == ctx.me else ("suit", "%s ne suit pas" % ctx.label[mate]))
        say = "tu %s" % verb if mate == ctx.me else "%s %s" % (ctx.label[mate], verb)
        rows.append({"label": "Qui s'avance", "text": "%s d'abord, à %s ; %s" % (
            name(who), fmt_time(step["t"]), "la suite n'est pas lisible" if step["follow"] is None
            else say if step["follow"] else no)})
    elif not step["unread"]:
        rows.append({"label": "Qui s'avance", "text": "personne nettement dans les %s d'avant" % _secs(STEP_TIME)})
    rows.append({"label": "Qui tombe", "text": ", puis ".join("%s à %s" % (name(d["champion"]), fmt_time(d["t"]))
                                                            for d in f["deaths"])})
    rows += [{"label": "Ensuite", "text": t} for t in _next(lane, f, team)]
    a, b = len(f["early"][team]), len(f["early"][foe])
    size = "%d contre %d" % (a, b) if a and b else "Mort isolée"
    near = "dans la rivière ou la jungle, côté bot" if f["river"] else _tower_near(lane, f["c"], f["t0"], team)
    tags = [CAUSE_TAG[cause]] if cause in CAUSE_TAG else []
    if ours < theirs and cause:                      # la situation est celle du duo d'en face
        tags = [t + (", en face" if cause != "gank" else "") for t in tags]
        tags = ["en supériorité" if cause == "gank" else t for t in tags]
    for r in rows:
        r["text"] = r["text"][:1].upper() + r["text"][1:]
    return {"t": round(f["t0"], 1), "t1": round(f["t1"], 1), "title": size + (", " + near if near else ""),
            "verdict": "bad" if ours > theirs else "good" if theirs > ours else "even",
            "deaths": [ours, theirs], "case": cause, "tags": tags, "rows": rows}


# ------------------------------------------------------------------ les pièges, comptés à part
def visits(lane: Lane, team: str) -> list[dict]:
    """Les venues, au contact de ce duo, d'un joueur adverse d'une autre lane ; et si quelqu'un du duo en meurt."""
    ctx, out = lane.ctx, []
    falls = [d["t"] for c in lane.duo[team] for d in ctx.deaths.get(c) or []]
    for champ, tm in ctx.team_of.items():
        if tm == team or champ in lane.members:
            continue
        runs: list[list[int]] = []
        for k in range(int(WINDOW[0]), int(min(WINDOW[1], ctx.length)) + 1):
            p = lane.seen(champ, k, 0)
            if p is None or not at_bot(p):
                continue
            if not any(q is not None and geo.dist(p, q) <= VISIT_NEAR for q in (lane.seen(c, k, 0) for c in lane.duo[team])):
                continue
            if runs and k - runs[-1][1] <= 10:
                runs[-1][1] = k
            else:
                runs.append([k, k])
        for a, b in runs:
            if b - a + 1 >= VISIT_STAY:
                out.append({"t": float(a), "champion": champ, "death": any(a - 5 <= t <= b + 15 for t in falls)})
    return sorted(out, key=lambda v: v["t"])


def traps(lane: Lane, fights: list[dict], team: str) -> dict[str, list[float]]:
    """Pour ce duo, les heures de chaque situation. Un même combat peut en cocher plusieurs."""
    foe = other(team)
    out: dict[str, list[float]] = {k: [] for k in ("lost", "support_ahead", "adc_ahead", "adc_apart", "behind", "tower",
                                                   "outnumbered", "avoided")}
    for f in fights:
        ours = [d for d in f["deaths"] if d["team"] == team]
        lost = len(ours) > len(f["deaths"]) - len(ours)
        if lost:
            out["lost"].append(f["t0"])
            gap = lane.level_gap(team, f["t0"] - 1)
            if gap is not None and gap <= -1:
                out["behind"].append(f["t0"])
            if _thirds(lane, f, foe) > _thirds(lane, f, team):
                out["outnumbered"].append(f["t0"])
        for d in ours:
            if d["champion"] not in lane.duo[team]:
                continue
            here = lane.spot(d)
            if here is not None and lane.under(here, d["t"], foe):
                out["tower"].append(d["t"])
            mate = _partner(lane, d)
            if ahead_alone(lane, f, d, mate):
                out["adc_ahead" if d["champion"] == lane.duo[team][0] else "support_ahead"].append(d["t"])
            if mate["state"] in ("far", "base") and d["champion"] == lane.duo[team][0]:
                out["adc_apart"].append(d["t"])
    out["avoided"] = [v["t"] for v in visits(lane, team) if not v["death"]]
    return out


TRAP_LABEL = (("lost", "Combats perdus au bot"),
              ("support_ahead", "Support mort devant, avec son ADC loin derrière"),
              ("adc_ahead", "ADC mort devant, avec son support loin derrière"),
              ("adc_apart", "ADC mort avec son support en vie ailleurs"),
              ("behind", "Combats perdus avec un niveau de retard ou plus"),
              ("tower", "Morts du duo sous la tourelle adverse"),
              ("outnumbered", "Combats perdus en infériorité"),
              ("avoided", "Venues d'un adversaire d'une autre lane sans mort du duo"))


# ------------------------------------------------------------------ la draft
def _ratio(a, b) -> float | None:
    return a / b if a is not None and b else None


def draft(lane: Lane, rows: dict, team: str) -> dict:
    """Le contexte de l'assemblage des champions, vu par cette équipe : des lignes, et combien pèsent contre elle."""
    ctx, foe = lane.ctx, other(team)
    adc, sup = lane.duo[team]
    adc2, sup2 = lane.duo[foe]
    final, L = ctx.facts.get("final") or {}, ctx.label
    subject = lambda c, you, they: "Tu " + you if c == ctx.me else "%s %s" % (L[c], they)      # noqa: E731
    items: list[dict] = []

    def add(key: str, text: str, sign: bool, profile: bool = False) -> None:
        items.append({"key": key, "text": text, "sign": sign, "profile": profile})
    a, b = rows[adc], rows[adc2]
    x, y = _ratio(a["damage"], a["gold"]), _ratio(b["damage"], b["gold"])
    if x is not None and y:
        text = "%s %s dégâts aux champions pour 1\u202f000 po gagnés, contre %s pour %s." % (
            subject(adc, "fais", "fait"), _s(1000 * x), _s(1000 * y), L[adc2])
        if a["damage_share"] is not None and b["damage_share"] is not None:
            text += " Part des dégâts de l'équipe : %s contre %s." % (_pct(a["damage_share"]), _pct(b["damage_share"]))
        add("damage", text, x < DAMAGE_PER_GOLD * y)
    mine, theirs = traits(adc), traits(adc2)
    order = ("portee_courte", "portee_moyenne", "portee_longue")
    reach = [next((i for i, k in enumerate(order) if k in t), None) if t else None for t in (mine, theirs)]
    if None not in reach and reach[0] != reach[1]:
        far, near = (adc, adc2) if reach[0] > reach[1] else (adc2, adc)
        add("range", "Selon nos profils, %s touche de plus loin %s." % (
            L[far], ("qu'" if _de(L[near]).startswith("d'") else "que ") + L[near]), False, True)
    s, z = rows[sup], rows[sup2]
    if None not in (s["protect"], z["protect"], s["cc"], z["cc"]):
        low = z["protect"] >= 2000 and s["protect"] < PROTECT_LOW * z["protect"] and s["cc"] < CC_LOW * z["cc"]
        fragile = bool(mine and "a_proteger" in mine)
        text = "%s %s de soins et de boucliers et %d s de contrôle, contre %s et %d s en face." % (
            subject(sup, "donnes", "donne"), _s(s["protect"]), s["cc"], _s(z["protect"]), z["cc"])
        if low and fragile:
            text += " Selon nos profils, %s fait partie des champions à protéger en combat." % L[adc]
        add("protect", text, low and fragile, low and fragile)
    kinds = [sum((final.get(c) or {}).get(k) or 0 for c, tm in ctx.team_of.items() if tm == team)
             for k in ("damage_physical", "damage_magic", "damage_true")]
    if sum(kinds) >= 10000 and all((final.get(c) or {}).get("damage_physical") is not None
                                   for c, tm in ctx.team_of.items() if tm == team):
        phys, magic = kinds[0] / sum(kinds), kinds[1] / sum(kinds)
        one = max(phys, magic) >= ONE_KIND
        add("mix", "Dégâts de ton équipe : %s physiques, %s magiques.%s" % (
            _pct(phys), _pct(magic), " Une seule résistance peut presque suffire à s'en protéger." if one else ""), one)
    known = {c: traits(c) for c in ctx.team_of}
    who = lambda tm, trait: [c for c, t in ctx.team_of.items() if t == tm and known[c] and trait in known[c]]     # noqa: E731
    names = lambda cs: _join(["toi" if c == ctx.me else L[c] for c in cs])      # noqa: E731
    wall = who(foe, "devant")
    if mine and "a_viser" in mine and len(wall) >= FRONT:
        text = "Selon nos profils, %s surtout de sorts à viser, et %s peuvent tenir devant en face : ses dégâts peuvent " \
               "être plus difficiles à poser." % (subject(adc, "dépends", "dépend"), names(wall))
        if adc == ctx.me:
            text = text.replace(" ses dégâts", " tes dégâts")
        if theirs and "cible" in theirs:
            text += " %s fait surtout les siens en ciblant." % L[adc2]
        taken = {c: (final.get(c) or {}).get("damage_taken") for c, t in ctx.team_of.items() if t == foe}
        if None not in taken.values() and sum(taken.values()):
            text += " %s prennent %s des dégâts subis par leur équipe." % (
                names(wall), _pct(sum(taken[c] for c in wall) / sum(taken.values())))
        add("aim", text + " L'appli ne voit pas les sorts ratés.", True, True)
    # Les deux équipes entières : il faut les dix profils pour pouvoir écrire « personne ».
    if None not in known.values():
        for key, trait, start in (("front", "devant", "pour tenir devant"), ("engage", "engage", "pour lancer un combat")):
            us, them = who(team, trait), who(foe, trait)
            text = "Selon nos profils, %s : %s dans ton équipe, %s en face." % (
                start, names(us) or "personne", names(them) or "personne")
            sure = [who(t, "engage_sur") for t in (team, foe)] if key == "engage" else [[], []]
            if any(sure):
                text += " Difficile à éviter : %s d'un côté, %s de l'autre." % tuple(names(cs) or "personne" for cs in sure)
            add(key, text, bool(them) and not us, True)
        if len(wall) >= FRONT:
            us = who(team, "anti_solide")
            tail = ". Pour les faire tomber, ton équipe a surtout : %s." % names(us) if us else \
                ", et personne dans ton équipe n'est fait pour les faire tomber."
            add("melt", "Selon nos profils, %s peuvent tenir devant en face%s" % (names(wall), tail), not us, True)
    divers = [c for c in who(foe, "plonge") if c not in lane.members]     # le duo d'en face est déjà au contact
    falls = [d for d in ctx.deaths.get(adc) or [] if d.get("killer") in ctx.team_of]
    hit = [d for d in falls if set([d["killer"]] + list(d.get("assisters") or [])) & set(divers)]
    if divers and falls:
        sign = len(divers) >= DIVERS and len(falls) >= DIVE_DEATHS and len(hit) >= DIVE_SHARE * len(falls)
        add("dive", "Selon nos profils, %s peu%s atteindre vite l'ADC. %s : %d sur %d." % (
            names(divers), "t" if len(divers) == 1 else "vent",
            ("Tes morts" if adc == ctx.me else "Morts " + _de(L[adc])) + " auxquelles " + (
                "ce champion participe" if len(divers) == 1 else "un de ces champions participe"), len(hit), len(falls)), sign, True)
    signs = [i for i in items if i["sign"]]
    # Ce qui rendait le rôle de l'ADC difficile, sans parler de la façon de jouer.
    hard = next((i["text"] for i in signs if i["key"] in ("aim", "dive", "protect")), None)
    strong = any(i["key"] == "damage" for i in signs) and any(i["profile"] for i in signs) and len(signs) >= DRAFT_SIGNS
    return {"items": items, "signs": len(signs), "strong": strong, "hard": hard}


# ------------------------------------------------------------------ verdict
def _lane_state(ctx: Ctx, lane: Lane, team: str, ours: bool, gold_14: int | None, end: float) -> tuple[bool | None, str]:
    """La lane était-elle perdue à 14:00 pour cette équipe ? Avec de quoi le montrer."""
    who = "ton duo bot" if ours else "le duo d'en face"
    if gold_14 is not None:
        return gold_14 <= -LANE_LOST, "%s a %s po %s" % (who, _s(abs(gold_14)), "de retard" if gold_14 < 0 else "d'avance")
    if ctx.length < WINDOW[1]:
        return None, "partie trop courte"
    count = [sum(1 for c in lane.duo[t] for d in ctx.deaths.get(c) or [] if d["t"] < end) for t in (team, other(team))]
    return count[0] - count[1] >= LANE_DEATHS, "%s a %d mort%s, contre %d" % (
        who, count[0], "s" if count[0] > 1 else "", count[1])


def _tally(lane: Lane, fights: list[dict], team: str) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for f in fights:
        cause = cause_of(lane, f, team)
        if cause:
            out.setdefault(cause, []).append(f["t0"])
    return out


def _weights(tally: dict[str, list[float]]) -> dict[str, float]:
    n = lambda k: len(tally.get(k) or [])            # noqa: E731
    # L'ADC tombe sans son support : ni l'un (parti pour une raison inconnue) ni l'autre (resté seul en lane) n'est désigné.
    # Ça pèse à moitié, et seulement sur le duo.
    return {"support": float(n("support")), "adc": float(n("adc")), "both": n("both") + HALF * n("absent"),
            "gank": float(n("gank"))}


def judge(tally: dict, foes: dict, exact: bool) -> str:
    """La cause qui revient, ou « open ». Voir LEAST, SHARE et MARGIN."""
    lost = sum(len(v) for v in tally.values())
    mine, theirs = _weights(tally), _weights(foes)
    least = LEAST if exact else LEAST_APPROX
    count = lambda k: len(tally.get(k) or []) + (len(tally.get("absent") or []) if k == "both" else 0)       # noqa: E731
    mate = {"support": "adc", "adc": "support"}
    passed = [k for k in mine if mine[k] >= least and mine[k] - theirs[k] >= MARGIN and count(k) >= SHARE * lost
              and (k not in mate or mine[k] - mine[mate[k]] >= MARGIN)]
    if len(passed) == 1:
        return passed[0]
    # Chacun son tour : le support et l'ADC tombent seuls devant, aussi souvent ou presque.
    one = [mine["support"], mine["adc"]]
    if not passed and min(one) >= 1 and sum(one) >= least + 1 and sum(one) - theirs["support"] - theirs["adc"] >= MARGIN \
            and count("support") + count("adc") >= SHARE * lost:
        return "both"
    return "open"


def excused(lane: Lane, fights: list[dict], team: str) -> list[str]:
    """Ceux qui tombent plusieurs fois en tenant pendant que l'autre recule : leurs morts ne suffisent pas à les désigner."""
    held = [next(d["champion"] for d in f["deaths"] if d["team"] == team and d["champion"] in lane.duo[team])
            for f in fights if cause_of(lane, f, team) == "covered"]
    return sorted(c for c in set(held) if held.count(c) >= LEAST)


def _headline(ctx: Ctx, lane: Lane, cause: str, subject: str, ours: bool) -> str:
    adc, sup = lane.duo[subject]
    if cause in ("support", "adc"):
        c = sup if cause == "support" else adc
        role = "support" if cause == "support" else "ADC"
        if c == ctx.me:
            return "En lane, c'est surtout ton poste %s qui coûte." % ("de support" if cause == "support" else "d'ADC")
        return ("En lane, c'est surtout %s (%s) qui coûte." % ("ton " + role, ctx.label[c])) if ours else \
            "En face, c'est surtout leur %s (%s) qui a coûté la lane." % (role, ctx.label[c])
    if cause == "both":
        return "En lane, le duo perd à deux : rien ne sépare le support et l'ADC." if ours else \
            "En face, le duo perd à deux : rien ne sépare leur support et leur ADC."
    if cause == "gank":
        return "En lane, le bot tombe surtout en infériorité : les renforts adverses font la différence." if ours else \
            "En face, leur duo tombe surtout en infériorité : vos renforts font la différence."
    if cause == "draft":
        return "L'assemblage des champions a peut-être pesé %s, sans désigner quelqu'un." % (
            "contre ton équipe" if ours else "contre l'équipe d'en face")
    if cause == "even":
        return "Le duo bot est à l'équilibre : il n'y a pas de cause à chercher."
    return "Rien ne permet de trancher entre le support, l'ADC, les ganks et la draft."


def _proof(ctx: Ctx, lane: Lane, cause: str, subject: str, ours: bool, tally: dict, foes: dict) -> list[dict]:
    lost = sum(len(v) for v in tally.values())
    adc, sup = lane.duo[subject]
    falls = lambda c: "tu tombes" if c == ctx.me else ctx.label[c] + " tombe"        # noqa: E731
    name = lambda c: "toi" if c == ctx.me else ctx.label[c]                          # noqa: E731
    out = []

    def add(times: list[float], what: str, theirs: list[float] | None = None) -> None:
        tail = "" if theirs is None else " %s : %s." % (
            "Pour l'autre duo" if ours else "Pour le duo de ton équipe", _times(len(theirs)) if theirs else "jamais")
        share = "Les %s" % _fights(lost) if len(times) == lost > 1 else "%d des %s" % (len(times), _fights(lost))
        by = "" if ours else " par le duo d'en face"
        out.append({"text": "%s%s avant %s : %s.%s" % (share, by, fmt_time(WINDOW[1]), what, tail), "times": sorted(times)})
    alone = "%s devant, avec %s en vie à plus de " + _s(APART) + " unités"
    for k, a, b in (("support", sup, adc), ("adc", adc, sup)):
        if cause in (k, "both") and tally.get(k):
            add(tally[k], alone % (falls(a), name(b)), foes.get(k) or [])
    if cause == "both" and tally.get("absent"):
        add(tally["absent"], "%s avant le milieu de la lane pendant que %s ailleurs, sans élimination ni objectif de ce côté" % (
            falls(adc), "tu es" if sup == ctx.me else ctx.label[sup] + " est"),
            foes.get("absent") or [])
    if cause == "both" and tally.get("both"):
        add(tally["both"], "les deux sont là, sous la tourelle adverse ou avec un niveau de retard", foes.get("both") or [])
    if cause == "gank" and tally.get("gank"):
        add(tally["gank"], "il y a plus de renforts en face quand ça commence", foes.get("gank") or [])
    return out


def _why_open(tally: dict, lane_lost: bool | None, state: str, exact: bool, ours: bool, end: float) -> str:
    lost = sum(len(v) for v in tally.values())
    if lane_lost is False:
        return "La lane n'était pas encore %s à %s (%s) : l'écart se creuse plus tard, quand tout le monde bouge." % (
            "perdue" if ours else "gagnée", fmt_time(end), state)
    if lane_lost is None:
        return "La partie, ou son enregistrement, s'arrête avant %s : impossible de dire si la lane était %s." % (
            fmt_time(WINDOW[1]), "perdue" if ours else "gagnée")
    if not lost:
        return "Aucun combat %s au bot n'a été repéré avant %s : l'écart vient d'ailleurs (sbires, tourelle, suite de la " \
               "partie)." % ("perdu" if ours else "gagné", fmt_time(WINDOW[1]))
    words = {"support": "support seul devant", "adc": "ADC seul devant", "both": "le duo ensemble sous tourelle ou en retard "
             "de niveau", "gank": "en infériorité", "absent": "ADC sans son support", "plain": "sans cause visible",
             "unknown": "positions non lues", "covered": "l'un tient pendant que l'autre recule"}
    parts = ["%s (%d)" % (words[k], len(tally[k])) for k in words if tally.get(k)]
    least = LEAST if exact else LEAST_APPROX
    return "%s au bot%s avant %s : %s. Il faudrait la même situation au moins %d fois, dans %s de ces combats, et %d fois " \
           "de plus que l'autre duo." % (
               _fights(lost).capitalize(), "" if ours else " par le duo d'en face", fmt_time(WINDOW[1]), ", ".join(parts), least,
               _pct(SHARE), MARGIN)


def _missing(ctx: Ctx, lane: Lane, fights: list[dict], exact: bool, end: float) -> list[str]:
    out = []
    if ctx.facts.get("minutes") is None:
        out.append("L'or minute par minute n'est pas connu : l'état de la lane à %s est estimé avec les morts du duo." %
                   fmt_time(end))
    if not exact:
        out.append("Les éliminations sont déduites de la minimap : heures et lieux approximatifs. Il faut donc %d fois la même "
                   "situation, au lieu de %d, pour conclure." % (LEAST_APPROX, LEAST))
    for t in sorted(lane.doubt):
        adc, sup = lane.duo[t]
        out.append("%s, noté support, finit avec plus de sbires que %s : les rôles sont peut-être inversés, donc l'appli ne "
                   "désigne pas l'un des deux." % (ctx.label[sup], ctx.label[adc]))
    if any(lane.levels(t, f["t0"] - 1).count(None) for f in fights for t in ("blue", "red")):
        out.append("Les niveaux ne sont pas connus pour tous les combats.")
    return out


def _came(lane: Lane, fights: list[dict], team: str, champ: str | None) -> list[float]:
    """Les passages de ce joueur près du duo d'en face : vu au contact, ou présent dans un combat."""
    out = [v["t"] for v in visits(lane, other(team)) if v["champion"] == champ]
    for f in fights:
        if champ in f["early"][team] + f["late"][team] and not any(abs(t - f["t0"]) <= 30 for t in out):
            out.append(f["t0"])
    return sorted(out)


def _jungler(lane: Lane, fights: list[dict], tally_times: list[dict], team: str, ours: bool, reach: float) -> dict | None:
    """Une phrase chiffrée : ce que le jungler de l'équipe a fait, ou pouvait faire, au bot avant 10:00."""
    ctx = lane.ctx
    champ, rival = ctx.junglers.get(team), ctx.junglers.get(other(team))
    if champ not in ctx.team_of:
        return None
    mine, theirs, you = _came(lane, fights, team, champ), _came(lane, fights, other(team), rival), champ == ctx.me
    text = "Avant %s, " % fmt_time(WINDOW[1])
    if mine:
        text += "%s %s près du duo d'en face" % ("tu passes" if you else "%s passe" % ctx.label[champ], _times(len(mine)))
    else:
        text += "%s jamais près du duo d'en face" % ("tu ne passes" if you else "%s ne passe" % ctx.label[champ])
    if rival in ctx.team_of:
        text += " (%s, près du duo de ton équipe : %s)" % (ctx.label[rival], _times(len(theirs)) if theirs else "jamais")
    there, near = [], []
    for f in tally_times:
        if champ in f["early"][team]:
            there.append(f["t0"])
            continue
        if ctx.death_covering(champ, f["t0"] - 8) is not None:
            continue
        p = ctx.pos(champ, f["t0"] - 8)
        if p is not None and _eta(geo.dist(p, f["c"])) <= reach:
            near.append(f["t0"])
    if tally_times:
        n = len(tally_times)
        text += ". Sur %s, %s là %s" % (
            ("les %s" if n > 1 else "le seul combat %s") % (_fights(n, "perdu" if ours else "gagné") if n > 1 else
                                                           "perdu" if ours else "gagné"),
            "tu es" if you else "%s est" % ctx.label[champ], _times(len(there)))
        if ours:
            text += " et à moins de %s de trajet %s" % (_secs(reach), _times(len(near)))
    return {"text": text + ".", "times": sorted(near if ours else there)}


def note(view: dict, end: dict, rows: dict) -> str | None:
    """La conclusion compare toute la partie, cette section la lane : le dire quand la première seule cite quelqu'un."""
    if view["cause"] != "open" or end.get("sector") != "bot" or len(end.get("focus") or []) != 1:
        return None
    who = rows[end["focus"][0]]
    return "La conclusion cite %s d'après les chiffres de toute la partie, face à son vis-à-vis. Ça ne dit pas pourquoi la " \
           "lane s'est jouée comme ça." % ("ton poste" if who["me"] else who["label"])


# ------------------------------------------------------------------ assemblage
def build(ctx: Ctx, rows: dict, roles: dict, sector: dict[str, dict | None], towers: dict, *,
          tower_range: float, lane_end: float, reach: float) -> dict[str, dict | None]:
    """Le duo bot vu par chaque équipe. `sector` : le poste « bot » de lineup, par équipe."""
    ctx.me = next((c for c, r in rows.items() if r.get("me")), None)
    lane = Lane(ctx, roles, towers, tower_range, rows)
    if not lane.known:
        return {"blue": None, "red": None}
    fights = find_fights(lane)
    exact = ctx.facts.get("kills") is not None
    tally = {t: _tally(lane, fights, t) for t in ("blue", "red")}
    counts = {t: traps(lane, fights, t) for t in ("blue", "red")}
    context = {t: draft(lane, rows, t) for t in ("blue", "red")}
    out: dict[str, dict | None] = {}
    for team in ("blue", "red"):
        foe, sec = other(team), sector.get(team) or {}
        state = {"bad": "lost", "good": "won"}.get(sec.get("verdict"), "even")
        subject = foe if state == "won" else team
        ours = subject == team
        lane_lost, shown = _lane_state(ctx, lane, subject, ours, None if sec.get("gold_14") is None else
                                       sec["gold_14"] * (1 if ours else -1), lane_end)
        cause = "even"
        if state != "even":
            cause = judge(tally[subject], tally[other(subject)], exact) if lane_lost else "open"
            if cause in ("support", "adc") and subject in lane.doubt:
                cause = "both"
            if cause == "open" and context[subject]["strong"] and context[other(subject)]["signs"] <= 1:
                cause = "draft"
        proof = _proof(ctx, lane, cause, subject, ours, tally[subject], tally[other(subject)]) if cause in BLAMES else []
        why = _why_open(tally[subject], lane_lost, shown, exact, ours, lane_end) if cause == "open" else None
        if cause == "draft":
            proof = [{"text": i["text"], "times": []} for i in context[subject]["items"] if i["sign"]] if ours else [
                {"text": "%d signes sur l'équipe d'en face, dont les dégâts de son ADC rapportés à son or." %
                         context[subject]["signs"], "times": []}]
        mattered = [f for f in fights if cause_of(lane, f, subject)]
        out[team] = {
            "state": state, "side": subject, "cause": cause, "us": list(lane.duo[team]), "them": list(lane.duo[foe]),
            "headline": _headline(ctx, lane, cause, subject, ours), "why": why, "evidence": proof,
            "caution": CAUTION, "window": list(WINDOW),
            "fights": [tell(lane, f, team) for f in fights],
            "counts": [{"key": k, "label": label, "a": len(counts[team][k]), "b": len(counts[foe][k]),
                        "times_a": sorted(counts[team][k]), "times_b": sorted(counts[foe][k])} for k, label in TRAP_LABEL],
            "draft": context[team]["items"], "hard": context[team]["hard"], "excused": excused(lane, fights, team),
            "jungler": _jungler(lane, fights, mattered, team, ours, reach),
            "missing": _missing(ctx, lane, fights, exact, lane_end)}
    return out
