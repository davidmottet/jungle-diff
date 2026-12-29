"""Le bilan de fin de partie."""
from __future__ import annotations

import json
import re

import pytest

import partie
from analyse import scoreboard
from test_lineup import run
from test_longgame import BAD_TEXT, strings


@pytest.mark.parametrize("kw", [dict(seed=1), dict(seed=2, blue_win_rate=0.8), dict(seed=3, diver=("blue", 6)),
                                dict(seed=4, minutes=12), dict(seed=4, client=False)])
def test_the_report_agrees_with_the_game_and_with_itself(kw):
    a, _game = run(**kw)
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


def test_without_end_stats_nothing_is_made_up():
    a, _ = run(seed=4, client=False)
    b = a["scoreboard"]
    assert b["complete"] is False and b["teams"]["blue"]["text"] is None
    assert [k["key"] for k in b["teams"]["blue"]["keys"]] == ["time_dead"] and b["teams"]["blue"]["keys"][0]["approx"]
    assert all(p.get("gold") is None and p["gpm"] is None and p["items"] == [] for p in b["players"].values())


def test_the_report_follows_you_out_of_the_jungle():
    a, _ = run(me="Thresh", seed=1)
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


def test_a_failing_report_leaves_the_rest_of_the_debrief(monkeypatch):
    monkeypatch.setattr(scoreboard, "build", lambda *a, **k: 1 / 0)
    a = partie.debrief(partie.LongGame(seed=1))
    assert a["scoreboard"] is None and a["scoreboard_error"].startswith("ZeroDivisionError")
    assert a["lineup"] and a["story"] and any("bilan" in w.lower() for w in a["warnings"])
