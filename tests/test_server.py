from __future__ import annotations

import http.client
import json
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from jungledebrief import lol, retention, rofl, server, settings


@pytest.fixture
def running(fake_install, monkeypatch):
    monkeypatch.setattr(lol, "notify", lambda *a, **k: None)
    settings.save_config(fake_install["config"])
    app = server.App(demo=False)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield {"port": httpd.server_address[1], "app": app, "install": fake_install}
    httpd.shutdown()
    httpd.server_close()


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=h)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    ctype = resp.getheader("Content-Type") or ""
    return resp.status, (json.loads(raw) if "json" in ctype else raw)


POST = {"X-Jungle-Debrief": "1"}


def test_state_shows_install_and_replays(running):
    status, state = call(running["port"], "GET", "/api/state")
    assert status == 200
    assert state["lol"]["app"] == running["install"]["app"]
    assert state["lol"]["cfg"]["exists"] is True and state["lol"]["cfg"]["enabled"] is False
    assert [r["name"] for r in state["replays"]] == ["EUW1-7000000002.rofl", "EUW1-7000000001.rofl"]
    assert abs(state["replays"][0]["length"] - 1553.0) < 0.01
    assert len(state["replays"][0]["players"]) == 10
    assert state["api"]["replay"] is False and state["sessions"] == [] and state["demo"] is False


def test_pages_and_static_files(running):
    status, page = call(running["port"], "GET", "/")
    assert status == 200 and b"Jungle Diff" in page
    for name in ("app.js", "style.css"):
        status, body = call(running["port"], "GET", "/static/" + name)
        assert status == 200 and len(body) > 500
    assert call(running["port"], "GET", "/static/../server.py")[0] in (400, 404)
    assert call(running["port"], "GET", "/static/%2e%2e/server.py")[0] in (400, 404)
    assert call(running["port"], "GET", "/api/session/..%2f..%2fetc")[0] == 404
    assert call(running["port"], "GET", "/api/session/inconnue")[0] == 404


def test_the_page_runs_under_a_strict_policy(running):
    """Ni script ni style dans le HTML, aucune adresse extérieure : le site applique la même règle."""
    import re
    conn = http.client.HTTPConnection("127.0.0.1", running["port"], timeout=20)
    conn.request("GET", "/")
    resp = conn.getresponse()
    page, policy = resp.read().decode("utf-8"), resp.getheader("Content-Security-Policy")
    conn.close()
    assert "script-src 'self'" in policy and "style-src 'self'" in policy and "unsafe" not in policy
    assert not re.search(r"\son\w+=|\sstyle=|<style|https?://", page) and "<script>" not in page
    for name in ("app.js", "style.js", "brief.js", "style.css", "style-page.css", "brief.css"):
        assert '"/static/%s"' % name in page
    for name in ("app.js", "style.js", "brief.js"):
        script = open(server.WEB_DIR + "/" + name, encoding="utf-8").read()
        assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "eval(" not in script


def test_chain_and_brief_routes(running):
    port = running["port"]
    status, chain = call(port, "GET", "/api/chain")
    assert status == 200 and chain["on"] is False and [u["minutes"] for u in chain["usual"]] == [20, 30, 40]
    assert call(port, "GET", "/api/state")[1]["config"]["chain"] is False                        # éteint par défaut
    for path in ("/api/brief/inconnue", "/api/brief/r-7000000001", "/api/brief/..%2f..%2fetc", "/api/brief/"):
        assert call(port, "GET", path)[0] == 404, path
    assert call(port, "POST", "/api/chain/take", {"name": "x"})[0] == 403          # sans l'en-tête de l'appli
    assert call(port, "POST", "/api/chain/take", {"name": "x"}, POST)[1]["ok"] is False
    assert call(port, "POST", "/api/config", {"chain": "oui"}, POST)[1]["config"]["chain"] is False
    try:
        assert call(port, "POST", "/api/config", {"chain": True}, POST)[1]["config"]["chain"] is True
        assert call(port, "GET", "/api/chain")[1]["on"] is True and settings.load_config()["chain"] is True
        d = _fake_session("20261201-100000", "error")
        status, out = call(port, "GET", "/api/brief/20261201-100000")
        assert status == 200 and out["brief"]["pending"] is False and d
    finally:
        call(port, "POST", "/api/config", {"chain": False}, POST)


