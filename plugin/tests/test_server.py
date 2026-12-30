from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time

import pytest

from local import POST, call, put_session, running, wait_job      # noqa: F401  (running : fixture)
from jungledebrief import lol, retention, rofl, server, settings


def test_state_shows_install_and_replays(running):      # noqa: F811
    status, state = call(running["port"], "GET", "/api/state")
    assert status == 200
    assert state["lol"]["app"] == running["install"]["app"]
    assert state["lol"]["cfg"]["exists"] is True and state["lol"]["cfg"]["enabled"] is False
    assert [r["name"] for r in state["replays"]] == ["EUW1-7000000002.rofl", "EUW1-7000000001.rofl"]
    assert abs(state["replays"][0]["length"] - 1553.0) < 0.01
    assert len(state["replays"][0]["players"]) == 10
    assert state["api"]["replay"] is False and state["sessions"] == [] and state["demo"] is False


def test_the_page_of_the_plugin_alone(running):      # noqa: F811
    """Une page complète à elle seule : ni script ni style dans le HTML, aucune adresse extérieure, aucun fichier manquant."""
    conn = http.client.HTTPConnection("127.0.0.1", running["port"], timeout=20)
    conn.request("GET", "/")
    resp = conn.getresponse()
    page, policy = resp.read().decode("utf-8"), resp.getheader("Content-Security-Policy")
    conn.close()
    assert resp.status == 200 and "script-src 'self'" in policy and "style-src 'self'" in policy and "unsafe" not in policy
    assert not re.search(r"\son\w+=|\sstyle=|<style|https?://", page) and "<script>" not in page
    wanted = re.findall(r'"/static/([^"]+)"', page)
    assert wanted == ["base.css", "accueil.css", "base.js", "accueil.js"]
    for name in wanted:
        status, body = call(running["port"], "GET", "/static/" + name)
        assert status == 200 and len(body) > 500
        assert not any(word in body.decode("utf-8") for word in ("innerHTML", "insertAdjacentHTML", "eval(", "@import", "url("))
    assert call(running["port"], "GET", "/static/app.js")[0] == 404                 # les pages du débrief sont ailleurs
    assert call(running["port"], "GET", "/static/../server.py")[0] in (400, 404)


def test_chain_and_brief_routes(running):      # noqa: F811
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
        for path in ("/api/brief/20261201-100000", "/api/rules", "/api/style"):       # c'est le site qui explique
            status, out = call(port, "GET", path)
            assert status == 404 and "site" in out["error"] and d, path
    finally:
        call(port, "POST", "/api/config", {"chain": False}, POST)


def test_site_and_image_routes(running, monkeypatch):      # noqa: F811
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


def test_changes_need_the_app_header_and_a_local_host(running):      # noqa: F811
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


def test_config_checks(running, tmp_path):      # noqa: F811
    other = tmp_path / "notes.txt"
    other.write_text("bonjour")
    status, out = call(running["port"], "POST", "/api/config", {"game_cfg": str(other)}, POST)
    assert out["ok"] is False
    status, out = call(running["port"], "POST", "/api/config", {"speed": 99, "me": "Moi", "inconnu": 1}, POST)
    assert out["ok"] is True and out["config"]["speed"] == 16.0 and out["config"]["me"] == "Moi"
    assert "inconnu" not in out["config"]


def test_recording_without_a_game_waits_then_cancels(running):      # noqa: F811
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


def test_old_capture_images_are_pruned_but_debriefs_stay(running):      # noqa: F811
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


def test_diagnostic_file_hides_the_home_folder(running, monkeypatch):      # noqa: F811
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


def test_a_job_that_ends_while_the_debrief_is_read_is_still_reported_as_running(running, sim_run, monkeypatch):      # noqa: F811
    """Si « terminé » accompagnait l'ancien débrief, la page afficherait des résultats périmés."""
    import os
    app, sid = running["app"], "20261227-000009"
    d = put_session(sim_run, sid)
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


def test_client_option_is_off_until_switched_on_purpose(running, monkeypatch):      # noqa: F811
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


