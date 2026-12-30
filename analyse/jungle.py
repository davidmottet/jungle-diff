"""Analyse jungle à partir des trajectoires des 10 champions.

Tout est déduit des positions : un camp « fait » est un arrêt de plusieurs
secondes sur l'emplacement du camp, une mort « probable » est une disparition
suivie d'une réapparition à la fontaine. Ce sont des indices, pas des
certitudes, et l'interface les présente comme tels.
"""
from __future__ import annotations

import math

from . import geo
from .geo import fmt_time

EARLY_END = 14 * 60.0        # fin de la phase de lane
ZONE_IDS = ["base_blue", "base_red", "top", "mid", "bot", "river_top", "river_bot",
            "jungle_blue_top", "jungle_blue_bot", "jungle_red_top", "jungle_red_bot"]
CAMP_MIN_STAY = 4.0          # durée minimale pour compter un passage sur un camp
CAMP_CLEAR_STAY = 5.0        # durée à partir de laquelle on considère le camp fait
CAMP_REACH = 1150.0          # un camp se fait en reculant : jusqu'à cette distance de son centre, hors des lanes
CAMP_KEEP = 150.0            # entre deux camps, celui déjà commencé garde cette avance
CAMP_GAP = 4                 # secondes sans image ou en mouvement qui ne coupent pas un passage
CAMP_MARGIN = 15.0           # un camp est considéré revenu un peu avant l'heure : l'heure de sa prise est estimée
CLEAR_GAP = 40.0             # plus long que ça entre deux camps (de quoi traverser la carte) : l'enchaînement s'arrête
SLOW_HALF, SLOW_SPEED = 3, 170.0     # sur place : moins de 170 unités par seconde, mesurées sur 6 s
LANE_MIN_STAY = 4.0
NEAR = 1800.0                # « proche » d'un autre champion
GANK_MIN_STAY = 10.0         # au contact d'un adversaire pendant au moins 10 s sur la lane…
GANK_CLOSE = 1100.0          # …ou à portée de sort pendant au moins GANK_CLOSE_STAY secondes
GANK_CLOSE_STAY = 7.0
DEATH_MIN_HIDDEN = 6.0
RECALL_DEATH = 10.0          # une mort annoncée jusqu'à 10 s avant la disparition l'explique


def _pos(track: dict, i: int) -> tuple[float, float] | None:
    x = track["x"][i]
    if x is None:
        return None
    return float(x), float(track["y"][i])


def _n(track: dict) -> int:
    return len(track["x"])


def _runs(labels: list, max_gap: int = 3) -> list[tuple[object, int, int]]:
    """Regroupe des étiquettes identiques consécutives, en tolérant de courts trous."""
    runs: list[list] = []
    for i, lab in enumerate(labels):
        if lab is None:
            continue
        if runs and runs[-1][0] == lab and i - runs[-1][2] <= max_gap + 1:
            runs[-1][2] = i
        else:
            runs.append([lab, i, i])
    return [(r[0], r[1], r[2]) for r in runs]


def _nearby(tracks: dict, players: list[dict], i: int, p: tuple[float, float], radius: float,
            exclude: str) -> list[dict]:
    out = []
    for pl in players:
        if pl["champion"] == exclude:
            continue
        q = _pos(tracks[pl["champion"]], i) if i < _n(tracks[pl["champion"]]) else None
        if q is not None and geo.dist(p, q) <= radius:
            out.append(pl)
    return out


# ---------------------------------------------------------------------------

def _slow(track: dict) -> list[bool]:
    """Pour chaque seconde : le champion reste-t-il sur place ? Il peut tourner autour d'un camp, pas traverser la jungle."""
    n, out = _n(track), []
    for i in range(n):
        if _pos(track, i) is None:
            out.append(False)
            continue
        around = [q for q in (_pos(track, k) for k in range(max(0, i - SLOW_HALF), min(n, i + SLOW_HALF + 1))) if q]
        out.append(geo.dist(around[0], around[-1]) <= SLOW_SPEED * 2 * SLOW_HALF)
    return out


