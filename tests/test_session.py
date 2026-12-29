"""Le mode « J'enchaîne » de bout en bout, avec le jeu simulé : ce qui démarre, et surtout ce qui ne démarre pas."""
from __future__ import annotations

import json
import os
import shutil
import time

import pytest

from conftest import fake_ddragon, make_rofl
from jungledebrief import ddragon, gameapi, lol, recorder, screen, server, session, settings, sim

GAME = "/Applications/League of Legends.app/Contents/LoL/Game/LeagueofLegends.app/Contents/MacOS/LeagueofLegends"


class World:
    """Un Mac simulé : un dossier de replays, un jeu qu'on ouvre et qu'on ferme, un écran, et l'appli au milieu."""

    def __init__(self, install, monkeypatch):
        self.dir = install["replays"]
        self.install = install
        self.said: list = []                # notifications et phrases dites
        self.priority: list = []
        self.procs: list = []
        self.api = None
        self.shown = None
        monkeypatch.setattr(lol, "notify", lambda *a, **k: self.said.append(a))
        monkeypatch.setattr(lol, "games", lambda: list(self.procs))
        monkeypatch.setattr(lol, "set_background", lambda on: self.priority.append(on) or True)
        monkeypatch.setattr(screen, "open_capturer", lambda: self.shown)
        monkeypatch.setattr(ddragon, "_fetch", lambda url, timeout=20.0: (_ for _ in ()).throw(
            AssertionError("téléchargement inattendu : " + url)))
        monkeypatch.setattr(session, "TICK_S", 0.15)
        monkeypatch.setattr(session, "GAME_TICK_S", 0.15)
        monkeypatch.setattr(recorder, "GAMES_EVERY_S", 0.1)
        fake_ddragon("16.24.1", names={"LeeSin": "Lee Sin"}, portraits=True)
        settings.save_config(dict(install["config"], me="Moi", speed=40.0, api_url="http://127.0.0.1:9"))
        self.app = server.App()
        self.app.start_background()

    # -- ce que fait la personne
    def download(self, number: int, length: float = 420.0, age: float = 0.0) -> str:
        players = [(p["name"].split("#")[0], p["champion"], 100 if p["team"] == "blue" else 200, p["position"])
                   for p in sim.SimGame().players]
        path = make_rofl(os.path.join(self.dir, "EUW1-%d.rofl" % number), int(length * 1000), "16.24.700.1", players)
        if age:
            os.utime(path, (time.time() - age,) * 2)
        return path

    def watch(self, path: str | None, length: float = 420.0, named: bool = True) -> None:
        """Ouvre un replay. `named` faux : la ligne de commande du jeu ne montre pas le fichier."""
        self.close()
        game = sim.SimGame(length)
        self.api = sim.SimApiServer(game).start()
        self.shown = sim.SimCapturer(sim.SimScreen(game), self.api.clock, self.api.render)
        self.procs = [{"pid": 100 + self.api.port, "rofl": path if named else None, "is_game": True, "replay": named}]
        settings.save_config({"api_url": self.api.base_url})

    def close(self) -> None:
        self.procs = []
        if self.api:
            self.api.stop()
            self.api = None

    def play(self) -> None:
        self.procs = self.procs + [{"pid": 7, "rofl": None, "is_game": True, "replay": False}]

    # -- ce qu'on observe
    def until(self, test, timeout: float = 90.0, what: str = ""):
        t0 = time.time()
        while time.time() - t0 < timeout:
            value = test()
            if value:
                return value
            time.sleep(0.05)
        rec = self.app.recorder
        raise AssertionError("rien au bout de %d s : %s %s %s" % (timeout, what, self.app.chain.status(),
                                                                  rec.status()["log"][-6:] if rec else None))

    def ready(self, number: int) -> dict:
        did = "r-%d" % number
        return self.until(lambda: (self.app.chain.status()["file"] or {}).get("id") == did
                          and self.app.chain.status()["file"]["state"] == "ready", 20, "premier jet %d" % number)

    def filming(self, frames: int = 20) -> recorder.Recorder:
        return self.until(lambda: self.app.recorder and self.app.recorder.frames >= frames and self.app.recorder, 60,
                          "enregistrement")

    def opened(self, stage: str = "complet") -> str:
        got = self.until(lambda: (self.app.chain.open or {}).get("stage") == stage and self.app.chain.open, 240, stage)
        return got["id"]

    def nothing_starts(self, seconds: float = 1.5) -> None:
        before = self.app.recorder
        t0 = time.time()
        while time.time() - t0 < seconds:
            assert self.app.recorder is before
            time.sleep(0.05)

    def stop(self) -> None:
        self.app.chain.set(False)
        rec = self.app.recorder
        if rec and rec.alive():
            rec.cancel()
            rec.join(20)
        self.close()


