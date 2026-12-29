"""Les données de la partie : chronologie du client, données du jeu pendant le replay, fin de partie."""
from __future__ import annotations

import json
import os

from analyse import gamedata
from jungledebrief import recorder, settings, sim

GAME = sim.SimGame()
PLAYERS = [{"champion": p["champion"], "name": p["name"], "team": p["team"], "position": p["position"]}
           for p in GAME.players]
KEYS = {v: k for k, v in sim.CHAMPION_KEYS.items()}


def test_client_timeline_gives_gold_kills_purchases_and_buildings():
    out = gamedata.from_client(sim.client_game(GAME), sim.client_timeline(GAME), PLAYERS, KEYS)
    m = out["minutes"]
    assert m["t"] == [0.0, 60.0, 120.0, 180.0, 240.0, 300.0, 360.0, 420.0]
    assert m["gold"]["Evelynn"][0] == 500 and m["gold"]["Evelynn"][-1] == 2274
    assert m["gold_now"]["Evelynn"][6] == 1651          # ce qu'elle a en poche juste avant de mourir
    assert m["cs"]["Evelynn"][-1] == 36 and m["level"]["Evelynn"][-1] == 6
    assert [(k["t"], k["victim"], k["killer"], k["assisters"]) for k in out["kills"]] == [
        (232.0, "Darius", "Garen", ["Evelynn"]), (362.0, "Evelynn", "LeeSin", ["Zed"]), (368.0, "Ahri", "Zed", [])]
    assert all(k["x"] is not None and k["source"] == "client" for k in out["kills"])
    assert [(o["t"], o["type"], o["subtype"], o["team"]) for o in out["objectives"]] == [(390.0, "Dragon", "Fire", "red")]
    assert [(b["t"], b["team"], b["kind"], b["lane"], b["tier"]) for b in out["buildings"]] == [
        (400.0, "blue", "tower", "mid", "outer")]
    bought = [(p["t"], p["id"]) for p in out["purchases"]["Evelynn"]]
    assert (377.0, 1026) in bought and (4.0, 1101) in bought
    assert out["final"]["Evelynn"]["win"] is False and out["final"]["LeeSin"]["win"] is True
    assert out["final"]["Evelynn"]["gold_spent"] == 2050 and 1001 in out["final"]["Evelynn"]["items"]


def test_client_timeline_of_another_game_is_refused():
    game = sim.client_game(GAME)
    for p in game["participants"]:
        p["championId"] = 9000 + p["participantId"]              # dix champions inconnus
    assert gamedata.from_client(game, sim.client_timeline(GAME), PLAYERS, KEYS) is None
    assert gamedata.client_participants(sim.client_game(GAME), PLAYERS, {}) is None      # pas de table des champions


def test_turret_names():
    assert gamedata.parse_turret("Turret_T1_C_05_A") == {"kind": "tower", "team": "blue", "lane": "mid", "tier": "outer"}
    assert gamedata.parse_turret("Turret_T2_L_03_A") == {"kind": "tower", "team": "red", "lane": "top", "tier": "outer"}
    assert gamedata.parse_turret("Turret_T2_R_01_A")["tier"] == "base"
    assert gamedata.parse_turret("Turret_T1_C_01_A") == {"kind": "tower", "team": "blue", "lane": None, "tier": "nexus"}
    assert gamedata.parse_turret("Barracks_T2_R1") == {"kind": "inhibitor", "team": "red", "lane": "bot", "tier": None}
    assert gamedata.parse_turret("n'importe quoi") is None and gamedata.parse_turret(None) is None


def test_live_events_are_read_by_player_name():
    ev = gamedata.events_from_live(sim.live_payload(GAME, 420.0), PLAYERS)
    assert [(k["t"], k["victim"], k["killer"]) for k in ev["kills"]] == [
        (232.0, "Darius", "Garen"), (362.0, "Evelynn", "LeeSin"), (368.0, "Ahri", "Zed")]
    assert ev["kills"][0]["x"] is None and ev["kills"][0]["source"] == "live"       # le jeu ne dit pas où
    assert ev["objectives"][0]["type"] == "Dragon" and ev["objectives"][0]["team"] == "red"
    assert ev["buildings"][0]["lane"] == "mid" and ev["buildings"][0]["team"] == "blue"
    # avant le premier événement : des listes vides, pas « rien »
    early = gamedata.events_from_live(sim.live_payload(GAME, 100.0), PLAYERS)
    assert early == {"kills": [], "objectives": [], "buildings": []}
    assert gamedata.events_from_live({"allPlayers": []}, PLAYERS) is None


