from __future__ import annotations

from analyse import geo
from jungledebrief import track


def test_viterbi_follows_real_icon_and_ignores_a_decoy():
    times = [float(i) for i in range(20)]
    cands = []
    for i in range(20):
        frame = [(5000.0 + 100 * i, 5000.0, 0.9)]
        if i == 10:
            frame.append((12000.0, 12000.0, 0.95))      # un faux candidat un peu meilleur, très loin
        cands.append(frame)
    tr = track.viterbi(times, cands, threshold=0.6)
    assert all(x is not None for x in tr.xs)
    assert abs(tr.xs[10] - 6000.0) < 1 and abs(tr.ys[10] - 5000.0) < 1


def test_viterbi_hides_weak_candidates():
    times = [float(i) for i in range(10)]
    cands = [[(5000.0, 5000.0, 0.35)] for _ in range(10)]
    tr = track.viterbi(times, cands, threshold=0.6)
    assert all(x is None for x in tr.xs)


def test_bridge_gaps_fills_short_local_gaps_only():
    fountain = geo.FOUNTAIN["blue"]
    xs = [7000.0] * 5 + [None] * 10 + [7600.0] * 5
    ys = [7000.0] * 5 + [None] * 10 + [7000.0] * 5
    inferred = track.bridge_gaps(xs, ys, fountain)
    assert all(x is not None for x in xs)
    assert inferred[5:15] == [True] * 10 and not any(inferred[:5]) and not any(inferred[15:])
    assert 7000.0 < xs[9] < 7600.0
    # une réapparition à la fontaine est une mort : on ne comble pas
    xs = [7000.0] * 5 + [None] * 10 + [fountain[0]] * 5
    ys = [7000.0] * 5 + [None] * 10 + [fountain[1]] * 5
    assert not any(track.bridge_gaps(xs, ys, fountain))
    assert xs[7] is None


def test_hidden_icon_follows_the_champion_covering_it():
    n = 30
    fountains = {"A": geo.FOUNTAIN["blue"], "B": geo.FOUNTAIN["red"]}
    b_x = [7000.0 + 60 * i for i in range(n)]
    tracks = {
        "A": {"x": [7000.0] * 10 + [None] * 10 + [b_x[k] for k in range(20, n)], "y": [7000.0] * n, "inf": [0] * n},
        "B": {"x": list(b_x), "y": [7050.0] * n, "inf": [0] * n},
    }
    for k in range(10, 20):
        tracks["A"]["y"][k] = None
    track.follow_occluders(tracks, fountains, geo.respawn_seconds)
    a = tracks["A"]
    assert all(x is not None for x in a["x"])
    assert a["inf"][10:20] == [1] * 10 and sum(a["inf"]) == 10
    assert abs(a["x"][15] - b_x[15]) < 1
    assert tracks["B"]["inf"] == [0] * n
