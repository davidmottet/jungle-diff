"""Envoi vers le site : ce qui part, ce qui ne part jamais, et ce qui se passe quand ça échoue."""
from __future__ import annotations

import io
import json
import os
import stat
import time
import zipfile

import pytest

from faux_site import TOKEN, FakeSite, add_game, edit, site, states, wait_for      # noqa: F401  (site : fixture)
from jungledebrief import releve, retention, server, settings, sync


# ------------------------------------------------------------------ connexion
def test_connection_code():
    ok = sync.parse_code
    assert ok("https://site.example#" + TOKEN) == ("https://site.example", TOKEN)
    assert ok(" https://Site.Example:8443/#%s \n" % TOKEN) == ("https://site.example:8443", TOKEN)
    assert ok("http://localhost:8000#" + TOKEN) == ("http://localhost:8000", TOKEN)
    assert ok("http://127.0.0.1#" + TOKEN) == ("http://127.0.0.1", TOKEN)
    bad = ["", "bonjour", TOKEN, "https://site.example", "https://site.example#jd_court", "ftp://site.example#" + TOKEN,
           "http://site.example#" + TOKEN, "http://localhost.pirate.example#" + TOKEN, "file:///etc/passwd#" + TOKEN,
           "https://moi:mdp@site.example#" + TOKEN, "https://site.example/chemin#" + TOKEN,
           "https://site.example?x=1#" + TOKEN, "https://site.example:abc#" + TOKEN, "https://#" + TOKEN,
           "https://site.example#" + TOKEN + "x", "https://site.exa\u200bmple#" + TOKEN]
    for code in bad:
        with pytest.raises(sync.SyncError) as e:
            ok(code)
        assert "jd_A" not in str(e.value) and "site.example" not in str(e.value), code


def test_the_code_is_kept_private(site):      # noqa: F811
    app = server.App()
    os.umask(0o022)
    out = app.outbox.connect(site.code)
    assert out["ok"] is True and out["site"]["host"] == site.url[len("http://"):] and out["site"]["auto"] is True
    assert stat.S_IMODE(os.stat(sync.site_path()).st_mode) == 0o600
    app.outbox.set_auto(False)
    assert stat.S_IMODE(os.stat(sync.site_path()).st_mode) == 0o600
    assert sync.load_site()["token"] == TOKEN and app.outbox.state()["auto"] is False
    assert TOKEN not in json.dumps(app.outbox.state())
    assert app.outbox.disconnect() == {"ok": True, "site": {"connected": False}, "told": True} and site.unlinked == 1
    assert not os.path.exists(sync.site_path()) and app.outbox.set_auto(True)["ok"] is False


def test_unlinking_tells_the_site_but_never_waits_for_it(site, monkeypatch):      # noqa: F811
    app = server.App()

    def leave() -> tuple[bool, float]:
        assert app.outbox.connect(site.code)["ok"]
        t0 = time.monotonic()
        prepare()
        out = app.outbox.disconnect()
        assert out["ok"] is True and sync.load_site() is None                  # délié ici, quoi que dise le site
        return out["told"], time.monotonic() - t0
    prepare = lambda: None                                                                      # noqa: E731
    assert leave()[0] is True and site.unlinked == 1
    method, _path, headers = next(r for r in site.requests if r[1] == "/api/v1/delier")
    assert method == "POST" and headers["Authorization"] == "Bearer " + TOKEN                    # lui, et aucun autre
    assert app.outbox.disconnect()["told"] is True and site.unlinked == 1                        # rien à délier
    for status, told in ((401, True), (404, False), (500, False), (302, False)):                 # déjà retiré ; site trop ancien
        prepare = lambda: site.answers.append(("POST", status, {}, {"Location": "https://ailleurs.example/"}))      # noqa: B023, E731
        assert leave()[0] is told, status
    prepare = lambda: setattr(site, "alive", False)                                              # noqa: E731
    assert leave()[0] is False
    site.alive = True
    monkeypatch.setattr(sync, "UNLINK_S", 0.3)
    prepare = lambda: monkeypatch.setattr(sync, "request", lambda *a, **k: time.sleep(3) or {})        # noqa: E731
    told, took = leave()
    assert told is False and took < 2                                                            # un site qui traîne ne bloque rien


