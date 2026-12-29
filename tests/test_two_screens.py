"""Deux écrans : le jeu sur l'un, autre chose sur l'autre, y compris une autre image du jeu."""
from __future__ import annotations

import os
import shutil
import time

import cv2
import numpy as np

from analyse import geo
from jungledebrief import gameapi, locate, pipeline, recorder, screen, settings, sim


def _record(monkeypatch, api_server, capturer_factory, toggle_known=False, **kwargs):
    """Capture pilotée sur le faux jeu. `toggle_known` : on a déjà vu le jeu masquer sa minimap sur ce Mac."""
    from jungledebrief import lol

    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    cfg = settings.load_config()
    cfg["speed"] = 40.0
    cfg["minimap_toggle_ok"] = toggle_known
    rec = recorder.Recorder(cfg, api=gameapi.GameApi(api_server.base_url), capturer_factory=capturer_factory,
                            simulated=True, preset_meta=api_server.game.metadata(), process=False, **kwargs)
    rec.start()
    t0 = time.time()
    while rec.alive() and time.time() - t0 < 120:
        time.sleep(0.1)
    assert not rec.alive()
    return rec


def _meta(rec):
    return settings.read_json(os.path.join(rec.session_dir, "meta.json"))


def _frames(rec):
    d = os.path.join(rec.session_dir, "frames")
    return [cv2.imread(os.path.join(d, n)) for n in sorted(os.listdir(d))]


def _moving(frames) -> bool:
    """Les images enregistrées changent-elles au fil de la partie ? (une image fixe, non)"""
    a, b = frames[0].astype(np.int16), frames[-1].astype(np.int16)
    return float(np.abs(a - b).mean()) > 0.5


def test_the_game_is_found_on_a_second_screen_left_of_the_main_one(monkeypatch):
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    desk = scr.frame(0.0, minimap=False)                    # l'écran principal : pas de jeu dessus
    try:
        rec = _record(monkeypatch, api, lambda: sim.SimCapturer(scr, api.clock, api.render, desk, game_main=False),
                      until=120.0)
    finally:
        api.stop()
    assert rec.status()["state"] == "done", rec.status()["log"][-10:]
    m = _meta(rec)["minimap"]
    assert m["monitor"]["left"] == -1440 and m["region"]["left"] < 0        # coordonnées négatives
    assert m["candidates"] == 1 and m["verified"] is True and m["ambiguous"] is False
    # même seule à l'écran, la minimap est vérifiée : masquée une fois, puis réaffichée
    assert api.render_posts == [{"interfaceMinimap": False}, {"interfaceMinimap": True}]
    assert api.render["interfaceMinimap"] is True
    frames = _frames(rec)
    assert len(frames) > 40 and _moving(frames)
    for f in frames:                                        # aucune image prise pendant que la minimap était masquée
        assert locate.count_structures(f) >= 3
    assert settings.load_config()["minimap_toggle_ok"] is False     # une partie simulée n'apprend rien sur le vrai jeu
    assert _meta(rec)["still_spans"] == []                  # le replay a été filmé en direct du début à la fin


def test_with_a_still_image_of_the_game_on_the_other_screen_the_replay_minimap_is_recorded(monkeypatch):
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)                                # une capture du jeu ouverte sur l'écran principal
    assert locate.find_minimap(still) is not None
    try:
        rec = _record(monkeypatch, api, lambda: sim.SimCapturer(scr, api.clock, api.render, still, game_main=False),
                      until=120.0)
    finally:
        api.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    m = _meta(rec)["minimap"]
    assert m["monitor"]["left"] == -1440, "c'est l'image fixe qui a été prise pour la minimap du replay"
    assert m["candidates"] == 2 and m["verified"] is True and m["ambiguous"] is False
    assert api.render_posts == [{"interfaceMinimap": False}, {"interfaceMinimap": True}]
    assert api.render["interfaceMinimap"] is True           # la minimap du jeu est bien réaffichée
    assert any("Minimap du replay vérifiée" in line for line in status["log"])
    frames = _frames(rec)
    assert len(frames) > 40 and _moving(frames)
    for f in frames:                                        # aucune image prise pendant que la minimap était masquée
        assert locate.count_structures(f) >= 3


