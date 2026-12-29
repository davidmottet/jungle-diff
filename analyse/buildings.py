"""Chute des tourelles et des inhibiteurs, repérée sur la minimap.

Chaque bâtiment est une icône à la couleur de son équipe, à un emplacement fixe. Tant qu'il est debout,
la petite fenêtre autour de cet emplacement contient une centaine de pixels de cette couleur (mesuré
sur une vraie capture) ; une fois détruit, plus rien, sauf le passage des sbires ou d'un champion.
Le plugin note donc, image par image, combien de pixels de la bonne couleur s'y trouvent. Ici, on ignore les
instants où un champion est assez près pour cacher ou imiter l'icône, et on cherche le moment à partir
duquel le bâtiment ne réapparaît plus.

Ce sont des heures approximatives (à quelques secondes près), données comme telles dans le débrief ;
quand le jeu annonce lui-même la chute des tourelles, c'est son heure qui est utilisée.
"""
from __future__ import annotations

import statistics
from array import array

from . import geo
from .structures import STRUCTURES

NEAR_CHAMPION = 1000.0   # un champion à moins de cette distance fausse le comptage
MIN_BASELINE = 30        # en dessous, l'icône n'est pas lisible dès le départ : on ne dit rien
PRESENT_SHARE = 0.45     # part du niveau de départ à partir de laquelle le bâtiment est « là »
SMOOTH = 8.0             # secondes de part et d'autre pour lisser
MIN_GONE = 15.0          # il faut l'avoir vu absent au moins ce temps-là
INHIB_MIN_GONE = 60.0

#: (type, lane, rang) de chaque bâtiment, dans l'ordre de structures.STRUCTURES
KINDS = [("tower", "top", "outer"), ("tower", "mid", "outer"), ("tower", "bot", "outer"),
         ("tower", "top", "inner"), ("tower", "mid", "inner"), ("tower", "bot", "inner"),
         ("tower", "top", "base"), ("tower", "mid", "base"), ("tower", "bot", "base"),
         ("tower", None, "nexus"), ("tower", None, "nexus"),
         ("inhibitor", "top", None), ("inhibitor", "mid", None), ("inhibitor", "bot", None),
         ("nexus", None, None)]


def position(team: str, kind: str, lane: str | None, tier: str | None) -> tuple[float, float] | None:
    """Emplacement d'un bâtiment sur la carte, en unités de jeu."""
    if team not in STRUCTURES:
        return None
    for k, spec in enumerate(KINDS):
        if spec == (kind, lane, tier):
            return tuple(float(v) for v in STRUCTURES[team][k])
    return None


def _single(v: float) -> float:
    """Arrondi en simple précision : les heures des images ont toujours été comparées ainsi."""
    return array("f", (v,))[0]


def _covered(tracks: dict, last: int) -> list[list[tuple[float, float]]]:
    """Seconde par seconde, où sont les champions (à une seconde près) : une icône proche fausse le comptage."""
    seen: list[list[tuple[float, float]]] = [[] for _ in range(last + 1)]
    for tr in tracks.values():
        for j, (x, y) in enumerate(zip(tr["x"][:last + 2], tr["y"])):
            if x is not None:
                for i in (j - 1, j, j + 1):
                    if 0 <= i <= last:
                        seen[i].append((x, y))
    return seen


def _near(points: list[tuple[float, float]], x: float, y: float) -> bool:
    return any(abs(px - x) <= NEAR_CHAMPION and abs(py - y) <= NEAR_CHAMPION and geo.dist((px, py), (x, y)) <= NEAR_CHAMPION
               for px, py in points)