def test_a_refused_or_wrong_address_is_not_saved(site):      # noqa: F811
    app = server.App()
    out = app.outbox.connect(site.url + "#jd_" + "z" * 43)
    assert out["ok"] is False and "ne reconnaît plus ton code" in out["error"]
    site.answers.append(("GET", 200, b"<html>autre chose</html>", None))
    assert "ne répond pas comme un site Jungle Diff" in app.outbox.connect(site.code)["error"]
    site.answers.append(("GET", 302, {}, {"Location": site.url + "/ailleurs"}))
    assert "autre adresse" in app.outbox.connect(site.code)["error"]
    assert not any(path == "/ailleurs" for _m, path, _h in site.requests)      # la redirection n'est pas suivie
    assert "joindre" in app.outbox.connect("http://127.0.0.1:9#" + TOKEN)["error"]
    assert sync.load_site() is None


def test_https_checks_the_certificate():
    """Le contexte TLS vérifie toujours le certificat et le nom, et un fichier d'autorité en plus ne change pas ça."""
    import ssl
    settings.save_config({"site_ca": None})
    opener = sync._opener("https://site.example")
    ctx = next(h._context for h in opener.handlers if type(h).__name__ == "HTTPSHandler")
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
    settings.save_config({"site_ca": "/absent.pem"})
    with pytest.raises(sync.SyncError, match="site_ca"):
        sync._opener("https://site.example")


# ---------------------------------------------------------------------- envoi
def test_simulated_games_only_go_to_a_local_site_in_demo_mode(site):      # noqa: F811
    add_game("20260101-100000", simulated=True)
    app = server.App(demo=False)
    app.outbox.connect(site.code)
    assert app.outbox.send("20260101-100000")["ok"] is False and states(app) == {"20260101-100000": None}
    app.outbox.after_analysis("20260101-100000")
    assert app.outbox.send_all()["queued"] == 0
    demo = server.App(demo=True)
    remote = {"url": "https://site.example", "token": TOKEN}
    assert demo.outbox.allowed({"simulated": True}, remote) is False
    assert demo.outbox.allowed({"simulated": True}, sync.load_site()) is True
    assert demo.outbox.send("20260101-100000")["ok"] is True
    wait_for(demo.outbox.idle)
    assert len(site.posts) == 1 and site.posts[0]["simulated"] is True


def test_a_debrief_without_a_chosen_player_waits(site):      # noqa: F811
    add_game("20260101-100000", me=False)
    app = server.App()
    app.outbox.connect(site.code)
    assert states(app) == {"20260101-100000": "no_me"}
    out = app.outbox.send("20260101-100000")
    assert out["ok"] is False and "ton joueur" in out["error"]
    app.outbox.after_analysis("20260101-100000")
    assert app.outbox.send_all() == {"ok": True, "queued": 0, "no_me": 1} and site.posts == []


def test_send_all_skips_what_is_already_there(site):      # noqa: F811
    app = server.App()
    add_game("20260101-100000", game_id=7000000001)
    add_game("20260102-100000", game_id=7000000002)
    add_game("20260103-100000", game_id=7000000002)                                     # la même, capturée deux fois
    add_game("20260104-100000", game_id=7000000004, status="error")
    app.outbox.connect(site.code)
    assert app.outbox.send_all() == {"ok": True, "queued": 2, "no_me": 0}
    wait_for(app.outbox.idle)
    assert [p["order"] for p in site.posts] == [7000000001, 7000000002]
    assert site.posts[0]["format"] == releve.FORMAT == 2
    assert states(app) == {"20260101-100000": "sent", "20260102-100000": "older", "20260103-100000": "sent",
                           "20260104-100000": None}
    assert "à nouveau" in app.outbox.send("20260102-100000")["error"]
    assert app.outbox.send_all()["queued"] == 0
    # une partie effacée sur le site redevient « pas encore envoyée »
    del site.games[site.posts[0]["uid"]]
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle)
    assert len(site.posts) == 3


