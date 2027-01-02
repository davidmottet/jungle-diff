"""Le mid : ses mesures sur des parties écrites à la main, ses étapes sur des résumés, et des parties entières."""
from __future__ import annotations

import json
import random

import pytest

import partie
from analyse import brief, lane, releve as reader, roles, run, style
from analyse.roles import JUNGLE, MID, lane as role_lane
from scenarios import DRAGON, FOE, MID as ME, Scene, clear
from test_conseils import readable, shown

HERE, BOT, RIVER = (7000, 7000), (12000.0, 2600.0), (9600.0, 5200.0)
LANES = ("top", "mid", "bot")


def stay(*trips) -> list[tuple]:
    """Au milieu toute la partie, sauf les trajets donnés."""
    out, t = [], 60
    for a, b, place in trips:
        out += [(t, a, HERE), (a + 14, b, place)]
        t = b + 14
    return out + [(t, 960, HERE)]


def scene(**more) -> Scene:
    return Scene(**dict({"me": clear(90), "rival": clear(90, "red")}, **more))


# ---------------------------------------------------------------- les mesures
def test_both_in_lane_all_game():
    m = scene(mid=stay(), mid_cs=lambda i: (7 * i, 6 * i)).lane()
    assert (m["who"], m["rival"], m["lane"], m["why"]) == (ME, FOE, "mid", None)
    assert m["there"]["me"] > 0.95 and m["farm"] == {"cs10": {"me": 70, "rival": 60}, "cs14": {"me": 98, "rival": 84}, "exact": True}
    assert m["ganks"] == m["left"] == m["backs"] == [] and m["falls"] == {"me": [], "rival": []}


def test_a_trip_to_bot_says_what_it_gave_and_what_it_cost():
    kill = (430, "Caitlyn", "Jinx", [ME], BOT)
    m = scene(mid=stay((400, 445, BOT)), mid_cs=lambda i: (6 * i - (8 if i >= 8 else 0), 6 * i), kills=[kill]).lane()
    (g,) = m["ganks"]
    assert g["lane"] == "bot" and g["result"] == "assistance" and 395 <= g["t0"] <= 412 and g["cost"] == 8 and not g["objective"]


def test_without_exact_counts_a_trip_has_no_price():
    m = scene(mid=stay((400, 445, BOT)), gold=False).lane()
    assert m["farm"]["exact"] is False and [g["cost"] for g in m["ganks"]] == [None]


def test_a_trip_for_the_dragon_is_judged_with_the_objectives():
    m = scene(mid=stay((400, 445, DRAGON)), kills=[(430, "LeeSin", ME, [], DRAGON)], objectives=[(440, "Dragon", "blue", "Evelynn")]).lane()
    assert [g["objective"] for g in m["ganks"]] == [True] and m["objectives"][0]["me"]["state"] == "place"


def test_walking_through_the_river_is_not_a_trip():
    assert scene(mid=stay((400, 430, (4200.0, 9400.0)))).lane()["ganks"] == []


@pytest.mark.parametrize("killer,with_,place,by,forward", [
    (FOE, [], HERE, "duel", False), (FOE, ["LeeSin"], HERE, "jungler", False), ("Lulu", [], HERE, "autre", False),
    (None, [], HERE, "sbires", False), ("LeeSin", [], (8300.0, 8300.0), "jungler", True)])
def test_who_takes_part_in_a_death_in_lane(killer, with_, place, by, forward):
    (d,) = scene(mid=stay(), kills=[(300, ME, killer, with_, place)]).lane()["falls"]["me"]
    assert (d["by"], d["forward"]) == (by, forward)


def test_a_death_elsewhere_is_not_a_death_in_lane():
    m = scene(mid=stay((400, 445, BOT)), kills=[(430, ME, "Caitlyn", [], BOT)]).lane()
    assert m["falls"]["me"] == [] and m["ganks"][0]["result"] == "mort"