@pytest.fixture
def world(fake_install, monkeypatch):
    w = World(fake_install, monkeypatch)
    yield w
    w.stop()


def on(w: World) -> None:
    assert w.app.update_config({"chain": True})["ok"]


# --------------------------------------------------------------------------- ce qui démarre
def test_two_games_in_a_row(world):
    """Télécharger, lancer : deux fois. Deux résumés, chacun avec son premier jet, sans un clic dans l'appli."""
    w = world
    assert w.app.chain.status()["on"] is False
    on(w)
    first = w.download(7000000101)
    w.ready(7000000101)
    assert w.opened("premier") == "r-7000000101"
    draft = w.app.brief("r-7000000101")
    assert draft["stage"] == "premier" and draft["brief"]["pending"] is True
    w.nothing_starts(0.6)                                   # téléchargé, pas encore lancé
    w.watch(first)
    rec = w.filming()
    st = w.app.chain.status()
    assert st["phase"] == "busy" and st["eta"] > 0 and st["session"] == rec.session_id
    assert w.app.brief("r-7000000101")["brief"]["id"] == rec.session_id          # la capture prend la suite
    sid = w.opened()
    assert sid == rec.session_id and rec.status()["state"] == "done"
    assert w.app.chain.open["draft"] == "r-7000000101"      # la page ouverte se complète sur place
    assert w.app.brief(sid)["stage"] == "complet" and w.app.brief("r-7000000101")["brief"]["id"] == sid
    assert [s[1] for s in w.said] == ["Enregistré : tu peux fermer le replay. Ton résumé arrive.",
                                      "Ton résumé est prêt : à lire pendant la file ou la draft."]
    meta = settings.read_json(os.path.join(rec.session_dir, "meta.json"))
    assert meta["replay"]["game_id"] == 7000000101 and meta["timing"]["images"] > 100 and meta["interrupted"] is None
    w.nothing_starts()                                      # le même replay est encore ouvert, en pause à la fin
    w.close()
    w.watch(first)
    w.nothing_starts()                                      # et le rouvrir ne le refait pas
    time.sleep(1.0)                                         # les captures portent la date à la seconde
    second = w.download(7000000102)
    w.ready(7000000102)
    w.watch(second)
    w.until(lambda: w.app.recorder is not rec, 30, "deuxième capture")
    w.until(lambda: (w.app.chain.open or {}).get("id") == w.app.recorder.session_id, 240, "deuxième résumé")
    assert w.app.recorder.session_id != sid
    assert len(w.app.sessions()) == 2


def test_the_length_is_enough_when_the_file_name_is_hidden(world):
    w = world
    on(w)
    w.download(7000000103)
    w.ready(7000000103)
    w.watch(None, named=False)
    rec = w.filming(5)
    assert rec.replay_path.endswith("7000000103.rofl")