def test_a_debrief_already_sent_in_the_old_format_goes_again_as_a_releve(site, monkeypatch):      # noqa: F811
    """Le site n'a que l'ancien débrief, qu'il ne peut pas recalculer : « Tout envoyer » lui donne le relevé."""
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    monkeypatch.setattr(releve, "FORMAT", 1)
    app.outbox.send("20260101-100000")
    wait_for(app.outbox.idle)
    assert states(app) == {"20260101-100000": "sent"}
    monkeypatch.setattr(releve, "FORMAT", 2)
    assert states(server.App()) == {"20260101-100000": "changed"}
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle)
    assert site.posts[-1]["format"] == 2 and len(site.games) == 1


def test_retries_then_success(site, monkeypatch):      # noqa: F811
    monkeypatch.setattr(sync, "RETRY_S", (0.05, 0.05))
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    site.answers += [("POST", 503, {}, None), ("POST", 500, {}, None), ("POST", 429, {}, {"Retry-After": "1"})]
    t0 = time.time()
    app.outbox.send("20260101-100000")
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())
    assert time.time() - t0 >= 1.0                                                       # l'attente demandée est tenue
    assert states(app) == {"20260101-100000": "sent"} and app.outbox.state()["error"] is None


def test_a_site_that_stays_down_stops_the_queue_and_resumes_next_time(site, monkeypatch):      # noqa: F811
    monkeypatch.setattr(sync, "RETRY_S", (0.02,))
    add_game("20260101-100000", game_id=7000000001)
    add_game("20260102-100000", game_id=7000000002)
    app = server.App()
    app.outbox.connect(site.code)
    real = sync.request

    def down(*a, **k):
        raise sync.SyncError("Je n'arrive pas à joindre le site.", retry=True)

    monkeypatch.setattr(sync, "request", down)
    app.outbox._enqueue(["20260101-100000", "20260102-100000"])
    wait_for(app.outbox.idle)
    assert set(states(app).values()) == {"error"} and "joindre" in app.outbox.state()["error"]
    monkeypatch.setattr(sync, "request", real)
    again = server.App()                                                                 # l'appli est relancée
    again.outbox.resume()
    wait_for(lambda: len(site.posts) == 2 and again.outbox.idle())
    assert set(states(again).values()) == {"sent"}


@pytest.mark.parametrize("status,words", [(400, "champ manquant"), (413, "champ manquant"), (403, "champ manquant"), (404, "ne répond pas comme"),
                                          (302, "autre adresse")])
def test_refusals_are_not_retried(site, status, words):      # noqa: F811
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    site.answers.append(("POST", status, {"ok": False, "error": "champ manquant " + TOKEN},
                         {"Location": site.url + "/ailleurs"} if status == 302 else None))
    app.outbox.send("20260101-100000")
    wait_for(app.outbox.idle)
    info = app.sessions()[0]["site"]
    assert info["state"] == "error" and words in info["error"] and TOKEN not in info["error"]
    assert site.posts == [] and sum(1 for m, _p, _h in site.requests if m == "POST") == 1
    assert not any(path == "/ailleurs" for _m, path, _h in site.requests)


def test_a_revoked_code_stops_everything(site):      # noqa: F811
    for i in range(3):
        add_game("2026010%d-100000" % (i + 1), game_id=7000000001 + i)
    app = server.App()
    app.outbox.connect(site.code)
    site.answers.append(("POST", 401, {"ok": False, "error": "révoqué"}, None))
    app.outbox.send_all()
    wait_for(app.outbox.idle)
    assert set(states(app).values()) == {"error"} and "nouveau code" in app.outbox.state()["error"]
    assert sum(1 for m, _p, _h in site.requests if m == "POST") == 1                      # les autres n'essaient pas
    app.outbox.connect(site.code)                                                        # un code valable : ça repart
    wait_for(lambda: len(site.posts) == 3 and app.outbox.idle())