def test_the_other_mid_leaves_and_an_ally_falls():
    away = {"foe": stay((400, 445, BOT)), "kills": [(430, "Jinx", FOE, [], BOT), (436, "Thresh", FOE, [], BOT)]}
    (r,) = scene(mid=stay(), **away).lane()["left"]
    assert r["case"] == "reste" and r["lane"] == "bot" and r["victims"] == ["Jinx", "Thresh"] and 15 <= r["gone"] <= 40
    (r,) = scene(mid=stay((400, 445, BOT)), **away).lane()["left"]
    assert r["case"] == "sur_place"


def test_without_events_nothing_is_invented():
    m = scene(mid=stay((400, 445, BOT)), events=False).lane()
    assert m["ganks"] is None and m["left"] is None and m["falls"] == {"me": None, "rival": None}


def test_hidden_players_have_no_share_of_time():
    m = scene(mid=stay(), hidden=[(ME, 0, 960)]).lane()
    assert m["why"] == "trop_peu_vu" and m["there"]["me"] is None


# ---------------------------------------------------------------- les étapes
def mes(**more) -> dict:
    """Un mid à égalité partout, où tout se mesure."""
    out = {"v": 1, "src": ["minutes", 0.8, True, True], "farm": [70, 70, 100, 100, 0.8, 0.8, 2, 2], "foe_falls": [1],
           "falls": [[300, "duel", 0, 200]], "roams": [[400, "bot", "elimination", 0, 30], [500, "top", "sans", 2, 20], [600, "bot", "sans", 1, 20]],
           "left": [[640, "reste", "bot", 20]], "deaths": [],
           "obj": [[500, "Dragon", 1, "place", 5, 5, None], [900, "Dragon", 0, "retard", 5, 5, None]],
           "adv": [[310, "kill", "garde", None, 100, 0, 0], [800, "kill", "garde", None, -50, 0, 100]],
           "peak": None, "descent": None, "lead": [100, -100], "wards": [2, 2], "why": {"lane": None, "rival": None, "or": None}}
    out.update(more)
    return out


def digest(m: dict, **more) -> dict:
    return dict({"v": 2, "role": "MIDDLE", "champion": ME, "exact": True, "kda": [4, 4, 6], "win": False, "length": 1800.0, "deaths": [],
                 "axes": {"survival": [4, 4], "farm_all": [6.0, 6.0], "gold": [350, 350], "early": [100, 0], "kp": [0.5, 0.5]},
                 "mes": m}, **more)


def row(step: str, **more) -> dict:
    return MID.states(mes(**more), digest(mes(**more)))[step]


def test_the_role_picks_its_module():
    assert roles.of(digest(mes())) is MID and roles.of({"role": "JUNGLE", "jungle": True}) is JUNGLE and roles.of({"role": "ARENA"}) is None
    assert [r.role for r in roles.ALL] == ["JUNGLE", "TOP", "MIDDLE", "BOTTOM", "UTILITY"]
    assert all(step in brief.OF_STEP for r in roles.ALL for step in r.STEPS)


@pytest.mark.parametrize("farm,exact,state,cause", [
    ([70, 70, 100, 100, 0.8, 0.8, 2, 2], True, "egal", None),
    ([50, 70, 80, 100, 0.8, 0.8, 2, 2], True, "rate", "rates"),                 # autant de temps en lane : ils étaient à portée
    ([50, 70, 80, 100, 0.6, 0.8, 2, 2], True, "rate", "absent"),
    ([50, 70, 80, 100, 0.6, 0.8, 4, 2], True, "rate", "base"),
    ([40, 70, 60, 120, 0.74, 0.8, 4, 2], True, "rate", "rates"),                # 6 % de temps en moins : 9 sbires sur 60, pas la raison
    ([50, 70, 80, 100, None, 0.8, 2, 2], True, "rate", None),                   # on ne sait pas pourquoi : on ne le dit pas
    ([20, 29, 30, 39, 0.8, 0.8, 2, 2], True, "egal", None),                     # moins de 10 sbires
    ([50, 70, 80, 98, 0.8, 0.8, 2, 2], False, "egal", None),                    # compté de 10 en 10 : trop peu pour conclure
    ([50, 70, 70, 100, 0.8, 0.8, 2, 2], False, "rate", "rates"),
    ([80, 60, 120, 90, 0.8, 0.8, 2, 2], True, "tenu", None),
    ([None, 70, None, 100, 0.8, 0.8, 2, 2], True, "muet", None)])
