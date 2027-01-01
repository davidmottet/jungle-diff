"""La petite appli : le parcours complet avec le replay simulé et un faux site, puis chaque écran de problème."""
from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import pytest

from faux_site import TOKEN, FakeSite, add_game, site, wait_for      # noqa: F401  (site : fixture)
from local import POST, call
from test_session import World
from jungledebrief import gameapi, guide, lol, pipeline, pont, recorder, releve, screen, server, session, settings, sync, systeme
from jungledebrief.ecoute import LocalServer

NUMBER = 7000000301


class Small(World):
    """Le Mac simulé, avec la petite appli ouverte et une personne devant."""

    def __init__(self, install, monkeypatch):
        self.pages: list = []                   # pages ouvertes dans le navigateur
        monkeypatch.setattr(server.App, "open_page", lambda _app, url: self.pages.append(url) or True)
        monkeypatch.setattr(guide, "COUNTDOWN_S", 0.5)
        monkeypatch.setattr(guide, "CHECK_S", 0.2)
        monkeypatch.setattr(screen, "permission_state", lambda: True)
        super().__init__(install, monkeypatch, full=False)

    def view(self) -> dict:
        return self.app.chain.view()

    def do(self, action: str, **body) -> dict:
        return self.app.chain.do(action, body)

    def see(self, name: str, timeout: float = 20.0) -> dict:
        return self.until(lambda: self.view()["ecran"] == name and self.view(), timeout, "l'écran « %s », pas « %s »" % (
            name, self.view()["ecran"]))

    def ready_to_film(self, site) -> None:      # noqa: F811
        """Relié et préparé, comme tous les jours."""
        lol.enable_replay_api(self.app.config())
        assert self.app.outbox.connect(site.code)["ok"]
        self.see("attente")


@pytest.fixture
def small(fake_install, monkeypatch):
    w = Small(fake_install, monkeypatch)
    yield w
    w.stop()


# --------------------------------------------------------------------------- le parcours complet
def test_the_first_time_from_the_address_to_the_debrief(small, site):      # noqa: F811
    w = small
    w.see("adresse")
    assert w.do("adresse", texte="pas une adresse !")["ok"] is False and w.view()["ecran"] == "adresse"
    # relier : le site s'ouvre, le même code des deux côtés, puis « Autoriser »
    assert w.do("adresse", texte=site.url)["ok"]
    view = w.see("code")
    assert w.pages == [site.url + "/relier/?code=" + view["code"]] and view["code"] == site.asked[0]["code"]
    site.decide("accepte")
    # préparer le jeu, une seule fois
    w.see("preparation")
    assert w.do("preparer")["ok"] and lol.cfg_state(w.app.config())["enabled"]
    assert w.see("attente")["etape"] == 1
    # le replay s'ouvre : tout s'enchaîne sans un clic
    w.watch(w.download(NUMBER, age=90 * 86400))                                # même un vieux replay
    w.see("trouve")
    w.see("capture", 30)
    assert w.view()["occupe"] is True and w.view()["etape"] == 2
    w.see("lecture", 90)
    view = w.see("fini", 200)
    assert view["occupe"] is False and view["coupee"] is None
    # la partie est visible sur le site, et le bouton ouvre la bonne
    uid = releve.uid_for("", {"replay": {"game_id": NUMBER}})
    assert list(site.games) == [uid] and len(site.posts) == 1 and site.posts[0]["me"]["champion"]
    assert w.do("voir")["ok"] and w.pages[-1] == site.url + "/#/d/" + site.games[uid]["id"]
    # le même replay, encore ouvert, n'est pas refilmé
    w.nothing_starts(1.0)
    assert w.view()["ecran"] == "fini"


def test_nothing_of_the_game_ever_reaches_the_window(small, site, sim_run):      # noqa: F811
    """Ni résultat, ni champion, ni pseudo, ni code secret : dans l'état comme dans les réglages, du début à la fin."""
    w, seen = small, []
    w.ready_to_film(site)
    w.watch(w.download(NUMBER))

    def done():
        now = w.view()                                      # lu une seule fois : l'écran peut changer entre deux regards
        seen.append(json.dumps([now, dict(w.app.chain.options(), nom="")], ensure_ascii=False))
        return now["ecran"] == "fini"
    w.until(done, 250, "la fin")
    assert w.app.chain.options()["nom"] == "Moi"            # seule exception : ton propre nom, dans tes réglages
    said = " ".join(seen)
    game = sim_run["game"]
    assert {json.loads(s)[0]["ecran"] for s in seen} >= {"trouve", "capture", "lecture", "fini"}
    for word in [p["champion"] for p in game.players] + [p["name"].split("#")[0] for p in game.players if len(p["name"]) > 5] \
            + [TOKEN, "win", "kills", "summary"]:
        assert word not in said, word