def test_style_route_filters(running, sim_run):
    port = running["port"]
    status, out = call(port, "GET", "/api/style")
    assert status == 200 and out["games"] == [] and "style" in out
    assert call(port, "GET", "/api/style?champion=../x")[0] == 400
    assert call(port, "GET", "/api/style?role=tout")[0] == 400
    assert call(port, "GET", "/api/style?champion=LeeSin&role=all")[0] == 200


def test_site_and_image_routes(running, monkeypatch):
    import os
    port = running["port"]
    d = _fake_session("20261201-100000", "done")
    state = call(port, "GET", "/api/state")[1]
    assert state["site"] == {"connected": False} and state["sessions"][0]["site"] is None
    assert state["config"]["frames_days"] == 7 and state["images"] == {"keep": 2, "min": 1, "max": 60}
    for path in ("/api/site/connect", "/api/site/disconnect", "/api/site/auto", "/api/site/send-all",
                 "/api/session/20261201-100000/send", "/api/session/20261201-100000/delete-images"):
        assert call(port, "POST", path, {})[0] == 403                                  # sans l'en-tête de l'appli
    assert retention.has_frames(d)
    out = call(port, "POST", "/api/site/connect", {"code": "https://site.example#jd_secret"}, POST)[1]
    assert out["ok"] is False and "jd_secret" not in out["error"]
    for path in ("/api/site/auto", "/api/site/send-all", "/api/session/20261201-100000/send"):
        assert "connecté" in call(port, "POST", path, {}, POST)[1]["error"]
    images = call(port, "GET", "/api/session/20261201-100000")[1]["images"]
    assert images["present"] is True and images["expires"] and images["busy"] is False
    assert call(port, "POST", "/api/session/20261201-100000/delete-images", {}, POST)[1] == {"ok": True}
    images = call(port, "GET", "/api/session/20261201-100000")[1]["images"]
    assert images["present"] is False and images["deleted"] and not os.path.exists(os.path.join(d, "frames"))
    assert call(port, "POST", "/api/session/inconnu/delete-images", {}, POST)[1]["ok"] is False
    assert call(port, "POST", "/api/config", {"frames_days": 3}, POST)[1]["config"]["frames_days"] == 3


def test_changes_need_the_app_header_and_a_local_host(running):
    cfg_path = running["install"]["cfg"]
    before = open(cfg_path, "rb").read()
    assert call(running["port"], "POST", "/api/enable-replay-api", {})[0] == 403
    assert call(running["port"], "POST", "/api/enable-replay-api", {},
                {"X-Jungle-Debrief": "1", "Host": "pirate.example"})[0] == 403
    assert call(running["port"], "GET", "/api/state", headers={"Host": "pirate.example"})[0] == 403
    assert open(cfg_path, "rb").read() == before
    status, out = call(running["port"], "POST", "/api/enable-replay-api", {}, POST)
    assert status == 200 and out["ok"] is True and out["cfg"]["enabled"] is True
    assert b"EnableReplayApi=1" in open(cfg_path, "rb").read()