# --------------------------------------------------------------------------- ce qui ne démarre jamais
def test_old_replays_never_start_anything(world):
    w = world
    old = w.download(7000000090)
    on(w)
    w.watch(old)
    w.nothing_starts()
    assert w.app.chain.status()["note"] == "old_replay" and w.app.chain.status()["file"] is None
    # même avec un nouveau replay de la même durée en attente : on ne sait pas lequel des deux est ouvert
    w.download(7000000104)
    w.ready(7000000104)
    w.nothing_starts()
    w.watch(None, named=False)
    w.until(lambda: w.app.chain.status()["note"] == "ambiguous", 10)
    w.nothing_starts()
    # un vieux fichier copié dans le dossier n'est pas un nouveau replay
    w.close()
    w.watch(w.download(7000000080, 333.0, age=86400), 333.0)
    w.nothing_starts()
    assert w.app.sessions() == []


def test_a_real_game_never_starts_anything_and_is_left_alone(world, monkeypatch):
    w = world
    on(w)
    w.download(7000000105)
    w.ready(7000000105)
    w.said.clear()
    w.play()
    w.until(lambda: w.app.chain.status()["in_game"], 10)
    w.nothing_starts()
    monkeypatch.setattr(gameapi.GameApi, "probe", lambda self: pytest.fail("on interroge une vraie partie"))
    assert w.app.probe()["running"] is True and w.app.probe()["replay"] is False
    assert w.said == [] and w.priority == [True]
    w.procs = []
    w.until(lambda: not w.app.chain.status()["in_game"], 10)
    assert w.priority == [True, False]


def test_a_game_that_answers_like_a_replay_is_still_a_game(monkeypatch):
    """Si le jeu donne le nom de la personne qui joue, ce n'est pas un replay, quoi que dise l'API de lecture."""
    class Api:
        def playback(self):
            return {"time": 10.0, "length": 420.0}

        def _request(self, method, path):
            return "Moi#EUW"
    monkeypatch.setattr(lol, "games", lambda: [{"pid": 1, "rofl": None, "is_game": True, "replay": False}])
    assert session.look(Api()) == {"in_game": True, "playing": None, "silent": False}
    Api._request = lambda self, method, path: {"error": "Spectator mode doesn't currently support this feature"}
    assert session.look(Api())["playing"]["length"] == 420.0


def test_a_file_still_being_written_waits(world):
    w = world
    on(w)
    whole = open(w.download(7000000099), "rb").read()
    os.remove(os.path.join(w.dir, "EUW1-7000000099.rofl"))
    w.app.chain.files.clear()
    path = os.path.join(w.dir, "EUW1-7000000106.rofl")
    w.watch(path)
    with open(path, "wb") as f:
        for i in range(8):                                  # il arrive par morceaux
            f.write(whole[i * 1000:(i + 1) * 1000])
            f.flush()
            time.sleep(0.12)
            assert w.app.recorder is None
        time.sleep(1.0)                                     # une panne : la taille ne bouge plus, il manque la fin
        assert w.app.recorder is None and w.app.chain.status()["file"]["state"] == "writing"
        f.write(whole[8000:])
    w.ready(7000000106)
    w.filming(3)


def test_switch_turned_off_during_a_capture(world):
    """La capture en cours va au bout ; ensuite, plus rien ne s'ouvre ni ne démarre."""
    w = world
    on(w)
    w.watch(w.download(7000000107))
    rec = w.filming()
    seen = w.app.chain.open
    assert w.app.update_config({"chain": False})["config"]["chain"] is False
    w.until(lambda: not rec.alive(), 240, "fin de la capture")
    assert rec.status()["state"] == "done" and w.app.chain.open == seen
    assert [s[1] for s in w.said] == ["Enregistré : tu peux fermer le replay. Ton résumé arrive."]
    w.watch(w.download(7000000108))
    w.nothing_starts()
    assert w.app.update_config({"chain": True})["ok"] and w.app.chain.status()["open"] is None       # rien à rouvrir