def _camp_at(p: tuple[float, float], i: int, down: dict[str, float], current: dict | None) -> dict | None:
    """Le camp que ce champion est en train de faire : le plus proche de ceux qui sont là.

    Un camp se fait souvent en reculant, à plus de 800 unités de son centre : on cherche donc plus large que son rayon,
    mais jamais depuis une lane. `down` : quand chaque camp déjà fait revient. Sans camp vivant, celui où l'on se tient.
    """
    best, best_d = None, float("inf")
    far = geo.lane_of(p) is None
    for c in geo.load_camps():
        d = geo.dist(p, (c["x"], c["y"]))
        if d > (CAMP_REACH if far and c["kind"] in ("camp", "buff") else c["r"]):
            continue
        if i < (c["spawn"] or 0) or i < down.get(c["id"], 0.0):
            continue
        d -= CAMP_KEEP if c is current else 0.0           # entre deux camps, celui déjà commencé
        if d < best_d:
            best, best_d = c, d
    return best or geo.nearest_camp(p)[0]


def camp_visits(track: dict, team: str) -> list[dict]:
    """Les arrêts d'un champion sur les camps, dans l'ordre."""
    slow, down, visits = _slow(track), {}, []
    run: list | None = None                               # [camp, première seconde, dernière]

    def close() -> None:
        camp, a, b = run
        a = max(a, camp["spawn"] or 0)                    # posté sur le camp avant qu'il apparaisse : ça ne compte pas
        dur = float(b - a + 1)
        epic = camp["kind"] not in ("camp", "buff")
        if dur < CAMP_MIN_STAY + (2 if epic else 0):
            return
        clear = (not epic and dur >= CAMP_CLEAR_STAY) or (camp["kind"] == "scuttle" and dur >= CAMP_CLEAR_STAY + 1)
        if clear and camp.get("respawn") and b >= down.get(camp["id"], 0.0):
            down[camp["id"]] = b + 1 + camp["respawn"] - CAMP_MARGIN
        owner = camp["team"]
        visits.append({
            "camp": camp["id"], "nom": camp["nom"], "kind": camp["kind"], "side": camp["side"],
            "camp_team": owner, "t_in": float(a), "t_out": float(b + 1), "dur": dur,
            "own": owner == team, "enemy": owner is not None and owner != team, "clear": clear, "empty": False,
        })

    for i in range(_n(track)):
        p = _pos(track, i)
        camp = _camp_at(p, i, down, run and run[0]) if p and slow[i] and not geo.in_base(p) else None
        if run and (i - run[2] > CAMP_GAP or (camp and camp is not run[0])):
            close()
            run = None
            camp = _camp_at(p, i, down, None) if camp else None       # le camp quitté vient peut-être de tomber
        if camp:
            if run:
                run[2] = i
            else:
                run = [camp, i, i]
    if run:
        close()
    return visits


def mark_suspects(all_visits: dict[str, list[dict]]) -> None:
    """Signale les camps « faits » alors qu'un jungler vient de les faire (donc sans doute vides)."""
    events = sorted(((v["t_out"], team, v) for team, vs in all_visits.items() for v in vs if v["clear"]),
                    key=lambda e: e[0])
    alive_from: dict[str, float] = {}
    for t_out, _team, v in events:
        camp = geo.camp_by_id(v["camp"])
        ready = alive_from.get(v["camp"], camp.get("spawn") or 0.0)
        if t_out < ready - CAMP_MARGIN:
            # le camp venait d'être fait : ce n'est qu'un passage sur un camp vide
            v["clear"], v["empty"] = False, True
        elif camp.get("respawn"):
            alive_from[v["camp"]] = t_out + camp["respawn"]


def first_clear(visits: list[dict], breaks: list[float]) -> dict | None:
    """La première série de camps enchaînés, jusqu'à une interruption (gank, mort, retour base)."""
    clears = [v for v in visits if v["clear"]]
    if not clears:
        return None
    seq = [clears[0]]
    for v in clears[1:]:
        prev = seq[-1]
        if v["t_in"] - prev["t_out"] > CLEAR_GAP:
            break
        if any(prev["t_out"] <= b <= v["t_in"] for b in breaks):
            break
        seq.append(v)
        if len(seq) >= 6:
            break
    own = [v for v in seq if v["own"]]
    return {
        "camps": [{"camp": v["camp"], "nom": v["nom"], "own": v["own"], "t_in": v["t_in"], "t_out": v["t_out"]}
                  for v in seq],
        "route": " → ".join(v["nom"] for v in seq),
        "count": len(seq),
        "full": len({v["camp"] for v in own}) >= 6,
        "t_start": seq[0]["t_in"],
        "t_end": seq[-1]["t_out"],
        "start_side": seq[0]["side"],
        "end_side": seq[-1]["side"],
    }


