"""L'avance : ce qu'on en dit, sur des parties écrites à la main dont on connaît la réponse."""
from __future__ import annotations

import json

import pytest

import partie
from analyse import avance
from scenarios import DRAGON, ME, Scene, camp, clear

THEIRS = clear(90, "red") + clear(330, "red") + clear(570, "red")
TOP = (1600.0, 12300.0)
DOUBLE = [(610, "Darius", ME, (), TOP), (620, "Zed", ME, (), TOP)]
START = clear(90) + [(598, 626, TOP)]


def ramp(*points):
    """Une avance d'or qui passe par ces points (minute, po), en ligne droite entre deux."""
    def lead(m):
        for (a, x), (b, y) in zip(points, points[1:]):
            if a <= m <= b:
                return x + (y - x) * (m - a) / (b - a)
        return points[-1][1] if m > points[-1][0] else points[0][1]
    return lead


def _row(out, kind="double"):
    return next(g for g in out["list"] if g["from"] == kind)


def test_a_double_kill_then_camps_is_built_upon():
    out = Scene(me=START + clear(650), rival=THEIRS, kills=DOUBLE, lead=ramp((0, 0), (10, 0), (11, 600), (14, 1300))).advantage()
    g = _row(out)
    assert g["verdict"] == "creuse" and g["cause"] is None and g["delta"] >= avance.MOVE and g["label"] == "doublé en haut"
    assert g["camps"]["done"] >= 4 and any(r["kind"] == "camp" for r in g["took"])
    assert out["counts"] == {"all": 1, "creuse": 1, "garde": 0, "rendu": 0, "inconnu": 0}


@pytest.mark.parametrize("gold,cause", [(1200, "mort_or"), (400, "mort")])
def test_dying_after_a_double_kill_gives_it_back(gold, cause):
    kills = DOUBLE + [(720, ME, "Caitlyn", (), (7500.0, 7300.0))]
    out = Scene(me=START + [(650, 719, (7500, 7300))], rival=THEIRS, kills=kills, pocket=lambda i: gold,
                lead=ramp((0, 0), (10, 0), (11, 700), (12, 700), (14, 200))).advantage()
    g = _row(out)
    assert g["verdict"] == "rendu" and g["cause"] == cause
    assert any(r["kind"] == "death" and r["t"] == 720 for r in g["left"])


def test_a_lead_that_melts_without_a_death_is_blamed_on_the_missing_camps():
    """Le cas d'une vraie partie : personne ne te tue, tu ne fais plus tes camps, et l'avance s'en va."""
    out = Scene(minutes=20, me=START + [(700, 1200, (5600, 8700))], rival=THEIRS + clear(800, "red") + clear(1000, "red"),
                kills=DOUBLE, lead=ramp((0, 0), (10, 0), (12, 1400), (17, 300), (20, -300)),
                jungle_cs=lambda i: (min(i, 12) * 6 + max(0, i - 12), 6 * i)).advantage()
    d = out["descent"]
    assert (out["peak"]["t"], out["peak"]["gold"]) == (720, 1400) and d["deaths"] == 0 and d["cause"] == "camps"
    assert d["gold1"] <= 700 and d["cs"]["me"] < d["cs"]["rival"] and d["per_min"]["me"] < d["per_min"]["rival"]
    assert [p["state"] for p in out["phases"]] == ["egal", "devant", "egal"] and out["phases"][-1]["move"] == "perdue"


def test_a_faster_first_clear_is_an_advantage_and_what_follows_is_told():
    dry = [(260, 280, TOP), (310, 330, (6900.0, 7100.0))]
    out = Scene(me=clear(90, stay=11) + dry, rival=clear(90, "red", stay=16), lead=ramp((0, 0), (3, 100), (7, -500))).advantage()
    g = _row(out, "clear")
    assert g["verdict"] == "rendu" and g["cause"] == "ganks_sans" and "mort" not in g["causes"]


@pytest.mark.parametrize("end,verdict", [(-120, "rendu"), (30, "garde")])
def test_falling_behind_gives_it_back_even_by_a_little(end, verdict):
    """Comme dans une vraie partie : 220 po devant après le premier tour, 120 derrière trois minutes plus tard."""
    out = Scene(me=clear(90, stay=11), rival=clear(90, "red", stay=16), lead=ramp((0, 0), (3, 220), (6, end))).advantage()
    assert _row(out, "clear")["verdict"] == verdict


def test_you_lead_while_your_team_does_not():
    lead = ramp((0, 0), (10, 0), (12, 1200), (16, 1200))
    out = Scene(me=START + clear(650), rival=THEIRS, kills=DOUBLE, lead=lead, team_lead=lambda i: 100).advantage()
    assert out["peak"]["carry"] and out["peak"]["team_state"] == "egalite"
    out = Scene(me=START + clear(650), rival=THEIRS, kills=DOUBLE, lead=lead, team_lead=lambda i: 3000).advantage()
    assert not out["peak"]["carry"] and out["peak"]["team_state"] == "devant"