def _write_samples(path, rows):
    with open(str(path), "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def test_live_samples_follow_items_and_levels(tmp_path):
    path = tmp_path / "live.jsonl"
    _write_samples(path, [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in range(0, 421, 5)])
    s = gamedata.samples_from_live(str(path), PLAYERS, sim.ITEMS)
    assert s["has_items"] is True and s["approx_value"] is False
    assert s["t"][0] == 0.0 and s["t"][-1] == 420.0 and len(s["t"]) == 85
    assert s["level"]["Evelynn"][-1] == 6 and s["cs"]["Evelynn"][-1] == 36
    i = s["t"].index(380.0)
    assert s["items_value"]["Evelynn"][i] == 450 + 850 + 400 + 300        # la balise et la potion ne comptent pas
    assert s["items_value"]["Evelynn"][s["t"].index(370.0)] == 450
    bought = gamedata.purchases_from_samples(s, sim.ITEMS)["Evelynn"]
    assert {b["id"] for b in bought if b["t"] == 380.0} == {1026, 1052, 1001}
    assert all(b["approx"] for b in bought)
    assert {b["id"] for b in bought if b["t"] <= 10} >= {1101}


def test_live_samples_survive_an_unknown_champion_and_a_rewind(tmp_path):
    rows = [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in range(0, 61, 5)]
    for row in rows:
        row["players"][3]["champion"] = "NomInattendu"              # un champion que l'appli ne reconnaît pas…
        row["players"][3]["name"] = "Inconnu au bataillon"
    rows.insert(6, dict(rows[2]))                                    # … et un retour en arrière du replay
    path = tmp_path / "live.jsonl"
    _write_samples(path, rows)
    with open(str(path), "a", encoding="utf-8") as f:
        f.write("ligne abîmée\n")
    s = gamedata.samples_from_live(str(path), PLAYERS, sim.ITEMS)
    assert s is not None and s["t"] == [float(t) for t in range(0, 61, 5)]
    missing = PLAYERS[3]["champion"]
    assert s["level"][missing] == [None] * 13 and s["items"][missing] == [None] * 13
    assert s["level"]["Evelynn"][0] == 1
    assert gamedata.purchases_from_samples(s, sim.ITEMS)[missing] == []


def test_live_samples_find_players_by_name_when_the_champion_name_differs(tmp_path):
    rows = [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in range(0, 31, 5)]
    for row in rows:
        row["players"][0]["champion"] = "Autre"          # ex. un nom affiché différent de celui du fichier replay
    path = tmp_path / "live.jsonl"
    _write_samples(path, rows)
    s = gamedata.samples_from_live(str(path), PLAYERS, sim.ITEMS)     # « Moi#EUW » côté replay, « Moi » côté jeu
    assert s["level"]["Evelynn"] == [1] * 7


def test_samples_without_item_table_use_the_game_price(tmp_path):
    path = tmp_path / "live.jsonl"
    _write_samples(path, [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in (0, 5, 380, 385)])
    s = gamedata.samples_from_live(str(path), PLAYERS, {})
    assert s["approx_value"] is True and s["items_value"]["Evelynn"][-1] == 450 + 850 + 400 + 300
    assert gamedata.samples_from_live(str(tmp_path / "absent.jsonl"), PLAYERS, {}) is None


def test_clock_offset_between_client_and_replay():
    kills = [{"t": 100.0, "victim": "A"}, {"t": 200.0, "victim": "B"}, {"t": 300.0, "victim": "A"},
             {"t": 400.0, "victim": "C"}, {"t": 500.0, "victim": "B"}]
    shifted = {"A": [108.0, 308.5], "B": [207.5, 508.0], "C": [408.0]}
    assert gamedata.estimate_offset(kills, shifted) == 8.0
    assert gamedata.estimate_offset(kills, {"A": [101.0, 299.0], "B": [200.0, 501.0], "C": [400.0]}) == 0.0
    assert gamedata.estimate_offset(kills[:3], shifted) == 0.0                      # trop peu de repères
    scattered = {"A": [108.0, 290.0], "B": [215.0, 508.0], "C": [395.0]}
    assert gamedata.estimate_offset(kills, scattered) == 0.0                         # écarts incohérents


def _session(tmp_path, client=False, live=False):
    d = tmp_path / "s"
    d.mkdir(exist_ok=True)
    if client:
        settings.write_json(str(d / "client_game.json"), sim.client_game(GAME))
        settings.write_json(str(d / "client_timeline.json"), sim.client_timeline(GAME))
    if live:
        _write_samples(d / "live.jsonl", [recorder.live_sample(t, sim.live_payload(GAME, float(t)))
                                          for t in range(0, 421, 5)])
        settings.write_json(str(d / "live_final.json"), sim.live_payload(GAME, 420.0))
    return str(d)


def test_collect_with_nothing_but_the_minimap(tmp_path):
    facts = gamedata.collect(_session(tmp_path), {}, PLAYERS, sim.ITEMS, KEYS)
    assert facts["kills"] is None and facts["objectives"] is None and facts["buildings"] is None
    assert facts["minutes"] is None and facts["samples"] is None and facts["purchases"] is None
    assert facts["sources"] == {"client": False, "live": False, "live_items": False, "rofl": False, "items": True}


def test_collect_prefers_the_client_and_keeps_live_samples(tmp_path):
    facts = gamedata.collect(_session(tmp_path, client=True, live=True), {}, PLAYERS, sim.ITEMS, KEYS)
    assert facts["sources"]["client"] and facts["sources"]["live"] and facts["sources"]["live_items"]
    assert facts["kills"][0]["source"] == "client" and facts["kills"][0]["x"] is not None
    assert facts["minutes"]["gold"]["LeeSin"][-1] == 2624 and facts["samples"]["t"][-1] == 420.0
    assert facts["offset"] == 0.0
    bought = facts["purchases"]["Evelynn"]
    assert [b["name"] for b in bought if b["t"] == 377.0] == ["Baguette explosive", "Tome d'amplification", "Bottes"]
    assert [b["minor"] for b in bought if b["t"] == 4.0] == [True, True, False]
    assert facts["final"]["Evelynn"]["items_named"][1]["name"] == "Bébé Brûlegriffe"
    assert facts["final"]["Evelynn"]["win"] is False


def test_collect_with_live_data_only(tmp_path):
    facts = gamedata.collect(_session(tmp_path, live=True), {}, PLAYERS, sim.ITEMS, KEYS)
    assert facts["sources"]["client"] is False and facts["sources"]["live"] is True
    assert len(facts["kills"]) == 3 and facts["kills"][0]["x"] is None
    assert facts["minutes"] is None and facts["purchases"]["Evelynn"]
    assert facts["final"]["Evelynn"]["cs"] == 36 and facts["final"]["Evelynn"]["deaths"] == 1


def test_collect_shifts_the_client_clock_onto_the_replay(tmp_path):
    d = _session(tmp_path, client=True)
    timeline = sim.client_timeline(GAME)
    for frame in timeline["frames"]:
        for e in frame.get("events") or []:
            e["timestamp"] += 9000                               # le client compte 9 s de plus que le replay
    settings.write_json(os.path.join(d, "client_timeline.json"), timeline)
    logs = []
    # sans assez de repères (3 morts seulement), on ne corrige rien
    facts = gamedata.collect(d, {}, PLAYERS, sim.ITEMS, KEYS,
                             {"Darius": [232.0], "Evelynn": [362.0], "Ahri": [368.0]}, logs.append)
    assert facts["offset"] == 0.0 and facts["kills"][0]["t"] == 241.0


def test_collect_ignores_a_client_timeline_it_cannot_read(tmp_path):
    d = _session(tmp_path, client=True, live=True)
    settings.write_json(os.path.join(d, "client_timeline.json"), {"frames": "pas une liste"})
    logs = []
    facts = gamedata.collect(d, {}, PLAYERS, sim.ITEMS, KEYS, None, logs.append)
    assert facts["sources"]["client"] is False and facts["kills"][0]["source"] == "live"
    assert logs or facts["notes"]


def test_final_stats_come_from_the_replay_file_when_the_capture_is_old(tmp_path):
    from conftest import PLAYERS as ROFL_PLAYERS, make_rofl
    path = make_rofl(tmp_path / "EUW1-1.rofl")
    players = [{"champion": c, "name": n, "team": "blue" if t == 100 else "red", "position": pos}
               for n, c, t, pos in ROFL_PLAYERS]
    facts = gamedata.collect(str(tmp_path), {"replay": {"path": path}}, players, {}, {})
    assert facts["sources"]["rofl"] is True
    assert facts["final"]["Volibear"]["gold"] == 9000 and facts["final"]["Volibear"]["level"] == 13
    assert facts["final"]["Volibear"]["win"] is True and facts["final"]["LeeSin"]["win"] is False
