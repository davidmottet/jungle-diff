"""Chute des tourelles lue sur la minimap : des comptages fabriqués à la main."""
from __future__ import annotations

from analyse import buildings
from analyse.structures import STRUCTURES

N = 30                      # 15 bâtiments par équipe
BLUE, RED = 0, 15           # rang de la première colonne de chaque équipe
OUTER_MID, INNER_MID, BASE_MID, INHIB_MID, NEXUS_A = 1, 4, 7, 12, 9


def series(length=600, step=1.0, standing=100):
    times = [i * step for i in range(int(length / step) + 1)]
    return times, [[standing] * len(times) for _ in range(N)]          # une colonne par bâtiment


def knock(counts, times, col, t0, t1=None, value=0):
    for i, t in enumerate(times):
        if t >= t0 and (t1 is None or t < t1):
            counts[col][i] = value


def no_tracks():
    return {}


def test_nothing_falls_when_every_icon_stays():
    times, counts = series()
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == []
    assert detail["blue_1"]["status"] == "debout" and detail["blue_1"]["depart"] == 100
    assert "blue_14" not in detail and "red_14" not in detail              # le nexus n'est pas suivi


def test_a_tower_that_disappears_for_good_has_fallen():
    times, counts = series()
    knock(counts, times, BLUE + OUTER_MID, 400)
    events, detail = buildings.falls(times, counts, no_tracks())
    assert len(events) == 1
    e = events[0]
    assert (e["team"], e["kind"], e["lane"], e["tier"]) == ("blue", "tower", "mid", "outer")
    assert abs(e["t"] - 400) <= 2 and e["approx"] is True and e["source"] == "minimap" and e["killer"] is None
    assert (e["x"], e["y"]) == tuple(float(v) for v in STRUCTURES["blue"][OUTER_MID])
    assert detail["blue_1"]["status"] == "tombé" and "_k" not in e


def test_a_gap_that_closes_is_only_something_passing_over_the_icon():
    times, counts = series()
    knock(counts, times, BLUE + OUTER_MID, 200, 240)                       # masquée 40 s, puis de retour
    knock(counts, times, RED + OUTER_MID, 590)                             # disparue 10 s avant la fin : trop court
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == [] and detail["blue_1"]["status"] == "debout"


def test_a_champion_standing_on_the_tower_hides_nothing():
    times, counts = series()
    x, y = STRUCTURES["blue"][OUTER_MID]
    knock(counts, times, BLUE + OUTER_MID, 300)
    # un champion collé à la tourelle de 300 s à la fin : on ne sait pas ce qu'il y a dessous
    track = {"x": [x + 200 if t >= 295 else 12000 for t in range(601)],
             "y": [y if t >= 295 else 12000 for t in range(601)]}
    events, detail = buildings.falls(times, counts, {"Ahri": track})
    assert events == []
    # … et s'il s'en va, la disparition est vue à partir de son départ
    track = {"x": [x + 200 if 295 <= t < 400 else 12000 for t in range(601)],
             "y": [y if 295 <= t < 400 else 12000 for t in range(601)]}
    events, _ = buildings.falls(times, counts, {"Ahri": track})
    assert len(events) == 1 and 295 <= events[0]["t"] <= 405


def test_an_icon_that_is_not_readable_from_the_start_says_nothing():
    times, counts = series()
    knock(counts, times, BLUE + OUTER_MID, 0, None, value=8)               # jamais vraiment visible
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == [] and detail["blue_1"]["status"] == "inconnu"


def test_inhibitors_come_back_and_can_fall_twice():
    times, counts = series(length=1200)
    for col in (OUTER_MID, INNER_MID, BASE_MID):
        knock(counts, times, RED + col, 100 + 50 * col)
    knock(counts, times, RED + INHIB_MID, 700, 1000)                       # tombé 5 minutes, puis réapparu
    knock(counts, times, RED + INHIB_MID, 1100)                            # retombé, jusqu'à la fin
    events, detail = buildings.falls(times, counts, no_tracks())
    inhib = [e for e in events if e["kind"] == "inhibitor"]
    assert [round(e["t"] / 100) for e in inhib] == [7, 11] and all(e["lane"] == "mid" for e in inhib)
    assert [e["tier"] for e in events if e["kind"] == "tower"] == ["outer", "inner", "base"]


def test_a_tower_cannot_fall_before_the_one_that_protects_it():
    times, counts = series()
    knock(counts, times, BLUE + INNER_MID, 300)                            # l'intérieure « disparaît », l'extérieure reste
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == [] and detail["blue_4"]["status"] == "écarté" and "protège" in detail["blue_4"]["raison"]
    # dans l'ordre, les deux sont gardées
    knock(counts, times, BLUE + OUTER_MID, 200)
    events, detail = buildings.falls(times, counts, no_tracks())
    assert [e["tier"] for e in events] == ["outer", "inner"] and detail["blue_4"]["status"] == "tombé"
    # la chute écartée entraîne celles qui en dépendent
    times, counts = series()
    knock(counts, times, BLUE + INNER_MID, 300)
    knock(counts, times, BLUE + BASE_MID, 400)
    knock(counts, times, BLUE + INHIB_MID, 500)
    knock(counts, times, BLUE + NEXUS_A, 550)
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == []
    assert [detail["blue_%d" % k]["status"] for k in (4, 7, 12, 9)] == ["écarté"] * 4


def test_when_the_protecting_tower_is_unreadable_the_fall_is_kept():
    times, counts = series()
    knock(counts, times, BLUE + OUTER_MID, 0, None, value=5)               # extérieure illisible dès le départ
    knock(counts, times, BLUE + INNER_MID, 300)
    events, detail = buildings.falls(times, counts, no_tracks())
    assert [e["tier"] for e in events] == ["inner"] and detail["blue_1"]["status"] == "inconnu"


def test_many_buildings_vanishing_at_once_is_a_hidden_minimap():
    times, counts = series()
    for col in range(N):
        knock(counts, times, col, 450)                                     # tout disparaît d'un coup
    events, detail = buildings.falls(times, counts, no_tracks())
    assert events == []
    assert detail["red_0"]["status"] == "écarté" and "même instant" in detail["red_0"]["raison"]


def test_too_short_a_capture_says_nothing():
    times, counts = series(length=20)
    assert buildings.falls(times, counts, no_tracks()) == ([], {})
    assert buildings.falls([], [], no_tracks()) == ([], {})


def test_positions_by_name():
    assert buildings.position("blue", "tower", "mid", "outer") == (5846.0, 6396.0)
    assert buildings.position("red", "inhibitor", "bot", None) == (13604.0, 11316.0)
    assert buildings.position("green", "tower", "mid", "outer") is None
    assert buildings.position("blue", "tower", "mid", "inconnu") is None