def test_config_checks(running, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("bonjour")
    status, out = call(running["port"], "POST", "/api/config", {"game_cfg": str(other)}, POST)
    assert out["ok"] is False
    status, out = call(running["port"], "POST", "/api/config", {"speed": 99, "me": "Moi", "inconnu": 1}, POST)
    assert out["ok"] is True and out["config"]["speed"] == 16.0 and out["config"]["me"] == "Moi"
    assert "inconnu" not in out["config"]


def test_recording_without_a_game_waits_then_cancels(running):
    status, out = call(running["port"], "POST", "/api/record/start", {"mode": "auto"}, POST)
    assert out["ok"] is True
    status, st = call(running["port"], "GET", "/api/record/status")
    assert st["running"] is True
    for _ in range(100):                                                 # le temps que le fil de capture démarre
        if st["state"] == "waiting_game":
            break
        time.sleep(0.05)
        status, st = call(running["port"], "GET", "/api/record/status")
    assert st["running"] is True and st["state"] == "waiting_game"
    assert call(running["port"], "POST", "/api/record/start", {}, POST)[1]["ok"] is False
    assert call(running["port"], "POST", "/api/record/stop", {"action": "cancel"}, POST)[1]["ok"] is True
    running["app"].recorder.join(10)
    status, st = call(running["port"], "GET", "/api/record/status")
    assert st["state"] == "cancelled" and st["running"] is False
    # rien n'a été enregistré : la capture annulée ne laisse pas de trace
    assert call(running["port"], "GET", "/api/session/%s" % out["session"])[0] == 404
    assert call(running["port"], "GET", "/api/state")[1]["sessions"] == []
    assert call(running["port"], "POST", "/api/session/%s/delete" % out["session"], {}, POST)[1]["ok"] is False


def _fake_session(sid, status, frames=True):
    import os
    d = os.path.join(settings.sessions_dir(), sid)
    os.makedirs(os.path.join(d, "frames") if frames else d)
    if frames:
        with open(os.path.join(d, "frames", "000001.jpg"), "wb") as f:
            f.write(b"x")
    settings.write_json(os.path.join(d, "meta.json"), {"status": status, "created": sid})
    return d


def test_old_capture_images_are_pruned_but_debriefs_stay(running):
    import os
    app = running["app"]
    ids = ["20261201-10000%d" % i for i in range(5)]
    for sid in ids:
        _fake_session(sid, "done")
    failed = ["20261202-10000%d" % i for i in range(4)]
    for sid in failed:
        _fake_session(sid, "error")
    app.clean_images()
    kept = sorted(s["id"] for s in app.sessions() if s["has_frames"])
    assert kept == sorted(ids[-retention.KEEP_LAST:] + failed[-retention.KEEP_LAST:])
    assert len(app.sessions()) == 9                                    # aucun débrief n'est supprimé
    old = ids[0]
    status, payload = call(running["port"], "GET", "/api/session/" + old)
    assert status == 200 and payload["has_frames"] is False
    out = call(running["port"], "POST", "/api/session/%s/reprocess" % old, {}, POST)[1]
    assert out["ok"] is False and "effacées" in out["error"]
    status, archive = call(running["port"], "GET", "/api/session/%s/diagnostic.zip" % old)
    assert status == 200 and archive[:2] == b"PK"
    assert call(running["port"], "POST", "/api/session/%s/delete" % old, {}, POST)[1]["ok"] is True
    assert not os.path.exists(os.path.join(settings.sessions_dir(), old))


def test_diagnostic_file_hides_the_home_folder(running, monkeypatch):
    import io
    import os
    import zipfile
    home = os.path.join(settings.sessions_dir(), "..", "Users", "prenom.nom")
    home = os.path.abspath(home)
    monkeypatch.setenv("HOME", home)
    d = _fake_session("20261203-100000", "error")
    settings.write_json(os.path.join(d, "meta.json"), {
        "status": "error", "replay": {"path": home + "/Documents/League of Legends/Replays/EUW1-1.rofl"}})
    with open(os.path.join(d, "log.txt"), "w", encoding="utf-8") as f:
        f.write("10:00:00  Replay : %s/Documents/x.rofl\n" % home)
    with zipfile.ZipFile(io.BytesIO(running["app"].diagnostic_zip("20261203-100000"))) as z:
        texts = {n: z.read(n).decode("utf-8") for n in z.namelist() if not n.endswith(".jpg")}
    assert "~/Documents/League of Legends/Replays/EUW1-1.rofl" in texts["meta.json"]
    assert "~/Documents/x.rofl" in texts["log.txt"]
    assert all("prenom.nom" not in t for t in texts.values())


# ---------------------------------------------------------------------------
# Version 0.2 : option « chronologie du client », ré-analyse légère, point de vue
# ---------------------------------------------------------------------------

def _put_session(sim_run, sid, simulated=True, frames=False):
    """La capture simulée, copiée dans le dossier de l'appli (comme une capture du Mac si `simulated` est faux)."""
    import os
    import shutil
    dst = os.path.join(settings.sessions_dir(), sid)
    shutil.copytree(sim_run["dir"], dst, ignore=None if frames else shutil.ignore_patterns("frames"))
    meta = settings.read_json(os.path.join(dst, "meta.json"))
    meta["simulated"] = simulated
    if not simulated:
        from conftest import fake_ddragon
        fake_ddragon("16.24.1")
        meta["ddragon_version"] = "16.24.1"
    settings.write_json(os.path.join(dst, "meta.json"), meta)
    return dst


def _wait_job(port, sid, timeout=60.0):
    import time
    t0 = time.time()
    while time.time() - t0 < timeout:
        status, payload = call(port, "GET", "/api/session/" + sid)
        assert status == 200
        if payload.get("job") and not payload["job"]["running"]:
            return payload
        time.sleep(0.05)
    raise AssertionError("l'analyse ne s'est pas terminée")


def test_a_job_that_ends_while_the_debrief_is_read_is_still_reported_as_running(running, sim_run, monkeypatch):
    """Si « terminé » accompagnait l'ancien débrief, la page afficherait des résultats périmés."""
    import os
    app, sid = running["app"], "20261227-000009"
    d = _put_session(sim_run, sid)
    app._jobs[sid] = {"running": True, "progress": 0.5, "label": "Analyse", "error": None}
    real = settings.read_json

    def read_then_finish(path, default=None):
        out = real(path, default)
        if os.path.basename(path) in ("meta.json", "analysis.json"):
            app._jobs[sid]["running"] = False            # l'analyse se termine pendant la lecture des fichiers
        return out

    monkeypatch.setattr(settings, "read_json", read_then_finish)
    assert app.session_payload(sid)["job"]["running"] is True
    app._jobs[sid]["running"] = True
    assert [s["job"]["running"] for s in app.sessions() if s["id"] == sid] == [True]
    monkeypatch.setattr(settings, "read_json", real)
    app._jobs[sid]["running"] = False
    assert app.session_payload(sid)["job"]["running"] is False and os.path.isdir(d)


def test_client_option_is_off_until_switched_on_purpose(running, monkeypatch):
    from jungledebrief import lcu
    monkeypatch.setattr(lcu, "_from_process", lambda: None)
    port = running["port"]
    st = call(port, "GET", "/api/state")[1]
    # option coupée : l'appli ne cherche même pas le client
    assert st["config"]["client_data"] is False and st["client"] == {"enabled": False, "open": None}
    # seule la valeur « vrai » l'active : ni un texte, ni un nombre
    for value in ("oui", 1, "true", None):
        out = call(port, "POST", "/api/config", {"client_data": value}, POST)[1]
        assert out["ok"] is True and out["config"]["client_data"] is False
    assert call(port, "POST", "/api/config", {"client_data": True})[0] == 403          # sans l'en-tête de l'appli
    assert settings.load_config()["client_data"] is False
    out = call(port, "POST", "/api/config", {"client_data": True}, POST)[1]
    assert out["config"]["client_data"] is True
    st = call(port, "GET", "/api/state")[1]
    assert st["client"] == {"enabled": True, "open": False}                            # activée, client fermé
    assert call(port, "POST", "/api/config", {"client_data": False}, POST)[1]["config"]["client_data"] is False


def test_client_data_is_refused_while_the_option_is_off(running, sim_run, monkeypatch):
    import os
    from jungledebrief import lcu
    asked = []
    monkeypatch.setattr(lcu, "credentials", lambda config=None: asked.append(1))
    port, sid = running["port"], "20261227-000001"
    d = _put_session(sim_run, sid, simulated=False)
    out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
    assert out["ok"] is False and "n'est pas activée" in out["error"]
    assert asked == [] and not os.path.exists(os.path.join(d, "client_game.json"))    # le client n'a pas été cherché
    assert call(port, "GET", "/api/session/" + sid)[1]["client"] == {"enabled": False, "have": False}
    assert call(port, "POST", "/api/session/%s/client-data" % sid, {})[0] == 403
    assert call(port, "POST", "/api/session/inconnu/client-data", {}, POST)[1]["ok"] is False


def test_client_data_with_a_closed_client_says_so(running, sim_run, monkeypatch):
    import os
    from jungledebrief import lcu
    monkeypatch.setattr(lcu, "credentials", lambda config=None: None)
    port, sid = running["port"], "20261227-000002"
    d = _put_session(sim_run, sid, simulated=False)
    call(port, "POST", "/api/config", {"client_data": True}, POST)
    out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
    assert out["ok"] is False and "n'est pas ouvert" in out["error"]
    assert settings.read_json(os.path.join(d, "meta.json"))["client_data"]["ok"] is False
    assert call(port, "GET", "/api/session/" + sid)[1]["analysis"]["sources"]["client"] is False


def test_client_timeline_is_read_then_the_debrief_is_redone(running, sim_run, monkeypatch):
    import io
    import os
    import zipfile
    from jungledebrief import lcu, sim
    game = sim_run["game"]
    client = sim.SimClientServer(game, password="mdp-du-client-de-test").start()
    try:
        monkeypatch.setattr(lcu, "credentials", lambda config=None: (client.port, client.password, "http"))
        port, sid = running["port"], "20261227-000003"
        d = _put_session(sim_run, sid, simulated=False)
        call(port, "POST", "/api/config", {"client_data": True}, POST)
        out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
        assert out == {"ok": True}
        payload = _wait_job(port, sid)
    finally:
        client.stop()
    assert payload["job"]["error"] is None and payload["client"] == {"enabled": True, "have": True}
    a = payload["analysis"]
    assert a["sources"]["client"] is True and a["sources"]["gold"] is True and a["exact_deaths"] is True
    assert a["story"]["moments"][1]["views"]["blue"]["agency"] == "toi"
    assert {"gold", "kills"} <= set(a["economy"]["blue"]["lead"])
    # demandé au client : cette partie, par son numéro, et rien d'autre
    assert client.requests == ["/lol-match-history/v1/games/%d" % game.GAME_ID,
                               "/lol-match-history/v1/game-timelines/%d" % game.GAME_ID]
    # ni le mot de passe du client ni les identifiants de compte ne sont gardés, nulle part
    for root, _dirs, files in os.walk(settings.app_dir()):
        for name in files:
            with open(os.path.join(root, name), "rb") as f:
                blob = f.read()
            assert b"mdp-du-client-de-test" not in blob, name
            assert b"puuid" not in blob or name.endswith(".rofl"), name
    with zipfile.ZipFile(io.BytesIO(running["app"].diagnostic_zip(sid))) as z:
        listing = z.namelist()
        texts = "\n".join(z.read(n).decode("utf-8") for n in listing if not n.endswith(".jpg"))
    assert {"client_game.json", "client_timeline.json", "facts.json", "structs.json"} <= set(listing)
    assert "mdp-du-client-de-test" not in texts and "puuid" not in texts and "accountId" not in texts
    for p in game.players:
        assert p["name"] not in texts and p["name"].split("#")[0] not in texts, p["name"]
    # une deuxième demande pendant l'analyse est refusée proprement (ici elle est finie : elle repart)
    assert payload["version"] and payload["has_frames"] is False


def test_simulated_capture_reads_a_simulated_client_without_the_option(running, sim_run):
    port, sid = running["port"], "20261227-000004"
    _put_session(sim_run, sid, simulated=True)
    assert settings.load_config()["client_data"] is False
    assert call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1] == {"ok": True}
    a = _wait_job(port, sid)["analysis"]
    assert a["sources"]["client"] is True and len(a["story"]["moments"]) == 2
    assert settings.load_config()["client_data"] is False                              # l'option n'a pas bougé