def test_farm_thresholds(farm, exact, state, cause):
    r = row("farm", farm=farm, src=["minutes", 0.8, True, exact])
    assert (r["state"], r.get("cause")) == (state, cause)


@pytest.mark.parametrize("falls,foes,state,cause", [
    ([], 1, "tenu", None), ([[300, "duel", 0, 0]], 1, "egal", None), ([[300, "duel", 0, 0], [400, "duel", 0, 0]], 0, "rate", "duel"),
    ([[300, "jungler", 0, 0], [400, "autre", 0, 0]], 1, "rate", "gank"), ([[300, "jungler", 1, 0], [400, "jungler", 1, 0]], 1, "rate", "avance"),
    ([[300, "jungler", 1, 0], [400, "jungler", 0, 0]], 1, "rate", "gank"), ([[300, "duel", 0, 0], [400, "duel", 0, 0]], 2, "egal", None),
    ([[300, "duel", 0, 0]], None, "muet", None)])
def test_lane_thresholds(falls, foes, state, cause):
    r = row("lane", falls=falls, foe_falls=[foes])
    assert (r["state"], r.get("cause")) == (state, cause)


@pytest.mark.parametrize("roams,state,cause", [
    ([], "muet", None), ([[400, "bot", "elimination", 0, 30]] * 2, "tenu", None),
    ([[400, "bot", "sans", 9, 30], [500, "bot", "sans", 7, 30]], "rate", "sbires"),
    ([[400, "bot", "mort", 0, 30], [500, "bot", "mort", None, 30]], "rate", "mort"),
    ([[400, "bot", "sans", 0, 60], [500, "top", "sans", 1, 50]], "rate", "long"),
    ([[400, "bot", "sans", 0, 20], [500, "top", "sans", None, 20]], "rate", "inconnue")])
def test_trips_thresholds(roams, state, cause):
    r = row("decale", roams=roams)
    assert (r["state"], r.get("cause")) == (state, cause)


@pytest.mark.parametrize("left,state", [
    ([], "tenu"), ([[640, "reste", "bot", 20]], "egal"), ([[640, "reste", "bot", 20], [700, "base", "top", None]], "rate"),
    ([[640, "sur_place", "bot", 20], [700, "mort", "top", 9], [720, "inconnu", "top", 9]], "tenu")])
def test_his_departures(left, state):
    assert row("suivre", left=left)["state"] == state


def test_an_unseen_rival_mutes_only_what_depends_on_it():
    rows = MID.states(mes(why={"lane": None, "rival": "rival_non_vu", "or": None}), digest(mes()))
    assert rows["suivre"]["state"] == "muet" and rows["farm"]["state"] == "egal" and rows["lane"]["state"] == "egal"


def test_a_death_in_lane_counts_once():
    """Deux morts en lane sont le travail de l'étape 2 : elles ne reviennent pas dans « Rester en vie »."""
    m = mes(falls=[[300, "duel", 0, 0], [400, "duel", 0, 0]], foe_falls=[0], deaths=[[300, 0], [400, 0]])
    d = digest(m, axes={"survival": [5, 1]}, deaths=[[300, "mid", True, False, False], [400, "mid", True, False, False]])
    rows = MID.states(m, d)
    assert rows["lane"]["state"] == "rate" and not [e for e in rows["vie"]["events"] if e["t"] in (300, 400)]