# --------------------------------------------------------------------------- avant de filmer
def test_time_to_say_no_then_change_your_mind(small, site, monkeypatch):      # noqa: F811
    w = small
    w.ready_to_film(site)
    monkeypatch.setattr(guide, "COUNTDOWN_S", 30.0)
    w.watch(w.download(NUMBER))
    assert 0 < w.see("trouve")["dans"] <= 30
    assert w.do("pas_celui_la")["ok"]
    w.see("laisse")
    w.nothing_starts(0.8)
    assert w.do("filmer")["ok"]
    w.see("capture", 30)
    assert w.do("arreter")["ok"]
    w.see("laisse")                                                             # arrêté : on ne le relance pas dans ton dos
    w.nothing_starts(0.8)
    w.close()
    w.see("attente")
    assert site.posts == []


def test_a_game_already_sent_is_recognised(small, site):      # noqa: F811
    """Envoyée d'ici ou d'un autre ordinateur : l'appli le dit au lieu de la refilmer."""
    w = small
    w.ready_to_film(site)
    uid = releve.uid_for("", {"replay": {"game_id": NUMBER}})
    site.games[uid] = {"id": "0b0e7f0e-0000-4000-8000-000000000001"}
    path = w.download(NUMBER)
    w.watch(path)
    w.see("deja")
    w.nothing_starts(0.8)
    assert w.do("voir")["ok"] and w.pages[-1].endswith("/#/d/0b0e7f0e-0000-4000-8000-000000000001")
    assert w.do("filmer")["ok"]                                                # « La refilmer »
    w.see("capture", 30)
    w.do("arreter")
    w.see("laisse")
    w.close()
    w.see("attente")
    w.watch(path)
    w.see("deja")
    w.close()
    w.see("attente")                                                           # refermée : place à la suivante


def test_a_game_already_filmed_here_is_only_sent(small, site):      # noqa: F811
    w = small
    add_game("20260101-100000", game_id=NUMBER)
    settings.save_config({"old_offered": True})
    w.ready_to_film(site)
    w.watch(w.download(NUMBER), named=False)                                   # nom caché : reconnue par sa durée
    assert w.see("fini")["encore"] is True and w.app.recorder is None
    assert [p["order"] for p in site.posts] == [NUMBER]


