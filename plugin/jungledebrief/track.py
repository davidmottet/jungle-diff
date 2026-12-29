"""Suivi d'un champion sur toute la partie à partir des candidats de chaque image.

Pour chaque champion, on choisit la suite de positions la plus plausible
(algorithme de Viterbi) : on préfère les détections nettes, on pénalise les
déplacements impossibles, et le champion peut être « caché » (mort, hors
champ, icône recouverte).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from analyse import geo

V_MAX = 800.0          # vitesse maximale plausible, en unités de jeu par seconde
POS_NOISE = 220.0      # tolérance sur la position, en unités de jeu
HIDE_COST = 0.15       # coût pour passer de visible à caché, et inversement
JUMP_COST = 0.30       # coût maximal d'un saut (rappel, téléportation)


@dataclass
class Track:
    times: list[float]
    xs: list[float | None]
    ys: list[float | None]
    scores: list[float]

    def visible_ratio(self) -> float:
        if not self.xs:
            return 0.0
        return sum(1 for x in self.xs if x is not None) / len(self.xs)


def viterbi(times: list[float], cands: list[list[tuple[float, float, float]]], threshold: float) -> Track:
    """times : heure de jeu de chaque image ; cands : (x, y, score) en unités de jeu."""
    n = len(times)
    if n == 0:
        return Track([], [], [], [])
    # L'état 0 de chaque image est « caché » ; les suivants sont les candidats.
    prev_cost = [0.0] + [max(-1.0, c[2] - threshold) for c in cands[0]]
    back: list[list[int]] = [[-1] * len(prev_cost)]
    for i in range(1, n):
        dt = max(0.05, times[i] - times[i - 1])
        reach = V_MAX * dt + POS_NOISE
        cur = cands[i]
        prev = cands[i - 1]
        cost = [0.0] * (len(cur) + 1)
        bp = [0] * (len(cur) + 1)
        # vers « caché »
        best, arg = prev_cost[0], 0
        for j in range(len(prev)):
            v = prev_cost[j + 1] - HIDE_COST
            if v > best:
                best, arg = v, j + 1
        cost[0], bp[0] = best, arg
        # vers chaque candidat
        for k, (x, y, s) in enumerate(cur):
            emit = max(-1.0, s - threshold)
            best, arg = prev_cost[0] - HIDE_COST, 0
            for j, (px, py, _) in enumerate(prev):
                d = math.hypot(x - px, y - py)
                pen = 0.0 if d <= reach else min(JUMP_COST, 0.5 * (d - reach) / 1000.0)
                v = prev_cost[j + 1] - pen
                if v > best:
                    best, arg = v, j + 1
            cost[k + 1], bp[k + 1] = best + emit, arg
        prev_cost = cost
        back.append(bp)
    state = int(np.argmax(prev_cost))
    states = [0] * n
    for i in range(n - 1, -1, -1):
        states[i] = state
        state = back[i][state]
    xs: list[float | None] = []
    ys: list[float | None] = []
    scores: list[float] = []
    for i, st in enumerate(states):
        if st == 0:
            xs.append(None)
            ys.append(None)
            scores.append(0.0)
        else:
            x, y, s = cands[i][st - 1]
            xs.append(x)
            ys.append(y)
            scores.append(s)
    return Track(list(times), xs, ys, scores)


def fill_short_gaps(track: Track, max_gap: float = 3.5) -> Track:
    """Comble par interpolation les trous courts où le champion n'a presque pas bougé de trop."""
    xs, ys, ts = list(track.xs), list(track.ys), track.times
    n = len(ts)
    i = 0
    while i < n:
        if xs[i] is None:
            j = i
            while j < n and xs[j] is None:
                j += 1
            if i > 0 and j < n:
                gap = ts[j] - ts[i - 1]
                d = math.hypot(xs[j] - xs[i - 1], ys[j] - ys[i - 1])
                if gap <= max_gap and d <= V_MAX * gap + POS_NOISE:
                    for k in range(i, j):
                        f = (ts[k] - ts[i - 1]) / gap if gap > 0 else 0.0
                        xs[k] = xs[i - 1] + f * (xs[j] - xs[i - 1])
                        ys[k] = ys[i - 1] + f * (ys[j] - ys[i - 1])
            i = j
        else:
            i += 1
    return Track(ts, xs, ys, track.scores)


