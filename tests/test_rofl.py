from __future__ import annotations

import pytest

from conftest import make_rofl
from jungledebrief import rofl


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
