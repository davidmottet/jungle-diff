"""Lecture de l'historique dans le client League of Legends, contre un faux client local."""
from __future__ import annotations

import json
import os

import pytest

from jungledebrief import lcu, lol, recorder, settings, sim


@pytest.fixture
def client():
    game = sim.SimGame()
    server = sim.SimClientServer(game, password="s3cret-de-test").start()
    yield {"game": game, "server": server}
    server.stop()


def test_lockfile_is_parsed():
    assert lcu._parse_lockfile("LeagueClient:4242:51234:abcDEF123:https") == (51234, "abcDEF123", "https")
    assert lcu._parse_lockfile("LeagueClient:4242:51234:abcDEF123:http\n") == (51234, "abcDEF123", "http")
    assert lcu._parse_lockfile("LeagueClient:4242:pas-un-port:abc:https") is None
    assert lcu._parse_lockfile("LeagueClient:4242:51234::https") is None
    assert lcu._parse_lockfile("") is None and lcu._parse_lockfile("n'importe quoi") is None


def test_credentials_come_from_the_lockfile_of_the_install(fake_install, monkeypatch):
    monkeypatch.setattr(lcu, "_from_process", lambda: None)
    cfg = fake_install["config"]
    assert lcu.credentials(cfg) is None                                  # client fermé : pas de fichier
    app = lol.find_app(cfg)
    os.makedirs(os.path.join(app, "Contents", "LoL"), exist_ok=True)
    with open(os.path.join(app, "Contents", "LoL", "lockfile"), "w", encoding="utf-8") as f:
        f.write("LeagueClient:1:50001:motdepasse:https")
    assert lcu.credentials(cfg) == (50001, "motdepasse", "https")


def test_reads_need_the_right_password(client):
    server = client["server"]
    good = lcu.Lcu(server.port, "s3cret-de-test", "http")
    game = good.get("/lol-match-history/v1/games/%d" % client["game"].GAME_ID)
    assert len(game["participants"]) == 10
    with pytest.raises(lcu.LcuError) as err:
        lcu.Lcu(server.port, "mauvais", "http").get("/lol-match-history/v1/games/%d" % client["game"].GAME_ID)
    assert err.value.status == 401 and "s3cret" not in str(err.value) and "mauvais" not in str(err.value)
    with pytest.raises(lcu.LcuError) as err:
        good.get("/lol-match-history/v1/games/1")
    assert err.value.status == 404


def test_a_closed_client_gives_a_clear_error():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                                             # un port où personne n'écoute
    with pytest.raises(lcu.LcuError) as err:
        lcu.Lcu(port, "x", "http", timeout=2).get("/lol-match-history/v1/games/1")
    assert "ne répond pas" in str(err.value) and err.value.status is None


def test_account_identifiers_are_stripped():
    game = sim.client_game(sim.SimGame())
    raw = json.dumps(game)
    assert "puuid" in raw and "accountId" in raw and "summonerId" in raw
    clean = json.dumps(lcu.sanitize(game))
    for word in ("puuid", "accountId", "summonerId", "profileIcon"):
        assert word not in clean
    assert "gameName" in clean and "championId" in clean
    assert lcu.sanitize({"A": [{"PUUID": 1, "ok": 2}], "summonerId": 3}) == {"A": [{"ok": 2}]}


def test_duration_in_seconds_or_milliseconds():
    assert lcu.duration_seconds({"gameDuration": 1800}) == 1800.0
    assert lcu.duration_seconds({"gameDuration": 1800000}) == 1800.0
    assert lcu.duration_seconds({"gameDuration": 0}) is None and lcu.duration_seconds({}) is None
    assert lcu.duration_seconds(None) is None


def test_fetch_by_number_then_by_duration(client, monkeypatch):
    server, game = client["server"], client["game"]
    monkeypatch.setattr(lcu, "credentials", lambda config=None: (server.port, server.password, "http"))
    out = lcu.fetch({}, game.GAME_ID, None)
    assert out["game_id"] == game.GAME_ID and len(out["timeline"]["frames"]) == 8
    assert "puuid" not in json.dumps(out) and "accountId" not in json.dumps(out)
    # sans numéro : on la retrouve par sa durée, parmi les dernières parties
    server.requests.clear()
    out = lcu.fetch({}, None, game.length + 3)
    assert out["game_id"] == game.GAME_ID
    assert server.requests[0].startswith("/lol-match-history/v1/products/lol/current-summoner/matches")
    with pytest.raises(lcu.LcuError) as err:
        lcu.fetch({}, None, game.length + 400)
    assert "pas retrouvé" in str(err.value)
    with pytest.raises(lcu.LcuError) as err:
        lcu.fetch({}, 12345, None)
    assert err.value.status == 404 and "12345" in str(err.value)
    # tout ce que l'appli a demandé : des lectures de l'historique, rien d'autre
    assert all(p.startswith("/lol-match-history/v1/") for p in server.requests)


def test_fetch_without_a_client(monkeypatch):
    monkeypatch.setattr(lcu, "credentials", lambda config=None: None)
    with pytest.raises(lcu.LcuError) as err:
        lcu.fetch({}, 1, None)
    assert "n'est pas ouvert" in str(err.value)


def test_saved_client_data_never_holds_the_password(client, tmp_path, monkeypatch):
    server, game = client["server"], client["game"]
    d = tmp_path / "capture"
    d.mkdir()
    monkeypatch.setattr(lcu, "credentials", lambda config=None: (server.port, server.password, "http"))
    ok, error = recorder.save_client_data(str(d), lambda gid, length: lcu.fetch({}, gid, length),
                                          game.GAME_ID, game.length)
    assert ok is True and error is None
    assert sorted(os.listdir(str(d))) == ["client_game.json", "client_timeline.json"]
    for name in os.listdir(str(d)):
        with open(os.path.join(str(d), name), encoding="utf-8") as f:
            text = f.read()
        assert server.password not in text and "puuid" not in text
    assert settings.read_json(os.path.join(str(d), "client_game.json"))["gameId"] == game.GAME_ID
    # une erreur du client devient un message, pas une exception
    monkeypatch.setattr(lcu, "credentials", lambda config=None: (server.port, "faux", "http"))
    ok, error = recorder.save_client_data(str(d), lambda gid, length: lcu.fetch({}, gid, length),
                                          game.GAME_ID, game.length)
    assert ok is False and "401" in error and "faux" not in error
    ok, error = recorder.save_client_data(str(d), lambda gid, length: {"pas": "la bonne forme"}, 1, 1)
    assert ok is False and "inattendue" in error


def test_the_option_is_off_by_default():
    assert settings.DEFAULTS["client_data"] is False
    assert settings.load_config()["client_data"] is False
