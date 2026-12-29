from __future__ import annotations

from jungledebrief import geo


def test_minimap_round_trip():
    for x, y in [(0, 0), (7400, 7400), (14000, 1000), (2110, 8450)]:
        u, v = geo.game_to_px(x, y, 384, 384)
        bx, by = geo.px_to_game(u, v, 384, 384)
        assert abs(bx - x) < 1 and abs(by - y) < 1
    # le coin bas-gauche de la minimap est la base bleue
    u, v = geo.game_to_px(*geo.FOUNTAIN["blue"], 384, 384)
    assert u < 60 and v > 320


def test_zones():
    camps = {c["id"]: c for c in geo.load_camps()}
    assert geo.zone((camps["blue_blue"]["x"], camps["blue_blue"]["y"])) == "jungle_blue_top"
    assert geo.zone((camps["blue_red"]["x"], camps["blue_red"]["y"])) == "jungle_blue_bot"
    assert geo.zone((camps["red_red"]["x"], camps["red_red"]["y"])) == "jungle_red_top"
    assert geo.zone((camps["red_blue"]["x"], camps["red_blue"]["y"])) == "jungle_red_bot"
    assert geo.zone(geo.FOUNTAIN["blue"]) == "base_blue"
    assert geo.zone(geo.FOUNTAIN["red"]) == "base_red"
    assert geo.zone((7400, 7450)) == "mid"
    assert geo.zone((1300, 11000)) == "top"
    assert geo.zone((11500, 1300)) == "bot"
    assert geo.zone((camps["dragon"]["x"], camps["dragon"]["y"])).startswith("river")


def test_camps_file():
    camps = geo.load_camps()
    assert len(camps) == 16
    assert len({c["id"] for c in camps}) == 16
    for c in camps:
        assert geo.MAP_MIN[0] < c["x"] < geo.MAP_MAX[0] and geo.MAP_MIN[1] < c["y"] < geo.MAP_MAX[1]
        found, d = geo.nearest_camp((c["x"], c["y"]))
        assert found is not None and found["id"] == c["id"] and d < 1


def test_respawn_and_time_format():
    assert geo.fmt_time(187) == "3:07"
    assert geo.fmt_time(0) == "0:00"
    values = [geo.respawn_seconds(t) for t in (60, 300, 600, 1200, 1800, 2400)]
    assert all(5 <= v <= 90 for v in values)
    assert values == sorted(values)