def test_reprocess_without_images_redoes_the_debrief_from_the_tracks(running, sim_run):
    import os
    port, sid = running["port"], "20261227-000005"
    d = _put_session(sim_run, sid)
    analysis = settings.read_json(os.path.join(d, "analysis.json"))
    analysis.pop("story")
    analysis["app_version"] = "0.1.0"                                                   # un débrief d'avant
    settings.write_json(os.path.join(d, "analysis.json"), analysis)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    payload = _wait_job(port, sid)
    assert payload["job"]["error"] is None and payload["job"]["progress"] == 1.0
    assert payload["analysis"]["app_version"] == payload["version"] and payload["analysis"]["story"]["moments"]
    # sans trajets ni images, il n'y a plus rien à refaire
    os.remove(os.path.join(d, "tracks.json"))
    out = call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1]
    assert out["ok"] is False and "effacées" in out["error"]


def test_a_relaunched_analysis_writes_to_the_capture_log(running, sim_run, monkeypatch):
    """Sans ça, une relance qui échoue sur le Mac ne laisse aucune trace dans le fichier de diagnostic."""
    import os
    from jungledebrief import pipeline
    port, sid = running["port"], "20261227-000007"
    d = _put_session(sim_run, sid)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    assert _wait_job(port, sid)["job"]["error"] is None
    with open(os.path.join(d, "log.txt"), encoding="utf-8") as f:
        log = f.read()
    assert "Analyse relancée (à partir des trajets)" in log and "Analyse terminée" in log

    def broken(*_a, **_k):
        raise RuntimeError("plus de place sur le disque")

    monkeypatch.setattr(pipeline, "reanalyse", broken)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    assert _wait_job(port, sid)["job"]["error"] == "plus de place sur le disque"
    with open(os.path.join(d, "log.txt"), encoding="utf-8") as f:
        log = f.read()
    assert "ERREUR : Traceback" in log and "RuntimeError: plus de place sur le disque" in log