def resample(track: Track, step: float = 1.0, end: float | None = None) -> Track:
    """Rééchantillonne la trajectoire à pas régulier (une position par seconde de jeu)."""
    ts = track.times
    if not ts:
        return Track([], [], [], [])
    end = ts[-1] if end is None else end
    out_t, out_x, out_y, out_s = [], [], [], []
    j = 0
    t = 0.0
    n = len(ts)
    while t <= end + 1e-6:
        while j + 1 < n and ts[j + 1] <= t:
            j += 1
        x = y = None
        s = 0.0
        if ts[j] <= t and j + 1 < n:
            a, b = j, j + 1
            if track.xs[a] is not None and track.xs[b] is not None and ts[b] - ts[a] <= 4.0:
                f = (t - ts[a]) / (ts[b] - ts[a]) if ts[b] > ts[a] else 0.0
                x = track.xs[a] + f * (track.xs[b] - track.xs[a])
                y = track.ys[a] + f * (track.ys[b] - track.ys[a])
                s = min(track.scores[a], track.scores[b])
            elif track.xs[a] is not None and t - ts[a] <= 0.75:
                x, y, s = track.xs[a], track.ys[a], track.scores[a]
        elif abs(ts[j] - t) <= 0.75 and track.xs[j] is not None:
            x, y, s = track.xs[j], track.ys[j], track.scores[j]
        out_t.append(round(t, 3))
        out_x.append(x)
        out_y.append(y)
        out_s.append(s)
        t += step
    return Track(out_t, out_x, out_y, out_s)


def bridge_gaps(xs: list, ys: list, fountain: tuple[float, float], step: float = 1.0,
                max_gap: float = 60.0, max_dist: float = 2600.0) -> list[bool]:
    """Comble sur place les disparitions où le champion réapparaît tout près.

    C'est le cas d'une icône recouverte par une autre (combat, gank) : le champion
    n'a pas disparu, il est sous l'icône d'un autre. Une mort ne se comble pas :
    le champion réapparaît à sa fontaine, loin de là. Les listes xs et ys (une
    valeur par pas de temps) sont complétées sur place ; la liste renvoyée dit
    quelles positions sont déduites plutôt que vues.
    """
    n = len(xs)
    inferred = [False] * n
    i = 0
    while i < n:
        if xs[i] is not None:
            i += 1
            continue
        j = i
        while j < n and xs[j] is None:
            j += 1
        if i > 0 and j < n:
            a = (xs[i - 1], ys[i - 1])
            b = (xs[j], ys[j])
            gap = (j - i + 1) * step
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            home_a = math.hypot(a[0] - fountain[0], a[1] - fountain[1]) <= 1500
            home_b = math.hypot(b[0] - fountain[0], b[1] - fountain[1]) <= 1500
            respawn = home_b and not home_a
            if gap <= max_gap and d <= min(max_dist, 350.0 * gap + 600.0) and not respawn:
                for k in range(i, j):
                    f = (k - i + 1) / (j - i + 1)
                    xs[k] = a[0] + f * (b[0] - a[0])
                    ys[k] = a[1] + f * (b[1] - a[1])
                    inferred[k] = True
        i = j
    return inferred


ICON_UNITS = 1300.0     # diamètre d'une icône de champion, en unités de jeu (environ 8,5 % de la carte)


def follow_occluders(tracks: dict, fountains: dict, respawn_seconds, max_ride: int = 90) -> None:
    """Quand une icône disparaît sous celle d'un autre champion, on la fait suivre ce champion.

    `tracks` : {champion: {"x": [...], "y": [...], "inf": [...]}} à une valeur par seconde,
    modifié sur place. `fountains` : {champion: (x, y)}. `respawn_seconds(t)` : durée
    estimée d'une réapparition à l'instant t. Les positions ainsi déduites sont marquées
    dans "inf". Si le champion réapparaît ensuite à sa fontaine, c'est qu'il est mort
    entre-temps : on arrête de le faire suivre à l'heure estimée de sa mort.
    """
    names = list(tracks)
    if not names:
        return
    n = len(tracks[names[0]]["x"])
    seen_x = {name: list(tracks[name]["x"]) for name in names}
    seen_y = {name: list(tracks[name]["y"]) for name in names}

    def near_home(name, p) -> bool:
        f = fountains[name]
        return math.hypot(p[0] - f[0], p[1] - f[1]) <= 1500

    for name in names:
        xs, ys = tracks[name]["x"], tracks[name]["y"]
        inf = tracks[name].setdefault("inf", [0] * n)
        i = 0
        while i < n:
            if seen_x[name][i] is not None:
                i += 1
                continue
            j = i
            while j < n and seen_x[name][j] is None:
                j += 1
            if i == 0:
                i = j
                continue
            pos = (seen_x[name][i - 1], seen_y[name][i - 1])
            after = (seen_x[name][j], seen_y[name][j]) if j < n else None
            respawn = after is not None and near_home(name, after) and not near_home(name, pos)
            limit = min(j, i + max_ride)
            if respawn:
                limit = min(limit, max(i, j - int(round(respawn_seconds(float(j))))))
            ride: list[tuple[float, float]] = []
            current = None
            for k in range(i, limit):
                choice, best_d = None, ICON_UNITS * 1.1
                if current is not None and seen_x[current][k] is not None:
                    d = math.hypot(seen_x[current][k] - pos[0], seen_y[current][k] - pos[1])
                    if d <= ICON_UNITS * 1.1:
                        choice = current
                if choice is None:
                    for other in names:
                        if other == name or seen_x[other][k] is None:
                            continue
                        d = math.hypot(seen_x[other][k] - pos[0], seen_y[other][k] - pos[1])
                        if d < best_d:
                            choice, best_d = other, d
                if choice is None:
                    break
                current = choice
                pos = (seen_x[choice][k], seen_y[choice][k])
                ride.append(pos)
            if ride and after is not None and not respawn:
                # La suite doit rester compatible avec l'endroit où le champion réapparaît.
                keep = len(ride)
                while keep > 0:
                    left = j - (i + keep - 1)
                    p = ride[keep - 1]
                    if math.hypot(p[0] - after[0], p[1] - after[1]) <= 600.0 * left + ICON_UNITS:
                        break
                    keep -= 1
                ride = ride[:keep]
            for k, p in enumerate(ride):
                xs[i + k], ys[i + k] = p[0], p[1]
                inf[i + k] = 1
            i = j


