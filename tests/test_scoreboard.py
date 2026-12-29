"""Le bilan de fin de partie, et la façon dont l'appli te reconnaît parmi les dix joueurs."""
from __future__ import annotations

import json
import re

import pytest

import longgame
from analyse import scoreboard
from jungledebrief import pipeline
from test_lineup import run, set_me
from test_longgame import BAD_TEXT, base, strings      # noqa: F401  (base : fixture)


@pytest.mark.parametrize("kw", [dict(seed=1), dict(seed=2, blue_win_rate=0.8), dict(seed=3, diver=("blue", 6)),
                                dict(seed=4, minutes=12), dict(seed=4, client=False)])
def test_the_report_agrees_with_the_game_and_with_itself(base, tmp_path, kw):       # noqa: F811
    a, _game = run(base, tmp_path, **kw)
    b = a["scoreboard"]
    json.dumps(b)
    assert a.get("scoreboard_error") is None and len(b["players"]) == 10
    blue, red = b["teams"]["blue"], b["teams"]["red"]
    assert (blue["hero"], blue["rival"]) == (red["rival"], red["hero"]) == ("Evelynn", "LeeSin")
    flip = {"a": "b", "b": "a", "even": "even", None: None}
    for mine, theirs in zip(blue["keys"], red["keys"]):
        assert (mine["a"], mine["b"], mine["better"]) == (theirs["b"], theirs["a"], flip[theirs["better"]])
        assert mine["why"]
    for team in ("blue", "red"):
        mates = [p["champion"] for p in a["players"] if p["team"] == team]
        for key in ("kills", "deaths", "gold", "damage_champions"):
            values = [b["players"][c].get(key) for c in mates]
            assert b["totals"][team][key] == (None if None in values else sum(values))
        shares = [b["players"][c]["gold_share"] for c in mates]
        assert None in shares or sum(shares) == pytest.approx(1, abs=0.01)
    for c, p in b["players"].items():                       # mêmes chiffres que dans les duels
        row = a["lineup"]["players"][c]
        assert (p["kills"], p["deaths"], p["kp"]) == (row["kills"], row["deaths"], row["kp"])
        assert p.get("dead_share") is None or 0 <= p["dead_share"] <= 1
    for path, text in strings(b["teams"]):
        if re.search(r"/(text|why|label)\b", path):
            assert not BAD_TEXT.search(text), (path, text)


def test_without_end_stats_nothing_is_made_up(base, tmp_path):                    # noqa: F811
    a, _ = run(base, tmp_path, seed=4, client=False)
    b = a["scoreboard"]
    assert b["complete"] is False and b["teams"]["blue"]["text"] is None
    assert [k["key"] for k in b["teams"]["blue"]["keys"]] == ["time_dead"] and b["teams"]["blue"]["keys"][0]["approx"]
    assert all(p.get("gold") is None and p["gpm"] is None and p["items"] == [] for p in b["players"].values())


def test_the_report_follows_you_out_of_the_jungle(base, tmp_path):               # noqa: F811
    a, _ = run(base, tmp_path, edit=set_me("Thresh"), seed=1)
    side = a["scoreboard"]["teams"]["blue"]
    assert (side["hero"], side["rival"], side["jungle"]) == ("Thresh", "Lulu", False)
    assert [k["key"] for k in side["keys"]] == scoreboard.KEYS_OTHER
    assert "camps" not in " ".join(k["why"] for k in side["keys"]) and "jungler" not in json.dumps(side["keys"])


def test_who_is_ahead():
    side = scoreboard._side
    assert side("gold", 10000, 9000) == "a" and side("gold", 9000, 10000) == "b"
    assert side("gold", 10000, 9600) == "even" and side("deaths", 3, 3) == "even"
    assert side("deaths", 2, 6) == "a" and side("time_dead", 200, 60) == "b"       # le moins, c'est le mieux
    assert side("damage_taken", 30000, 10000) is None and side("gold", None, 9000) is None


def test_a_failing_report_leaves_the_rest_of_the_debrief(base, tmp_path, monkeypatch):       # noqa: F811
    d = str(tmp_path / "s")
    longgame.write_session(base, d, seed=1)
    monkeypatch.setattr(scoreboard, "build", lambda *a, **k: 1 / 0)
    a = pipeline.reanalyse(d)
    assert a["scoreboard"] is None and a["scoreboard_error"].startswith("ZeroDivisionError")
    assert a["lineup"] and a["story"] and any("bilan" in w.lower() for w in a["warnings"])


def test_you_are_recognised_by_your_name_with_or_without_the_tag():
    players = [{"name": "Moi Même#EUW"}, {"name": "Autre#EUW"}, {"name": "Double#1"}, {"name": "Double#2"}, {"name": ""}]
    find = lambda pseudo: pipeline.find_me(players, pseudo)               # noqa: E731
    assert find("moi même") is find("MoiMême#euw") is find("Moi Même#EUW") is players[0]
    assert find("Moi Même#NA") is None and find("Double#2") is players[3]
    assert find("Double") is None                                         # deux possibles : on ne devine pas
    assert find("") is None and find(None) is None and find("#EUW") is None
