from __future__ import annotations

from jungledebrief import geo, jungle


def make_track(n: int, default=None) -> dict:
    return {"x": [None if default is None else default[0]] * n,
            "y": [None if default is None else default[1]] * n, "inf": [0] * n}


def put(track: dict, a: int, b: int, pos) -> None:
    for i in range(a, b):
        track["x"][i], track["y"][i] = pos[0], pos[1]


def camp(cid: str):
    c = geo.camp_by_id(cid)
    return (c["x"], c["y"])


def test_camp_visits_and_first_clear():
    tr = make_track(200)
    put(tr, 0, 55, geo.FOUNTAIN["blue"])
    put(tr, 60, 75, camp("blue_red"))
    put(tr, 82, 96, camp("blue_krugs"))
    put(tr, 110, 113, camp("blue_raptors"))          # 3 s : simple passage, pas compté
    put(tr, 130, 142, camp("red_wolves"))
    visits = jungle.camp_visits(tr, "blue")
    assert [(v["camp"], v["clear"], v["own"], v["enemy"]) for v in visits] == [
        ("blue_red", True, True, False), ("blue_krugs", True, True, False), ("red_wolves", True, False, True)]
    fc = jungle.first_clear(visits, [])
    assert fc["route"] == "Rouge → Krugs"
    assert fc["count"] == 2 and fc["t_start"] == 60.0 and fc["full"] is False


def test_second_stop_on_a_camp_just_cleared_is_not_a_clear():
    mine = make_track(200)
    put(mine, 60, 75, camp("blue_red"))
    theirs = make_track(200)
    put(theirs, 100, 110, camp("blue_red"))          # le camp a été fait 25 s plus tôt : il est vide
    visits = {"blue": jungle.camp_visits(mine, "blue"), "red": jungle.camp_visits(theirs, "red")}
    jungle.mark_suspects(visits)
    assert visits["blue"][0]["clear"] is True
    assert visits["red"][0]["clear"] is False and visits["red"][0]["empty"] is True


def test_probable_death_and_recall():
    tr = make_track(400)
    put(tr, 0, 200, (7400, 7400))
    put(tr, 240, 300, geo.FOUNTAIN["blue"])          # 40 s d'absence puis fontaine : mort
    put(tr, 300, 350, (5000, 6000))
    put(tr, 350, 400, geo.FOUNTAIN["blue"])          # saut direct à la fontaine : retour en base
    deaths, recalls = jungle.probable_deaths(tr, "blue")
    assert len(deaths) == 1 and len(recalls) == 1
    d = deaths[0]
    assert d["zone"] == "mid" and d["respawn"] == 240.0 and d["exact"] is False
    assert 199 <= d["t"] <= 240
    assert recalls[0]["t"] == 350.0


def players():
    return [{"champion": "Moi", "team": "blue"}, {"champion": "Allie", "team": "blue"},
            {"champion": "Ennemi", "team": "red"}]


def lane_tracks(seconds_on_lane: int, enemy_pos) -> dict:
    n = 300
    me = make_track(n, (5200, 9000))                 # jungle bleue, hors de toute lane
    put(me, 100, 100 + seconds_on_lane, (7400, 7400))
    return {"Moi": me, "Allie": make_track(n, (6900, 6950)), "Ennemi": make_track(n, enemy_pos)}


def test_short_crossing_of_a_lane_is_not_a_gank():
    tracks = lane_tracks(6, (8700, 8650))            # adversaire à ~1800 unités : pas au contact
    assert jungle.lane_presences("Moi", "blue", tracks, players(), {}) == []


def test_staying_on_a_lane_next_to_an_enemy_is_a_gank():
    tracks = lane_tracks(14, (7950, 8000))
    found = jungle.lane_presences("Moi", "blue", tracks, players(), {})
    assert len(found) == 1
    p = found[0]
    assert (p["lane"], p["gank"], p["enemies"], p["allies"]) == ("mid", True, ["Ennemi"], ["Allie"])
    assert p["t_in"] == 100.0 and p["dur"] == 14.0 and p["kills"] == [] and p["died"] is False


def test_long_presence_without_enemy_is_kept_but_is_not_a_gank():
    tracks = lane_tracks(20, (13000, 13000))
    found = jungle.lane_presences("Moi", "blue", tracks, players(), {})
    assert len(found) == 1 and found[0]["gank"] is False and found[0]["enemies"] == []


def test_plural_helper():
    assert jungle._pl(0, "passage", "passages") == "0 passage"
    assert jungle._pl(1, "passage", "passages") == "1 passage"
    assert jungle._pl(2, "passage", "passages") == "2 passages"