def test_a_capture_cancelled_by_hand_is_not_started_again(world):
    w = world
    on(w)
    w.watch(w.download(7000000109))
    rec = w.filming(5)
    w.app.stop_recording("cancel")
    w.until(lambda: not rec.alive(), 20)
    w.nothing_starts()


# --------------------------------------------------------------------------- replay coupé, partie qui commence
def test_replay_closed_halfway_keeps_what_was_filmed(world):
    w = world
    on(w)
    w.watch(w.download(7000000110))
    rec = w.until(lambda: w.app.recorder and w.app.recorder.game_time > 200 and w.app.recorder, 90, "200 s de jeu")
    w.close()
    sid = w.opened()
    meta = settings.read_json(os.path.join(rec.session_dir, "meta.json"))
    assert sid == rec.session_id and meta["status"] == "done" and meta["interrupted"] == "closed"
    assert 195 < meta["captured_until"] < 300 and abs(meta["length"] - meta["captured_until"]) < 2
    analysis = settings.read_json(os.path.join(rec.session_dir, "analysis.json"))
    assert any("Seul le début de la partie" in text for text in analysis["warnings"])


def test_replay_closed_at_once_can_be_watched_again(world):
    w = world
    on(w)
    path = w.download(7000000111)
    w.watch(path)
    rec = w.filming(5)
    w.close()
    w.until(lambda: not rec.alive(), 30)
    assert rec.too_short and "trop tôt" in w.app.chain.status()["error"]
    time.sleep(1.0)
    w.watch(path)
    assert w.until(lambda: w.app.recorder is not rec and w.app.recorder, 30, "deuxième essai")


def test_a_real_game_that_starts_before_the_end(world):
    """On garde ce qui est filmé, on se tait, et le résumé attend la fin de la partie."""
    w = world
    sent = []
    w.app.outbox.after_analysis = sent.append
    on(w)
    w.watch(w.download(7000000112))
    rec = w.until(lambda: w.app.recorder and w.app.recorder.game_time > 200 and w.app.recorder, 90, "200 s de jeu")
    page = dict(w.app.chain.open)
    asked = len(w.api.render_posts)
    w.play()
    w.until(lambda: not rec.alive(), 240, "analyse")
    meta = settings.read_json(os.path.join(rec.session_dir, "meta.json"))
    assert meta["status"] == "done" and meta["interrupted"] == "game" and meta["captured_until"] < 400
    assert w.said == [] and sent == [] and w.app.chain.open == page          # ni son, ni envoi, ni page
    assert len(w.api.render_posts) == asked and w.priority[0] is True
    w.close()                                                                # fin de la partie
    w.until(lambda: w.app.chain.open["id"] == rec.session_id, 10, "retour")
    assert sent == [rec.session_id] and w.priority[-1] is False and w.said == []


def test_a_minimap_hidden_because_the_replay_is_closed_does_not_wait_forever(world):
    w = world
    on(w)
    w.watch(w.download(7000000113))
    rec = w.until(lambda: w.app.recorder and w.app.recorder.game_time > 150 and w.app.recorder, 90)
    w.api.render["interfaceMinimap"] = False
    w.api.render_frozen = True
    w.until(lambda: rec.state == "paused_hidden", 30)
    assert w.app.chain.status()["eta"] is None              # en pause, on n'annonce pas de durée
    w.close()
    w.until(lambda: not rec.alive(), 240)
    assert rec.state == "done" and rec.interrupted == "closed"


def test_another_replay_opened_during_the_capture_is_not_mixed_in(world):
    """Même port, autre replay : on s'arrête à ce qui a été filmé du premier."""
    w = world
    on(w)
    w.watch(w.download(7000000116))
    rec = w.until(lambda: w.app.recorder and w.app.recorder.game_time > 150 and w.app.recorder, 90)
    state = w.api.clock.state
    w.api.clock.state = lambda: dict(state(), length=1700.0, time=3.0)
    w.until(lambda: rec.state != "recording", 30)
    assert rec.interrupted == "closed"
    rec.cancel()


