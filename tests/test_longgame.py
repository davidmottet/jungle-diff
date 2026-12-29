"""Robustesse de l'analyse sur de longues parties synthétiques (voir tests/longgame.py) : rien ne casse,
tout se tient, et les phrases sont propres, quelle que soit la partie tirée au hasard."""
from __future__ import annotations

import json
import os
import re

import pytest

import longgame
from jungledebrief import pipeline, settings, sim


@pytest.fixture
def base(tmp_path):
    """Le minimum qu'une capture analysée contient : les joueurs, et de quoi situer la minimap."""
    d = tmp_path / "base"
    d.mkdir()
    game = sim.SimGame()
    players = [{"champion": p["champion"], "name": p["name"], "team": p["team"], "position": p["position"],
                "me": p["me"]} for p in game.players]
    settings.write_json(str(d / "analysis.json"), {"players": players, "calibration": {"quality": 0.9}})
    settings.write_json(str(d / "meta.json"), {"created": "20261227-120000", "simulated": True})
    return str(d)


def strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings(v, path + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from strings(v, path + "/" + str(i))


BAD_TEXT = re.compile(r"None|nan\b|%[sd]|  | \.| ,|\(\)|\bde le\b|\bde les\b|\bà le\b|\bà les\b|\bque [AEIOUYaeiouyÉé]")


def check_debrief(a: dict, game) -> None:
    json.dumps(a)                                              # tout doit pouvoir s'écrire dans le fichier
    story, length = a["story"], a["length"]
    moments = story["moments"]
    assert [m["t0"] for m in moments] == sorted(m["t0"] for m in moments)
    assert [m["id"] for m in moments] == list(range(len(moments)))
    for m in moments:
        blue, red = m["views"]["blue"], m["views"]["red"]
        assert blue["swing"] == -red["swing"]
        assert {blue["verdict"], red["verdict"]} in ({"good", "bad"}, {"even"})
        assert 0 <= m["t0"] <= m["t1"] <= m["t_end"] <= length + 1
        assert m["marks"], m
        for k in m["marks"]:
            assert 0 <= k["t"] <= length + 1 and k["kind"] in ("death", "objective", "building")
            assert k["x"] is None or (-200 <= k["x"] <= 15200 and -200 <= k["y"] <= 15200)
        for v in (blue, red):
            assert v["title"] and v["events"] and v["case"] is not None
            if v["verdict"] == "bad":
                assert v["question"] == "Est-ce que tu pouvais y faire quelque chose ?"
                assert v["answer"] and v["agency"] in ("toi", "partie", "peu", "avant", "inconnu")
            elif v["verdict"] == "good":
                assert v["question"] == "Qu'est-ce qui a marché ?" and v["answer"] and v["agency"] is None
            if v["ref"] is not None:
                assert 0 <= v["ref"] < len(moments) and v["ref"] != m["id"]
    for team in ("blue", "red"):
        s = story["summary"][team]
        assert sum(s["counts"].values()) == len(moments)
        assert all(moments[i]["views"][team]["verdict"] == "bad" for i in s["worst"]) and len(s["worst"]) <= 3
        assert all(moments[i]["views"][team]["verdict"] == "good" for i in s["best"]) and len(s["best"]) <= 3
        assert [p["label"] for p in s["phases"]][0].startswith("Début de partie")
        assert sum(p["won"] for p in s["phases"]) == s["counts"]["good"]
        assert sum(p["lost"] for p in s["phases"]) == s["counts"]["bad"]
        for line in s["lines"]:
            assert line["type"] in ("bad", "good", "chain", "rival") and all(0 <= t <= length for t in line["times"])
        eco = a["economy"][team]
        for series in list(eco["lead"].values()) + list(eco["duel"].values()):
            assert series["t"] == sorted(series["t"]) and series["t"][-1] <= length + 61
            for key in ("v", "hero", "rival"):
                assert key not in series or len(series[key]) == len(series["t"])
        assert [c["t"] for c in eco["checkpoints"]] == sorted(c["t"] for c in eco["checkpoints"])
        for note in eco["notes"]:
            assert note["t"] is None or 0 <= note["t"] <= length
    # chaque mort de la partie appartient à un moment, et à un seul
    if game is not None and a["sources"]["client"]:
        assert sum(sum(m["kills"].values()) for m in moments) == len(game.kills)
        deaths = sorted((k["t"], k["champion"]) for m in moments for k in m["marks"] if k["kind"] == "death")
        assert deaths == sorted((float(k["t"]), k["victim"]) for k in game.kills)
        taken = sorted(round(k["t"]) for m in moments for k in m["marks"] if k["kind"] != "death")
        assert taken == sorted(round(e["t"]) for e in game.objectives + game.buildings)
    for path, text in strings({"story": story, "economy": a["economy"]}):
        if path.endswith(("/kind", "/type", "/zone", "/case", "/agency", "/verdict", "/side", "/team", "/hero",
                          "/rival", "/champion", "/key", "/unit")) or "/present/" in path:
            continue
        assert not BAD_TEXT.search(text), (path, text)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_long_games_with_the_client_timeline(base, tmp_path, seed):
    d = str(tmp_path / "long")
    game = longgame.write_session(base, d, seed=seed, minutes=24 + 3 * seed, blue_win_rate=0.2 + 0.1 * seed)
    a = pipeline.reanalyse(d)
    assert a["sources"]["client"] is True and a["exact_deaths"] is True and a["length"] == game.length
    assert len(a["story"]["moments"]) >= 5
    check_debrief(a, game)
    eco = a["economy"]["blue"]
    assert {"gold", "kills"} <= set(eco["lead"]) and {"gold", "cs", "xp"} <= set(eco["duel"])
    assert eco["items"]["hero"]["trips"] and eco["items"]["rival"]["trips"]
    assert a["story"]["summary"]["blue"]["headline"].split(" de ")[0] in ("Victoire", "Défaite")
    assert a["story"]["summary"]["blue"]["win"] is not a["story"]["summary"]["red"]["win"]


@pytest.mark.parametrize("seed", [7, 8, 9])
def test_long_games_from_the_minimap_alone(base, tmp_path, seed):
    d = str(tmp_path / "long")
    game = longgame.write_session(base, d, seed=seed, minutes=28, client=False)
    a = pipeline.reanalyse(d)
    assert a["sources"]["client"] is False and a["exact_deaths"] is False
    assert a["sources"]["objectives"] is None and a["sources"]["gold"] is False
    check_debrief(a, None)
    moments = a["story"]["moments"]
    assert len(moments) >= 5 and all(m["kind"] == "fight" and not m["exact"] for m in moments)
    # les morts déduites de la minimap retrouvent la plupart des vraies (à quelques secondes près)
    seen = [(k["t"], k["champion"]) for m in moments for k in m["marks"]]
    found = sum(1 for k in game.kills if any(c == k["victim"] and abs(t - k["t"]) <= 12 for t, c in seen))
    assert found >= 0.8 * len(game.kills), (found, len(game.kills))
    assert len(seen) <= 1.25 * len(game.kills)
    assert a["story"]["summary"]["blue"]["headline"].startswith("Partie de 28:00.")
    assert set(a["economy"]["blue"]["lead"]) == {"kills"}


def test_the_client_clock_is_put_back_on_the_replay_clock(base, tmp_path):
    d = str(tmp_path / "long")
    game = longgame.write_session(base, d, seed=3, minutes=26)
    path = os.path.join(d, "client_timeline.json")
    timeline = settings.read_json(path)
    for frame in timeline["frames"]:
        for e in frame.get("events") or []:
            e["timestamp"] += 9000                       # le client compte 9 secondes de plus que le replay
    settings.write_json(path, timeline)
    logs = []
    a = pipeline.reanalyse(d, log=logs.append)
    facts = settings.read_json(os.path.join(d, "facts.json"))
    # Le repère, ce sont les morts déduites de la minimap : l'écart est retrouvé à une seconde près.
    assert abs(facts["offset"] + 9.0) <= 1.0 and any("décalées" in line for line in logs)
    got = sorted(k["t"] for k in facts["kills"])
    assert len(got) == len(game.kills)
    assert all(abs(a - b) <= 1.5 for a, b in zip(got, sorted(float(k["t"]) for k in game.kills)))
    check_debrief(a, None)


def test_following_a_laner_instead_of_the_jungler(base, tmp_path):
    d = str(tmp_path / "long")
    game = longgame.write_session(base, d, seed=2, minutes=25)
    analysis = settings.read_json(os.path.join(d, "analysis.json"))
    for p in analysis["players"]:
        p["me"] = p["champion"] == "Ahri"
    settings.write_json(os.path.join(d, "analysis.json"), analysis)
    a = pipeline.reanalyse(d)
    assert a["me"] == {"champion": "Ahri", "team": "blue", "source": "name"}
    assert a["story"]["heroes"] == {"blue": "Ahri", "red": "LeeSin"}
    assert a["economy"]["blue"]["hero"] == "Ahri" and a["economy"]["blue"]["rival"] == "LeeSin"
    check_debrief(a, game)
    assert settings.read_json(os.path.join(d, "meta.json"))["summary"]["champion"] == "Ahri"


def test_analysis_of_a_long_game_stays_fast(base, tmp_path):
    import time
    d = str(tmp_path / "long")
    longgame.write_session(base, d, seed=11, minutes=45)
    t0 = time.time()
    a = pipeline.reanalyse(d)
    assert time.time() - t0 < 8.0, "ré-analyse trop lente"
    assert a["length"] == 2700.0 and [p["label"][:3] for p in a["story"]["summary"]["blue"]["phases"]] == ["Déb", "Mil", "Fin"]


def test_a_capture_cut_short_keeps_the_figures_of_the_whole_game(base, tmp_path):
    """La partie d'après a commencé pendant l'enregistrement : le client, lui, connaît toute la partie."""
    whole, cut = str(tmp_path / "entiere"), str(tmp_path / "coupee")
    longgame.write_session(base, whole, seed=5, minutes=30, blue_win_rate=0.4)
    longgame.write_session(base, cut, seed=5, minutes=30, blue_win_rate=0.4)
    last = 14 * 60
    tracks = settings.read_json(os.path.join(cut, "tracks.json"))
    tracks["length"] = float(last)
    for track in tracks["champions"].values():
        for key in track:
            track[key] = track[key][:last]
    settings.write_json(os.path.join(cut, "tracks.json"), tracks)
    meta = settings.read_json(os.path.join(cut, "meta.json"))
    settings.write_json(os.path.join(cut, "meta.json"), dict(meta, length=float(last), captured_until=float(last),
                                                             interrupted="game"))
    a, b = pipeline.reanalyse(whole), pipeline.reanalyse(cut)
    assert "whole" not in a and b["whole"]["length"] == 1800.0 and b["length"] == last
    assert b["whole"]["lead"]["t"][-1] == 1800.0 and b["exact_deaths"] is True
    assert b["story"]["moments"] and all(m["t0"] <= last for m in b["story"]["moments"])
    check_debrief(b, None)
    # par minute, sur la durée de la partie : les mêmes chiffres que si tout avait été filmé
    figures = lambda x: [(r["key"], r["a"], r["b"]) for t in ("blue", "red")                              # noqa: E731
                         for g in x["scoreboard"]["teams"][t]["groups"] for r in g["rows"] if "min" in r["key"]]
    assert figures(a) and figures(a) == figures(b)
