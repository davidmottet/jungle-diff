"""Chute des tourelles et des inhibiteurs, repérée sur la minimap.

Chaque bâtiment est une icône à la couleur de son équipe, à un emplacement fixe. Tant qu'il est debout,
la petite fenêtre autour de cet emplacement contient une centaine de pixels de cette couleur (mesuré
sur une vraie capture) ; une fois détruit, plus rien, sauf le passage des sbires ou d'un champion.
On note donc, image par image, combien de pixels de la bonne couleur s'y trouvent, on ignore les
instants où un champion est assez près pour cacher ou imiter l'icône, et on cherche le moment à partir
duquel le bâtiment ne réapparaît plus.

Ce sont des heures approximatives (à quelques secondes près), données comme telles dans le débrief ;
quand le jeu annonce lui-même la chute des tourelles, c'est son heure qui est utilisée.
"""
from __future__ import annotations

from . import geo
from .structures import STRUCTURES, TEAM_HSV

# Le sol des bases est d'un bleu-vert pâle (saturation ≈ 100) : les icônes sont bien plus saturées (≥ 140).
STRUCT_HSV = {team: dict(spec, s_min=128) for team, spec in TEAM_HSV.items()}
HALF = 7                 # demi-fenêtre, en pixels de l'image de détection (384 de large)
NEAR_CHAMPION = 1000.0   # un champion à moins de cette distance fausse le comptage
MIN_BASELINE = 30        # en dessous, l'icône n'est pas lisible dès le départ : on ne dit rien
PRESENT_SHARE = 0.45     # part du niveau de départ à partir de laquelle le bâtiment est « là »
SMOOTH = 8.0             # secondes de part et d'autre pour lisser
MIN_GONE = 15.0          # il faut l'avoir vu absent au moins ce temps-là
INHIB_MIN_GONE = 60.0

#: (type, lane, rang) de chaque bâtiment, dans l'ordre de locate.STRUCTURES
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


def windows(width: int) -> list[tuple[str, int, int, int]]:
    """(équipe, rang, colonne, ligne) du centre de chaque fenêtre dans une image de cette largeur."""
    out = []
    for team in ("blue", "red"):
        for k, (x, y) in enumerate(STRUCTURES[team]):
            u, v = geo.game_to_px(x, y, width, width)
            out.append((team, k, int(round(u)), int(round(v))))
    return out


def count_pixels(det_u8: np.ndarray, wins: list[tuple[str, int, int, int]], hsv: np.ndarray | None = None) -> list[int]:
    """Pixels à la couleur de l'équipe autour de chaque bâtiment (30 valeurs)."""
    import cv2                       # chargé ici : le reste du module sert aussi là où OpenCV n'est pas installé
    from jungledebrief.locate import _mask
    if hsv is None:
        hsv = cv2.cvtColor(det_u8, cv2.COLOR_BGR2HSV)
    masks = {team: _mask(hsv, spec) for team, spec in STRUCT_HSV.items()}
    out = []
    for team, _k, u, v in wins:
        out.append(int(masks[team][max(0, v - HALF):v + HALF + 1, max(0, u - HALF):u + HALF + 1].sum()))
    return out


def _champion_near(tracks: dict, t: float, x: float, y: float) -> bool:
    i = int(round(t))
    for tr in tracks.values():
        xs = tr["x"]
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(xs) and xs[j] is not None:
                if abs(xs[j] - x) <= NEAR_CHAMPION and abs(tr["y"][j] - y) <= NEAR_CHAMPION \
                        and geo.dist((xs[j], tr["y"][j]), (x, y)) <= NEAR_CHAMPION:
                    return True
    return False


def falls(times: list[float], counts: list[list[int]], tracks: dict) -> tuple[list[dict], dict]:
    """Bâtiments tombés pendant la capture. Renvoie (événements, détail par bâtiment pour le diagnostic)."""
    import numpy as np
    events: list[dict] = []
    detail: dict = {}
    if len(times) < 30 or not counts:
        return events, detail
    arr = np.asarray(counts, dtype=np.float32)
    ts = np.asarray(times, dtype=np.float32)
    col = 0
    for team in ("blue", "red"):
        for k, (x, y) in enumerate(STRUCTURES[team]):
            series = arr[:, col]
            col += 1
            kind, lane, tier = KINDS[k]
            key = "%s_%d" % (team, k)
            if kind == "nexus":
                continue
            known = np.array([not _champion_near(tracks, float(t), x, y) for t in ts])
            if known.sum() < 20:
                detail[key] = {"status": "inconnu", "raison": "trop souvent caché par un champion"}
                continue
            first = series[known][:max(10, int(known.sum() * 0.08))]
            baseline = float(np.median(first))
            if baseline < MIN_BASELINE:
                detail[key] = {"status": "inconnu", "raison": "pas lisible au début de la capture",
                               "depart": round(baseline)}
                continue
            present = series >= PRESENT_SHARE * baseline
            # Lissage : à chaque instant, la majorité des relevés fiables des SMOOTH secondes autour.
            state = np.zeros(len(ts), dtype=np.int8)        # 1 debout, 0 absent, -1 inconnu
            lo = hi = 0
            for i, t in enumerate(ts):
                while ts[lo] < t - SMOOTH:
                    lo += 1
                while hi < len(ts) and ts[hi] <= t + SMOOTH:
                    hi += 1
                sel = known[lo:hi]
                n = int(sel.sum())
                state[i] = -1 if n < 3 else (1 if float(present[lo:hi][sel].mean()) >= 0.5 else 0)
            last = 1
            for i in range(len(state)):                     # les instants inconnus gardent l'état précédent
                if state[i] < 0:
                    state[i] = last
                last = state[i]
            runs = []
            i = 0
            while i < len(state):
                if state[i] == 0:
                    j = i
                    while j + 1 < len(state) and state[j + 1] == 0:
                        j += 1
                    runs.append((i, j))
                    i = j + 1
                else:
                    i += 1
            found = []
            for a, b in runs:
                to_end = b == len(state) - 1
                gone = float(ts[b] - ts[a])
                if kind == "tower" and not (to_end and gone >= MIN_GONE):
                    continue                # une tourelle ne revient pas : un trou qui se referme est un masquage
                if kind == "inhibitor" and gone < (MIN_GONE if to_end else INHIB_MIN_GONE):
                    continue
                # Heure : entre le dernier relevé fiable « debout » et le premier « absent ».
                before = [i for i in range(a - 1, -1, -1) if known[i] and present[i]][:1]
                after = [i for i in range(max(0, a - int(SMOOTH)), b + 1) if known[i] and not present[i]
                         and (not before or i > before[0])][:1]
                t_fall = float(ts[a])
                if before and after:
                    t_fall = float(ts[before[0]] + ts[after[0]]) / 2.0
                found.append(round(t_fall, 1))
                events.append({"t": round(t_fall, 1), "team": team, "kind": kind, "lane": lane, "tier": tier,
                               "killer": None, "assisters": [], "x": float(x), "y": float(y),
                               "source": "minimap", "approx": True})
            detail[key] = {"status": "tombé" if found else "debout", "depart": round(baseline),
                           "heures": found, "fiables": int(known.sum())}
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
