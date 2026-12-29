"""La chaîne complète sur une partie simulée dont on connaît le scénario (voir sim.SimGame)."""
from __future__ import annotations

import csv
import os
import shutil

from simulation import run_simulated_capture
from jungledebrief import gameapi, pipeline, settings, sim


def load(sim_run, name):
    return settings.read_json(os.path.join(sim_run["dir"], name))


def test_capture_finishes_and_covers_the_game(sim_run):
    assert sim_run["status"]["state"] == "done", sim_run["status"]["log"][-8:]
    meta = load(sim_run, "meta.json")
    assert meta["status"] == "done" and meta["simulated"] is True
    with open(os.path.join(sim_run["dir"], "frames.csv"), newline="", encoding="utf-8") as f:
        times = [float(r["game_time"]) for r in csv.DictReader(f) if r.get("game_time")]
    # Le nombre d'images dépend de la charge de la machine (le test rejoue la partie en ×40) :
    # ce qui compte, c'est que la partie soit couverte du début à la fin, sans trou.
    assert len(times) >= 200
    assert times[0] < 5 and times[-1] > 415
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert max(gaps) < 6


def test_positions_match_the_script(sim_run):
    tracks = load(sim_run, "tracks.json")["champions"]
    game = sim_run["game"]
    assert set(tracks) == {p["champion"] for p in game.players}
    for name, tr in tracks.items():
        seen = far = 0
        for t in range(5, int(game.length) - 2):
            if tr["x"][t] is None or tr["inf"][t]:
                continue
            truth = game.positions(float(t))[name]
            seen += 1
            if truth is None or ((tr["x"][t] - truth[0]) ** 2 + (tr["y"][t] - truth[1]) ** 2) ** 0.5 > 500:
                far += 1
        assert seen > 0.3 * game.length, (name, seen)
        assert far <= 0.02 * seen, (name, far, seen)


def test_jungle_reading_matches_the_script(sim_run):
    a = load(sim_run, "analysis.json")
    assert a["junglers"] == {"blue": "Evelynn", "red": "LeeSin"}
    assert a["me"] == {"champion": "Evelynn", "team": "blue", "source": "name"}
    assert a["exact_deaths"] is False
    me, them = a["teams"]["blue"], a["teams"]["red"]
    assert me["first_clear"]["route"] == "Rouge → Krugs → Raptors → Loups → Bleu → Gromp"
    assert them["first_clear"]["route"] == "Bleu → Gromp → Loups → Raptors → Rouge → Krugs"
    assert me["first_clear"]["full"] and abs(me["first_clear"]["t_end"] - 185) <= 6
    ganks = [(l["lane"], l) for l in me["lanes"] if l["gank"]]
    assert [g[0] for g in ganks] == ["top", "mid"]
    top, mid = ganks[0][1], ganks[1][1]
    assert abs(top["t_in"] - 220) <= 8 and top["kills"] == ["Darius"] and top["enemies"] == ["Darius"]
    assert mid["died"] is True and "Zed" in mid["enemies"]
    assert len(me["deaths"]) == 1 and abs(me["deaths"][0]["t"] - 362) <= 8
    assert them["deaths"] == []
    enemy_ganks = [l for l in them["lanes"] if l["gank"] and l["lane"] == "bot"]
    assert len(enemy_ganks) == 1 and abs(enemy_ganks[0]["t_in"] - 236) <= 8
    stolen = [v for v in them["visits"] if v["enemy"] and v["clear"]]
    assert [v["camp"] for v in stolen] == ["blue_krugs"]
    assert len(me["zone_seq"]) == len(load(sim_run, "tracks.json")["champions"]["Evelynn"]["x"])
    assert all(f["texte"] and "(s)" not in f["texte"] for f in me["findings"])


def test_exact_kills_are_used_when_the_game_gives_them(sim_run, tmp_path):
    copy = tmp_path / "session"
    shutil.copytree(sim_run["dir"], str(copy))
    server = sim.SimApiServer(sim_run["game"], live_ok=True).start()
    try:
        server.clock.update({"time": 420.0, "paused": True})
        settings.write_json(str(copy / "live_final.json"), gameapi.GameApi(server.base_url).live_all())
    finally:
        server.stop()
    a = pipeline.process(str(copy))
    assert a["exact_deaths"] is True and a["sources"]["deaths"] == "events"
    assert [d["t"] for d in a["deaths"]["Evelynn"]] == [362.0]
    assert [d["t"] for d in a["deaths"]["Darius"]] == [232.0]
    assert a["deaths"]["Evelynn"][0]["killer"] == "LeeSin"
    top = [l for l in a["teams"]["blue"]["lanes"] if l["lane"] == "top" and l["gank"]][0]
    assert top["kills"] == ["Darius"] and top["took_part"] is True


