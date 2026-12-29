from __future__ import annotations

import json

import pytest

from simulation import make_rofl
from jungledebrief import pipeline, rofl


def test_reads_metadata(tmp_path):
    meta = rofl.read(make_rofl(tmp_path / "partie.rofl"))
    assert abs(meta["game_length"] - 1777.0) < 0.01
    assert meta["game_version"].startswith("16.24")
    players = meta["players"]
    assert len(players) == 10
    assert [p["team"] for p in players] == ["blue"] * 5 + ["red"] * 5
    me = players[1]
    assert (me["name"], me["champion"], me["position"]) == ("Moi", "Volibear", "JUNGLE")
    assert me["win"] is True and players[6]["win"] is False
    assert (me["kills"], me["deaths"], me["assists"]) == (1, 2, 2)


def test_key_case_does_not_matter(tmp_path):
    meta = rofl.read(make_rofl(tmp_path / "partie.rofl", lower_keys=True))
    assert [p["champion"] for p in meta["players"]][:2] == ["Garen", "Volibear"]
    assert meta["players"][6]["position"] == "JUNGLE"


def test_unreadable_file(tmp_path):
    path = tmp_path / "vide.rofl"
    path.write_bytes(b"RIOT" + bytes(5000))
    with pytest.raises(rofl.RoflError):
        rofl.read(str(path))


@pytest.mark.parametrize("as_text", [True, False])
def test_a_file_with_too_many_players_is_refused(tmp_path, as_text):
    """Un petit fichier reçu d'ailleurs ne doit ni remplir la mémoire, ni bloquer l'accueil."""
    stats = [{}] * 200_000
    path = tmp_path / "piege.rofl"
    path.write_bytes(b"RIOT" + json.dumps(
        {"gameLength": 1_800_000, "statsJson": json.dumps(stats) if as_text else stats}).encode())
    with pytest.raises(rofl.RoflError, match="trop de joueurs"):
        rofl.read(str(path))


def test_hostile_values_stay_small():
    raw = {"RIOT_ID_GAME_NAME": "x" * 100_000, "SKIN": "y" * 100_000, "LEVEL": "9" * 500}
    p = rofl.parse_metadata({"statsJson": [raw] * 10})["players"][0]
    assert len(p["name"]) == rofl.MAX_NAME and len(p["champion"]) == rofl.MAX_NAME and p["level"] is None


def test_you_are_recognised_by_your_name_with_or_without_the_tag():
    players = [{"name": "Moi Même#EUW"}, {"name": "Autre#EUW"}, {"name": "Double#1"}, {"name": "Double#2"}, {"name": ""}]
    find = lambda pseudo: pipeline.find_me(players, pseudo)               # noqa: E731
    assert find("moi même") is find("MoiMême#euw") is find("Moi Même#EUW") is players[0]
    assert find("Moi Même#NA") is None and find("Double#2") is players[3]
    assert find("Double") is None                                         # deux possibles : on ne devine pas
    assert find("") is None and find(None) is None and find("#EUW") is None