def test_if_the_game_ignores_the_request_the_first_minimap_is_kept_and_the_debrief_says_so(monkeypatch, sim_run, tmp_path):
    monkeypatch.setattr(recorder, "PICK_HIDE_S", 1.0)
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    api.render_frozen = True                                # le jeu ne masque pas sa minimap
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)
    try:
        rec = _record(monkeypatch, api, lambda: sim.SimCapturer(scr, api.clock, api.render, still, game_main=False),
                      until=150.0)
    finally:
        api.stop()
    # L'image fixe a été filmée à la place du replay : l'appli s'en rend compte, elle ne bouge jamais.
    spans = _meta(rec)["still_spans"]
    assert len(spans) == 1 and spans[0][0] < 66 and spans[0][1] > 144
    assert "a filmé une image fixe" in pipeline.still_warning(spans, 150.0)
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    m = _meta(rec)["minimap"]
    assert m["candidates"] == 2 and m["verified"] is False and m["ambiguous"] is True
    assert m["monitor"]["left"] == 0                        # la première repérée, comme avant
    assert any("on garde la première" in line for line in status["log"])
    assert api.render_posts[-1] == {"interfaceMinimap": True}

    # Le débrief d'une capture faite dans ce doute le signale.
    copy = tmp_path / "session"
    shutil.copytree(sim_run["dir"], str(copy))
    meta = settings.read_json(str(copy / "meta.json"))
    assert meta["minimap"]["verified"] is True and meta["minimap"]["ambiguous"] is False
    meta["minimap"].update(m)
    settings.write_json(str(copy / "meta.json"), meta)
    a = pipeline.process(str(copy))
    assert any("Plusieurs minimaps étaient visibles" in w for w in a["warnings"])
    assert not any("minimap" in w for w in settings.read_json(os.path.join(sim_run["dir"], "analysis.json"))["warnings"])


def test_the_doubt_sentence_depends_on_what_was_on_screen():
    assert pipeline.minimap_doubt({"candidates": 1, "verified": True, "ambiguous": False}) is None
    assert pipeline.minimap_doubt({}) is None                               # capture d'une version précédente
    assert "Plusieurs minimaps" in pipeline.minimap_doubt({"candidates": 2, "ambiguous": True})
    assert "n'a pas pu vérifier que l'image filmée" in pipeline.minimap_doubt({"candidates": 1, "ambiguous": True})


class _HiddenGame(sim.SimCapturer):
    """Le jeu n'est pas à l'écran (fenêtre réduite ou cachée) pendant les `hidden_for` premières secondes."""
    hidden_for = 1e9

    def _minimap_shown(self):
        self.t0 = getattr(self, "t0", None) or time.time()
        return time.time() - self.t0 >= self.hidden_for and super()._minimap_shown()


def test_a_still_image_alone_is_not_recorded_once_the_game_is_known_to_obey(monkeypatch):
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)
    states = []

    class Late(_HiddenGame):
        hidden_for = 4.0

    def factory():
        cap = Late(scr, api.clock, api.render, still, game_main=False)
        states.append(cap)
        return cap

    try:
        from jungledebrief import lol
        monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
        cfg = settings.load_config()
        cfg.update(speed=40.0, minimap_toggle_ok=True)
        rec = recorder.Recorder(cfg, api=gameapi.GameApi(api.base_url), capturer_factory=factory, simulated=True,
                                preset_meta=game.metadata(), process=False, until=120.0)
        rec.start()
        hints = set()
        t0 = time.time()
        while rec.alive() and time.time() - t0 < 120:
            hints.add(rec.status().get("hint"))
            time.sleep(0.05)
        assert not rec.alive()
    finally:
        api.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    assert "minimap_other" in hints                         # l'appli a dit que ce n'était pas la minimap du replay
    assert any("n'est pas la minimap du replay" in line for line in status["log"])
    m = _meta(rec)["minimap"]
    assert m["monitor"]["left"] == -1440                    # elle a attendu le jeu au lieu de filmer l'image fixe
    assert m["candidates"] == 2 and m["verified"] is True and m["ambiguous"] is False
    assert _moving(_frames(rec))


def test_if_the_replay_never_shows_up_the_capture_goes_on_and_the_debrief_says_so(monkeypatch):
    monkeypatch.setattr(recorder, "PICK_HIDE_S", 1.0)
    monkeypatch.setattr(recorder, "PICK_RETRY_S", 1.5)
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)
    try:
        rec = _record(monkeypatch, api, lambda: _HiddenGame(scr, api.clock, api.render, still, game_main=False),
                      toggle_known=True, until=40.0)
    finally:
        api.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    m = _meta(rec)["minimap"]
    assert m["monitor"]["left"] == 0 and m["candidates"] == 1
    assert m["verified"] is False and m["ambiguous"] is True
    assert len(api.render_posts) == 4                       # deux essais, pas plus
    assert "n'a pas pu vérifier que l'image filmée" in pipeline.minimap_doubt(m)


