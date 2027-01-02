"""Les scènes : chaque instant cité a la sienne, au bon endroit, et un bloc absent n'en retire que les siennes."""
from __future__ import annotations

import copy
import json

import pytest
from partie import LongGame, full, releve
from scenarios import ME, RIVAL, Scene, camp, clear
from test_conseils import readable

from analyse import axes, scenes, story, style
from analyse.roles import JUNGLE, commun

TOP = (2600, 11800)


def analysed(s: Scene) -> dict:
    """L'analyse d'une partie écrite à la main, avec ce que les scènes et les axes lisent."""
    out = s.run()
    told = story.build(s.players, s.tracks, s.length, out["deaths"], out["junglers"], s.facts, {"champion": ME, "team": "blue"})
    return dict(out, me={"champion": ME, "team": "blue"}, players=s.players, length=s.length, story=told)


def built(s: Scene) -> dict:
    return scenes.build(analysed(s), s.tracks)


@pytest.fixture(scope="module")
def game() -> tuple[dict, dict]:
    doc = full(releve(LongGame(seed=3, minutes=28)))
    return doc["analysis"], doc["tracks"]


def everything() -> Scene:
    """Un premier tour, un doublé, deux dragons perdus, une mort, un passage en lane."""
    mine = clear(90) + [(330, 350, TOP), (520, 560, camp("krugs"))]
    theirs = clear(90, "red", stay=17) + [(330, 420, camp("krugs", "red"))]
    return Scene(20, me=mine, rival=theirs, lead=lambda i: 1200 - abs(i - 8) * 250, team_lead=lambda i: -300 * i,
                 kills=[(345, "Darius", ME, (), TOP), (700, ME, RIVAL, ("Zed",), camp("krugs")),
                        (704, "Jinx", RIVAL, (), camp("krugs"))],
                 objectives=[(715, "Dragon", "red", RIVAL), (1100, "Baron", "red", RIVAL)])


def test_form_of_every_scene(game):
    a, tracks = game
    for block, length, own in ((scenes.build(a, tracks), a["length"], tracks), (built(everything()), 1200, everything().tracks)):
        rows = block["list"]
        json.dumps(block)
        assert rows and len(rows) <= scenes.MOST
        assert [r["t"] for r in rows] == sorted(r["t"] for r in rows)
        assert len({r["id"] for r in rows}) == len(rows)
        for r in rows:
            assert set(r) == {"id", "t", "from", "to", "kind", "tone", "weight", "title", "read", "paths", "stops", "marks",
                              "moment", "steps", "tab", "also"}
            assert r["kind"] in ("clear", "gank", "derriere", "objectif", "mort", "avance", "pic", "combat", "creux", "invasion")
            assert r["tone"] in ("good", "bad", "even") and len(r["read"]) <= 3
            assert 0 <= r["from"] <= r["t"] <= r["to"] <= length + 1, r
            assert set(r["paths"]) <= set(own) and [s["n"] for s in r["stops"]] == list(range(1, len(r["stops"]) + 1))
            for text in [r["title"]] + r["read"]:
                readable(text, r)
                assert len(text.split()) <= scenes.READ_WORDS


def test_every_key_moment_has_its_scene(game):
    a, tracks = game
    held = {r["moment"] for r in scenes.build(a, tracks)["list"]}
    assert {m["id"] for m in a["story"]["moments"]} <= held


def test_the_moments_of_the_axis_lead_to_a_scene():
    s = everything()
    a = analysed(s)
    a["scenes"] = scenes.build(a, s.tracks)
    ids = {r["id"]: r for r in a["scenes"]["list"]}
    assert {"clear", "pic"} <= set(ids)
    m = a["measures"]["teams"]["blue"]
    v = a["advantage"]["teams"]["blue"]
    for kind, times in (("ganks", [g["t0"] for g in m["ganks"]]), ("objectif", [o["t"] for o in m["objectives"]]),
                        ("vie", [d["t"] for d in m["deaths"]]), ("avance", [g["t1"] for g in v["list"]])):
        assert times, kind
        for t in times:
            name = {"ganks": "gank", "objectif": "objectif", "vie": "mort", "avance": "avantage"}[kind]
            found = JUNGLE.scene(a, kind, {"t": t, "kind": name})
            assert found and abs(ids[found]["t"] - t) <= commun.SCENE_NEAR
            assert kind in ids[found]["steps"]