def test_manual_mode_rebuilds_game_time(tmp_path):
    run = run_simulated_capture(str(tmp_path / "manuel"), mode="manual", speed=16.0, process=False)
    assert run["status"]["state"] == "done", run["status"]["log"][-8:]
    with open(os.path.join(run["dir"], "frames.csv"), newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("game_time")]
    assert len(rows) > 100
    truth = run["truth"]
    worst = 0.0
    for r in rows:
        wall = float(r["wall"])
        nearest = min(truth, key=lambda p: abs(p[0] - wall))
        worst = max(worst, abs(float(r["game_time"]) - nearest[1]))
    assert worst < 6.0, worst
    assert float(rows[0]["game_time"]) < 6 and float(rows[-1]["game_time"]) > 410


def test_real_game_path_with_a_fake_install(fake_install, monkeypatch):
    """Le chemin d'une vraie partie : replay retrouvé par sa durée, portraits lus dans le cache Data Dragon.

    Seuls le jeu (fausse API) et l'écran (faux écran) sont simulés ; aucun réglage « simulation » n'est passé.
    """
    import time

    from simulation import fake_ddragon, make_rofl
    from jungledebrief import ddragon, lol, recorder, server

    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    game = sim.SimGame()
    players = [(p["name"].split("#")[0], p["champion"], 100 if p["team"] == "blue" else 200, p["position"])
               for p in game.players]
    make_rofl(os.path.join(fake_install["replays"], "EUW1-7000000003.rofl"), length_ms=420000,
              version="16.24.700.1234", players=players)
    settings.save_config(dict(fake_install["config"], me="moi"))
    fake_ddragon("16.24.1", names={"LeeSin": "Lee Sin", "Teemo": "Teemo"}, portraits=True)
    # Tout est dans le cache : la moindre tentative de téléchargement ferait échouer le test.
    monkeypatch.setattr(ddragon, "_fetch", lambda url, timeout=20.0: (_ for _ in ()).throw(
        AssertionError("téléchargement inattendu : " + url)))

    api_server = sim.SimApiServer(game).start()
    screen = sim.SimScreen(game)
    try:
        cfg = settings.load_config()
        cfg.update(speed=40.0, api_url=api_server.base_url)
        rec = recorder.Recorder(cfg, capturer_factory=lambda: sim.SimCapturer(screen, api_server.clock, api_server.render))
        rec.start()
        t0 = time.time()
        while rec.alive() and time.time() - t0 < 240:
            time.sleep(0.2)
        assert not rec.alive()
    finally:
        api_server.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    meta = settings.read_json(os.path.join(rec.session_dir, "meta.json"))
    assert meta["simulated"] is False
    assert meta["replay"]["file"] == "EUW1-7000000003.rofl" and meta["players_source"] == "fichier replay"
    assert meta["ddragon_version"] == "16.24.1" and meta["game_version"] == "16.24.700.1234"
    a = settings.read_json(os.path.join(rec.session_dir, "analysis.json"))
    assert a["junglers"] == {"blue": "Evelynn", "red": "LeeSin"}
    assert a["me"] == {"champion": "Evelynn", "team": "blue", "source": "name"}
    assert {p["champion"]: p["champion_name"] for p in a["players"]}["LeeSin"] == "Lee Sin"
    assert a["teams"]["blue"]["first_clear"]["route"] == "Rouge → Krugs → Raptors → Loups → Bleu → Gromp"
    assert meta["summary"]["champion"] == "Evelynn" and meta["summary"]["win"] is True
    # fin de partie lue dans le fichier replay, objets nommés grâce à la table de cette version du jeu
    assert a["sources"]["rofl"] is True and a["sources"]["items"] is True and a["sources"]["client"] is False
    assert any(n["type"] == "farm" for n in a["economy"]["blue"]["notes"])
    assert a["story"]["summary"]["blue"]["headline"].startswith("Victoire de 7:00.")
    app = server.App()
    listed = app.sessions()
    assert listed[0]["id"] == rec.session_id and listed[0]["summary"]["name"] == "Moi"
    assert app.portrait(rec.session_id, "LeeSin")[:4] == b"\x89PNG"
    assert app.portrait(rec.session_id, "../LeeSin") is None
    assert app.set_me(rec.session_id, "LeeSin")["ok"] is True
    assert settings.read_json(os.path.join(rec.session_dir, "analysis.json"))["me"]["champion"] == "LeeSin"
    assert settings.load_config()["me"] == "Adverse"
    archive = app.diagnostic_zip(rec.session_id)
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        listing = z.namelist()
        texts = "\n".join(z.read(n).decode("utf-8") for n in listing if n.endswith((".json", ".txt", ".jsonl")))
    assert "meta.json" in listing and "log.txt" in listing and "environnement.json" in listing
    assert "structs.json" in listing and "facts.json" in listing
    # les pseudos des joueurs ne sont pas dans le fichier de diagnostic
    for p in game.players:
        assert p["name"] not in texts and p["name"].split("#")[0] not in texts, p["name"]
    assert "Joueur 1" in texts and "Joueur 10" in texts
    assert 10 <= len([n for n in listing if n.startswith("frames/")]) <= 20


