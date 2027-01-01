"""Pendant la capture : savoir lequel des dix joueurs tu es, et garder la caméra du replay sur lui."""
from __future__ import annotations

import os
import time

import pytest

from simulation import make_rofl
from jungledebrief import camera, gameapi, lcu, rofl, settings, sim
from test_two_screens import _meta, _record

TEN = [("J%d" % i, "Champ%d" % i, 100 if i < 5 else 200, "TOP") for i in range(10)]


@pytest.fixture
def game():
    g = sim.SimGame()
    api = sim.SimApiServer(g).start()
    yield g, api, gameapi.GameApi(api.base_url)
    api.stop()


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(camera, "EVERY_S", 0.0)


def me_in(g) -> dict:
    return dict(next(p for p in g.players if p["me"]), name="Moi", tag="EUW")


def go(api, t: float) -> None:
    api.clock.update({"time": t, "paused": True})
    time.sleep(0.02)


def test_the_camera_stays_on_you(game, quick):
    g, api, client = game
    said: list = []
    cam = camera.Camera(client, me_in(g), said.append)
    cam.ask()
    assert api.render["selectionName"] == "Moi" and api.render["cameraAttached"] is True
    for t in range(0, 420, 20):
        go(api, t)
        cam.tick(t)
    assert cam.told()["follows"] is True and cam.told()["asked_again"] == 0 and len(api.render_posts) == 1
    assert len({tuple(p[1:]) for p in cam.path}) > 5
    # la caméra automatique du jeu a repris la main : on redemande
    api.render.update(selectionName="", cameraAttached=False)
    cam.tick(430)
    assert api.render["selectionName"] == "Moi" and cam.told()["asked_again"] == 1
    assert "Moi" not in repr(cam.told()) + repr(said)


def test_another_way_to_write_the_name_then_giving_up(game, quick):
    g, api, client = game
    api.called_by = lambda p: "Moi#EUW" if p["me"] else ""
    said: list = []
    cam = camera.Camera(client, me_in(g), said.append)
    cam.ask()
    for t in range(0, 420, 10):
        go(api, t)
        cam.tick(t)
    assert cam.told()["written"] == 1 and api.render["selectionName"] == "Moi#EUW"
    api.called_by = lambda p: "jamais ça"
    for t in range(420, 1200, 10):
        cam.tick(t)
    asked = len(api.render_posts)
    cam.tick(1300)
    assert cam.told()["follows"] is False and len(api.render_posts) == asked and "j'arrête" in said[-1]
    assert not any("Moi" in line for line in said)


def test_a_game_that_says_nothing_or_refuses_is_left_alone(quick):
    class Mute:
        def set_render(self, **_k):
            raise gameapi.ApiError("réponse 404", status=404)

        def render(self):
            raise gameapi.ApiError("réponse 404", status=404)
    cam = camera.Camera(Mute(), {"name": "Moi", "champion": "Ahri"}, lambda m: None)
    cam.ask()
    cam.tick(10)
    assert cam.told()["follows"] is False


def test_who_you_are(fake_install, monkeypatch):
    cfg = dict(settings.DEFAULTS, **fake_install["config"])
    players = [{"name": n, "tag": "", "champion": c} for n, c, *_ in TEN]
    for name in os.listdir(fake_install["replays"]):
        os.remove(os.path.join(fake_install["replays"], name))

    def replays(*common, count=3):
        for i in range(count):
            names = list(common) + ["Autre%d%d" % (i, k) for k in range(10 - len(common))]
            make_rofl(os.path.join(fake_install["replays"], "EUW1-%d.rofl" % i), players=[(n, *p[1:]) for n, p in zip(names, TEN)])
    assert camera.who(players, dict(cfg, me="J3"))[0]["champion"] == "Champ3"
    replays("J4", count=2)
    assert camera.who(players, cfg)[0] is None                                 # deux parties : on ne devine pas
    replays("J4")
    assert camera.who(players, cfg)[0]["champion"] == "Champ4"
    assert camera.who(players, dict(cfg, me="Quelqu'un"))[0] is None           # le replay d'une autre personne
    replays("J4", "J5")
    assert camera.who(players, cfg)[0] is None                                 # en duo à chaque partie : on ne sait pas
    # le compte du client, seulement si tu l'as permis
    client = sim.SimClientServer(sim.SimGame()).start()
    monkeypatch.setattr(lcu, "credentials", lambda config=None: (client.port, client.password, "http"))
    try:
        assert camera.who(players, cfg)[0] is None and client.requests == []
        mine = [{"name": "Moi", "tag": "EUW", "champion": "LeeSin"}] + players[1:]
        assert camera.who(mine, dict(cfg, client_data=True)) == (mine[0], "client")
    finally:
        client.stop()


@pytest.mark.parametrize("follow", [True, False])
def test_during_a_capture(monkeypatch, app_home, follow):
    settings.save_config({"me": "Moi", "follow_me": follow})
    g = sim.SimGame()
    api = sim.SimApiServer(g).start()
    scr = sim.SimScreen(g)
    try:
        rec = _record(monkeypatch, api, lambda: sim.SimCapturer(scr, api.clock, api.render), until=150.0)
    finally:
        api.stop()
    assert rec.status()["state"] == "done", rec.status()["log"][-10:]
    assert ("selectionName" in str(api.render_posts)) is follow
    assert (_meta(rec)["camera"] or {}).get("follows", False) is follow
    assert "Moi" not in "\n".join(rec.status()["log"])