def test_client_data_is_refused_while_the_option_is_off(running, sim_run, monkeypatch):      # noqa: F811
    import os
    from jungledebrief import lcu
    asked = []
    monkeypatch.setattr(lcu, "credentials", lambda config=None: asked.append(1))
    port, sid = running["port"], "20261227-000001"
    d = put_session(sim_run, sid, simulated=False)
    out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
    assert out["ok"] is False and "n'est pas activée" in out["error"]
    assert asked == [] and not os.path.exists(os.path.join(d, "client_game.json"))    # le client n'a pas été cherché
    assert call(port, "GET", "/api/session/" + sid)[1]["client"] == {"enabled": False, "have": False}
    assert call(port, "POST", "/api/session/%s/client-data" % sid, {})[0] == 403
    assert call(port, "POST", "/api/session/inconnu/client-data", {}, POST)[1]["ok"] is False


def test_client_data_with_a_closed_client_says_so(running, sim_run, monkeypatch):      # noqa: F811
    import os
    from jungledebrief import lcu
    monkeypatch.setattr(lcu, "credentials", lambda config=None: None)
    port, sid = running["port"], "20261227-000002"
    d = put_session(sim_run, sid, simulated=False)
    call(port, "POST", "/api/config", {"client_data": True}, POST)
    out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
    assert out["ok"] is False and "n'est pas ouvert" in out["error"]
    assert settings.read_json(os.path.join(d, "meta.json"))["client_data"]["ok"] is False
    assert call(port, "GET", "/api/session/" + sid)[1]["client"]["have"] is False


def test_a_relaunched_analysis_writes_to_the_capture_log(running, sim_run, monkeypatch):      # noqa: F811
    """Sans ça, une relance qui échoue sur le Mac ne laisse aucune trace dans le fichier de diagnostic."""
    import os
    from jungledebrief import pipeline
    port, sid = running["port"], "20261227-000007"
    d = put_session(sim_run, sid)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    assert wait_job(port, sid)["job"]["error"] is None
    with open(os.path.join(d, "log.txt"), encoding="utf-8") as f:
        log = f.read()
    assert "Analyse relancée (à partir des trajets)" in log and "Lecture terminée" in log

    def broken(*_a, **_k):
        raise RuntimeError("plus de place sur le disque")

    monkeypatch.setattr(pipeline, "reanalyse", broken)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    assert wait_job(port, sid)["job"]["error"] == "plus de place sur le disque"
    with open(os.path.join(d, "log.txt"), encoding="utf-8") as f:
        log = f.read()
    assert "ERREUR : Traceback" in log and "RuntimeError: plus de place sur le disque" in log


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


def test_the_diagnostic_hides_names_even_without_the_list_of_players(running):      # noqa: F811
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


def test_other_websites_learn_nothing(running):      # noqa: F811
    port, own = running["port"], ("same-origin", "none", None)
    for path in ("/api/version", "/api/state", "/static/app.js", "/api/session/20261203-100000/map.jpg"):
        for where in ("cross-site", "same-site"):
            assert call(port, "GET", path, headers={"Sec-Fetch-Site": where})[0] == 403, path
        for where in own:
            assert call(port, "GET", path, headers={"Sec-Fetch-Site": where} if where else {})[0] in (200, 404), path
    assert call(port, "GET", "/", headers={"Sec-Fetch-Site": "cross-site"})[0] == 200      # un lien vers l'appli
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    conn.request("GET", "/api/version")
    assert conn.getresponse().getheader("Cross-Origin-Resource-Policy") == "same-origin"
    conn.close()


def test_two_pages_read_a_replay_once(running, monkeypatch):      # noqa: F811
    calls, real = [], rofl.read
    monkeypatch.setattr(rofl, "read", lambda path: (calls.append(path), time.sleep(0.1), real(path))[2])
    threads = [threading.Thread(target=running["app"].replays) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == len(set(calls)) == 2


def test_opening_never_asks_the_network_for_a_name(monkeypatch):
    """Sur un Mac dont le réseau ne répond pas, chercher le nom de la machine retient l'ouverture de longues secondes."""
    def asked(*args):
        raise AssertionError("recherche d'un nom sur le réseau")
    for name in ("getfqdn", "gethostbyaddr", "gethostbyname"):
        monkeypatch.setattr(socket, name, asked)
    httpd = server.listen(server.App(demo=True), 18795)
    try:
        assert httpd.server_address[0] == "127.0.0.1"
    finally:
        httpd.server_close()