def test_an_even_game_has_no_advantage():
    out = Scene(me=clear(90), rival=clear(90, "red")).advantage()
    assert out["list"] == [] and out["peak"] is None and out["descent"] is None and out["counts"]["all"] == 0
    assert [p["state"] for p in out["phases"]] == ["egal"]


def test_farm_alone_is_an_advantage():
    out = Scene(me=clear(90), rival=clear(90, "red"), lead=ramp((0, 0), (6, 0), (9, 600), (16, 600))).advantage()
    assert [g["from"] for g in out["list"]] == ["farm"]


def test_without_gold_the_facts_speak_alone():
    out = Scene(me=START + clear(650), rival=THEIRS, kills=DOUBLE, gold=False).advantage()
    assert (out["source"], out["why"]) == ("events", "sans_or") and out["series"] is out["peak"] is out["descent"] is None
    assert _row(out)["verdict"] == "garde" and _row(out)["delta"] is None
    dead = DOUBLE + [(720, ME, "Caitlyn", (), (7500.0, 7300.0))]
    assert _row(Scene(me=START + [(650, 719, (7500, 7300))], rival=THEIRS, kills=dead, gold=False).advantage())["verdict"] == "rendu"
    out = Scene(me=START, rival=THEIRS, gold=False, events=False).advantage()
    assert (out["source"], out["why"], out["list"]) == ("none", "sans_evenements", [])


def test_a_double_kill_with_nothing_taken_is_named():
    out = Scene(me=START + [(640, 960, (5600, 8700))], rival=THEIRS, kills=DOUBLE, jungle_cs=lambda i: (6 * i, 6 * i),
                lead=ramp((0, 0), (10, 0), (11, 700), (14, 100))).advantage()
    assert _row(out)["cause"] == "rien_pris"
    taken = Scene(me=START + [(640, 960, (5600, 8700))], rival=THEIRS, kills=DOUBLE, lead=ramp((0, 0), (10, 0), (11, 700), (14, 100)),
                  objectives=[(680, "Dragon", "blue", "Jinx")]).advantage()
    assert "rien_pris" not in _row(taken)["causes"]


def test_a_double_kill_before_the_first_dragon_is_not_blamed_for_taking_nothing():
    early = [(156, "Darius", ME, (), TOP), (160, "Zed", ME, (), TOP)]
    out = Scene(me=[(90, 104, (3821, 7901)), (140, 165, TOP), (180, 960, (5600, 8700))], rival=THEIRS, kills=early,
                lead=ramp((0, 0), (2, 0), (3, 700), (6, 100))).advantage()
    rows = [r for r in out["list"] if r["from"] == "double"]
    assert rows and all("rien_pris" not in r["causes"] for r in rows)


def test_a_kill_that_costs_your_life_is_never_built_upon():
    kills = DOUBLE + [(622, ME, "Caitlyn", (), TOP)]
    out = Scene(me=START, rival=THEIRS, kills=kills, lead=ramp((0, 0), (10, 0), (11, 600), (14, 1300))).advantage()
    assert _row(out)["costly"] and _row(out)["verdict"] == "garde"


def test_an_objective_you_are_part_of_counts():
    pit = (DRAGON[0] - 500, DRAGON[1] - 500)
    out = Scene(me=clear(90) + [(540, 610, pit)], rival=THEIRS, objectives=[(600, "Dragon", "blue", ME)]).advantage()
    assert [(g["from"], g["label"]) for g in out["list"]] == [("objectif", "dragon")]
    out = Scene(me=clear(90) + [(540, 960, camp("wolves"))], rival=THEIRS, objectives=[(600, "Dragon", "blue", "Jinx")]).advantage()
    assert out["list"] == []


def test_a_cause_is_always_a_dated_fact():
    """Jamais une cause sans verdict « rendu », ni sans fait à montrer."""
    for seed in range(10):
        a = partie.full(partie.releve(partie.LongGame(seed=seed, minutes=30)))["analysis"]
        for team in a["advantage"]["teams"].values():
            json.dumps(team, allow_nan=False)
            assert team["counts"]["all"] == len(team["list"]) == sum(v for k, v in team["counts"].items() if k != "all")
            for g in team["list"]:
                assert g["verdict"] == "rendu" or g["cause"] is None
                assert g["cause"] is None or g["cause"] in avance.CAUSES
                if (g["cause"] or "").startswith("mort"):
                    assert any(r["kind"] == "death" for r in g["left"])