def falls(times: list[float], columns: list[list[int]], tracks: dict) -> tuple[list[dict], dict]:
    """Bâtiments tombés pendant la capture. Renvoie (événements, détail par bâtiment pour le diagnostic).

    `columns` : pour chacun des 30 bâtiments, les pixels de la bonne couleur comptés sur chaque image."""
    events: list[dict] = []
    detail: dict = {}
    if len(times) < 30 or not columns:
        return events, detail
    ts = list(array("f", times))
    n, seconds = len(ts), [int(round(t)) for t in ts]
    covered = _covered(tracks, max(0, max(seconds)))
    # Bornes de la fenêtre de lissage autour de chaque instant, les mêmes pour tous les bâtiments.
    spans, lo, hi = [], 0, 0
    for t in ts:
        while ts[lo] < _single(t - SMOOTH):
            lo += 1
        while hi < n and ts[hi] <= _single(t + SMOOTH):
            hi += 1
        spans.append((lo, hi))
    col = 0
    for team in ("blue", "red"):
        for k, (x, y) in enumerate(STRUCTURES[team]):
            series = columns[col]
            col += 1
            kind, lane, tier = KINDS[k]
            key = "%s_%d" % (team, k)
            if kind == "nexus":
                continue
            known = [not (0 <= s and _near(covered[s], x, y)) for s in seconds]
            reliable = sum(known)
            if reliable < 20:
                detail[key] = {"status": "inconnu", "raison": "trop souvent caché par un champion"}
                continue
            first = [v for v, ok in zip(series, known) if ok][:max(10, int(reliable * 0.08))]
            baseline = float(statistics.median(first))
            if baseline < MIN_BASELINE:
                detail[key] = {"status": "inconnu", "raison": "pas lisible au début de la capture",
                               "depart": round(baseline)}
                continue
            floor = _single(PRESENT_SHARE * baseline)
            present = [v >= floor for v in series]
            # Lissage : à chaque instant, la majorité des relevés fiables des SMOOTH secondes autour.
            sure, there = [0], [0]                          # sommes courantes : relevés fiables, et fiables « debout »
            for ok, up in zip(known, present):
                sure.append(sure[-1] + ok)
                there.append(there[-1] + (ok and up))
            state, last = [], 1                             # 1 debout, 0 absent ; un instant inconnu garde l'état d'avant
            for lo, hi in spans:
                count = sure[hi] - sure[lo]
                if count >= 3:
                    last = 1 if 2 * (there[hi] - there[lo]) >= count else 0
                state.append(last)
            runs = []
            i = 0
            while i < n:
                if state[i] == 0:
                    j = i
                    while j + 1 < n and state[j + 1] == 0:
                        j += 1
                    runs.append((i, j))
                    i = j + 1
                else:
                    i += 1
            found = []
            for a, b in runs:
                to_end = b == n - 1
                gone = _single(ts[b] - ts[a])
                if kind == "tower" and not (to_end and gone >= MIN_GONE):
                    continue                # une tourelle ne revient pas : un trou qui se referme est un masquage
                if kind == "inhibitor" and gone < (MIN_GONE if to_end else INHIB_MIN_GONE):
                    continue
                # Heure : entre le dernier relevé fiable « debout » et le premier « absent ».
                before = next((i for i in range(a - 1, -1, -1) if known[i] and present[i]), None)
                after = next((i for i in range(max(0, a - int(SMOOTH)), b + 1) if known[i] and not present[i]
                              and (before is None or i > before)), None)
                t_fall = ts[a]
                if before is not None and after is not None:
                    t_fall = _single(ts[before] + ts[after]) / 2.0
                found.append(round(t_fall, 1))
                events.append({"t": round(t_fall, 1), "team": team, "kind": kind, "lane": lane, "tier": tier,
                               "killer": None, "assisters": [], "x": float(x), "y": float(y),
                               "source": "minimap", "approx": True})
            detail[key] = {"status": "tombé" if found else "debout", "depart": round(baseline),
                           "heures": found, "fiables": reliable}
            for e in events[len(events) - len(found):]:
                e["_k"] = k
    events = _plausible(events, detail)
    for e in events:
        del e["_k"]
    events.sort(key=lambda e: e["t"])
    return events, detail


#: ce qui doit être tombé avant (rangs dans KINDS) : la tourelle qui protège, ou un inhibiteur pour le nexus
_BEFORE = {3: [0], 4: [1], 5: [2], 6: [3], 7: [4], 8: [5], 11: [6], 12: [7], 13: [8], 9: [11, 12, 13],
           10: [11, 12, 13]}
ORDER_SLACK = 20.0       # les heures lues sur la minimap sont approximatives
BURST = (4, 4.0)         # 4 bâtiments en 4 secondes : la minimap était masquée, pas détruite


def _plausible(events: list[dict], detail: dict) -> list[dict]:
    """Écarte les chutes impossibles dans le jeu, signe d'une lecture fausse de la minimap.

    Une tourelle ne peut pas tomber avant celle qui la protège sur sa lane, un inhibiteur avant sa tourelle,
    une tourelle du nexus avant un inhibiteur ; et plusieurs bâtiments ne disparaissent pas à la même seconde.
    """
    def drop(e: dict, why: str) -> None:
        detail["%s_%d" % (e["team"], e["_k"])].update(status="écarté", raison=why)

    kept = sorted(events, key=lambda e: e["t"])
    count, window = BURST
    burst: set[int] = set()
    for i in range(len(kept)):
        j = i
        while j + 1 < len(kept) and kept[j + 1]["t"] - kept[i]["t"] <= window:
            j += 1
        if j - i + 1 >= count:
            burst.update(range(i, j + 1))
    for i in burst:
        drop(kept[i], "plusieurs bâtiments disparus au même instant")
    kept = [e for i, e in enumerate(kept) if i not in burst]

    changed = True
    while changed:                                  # une chute écartée peut en rendre une autre impossible
        changed = False
        fallen: dict[tuple[str, int], float] = {}
        for e in kept:                              # première chute de chaque bâtiment (un inhibiteur revient)
            key = (e["team"], e["_k"])
            fallen[key] = min(fallen.get(key, e["t"]), e["t"])
        for e in list(kept):
            need = _BEFORE.get(e["_k"])
            if not need:
                continue
            states = [(detail.get("%s_%d" % (e["team"], k)) or {}).get("status") for k in need]
            ok = [fallen.get((e["team"], k)) is not None and fallen[(e["team"], k)] <= e["t"] + ORDER_SLACK
                  for k in need]
            unknown = [st in (None, "inconnu") for st in states]
            if (len(need) == 1 and (ok[0] or unknown[0])) or (len(need) > 1 and (any(ok) or all(unknown))):
                continue
            drop(e, "le bâtiment qui le protège est encore debout")
            kept.remove(e)
            changed = True
    return kept
