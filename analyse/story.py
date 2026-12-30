"""Quand et où la partie a basculé, et ce que le joueur pouvait y faire.

On regroupe d'abord les faits de la partie en « moments » : un combat (des morts rapprochées dans le
temps et sur la carte), avec les objectifs et les bâtiments pris dans la foulée par le camp qui l'a
gagné ; ou un objectif ou un bâtiment pris sans combat. Chaque moment est ensuite relu du point de vue
d'un joueur (toi, ou à défaut le jungler de l'équipe) face au jungler adverse : étais-tu là, mort, trop
loin ? où était l'autre jungler ? qu'est-ce que ça a coûté ou rapporté ensuite ?

Rien n'est inventé : chaque phrase sort d'une position sur la minimap, d'une heure de mort ou d'un
événement du jeu. Les poids ci-dessous ne servent qu'à classer les moments entre eux ; ils ne sont
jamais affichés comme de l'or.
"""
from __future__ import annotations

import bisect

from . import buildings as bld
from . import geo
from .geo import fmt_time
from .jungle import OBJECTIVE_NAMES, _pl, _where

R_FIGHT = 2800.0        # rayon d'un combat
GAP_FIGHT = 22.0        # deux morts à moins de 22 s (et proches) font partie du même combat
SPREAD = 5200.0
FOLLOW = 75.0           # ce que le vainqueur prend dans les 75 s est la suite du combat
NEAR_OBJECTIVE = 2500.0
NEAR_DEATH = 2200.0
SPEED = 400.0           # vitesse de déplacement typique avec des bottes
DETOUR = 1.25           # le trajet réel contourne les murs
ETA_CLOSE = 18.0
KEY = 0.9               # écart à partir duquel un moment est gagné ou perdu

W_KILL = 1.0
W_OBJECTIVE = {"Dragon": 1.3, "Baron": 3.0, "Herald": 1.0, "Horde": 0.4, "Atakhan": 2.0}
W_ELDER = 3.5
W_BUILDING = {("tower", "outer"): 1.2, ("tower", "inner"): 1.5, ("tower", "base"): 1.8,
              ("tower", "nexus"): 1.5, ("inhibitor", None): 2.2}
DRAGONS = {"Fire": "Dragon infernal", "Earth": "Dragon des montagnes", "Water": "Dragon de l'océan",
           "Air": "Dragon des nuages", "Hextech": "Dragon Hextech", "Chemtech": "Dragon techno-chimique",
           "Elder": "Dragon ancestral"}
TIER_FR = {"outer": "extérieure", "inner": "intérieure", "base": "d'inhibiteur", "nexus": "du nexus"}
PITS = {"Dragon": "dragon", "Baron": "baron", "Herald": "baron", "Horde": "baron"}
PHASES = [(0.0, 840.0, "Début de partie (jusqu'à 14:00)"), (840.0, 1500.0, "Milieu de partie (14:00 à 25:00)"),
          (1500.0, 1e9, "Fin de partie (après 25:00)")]


def other(team: str) -> str:
    return "red" if team == "blue" else "blue"


def _que(name: str) -> str:
    """« que Lee Sin », mais « qu'Evelynn »."""
    return ("qu'" if name[:1].lower() in "aeiouyhéèêâîôû" else "que ") + name


def _n(n: int, one: str, many: str) -> str:
    """« aucun allié », « 1 allié », « 3 alliés »."""
    return ("aucun " + one) if n == 0 else _pl(n, one, many)


def _join(words: list[str]) -> str:
    words = [w for w in words if w]
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " et " + words[-1]


