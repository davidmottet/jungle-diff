"""Le top, l'ADC et le support : leurs mesures sur des parties écrites à la main, leurs étapes, et des parties entières."""
from __future__ import annotations

import json
import random

import pytest

import resumes as R
import test_lane as T
from analyse import axes, brief, style
from analyse.roles import ADC, SUPPORT, TOP, lane as role_lane
from test_conseils import readable, shown

BOT, HIGH = (12500.0, 1900.0), (1500.0, 12500.0)


def sheet(role: str, **more) -> dict:
    return T.scene(**more).run()["lanes"][role]["measures"]["teams"]["blue"]


# ---------------------------------------------------------------- les mesures
def test_two_against_two_is_neither_a_duel_nor_a_gank():
    """Au bot, tomber face aux deux d'en face n'est pas un gank ; leur jungler, si."""
    kills = [(300, "Jinx", "Caitlyn", ["Lulu"], BOT), (420, "Jinx", "Lulu", [], BOT), (540, "Jinx", "Caitlyn", ["LeeSin"], BOT),
             (660, "Jinx", "Zed", ["Caitlyn"], BOT)]
    m = sheet("BOTTOM", kills=kills)
    assert [f["by"] for f in m["falls"]["me"]] == ["duo", "duo", "jungler", "autre"]
    assert (m["who"], m["rival"], m["mate"], m["second"], m["left"], m["cover"]) == ("Jinx", "Caitlyn", "Thresh", "Lulu", None, None)
    top = sheet("TOP", kills=[(300, "Garen", "Darius", [], HIGH)])
    assert [f["by"] for f in top["falls"]["me"]] == ["duel"] and top["left"] == [] and top["mate"] is None


@pytest.mark.parametrize("hidden,kills,case", [
    ((), [], "pres"),
    ([("Thresh", 380, 430)], [], "inconnu"),                                                       # pas vu : pas accusé
    ((), [(390, "Thresh", "Caitlyn", [], BOT)], "mort")])
def test_where_the_support_was(hidden, kills, case):
    rows = sheet("UTILITY", hidden=hidden, kills=kills + [(400, "Jinx", "Caitlyn", [], BOT)])["cover"]["me"]
    assert [r["case"] for r in rows] == [case]


def moved(champ: str, a: int, b: int, place: tuple, **more):
    """Une partie où ce joueur est à cet endroit entre ces deux secondes."""
    s = T.scene(**more)
    for i in range(a, b):
        s.tracks[champ]["x"][i], s.tracks[champ]["y"][i] = place
    return s.run()["lanes"]["UTILITY"]["measures"]["teams"]["blue"]


def test_far_only_counts_when_nothing_explains_it():
    fall, river = (400, "Jinx", "Caitlyn", [], BOT), (8600.0, 6600.0)
    assert [r["case"] for r in moved("Thresh", 350, 440, river, kills=[fall])["cover"]["me"]] == ["loin"]
    helped = moved("Thresh", 350, 440, river, kills=[fall, (385, "Zed", "Ahri", ["Thresh"], (7200.0, 7000.0))])
    assert [r["case"] for r in helped["cover"]["me"]] == ["aide"]
    (trip,) = [g for g in helped["ganks"] if not g["objective"]]
    assert trip["mate"] and trip["result"] == "assistance"


def test_a_support_has_no_farm_to_compare():
    out = T.scene().run()["lanes"]["UTILITY"]["advantage"]["teams"]["blue"]
    assert out["series"]["cs"] is None and out["source"] == "minutes"


# ---------------------------------------------------------------- les étapes
def digest(role, m: dict, **more) -> dict:
    return T.digest(m, role=role.role, **more)


def row(role, step: str, more: dict | None = None, **change) -> dict:
    return role.states(T.mes(**change), digest(role, T.mes(**change), **(more or {})))[step]


@pytest.mark.parametrize("role,kind,state", [(TOP, "Dragon", "egal"), (TOP, "Horde", "rate"), (ADC, "Dragon", "rate"), (ADC, "Horde", "egal"),
                                             (SUPPORT, "Herald", "egal"), (SUPPORT, "Dragon", "rate")])