def to_game(cand_x: float, cand_y: float) -> tuple[float, float]:
    """Position en fraction de la minimap (0..1) vers unités de jeu."""
    return geo.px_to_game(cand_x, cand_y, 1.0, 1.0)


def snap_to_deaths(tracks: dict, kills: list[dict], max_speed: float = 430.0) -> int:
    """Recale la fin d'un trajet déduit sur l'endroit où le jeu dit que le champion est mort.

    Quand une icône est cachée sous une autre, on la fait suivre le champion qui la recouvre ; elle peut
    pourtant être partie ailleurs sans qu'on le voie. Si le jeu annonce ensuite la mort de ce champion,
    on sait où il a fini : à l'endroit donné par l'événement, ou à défaut près de son tueur. On garde
    alors le trajet déduit aussi longtemps qu'il reste compatible avec cette arrivée, puis on rejoint ce
    point en ligne droite. Renvoie le nombre de morts recalées. Modifie `tracks` sur place.
    """
    fixed = 0
    for k in sorted(kills, key=lambda k: k["t"]):
        tr = tracks.get(k.get("victim"))
        if not tr:
            continue
        n = len(tr["x"])
        it = min(n - 1, max(0, int(k["t"])))
        inf = tr.setdefault("inf", [0] * n)
        last = next((j for j in range(it, max(-1, it - 20), -1) if tr["x"][j] is not None), None)
        if last is not None and not inf[last]:
            continue                               # vu directement juste avant sa mort : rien à corriger
        if k.get("x") is not None and k.get("y") is not None:
            target = (float(k["x"]), float(k["y"]))
        else:
            killer = tracks.get(k.get("killer"))
            target = None
            if killer:
                for j in (it, it - 1, it + 1, it - 2, it + 2):
                    if 0 <= j < n and killer["x"][j] is not None and not (killer.get("inf") or [0] * n)[j]:
                        target = (float(killer["x"][j]), float(killer["y"][j]))
                        break
        if target is None:
            continue
        # Début du passage déduit qui se termine à cette mort.
        start = it
        while start > 0 and (tr["x"][start - 1] is None or inf[start - 1]) and it - start < 120:
            start -= 1
        leave = None
        for j in range(it, start - 1, -1):
            if tr["x"][j] is None:
                continue
            if math.hypot(tr["x"][j] - target[0], tr["y"][j] - target[1]) <= max_speed * (it - j) + 300:
                leave = j
                break
        if leave is None:
            leave = start - 1 if start > 0 and tr["x"][start - 1] is not None else None
        if leave is None:
            tr["x"][it], tr["y"][it], inf[it] = int(round(target[0])), int(round(target[1])), 1
        else:
            x0, y0 = tr["x"][leave], tr["y"][leave]
            for j in range(leave + 1, it + 1):
                a = (j - leave) / max(1, it - leave)
                tr["x"][j] = int(round(x0 + a * (target[0] - x0)))
                tr["y"][j] = int(round(y0 + a * (target[1] - y0)))
                inf[j] = 1
        # Après la mort, plus de position tant que le champion n'a pas été revu pour de bon.
        j = it + 1
        while j < n and tr["x"][j] is not None and inf[j]:
            tr["x"][j] = tr["y"][j] = None
            inf[j] = 0
            j += 1
        fixed += 1
    return fixed