def probable_deaths(track: dict, team: str) -> tuple[list[dict], list[dict]]:
    """(morts probables, retours en base) déduits des disparitions et des sauts vers la fontaine."""
    fountain = geo.FOUNTAIN[team]
    n = _n(track)
    deaths, recalls = [], []
    i = 0
    last_visible = None
    while i < n:
        p = _pos(track, i)
        if p is None:
            j = i
            while j < n and _pos(track, j) is None:
                j += 1
            if last_visible is not None and j < n:
                before = _pos(track, last_visible)
                after = _pos(track, j)
                hidden = float(j - last_visible - 1)
                back_home = geo.dist(after, fountain) <= 1500
                was_away = geo.dist(before, fountain) > 3000
                if back_home and was_away:
                    if hidden >= DEATH_MIN_HIDDEN:
                        expected = geo.respawn_seconds(float(j))
                        approx = hidden > expected + 6
                        deaths.append({"t": float(j) - expected if approx else float(last_visible),
                                       "respawn": float(j), "approx": approx, "exact": False,
                                       "x": before[0], "y": before[1], "zone": geo.zone(before)})
                    else:
                        recalls.append({"t": float(j), "x": before[0], "y": before[1], "zone": geo.zone(before)})
            i = j
            continue
        if last_visible is not None and i - last_visible == 1:
            prev = _pos(track, last_visible)
            if geo.dist(prev, p) > 3000 and geo.dist(p, fountain) <= 1500 and geo.dist(prev, fountain) > 3000:
                recalls.append({"t": float(i), "x": prev[0], "y": prev[1], "zone": geo.zone(prev)})
        last_visible = i
        i += 1
    return deaths, recalls


def _last_position(track: dict, t: float, back: int = 20) -> tuple[float, float] | None:
    i = min(_n(track) - 1, int(t))
    for k in range(i, max(-1, i - back), -1):
        p = _pos(track, k)
        if p is not None:
            return p
    return None


def deaths_from_kills(kills: list[dict], tracks: dict, players: list[dict]) -> dict[str, list[dict]]:
    """Morts de chaque champion d'après les éliminations annoncées par le jeu."""
    out: dict[str, list[dict]] = {p["champion"]: [] for p in players}
    for k in sorted(kills, key=lambda k: k["t"]):
        victim = k.get("victim")
        if victim not in out or victim not in tracks:
            continue
        if k.get("x") is not None and k.get("y") is not None:
            p = (float(k["x"]), float(k["y"]))            # position donnée par le jeu
        else:
            p = _last_position(tracks[victim], k["t"])    # sinon : dernière position vue sur la minimap
        out[victim].append({
            "t": float(k["t"]), "x": p[0] if p else None, "y": p[1] if p else None,
            "zone": geo.zone(p) if p else None, "killer": k.get("killer"),
            "assisters": list(k.get("assisters") or []), "exact": True,
        })
    return out


def lane_presences(champion: str, team: str, tracks: dict, players: list[dict],
                   deaths: dict[str, list[dict]]) -> list[dict]:
    track = tracks[champion]
    labels = []
    for i in range(_n(track)):
        p = _pos(track, i)
        if p is None or geo.in_base(p) or geo.nearest_camp(p)[0] is not None:
            labels.append(None)           # sur un camp proche d'une lane, on fait le camp, pas la lane
        else:
            labels.append(geo.lane_of(p))
    out = []
    for lane, a, b in _runs(labels, max_gap=2):
        dur = float(b - a + 1)
        if dur < LANE_MIN_STAY or a < 75:
            continue
        enemies: dict[str, float] = {}
        allies: set[str] = set()
        for i in range(a, b + 1):
            p = _pos(track, i)
            if p is None:
                continue
            for pl in _nearby(tracks, players, i, p, NEAR, champion):
                if pl["team"] == team:
                    allies.add(pl["champion"])
                else:
                    d = geo.dist(p, _pos(tracks[pl["champion"]], i))
                    enemies[pl["champion"]] = min(d, enemies.get(pl["champion"], 1e9))
        kills, died, took_part = [], False, False
        for pl in players:
            for d in deaths.get(pl["champion"], []):
                if a - 2 <= d["t"] <= b + 8:
                    mid = _pos(track, min(b, max(a, int(d["t"]))))
                    close = (mid is not None and d.get("x") is not None
                             and geo.dist(mid, (d["x"], d["y"])) <= 2500)
                    involved = champion == d.get("killer") or champion in (d.get("assisters") or [])
                    if pl["champion"] == champion:
                        died = True
                    elif pl["team"] != team and (close or involved):
                        kills.append(pl["champion"])
                        took_part = took_part or involved
        closest = min(enemies.values()) if enemies else None
        engaged = bool(enemies) and (bool(kills) or died or dur >= GANK_MIN_STAY
                                     or (closest <= GANK_CLOSE and dur >= GANK_CLOSE_STAY))
        if dur < GANK_MIN_STAY and not engaged:
            continue                      # simple traversée de la lane
        out.append({
            "lane": lane, "t_in": float(a), "t_out": float(b + 1), "dur": dur,
            "early": a < EARLY_END,
            "gank": engaged, "closest": None if closest is None else round(closest),
            "enemies": sorted(enemies, key=enemies.get),
            "allies": sorted(allies),
            "kills": kills, "died": died, "took_part": took_part,
        })
    return out


