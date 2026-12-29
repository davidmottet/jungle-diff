"""Correction des trajets : la fin d'un passage déduit rejoint l'endroit où le jeu dit que le champion est mort."""
from __future__ import annotations

import math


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