def test_disconnecting_empties_the_queue(site, monkeypatch):      # noqa: F811
    monkeypatch.setattr(sync, "RETRY_S", (60.0,))
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    site.answers.append(("POST", 503, {}, None))
    app.outbox.send("20260101-100000")
    wait_for(lambda: app.outbox.state()["retry_in"])
    assert app.outbox.state()["waiting"] == 1 and states(app) == {"20260101-100000": "waiting"}
    app.outbox.disconnect()
    assert app.outbox.idle() and app.outbox.state() == {"connected": False} and states(app)["20260101-100000"] is None


def test_another_site_does_not_get_what_was_meant_for_the_first(site, monkeypatch):      # noqa: F811
    """Site en panne, débriefs en attente, puis code d'un autre site : rien ne part sans le demander."""
    monkeypatch.setattr(sync, "RETRY_S", (30.0,))
    app, second = server.App(), FakeSite()
    try:
        app.outbox.connect(site.code)
        sids = ["2026010%d-100000" % n for n in (1, 2, 3)]
        for n, sid in enumerate(sids):
            add_game(sid, game_id=7000000200 + n)
        site.answers = [("POST", 503, {}, {})] * 3
        app.outbox._enqueue(sids)
        wait_for(lambda: app.outbox.state()["retry_in"])
        answer = app.outbox.connect(second.code)
        assert answer["to_send"] == 3 and answer["site"]["waiting"] == 0
        time.sleep(0.5)
        assert second.posts == [] and set(states(app).values()) == {"new"}
        # même si l'un d'eux était déjà sorti de la file
        with app.outbox._cond:
            app.outbox._queue.append(sids[0])
            app.outbox._cond.notify_all()
        wait_for(app.outbox.idle)
        assert second.posts == []
        assert app.outbox.send_all()["queued"] == 3
        wait_for(lambda: len(second.posts) == 3)
    finally:
        second.stop()


def test_the_worker_waits_for_a_running_analysis(site):      # noqa: F811
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    with app.working("20260101-100000"):
        app.outbox.send("20260101-100000")
        time.sleep(0.5)
        assert site.posts == []
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())


def test_the_token_shows_up_nowhere(site, monkeypatch, capsys):      # noqa: F811
    """Ni dans l'état, ni dans les fichiers, ni dans le diagnostic, ni dans les erreurs, même au pire moment."""
    d = add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    app.outbox.send("20260101-100000")
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())

    def crash(*a, **k):
        raise ValueError("en-tête invalide : Bearer " + TOKEN)

    monkeypatch.setattr(releve, "write", crash)
    app.outbox.send("20260101-100000")
    wait_for(app.outbox.idle)
    monkeypatch.setattr(app, "probe", lambda: {})
    seen = json.dumps([app.state(), app.session_payload("20260101-100000"), app.update_config({"speed": 4})])
    assert app.sessions()[0]["site"]["state"] == "error"
    with zipfile.ZipFile(io.BytesIO(app.diagnostic_zip("20260101-100000"))) as z:
        for name in z.namelist():
            seen += z.read(name).decode("utf-8", "replace")
        assert "sent.json" not in z.namelist() and "site.json" not in z.namelist()
    for root, _dirs, files in os.walk(settings.app_dir()):
        for name in files:
            if name != "site.json":
                with open(os.path.join(root, name), "rb") as f:
                    seen += f.read().decode("utf-8", "replace")
    out = capsys.readouterr()
    assert TOKEN not in seen + out.out + out.err and TOKEN[3:20] not in seen + out.out + out.err
    with open(os.path.join(d, "log.txt"), encoding="utf-8") as f:
        log = f.read()
    assert "Partie envoyée au site." in log and "localhost" not in log                   # ni l'adresse du site
    # le jeton part dans l'en-tête, jamais dans l'adresse ni dans le corps
    assert all(TOKEN not in path for _m, path, _h in site.requests) and TOKEN not in json.dumps(site.posts)


def test_deleted_images_do_not_prevent_sending(site):      # noqa: F811
    d = add_game("20260101-100000")
    assert retention.delete_images(d)
    app = server.App()
    app.outbox.connect(site.code)
    app.outbox.send("20260101-100000")
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())
    assert "frames_deleted" not in json.dumps(site.posts[0])
