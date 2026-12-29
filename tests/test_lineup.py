"""Les dix joueurs et la conclusion : qui, où, avec quelles preuves — et l'aveu quand rien ne ressort."""
from __future__ import annotations

import json
import re

import pytest

import longgame
from analyse import gamedata, lineup
from jungledebrief import pipeline, rofl, settings
from test_longgame import BAD_TEXT, base, strings      # noqa: F401  (base : fixture)


def run(base, tmp_path, client=True, edit=None, name="s", **kw):      # noqa: F811
    d = str(tmp_path / name)
    game = longgame.write_session(base, d, client=client, **kw)
    if edit:
        an = settings.read_json(d + "/analysis.json")
        edit(an["players"])
        settings.write_json(d + "/analysis.json", an)
    a = pipeline.reanalyse(d)
    assert a["lineup"] is not None, a.get("lineup_error")
    return a, game


def set_me(champion):
    def edit(players):
        for p in players:
            p["me"] = p["champion"] == champion
    return edit


@pytest.mark.parametrize("kw", [dict(seed=s) for s in range(1, 9)] + [
    dict(seed=2, blue_win_rate=0.8), dict(seed=5, blue_win_rate=0.75), dict(seed=3, diver=("blue", 6)),
    dict(seed=8, diver=("red", 6)), dict(seed=4, minutes=12), dict(seed=4, client=False)])
def test_everything_holds_together_on_any_game(base, tmp_path, kw):       # noqa: F811
    a, _game = run(base, tmp_path, **kw)
    L = a["lineup"]
    json.dumps(L)
    assert len(L["players"]) == 10
    for team in ("blue", "red"):
        side, foe = L["teams"][team], L["teams"]["red" if team == "blue" else "blue"]
        assert [s["key"] for s in side["sectors"]] == ["top", "jungle", "mid", "bot"]
        for mine, theirs in zip(side["sectors"], foe["sectors"]):       # ce que l'un perd, l'autre le gagne
            assert mine["points"] == pytest.approx(-theirs["points"], abs=0.02)
            assert mine["gold_end"] is None or mine["gold_end"] == -theirs["gold_end"]
        for d, e in zip(side["duels"], foe["duels"]):
            assert {d["verdict"], e["verdict"]} in ({"good", "bad"}, {"even"})
            assert [(r["a"], r["b"]) for r in d["rows"]] == [(r["b"], r["a"]) for r in e["rows"]]
        verdicts = {s["us"][0]: s["verdict"] for s in side["sectors"] if len(s["us"]) == 1}
        assert all(verdicts.get(d["us"], d["verdict"]) == d["verdict"] for d in side["duels"])
        for s in side["sectors"]:                  # « à ton avantage » ne s'affiche pas à côté d'un retard, ni l'inverse
            assert s["gold_end"] is None or s["verdict"] == "even" or \
                (s["gold_end"] >= -300 if s["verdict"] == "good" else s["gold_end"] <= 300)
        c = side["conclusion"]
        if c["sector"] and c["looking"] == "bad" and (c["confidence"] == "clear" or not c["scenario"]):
            assert next(s for s in side["sectors"] if s["key"] == c["sector"])["verdict"] == "bad"
        assert c["headline"].endswith(".") and c["limits"]
        assert (c["sector"] is None) == (c["confidence"] == "none")
        for item in c["evidence"] + c["against"] + c["you"]:
            assert item["text"] and all(0 <= t <= a["length"] for t in item["times"])
        gold = side["gold_series"]
        if gold:                                   # l'écart de l'équipe est la somme des quatre postes
            total = [sum(gold["roles"][k][i] for k in gold["roles"]) for i in range(len(gold["t"]))]
            assert total[-1] == pytest.approx(sum(s["gold_end"] for s in side["sectors"]), abs=4)
            assert total[-1] == a["story"]["summary"][team]["phases"][-1]["gold"]
    for p in L["players"].values():
        assert all(0 <= d["t"] <= a["length"] for d in p["deaths_list"])
        assert p["kp"] is None or 0 <= p["kp"] <= 1
    for path, text in strings(L):
        if re.search(r"/(headline|sub|text|limits|place|tags|next|label)\b", path):
            assert not BAD_TEXT.search(text), (path, text)