def test_choosing_a_player_on_a_first_version_debrief_leaves_the_full_reanalysis_to_do(running, sim_run):
    """Un débrief de la 0.1 n'est pas refait à moitié (sans les tourelles) au détour d'un changement de joueur."""
    import os
    port, sid = running["port"], "20261227-000008"
    d = _put_session(sim_run, sid)
    a = settings.read_json(os.path.join(d, "analysis.json"))
    for key in ("story", "economy", "sources", "final_stats", "app_version"):
        a.pop(key, None)
    settings.write_json(os.path.join(d, "analysis.json"), a)
    assert call(port, "POST", "/api/session/%s/me" % sid, {"champion": "LeeSin"}, POST)[1] == {"ok": True}
    after = settings.read_json(os.path.join(d, "analysis.json"))
    assert after["me"] == {"champion": "LeeSin", "team": "red", "source": "choice"} and "story" not in after


def test_choosing_another_player_retells_the_game_from_their_side(running, sim_run):
    port, sid = running["port"], "20261227-000006"
    _put_session(sim_run, sid)
    before = call(port, "GET", "/api/session/" + sid)[1]["analysis"]
    assert before["story"]["heroes"] == {"blue": "Evelynn", "red": "LeeSin"}
    out = call(port, "POST", "/api/session/%s/me" % sid, {"champion": "Ahri"}, POST)[1]
    assert out["ok"] is True
    payload = call(port, "GET", "/api/session/" + sid)[1]
    a = payload["analysis"]
    assert a["me"] == {"champion": "Ahri", "team": "blue", "source": "choice"} and a["story"]["heroes"]["blue"] == "Ahri"
    assert a["economy"]["blue"]["hero"] == "Ahri" and a["economy"]["blue"]["rival"] == "LeeSin"
    second = a["story"]["moments"][1]["views"]["blue"]
    assert second["case"] == "died" and "Tu tombes après Evelynn" in second["you"]
    assert payload["meta"]["summary"]["champion"] == "Ahri"
    assert settings.load_config()["me"] != "MidBleu#1"                # capture simulée : ton pseudo n'est pas changé
    assert call(port, "POST", "/api/session/%s/me" % sid, {"champion": "Teemo"}, POST)[1]["ok"] is False
    assert call(port, "POST", "/api/session/%s/me" % sid, {"champion": "../x"}, POST)[1]["ok"] is False