def zone_time(track: dict, team: str, t0: float, t1: float) -> dict:
    enemy = "red" if team == "blue" else "blue"
    buckets = {"own_top": 0.0, "own_bot": 0.0, "enemy": 0.0, "river": 0.0, "lanes": 0.0, "base": 0.0}
    sides = {"top": 0.0, "bot": 0.0}
    seen = 0.0
    for i in range(int(t0), min(_n(track), int(t1))):
        p = _pos(track, i)
        if p is None:
            continue
        z = geo.zone(p)
        seen += 1
        if z.startswith("base_"):
            buckets["base"] += 1
            continue
        sides[geo.side_of(p)] += 1
        if z in ("top", "mid", "bot"):
            buckets["lanes"] += 1
        elif z.startswith("river"):
            buckets["river"] += 1
        elif z == f"jungle_{team}_top":
            buckets["own_top"] += 1
        elif z == f"jungle_{team}_bot":
            buckets["own_bot"] += 1
        elif z.startswith(f"jungle_{enemy}"):
            buckets["enemy"] += 1
    out_map = sides["top"] + sides["bot"]
    return {
        "seconds": buckets, "seen": seen,
        "share": {k: (v / seen if seen else 0.0) for k, v in buckets.items()},
        "side_share": {k: (v / out_map if out_map else 0.0) for k, v in sides.items()},
    }


def waits(track: dict, team: str, recalls: list[dict]) -> list[dict]:
    """Arrêts d'au moins 7 s hors des camps et de la base, pendant la phase de lane."""
    n = min(_n(track), int(EARLY_END))
    inferred = track.get("inf") or [0] * _n(track)
    still = []
    for i in range(1, n):
        p, q = _pos(track, i), _pos(track, i - 1)
        ok = (p is not None and q is not None and not inferred[i] and not inferred[i - 1]
              and geo.dist(p, q) < 60 and not geo.in_base(p)
              and geo.nearest_camp(p)[0] is None and geo.lane_of(p) is None and i >= 60)
        still.append("w" if ok else None)
    out = []
    for _lab, a, b in _runs(still, max_gap=1):
        dur = float(b - a + 1)
        if dur < 7:
            continue
        p = _pos(track, a + 1) or _pos(track, b)
        if p is None:
            continue
        recall = any(b <= r["t"] <= b + 12 for r in recalls)
        out.append({"t_in": float(a + 1), "t_out": float(b + 2), "dur": dur, "zone": geo.zone(p),
                    "x": p[0], "y": p[1], "recall": recall})
    return out


# ---------------------------------------------------------------------------

def find_junglers(players: list[dict], tracks: dict) -> dict[str, str | None]:
    """Le jungler de chaque équipe : d'après le rôle du fichier replay, sinon d'après le temps passé en jungle."""
    out: dict[str, str | None] = {}
    for team in ("blue", "red"):
        mine = [p for p in players if p["team"] == team]
        declared = [p for p in mine if (p.get("position") or "").upper() == "JUNGLE"]
        if len(declared) == 1:
            out[team] = declared[0]["champion"]
            continue
        best, best_v = None, -1.0
        for p in mine:
            tr = tracks.get(p["champion"])
            if not tr:
                continue
            v = 0.0
            for i in range(60, min(_n(tr), 300)):
                q = _pos(tr, i)
                if q is not None and geo.zone(q).startswith("jungle_"):
                    v += 1
            if v > best_v:
                best, best_v = p["champion"], v
        out[team] = best
    return out