def test_a_support_who_keeps_dying_under_the_enemy_tower_is_found_with_the_proof(base, tmp_path):      # noqa: F811
    a, _ = run(base, tmp_path, seed=3, diver=("blue", 6))
    p = a["lineup"]["players"]["Thresh"]
    assert p["deaths_tower"] == 6 and p["deaths_alone"] == 6
    assert [d["t"] for d in p["deaths_list"] if d["tower"]] == [200.0, 285.0, 370.0, 455.0, 540.0, 625.0]
    c = a["lineup"]["teams"]["blue"]["conclusion"]
    assert c["win"] is False and c["sector"] == "bot" and c["focus"] == ["Thresh"] and c["confidence"] == "clear"
    assert "support (Thresh)" in c["headline"]
    texts = [e["text"] for e in c["evidence"]]
    assert "po de retard" in texts[0]
    assert any("6 fois sous une tourelle adverse" in t for t in texts)
    assert "sorts ratés" in c["limits"]                          # ce qu'on ne sait pas mesurer est dit
    # la conclusion ne s'arrête pas au coéquipier : la part du joueur suivi est chiffrée aussi
    assert any("Ton propre duel" in y["text"] for y in c["you"])
    # vu d'en face, c'est là que la partie s'est gagnée
    assert a["lineup"]["teams"]["red"]["conclusion"]["sector"] == "bot"


def test_the_same_rules_apply_to_the_reader(base, tmp_path):       # noqa: F811
    a, _ = run(base, tmp_path, edit=set_me("Thresh"), seed=3, diver=("blue", 6))
    c = a["lineup"]["teams"]["blue"]["conclusion"]
    assert c["focus"] == ["Thresh"] and "(toi)" in c["headline"]
    assert any(e["text"].startswith("Tu meurs 6 fois sous une tourelle adverse") for e in c["evidence"])
    assert c["next"] and "Tes morts sous tourelle" in c["next"][0]


def test_an_even_game_blames_nobody(base, tmp_path):       # noqa: F811
    a, _ = run(base, tmp_path, seed=7)
    c = a["lineup"]["teams"]["blue"]["conclusion"]
    assert c["confidence"] == "none" and c["focus"] == [] and c["evidence"] == []
    assert "Aucun poste ne sort du lot" in c["headline"]


def test_a_lost_lead_is_told_before_any_player(base, tmp_path):       # noqa: F811
    a, _ = run(base, tmp_path, seed=8, diver=("red", 6))
    c = a["lineup"]["teams"]["blue"]["conclusion"]
    assert c["scenario"]["kind"] == "throw" and c["headline"].startswith("La partie était en main")
    assert c["confidence"] != "clear"
    views = {m["id"]: m["views"]["blue"]["verdict"] for m in a["story"]["moments"]}
    assert c["scenario"]["moments"] and all(views[i] == "bad" for i in c["scenario"]["moments"])


def test_without_gold_the_conclusion_is_only_a_hint(base, tmp_path):       # noqa: F811
    a, _ = run(base, tmp_path, client=False, seed=4, diver=("blue", 6))
    L = a["lineup"]
    c = L["teams"]["blue"]["conclusion"]
    assert c["sector"] == "bot" and c["confidence"] == "shared" and "pas une certitude" in c["sub"]
    assert c["approx"] is True and L["teams"]["blue"]["gold_series"] is None


def test_unknown_roles_are_read_on_the_map_and_the_bot_lane_stays_a_pair(base, tmp_path):       # noqa: F811
    def forget(players):
        for p in players:
            p["position"] = ""
    a, _ = run(base, tmp_path, client=False, edit=forget, seed=4, diver=("blue", 6))
    L = a["lineup"]
    assert L["roles"]["Garen"] == "TOP" and L["roles"]["Ahri"] == "MIDDLE" and L["roles"]["Evelynn"] == "JUNGLE"
    assert L["roles"]["Jinx"] is None and L["roles"]["Thresh"] is None       # rien ne permet de les départager
    bot = L["teams"]["blue"]["sectors"][3]
    assert set(bot["us"]) == {"Jinx", "Thresh"} and bot["players"] == []
    assert "support" not in L["teams"]["blue"]["conclusion"]["headline"]