# --------------------------------------------------------------------------- le reste
def test_a_replay_already_there_is_offered_not_taken(world):
    w = world
    w.download(7000000114)
    on(w)
    assert w.app.chain.status()["offer"]["name"] == "EUW1-7000000114.rofl"
    w.nothing_starts(0.5)
    assert w.app.chain.take("autre.rofl")["ok"] is False
    assert w.app.chain.take("EUW1-7000000114.rofl")["ok"] is True
    w.ready(7000000114)
    assert w.app.chain.status()["offer"] is None


def test_a_download_nobody_watched_gets_old(world, monkeypatch):
    w = world
    monkeypatch.setattr(session, "PENDING_S", 0.5)
    on(w)
    path = w.download(7000000115)
    w.until(lambda: path in w.app.chain.old, 10)
    w.watch(path)
    w.nothing_starts()
    assert w.app.brief("r-7000000115")["brief"]["pending"] is False


def test_brief_uses_earlier_games_only(world, sim_run):
    """L'historique d'un résumé : les parties d'avant, jamais celle-ci, les suivantes, ni les simulées."""
    from jungledebrief import brief
    seen = []
    real = brief.payload
    root = settings.sessions_dir()
    for i, (number, simulated) in enumerate([(7000000201, False), (7000000202, False), (7000000203, True)]):
        d = os.path.join(root, "20261201-10000%d" % i)
        shutil.copytree(sim_run["dir"], d, ignore=shutil.ignore_patterns("frames"))
        meta = settings.read_json(os.path.join(d, "meta.json"))
        meta["replay"] = dict(meta["replay"], game_id=number)
        settings.write_json(os.path.join(d, "meta.json"), dict(meta, simulated=simulated, created=1000.0 + i))
    brief.payload = lambda d, rows: seen.append([r["id"] for r in rows]) or real(d, rows)
    try:
        out = world.app.brief("20261201-100001")
        world.app.demo = True
        world.app.brief("20261201-100001")
    finally:
        brief.payload = real
        world.app.demo = False
    assert out["stage"] == "complet"
    assert not any("100002" in sid for sid in seen[0])
    assert all(world.app.brief(sid) is None for sid in ("../secret", "r-1", "inconnu"))


def test_time_left_is_measured_not_promised():
    st = {"running": True, "mode": "auto", "state": "recording", "length": 1800.0, "game_time": 0.0, "speed": 8.0,
          "sample_dt": 1.0, "pace": None, "until": None}
    left = lambda **changes: session.remaining(dict(st, **changes), session.MODEL)      # noqa: E731
    assert left() == pytest.approx(1800 / 8 + 30)
    assert left(game_time=900.0, pace=4.0) == pytest.approx(900 / 4 + 30)               # le Mac peine
    assert left(state="paused_hidden") is None and left(running=False) is None and left(length=0.0) is None
    st.update(state="processing", frames=1800, progress=0.05, phase_s=2.0, loop_s=None)
    assert left() == pytest.approx(5 + 23 + 1)
    assert left(phase_s=14.0) == pytest.approx(46 + 1)                                  # réglage deux fois plus long
    assert left(progress=0.48, phase_s=60.0, loop_s=40.0) == pytest.approx(40 + 1)      # à la moitié des images
    assert all(left(progress=p / 100.0, phase_s=7 + 0.3 * p, loop_s=0.3 * p) >= 0 for p in range(12, 101, 5))
    assert session.whole(1200, 8, session.MODEL) < session.whole(1800, 8, session.MODEL)