def test_the_far_side_of_the_map_is_not_held_against_a_lane(role, kind, state):
    """Pendant la lane, le dragon est loin du top et les larves loin du bot : en être loin est normal. Après 14:00, plus."""
    far = lambda t: [[t + 60 * i, kind, 0, "loin", 5, 5, None] for i in range(3)]                                           # noqa: E731
    near = [[1500, "Baron", 1, "place", 5, 5, None], [1600, "Dragon", 0, "place", 5, 5, None]]
    assert row(role, "objectif", obj=far(400) + near)["state"] == state
    assert row(role, "objectif", obj=far(900) + near)["state"] == "rate"


@pytest.mark.parametrize("hits,state,cause", [
    ([20000, 21000, 12000, 12000, 0.5, 0.5], "egal", None),
    ([12000, 24000, 12000, 12000, 0.5, 0.5], "rate", None),
    ([12000, 24000, 12000, 12000, 0.3, 0.6], "rate", "absent"),
    ([12000, 24000, 6000, 12000, 0.3, 0.6], "egal", None),                       # moitié moins de dégâts, avec moitié moins d'or
    ([30000, 20000, 12000, 12000, 0.5, 0.5], "tenu", None),
    ([2000, 3900, 6000, 6000, 0.5, 0.5], "muet", None),
    ([None, 20000, 12000, 12000, 0.5, 0.5], "muet", None)])
def test_damage_is_read_against_gold(hits, state, cause):
    r = row(ADC, "poids", hits=hits)
    assert (r["state"], r.get("cause")) == (state, cause)
    readable(ADC.say("poids", r, "Jinx"))


def test_falling_first_explains_low_damage_unless_it_is_already_said():
    deaths = [[900.0 + 60 * i, "mid", 0, 0, int(i < 3)] for i in range(5)]
    low = {"hits": [12000, 24000, 12000, 12000, 0.3, 0.6], "falls": [], "foe_falls": [0], "adv": [], "obj": []}
    told = {"deaths": deaths, "axes": dict(T.digest({})["axes"], survival=[5, 5])}
    r = row(ADC, "poids", told, **low)
    assert r["cause"] == "premier" and len(r["times"]) == 3 and "3 fois, tu tombes avant les autres" in ADC.say("poids", r, "Jinx")
    worse = dict(told, axes=dict(told["axes"], survival=[5, 2]))
    assert row(ADC, "vie", worse, **low)["cause"] == "premier" and row(ADC, "poids", worse, **low)["cause"] == "absent"


@pytest.mark.parametrize("cover,foe,roams,state,cause", [
    ([], 0, [], "tenu", None),
    ([[300, "pres"], [500, "aide"], [600, "base"]], 0, [], "tenu", None),
    ([[300, "loin"]], 0, [], "egal", None),
    ([[300, "loin"], [500, "loin"]], 0, [], "rate", "loin"),
    ([[300, "loin"], [500, "loin"]], 2, [], "egal", None),                       # en face, c'est pareil
    ([[310, "loin"], [510, "loin"]], 1, [[300, "mid", "sans", None, 30, 1], [500, "mid", "sans", None, 30, 1]], "rate", "depart"),
    ([[310, "loin"], [700, "loin"]], 0, [[300, "mid", "sans", None, 30, 1]], "rate", "loin"),
    ([[300, "inconnu"]], 0, [], "muet", None)])
def test_the_adc_left_alone(cover, foe, roams, state, cause):
    r = row(SUPPORT, "adc", cover=cover, foe_cover=[foe], roams=roams)
    assert (r["state"], r.get("cause")) == (state, cause)
    readable(SUPPORT.say("adc", r, "Lulu"))


@pytest.mark.parametrize("vision,wards,state,cause", [
    ([40, 42, 20, 20], [3, 3], "egal", None),
    ([20, 60, 20, 20], [3, 3], "rate", None),
    ([20, 60, 20, 20], [1, 6], "rate", "controle"),
    ([20, 60, 8, 20], [5, 6], "rate", "posees"),
    ([10, 18, 5, 9], [0, 3], "egal", None),                                      # une partie courte : huit points ne disent rien
    ([60, 30, 30, 10], [6, 1], "tenu", None),
    ([None, 30, 30, 10], [6, 1], "muet", None)])
def test_vision_thresholds(vision, wards, state, cause):
    r = row(SUPPORT, "vision", vision=vision, wards=wards)
    assert (r["state"], r.get("cause")) == (state, cause)
    readable(SUPPORT.say("vision", r, "Lulu"))