def test_before_the_game_was_ever_seen_to_obey_a_lone_minimap_is_recorded_as_before(monkeypatch):
    monkeypatch.setattr(recorder, "PICK_HIDE_S", 1.0)
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)
    try:
        rec = _record(monkeypatch, api, lambda: _HiddenGame(scr, api.clock, api.render, still, game_main=False),
                      toggle_known=False, until=40.0)
    finally:
        api.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    m = _meta(rec)["minimap"]
    assert m["monitor"]["left"] == 0 and m["candidates"] == 1
    assert m["verified"] is False and m["ambiguous"] is False       # ni preuve ni indice : pas d'alerte
    assert len(api.render_posts) == 2
    assert pipeline.minimap_doubt(m) is None


def test_a_minimap_that_vanishes_but_never_comes_back_is_not_taken_for_the_replay(monkeypatch):
    monkeypatch.setattr(recorder, "PICK_HIDE_S", 2.0)
    monkeypatch.setattr(recorder, "PICK_SHOW_S", 1.0)
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    api.render_frozen = True
    scr = sim.SimScreen(game)
    still, blank = scr.frame(200.0), scr.frame(0.0, minimap=False)

    class Video(sim.SimCapturer):
        """Sur l'autre écran, une vidéo du jeu dont la minimap disparaît pile pendant le test."""
        def other_image(self):
            return blank if api.render_posts else still

    try:
        rec = _record(monkeypatch, api, lambda: Video(scr, api.clock, api.render, still, game_main=False), until=40.0)
    finally:
        api.stop()
    status = rec.status()
    assert status["state"] == "done", status["log"][-10:]
    m = _meta(rec)["minimap"]
    assert any("n'est pas revenue" in line for line in status["log"])
    assert m["monitor"]["left"] == -1440                    # celle qui est encore à l'écran : le jeu
    assert m["verified"] is False and m["ambiguous"] is True        # mais sans preuve : le débrief le dira
    assert _moving(_frames(rec))


def test_manual_mode_cannot_check_and_keeps_the_first_minimap(monkeypatch):
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    still = scr.frame(200.0)
    try:
        rec = recorder.Recorder(settings.load_config(), mode="manual", api=gameapi.GameApi(api.base_url),
                                simulated=True, process=False)
        cap = sim.SimCapturer(scr, api.clock, api.render, still, game_main=False)
        rec._capturer = cap
        cands = []
        for mon in cap.monitors():
            img = cap.grab(mon)
            cands.append((mon, img, locate.find_minimap(img)))
        assert all(c[2] is not None for c in cands)
        assert rec._pick_live(cands, cands[0]) is cands[0]
        assert rec._minimap_note == {"candidates": 2, "verified": False, "ambiguous": True}
        assert api.render_posts == []                       # sans API, on ne touche pas à l'affichage du jeu
    finally:
        api.stop()


def test_a_real_capture_remembers_that_the_game_hides_its_minimap_on_request():
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)
    try:
        assert settings.load_config()["minimap_toggle_ok"] is False
        rec = recorder.Recorder(settings.load_config(), api=gameapi.GameApi(api.base_url), simulated=False,
                                process=False)
        cap = sim.SimCapturer(scr, api.clock, api.render)
        rec._capturer = cap
        mon = cap.monitors()[0]
        img = cap.grab(mon)
        cand = (mon, img, locate.find_minimap(img))
        picked = rec._pick_live([cand], cand)
        assert picked is not None and rec._minimap_note["verified"] is True
        assert settings.load_config()["minimap_toggle_ok"] is True
    finally:
        api.stop()


# ---------------------------------------------------------------- liste des écrans (méthode de secours, macOS)

class _FakeCoreGraphics:
    """Imite les trois fonctions de CoreGraphics dont l'appli se sert pour lister les écrans."""

    def __init__(self, displays: dict, main: int, listing_fails: bool = False):
        self.displays, self.main, self.listing_fails = displays, main, listing_fails

        def main_id():
            return self.main

        def bounds(display):
            x, y, w, h = self.displays[int(display)]
            return _rect(x, y, w, h)

        def active(most, buf, count_ref):
            if self.listing_fails:
                return 1001
            ids = list(self.displays)[:most]
            for i, d in enumerate(ids):
                buf[i] = d
            count_ref._obj.value = len(ids)
            return 0

        self.CGMainDisplayID = _Fn(main_id)
        self.CGDisplayBounds = _Fn(bounds)
        self.CGGetActiveDisplayList = _Fn(active)


class _Fn:
    def __init__(self, fn):
        self.fn, self.restype, self.argtypes = fn, None, None

    def __call__(self, *args):
        return self.fn(*args)


def _rect(x, y, w, h):
    class P:
        pass
    r, r.origin, r.size = P(), P(), P()
    r.origin.x, r.origin.y, r.size.width, r.size.height = float(x), float(y), float(w), float(h)
    return r


def test_fallback_capture_lists_every_screen_main_one_first():
    cg = _FakeCoreGraphics({7: (-1920, -180, 1920, 1080), 1: (0, 0, 1440, 900)}, main=1)
    assert screen.display_list(cg) == [{"left": 0, "top": 0, "width": 1440, "height": 900},
                                       {"left": -1920, "top": -180, "width": 1920, "height": 1080}]


