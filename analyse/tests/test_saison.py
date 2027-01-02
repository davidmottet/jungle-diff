"""Les fiches de saison : la bonne fiche pour chaque partie, et un nouveau monstre qui n'attend pas le moteur."""
from __future__ import annotations

import copy

import pytest

import partie
from analyse import geo, releve as reader, run, saison

NEXT = {"depuis": "27.1", "comme": "26.1", "nom": "2027", "camps": {"blue_gromp": {"spawn": 90}, "scuttle_top": None},
        "objectifs": {"Atakhan": None, "Kraken": {"client": "KRAKEN", "nom": "Kraken", "article": "Le kraken", "court": "kraken",
                                                 "fosse": "dragon", "bilan": "Kraken", "poids": 2.0}}}


@pytest.fixture
def two(monkeypatch):
    seasons = saison.build([NEXT, *saison._read()])
    monkeypatch.setattr(saison, "ALL", seasons)
    return seasons


@pytest.mark.parametrize("said,want", [("16.24.123.456", (26, 24)), ("26.24", (26, 24)), ("17.1.1", (27, 1)), (None, None), ("?", None)])
def test_the_game_and_the_patch_notes_count_differently(said, want):
    assert saison.number(said) == want


def test_each_game_gets_the_sheet_of_its_time(two):
    old, new = two
    for version, want in (("16.24.1", old), ("17.1.1", new), ("27.9", new), ("15.3", old), (None, new)):
        assert saison.of(version) is want
    gromp = lambda s: next(c["spawn"] for c in s.camps if c["id"] == "blue_gromp")                # noqa: E731
    assert (gromp(old), gromp(new)) == (67, 90)
    with saison.playing("16.24"):
        assert geo.load_camps() is old.camps
        with saison.playing("17.2"):
            assert geo.load_camps() is new.camps and "scuttle_top" not in {c["id"] for c in new.camps}
            assert geo.camp_by_id("scuttle_top")["nom"] == "Crabe haut"          # un vieux résumé garde ses noms
        assert geo.load_camps() is old.camps


def test_the_page_gets_the_camps_of_the_game(two):
    for version, want in (("16.24.1", two[0]), ("17.1.1", two[1])):
        assert game(version)["camps"] == want.camps


def test_what_left_the_game_keeps_its_name_in_old_games(two):
    with saison.playing("17.1"):
        assert "Atakhan" not in saison.current().objectives and saison.label("Atakhan") == "Atakhan"
        assert saison.weight("Atakhan") == 2.0 and saison.from_client("KRAKEN") == "Kraken" and saison.pit("Kraken")["id"] == "dragon"
    assert set(saison.kinds()) >= {"Dragon", "Baron", "Atakhan", "Kraken"}


def test_every_sheet_is_complete():
    for s in saison.ALL:
        ids = [c["id"] for c in s.camps]
        assert len(ids) == len(set(ids)) and {"dragon", "baron"} <= set(ids)
        for kind, o in s.objectives.items():
            assert o["nom"] and o["article"] and o["bilan"] and o["client"] and (o["fosse"] is None or o["fosse"] in ids), kind
            assert o["stat"] is None or o["stat"] in reader.STATS, kind


def game(version, monster=None):
    doc = partie.releve(partie.LongGame(seed=3, minutes=26.0), client=True)
    doc = copy.deepcopy(doc)
    doc["simulated"], doc["capture"]["game_version"] = False, version
    if monster:
        e = next(e for f in doc["client"]["frames"] for e in f["events"] if e["type"] == "ELITE_MONSTER_KILL")
        e.update(monsterType=monster, monsterSubType="")
    return run.analyse(reader.check(doc))["analysis"]


def test_a_monster_nobody_described_yet_is_still_shown():
    out = game("16.24.1", "SEA_KRAKEN")
    assert "SeaKraken" in {o["type"] for o in out["objectives"]} and not any("erreur" in w for w in out["warnings"])


def test_a_year_without_a_sheet_is_said():
    year = saison.ALL[-1].since[0] + 1
    assert any("saison %d" % (2000 + year) in w for w in game("%d.1.1" % year)["warnings"])
    assert not any("saison" in w for w in game("16.24.1")["warnings"])