def test_the_rules_page_is_served(running):
    status, body = call(running["port"], "GET", "/api/rules")[:2]
    assert status == 200 and [s["id"] for s in body["sections"]][:3] == ["toi", "sources", "conclusion"]


def test_names_are_scrubbed_from_free_text_but_words_are_left_alone():
    players = [{"name": "Zed le Vrai#EUW", "champion": "Garen"}, {"name": "Moi#123", "champion": "Evelynn"},
               {"name": "blue#EUW", "champion": "Ahri"}, {"name": "Garen#EUW", "champion": "Zed"},
               {"name": "É1ève_Dûr#x", "champion": "Jinx"}, {"name": "", "champion": "Lulu"}]
    scrub = server.NameScrubber(players)
    assert scrub.text("Replay de Zed le Vrai#EUW, suivi : zed le vrai.") == "Replay de Joueur 1, suivi : Joueur 1."
    assert scrub.text("équipe blue, Garen top, Moi") == "équipe blue, Garen top, Moi"      # mots courants : intacts
    assert scrub.text("Moi#123 et blue#EUW et É1ève_Dûr") == "Joueur 2 et Joueur 3 et Joueur 5"
    data = {"players": [{"name": "Moi#123", "champion": "Evelynn", "me": True},
                        {"name": "Garen#EUW", "champion": "Zed", "team": "blue"}],
            "me": "Moi", "Events": [{"KillerName": "Garen", "VictimName": "blue", "Assisters": ["moi", "Turret_T1"]}],
            "note": "blue gagne", "champion": "Garen"}
    out = scrub.walk(data)
    assert out["players"][0] == {"name": "Joueur 2", "champion": "Evelynn", "me": True}
    assert out["players"][1] == {"name": "Joueur 4", "champion": "Zed", "team": "blue"}
    assert out["me"] == "Joueur 2" and out["note"] == "blue gagne" and out["champion"] == "Garen"
    assert out["Events"][0] == {"KillerName": "Joueur 4", "VictimName": "Joueur 3", "Assisters": ["Joueur 2", "Turret_T1"]}
    assert scrub.json_text('{"name": "Moi#123"}') == '{"name": "Joueur 2"}'
    assert scrub.json_text("pas du JSON, Zed le Vrai") == "pas du JSON, Joueur 1"
    assert server.NameScrubber([]).text("rien à faire") == "rien à faire"


