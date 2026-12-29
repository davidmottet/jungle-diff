"""Les données de la partie : noms des tourelles, horloges, objets. Le trajet complet est testé dans tests/test_donnees.py."""
from __future__ import annotations

from analyse import gamedata


def test_turret_names():
    assert gamedata.parse_turret("Turret_T1_C_05_A") == {"kind": "tower", "team": "blue", "lane": "mid", "tier": "outer"}
    assert gamedata.parse_turret("Turret_T2_L_03_A") == {"kind": "tower", "team": "red", "lane": "top", "tier": "outer"}
    assert gamedata.parse_turret("Turret_T2_R_01_A")["tier"] == "base"
    assert gamedata.parse_turret("Turret_T1_C_01_A") == {"kind": "tower", "team": "blue", "lane": None, "tier": "nexus"}
    assert gamedata.parse_turret("Barracks_T2_R1") == {"kind": "inhibitor", "team": "red", "lane": "bot", "tier": None}
    assert gamedata.parse_turret("n'importe quoi") is None and gamedata.parse_turret(None) is None


def test_clock_offset_between_client_and_replay():
    kills = [{"t": 100.0, "victim": "A"}, {"t": 200.0, "victim": "B"}, {"t": 300.0, "victim": "A"},
             {"t": 400.0, "victim": "C"}, {"t": 500.0, "victim": "B"}]
    shifted = {"A": [108.0, 308.5], "B": [207.5, 508.0], "C": [408.0]}
    assert gamedata.estimate_offset(kills, shifted) == 8.0
    assert gamedata.estimate_offset(kills, {"A": [101.0, 299.0], "B": [200.0, 501.0], "C": [400.0]}) == 0.0
    assert gamedata.estimate_offset(kills[:3], shifted) == 0.0                      # trop peu de repères
    scattered = {"A": [108.0, 290.0], "B": [215.0, 508.0], "C": [395.0]}
    assert gamedata.estimate_offset(kills, scattered) == 0.0                         # écarts incohérents