def _where(zone: str | None, team: str) -> str:
    if not zone:
        return "à un endroit non repéré"
    enemy = "red" if team == "blue" else "blue"
    return {
        f"jungle_{team}_top": "dans ta jungle, côté top",
        f"jungle_{team}_bot": "dans ta jungle, côté bot",
        f"jungle_{enemy}_top": "dans la jungle adverse, côté top",
        f"jungle_{enemy}_bot": "dans la jungle adverse, côté bot",
        "river_top": "dans la rivière haute", "river_bot": "dans la rivière basse",
        "top": "sur la top lane", "mid": "sur la mid lane", "bot": "sur la bot lane",
        f"base_{team}": "dans ta base", f"base_{enemy}": "dans la base adverse",
    }.get(zone, zone)


def _pl(n: int, one: str, many: str) -> str:
    return f"{n} {one if n < 2 else many}"


def _side_at(track: dict, t: float) -> str | None:
    i = int(t)
    for k in range(0, 6):
        for j in (i - k, i + k):
            if 0 <= j < _n(track):
                p = _pos(track, j)
                if p is not None and not geo.in_base(p):
                    return geo.side_of(p)
    return None


OBJECTIVE_NAMES = {"Dragon": "Dragon", "Herald": "Héraut", "Baron": "Baron", "Horde": "Larves du Néant",
                   "Atakhan": "Atakhan"}