def test_the_diagnostic_hides_names_even_without_the_list_of_players(running):
    """Replay illisible : la liste des joueurs est vide, mais le client et le jeu, eux, ont donné les pseudos."""
    import io
    import os
    import zipfile
    sid = "20261203-110000"
    d = os.path.join(settings.sessions_dir(), sid)
    os.makedirs(d)
    settings.save_config({"me": "AncienPseudo#EUW"})
    settings.write_json(os.path.join(d, "meta.json"), {
        "id": sid, "status": "error", "me": "AncienPseudo#EUW", "players": [], "replay": {"file": None, "players": []}})
    settings.write_json(os.path.join(d, "client_game.json"), {
        "gameId": 7000000042, "platformId": "EUW1", "participantIdentities": [
            {"participantId": 1, "player": {"gameName": "Rivale Cachée", "tagLine": "TAG1", "summonerName": ""}},
            {"participantId": 2, "player": {"gameName": "Moi", "tagLine": "TAG2", "summonerName": "Moi"}}]})
    with open(os.path.join(d, "live.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"allPlayers": [{"riotId": "Direct#TAG3", "championName": "Ahri", "team": "ORDER"}],
                            "events": {"Events": [{"KillerName": "Direct", "VictimName": "Turret_T1_L_03_A"}]},
                            "scores": {"Direct#TAG3": 1}}) + "\n")
    with open(os.path.join(d, "log.txt"), "w", encoding="utf-8") as f:
        f.write("Fichier EUW1-7000000042.rofl, Moi#TAG2 contre Rivale Cache\u0301e, partie 7000000042\n")
    with zipfile.ZipFile(io.BytesIO(running["app"].diagnostic_zip(sid))) as z:
        files = {n: z.read(n).decode("utf-8") for n in z.namelist()}
    texts = json.dumps([json.loads(t) if n.endswith(".json") else t for n, t in files.items()], ensure_ascii=False)
    for secret in ("AncienPseudo", "Rivale", "Moi", "Direct", "TAG", "7000000042"):
        assert secret not in texts, secret
    client = json.loads(files["client_game.json"])
    assert client["gameId"] == "partie" and client["platformId"] == "EUW1"
    names = [p["player"]["gameName"] for p in client["participantIdentities"]]
    assert len(set(names)) == 2 and all(n.startswith("Joueur ") for n in names)
    assert "Turret_T1_L_03_A" in files["live.jsonl"]                 # ce que le jeu nomme lui-même reste lisible
    assert files["log.txt"].startswith("Fichier EUW1-partie.rofl, %s contre %s" % (names[1], names[0]))


def test_other_websites_learn_nothing(running):
    port, own = running["port"], ("same-origin", "none", None)
    for path in ("/api/version", "/api/state", "/static/app.js", "/api/session/20261203-100000/map.jpg"):
        for where in ("cross-site", "same-site"):
            assert call(port, "GET", path, headers={"Sec-Fetch-Site": where})[0] == 403, path
        for where in own:
            assert call(port, "GET", path, headers={"Sec-Fetch-Site": where} if where else {})[0] in (200, 404), path
    assert call(port, "GET", "/", headers={"Sec-Fetch-Site": "cross-site"})[0] == 200      # un lien vers l'appli
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    conn.request("GET", "/static/app.js")
    assert conn.getresponse().getheader("Cross-Origin-Resource-Policy") == "same-origin"
    conn.close()


def test_two_pages_read_a_replay_once(running, monkeypatch):
    calls, real = [], rofl.read
    monkeypatch.setattr(rofl, "read", lambda path: (calls.append(path), time.sleep(0.1), real(path))[2])
    threads = [threading.Thread(target=running["app"].replays) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == len(set(calls)) == 2