def drawn(rnd: random.Random) -> dict:
    """Un mid tiré au sort : tout peut manquer, tout peut être énorme."""
    maybe = lambda v, p=0.12: None if rnd.random() < p else v                                                    # noqa: E731
    at = lambda n: sorted(rnd.randint(95, 839) for _ in range(rnd.randint(0, n)))                                # noqa: E731
    deaths = sorted(rnd.randint(100, 2000) for _ in range(rnd.randint(0, 10)))
    m = mes(src=["minutes", 0.8, True, rnd.random() < 0.8],
            farm=[maybe(rnd.randint(20, 100)), maybe(rnd.randint(20, 100)), maybe(rnd.randint(30, 150)), maybe(rnd.randint(30, 150)),
                  maybe(round(rnd.random(), 2)), maybe(round(rnd.random(), 2)), rnd.randint(0, 6), maybe(rnd.randint(0, 6))],
            foe_falls=[maybe(rnd.randint(0, 5))], falls=[[t, rnd.choice(role_lane.FALL_BY), rnd.randint(0, 1), maybe(rnd.randint(0, 2500))] for t in at(5)],
            roams=[[t, maybe(rnd.choice(LANES)), rnd.choice(["elimination", "assistance", "echange", "mort", "sans", "sans"]), maybe(rnd.randint(-10, 20)),
                    rnd.randint(12, 90)] for t in at(6)],
            left=[[t, rnd.choice(role_lane.LEFT_CASES), maybe(rnd.choice(LANES)), maybe(rnd.randint(0, 90))] for t in at(5)],
            deaths=[[t, maybe(rnd.randint(0, 3000))] for t in deaths],
            why={"lane": maybe(rnd.choice(["trop_court", "trop_peu_vu"]), 0.9), "rival": maybe("rival_non_vu", 0.85), "or": None})
    return digest(m, deaths=[[t, "mid", rnd.random() < 0.5, rnd.random() < 0.3, rnd.random() < 0.3] for t in deaths], win=rnd.choice([True, False, None]),
                  rival_name=rnd.choice(["Zed", "Ahri", "Orianna", None]), axes=dict(digest({})["axes"], survival=[len(deaths), rnd.randint(0, 10)]))


def test_words_over_many_games():
    from analyse import axes
    import resumes as R
    rnd, past, seen = random.Random(4), [], set()
    for _ in range(300):
        d = drawn(rnd)
        block = axes.build({}, R.analysis(dict(d)), d, past[-25:], rnd.choice(["", "silver", "diamond"]))
        past.append(d)
        for text in shown(block):
            readable(text, d)
            seen.add(text)
    assert len(seen) > 500 and not [t for t in seen if "jungler" in t and "leur jungler" not in t and "Leur jungler" not in t]


# ---------------------------------------------------------------- des parties entières
def play(who: str, seed: int) -> tuple:
    rel = reader.check(json.loads(json.dumps(partie.releve(partie.LongGame(seed=seed, minutes=20 + seed, blue_win_rate=0.5), client=seed != 9))))
    out = run.analyse(reader.with_me(rel, who))
    assert not [k for k in out["analysis"] if k.endswith("_error")]
    return who, dict(out.get("meta") or {}, id="p", status="done"), out["analysis"]


@pytest.fixture(scope="module", params=[("Ahri", 3), ("Zed", 5), ("Ahri", 9), ("Zed", 14)], ids=lambda p: "%s-%d" % p)
def played(request) -> tuple:
    return play(*request.param)


def test_a_whole_game_is_told_from_the_mid(played):
    who, meta, a = played
    assert a["lanes"]["MIDDLE"]["measures"]["teams"][a["me"]["team"]]["who"] == who
    told = brief.payload("p", meta, a, [])["brief"]
    assert [s["id"] for s in told["axes"]["ladder"]] == list(MID.STEPS)
    for s in told["story"]["slides"]:
        for text in (s["title"], s.get("text")):
            if text:
                readable(text, s["kicker"])
    for text in shown(told["axes"]):
        readable(text)