def findings(j: dict, e: dict | None, team: str, tracks: dict, length: float, exact: bool = False,
             objectives: list[dict] | None = None) -> list[dict]:
    """Les constats factuels, du point de vue d'un jungler (j) face à l'autre (e)."""
    out: list[dict] = []
    kill_word = "d'une élimination adverse" if exact else "d'une mort adverse probable"
    fc = j["first_clear"]
    if fc:
        txt = f"Premier clear : {fc['route']}, de {fmt_time(fc['t_start'])} à {fmt_time(fc['t_end'])}"
        txt += " (les 6 camps)" if fc["full"] else f" ({fc['count']} camps)"
        if e and e.get("first_clear"):
            efc = e["first_clear"]
            txt += f". En face : {efc['route']}, fini à {fmt_time(efc['t_end'])} ({efc['count']} camps)."
        else:
            txt += "."
        out.append({"type": "clear", "t": fc["t_start"], "texte": txt})
    early = j["zones_early"]
    if early["seen"] > 30:
        top = round(100 * early["side_share"]["top"])
        txt = f"Avant 14:00, tu as passé {top} % du temps côté top et {100 - top} % côté bot"
        if e and e["zones_early"]["seen"] > 30:
            etop = round(100 * e["zones_early"]["side_share"]["top"])
            txt += f" ; le jungler adverse {etop} % côté top et {100 - etop} % côté bot"
        out.append({"type": "sides", "t": None, "texte": txt + "."})
        enemy_share = round(100 * early["share"]["enemy"])
        if enemy_share >= 8:
            out.append({"type": "invade", "t": None,
                        "texte": f"{enemy_share} % de ton temps avant 14:00 s'est passé dans la jungle adverse."})
    ganks = [p for p in j["lanes"] if p["gank"] and p["early"]]
    if ganks:
        per = {lane: sum(1 for g in ganks if g["lane"] == lane) for lane in ("top", "mid", "bot")}
        with_kill = sum(1 for g in ganks if g["kills"])
        with_death = sum(1 for g in ganks if g["died"])
        txt = (f"{_pl(len(ganks), 'passage', 'passages')} en lane au contact d'un adversaire avant 14:00 : "
               f"{per['top']} top, {per['mid']} mid, {per['bot']} bot. ")
        txt += (f"{_pl(with_kill, 'suivi', 'suivis')} {kill_word}" if with_kill
                else f"Aucun n'est suivi {kill_word}")
        if with_death:
            txt += f", {with_death} où tu meurs" + ("" if exact else " probablement")
        out.append({"type": "ganks", "t": ganks[0]["t_in"], "texte": txt + "."})
    else:
        out.append({"type": "ganks", "t": None,
                    "texte": "Aucun passage en lane au contact d'un adversaire repéré avant 14:00."})
    deaths = j["deaths"]
    if deaths:
        early_d = [d for d in deaths if d["t"] < EARLY_END]
        places: dict[str, int] = {}
        for d in deaths:
            places[_where(d["zone"], team)] = places.get(_where(d["zone"], team), 0) + 1
        where = ", ".join(f"{n} {w}" for w, n in sorted(places.items(), key=lambda kv: -kv[1]))
        out.append({"type": "deaths", "t": deaths[0]["t"],
                    "texte": (_pl(len(deaths), "mort", "morts") + ("" if exact else
                                                                      (" probable" if len(deaths) < 2 else " probables"))
                              + f", dont {len(early_d)} avant 14:00 : {where}.")})
        for d in deaths:
            if d.get("enemies_near", 0) > d.get("allies_near", 0) + 1:
                out.append({"type": "death", "t": d["t"],
                            "texte": (f"{'Mort' if exact else 'Mort probable'} à {fmt_time(d['t'])} "
                                      f"{_where(d['zone'], team)} : "
                                      f"{_pl(d['enemies_near'], 'adversaire', 'adversaires')} à proximité dans les "
                                      f"5 s qui précèdent, contre {_pl(d['allies_near'], 'allié', 'alliés')}.")})
    stolen = [v for v in (e["visits"] if e else []) if v["enemy"] and v["clear"]]
    if stolen:
        names = ", ".join(f"{v['nom']} à {fmt_time(v['t_in'])}" for v in stolen[:6])
        out.append({"type": "counter", "t": stolen[0]["t_in"],
                    "texte": f"Le jungler adverse s'est arrêté {len(stolen)} fois sur tes camps : {names}."})
    mine_there = [v for v in j["visits"] if v["enemy"] and v["clear"]]
    if mine_there:
        names = ", ".join(f"{v['nom']} à {fmt_time(v['t_in'])}" for v in mine_there[:6])
        out.append({"type": "invade", "t": mine_there[0]["t_in"],
                    "texte": f"Tu t'es arrêté {len(mine_there)} fois sur des camps adverses : {names}."})
    if e:
        e_ganks = [p for p in e["lanes"] if p["gank"] and p["early"]]
        same = opposite = 0
        for g in e_ganks:
            mid_t = (g["t_in"] + g["t_out"]) / 2
            my_side = _side_at(tracks[j["champion"]], mid_t)
            if g["lane"] == "mid" or my_side is None:
                continue
            if my_side == g["lane"]:
                same += 1
            else:
                opposite += 1
        if same + opposite:
            out.append({"type": "mirror", "t": None,
                        "texte": (f"Sur {_pl(same + opposite, 'passage', 'passages')} du jungler adverse en top ou "
                                  f"bot lane avant 14:00, tu étais du même côté de la carte {same} fois et à "
                                  f"l'opposé {opposite} fois.")})
    for o in objectives or []:
        if o.get("team") and o["team"] != team and o.get("dist", {}).get(team) is not None \
                and o["dist"][team] > 4000:
            name = OBJECTIVE_NAMES.get(o["type"], o["type"])
            out.append({"type": "objective", "t": o["t"],
                        "texte": (f"{name} pris par l'équipe adverse à {fmt_time(o['t'])} : tu étais "
                                  f"{_where(o['zone'].get(team), team)}, loin de l'objectif.")})
    long_waits = [w for w in j["waits"] if not w["recall"] and w["dur"] >= 10]
    if long_waits:
        total = sum(w["dur"] for w in long_waits)
        out.append({"type": "waits", "t": long_waits[0]["t_in"],
                    "texte": (f"{_pl(len(long_waits), 'arrêt', 'arrêts')} de plus de 10 s hors camp avant 14:00, "
                              f"{int(total)} s au total (attente en buisson ou hésitation).")})
    return out


