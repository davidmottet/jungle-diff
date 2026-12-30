from __future__ import annotations

from analyse import geo, jungle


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
    put(tr, 140, 152, camp("red_wolves"))         # 44 s après : l'enchaînement est fini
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


def walk(track: dict, a: int, b: int, start, end) -> None:
    for i in range(a, b):
        k = (i - a) / (b - a)
        put(track, i, i + 1, (start[0] + k * (end[0] - start[0]), start[1] + k * (end[1] - start[1])))


def test_a_camp_kited_far_from_its_centre_still_counts():
    """Les Raptors tapés en reculant, à plus de 800 unités du centre : sans eux, la série s'arrêtait à deux camps."""
    tr = make_track(260)
    stops = [("blue_gromp", 90, 104, (0, 0)), ("blue_wolves", 110, 124, (0, 0)), ("blue_raptors", 133, 143, (-200, -800)),
             ("blue_red", 150, 165, (0, 0)), ("blue_krugs", 170, 185, (0, 0))]
    before = None
    for cid, a, b, off in stops:
        x, y = camp(cid)
        here = (x + off[0], y + off[1])
        if before:
            walk(tr, before[0], a, before[1], here)
        put(tr, a, b, here)
        before = (b, here)
    fc = jungle.first_clear(jungle.camp_visits(tr, "blue"), [])
    assert fc["route"] == "Gromp → Loups → Raptors → Rouge → Krugs"
    assert abs(fc["t_end"] - 185) <= 3


def test_crossing_the_jungle_or_holding_a_lane_is_not_a_camp():
    tr = make_track(200)
    walk(tr, 60, 90, camp("blue_wolves"), (7765, 1500))            # 30 s de course à travers la jungle
    put(tr, 100, 140, (1230, 8450))                                # sur la top lane, à 880 unités du Gromp
    assert geo.lane_of((1230, 8450)) == "top"
    assert [v for v in jungle.camp_visits(tr, "blue") if v["clear"]] == []


def test_a_camp_comes_back_after_its_real_delay():
    small = [c["respawn"] for c in geo.load_camps() if c["kind"] == "camp"]
    assert small == [135] * 8
    for back, clear in ((90, False), (125, True)):
        tr = make_track(400)
        put(tr, 60, 80, camp("blue_wolves"))
        put(tr, 80 + back, 100 + back, camp("blue_wolves"))
        visits = {"blue": jungle.camp_visits(tr, "blue")}
        jungle.mark_suspects(visits)
        assert [v["clear"] for v in visits["blue"]] == [True, clear], back


def test_a_hidden_return_to_base_is_kept_when_no_death_is_announced():
    tr = make_track(400, (5200, 6500))
    for i in range(200, 210):
        tr["x"][i] = tr["y"][i] = None
    put(tr, 210, 230, geo.FOUNTAIN["blue"])
    people = [{"champion": "Moi", "team": "blue", "position": "JUNGLE"},
              {"champion": "Ennemi", "team": "red", "position": "JUNGLE"}]
    tracks = {"Moi": tr, "Ennemi": make_track(400, (9000, 9000))}
    kill = {"t": 199.0, "victim": "Moi", "killer": "Ennemi", "assisters": [], "x": 5200, "y": 6500}
    for kills, recalls in (([], [210.0]), ([kill], []), ([{**kill, "t": 120.0}], [210.0])):
        me = jungle.analyse(people, tracks, 400.0, kills=kills)["teams"]["blue"]
        assert [r["t"] for r in me["recalls"]] == recalls
        assert len(me["deaths"]) == len(kills)
