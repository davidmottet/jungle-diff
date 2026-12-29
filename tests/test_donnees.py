"""Les données de la partie, des fichiers de la capture à l'analyse : client, jeu pendant le replay, fin de partie."""
from __future__ import annotations

import json
import os

import pytest

from analyse import gamedata, releve as reader
from jungledebrief import recorder, releve, rofl, settings, sim

GAME = sim.SimGame()
PLAYERS = [{"champion": p["champion"], "name": p["name"], "team": p["team"], "position": p["position"]}
           for p in GAME.players]
KEYS = {v: k for k, v in sim.CHAMPION_KEYS.items()}


def told(d, players=PLAYERS, items=sim.ITEMS, keys=KEYS, **meta) -> dict:
    """Le relevé de ce dossier, écrit par le plugin puis relu et contrôlé par l'analyse."""
    d = str(d)
    settings.write_json(os.path.join(d, "meta.json"), dict({"created": 1.8e9, "simulated": True, "players": players}, **meta))
    settings.write_json(os.path.join(d, "positions.json"), {
        "length": 430.0, "champions": {p["champion"]: {"x": [None] * 430, "y": [None] * 430, "inf": []} for p in players}})
    doc = releve.write("session", d, lambda m: (items, keys), images=False)
    return reader.read(releve.pack(doc, releve.names_of(d, None)))


def collect(d, probable=None, log=lambda m: None, **kw) -> dict:
    return gamedata.collect(told(d, **kw), probable, log)


def write_client(d, game=None, timeline=None) -> None:
    settings.write_json(os.path.join(str(d), "client_game.json"), game or sim.client_game(GAME))
    settings.write_json(os.path.join(str(d), "client_timeline.json"), timeline or sim.client_timeline(GAME))


def test_client_timeline_gives_gold_kills_purchases_and_buildings(tmp_path):
    write_client(tmp_path)
    doc = told(tmp_path)
    out = gamedata.from_client(doc["client"], doc["players"])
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


def test_client_timeline_of_another_game_is_refused(tmp_path):
    game = sim.client_game(GAME)
    for p in game["participants"]:
        p["championId"] = 9000 + p["participantId"]              # dix champions inconnus
        p.pop("name", None)
    game["participantIdentities"] = []
    write_client(tmp_path, game)
    assert told(tmp_path)["client"]["champions"] is None
    facts = collect(tmp_path)
    assert facts["sources"]["client"] is False and any("ne correspond pas" in n for n in facts["notes"])
    assert releve.client_participants(dict(sim.client_game(GAME), participantIdentities=[]), PLAYERS, {}) is None


def events(d, t):
    settings.write_json(os.path.join(str(d), "live_final.json"), sim.live_payload(GAME, t))
    doc = told(d)
    return gamedata.events_from_live(doc["live"]["events"], doc["players"])


def test_live_events_are_read_by_player_name(tmp_path):
    ev = events(tmp_path, 420.0)
    assert [(k["t"], k["victim"], k["killer"]) for k in ev["kills"]] == [
        (232.0, "Darius", "Garen"), (362.0, "Evelynn", "LeeSin"), (368.0, "Ahri", "Zed")]
    assert ev["kills"][0]["x"] is None and ev["kills"][0]["source"] == "live"       # le jeu ne dit pas où
    assert ev["objectives"][0]["type"] == "Dragon" and ev["objectives"][0]["team"] == "red"
    assert ev["buildings"][0]["lane"] == "mid" and ev["buildings"][0]["team"] == "blue"
    # avant le premier événement : des listes vides, pas « rien »
    early = events(tmp_path, 100.0)
    assert early == {"kills": [], "objectives": [], "buildings": []}
    settings.write_json(str(tmp_path / "live_final.json"), {"allPlayers": []})
    assert collect(tmp_path)["kills"] is None


def _write_samples(path, rows):
    with open(str(path), "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def samples(d, items=sim.ITEMS):
    doc = told(d, items=items)
    return gamedata.samples_from_live((doc["live"] or {}).get("samples"), doc["players"], doc["items"] or {})


def test_live_samples_follow_items_and_levels(tmp_path):
    path = tmp_path / "live.jsonl"
    _write_samples(path, [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in range(0, 421, 5)])
    s = samples(tmp_path)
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
    s = samples(tmp_path)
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
    s = samples(tmp_path)     # « Moi#EUW » côté replay, « Moi » côté jeu
    assert s["level"]["Evelynn"] == [1] * 7


def test_samples_without_item_table_use_the_game_price(tmp_path):
    path = tmp_path / "live.jsonl"
    _write_samples(path, [recorder.live_sample(t, sim.live_payload(GAME, float(t))) for t in (0, 5, 380, 385)])
    s = samples(tmp_path, items={})
    assert s["approx_value"] is True and s["items_value"]["Evelynn"][-1] == 450 + 850 + 400 + 300
    os.remove(str(path))
    assert samples(tmp_path) is None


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
    facts = collect(_session(tmp_path))
    assert facts["kills"] is None and facts["objectives"] is None and facts["buildings"] is None
    assert facts["minutes"] is None and facts["samples"] is None and facts["purchases"] is None
    assert facts["sources"] == {"client": False, "live": False, "live_items": False, "rofl": False, "items": True}


def test_collect_prefers_the_client_and_keeps_live_samples(tmp_path):
    facts = collect(_session(tmp_path, client=True, live=True))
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
    facts = collect(_session(tmp_path, live=True))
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
    facts = collect(d, {"Darius": [232.0], "Evelynn": [362.0], "Ahri": [368.0]}, logs.append)
    assert facts["offset"] == 0.0 and facts["kills"][0]["t"] == 241.0


def test_collect_ignores_a_client_timeline_it_cannot_read(tmp_path):
    d = _session(tmp_path, client=True, live=True)
    settings.write_json(os.path.join(d, "client_timeline.json"), {"frames": "pas une liste"})
    logs = []
    facts = collect(d, None, logs.append)
    assert facts["sources"]["client"] is False and facts["kills"][0]["source"] == "live"
    assert logs or facts["notes"]


def test_final_stats_come_from_the_replay_file_when_the_capture_is_old(tmp_path):
    from simulation import PLAYERS as ROFL_PLAYERS, make_rofl
    path = make_rofl(tmp_path / "EUW1-1.rofl")
    players = [{"champion": c, "name": n, "team": "blue" if t == 100 else "red", "position": pos}
               for n, c, t, pos in ROFL_PLAYERS]
    facts = collect(tmp_path, players=players, items={}, keys={}, replay={"path": path})
    assert facts["sources"]["rofl"] is True
    assert facts["final"]["Volibear"]["gold"] == 9000 and facts["final"]["Volibear"]["level"] == 13
    assert facts["final"]["Volibear"]["win"] is True and facts["final"]["LeeSin"]["win"] is False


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
    facts = collect(tmp_path, players=old, items={}, keys={}, replay={"path": str(path)})
    assert facts["final"]["Taric"]["heal_team"] == 7200