def test_first_clear_names_who_ends_first():
    s = Scene(16, me=clear(90), rival=clear(90, "red", stay=20), lead=lambda i: 0)
    row = next(r for r in built(s)["list"] if r["id"] == "clear")
    gap = s.measures()["clear"]["gap"]
    assert gap < -15 and row["tone"] == "good"
    assert row["title"].endswith("environ %d s avant %s" % (-gap, RIVAL))
    assert [x["n"] for x in row["stops"]] == [1, 2, 3, 4, 5, 6]


def test_an_unseen_rival_is_never_described():
    s = Scene(16, me=clear(90), rival=[], lead=lambda i: 0, hidden=[(RIVAL, 0, 960)])
    row = next(r for r in built(s)["list"] if r["id"] == "clear")
    assert RIVAL not in row["title"] + " ".join(row["read"]) and row["tone"] == "even"


def test_two_scenes_at_the_same_place_become_one():
    one = {"id": "g0", "t": 300, "kind": "gank", "weight": 1.0, "place": (1000, 1000), "read": ["a", "b"], "steps": ["ganks"],
           "moment": None}
    two = dict(one, id="d0", t=314, kind="mort", weight=2.0, place=(1000, 3400), read=["c", "a", "d"], steps=["vie"])
    (row,) = scenes._merge([one, two])
    assert (row["id"], row["also"], row["read"], row["steps"]) == ("d0", ["g0"], ["c", "a", "d"], ["vie", "ganks"])
    assert len(scenes._merge([one, dict(two, t=315)])) == 2                       # 15 s : deux instants
    assert len(scenes._merge([one, dict(two, place=(1000, 3600))])) == 2          # trop loin
    assert len(scenes._merge([one, dict(two, place=None)])) == 2                  # lieu inconnu : on ne suppose rien
    assert len(scenes._merge([one, dict(two, kind="pic", id="pic")])) == 2
    three = [dict(one, id="m1", kind="combat", moment=1), two, dict(two, id="m2", kind="combat", moment=2, weight=0.1)]
    assert {r["moment"] for r in scenes._merge(three)} == {1, 2}                  # deux moments clés ne se mangent jamais


def test_too_many_scenes_keep_the_key_ones():
    row = {"kind": "mort", "tone": "bad", "read": [], "steps": [], "moment": None, "place": None, "also": []}
    rows = [dict(row, id="d%d" % i, t=100 * i, weight=5.0) for i in range(scenes.MOST + 20)] + [
        dict(row, id="m0", kind="combat", t=50, weight=0.1, moment=0), dict(row, id="clear", kind="clear", t=210, weight=0.1)]
    kept = [r["id"] for r in scenes._keep(rows)]
    assert len(kept) == scenes.MOST and {"m0", "clear"} <= set(kept)


@pytest.mark.parametrize("block", ["measures", "advantage", "story", "teams", "junglers", "players", "me"])
def test_a_missing_block_only_removes_its_scenes(game, block):
    a, tracks = game
    whole = {r["id"][0] for r in scenes.build(a, tracks)["list"]}
    for value in (None, {}, [], 3):
        less = {r["id"][0] for r in scenes.build(dict(a, **{block: value}), tracks)["list"]}
        if block == "story":
            assert less and "m" not in less
        if block == "advantage":
            assert "m" in less and less <= whole
    assert scenes.build({}, None)["list"] == []


def test_broken_rows_never_raise(game):
    a, tracks = game
    for key in a["measures"]["teams"]["blue"]:
        b = copy.deepcopy(a)
        for value in (None, [None], [{}], 3, {"me": None}):
            b["measures"]["teams"]["blue"][key] = value
            scenes.build(b, tracks)
    assert scenes.build(a, {})["list"]


def test_from_the_reading_to_the_axis(game):
    """D'un bout à l'autre sur une partie fabriquée : le résumé gardé, l'axe et des scènes qui existent."""
    a, tracks = game
    a = dict(a, scenes=scenes.build(a, tracks))
    meta = full(releve(LongGame(seed=3, minutes=28)))["meta"]
    d = style._clean(style.digest(meta, a))
    block = axes.build(meta, a, d, [], "")
    ids = {r["id"] for r in a["scenes"]["list"]}
    if d["jungle"]:
        assert block["main"] or block["reason"]
    for axis in (block["main"], block["second"]):
        for m in axis["moments"] if axis else []:
            assert m["scene"] is None or m["scene"] in ids


def test_a_lost_objective_says_where_you_were():
    row = next(r for r in built(everything())["list"] if abs(r["t"] - 715) <= 15 and "objectif" in r["steps"])
    assert row["tone"] == "bad" and "Tu attendais de réapparaître." in row["read"]