def test_the_cc_gap_is_marked_as_depending_on_the_champion():
    blank = {"me": False, "deaths_list": [], "team_kills": 10, "kp": 0.5, "gold": 8000, "cs": 30, "deaths": 4,
             "deaths_tower": 0, "deaths_alone": 0, "deaths_first": 0, "damage": 9000, "vision": 40, "protect": 0,
             "damage_objectives": 0}
    a = dict(blank, label="A", cc=10)
    b = dict(blank, label="B", cc=60, protect=9000)
    rows = {r["key"]: r for r in lineup.compare(a, b, "UTILITY", None, None)}
    assert rows["cc"]["points"] > 0 and rows["cc"]["champion"] and rows["protect"]["points"] > 0
    assert rows["damage"]["points"] == 0                                    # un support n'est pas jugé aux dégâts
    assert lineup._sentence(rows["cc"], a, b) == "A : 10 s de contrôle infligé aux adversaires, contre 60 s pour B."
    # un petit écart ne vaut rien
    rows = {r["key"]: r for r in lineup.compare(a, dict(b, cc=14, protect=500, deaths=5), "UTILITY", None, None)}
    assert all(r["points"] == 0 for r in rows.values())


def test_a_tower_that_already_fell_does_not_count(base, tmp_path):       # noqa: F811
    from analyse.story import Ctx
    players = [{"champion": "A", "team": "blue"}, {"champion": "B", "team": "red"}]
    still = {"x": [13800] * 1000, "y": [4500] * 1000}
    tracks = {"A": still, "B": {"x": [500] * 1000, "y": [500] * 1000}}
    deaths = {"A": [{"t": t, "x": 13800, "y": 4500, "exact": True} for t in (300.0, 700.0)], "B": []}
    fell = [{"t": 600.0, "team": "red", "kind": "tower", "lane": "bot", "tier": "outer"}]
    got = lineup.read_deaths(Ctx(players, tracks, 1000, deaths, {}, {"buildings": fell}), [])["A"]
    assert [d["tower"] for d in got] == [True, False] and all(d["alone"] for d in got)


def test_new_end_of_game_numbers_are_read_from_the_replay(tmp_path, monkeypatch):
    raw = {"SKIN": "Taric", "TEAM": "200", "TIME_CCING_OTHERS": "52", "TOTAL_HEAL_ON_TEAMMATES": "7200",
           "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES": "1300", "TOTAL_DAMAGE_SELF_MITIGATED": "30100", "GOLD_EARNED": "8000"}
    p = rofl.parse_metadata({"statsJson": [raw]})["players"][0]
    assert (p["cc_time"], p["heal_team"], p["shield_team"], p["mitigated"]) == (52, 7200, 1300, 30100)
    # une capture faite avec la 0.2 connaît déjà l'or, mais pas ces chiffres : le replay est relu
    path = tmp_path / "x.rofl"
    path.write_bytes(b"")
    monkeypatch.setattr(rofl, "read", lambda _p: {"players": [p]})
    old = [{"champion": "Taric", "team": "red", "gold_spent": 7000, "gold": 8000, "items": [1]}]
    facts = gamedata.collect(str(tmp_path), {"replay": {"path": str(path)}}, old, {}, {})
    assert facts["final"]["Taric"]["heal_team"] == 7200


def test_a_failing_conclusion_leaves_the_rest_of_the_debrief(base, tmp_path, monkeypatch):       # noqa: F811
    monkeypatch.setattr(lineup, "build", lambda *a, **k: 1 / 0)
    d = str(tmp_path / "s")
    longgame.write_session(base, d, seed=1)
    a = pipeline.reanalyse(d)
    assert a["lineup"] is None and a["lineup_error"].startswith("ZeroDivisionError")
    assert a["story"] and a["economy"] and any("La conclusion" in w for w in a["warnings"])
