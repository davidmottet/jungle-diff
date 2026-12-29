from __future__ import annotations

import pytest

from jungledebrief import ddragon, gameapi, sim


def test_game_api_only_talks_to_this_machine():
    with pytest.raises(ValueError):
        gameapi.GameApi("https://example.com:2999")
    with pytest.raises(ValueError):
        gameapi.GameApi("https://192.168.1.20:2999")
    gameapi.GameApi("https://127.0.0.1:2999")


def test_game_api_against_simulated_replay():
    server = sim.SimApiServer(sim.SimGame(), live_ok=True).start()
    try:
        api = gameapi.GameApi(server.base_url)
        probe = api.probe()
        assert probe["replay"] is True and probe["live"] is True
        api.set_playback(paused=True, time=30.0)
        state = api.playback()
        assert state["paused"] is True and abs(state["time"] - 30.0) < 0.01 and state["length"] == 420.0
        api.set_render(interfaceMinimap=True)
        assert api.render()["interfaceMinimap"] is True
        players = gameapi.players_from_live(api.live_all())
        assert len(players) == 10
        assert players[0] == {"name": "Moi", "tag": "EUW", "champion": "Evelynn", "team": "blue",
                              "position": "JUNGLE"}
    finally:
        server.stop()


def test_game_api_reports_a_closed_port():
    server = sim.SimApiServer(sim.SimGame())
    port = server.port
    server.httpd.server_close()                      # plus personne n'écoute sur ce port
    api = gameapi.GameApi("http://127.0.0.1:%d" % port, timeout=0.5)
    probe = api.probe()
    assert probe["replay"] is False and probe["running"] is False
    with pytest.raises(gameapi.ApiError):
        api.playback()


def test_pick_version():
    available = ["16.24.1", "16.23.1", "16.22.1"]
    assert ddragon.pick_version("16.23.701.123", available) == "16.23.1"
    assert ddragon.pick_version("26.24", available) == "16.24.1"      # numérotation des notes de patch
    assert ddragon.pick_version("15.1.1.1", available) == "16.24.1"   # inconnue : la plus récente
    assert ddragon.pick_version(None, available) == "16.24.1"


def test_resolve_champion_names():
    champs = {"MonkeyKing": {"id": "MonkeyKing", "name": "Wukong"}, "LeeSin": {"id": "LeeSin", "name": "Lee Sin"},
              "Chogath": {"id": "Chogath", "name": "Cho'Gath"}, "Nunu": {"id": "Nunu", "name": "Nunu et Willump"}}
    assert ddragon.resolve("MonkeyKing", champs) == "MonkeyKing"
    assert ddragon.resolve("Wukong", champs) == "MonkeyKing"
    assert ddragon.resolve("leesin", champs) == "LeeSin"
    assert ddragon.resolve("Lee Sin", champs) == "LeeSin"
    assert ddragon.resolve("ChoGath", champs) == "Chogath"
    assert ddragon.resolve("Inconnu", champs) is None


def test_game_api_over_https_with_a_self_signed_certificate(tmp_path):
    """Le jeu sert son API en HTTPS avec un certificat que le système ne connaît pas."""
    import shutil
    import subprocess
    import time
    import urllib.error
    import urllib.request

    if not shutil.which("openssl"):
        pytest.skip("commande openssl absente")
    cert, key = str(tmp_path / "cert.pem"), str(tmp_path / "key.pem")
    made = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                           "-subj", "/CN=rclient", "-keyout", key, "-out", cert],
                          capture_output=True, timeout=60)
    if made.returncode != 0:
        pytest.skip("certificat de test impossible à créer")
    server = sim.SimApiServer(sim.SimGame(), live_ok=True, tls=(cert, key)).start()
    try:
        assert server.base_url.startswith("https://")
        api = gameapi.GameApi(server.base_url)
        assert api.probe() == {"replay": True, "live": True, "running": True, "detail": ""}
        api.set_playback(paused=True, time=12.0, speed=8.0)
        state = api.playback()
        assert state["paused"] is True and abs(state["time"] - 12.0) < 0.01 and state["speed"] == 8.0
        t0 = time.perf_counter()
        for _ in range(20):
            api.playback()
        per_call = (time.perf_counter() - t0) / 20
        assert per_call < 0.2, per_call
        # Sans l'exception faite pour 127.0.0.1, ce certificat est refusé : c'est bien lui qu'on teste.
        with pytest.raises(urllib.error.URLError):
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                server.base_url + "/replay/playback", timeout=5)
    finally:
        server.stop()