def test_time_left_learns_from_this_mac(app_home):
    root = settings.sessions_dir()
    assert session.learned(root) == session.MODEL
    for i, (setup, spent, cut) in enumerate([(10.0, 110.0, None), (20.0, 140.0, None), (99.0, 900.0, "game")]):
        os.makedirs(os.path.join(root, "s%d" % i))
        settings.write_json(os.path.join(root, "s%d" % i, "meta.json"),
                            {"timing": {"analysis_s": spent, "setup_s": setup, "images": 1000}, "interrupted": cut})
    assert session.learned(root) == pytest.approx((15.0, 0.11))


def test_preparing_during_the_capture_does_not_change_the_result(sim_run, tmp_path, monkeypatch):
    """Portraits et tables lus à l'avance ou pendant l'analyse : le débrief est le même, au chiffre près."""
    from jungledebrief import pipeline
    out, calls = [], []
    for warm in (False, True):
        monkeypatch.setenv("JUNGLEDEBRIEF_HOME", str(tmp_path / ("chaud" if warm else "froid")))
        source = str(tmp_path / ("source%d" % warm))
        os.makedirs(source)
        cache = fake_ddragon("16.24.1", portraits=True)
        shutil.move(cache, os.path.join(source, "dd"))
        files = os.path.join(source, "dd")

        def fetch(url, timeout=20.0):
            calls.append((warm, url))
            rel = {"versions.json": "versions.json", "champion.json": "16.24.1/champion.json",
                   "item.json": "16.24.1/item.json"}.get(url.rsplit("/", 1)[-1],
                                                         "16.24.1/champion/" + url.rsplit("/", 1)[-1])
            with open(os.path.join(files, rel), "rb") as f:
                return f.read()
        monkeypatch.setattr(ddragon, "_fetch", fetch)
        d = str(tmp_path / ("session%d" % warm))
        shutil.copytree(sim_run["dir"], d)
        meta = settings.read_json(os.path.join(d, "meta.json"))
        meta.update(simulated=False, players_source="fichier replay")
        settings.write_json(os.path.join(d, "meta.json"), meta)
        if warm:
            rec = recorder.Recorder(settings.load_config())
            rec.meta = meta
            rec._warm_up()
            rec._warm.join(30)
            before = len(calls)
        analysis = pipeline.process(d)
        if warm:
            assert len(calls) == before                     # plus rien à télécharger pendant l'analyse
        out.append((json.dumps(analysis, sort_keys=True),
                    open(os.path.join(d, "tracks.json"), "rb").read()))
    assert calls and out[0] == out[1]


def test_background_priority_is_only_asked_on_a_mac(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "setpriority", lambda *a: calls.append(a))
    monkeypatch.setattr(lol.sys, "platform", "linux")
    assert lol.set_background(True) is False and calls == []
    monkeypatch.setattr(lol.sys, "platform", "darwin")
    assert lol.set_background(True) is True and lol.set_background(False) is True
    assert calls == [(4, 0, 0x1000), (4, 0, 0)]


def test_replays_and_real_games_are_told_apart(tmp_path, monkeypatch):
    rofl = tmp_path / "EUW1-7000000001.rofl"
    rofl.write_bytes(b"x")
    lines = ("  11 %s %s -Locale=fr_FR\n  12 %s 127.0.0.1 5110 cle 42\n"
             "  13 /Applications/LeagueClient\n") % (GAME, rofl, GAME)
    monkeypatch.setattr(lol.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": lines})())
    assert lol.games() == [{"pid": 11, "rofl": str(rofl), "is_game": True, "replay": True},
                           {"pid": 12, "rofl": None, "is_game": True, "replay": False}]
    assert lol.running_game()["pid"] == 11


def test_demo_mode_never_watches_this_mac(fake_install, monkeypatch):
    settings.save_config(dict(fake_install["config"], chain=True))
    monkeypatch.setattr(lol, "games", lambda: pytest.fail("on regarde le vrai Mac"))
    app = server.App(demo=True)
    app.chain.set(True)
    assert app.chain.status()["on"] is True and app.chain._thread is None and app.chain.status()["offer"] is None
    app.chain.set(False)