def test_a_trip_that_leaves_the_adc_alone():
    r = row(SUPPORT, "decale", roams=[[300, "mid", "sans", None, 20, 1], [500, "mid", "sans", None, 20, 1], [700, "top", "sans", None, 20, 0]])
    assert r["cause"] == "adc" and "ton ADC tombe dans la lane pendant ce temps" in SUPPORT.say("decale", r, "Lulu")
    assert row(TOP, "decale", roams=[[300, "mid", "sans", 0, 20, 1], [500, "mid", "sans", 0, 20, 1]])["cause"] == "inconnue"


# ---------------------------------------------------------------- les mots
def drawn(rnd: random.Random, role) -> dict:
    maybe = lambda v, p=0.1: None if rnd.random() < p else v                                                               # noqa: E731
    d = T.drawn(rnd)
    for r in d["mes"]["falls"]:
        r[1] = rnd.choice(role_lane.FALL_BY)
    d["mes"]["roams"] = [r[:3] + [None if role is SUPPORT else r[3], r[4], rnd.randint(0, 1)] for r in d["mes"]["roams"]]
    d["mes"].update(
        hits=[maybe(rnd.randint(0, 60000)), maybe(rnd.randint(0, 60000)), rnd.randint(4000, 20000), rnd.randint(4000, 20000),
              maybe(round(rnd.random(), 2)), maybe(round(rnd.random(), 2))],
        vision=[maybe(rnd.randint(0, 90)), rnd.randint(0, 90), maybe(rnd.randint(0, 50)), rnd.randint(0, 50)],
        wards=[rnd.randint(0, 9), rnd.randint(0, 9)], foe_cover=maybe([maybe(rnd.randint(0, 3))]),
        cover=[[t, rnd.choice(("mort", "inconnu", "pres", "base", "aide", "loin", "loin"))] for t in sorted(rnd.randint(95, 839) for _ in range(rnd.randint(0, 5)))])
    return dict(d, role=role.role)


@pytest.mark.parametrize("role", (TOP, ADC, SUPPORT), ids=lambda r: r.role)
def test_words_over_many_games(role):
    rnd, past, seen = random.Random(6), [], set()
    for _ in range(200):
        d = drawn(rnd, role)
        block = axes.build({}, R.analysis(dict(d)), d, past[-25:], rnd.choice(["", "silver", "diamond"]))
        past.append(d)
        for text in shown(block):
            readable(text, d)
            seen.add(text)
    assert len(seen) > 300 and not [t for t in seen if "mid d'en face" in t or ("jungler" in t and "leur jungler" not in t.lower() and "ton jungler" not in t)]
    assert role is not SUPPORT or not [t for t in seen if "moins de sbires" in t or "tes vagues" in t]


# ---------------------------------------------------------------- des parties entières
WHO = {"TOP": ("Garen", "Darius"), "BOTTOM": ("Jinx", "Caitlyn"), "UTILITY": ("Thresh", "Lulu")}


@pytest.fixture(scope="module", params=[(TOP, 0, 3), (TOP, 1, 9), (ADC, 0, 5), (ADC, 1, 9), (SUPPORT, 0, 3), (SUPPORT, 1, 14)],
                ids=lambda p: "%s-%d" % (p[0].role, p[2]))
def played(request) -> tuple:
    role, side, seed = request.param
    return (role,) + T.play(WHO[role.role][side], seed)


def test_a_whole_game_is_told_from_this_role(played):
    role, who, meta, a = played
    assert a["lanes"][role.role]["measures"]["teams"][a["me"]["team"]]["who"] == who
    told = brief.payload("p", meta, a, [])["brief"]
    assert [s["id"] for s in told["axes"]["ladder"]] == list(role.STEPS)
    for s in told["story"]["slides"]:
        for text in (s["title"], s.get("text")):
            if text:
                readable(text, s["kicker"])
    for text in shown(told["axes"]):
        readable(text)
    for s in a["scenes"]["list"]:
        for text in [s["title"]] + s["read"]:
            readable(text, s["title"])
    d = style.digest(meta, a)
    assert d["role"] == role.role and d["mes"] and style._clean_measures(json.loads(json.dumps(d["mes"])), role) == d["mes"]