def test_scenes_follow_the_mid(played):
    who, _meta, a = played
    for s in a["scenes"]["list"]:
        readable(s["title"])
        for line in s["read"]:
            readable(line, s["title"])
    assert any(who in (s.get("paths") or []) for s in a["scenes"]["list"])


def test_what_the_site_keeps_is_what_was_measured(played):
    _who, meta, a = played
    d = style.digest(meta, a)
    assert d["role"] == "MIDDLE" and d["mes"] and style._clean_measures(json.loads(json.dumps(d["mes"])), MID) == d["mes"]


@pytest.fixture(scope="module")
def jungler() -> tuple:
    return play("Evelynn", 3)


def test_the_jungle_reads_the_same_with_or_without_the_lanes(jungler):
    """Les mesures d'une lane s'ajoutent : elles ne changent rien à une partie lue du point de vue du jungler."""
    _who, meta, a = jungler
    without = {k: v for k, v in a.items() if k != "lanes"}
    assert set(a["lanes"]) == set(lane.LANE_OF) and style.digest(meta, a) and style.digest(meta, a) == style.digest(meta, without)
    assert brief.payload("p", meta, a, [])["brief"] == brief.payload("p", meta, without, [])["brief"]


def test_the_style_page_reads_the_role_you_play_most(played, jungler):
    mid, jungle = style.digest(*played[1:]), style.digest(*jungler[1:])
    rows = [{"id": "m%d" % i, "digest": dict(mid, order=100 + i)} for i in range(3)] + [{"id": "j", "digest": dict(jungle, order=50)}]
    out = style.report(rows)
    assert out["filters"]["role"] == "middle" and out["filters"]["roles"] == {"jungle": 1, "middle": 3} and len(out["games"]) == 3
    assert [s["id"] for s in out["axes"]["ladder"]] == list(MID.STEPS)
    other = style.report(rows, role="jungle")
    assert len(other["games"]) == 1 and [s["id"] for s in other["axes"]["ladder"]] == list(JUNGLE.STEPS)
    assert len(style.report(rows, role="all")["games"]) == 4 and style.report(rows, role="n'importe quoi")["filters"]["role"] == "middle"


def test_time_away_is_only_a_reason_when_it_weighs():
    f = lambda there: MID.states(mes(farm=[40, 70, 60, 120, there, 0.8, 2, 2]), digest(mes(farm=[40, 70, 60, 120, there, 0.8, 2, 2])))["farm"]      # noqa: E731
    say = lambda r: MID.say("farm", r, "Lux")                                                                          # noqa: E731
    assert "n'explique qu'environ 9 sbires." in say(f(0.74)) and "autant de temps" in say(f(0.8)) and "même plus" in say(f(0.9))


def test_two_deaths_out_of_seventeen_are_not_a_reason():
    """Une raison vue deux fois ne fait pas le titre quand elle laisse de côté presque toutes les morts."""
    rows = lambda n: [[300.0 * k, "mid", int(k < 3), 0, 0] for k in range(1, n + 1)]                                       # noqa: E731
    cause = lambda n: MID.states(mes(falls=[], foe_falls=[0]), digest(mes(falls=[], foe_falls=[0]), deaths=rows(n), axes={             # noqa: E731
        "survival": [n, 3]}))["vie"]["cause"]
    assert cause(8) == "seul" and cause(9) is None


def test_a_cause_read_in_the_numbers_needs_no_dated_fact():
    """« Autant de temps en lane, moins de sbires » se voit dans les deux chiffres : le conseil suit, même sans moment à montrer."""
    from analyse import axes
    import resumes as R
    for there, cause in ((0.8, "rates"), (0.6, "absent")):
        d = digest(mes(farm=[50, 70, 75, 100, there, 0.8, 2, 2], falls=[], foe_falls=[0], roams=[]))
        main = axes.build({}, R.analysis(d), d, [], "")["main"]
        assert main["id"] == "farm" and main["cause"] == cause and main["do"]["text"] == MID.advice("farm", cause, "debuter")