def _run_recorder(tmp_path, monkeypatch, api_server, capturer_factory, **kwargs):
    import time

    from jungledebrief import lol, recorder

    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    cfg = settings.load_config()
    cfg["speed"] = 40.0
    rec = recorder.Recorder(cfg, api=gameapi.GameApi(api_server.base_url), capturer_factory=capturer_factory,
                            simulated=True, preset_meta=api_server.game.metadata(), process=False, **kwargs)
    rec.start()
    t0 = time.time()
    while rec.alive() and time.time() - t0 < 120:
        time.sleep(0.1)
    assert not rec.alive()
    return rec


def _frame_times(rec):
    with open(os.path.join(rec.session_dir, "frames.csv"), newline="", encoding="utf-8") as f:
        return sorted(float(r["game_time"]) for r in csv.DictReader(f) if r.get("game_time"))


def test_capture_pauses_while_another_window_hides_the_game(tmp_path, monkeypatch):
    import time

    import cv2

    game = sim.SimGame()
    api_server = sim.SimApiServer(game).start()
    screen = sim.SimScreen(game)
    seen = {"start": None, "hidden": 0}

    class Flaky(sim.SimCapturer):
        def grab(self, region):
            img = super().grab(region)
            if region["width"] < 1000:                       # la zone de la minimap, pas l'écran entier
                seen["start"] = seen["start"] or time.time()
                if 3.0 < time.time() - seen["start"] < 6.0:
                    img[:] = 128                             # une autre fenêtre est passée devant
                    seen["hidden"] += 1
            return img

    try:
        rec = _run_recorder(tmp_path, monkeypatch, api_server, lambda: Flaky(screen, api_server.clock, api_server.render))
    finally:
        api_server.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    assert seen["hidden"] > 3
    log = open(os.path.join(rec.session_dir, "log.txt"), encoding="utf-8").read()
    assert "La minimap du jeu n'est plus visible" in log
    times = _frame_times(rec)
    assert times[0] < 5 and times[-1] > 415
    assert max(b - a for a, b in zip(times, times[1:])) < 6          # aucun trou dans la partie
    frames_dir = os.path.join(rec.session_dir, "frames")
    for name in sorted(os.listdir(frames_dir)):
        img = cv2.imread(os.path.join(frames_dir, name))
        assert float(img.std()) > 10, name                           # aucune image de la fenêtre intruse


def test_capture_ends_when_the_replay_stops_short_of_its_length(tmp_path, monkeypatch):
    game = sim.SimGame()
    api_server = sim.SimApiServer(game).start()
    screen = sim.SimScreen(game)
    clock = api_server.clock
    real_state = clock.state
    clock.length = 417.0                                     # le replay s'arrête 3 s avant la durée annoncée
    clock.state = lambda: dict(real_state(), length=420.0)
    try:
        rec = _run_recorder(tmp_path, monkeypatch, api_server, lambda: sim.SimCapturer(screen, clock, api_server.render))
    finally:
        api_server.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    assert any("n'avance plus" in line for line in status["log"])
    times = _frame_times(rec)
    assert times[0] < 5 and times[-1] > 414 and len(times) >= 200
    assert max(b - a for a, b in zip(times, times[1:])) < 6


def test_cancelling_keeps_what_was_recorded(tmp_path, monkeypatch):
    import threading
    import time

    game = sim.SimGame()
    api_server = sim.SimApiServer(game).start()
    screen = sim.SimScreen(game)
    holder = {}

    def cancel_later():
        while "rec" not in holder:
            time.sleep(0.05)
        while holder["rec"].status()["frames"] < 60:
            time.sleep(0.05)
        holder["rec"].cancel()

    from jungledebrief import lol, recorder
    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    cfg = settings.load_config()
    cfg["speed"] = 40.0
    try:
        rec = recorder.Recorder(cfg, api=gameapi.GameApi(api_server.base_url),
                                capturer_factory=lambda: sim.SimCapturer(screen, api_server.clock, api_server.render),
                                simulated=True, preset_meta=game.metadata(), process=False)
        holder["rec"] = rec
        threading.Thread(target=cancel_later, daemon=True).start()
        rec.start()
        rec.join(60)
        assert api_server.clock.state()["paused"] is True      # le replay est remis en pause
    finally:
        api_server.stop()
    assert rec.status()["state"] == "cancelled"
    meta = settings.read_json(os.path.join(rec.session_dir, "meta.json"))
    assert meta["status"] == "cancelled" and len(_frame_times(rec)) >= 50