def _secs(v: float) -> str:
    v = max(0, int(round(v)))
    if v < 90:
        return "%d s" % v
    return "%d min" % (v // 60) if v % 60 == 0 else "%d min %02d" % (v // 60, v % 60)


def objective_label(o: dict) -> str:
    if o["type"] == "Dragon":
        return DRAGONS.get(o.get("subtype") or "", "Dragon")
    return OBJECTIVE_NAMES.get(o["type"], o["type"])


def building_label(b: dict) -> str:
    if b["kind"] == "inhibitor":
        return "inhibiteur " + (b.get("lane") or "")
    tier = TIER_FR.get(b.get("tier") or "", "")
    lane = "" if b.get("tier") == "nexus" or not b.get("lane") else " " + b["lane"]
    return ("tourelle %s%s" % (tier, lane)).replace("  ", " ").strip()


def _weight_objective(o: dict) -> float:
    if o["type"] == "Dragon" and o.get("subtype") == "Elder":
        return W_ELDER
    return W_OBJECTIVE.get(o["type"], 1.0)


def _weight_building(b: dict) -> float:
    return W_BUILDING.get((b["kind"], b.get("tier") if b["kind"] == "tower" else None), 1.2)


# ---------------------------------------------------------------------------
# Accès aux données
# ---------------------------------------------------------------------------

class Ctx:
    def __init__(self, players: list[dict], tracks: dict, length: float, deaths: dict[str, list[dict]],
                 junglers: dict, facts: dict | None = None):
        self.players = [p for p in players if p["champion"] in tracks]
        self.team_of = {p["champion"]: p["team"] for p in self.players}
        self.label = {p["champion"]: p.get("champion_name") or p["champion"] for p in self.players}
        self.tracks = tracks
        self.length = float(length)
        self.deaths = deaths
        self.junglers = junglers
        self.facts = facts or {}
        self.samples = self.facts.get("samples")
        self.minutes = self.facts.get("minutes")
        #: durée sur laquelle portent les chiffres de fin : toute la partie, même si la capture s'est arrêtée avant
        self.whole = float(self.facts.get("whole") or length)

    # -- positions
    def raw(self, champ: str, k: int) -> tuple[float, float] | None:
        tr = self.tracks.get(champ)
        if not tr or k < 0 or k >= len(tr["x"]) or tr["x"][k] is None:
            return None
        return float(tr["x"][k]), float(tr["y"][k])

    def pos(self, champ: str, t: float, back: int = 6) -> tuple[float, float] | None:
        """Dernière position connue à l'instant t (en remontant de quelques secondes au besoin)."""
        tr = self.tracks.get(champ)
        if not tr or not tr["x"]:
            return None
        i = min(len(tr["x"]) - 1, max(0, int(round(t))))
        for k in range(i, max(-1, i - back - 1), -1):
            p = self.raw(champ, k)
            if p is not None:
                return p
        return None

    def around(self, point: tuple[float, float], t: float, radius: float, back: int = 5) -> dict[str, list[str]]:
        """Champions vus à moins de `radius` du point dans les `back` secondes avant t, par équipe."""
        out: dict[str, list[str]] = {"blue": [], "red": []}
        i = int(round(t))
        for champ, team in self.team_of.items():
            for k in range(i, i - back - 1, -1):
                p = self.raw(champ, k)
                if p is not None and geo.dist(p, point) <= radius:
                    out[team].append(champ)
                    break
        return out

    # -- niveaux, objets, or
    def _series(self, block: dict | None, key: str, champ: str, t: float, max_age: float):
        if not block or key not in block or champ not in block[key]:
            return None
        ts = block["t"]
        i = bisect.bisect_right(ts, t + 0.5) - 1
        if i < 0 or t - ts[i] > max_age:
            return None
        return block[key][champ][i]

    def level(self, champ: str, t: float) -> int | None:
        v = self._series(self.samples, "level", champ, t, 12)
        if v is None:
            v = self._series(self.minutes, "level", champ, t, 75)
        return int(v) if v else None

    def items_value(self, champ: str, t: float) -> int | None:
        v = self._series(self.samples, "items_value", champ, t, 12)
        return None if v is None else int(v)

    def team_gold_diff(self, team: str, t: float) -> float | None:
        """Or total de l'équipe moins celui de l'autre, à l'instant t (entre deux relevés : au prorata)."""
        m = self.minutes
        if not m or len(m["t"]) < 2:
            return None
        ts = m["t"]
        t = max(ts[0], min(ts[-1], t))
        j = min(len(ts) - 1, max(1, bisect.bisect_left(ts, t)))
        i = j - 1
        k = 0.0 if ts[j] == ts[i] else (t - ts[i]) / (ts[j] - ts[i])

        def diff(n: int) -> float:
            mine = sum(m["gold"][c][n] for c, tm in self.team_of.items() if tm == team)
            theirs = sum(m["gold"][c][n] for c, tm in self.team_of.items() if tm != team)
            return float(mine - theirs)
        return diff(i) + k * (diff(j) - diff(i))

    # -- morts
    def dead_until(self, champ: str, d: dict) -> float:
        if d.get("respawn"):
            return float(d["respawn"])
        return float(d["t"]) + geo.respawn_seconds(float(d["t"]), self.level(champ, float(d["t"])))

    def death_covering(self, champ: str, t: float) -> dict | None:
        """La mort qui tient encore ce champion hors de la carte à l'instant t."""
        for d in self.deaths.get(champ) or []:
            if d["t"] <= t < self.dead_until(champ, d):
                return d
        return None

    # -- ce que fait un champion
    def doing(self, champ: str, t: float) -> dict:
        d = self.death_covering(champ, t)
        if d is not None:
            return {"kind": "dead", "since": t - d["t"], "death": d}
        p = self.pos(champ, t, back=8)
        if p is None:
            return {"kind": "unknown"}
        if geo.in_base(p) == self.team_of[champ]:
            return {"kind": "base", "p": p}
        camp = geo.nearest_camp(p)[0]
        if camp is not None:
            return {"kind": "camp", "camp": camp, "p": p}
        return {"kind": "zone", "zone": geo.zone(p), "p": p}

    def side(self, champ: str, t0: float, t1: float) -> str | None:
        """Côté de la carte (top ou bot) où le champion a passé le plus clair de [t0, t1]."""
        top = bot = 0
        for k in range(max(0, int(t0)), max(0, int(t1)) + 1):
            p = self.raw(champ, k)
            if p is None or geo.in_base(p):
                continue
            if geo.side_of(p) == "top":
                top += 1
            else:
                bot += 1
        if top + bot < 8 or abs(top - bot) < 0.3 * (top + bot):
            return None
        return "top" if top > bot else "bot"


def place_text(point: tuple[float, float], team: str) -> str:
    """Un point de la carte décrit pour un joueur de cette équipe : le camp s'il est dessus, sinon la zone."""
    camp = geo.nearest_camp(point)[0]
    if camp is not None:
        return _camp_text(camp, team, you=True)
    return _where(geo.zone(point), team)


def _eta(distance: float) -> float:
    return distance * DETOUR / SPEED


def _camp_text(camp: dict, subject_team: str, you: bool) -> str:
    nom = camp["nom"]
    if camp.get("team"):
        mine = camp["team"] == subject_team
        whose = ("ta jungle" if mine else "la jungle adverse") if you else ("sa jungle" if mine else "ta jungle")
        return "sur le camp %s (%s)" % (nom, whose)
    if nom.lower().startswith("fosse"):
        return "à la " + nom[0].lower() + nom[1:]
    return "sur le " + nom


def _zone_them(zone: str, their_team: str) -> str:
    """Une zone, décrite à propos d'un adversaire (« sa jungle » est la sienne, « ta jungle » la tienne)."""
    mine = other(their_team)
    return {
        "jungle_%s_top" % their_team: "dans sa jungle, côté top",
        "jungle_%s_bot" % their_team: "dans sa jungle, côté bot",
        "jungle_%s_top" % mine: "dans ta jungle, côté top",
        "jungle_%s_bot" % mine: "dans ta jungle, côté bot",
        "base_%s" % their_team: "dans sa base", "base_%s" % mine: "dans ta base",
    }.get(zone) or _where(zone, mine)


def doing_text(ctx: Ctx, champ: str, d: dict, you: bool) -> str:
    """« sur le camp Loups (ta jungle) », « en base », « sur la top lane », « en attente de réapparition depuis 12 s »…"""
    team = ctx.team_of[champ]
    if d["kind"] == "dead":
        return "en attente de réapparition depuis %s" % _secs(d["since"])
    if d["kind"] == "unknown":
        return "à un endroit non repéré"
    if d["kind"] == "base":
        return "en base"
    if d["kind"] == "camp":
        return _camp_text(d["camp"], team, you)
    return _where(d["zone"], team) if you else _zone_them(d["zone"], team)


# ---------------------------------------------------------------------------
# Des faits aux moments
# ---------------------------------------------------------------------------

def _death_rows(ctx: Ctx) -> list[dict]:
    rows = []
    for champ, ds in ctx.deaths.items():
        if champ not in ctx.team_of:
            continue
        for d in ds:
            x, y = d.get("x"), d.get("y")
            rows.append({"t": float(d["t"]), "champion": champ, "team": ctx.team_of[champ],
                         "x": x, "y": y, "killer": d.get("killer") if d.get("killer") in ctx.team_of else None,
                         "assisters": [a for a in d.get("assisters") or [] if a in ctx.team_of],
                         "exact": bool(d.get("exact")), "until": ctx.dead_until(champ, d)})
    rows.sort(key=lambda r: r["t"])
    return rows


def _centre(rows: list[dict]) -> tuple[float, float] | None:
    pts = [(r["x"], r["y"]) for r in rows if r.get("x") is not None]
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def _group_fights(rows: list[dict]) -> list[dict]:
    fights: list[dict] = []
    for r in rows:
        best, best_d = None, 0.0
        for f in fights:
            if r["t"] - f["t1"] > GAP_FIGHT:
                continue
            if r["x"] is None or f["c"] is None:
                d = SPREAD * 0.6
            else:
                d = geo.dist((r["x"], r["y"]), f["c"])
                if d > SPREAD:
                    continue
            if best is None or d < best_d:
                best, best_d = f, d
        if best is None:
            fights.append({"deaths": [r], "t0": r["t"], "t1": r["t"], "c": _centre([r]),
                           "objectives": [], "buildings": []})
        else:
            best["deaths"].append(r)
            best["t1"] = r["t"]
            best["c"] = _centre(best["deaths"])
    return fights


def _objective_rows(ctx: Ctx) -> list[dict]:
    out = []
    for o in ctx.facts.get("objectives") or []:
        loc = (o["x"], o["y"]) if o.get("x") is not None else None
        if loc is None:
            pit = geo.camp_by_id(PITS.get(o["type"]) or "")
            loc = (float(pit["x"]), float(pit["y"])) if pit else None
        team = o.get("team")
        if team not in ("blue", "red") and loc is not None:
            near = ctx.around(loc, o["t"], NEAR_OBJECTIVE, back=6)
            if len(near["blue"]) != len(near["red"]):
                team = "blue" if len(near["blue"]) > len(near["red"]) else "red"
        if team not in ("blue", "red"):
            continue
        out.append({"t": float(o["t"]), "type": o["type"], "subtype": o.get("subtype"), "team": team,
                    "killer": o.get("killer"), "stolen": bool(o.get("stolen")), "loc": loc,
                    "label": objective_label(o), "w": _weight_objective(o)})
    return sorted(out, key=lambda o: o["t"])


def _building_rows(ctx: Ctx) -> list[dict]:
    out = []
    for b in ctx.facts.get("buildings") or []:
        if b.get("team") not in ("blue", "red") or b.get("kind") not in ("tower", "inhibitor"):
            continue
        loc = (b["x"], b["y"]) if b.get("x") is not None else bld.position(b["team"], b["kind"], b.get("lane"),
                                                                             b.get("tier"))
        out.append({"t": float(b["t"]), "lost": b["team"], "team": other(b["team"]), "kind": b["kind"],
                    "lane": b.get("lane"), "tier": b.get("tier"), "killer": b.get("killer"),
                    "approx": bool(b.get("approx")), "loc": loc, "label": building_label(b),
                    "w": _weight_building(b)})
    return sorted(out, key=lambda b: b["t"])


def _attach(item: dict, fights: list[dict]) -> dict | None:
    """Le combat dont cet objectif (ou ce bâtiment) est la suite, s'il y en a un."""
    best = None
    for f in fights:
        if not (f["t0"] - 20 <= item["t"] <= f["t1"] + FOLLOW):
            continue
        lost = sum(1 for d in f["deaths"] if d["team"] == item["team"])
        won = len(f["deaths"]) - lost
        near = item["loc"] is not None and f["c"] is not None and geo.dist(item["loc"], f["c"]) <= 4500
        if won > lost or (near and item["t"] <= f["t1"] + 30):
            if best is None or f["t1"] > best["t1"]:
                best = f
    return best


def build_moments(ctx: Ctx) -> list[dict]:
    fights = _group_fights(_death_rows(ctx))
    loose: list[tuple[str, dict]] = []
    for key, rows in (("objectives", _objective_rows(ctx)), ("buildings", _building_rows(ctx))):
        for item in rows:
            f = _attach(item, fights)
            if f is None:
                loose.append((key, item))
            else:
                item["after"] = item["t"] > f["t1"] + 1
                f[key].append(item)
    loose.sort(key=lambda kv: kv[1]["t"])
    groups: list[dict] = []
    for key, item in loose:
        g = groups[-1] if groups else None
        if g is not None and g["team"] == item["team"] and item["t"] - g["t1"] <= 30:
            g[key].append(item)
            g["t1"] = item["t"]
        else:
            groups.append({"deaths": [], "objectives": [], "buildings": [], "t0": item["t"], "t1": item["t"],
                           "c": item["loc"], "team": item["team"]})
            groups[-1][key].append(item)
    moments = []
    for f in fights + groups:
        end = max([f["t1"]] + [i["t"] for i in f["objectives"] + f["buildings"]])
        gain = {"blue": 0.0, "red": 0.0}
        kills = {"blue": 0, "red": 0}
        for d in f["deaths"]:
            kills[other(d["team"])] += 1
            gain[other(d["team"])] += W_KILL
        for item in f["objectives"] + f["buildings"]:
            gain[item["team"]] += item["w"]
        kind = "fight" if f["deaths"] else ("objective" if f["objectives"] else "building")
        c = f["c"]
        first = next(((d["x"], d["y"]) for d in f["deaths"] if d["x"] is not None), c)
        moments.append({"kind": kind, "t0": f["t0"], "t1": f["t1"], "t_end": end,
                        "x": None if c is None else round(c[0]), "y": None if c is None else round(c[1]),
                        "zone": geo.zone(first) if first is not None else None,
                        "deaths": f["deaths"], "objectives": f["objectives"], "buildings": f["buildings"],
                        "gain": gain, "kills": kills,
                        "exact": all(d["exact"] for d in f["deaths"]) if f["deaths"] else True})
    moments.sort(key=lambda m: m["t0"])
    for i, m in enumerate(moments):
        m["id"] = i
        loc = (m["x"], m["y"]) if m["x"] is not None else None
        first = m["deaths"][0] if m["deaths"] else None
        anchor = (first["x"], first["y"]) if first and first["x"] is not None else loc
        m["anchor"] = anchor
        if anchor is not None:
            start = ctx.around(anchor, m["t0"] - 2, R_FIGHT, back=4)
            if first and first["champion"] not in start[first["team"]]:
                start[first["team"]].append(first["champion"])
            m["start"] = start
            present = {"blue": set(start["blue"]), "red": set(start["red"])}
            for k in range(int(m["t0"]) - 4, int(m["t1"]) + 3):
                for champ, team in ctx.team_of.items():
                    p = ctx.raw(champ, k)
                    if p is not None and geo.dist(p, anchor) <= R_FIGHT:
                        present[team].add(champ)
        else:
            m["start"] = None
            present = {"blue": set(), "red": set()}
        for d in m["deaths"]:
            present[d["team"]].add(d["champion"])
            for c in [d["killer"]] + d["assisters"]:
                if c:
                    present[ctx.team_of[c]].add(c)
        m["present"] = {team: sorted(v) for team, v in present.items()}
    return moments


# ---------------------------------------------------------------------------
# Lecture d'un moment du point de vue d'une équipe
# ---------------------------------------------------------------------------

def _event_lines(ctx: Ctx, m: dict, team: str, hero: str | None) -> list[dict]:
    rows = []
    for d in m["deaths"]:
        who = ctx.label[d["champion"]] + (" (toi)" if d["champion"] == hero else "")
        if not d["exact"]:
            text = "%s : mort probable" % who
        else:
            text = "%s meurt" % who
            if d["killer"]:
                text += " — par " + ctx.label[d["killer"]] + (" (toi)" if d["killer"] == hero else "")
                if d["assisters"]:
                    text += ", avec " + _join([ctx.label[a] + (" (toi)" if a == hero else "") for a in d["assisters"]])
        rows.append({"t": d["t"], "text": text, "side": "against" if d["team"] == team else "for"})
    for o in m["objectives"]:
        mine = o["team"] == team
        text = "%s pour %s" % (o["label"], "ton équipe" if mine else "l'équipe adverse")
        if o["stolen"]:
            text += " (volé)"
        rows.append({"t": o["t"], "text": text, "side": "for" if mine else "against"})
    for b in m["buildings"]:
        mine = b["team"] == team
        masc = b["kind"] == "inhibitor"
        label = b["label"][0].upper() + b["label"][1:]
        if mine:
            text = "%s adverse %s" % (label, "détruit" if masc else "détruite")
        else:
            text = "%s %s" % (label, "perdu" if masc else "perdue")
        if b["approx"]:
            text += " (heure approximative, lue sur la minimap)"
        rows.append({"t": b["t"], "text": text, "side": "for" if mine else "against"})
    rows.sort(key=lambda r: r["t"])
    return rows


def _once(labels: list[str]) -> list[str]:
    """Chaque prise une fois : trois « Larves du Néant » d'affilée deviennent « 3 larves du Néant »."""
    out = []
    for label in dict.fromkeys(labels):
        n = labels.count(label)
        words = label[:1].lower() + label[1:]
        out.append(label if n == 1 else "%d %s" % (n, words if words.startswith("larves") else words.replace("tourelle", "tourelles", 1)))
    return out


def _title(ctx: Ctx, m: dict, team: str) -> str:
    kf, ka = m["kills"][team], m["kills"][other(team)]
    extra_for = _once([i["label"] for i in m["objectives"] + m["buildings"] if i["team"] == team])
    extra_against = _once([i["label"] for i in m["objectives"] + m["buildings"] if i["team"] != team])
    if m["kind"] != "fight":
        if extra_for:
            head = _join(extra_for) + " pour ton équipe"
        else:
            head = _join(extra_against) + " pour l'équipe adverse"
        return head[0].upper() + head[1:]
    place = _where(m["zone"], team) if m["zone"] else ""
    probable = "" if m["exact"] else (" probable" if ka < 2 else " probables")
    if kf and ka:
        head = "Combat %s : %d pour ton équipe, %d pour eux" % (place, kf, ka)
    elif ka:
        head = "%s%s dans ton équipe %s" % (_pl(ka, "mort", "morts"), probable, place)
    else:
        probable = "" if m["exact"] else (" probable" if kf < 2 else " probables")
        head = "%s%s pour ton équipe %s" % (_pl(kf, "élimination", "éliminations"), probable, place)
    head = " ".join(head.split())
    if extra_against:
        head += ", puis %s pour eux" % _join(extra_against)
    if extra_for:
        head += ", puis %s pour ton équipe" % _join(extra_for)
    return head


def _contrib(m: dict, champ: str) -> tuple[int, int]:
    kills = sum(1 for d in m["deaths"] if d["killer"] == champ)
    assists = sum(1 for d in m["deaths"] if champ in d["assisters"])
    return kills, assists


def _arrival(ctx: Ctx, champ: str, anchor: tuple[float, float], t0: float) -> float | None:
    """Combien de secondes avant t0 le champion est entré dans la zone (None s'il y était déjà 40 s avant)."""
    k = int(round(t0))
    entered = None
    for back in range(0, 41):
        p = ctx.raw(champ, k - back)
        if p is None:
            continue
        if geo.dist(p, anchor) <= R_FIGHT:
            entered = back
        else:
            break
    else:
        return None
    return float(entered) if entered is not None else None


def _rival_line(ctx: Ctx, m: dict, team: str, rival: str | None) -> tuple[str | None, dict]:
    """Ce que faisait le jungler adverse, et quelques faits réutilisés pour les pistes."""
    info = {"present": False, "dead": False, "eta": None}
    if not rival:
        return None, info
    name = ctx.label[rival]
    kills, assists = _contrib(m, rival)
    died = any(d["champion"] == rival for d in m["deaths"])
    doing = ctx.doing(rival, m["t0"] - 1)
    if died or kills or assists or rival in m["present"][other(team)]:
        info["present"] = True
        text = "%s (jungler adverse) est %s" % (name, "dans le coup" if (kills or assists or died) else "sur place aussi")
        parts = []
        if kills:
            parts.append(_pl(kills, "élimination", "éliminations"))
        if assists:
            parts.append(_pl(assists, "assistance", "assistances"))
        if parts:
            text += " : " + _join(parts)
        if died:
            text += ", mais y laisse la vie" if (kills or assists) else " et y meurt"
        text += "."
        if m["anchor"] is not None and not died:
            arr = _arrival(ctx, rival, m["anchor"], m["t0"])
            if arr is not None and 0 < arr <= 30:
                before = ctx.doing(rival, m["t0"] - arr - 8)
                if before["kind"] not in ("dead", "unknown"):
                    text += " Arrivée dans la zone %s avant, en venant %s." % (
                        _secs(arr), _coming_from(ctx, rival, before, you=False))
        return text, info
    if doing["kind"] == "dead":
        info["dead"] = True
        return "%s (jungler adverse) attend de réapparaître depuis %s." % (name, _secs(doing["since"])), info
    if doing["kind"] == "unknown" or m["anchor"] is None:
        return "%s (jungler adverse) n'est pas repéré à ce moment-là." % name, info
    eta = _eta(geo.dist(doing["p"], m["anchor"]))
    info["eta"] = eta
    return "%s (jungler adverse) n'y est pas : son icône est %s, à environ %s de trajet." % (
        name, doing_text(ctx, rival, doing, you=False), _secs(eta)), info


def _coming_from(ctx: Ctx, champ: str, d: dict, you: bool) -> str:
    """« de la rivière haute », « de sa jungle, côté bot », « du camp Loups (ta jungle) »… après « en venant »."""
    text = doing_text(ctx, champ, d, you=you)
    if text == "en base":
        return "de ta base" if you else "de sa base"
    for prefix, repl in (("dans la ", "de la "), ("dans sa ", "de sa "), ("dans ta ", "de ta "), ("sur la ", "de la "),
                         ("sur le ", "du "), ("à la ", "de la ")):
        if text.startswith(prefix):
            return repl + text[len(prefix):]
    return "d'ailleurs"


def _numbers(m: dict, team: str) -> tuple[int, int] | None:
    if not m.get("start"):
        return None
    return len(m["start"][team]), len(m["start"][other(team)])


def _level_line(ctx: Ctx, hero: str, foe: str | None, t: float) -> str | None:
    if not foe:
        return None
    lh, lf = ctx.level(hero, t), ctx.level(foe, t)
    if lh is None or lf is None:
        return None
    text = "Niveau %d pour toi, %d pour %s" % (lh, lf, ctx.label[foe])
    vh, vf = ctx.items_value(hero, t), ctx.items_value(foe, t)
    if vh is not None and vf is not None:
        text += " ; %s po d'objets contre %s" % (_po(vh), _po(vf))
    return text + "."


def _po(v: float) -> str:
    """Un montant d'or lisible : 950, 1 650, −2 100."""
    n = int(round(abs(v)))
    text = "%d" % n if n < 1000 else "%d\u202f%03d" % (n // 1000, n % 1000)
    return ("−" + text) if v < 0 and n else text


def _signed(v: float) -> str:
    v = int(round(v))
    return ("+" if v >= 0 else "−") + _po(abs(v))


def view(ctx: Ctx, m: dict, team: str, hero: str | None, rival: str | None, where_death: dict) -> dict:
    """Le moment relu pour une équipe. `where_death` : pour chaque mort du joueur suivi, le moment qui la contient."""
    foe = other(team)
    swing = m["gain"][team] - m["gain"][foe]
    verdict = "good" if swing >= KEY else ("bad" if swing <= -KEY else "even")
    out: dict = {"verdict": verdict, "swing": round(swing, 2), "title": _title(ctx, m, team),
                 "events": _event_lines(ctx, m, team, hero), "facts": [], "you": None, "rival": None,
                 "question": None, "answer": None, "agency": None, "pistes": [], "case": None, "ref": None}
    nums = _numbers(m, team)
    if nums and m["kind"] == "fight":
        out["facts"].append("Juste avant : %s et %s repérés dans la zone." % (
            _n(nums[0], "allié", "alliés"), _n(nums[1], "adversaire", "adversaires")))
    before = ctx.team_gold_diff(team, m["t0"] - 5)
    after = ctx.team_gold_diff(team, min(ctx.length, m["t_end"] + 60))
    if before is not None and after is not None and m["t_end"] + 30 <= ctx.length:
        out["gold"] = [round(before), round(after)]
        out["facts"].append("Écart d'or de ton équipe (relevés du client, à la minute) : %s po avant, %s po une "
                            "minute après." % (_signed(before), _signed(after)))
    rival_text, rinfo = _rival_line(ctx, m, team, rival)
    out["rival"] = rival_text
    if not hero:
        return out
    anchor = m["anchor"]
    mine = [d for d in m["deaths"] if d["champion"] == hero]
    kills, assists = _contrib(m, hero)
    earlier = None
    if not mine:
        earlier = ctx.death_covering(hero, m["t0"] - 0.5)
    doing = ctx.doing(hero, m["t0"] - 1)
    if doing["kind"] == "dead" and earlier is None:       # il réapparaît dans la seconde qui précède : il est à la fontaine
        doing = {"kind": "base", "p": geo.FOUNTAIN[team]}
    gains_against = [i["label"] for i in m["objectives"] + m["buildings"] if i["team"] == foe]
    gains_for = [i["label"] for i in m["objectives"] + m["buildings"] if i["team"] == team]

    # --- où était le joueur
    if mine:
        d = mine[0]
        order = [x["champion"] for x in m["deaths"] if x["team"] == team]
        first_overall = m["deaths"][0]["champion"] == hero
        where = place_text((d["x"], d["y"]), team) if d["x"] is not None else ""
        if d["exact"]:
            text = ("Tu meurs à %s %s" % (fmt_time(d["t"]), where)).strip()
        else:                       # mort déduite de la minimap : ni l'heure ni l'endroit ne sont sûrs
            text = "D'après la minimap, tu meurs vers %s" % fmt_time(d["t"])
            if where:
                text += " ; ton icône est vue pour la dernière fois %s" % where
        if d["killer"]:
            text += ", par " + ctx.label[d["killer"]]
            if d["assisters"]:
                text += " avec " + _join([ctx.label[a] for a in d["assisters"]])
        text += "."
        if first_overall and len(m["deaths"]) > 1:
            text += " Tu tombes en premier."
        elif order and order[0] != hero:
            text += " Tu tombes après %s." % _join([ctx.label[c] for c in order[:order.index(hero)]])
        near = ctx.around((d["x"], d["y"]), d["t"], NEAR_DEATH, back=5) if d["x"] is not None else None
        allies = enemies = None
        if near is not None:
            allies = len([c for c in near[team] if c != hero])
            enemies = len(set(near[foe]) | {c for c in [d["killer"]] + d["assisters"] if c})
            text += " Dans les 5 s qui précèdent : %s et %s repérés autour de toi." % (
                _n(allies, "allié", "alliés"), _n(enemies, "adversaire", "adversaires"))
        out["you"] = text
        out["case"] = "died_first" if first_overall else "died"
        late = None
        if anchor is not None and not first_overall:
            p4 = ctx.pos(hero, m["t0"] - 4, back=4)
            if p4 is not None and geo.dist(p4, anchor) > R_FIGHT:
                late = True
        level_line = _level_line(ctx, hero, d["killer"], d["t"])
        if level_line:
            out["facts"].append(level_line)
        if verdict == "bad":
            out["question"] = "Est-ce que tu pouvais y faire quelque chose ?"
            zone = geo.zone((d["x"], d["y"])) if d["x"] is not None else ""
            away = zone.startswith("jungle_%s" % foe) or zone.startswith("base_%s" % foe)
            if late:
                out["agency"], out["case"] = "toi", "died_late"
                out["answer"] = ("Oui. Tu n'étais pas dans la zone au début : tu arrives une fois le combat lancé, "
                                 "et tu y restes.")
                out["pistes"].append("Quand un allié est déjà tombé, arriver sans renfort revient à se battre en "
                                     "infériorité : à revoir sur le replay, ce que tu voyais du combat au moment "
                                     "de t'engager.")
            elif enemies is not None and enemies >= allies + 2:
                out["agency"] = "toi"
                out["answer"] = "Oui. Tu te bats à %d contre %d%s." % (
                    allies + 1, enemies, " en territoire adverse" if away else "")
                if away:
                    out["pistes"].append("Entrer %s sans allié à portée : à revoir sur le replay, ce que tu savais "
                                         "de la position des adversaires avant d'y aller." %
                                         _where(zone, team).replace(", côté", " côté"))
                else:
                    out["pistes"].append("Le surnombre adverse était en place avant ta mort : la sortie se jouait "
                                         "quelques secondes plus tôt.")
            elif enemies is not None:
                out["agency"] = "partie"
                out["answer"] = ("En partie. Sur le papier c'était jouable (%d contre %d) : la différence se fait "
                                 "sur les niveaux, les objets, la vie et les sorts disponibles." % (allies + 1, enemies))
            else:
                out["agency"] = "inconnu"
                out["answer"] = "Impossible à dire : ta position n'est pas connue au moment de ta mort."
            if d["killer"]:
                lh, lk = ctx.level(hero, d["t"]), ctx.level(d["killer"], d["t"])
                vh, vk = ctx.items_value(hero, d["t"]), ctx.items_value(d["killer"], d["t"])
                behind = []
                if lh is not None and lk is not None and lk > lh:
                    behind.append("%s de retard (%d contre %d)" % (_pl(lk - lh, "niveau", "niveaux"), lh, lk))
                if vh is not None and vk is not None and vk - vh >= 600:
                    behind.append("%s po d'objets en moins" % _po(vk - vh))
                if behind:
                    out["pistes"].append("Tu prends ce combat face à %s avec %s." % (
                        ctx.label[d["killer"]], _join(behind)))
            if rival and rinfo["present"] and d["x"] is not None:
                rp = ctx.pos(rival, d["t"] - 10, back=6)
                if rp is not None:
                    gap = geo.dist(rp, (d["x"], d["y"]))
                    where = doing_text(ctx, rival, ctx.doing(rival, d["t"] - 10), you=False)
                    if gap <= 1000:
                        text = "10 s avant ta mort, %s était déjà sur place, %s" % (ctx.label[rival], where)
                    else:
                        text = "10 s avant ta mort, %s était %s, à environ %s de trajet de l'endroit où tu tombes" % (
                            ctx.label[rival], where, _secs(_eta(gap)))
                    out["pistes"].append(text + ". C'est ce que montre le replay ; en partie, tu n'avais pas "
                                         "forcément cette information.")
            if gains_against:
                out["pistes"].append("Ce que ça coûte ensuite : %s, pendant que ton équipe est en "
                                     "infériorité." % _join(gains_against))
        elif verdict == "good":
            out["question"] = "Qu'est-ce qui a marché ?"
            out["answer"] = "Tu y laisses la vie, mais l'échange est gagnant pour ton équipe (%d pour %d)." % (
                m["kills"][team], m["kills"][foe])
    elif earlier is not None:
        out["case"] = "dead_before"
        ref = where_death.get((hero, earlier["t"]))
        out["ref"] = ref
        out["you"] = "Tu attends de réapparaître depuis %s (mort de %s) quand ça démarre." % (
            _secs(m["t0"] - earlier["t"]), fmt_time(earlier["t"]))
        if verdict == "bad":
            out["question"] = "Est-ce que tu pouvais y faire quelque chose ?"
            out["agency"] = "avant"
            out["answer"] = ("Pas à ce moment-là. Ton équipe joue avec un joueur de moins : ce moment est la suite "
                             "de ta mort de %s." % fmt_time(earlier["t"]))
        elif verdict == "good":
            out["question"] = "Qu'est-ce qui a marché ?"
            out["answer"] = "Ton équipe gagne ce moment sans toi."
    elif doing["kind"] == "unknown" or anchor is None:
        out["case"] = "unknown"
        took = []
        if kills:
            took.append(_pl(kills, "élimination", "éliminations"))
        if assists:
            took.append(_pl(assists, "assistance", "assistances"))
        out["you"] = "Ta position n'est pas repérée à ce moment-là" + (
            ", mais tu y participes : %s." % _join(took) if took else ".")
        if verdict == "bad":
            out["question"] = "Est-ce que tu pouvais y faire quelque chose ?"
            out["agency"] = "inconnu"
            out["answer"] = "Impossible à dire avec ces données."
        elif verdict == "good":
            out["question"] = "Qu'est-ce qui a marché ?"
            out["answer"] = "Tu y participes." if took else (
                "Ton équipe gagne ce moment ; avec ces données, impossible de dire quelle part tu y prends.")
    else:
        dist = geo.dist(doing["p"], anchor)
        there = kills or assists or hero in m["present"][team] or dist <= (R_FIGHT if m["kind"] == "fight"
                                                                           else NEAR_OBJECTIVE)
        eta = _eta(dist)
        if there:
            out["case"] = "present"
            parts = []
            if kills:
                parts.append(_pl(kills, "élimination", "éliminations"))
            if assists:
                parts.append(_pl(assists, "assistance", "assistances"))
            text = "Tu y es" + (" : " + _join(parts) if parts else (", sans élimination ni assistance"
                                                                    if m["kind"] == "fight" and m["exact"] else ""))
            text += "."
            arr = _arrival(ctx, hero, anchor, m["t0"])
            if arr is not None and 0 < arr <= 30:
                prev = ctx.doing(hero, m["t0"] - arr - 8)
                if prev["kind"] not in ("dead", "unknown"):
                    text += " Tu entres dans la zone %s avant, en venant %s." % (
                        _secs(arr), _coming_from(ctx, hero, prev, you=True))
            out["you"] = text
            if verdict == "bad":
                out["question"] = "Est-ce que tu pouvais y faire quelque chose ?"
                out["agency"] = "partie"
                if m["kind"] == "fight":
                    if nums and nums[1] > nums[0]:
                        out["answer"] = ("En partie. Le combat démarre à %d contre %d : l'option était de ne pas "
                                         "le prendre, ou d'attendre du renfort." % (nums[0], nums[1]))
                    else:
                        out["answer"] = ("En partie. Tu es sur place et le combat se perd quand même" + (
                            " à %d contre %d au départ" % (nums[0], nums[1]) if nums else "") +
                            " : c'est l'exécution et l'état des champions qui décident.")
                    line = _level_line(ctx, hero, rival, m["t0"])
                    if line and rinfo["present"]:
                        out["facts"].append(line)
                else:
                    near = ctx.around(anchor, m["t0"], NEAR_OBJECTIVE, back=6)
                    out["answer"] = ("En partie. Tu es à côté quand ça tombe (%s et %s repérés autour) : ça se perd "
                                     "au contact, au Châtiment ou parce que la zone est tenue par l'adversaire." % (
                                         _n(len(near[team]), "allié", "alliés"),
                                         _n(len(near[foe]), "adversaire", "adversaires")))
            elif verdict == "good":
                out["question"] = "Qu'est-ce qui a marché ?"
                bits = []
                if nums and m["kind"] == "fight" and nums[0] > nums[1]:
                    bits.append("ton équipe est en surnombre au départ (%d contre %d)" % nums)
                if rival and rinfo["dead"]:
                    bits.append("%s attend de réapparaître à ce moment-là" % ctx.label[rival])
                elif rival and rinfo["eta"] is not None and rinfo["eta"] > ETA_CLOSE:
                    bits.append("%s est trop loin pour répondre (environ %s de trajet)" % (
                        ctx.label[rival], _secs(rinfo["eta"])))
                elif rival and rinfo["present"] and m["kind"] == "fight":
                    bits.append("le combat est gagné alors %s est là aussi" % _que(ctx.label[rival]))
                if gains_for:
                    bits.append("ton équipe enchaîne sur %s" % _join(gains_for))
                out["answer"] = ("Tu y participes" if (kills or assists) else "Tu es sur place") + (
                    " ; " + _join(bits) if bits else "") + "."
        else:
            far = eta > ETA_CLOSE
            out["case"] = "absent_far" if far else "absent_near"
            out["you"] = "Tu es %s, à environ %s de trajet." % (doing_text(ctx, hero, doing, you=True), _secs(eta))
            if verdict == "bad":
                out["question"] = "Est-ce que tu pouvais y faire quelque chose ?"
                dur = m["t1"] - m["t0"]
                if not far and (m["kind"] != "fight" or dur >= eta - 2):
                    out["agency"] = "partie"
                    out["answer"] = ("En partie. Tu étais assez près pour arriver pendant que ça se jouait "
                                     "(environ %s de trajet)." % _secs(eta))
                else:
                    out["agency"] = "peu"
                    out["answer"] = ("Très peu, une fois que c'est lancé : avec environ %s de trajet, tu arrives "
                                     "après." % _secs(eta))
                    side_h = ctx.side(hero, m["t0"] - 60, m["t0"])
                    side_r = ctx.side(rival, m["t0"] - 60, m["t0"]) if rival else None
                    if side_h and side_r and rinfo["present"]:
                        out["pistes"].append("Ce qui se joue avant : dans la minute qui précède, tu es côté %s et "
                                             "%s côté %s." % (side_h, ctx.label[rival], side_r))
                    elif side_h and rinfo["present"]:
                        out["pistes"].append("Ce qui se joue avant : dans la minute qui précède, tu es côté %s "
                                             "alors %s arrive sur ce combat." % (side_h, _que(ctx.label[rival])))
                if m["kind"] != "fight" and anchor is not None:
                    near = ctx.around(anchor, m["t0"], NEAR_OBJECTIVE, back=6)
                    out["facts"].append("Autour au moment où ça tombe : %s et %s repérés." % (
                        _n(len(near[team]), "allié", "alliés"), _n(len(near[foe]), "adversaire", "adversaires")))
            elif verdict == "good":
                out["question"] = "Qu'est-ce qui a marché ?"
                out["answer"] = "Ton équipe gagne ce moment sans toi."
    return out


# ---------------------------------------------------------------------------
# Le fil de la partie
# ---------------------------------------------------------------------------

def _trades(moments: list[dict], m: dict, team: str) -> list[str]:
    """Ce que l'équipe a pris ailleurs pendant ce moment."""
    out = []
    for o in moments:
        if o is m or o["t_end"] < m["t0"] - 20 or o["t0"] > m["t_end"] + 45:
            continue
        if o["kills"][team]:
            out.append(_pl(o["kills"][team], "élimination", "éliminations"))
        out += [i["label"] for i in o["objectives"] + o["buildings"] if i["team"] == team]
    return out


def _phases(ctx: Ctx, moments: list[dict], team: str) -> list[dict]:
    foe = other(team)
    out = []
    for a, b, label in PHASES:
        if a >= ctx.length - 30:
            continue
        end = min(b, ctx.length)
        row = {"label": label, "t0": a, "t1": end, "kills": [0, 0], "objectives": [[], []], "towers": [0, 0],
               "won": 0, "lost": 0, "gold": None}
        for m in moments:
            for d in m["deaths"]:
                if a <= d["t"] < b:
                    row["kills"][0 if d["team"] == foe else 1] += 1
            for o in m["objectives"]:
                if a <= o["t"] < b:
                    row["objectives"][0 if o["team"] == team else 1].append(o["label"])
            for x in m["buildings"]:
                if a <= x["t"] < b and x["kind"] == "tower":
                    row["towers"][0 if x["team"] == team else 1] += 1
            if a <= m["t0"] < b:
                v = m["views"][team]["verdict"]
                row["won"] += v == "good"
                row["lost"] += v == "bad"
        g = ctx.team_gold_diff(team, end)
        if g is not None:
            row["gold"] = round(g)
        out.append(row)
    return out


def _turn(ctx: Ctx, moments: list[dict], team: str) -> dict | None:
    """La fenêtre de 4 minutes où l'écart bouge le plus (or du client si on l'a, sinon poids des moments)."""
    foe = other(team)
    window, step = 240.0, 30.0
    best = None
    t = 0.0
    while t + 60 <= ctx.length:
        a, b = t, min(ctx.length, t + window)
        if ctx.minutes:
            v0, v1 = ctx.team_gold_diff(team, a), ctx.team_gold_diff(team, b)
            delta = None if v0 is None or v1 is None else v1 - v0
        else:
            v0 = v1 = None
            delta = sum(m["gain"][team] - m["gain"][foe] for m in moments if a <= m["t0"] < b)
        if delta is not None and (best is None or abs(delta) > abs(best["delta"])):
            best = {"t0": a, "t1": b, "delta": delta, "v0": v0, "v1": v1}
        t += step
    if best is None or abs(best["delta"]) < (700 if ctx.minutes else 1.5):
        return None
    inside = [m for m in moments if best["t0"] - 5 <= m["t0"] < best["t1"]
              and (m["gain"][team] - m["gain"][foe]) * best["delta"] > 0]
    inside.sort(key=lambda m: -abs(m["gain"][team] - m["gain"][foe]))
    good = best["delta"] > 0
    if ctx.minutes:
        text = "Le plus gros écart se %s entre %s et %s : l'or de ton équipe passe de %s à %s po par rapport à " \
               "l'adversaire." % ("creuse en ta faveur" if good else "creuse contre toi", fmt_time(best["t0"]),
                                  fmt_time(best["t1"]), _signed(best["v0"]), _signed(best["v1"]))
    else:
        text = "Le passage le plus %s : entre %s et %s." % ("favorable" if good else "coûteux",
                                                            fmt_time(best["t0"]), fmt_time(best["t1"]))
    return {"t0": best["t0"], "t1": best["t1"], "good": good, "text": text, "moments": [m["id"] for m in inside[:4]]}


CASE_TEXT = {
    "died_first": ("tu tombes en premier", "où tu tombes en premier"),
    "died": ("tu meurs", "où tu meurs"),
    "died_late": ("tu arrives après le début et tu meurs", "où tu arrives après le début et tu meurs"),
    "dead_before": ("tu attendais de réapparaître", "où tu attendais de réapparaître"),
    "absent_far": ("tu étais trop loin pour intervenir", "où tu étais trop loin pour intervenir"),
    "absent_near": ("tu étais à portée sans y être", "où tu étais à portée sans y être"),
    "present": ("tu étais sur place", "où tu étais sur place"),
    "unknown": ("ta position n'est pas connue", "où ta position n'est pas connue"),
}


def _summary(ctx: Ctx, moments: list[dict], team: str, hero: str | None, rival: str | None) -> dict:
    foe = other(team)
    views = [(m, m["views"][team]) for m in moments]
    bad = [(m, v) for m, v in views if v["verdict"] == "bad"]
    good = [(m, v) for m, v in views if v["verdict"] == "good"]
    win = None
    final = (ctx.facts or {}).get("final") or {}
    for p in ctx.players:
        if p["team"] != team:
            continue
        known = (final.get(p["champion"]) or {}).get("win")
        known = p.get("win") if known is None else known
        if known is not None:
            win = bool(known)
            break
    lines: list[dict] = []
    head = ("Victoire" if win else "Défaite") if win is not None else "Partie"
    head += " de %s." % fmt_time(ctx.length)
    if bad or good:
        head += " Sur %s, ton équipe en gagne %d et en perd %d." % (
            _pl(len(bad) + len(good), "moment qui compte", "moments qui comptent"), len(good), len(bad))
    else:
        head += " Aucun moment marquant n'a été repéré."
    cases: dict[str, list[float]] = {}
    for m, v in bad:
        if v["case"]:
            cases.setdefault(v["case"], []).append(m["t0"])
    if hero and bad:
        parts = []
        for case in ("died_first", "died", "died_late", "dead_before", "absent_far", "absent_near", "present",
                     "unknown"):
            if case in cases:
                parts.append("%d %s" % (len(cases[case]), CASE_TEXT[case][1]))
        if len(bad) == 1 and bad[0][1]["case"]:
            lines.append({"type": "bad", "t": None, "times": [bad[0][0]["t0"]],
                          "texte": "Dans le moment perdu, %s." % CASE_TEXT[bad[0][1]["case"]][0]})
        elif parts:
            lines.append({"type": "bad", "t": None,
                          "texte": "Dans les %d moments perdus : %s." % (len(bad), _join(parts)),
                          "times": sorted(t for ts in cases.values() for t in ts)})
    if hero and good:
        took = [m["t0"] for m, v in good if v["case"] == "present" or (v["case"] or "").startswith("died")]
        if len(good) == 1:
            text = "Dans le moment gagné, %s." % ("tu es dans le coup" if took else "ton équipe fait sans toi")
        else:
            text = "Dans les %d moments gagnés, tu es dans le coup %d fois." % (len(good), len(took))
        lines.append({"type": "good", "t": None, "texte": text, "times": sorted(took)})
    # Morts qui se paient en objectifs : ce que l'adversaire prend pendant que le joueur est mort.
    chains = []
    if hero:
        taken = [i for m in moments for i in m["objectives"] + m["buildings"] if i["team"] == foe]
        fountain = geo.FOUNTAIN[team]

        def back_in_time(i: dict, until: float) -> bool:
            """Réapparu à la fontaine à `until`, le joueur pouvait-il être sur place avant que ça tombe ?"""
            walk = min(45.0, _eta(geo.dist(fountain, i["loc"]))) if i.get("loc") else 15.0
            return i["t"] > until + walk

        for d in ctx.deaths.get(hero) or []:
            until = ctx.dead_until(hero, d)
            cost = [i for i in taken if d["t"] < i["t"] and not back_in_time(i, until)]
            if cost:
                chains.append({"t": d["t"], "until": until, "cost": [i["label"] for i in cost],
                               "times": [i["t"] for i in cost]})
        if chains:
            lines.append({"type": "chain", "t": chains[0]["t"],
                          "texte": "%s : %s." % (
                              _pl(len(chains), "mort se paie en objectif ou en tourelle",
                                  "morts se paient en objectifs ou en tourelles"),
                              " ; ".join("mort de %s → %s" % (fmt_time(c["t"]), _join(c["cost"])) for c in chains)),
                          "times": [c["t"] for c in chains]})
    if hero and rival:
        r_there = sum(1 for m, v in bad if m["kind"] == "fight"
                      and v["case"] in ("absent_far", "absent_near", "dead_before")
                      and rival in m["present"][foe])
        n_absent = sum(1 for m, v in bad if m["kind"] == "fight"
                       and v["case"] in ("absent_far", "absent_near", "dead_before"))
        if n_absent:
            lines.append({"type": "rival", "t": None,
                          "texte": "Sur %s sans toi, %s y était %d fois." % (
                              _pl(n_absent, "combat perdu", "combats perdus"), ctx.label[rival], r_there),
                          "times": []})
    ranked = sorted(moments, key=lambda m: m["views"][team]["swing"])
    worst = [m["id"] for m in ranked if m["views"][team]["verdict"] == "bad"][:3]
    best = [m["id"] for m in reversed(ranked) if m["views"][team]["verdict"] == "good"][:3]
    return {"win": win, "headline": head, "lines": lines, "phases": _phases(ctx, moments, team),
            "turn": _turn(ctx, moments, team), "worst": worst, "best": best, "chains": chains,
            "counts": {"good": len(good), "bad": len(bad), "even": len(moments) - len(good) - len(bad)},
            "hero": hero, "rival": rival}


# ---------------------------------------------------------------------------

def heroes_for(players: list[dict], tracks: dict, junglers: dict, me: dict | None = None) -> dict:
    """Le joueur suivi dans chaque équipe : « toi » si tu en fais partie, sinon son jungler."""
    known = {p["champion"] for p in players if p["champion"] in tracks}
    return {team: (me["champion"] if (me and me.get("team") == team and me["champion"] in known)
                   else junglers.get(team)) for team in ("blue", "red")}


def build(players: list[dict], tracks: dict, length: float, deaths: dict[str, list[dict]], junglers: dict,
          facts: dict | None = None, me: dict | None = None) -> dict:
    """Moments de la partie et lecture pour chaque équipe.

    Le joueur suivi dans une équipe est « toi » si tu en fais partie, sinon son jungler.
    """
    ctx = Ctx(players, tracks, length, deaths, junglers, facts)
    moments = build_moments(ctx)
    heroes = heroes_for(players, tracks, junglers, me)
    where_death = {}
    for m in moments:
        for d in m["deaths"]:
            where_death[(d["champion"], d["t"])] = m["id"]
    for m in moments:
        m["views"] = {}
        for team in ("blue", "red"):
            rival = junglers.get(other(team))
            v = view(ctx, m, team, heroes[team], rival, where_death)
            m["views"][team] = v
    for m in moments:
        for team in ("blue", "red"):
            v = m["views"][team]
            if v["verdict"] == "bad" and v["case"] in ("absent_far", "absent_near", "dead_before"):
                got = _trades(moments, m, team)
                if got:
                    v["pistes"].append("Pendant ce temps, ton équipe prend ailleurs : %s." % _join(got))
                elif v["case"] == "absent_far":
                    v["pistes"].append("Rien n'est pris en échange ailleurs sur la carte pendant ce temps.")
    summary = {team: _summary(ctx, moments, team, heroes[team], junglers.get(other(team)))
               for team in ("blue", "red")}
    out_moments = []
    for m in moments:
        out_moments.append({
            "id": m["id"], "kind": m["kind"], "t0": round(m["t0"], 1), "t1": round(m["t1"], 1),
            "t_end": round(m["t_end"], 1), "x": m["x"], "y": m["y"], "zone": m["zone"], "exact": m["exact"],
            "kills": m["kills"], "gain": {k: round(v, 2) for k, v in m["gain"].items()},
            "present": m["present"], "views": m["views"],
            "marks": [{"t": round(d["t"], 1), "x": d["x"], "y": d["y"], "kind": "death", "team": d["team"],
                       "champion": d["champion"]} for d in m["deaths"]]
            + [{"t": round(i["t"], 1), "x": i["loc"][0] if i["loc"] else None, "y": i["loc"][1] if i["loc"] else None,
                "kind": "objective" if "type" in i else "building", "team": i["team"], "label": i["label"]}
               for i in m["objectives"] + m["buildings"]],
        })
    return {"moments": out_moments, "summary": summary, "heroes": heroes}