def test_a_real_game_is_left_alone(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    w.play()
    w.see("en_partie")
    w.nothing_starts(0.8)
    assert w.priority == [True]
    w.close()
    w.see("attente")
    assert w.priority == [True, False]


def test_a_look_at_the_very_start_does_not_lose_the_end(small, site, monkeypatch):      # noqa: F811
    """La fenêtre demande des nouvelles juste avant que la capture démarre : elle ne doit pas la croire déjà finie."""
    from jungledebrief import recorder
    w = small
    w.ready_to_film(site)
    real = recorder.Recorder.start
    monkeypatch.setattr(recorder.Recorder, "start", lambda self: (w.view(), real(self)))
    w.watch(w.download(NUMBER))
    w.see("capture", 30)
    assert w.app.chain.replay["state"] == "filmed"
    w.app.recorder.cancel()
    w.see("laisse")                                                            # la vraie fin, elle, est bien vue


def test_chaining_does_not_wait_for_a_click(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    assert w.do("reglages", jours=3)["ok"] and settings.load_config()["frames_days"] == 3
    w.app.chain.last = {"state": "known", "sid": None, "url": site.url + "/#/d/x"}
    w.watch(w.download(NUMBER))
    w.see("capture", 30)


class Reading:
    """La lecture des images, retenue tant que le test ne l'a pas laissée partir.

    Elle est longue, et tous ces replays montrent la même partie simulée : faite une fois pour de bon, elle est reprise."""

    def __init__(self, monkeypatch):
        self.go, self.began, self.slow, self.broken = threading.Event(), [], [], set()
        real, done = pipeline.process, []

        def process(session_dir, progress=None, log=None, calm=None):
            self.began.append(os.path.basename(session_dir))
            while not self.go.wait(0.05):
                progress(0.2, "")                                              # c'est là qu'un arrêt est vu
                self.slow.append(calm())
            if os.path.basename(session_dir) in self.broken:
                raise RuntimeError("Les images sont illisibles.")
            if not done:
                real(session_dir, progress=progress, log=log, calm=calm)
                return done.append(session_dir)
            for name in ("positions.json", "structs.json", "markers.json", "map.jpg"):
                shutil.copy(os.path.join(done[0], name), session_dir)
            path = os.path.join(session_dir, "meta.json")
            read = settings.read_json(os.path.join(done[0], "meta.json"))
            settings.write_json(path, dict(settings.read_json(path), players=read["players"], length=read["length"]))
            return pipeline.finish(session_dir, progress, log, time.time())
        monkeypatch.setattr(pipeline, "process", process)


def test_you_choose_your_champion_or_not(small, site):      # noqa: F811
    w = small
    w.picks_after = None
    w.ready_to_film(site)
    w.watch(w.download(NUMBER, 180.0), 180.0)
    view = w.see("choisir", 30)
    assert w.asked_you == 1 and 0 < view["dans"] <= recorder.CHOOSE_S and "Moi" not in json.dumps(view)
    time.sleep(0.5)
    assert w.view()["ecran"] == "choisir" and w.api.clock.state()["speed"] == 1.0      # il t'attend, sans accélérer
    assert w.do("sans_suivre")["ok"]
    w.see("capture", 10)
    assert w.app.recorder.meta.get("camera") is None and not w.app.recorder._follow.chosen


def film(w, number: int) -> str:
    """Ouvre ce replay (court) et attend qu'il soit filmé. Renvoie l'identifiant de sa capture."""
    before = w.app.recorder
    w.watch(w.download(number, 180.0), 180.0)
    w.until(lambda: w.app.recorder is not before and w.app.recorder.filming(), 30, "la capture démarre")
    rec = w.app.recorder
    w.until(lambda: rec.state == "processing", 90, "le replay est filmé")
    return rec.session_id


def test_the_next_replay_does_not_wait_for_the_reading(small, site, monkeypatch):      # noqa: F811
    """Trois replays à la suite : chacun est filmé sans attendre que celui d'avant soit lu, et les trois arrivent."""
    w, reading = small, Reading(monkeypatch)
    w.ready_to_film(site)
    sids = [film(w, NUMBER)]
    assert w.see("lecture")["a_lire"] == 1
    path = w.app.chain.replay["path"]
    w.watch(path, 180.0)                                                       # refermé puis rouvert : déjà filmé
    w.nothing_starts(1.0)
    reading.slow.clear()
    sids.append(film(w, NUMBER + 1))
    assert True in reading.slow                                                # lecture au ralenti pendant la capture
    w.until(lambda: reading.slow[-1] is False, 10)                             # puis à pleine vitesse
    sids.append(film(w, NUMBER + 2))
    assert w.see("lecture")["a_lire"] == 3 and w.view()["occupe"] is True
    assert reading.began == sids[:1] and site.posts == []                      # une seule lecture à la fois
    assert all(w.app.busy(sid) for sid in sids)                                # leurs images ne peuvent pas être effacées
    w.app.clean_images()
    assert all(os.listdir(os.path.join(settings.sessions_dir(), sid, "frames")) for sid in sids)
    reading.go.set()
    w.see("fini", 200)
    w.until(lambda: len(site.games) == 3, 30, "les trois parties sont sur le site")
    assert sorted(reading.began) == sorted(sids) and len(site.posts) == 3
    w.until(lambda: w.app.earlier == [], 10)
    assert w.view()["occupe"] is False


def test_a_reading_that_fails_does_not_touch_the_next_replay(small, site, monkeypatch):      # noqa: F811
    w, reading = small, Reading(monkeypatch)
    w.ready_to_film(site)
    first = film(w, NUMBER)
    reading.broken.add(first)
    w.watch(w.download(NUMBER + 1, 240.0), 240.0)
    w.see("capture", 30)
    asked = []
    real = gameapi.GameApi.set_playback
    monkeypatch.setattr(gameapi.GameApi, "set_playback", lambda self, **k: (asked.append(k), real(self, **k))[1])
    reading.go.set()
    w.until(lambda: (w.app.chain.last or {}).get("state") == "error", 20, "l'échec est noté")
    assert w.view()["ecran"] == "capture" and not any(k.get("paused") for k in asked)       # le replay ne s'arrête pas
    w.until(lambda: len(site.games) == 1, 200, "la deuxième arrive quand même")
    assert w.see("echec", 20)["raison"] == "Les images sont illisibles."       # et l'échec de la première est dit
    assert w.do("filmer")["ok"]                                                # « Réessayer » ne refilme pas l'autre
    w.see("attente")
    w.nothing_starts(0.8)


def test_leaving_stops_every_reading(small, site, monkeypatch):      # noqa: F811
    w, _reading = small, Reading(monkeypatch)
    w.ready_to_film(site)
    film(w, NUMBER)
    film(w, NUMBER + 1)
    recs = w.app.recorders()
    assert len(recs) == 2 and all(r.alive() for r in recs)
    for rec in recs:                                                           # ce que fait l'appli en se fermant
        rec.cancel()
    for rec in recs:
        rec.join(5)
    assert [r.state for r in recs] == ["cancelled"] * 2 and not recorder.READING_TURN.locked()


# --------------------------------------------------------------------------- les réglages
def test_every_setting_is_kept_and_checked(small, site, monkeypatch):      # noqa: F811
    w = small
    w.ready_to_film(site)
    before = w.app.chain.options()
    assert (before["suivre"], before["tout_seul"], before["revoir"], before["annonces"], before["client"]) == (True, True, False, "voix", False)
    asked = {"vitesse": 16, "suivre": False, "nom": " Moi ", "tout_seul": False, "revoir": True, "annonces": "texte", "client": True, "jours": 14}
    assert w.do("reglages", **asked)["ok"]
    after = w.app.chain.options()
    assert {k: after[k] for k in asked} == dict(asked, nom="Moi") and after["vitesse"] in after["choix_vitesse"]
    for wrong in ({"vitesse": "vite"}, {"annonces": "fort"}, {"jours": 0}):
        assert w.do("reglages", **wrong)["ok"] is False, wrong
    assert w.app.chain.options() == after
    # les annonces : sans la voix, puis plus du tout
    w.said.clear()
    w.app.announce("Jungle Diff", "Fini.", "Fini")
    assert w.said == [("Jungle Diff", "Fini.")]
    w.do("reglages", annonces="rien")
    w.app.announce("Jungle Diff", "Fini.", "Fini")
    assert len(w.said) == 1


def test_waiting_for_a_click_then_back_to_the_start(small, site, monkeypatch):      # noqa: F811
    w = small
    w.ready_to_film(site)
    w.do("reglages", tout_seul=False, revoir=True)
    w.watch(w.download(NUMBER, 180.0), 180.0)
    assert w.see("trouve")["dans"] is None
    w.nothing_starts(1.5)
    assert w.do("filmer")["ok"]
    w.until(lambda: w.app.recorder and w.app.recorder.state == "processing", 90)
    state = w.api.clock.state()
    assert state["paused"] is True and state["time"] == 0.0 and state["speed"] == 1.0
    told = settings.read_json(os.path.join(w.app.recorder.session_dir, "meta.json"))["camera"]
    assert told["follows"] is True and w.asked_you == 1                        # la caméra est restée sur toi pendant la capture


# --------------------------------------------------------------------------- chaque problème
def test_the_screen_must_be_allowed(small, site, monkeypatch):      # noqa: F811
    w, asked = small, []
    monkeypatch.setattr(screen, "request_permission", lambda: asked.append("macOS"))
    monkeypatch.setattr(systeme, "open_settings", lambda page: asked.append(page) or True)
    monkeypatch.setattr(screen, "permission_state", lambda: False)
    lol.enable_replay_api(w.app.config())
    w.app.outbox.connect(site.code)
    assert w.see("autorisation")["demandee"] is False
    w.watch(w.download(NUMBER))
    w.nothing_starts(0.8)
    w.do("autoriser")
    assert asked == ["macOS", "screen"] and w.view()["demandee"] is True
    assert "rouvre-la" in w.do("verifier")["error"]
    monkeypatch.setattr(screen, "permission_state", lambda: True)
    assert w.do("verifier")["ok"]
    w.see("capture", 30)


def test_the_game_must_be_prepared_then_reopened(small, site):      # noqa: F811
    w = small
    w.app.outbox.connect(site.code)
    w.see("preparation")
    w.procs = [{"pid": 5, "rofl": None, "is_game": True, "replay": True}]      # replay ouvert avant : il ne répond pas
    w.until(lambda: w.app.chain.off_since, 5)
    assert w.do("preparer")["ok"]
    w.see("relancer")
    w.close()
    w.see("attente")
    w.watch(w.download(NUMBER))
    w.see("capture", 30)


def test_a_silent_replay_is_told_after_a_while(small, site, monkeypatch):      # noqa: F811
    w = small
    w.ready_to_film(site)
    monkeypatch.setattr(session, "API_WAIT_S", 0.5)
    w.procs = [{"pid": 5, "rofl": None, "is_game": True, "replay": True}]
    assert w.view()["ecran"] == "attente"                                      # il charge peut-être
    w.see("relancer")


def test_macos_protects_the_game(small, site, monkeypatch):      # noqa: F811
    w, asked = small, []

    def no(*_a):
        raise PermissionError("/un/chemin")
    monkeypatch.setattr(systeme, "open_settings", lambda page: asked.append(page) or True)
    w.app.outbox.connect(site.code)
    w.see("preparation")
    real = lol.enable_replay_api
    monkeypatch.setattr(lol, "enable_replay_api", no)
    assert w.do("preparer")["ok"] and w.view()["ecran"] == "jeu_protege"
    assert w.do("reglages_apps")["ok"] and asked == ["apps"] and w.view()["ecran"] == "preparation"
    monkeypatch.setattr(lol, "enable_replay_api", real)
    w.do("preparer")
    w.see("attente")


def test_the_game_is_nowhere(small, site, tmp_path):      # noqa: F811
    w = small
    os.rename(w.install["cfg"], str(tmp_path / "ailleurs"))
    w.app.outbox.connect(site.code)
    w.see("jeu_introuvable")
    assert "Toujours rien" in w.do("chercher_jeu")["error"]
    w.do("sans_jeu")
    assert w.view()["ecran"] == "attente"
    os.rename(str(tmp_path / "ailleurs"), w.install["cfg"])
    assert w.do("chercher_jeu")["ok"] and w.view()["ecran"] == "preparation"


def test_the_minimap_is_missing(small, site, monkeypatch):      # noqa: F811
    """Cachée au départ, puis en cours de route : chaque fois, l'appli attend et reprend seule."""
    from jungledebrief import recorder
    w = small
    w.ready_to_film(site)
    real = time.time
    w.watch(w.download(NUMBER))
    shown = type(w.shown)._minimap_shown
    hidden = {"on": True}
    monkeypatch.setattr(type(w.shown), "_minimap_shown", lambda s: not hidden["on"] and shown(s))
    monkeypatch.setattr(recorder.time, "time", lambda: real() + (13.0 if w.app.recorder and w.app.recorder.state == "waiting_screen"
                                                                 and hidden["on"] else 0.0))
    w.see("minimap", 30)
    hidden["on"] = False
    w.see("capture", 30)
    w.filming(20)
    hidden["on"] = True
    w.see("pause", 30)
    assert w.view()["occupe"] is True
    hidden["on"] = False
    w.see("capture", 30)


def test_another_image_of_the_game(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    w.watch(w.download(NUMBER))
    w.until(lambda: w.view()["occupe"], 20)
    w.app.recorder._set("waiting_screen", hint="minimap_other")
    assert w.view()["ecran"] in ("autre_image", "capture", "prepare")          # il se rétablit aussitôt dans ce monde
    st = dict(w.app.recorder.status(), state="waiting_screen", hint="minimap_other")
    assert w.app.chain._filming(st)[0] == "autre_image"


def test_the_replay_closed_too_early(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    path = w.download(NUMBER)
    w.watch(path)
    w.filming(5)
    w.close()
    assert w.see("trop_court", 60)["minimum"] == 2
    w.until(lambda: w.app.chain.replay is None, 10)
    w.watch(path)                                                              # rouvert : ça repart tout seul
    w.see("capture", 30)


def test_the_replay_closed_halfway_goes_with_what_was_filmed(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    path = w.download(NUMBER)
    w.watch(path)
    w.until(lambda: w.app.recorder and w.app.recorder.game_time > 200, 90)
    w.close()
    assert w.see("lecture", 90)["coupee"] > 150
    assert w.see("fini", 200)["coupee"] > 150 and len(site.posts) == 1


def test_a_failed_capture_can_be_tried_again(small, site, monkeypatch, tmp_path):      # noqa: F811
    from jungledebrief import recorder
    w = small
    w.ready_to_film(site)
    real = recorder.Recorder._record_auto
    monkeypatch.setattr(recorder.Recorder, "_record_auto", lambda self: (_ for _ in ()).throw(RuntimeError("Le replay n'avance plus.")))
    w.watch(w.download(NUMBER))
    assert w.see("echec", 30)["raison"] == "Le replay n'avance plus."
    w.nothing_starts(0.8)
    monkeypatch.setattr(systeme, "downloads_dir", lambda: str(tmp_path))
    out = w.do("diagnostic")
    with zipfile.ZipFile(str(tmp_path / out["fichier"])) as z:
        assert "log.txt" in z.namelist() and "environnement.json" in z.namelist()
    monkeypatch.setattr(recorder.Recorder, "_record_auto", real)
    assert w.do("filmer")["ok"]
    w.see("capture", 30)


def film_with(w, trouble) -> None:
    """Une capture dont l'envoi rencontre ce problème."""
    w.watch(w.download(NUMBER))
    w.see("capture", 30)
    trouble()


def test_a_silent_site_keeps_the_game_and_gets_it_later(small, site, monkeypatch):      # noqa: F811
    w = small
    monkeypatch.setattr(sync, "RETRY_S", (0.1,))
    w.ready_to_film(site)
    film_with(w, lambda: setattr(site, "alive", False))
    w.see("site_muet", 200)
    wait_for(w.app.outbox.idle)                                                # il a cessé d'insister…
    assert w.view()["ecran"] == "site_muet" and len(w.app.outbox.left()) == 1
    w.do("accueil")
    w.close()
    assert w.see("attente")["attendent"] == 1                                  # … mais l'accueil s'en souvient
    monkeypatch.setattr(guide, "RESEND_S", 0.2)
    time.sleep(0.6)
    site.alive = True
    wait_for(lambda: len(site.posts) == 1)                                     # … et elle part toute seule
    w.until(lambda: w.view()["attendent"] == 0, 10)


def test_retry_now(small, site, monkeypatch):      # noqa: F811
    w = small
    monkeypatch.setattr(sync, "RETRY_S", (600.0,))
    w.ready_to_film(site)
    film_with(w, lambda: setattr(site, "alive", False))
    w.see("site_muet", 200)
    site.alive = True
    assert w.do("renvoyer")["ok"]
    w.see("fini")


def test_an_unlinked_computer(small, site):      # noqa: F811
    w = small
    w.ready_to_film(site)
    film_with(w, lambda: setattr(site, "token", "jd_" + "N" * 43))             # révoqué sur le site pendant la capture
    w.see("delie", 200)
    assert w.do("relier")["ok"]
    w.see("code")
    site.decide("accepte")
    w.see("fini", 30)                                                          # la partie gardée est partie toute seule
    assert len(site.posts) == 1


@pytest.mark.parametrize("answer,name", [
    ((426, {"error": "x"}), "appli_ancienne"),
    ((403, {"error": "x", "code": "plugin_old"}), "appli_ancienne"),
    ((400, {"error": "Cet envoi vient d'un plugin trop ancien : mets le plugin à jour."}), "appli_ancienne"),
    ((403, {"error": "Change d'abord ton mot de passe."}), "compte"), ((413, {"error": "Ton compte n'a plus de place."}), "refusee")])
def test_what_the_site_can_refuse(small, site, answer, name):      # noqa: F811
    w = small
    add_game("20260101-100000", game_id=NUMBER)
    settings.save_config({"old_offered": True})
    w.ready_to_film(site)
    site.answers.append(("POST", *answer, None))
    w.app.chain._watch_replay({"path": w.download(NUMBER), "length": 420.0, "named": True})
    view = w.see(name)
    if name in ("compte", "refusee"):
        assert answer[1]["error"].rstrip(".") in view["raison"]
    assert w.do("ouvrir_site")["ok"] and w.pages[-1] == site.url + "/appareils/"
    assert w.do("renvoyer")["ok"]
    w.see("fini")


# --------------------------------------------------------------------------- relier, délier, parties d'avant
def test_old_games_are_offered_once(small, site):      # noqa: F811
    w = small
    add_game("20260101-100000", game_id=7000000001)
    add_game("20260102-100000", game_id=7000000002, me=False)                  # « qui es-tu » : ça se choisit sur le site
    lol.enable_replay_api(w.app.config())
    w.app.outbox.connect(site.code)
    assert w.see("anciennes")["combien"] == 2
    assert w.do("anciennes", oui=True)["ok"]
    wait_for(lambda: len(site.posts) == 2)
    assert site.posts[1]["me"] is None
    w.see("attente")
    w.do("delier")
    w.see("connexion")
    add_game("20260103-100000", game_id=7000000003)
    w.app.outbox.connect(site.code)
    w.see("attente")
    time.sleep(0.5)
    assert w.view()["ecran"] == "attente"


def test_old_games_can_stay_here(small, site):      # noqa: F811
    w = small
    add_game("20260101-100000")
    lol.enable_replay_api(w.app.config())
    w.app.outbox.connect(site.code)
    w.see("anciennes")
    assert w.do("anciennes", oui=False)["ok"] and w.view()["ecran"] == "attente"
    time.sleep(0.5)
    assert site.posts == [] and settings.load_config()["old_offered"] is True and len(w.app.sessions()) == 1


def test_a_link_asks_first(small, site):      # noqa: F811
    w = small
    assert w.do("lien", lien="jungle-diff://relier?site=" + site.url)["ok"]
    view = w.view()
    assert view["ecran"] == "confirmer" and view["hote"] == sync.host_of(site.url) and view["remplace"] is None
    assert site.requests == [] and w.pages == []                               # rien n'est parti
    w.do("confirmer", oui=False)
    assert w.view()["ecran"] == "adresse" and site.requests == []
    w.do("lien", lien="jungle-diff://relier?site=" + site.url)
    assert w.do("confirmer", oui=True, hote=view["hote"])["ok"] and w.see("code")
    site.decide("accepte")
    w.see("preparation")
    assert w.do("lien", lien="jungle-diff://relier?site=" + site.url)["ok"] and w.view()["ecran"] == "preparation"   # déjà fait
    w.do("lien", lien="jungle-diff://relier?site=https://autre.example")
    assert w.view()["remplace"] == sync.host_of(site.url)
    w.do("confirmer", oui=False)
    assert sync.load_site()["url"] == site.url
    assert w.do("lien", lien="https://autre.example")["ok"] is False and w.view()["ecran"] == "preparation"


def test_a_link_that_slips_in_before_the_click_is_not_accepted(small, site):      # noqa: F811
    """Une page ouvre un autre lien pendant que tu lis le premier : ton « oui » ne vaut que pour l'adresse que tu as lue."""
    w = small
    w.do("lien", lien="jungle-diff://relier?site=" + site.url)
    read = w.view()["hote"]
    w.do("lien", lien="jungle-diff://relier?site=https://pirate.example")
    for body in ({"oui": True, "hote": read}, {"oui": True}):
        out = w.do("confirmer", **body)
        assert out["ok"] is False and "Relis" in out["error"]
        assert w.view()["ecran"] == "confirmer" and w.view()["hote"] == "pirate.example"
    assert site.requests == [] and w.pages == [] and w.app.chain.pairing.view()["state"] is None


def test_a_site_tried_then_dropped_never_takes_the_place(small, site):      # noqa: F811
    """Un « oui » de trop à un autre site, puis l'appli se ferme : rien ne doit y mener plus tard."""
    other = FakeSite()
    try:
        w = small
        w.ready_to_film(site)
        w.do("lien", lien="jungle-diff://relier?site=" + other.url)
        assert w.do("confirmer", oui=True, hote=sync.host_of(other.url))["ok"]
        assert w.view()["hote"] == sync.host_of(other.url) and w.see("code")
        assert settings.load_config()["site_address"] != other.url and sync.load_site()["url"] == site.url
        w.do("relier")                                                          # « Recommencer » : toujours celui-là
        assert len(other.asked) == 2 and site.asked == []
        w.do("revenir")
        assert w.view()["ecran"] == "attente"
        w.do("delier")
        assert w.view()["ecran"] == "connexion" and w.view()["hote"] == sync.host_of(site.url)
    finally:
        other.stop()


def test_games_still_waiting_are_offered_after_an_unlink(small, site, monkeypatch):      # noqa: F811
    """Délier efface la file d'attente. Relié à nouveau, ce qui n'était pas parti est proposé, pas oublié."""
    w = small
    monkeypatch.setattr(sync, "RETRY_S", (600.0,))
    sid = "20260101-100000"
    add_game(sid)
    settings.save_config({"old_offered": True})
    w.ready_to_film(site)
    site.alive = False
    w.app.outbox.send(sid)
    wait_for(lambda: w.app.outbox.trouble() == "down")
    w.do("delier")
    site.alive = True
    w.app.outbox.connect(site.code)
    assert w.see("anciennes")["combien"] == 1
    w.do("anciennes", oui=True)
    wait_for(lambda: len(site.posts) == 1)


@pytest.mark.parametrize("answer,name", [((403, {"error": "Change d'abord ton mot de passe."}), "compte"), ((426, {}), "appli_ancienne")])
def test_what_the_site_wants_is_told_after_a_restart(small, site, monkeypatch, answer, name):      # noqa: F811
    """La partie gardée repart à l'ouverture. Si le site attend toujours quelque chose, l'appli le dit, une fois."""
    w = small
    add_game("20260101-100000")
    settings.save_config({"old_offered": True})
    w.ready_to_film(site)
    site.answers.append(("POST", *answer, None))
    w.app.outbox.send("20260101-100000")
    assert w.see(name)["rappel"] is True
    w.do("accueil")                                                            # « Plus tard » : les réglages restent à portée
    time.sleep(0.5)
    assert w.view()["ecran"] == "attente" and w.view()["attendent"] == 1 and site.posts == []
    monkeypatch.setattr(guide, "RESEND_S", 0.2)
    if name == "appli_ancienne":                                               # inutile d'insister avec la même version
        time.sleep(0.6)
        assert site.posts == []
        w.do("renvoyer")
    wait_for(lambda: len(site.posts) == 1)                                     # réglé sur le site : elle part sans un clic


def test_refused_expired_and_the_pasted_code(small, site):      # noqa: F811
    w = small
    w.do("adresse", texte=site.url)
    site.decide("refuse")
    w.see("refus")
    w.do("relier")
    w.see("code")
    site.decide("expire")
    w.see("expire")
    w.do("revenir")
    assert w.view()["ecran"] == "connexion"                                    # l'adresse est retenue
    w.do("autre_adresse")
    assert w.view()["ecran"] == "adresse" and w.view()["retour"] is True
    assert w.do("adresse", texte=site.url + "#jd_" + "z" * 43)["ok"] is False
    assert w.do("adresse", texte=site.code)["ok"]                              # le secours
    w.see("preparation")
    assert w.app.chain.options()["relie"]["user"] == "compte"
    out = w.do("delier")
    assert sync.load_site() is None and w.view()["ecran"] == "connexion"
    assert out["ok"] and "ici et sur ton site" in out["mot"] and site.unlinked == 1
    w.do("adresse", texte=site.code)
    site.alive = False
    out = w.do("delier")
    assert out["ok"] and "n'a pas confirmé" in out["mot"] and w.view()["ecran"] == "connexion"


# --------------------------------------------------------------------------- la fenêtre et ses protections
@pytest.fixture
def window(small):
    httpd = LocalServer(("127.0.0.1", 0), server.make_handler(small.app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def test_the_window_shows_one_screen_and_nothing_else(window):
    conn = http.client.HTTPConnection("127.0.0.1", window, timeout=20)
    conn.request("GET", "/")
    resp = conn.getresponse()
    page, policy = resp.read().decode("utf-8"), resp.getheader("Content-Security-Policy")
    conn.close()
    assert "script-src 'self'" in policy and "unsafe" not in policy
    assert not re.search(r"\son\w+=|\sstyle=|<style|https?://", page) and "<script>" not in page
    wanted = re.findall(r'"/static/([^"]+)"', page)
    assert wanted == ["base.css", "petite.css", "base.js", "petite.js"]
    for name in wanted:
        status, body = call(window, "GET", "/static/" + name)
        assert status == 200
        assert not any(word in body.decode("utf-8") for word in ("innerHTML", "insertAdjacentHTML", "eval(", "@import", "url("))
    assert call(window, "GET", "/api/petite")[1]["ecran"] == "adresse"
    assert set(call(window, "GET", "/api/petite/reglages")[1]) == {
        *guide.SETTINGS, "choix_jours", "choix_vitesse", "relie", "version", "capture"}
    for path in ("/api/state", "/api/rules", "/api/style", "/api/chain", "/api/record/preview.jpg", "/api/brief/x", "/api/session/x"):
        assert call(window, "GET", path)[0] == 404, path                       # l'interface complète n'est pas là
    for path in ("/api/record/start", "/api/site/connect", "/api/config", "/api/session/x/delete"):
        assert call(window, "POST", path, {}, POST)[0] == 404, path


def test_the_local_server_keeps_its_guards(window):
    lien = {"lien": "jungle-diff://relier?site=https://pirate.example"}
    assert call(window, "POST", "/api/petite/lien", lien)[0] == 403                                       # sans l'en-tête
    assert call(window, "POST", "/api/petite/lien", lien, dict(POST, Host="pirate.example"))[0] == 403
    assert call(window, "GET", "/api/petite", headers={"Host": "pirate.example"})[0] == 403
    assert call(window, "GET", "/api/petite", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert call(window, "GET", "/api/petite")[1]["ecran"] == "adresse"
    for action in ("inconnue", "", "__init__", "open", "../lien"):
        assert call(window, "POST", "/api/petite/" + action, {}, POST)[1]["ok"] is False, action


def test_every_screen_has_its_words():
    """Un écran que guide.py peut demander et que la fenêtre ne connaît pas s'afficherait comme un arrêt."""
    here = os.path.dirname(guide.__file__)
    with open(os.path.join(here, "web", "petite.js"), encoding="utf-8") as f:
        script = f.read()
    known = set(re.findall(r"^  (\w+): (?:\(\)|d) =>", script.split("const SCREENS")[1].split("const LOCAL")[0], re.M))
    with open(guide.__file__, encoding="utf-8") as f:
        code = f.read()
    asked = set(guide.STEP) | set(guide.FILMING.values()) | set(re.findall(r'return "(\w+)"', code)) \
        | set(re.findall(r'return "(\w+)", ', code))
    assert len(asked) > 25 and asked <= known and known - asked <= {"arret"}, asked ^ known
    actions = set(re.findall(r'ask\([^"]*"[^"]*", "(\w+)"', script)) | set(re.findall(r'"(\w+)", \{oui', script))
    assert actions and actions <= guide.ACTIONS, actions - guide.ACTIONS


def test_a_button_only_answers_for_what_you_read():
    """Vérifié à l'écran avec un vrai navigateur ; ici, on garde seulement que rien ne l'enlève."""
    with open(os.path.join(os.path.dirname(guide.__file__), "web", "petite.js"), encoding="utf-8") as f:
        script = f.read()
    assert "{oui: true, hote: d.hote}" in script                               # l'adresse lue part avec le « oui »
    assert "JSON.stringify([name, s.title, s.strong," in script                # et une autre adresse redessine l'écran
    assert script.count("if (tooSoon()) return;") == 1 and "tooSoon() ? null : sure" in script     # ni double-clic, ni surprise


def test_the_test_mode_opens_its_own_replay(fake_install, monkeypatch, site):      # noqa: F811
    """Le mode test ne regarde ni le vrai jeu ni le vrai écran, et refait tout le parcours."""
    monkeypatch.setattr(lol, "games", lambda: (_ for _ in ()).throw(AssertionError("le vrai ordinateur est regardé")))
    monkeypatch.setattr(guide, "DEMO_OPENS_S", 0.2)
    monkeypatch.setattr(guide, "COUNTDOWN_S", 0.2)
    settings.save_config(dict(fake_install["config"], speed=16.0))
    app = server.App(demo=True, full=False)
    assert app.outbox.connect(site.code)["ok"]
    app.start_background()
    try:
        wait_for(lambda: app.chain.view()["ecran"] == "capture", 30)
        app.chain.do("arreter", {})
        wait_for(lambda: app.chain.view()["ecran"] == "laisse", 20)
    finally:
        app.chain.set(False)


# --------------------------------------------------------------------------- une seule copie
def start(home, *args) -> subprocess.Popen:
    env = dict(os.environ, JUNGLEDEBRIEF_HOME=str(home), PYTHONPATH=os.path.dirname(os.path.dirname(guide.__file__)),
               PYTHONDONTWRITEBYTECODE="1")
    return subprocess.Popen([sys.executable, "-m", "jungledebrief", "--demo", "--no-browser", "--port", "18790", *args], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def test_only_one_copy_runs(tmp_path):
    home = tmp_path / "donnees"
    home.mkdir()
    first = start(home)
    try:
        wait_for(lambda: first.poll() is not None or os.path.exists(str(home / "ouverte.json")), 120)   # Mac de GitHub, lent
        assert first.poll() is None, first.stdout.read()
        port = settings.read_json(str(home / "ouverte.json"))["port"]
        second = start(home, "jungle-diff://relier?site=https://site.example")
        assert second.wait(120) == 0 and "déjà ouverte" in second.stdout.read()
        view = call(port, "GET", "/api/petite")[1]
        assert view["ecran"] == "confirmer" and view["hote"] == "site.example"        # le lien est arrivé à la première
        assert call(port, "GET", "/api/version")[1]["demo"] is True
    finally:
        first.kill()
        first.wait(10)
        first.stdout.close()
    third = start(home)                                                         # tuée net : rien ne bloque la suivante
    try:
        wait_for(lambda: "lancé" in (third.stdout.readline() or ""), 120)
    finally:
        third.kill()
        third.wait(10)
        third.stdout.close()


def test_the_small_app_does_without_the_analysis(monkeypatch):
    monkeypatch.setattr(pont, "_modules", {"brief": object()})
    assert pont.present()
    pont.close()
    assert not pont.present()