def test_fallback_capture_keeps_the_main_screen_when_the_others_cannot_be_listed():
    cg = _FakeCoreGraphics({7: (1440, 0, 1920, 1080), 1: (0, 0, 1440, 900)}, main=1, listing_fails=True)
    assert screen.display_list(cg) == [{"left": 0, "top": 0, "width": 1440, "height": 900}]


# ---------------------------------------------------------------- la page de débrief n'est pas une minimap

def _page_with(minimap: np.ndarray) -> np.ndarray:
    page = np.full((900, 1280, 3), 246, np.uint8)
    m = cv2.resize(minimap, (300, 300), interpolation=cv2.INTER_AREA)
    page[340:640, 880:1180] = m
    return page


def test_the_gray_map_of_key_moments_is_not_mistaken_for_the_game_minimap():
    scr = sim.SimScreen(sim.SimGame())
    x, y, w, h = scr.minimap_rect_px
    minimap = scr.frame(0.0)[y:y + h, x:x + w]
    assert locate.find_minimap(_page_with(minimap)) is not None          # en couleurs, elle serait repérée
    gray = cv2.cvtColor(cv2.cvtColor(minimap, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert locate.find_minimap(_page_with(gray)) is None
    assert locate.find_minimap(_page_with((gray * 0.5).astype(np.uint8))) is None   # et assombrie, comme sur la page


# ---------------------------------------------------------------- image figée pendant que le replay avance

def test_a_display_that_freezes_while_the_replay_goes_on_is_reported(monkeypatch, sim_run):
    game = sim.SimGame()
    api = sim.SimApiServer(game).start()
    scr = sim.SimScreen(game)

    class Frozen(sim.SimCapturer):
        """Entre 3:20 et 4:20 de jeu, la fenêtre du jeu n'est plus redessinée (elle garde sa dernière image)."""
        def grab(self, region):
            t = self.clock.now()
            if 200.0 <= t <= 260.0 and region["width"] < 1000:
                self.kept = getattr(self, "kept", None)
                if self.kept is None:
                    self.kept = super().grab(region)
                return self.kept.copy()
            self.kept = None
            return super().grab(region)

    try:
        rec = _record(monkeypatch, api, lambda: Frozen(scr, api.clock, api.render), until=330.0)
    finally:
        api.stop()
    assert rec.status()["state"] == "done", rec.status()["log"][-10:]
    spans = _meta(rec)["still_spans"]
    assert len(spans) == 1 and 196 <= spans[0][0] <= 204 and 256 <= spans[0][1] <= 264, spans
    text = pipeline.still_warning(spans, 330.0)
    assert "restée figée de %s à %s" % tuple(geo.fmt_time(v) for v in spans[0]) in text and "arrière-plan" in text
    # une capture normale, d'un bout à l'autre de la partie, n'a aucun passage figé
    assert settings.read_json(os.path.join(sim_run["dir"], "meta.json"))["still_spans"] == []
    assert pipeline.still_warning([], 420.0) is None and pipeline.still_warning(None, 420.0) is None


# ---------------------------------------------------------------- bouton « Tester la capture »

def test_the_screen_test_looks_at_every_screen(monkeypatch):
    from jungledebrief import server

    game = sim.SimGame()
    api = sim.SimApiServer(game)                            # pas démarré : seule son horloge sert ici
    scr = sim.SimScreen(game)
    desk = scr.frame(0.0, minimap=False)
    app = server.App(demo=False)
    monkeypatch.setattr(screen, "permission_state", lambda: True)

    # le jeu est sur le second écran : avant, seul l'écran principal était regardé
    monkeypatch.setattr(screen, "open_capturer", lambda: sim.SimCapturer(scr, api.clock, None, desk, game_main=False))
    r = app.test_capture()
    assert r["ok"] and r["found"] is True and r["screens"] == 2 and r["screen"] == 2 and r["matched"] >= 12

    # aucun jeu à l'écran : on montre l'écran principal
    monkeypatch.setattr(screen, "open_capturer",
                        lambda: sim.SimCapturer(scr, api.clock, {"interfaceMinimap": False}, desk, game_main=False))
    r = app.test_capture()
    assert r["ok"] and r["found"] is False and r["screens"] == 2 and r["screen"] == 1 and r["image"].startswith("data:image/jpeg")

    # un seul écran, comme avant
    monkeypatch.setattr(screen, "open_capturer", lambda: sim.SimCapturer(scr, api.clock))
    r = app.test_capture()
    assert r["ok"] and r["found"] is True and r["screens"] == 1 and r["screen"] == 1
    api.httpd.server_close()