def analyse(players: list[dict], tracks: dict, length: float, kills: list[dict] | None = None,
            objectives: list[dict] | None = None) -> dict:
    """Analyse complète. `tracks` : {champion: {"x": [...], "y": [...]}} à une position par seconde.

    `kills` : éliminations annoncées par le jeu, si on les a ; sinon les morts sont
    déduites des disparitions sur la minimap.
    """
    players = [p for p in players if p["champion"] in tracks]
    junglers = find_junglers(players, tracks)
    team_of = {p["champion"]: p["team"] for p in players}
    exact = kills is not None
    all_deaths: dict[str, list[dict]] = {}
    all_recalls: dict[str, list[dict]] = {}
    for p in players:
        d, r = probable_deaths(tracks[p["champion"]], p["team"])
        all_deaths[p["champion"]] = d
        all_recalls[p["champion"]] = r
    if exact:
        guessed, all_deaths = all_deaths, deaths_from_kills(kills, tracks, players)
        for champion, rows in guessed.items():
            known = [d["t"] for d in all_deaths[champion]]
            # Le jeu n'annonce aucune mort : l'icône cachée puis revue à la fontaine était un retour en base.
            all_recalls[champion] += [{"t": d["respawn"], "x": d["x"], "y": d["y"], "zone": d["zone"]} for d in rows
                                      if not any(d["t"] - RECALL_DEATH <= t <= d["respawn"] for t in known)]
            all_recalls[champion].sort(key=lambda r: r["t"])
    pits = {"Dragon": "dragon", "Baron": "baron", "Herald": "baron", "Horde": "baron", "Atakhan": None}
    objective_rows = []
    for o in sorted(objectives or [], key=lambda o: o["t"]):
        pit = geo.camp_by_id(pits.get(o["type"]) or "")
        row = dict(o)
        row["dist"], row["zone"] = {}, {}
        for team, champ in junglers.items():
            pos = _last_position(tracks[champ], o["t"], back=8) if champ else None
            row["zone"][team] = geo.zone(pos) if pos else None
            row["dist"][team] = round(geo.dist(pos, (pit["x"], pit["y"]))) if (pos and pit) else None
        objective_rows.append(row)
    result: dict = {"junglers": junglers, "length": length, "teams": {}, "deaths": all_deaths,
                    "objectives": objective_rows, "exact_deaths": exact}
    visits_by_team: dict[str, list[dict]] = {}
    for team, champ in junglers.items():
        if champ:
            visits_by_team[team] = camp_visits(tracks[champ], team)
    mark_suspects(visits_by_team)
    for team, champ in junglers.items():
        if not champ:
            continue
        track = tracks[champ]
        deaths = all_deaths[champ]
        for d in deaths:
            i = max(0, int(d["t"]) - 5)
            near_e: set[str] = set()
            near_a: set[str] = set()
            for k in range(i, int(d["t"]) + 1):
                p = _pos(track, k)
                if p is None:
                    continue
                for pl in _nearby(tracks, players, k, p, 2200, champ):
                    (near_a if pl["team"] == team else near_e).add(pl["champion"])
            d["enemies_near"], d["allies_near"] = len(near_e), len(near_a)
            d["enemies"], d["allies"] = sorted(near_e), sorted(near_a)
        lanes = lane_presences(champ, team, tracks, players, all_deaths)
        breaks = [d["t"] for d in deaths] + [r["t"] for r in all_recalls[champ]] + \
                 [p["t_in"] for p in lanes if p["gank"]]
        visits = visits_by_team.get(team, [])
        result["teams"][team] = {
            "champion": champ,
            "visits": visits,
            "first_clear": first_clear(visits, breaks),
            "lanes": lanes,
            "deaths": deaths,
            "recalls": all_recalls[champ],
            "zones_8": zone_time(track, team, 0, min(length, 480.0)),
            "zones_early": zone_time(track, team, 0, min(length, EARLY_END)),
            "zones_all": zone_time(track, team, 0, length),
            "zone_seq": [ZONE_IDS.index(geo.zone(q)) if q is not None else -1
                         for q in (_pos(track, k) for k in range(_n(track)))],
            "waits": waits(track, team, all_recalls[champ]),
            "seen": sum(1 for k, x in enumerate(track["x"])
                        if x is not None and not (track.get("inf") or [0] * _n(track))[k]) / max(1, _n(track)),
        }
    for team in list(result["teams"]):
        other = "red" if team == "blue" else "blue"
        result["teams"][team]["findings"] = findings(result["teams"][team], result["teams"].get(other),
                                                     team, tracks, length, exact=exact,
                                                     objectives=objective_rows)
    result["team_of"] = team_of
    result["zone_ids"] = ZONE_IDS
    return result
