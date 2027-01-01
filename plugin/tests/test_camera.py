"""Pendant la capture : savoir lequel des dix joueurs tu es, et garder la caméra du replay sur lui."""
from __future__ import annotations

import os
import threading
import time

import pytest

from simulation import make_rofl
from jungledebrief import camera, gameapi, lcu, recorder, rofl, settings, sim
from test_two_screens import _meta, _record

TEN = [("J%d" % i, "Champ%d" % i, 100 if i < 5 else 200, "TOP") for i in range(10)]


@pytest.fixture
def game(monkeypatch):
    monkeypatch.setattr(camera, "EVERY_S", 0.0)
    g = sim.SimGame()
    api = sim.SimApiServer(g).start()
    yield g, api, gameapi.GameApi(api.base_url)
    api.stop()


def me_in(g) -> dict:
    return dict(next(p for p in g.players if p["me"]), tag="EUW")


def go(api, t: float) -> None:
    api.clock.update({"time": t, "paused": True})
    time.sleep(0.02)


def test_the_camera_follows_what_you_choose_and_nothing_else(game):
    g, api, client = game
    me, said = me_in(g), []
    cam = camera.Camera(client, me, said.append)
    # un nom écrit par l'API : le jeu l'accepte, mais sa caméra ne bouge pas
    client.set_render(selectionName=me["name"], cameraAttached=True)
    for t in range(0, 200, 20):
        go(api, t)
        cam.tick(t)
    assert len({tuple(p[1:]) for p in cam.path}) == 1
    api.choose(None)
    cam = camera.Camera(client, me, said.append)
    assert cam.picked() is False
    api.choose(next(p for p in g.players if not p["me"]))                     # un autre champion : ce n'est pas toi
    assert cam.picked() is False
    api.choose(next(p for p in g.players if p["me"]))
    assert cam.picked() is True
    posts = len(api.render_posts)
    for t in range(0, 420, 20):
        go(api, t)
        cam.tick(t)
    assert cam.told()["follows"] is True and cam.told()["lost_at"] is None
    assert len({tuple(p[1:]) for p in cam.path}) > 5 and len(api.render_posts) == posts       # on lit, on n'écrit pas
    assert me["name"] not in repr(cam.told()) + repr(said)


def test_a_choice_that_does_not_last_is_told(game):
    g, api, client = game
    said: list = []
    cam = camera.Camera(client, me_in(g), said.append)
    api.choose(next(p for p in g.players if p["me"]))
    assert cam.picked()
    cam.tick(10)
    api.choose(None)
    for t in (20, 30, 40):
        cam.tick(t)
    told = cam.told()
    assert told["follows"] is False and told["chosen"] is True and told["lost_at"] == 20 and len(said) == 1


def test_a_game_that_says_nothing_is_left_alone():
    class Mute:
        def render(self):
            raise gameapi.ApiError("réponse 404", status=404)
    cam = camera.Camera(Mute(), {"name": "Moi", "champion": "Ahri"}, lambda m: None)
    cam.tick(10)
    assert cam.told()["follows"] is False and cam.told()["looks"] == 0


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


def capture(monkeypatch, config: dict, picks_after: float | None = None, act=None, **kwargs):
    """Une capture du faux jeu ; `act(rec, api)` est appelé pendant qu'elle attend ton champion."""
    monkeypatch.setattr(camera, "EVERY_S", 0.2)
    g = sim.SimGame()
    api = sim.SimApiServer(g).start()
    api.picks_after = picks_after
    settings.save_config(dict({"me": next(p for p in g.players if p["me"])["name"]}, **config))
    if act:
        real = recorder.Recorder._ask_choice

        def watched(self):
            threading.Timer(0.5, act, (self, api)).start()
            return real(self)
        monkeypatch.setattr(recorder.Recorder, "_ask_choice", watched)
    scr = sim.SimScreen(g)
    try:
        return _record(monkeypatch, api, lambda: sim.SimCapturer(scr, api.clock, api.render), until=120.0, **kwargs), api, g
    finally:
        api.stop()


def test_it_waits_for_your_choice_then_speeds_up(monkeypatch, app_home):
    seen: list = []
    rec, api, g = capture(monkeypatch, {}, picks_after=1.5, act=lambda r, a: seen.append((r.status(), a.clock.state())))
    status, clock = seen[0]
    assert status["state"] == "choosing" and 0 < status["choose_s"] <= recorder.CHOOSE_S and status["champion"]
    assert not clock["paused"] and clock["speed"] == 1.0 and clock["time"] < 5     # au début, à vitesse normale
    assert rec.status()["state"] == "done", rec.status()["log"][-10:]
    told = _meta(rec)["camera"]
    assert told["follows"] is True and told["kept"] == told["looks"] > 3
    assert 1.0 < told["path"][0][0] < 60 and api.clock.speed == 40.0           # en accéléré dès que tu as choisi
    assert "selectionName" not in str(api.render_posts) and rec.status()["choose_s"] is None
    assert next(p for p in g.players if p["me"])["name"].split("#")[0] not in "\n".join(rec.status()["log"])


@pytest.mark.parametrize("how", ["sans réponse", "sans me suivre", "réglage"])
def test_it_films_without_your_choice(monkeypatch, app_home, how):
    if how == "sans réponse":
        monkeypatch.setattr(recorder, "CHOOSE_S", 1.0)
    rec, _api, _g = capture(monkeypatch, {"follow_me": how != "réglage"},
                            act=(lambda r, a: r.film_alone()) if how == "sans me suivre" else None)
    assert rec.status()["state"] == "done", rec.status()["log"][-10:]
    log = "\n".join(rec.status()["log"])
    assert ("En attente de ton champion" in log) is (how != "réglage") and "Capture en cours" in log
    assert (_meta(rec)["camera"] or {}).get("follows", False) is False


def test_stopping_while_it_waits(monkeypatch, app_home):
    rec, _api, _g = capture(monkeypatch, {}, act=lambda r, a: r.cancel())
    assert rec.status()["state"] == "cancelled" and _meta(rec)["status"] == "cancelled"
