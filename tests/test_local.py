"""Le débrief sur cet ordinateur : les pages et les réponses de l'appli quand `analyse/` est là."""
from __future__ import annotations

import http.client
import io
import json
import os
import re
import shutil
import zipfile

from local import POST, call, put_session, running, wait_job      # noqa: F401  (running : fixture)
from jungledebrief import lcu, pont, settings, sim


def test_pages_and_static_files(running):      # noqa: F811
    status, page = call(running["port"], "GET", "/")
    assert status == 200 and b"Jungle Diff" in page
    for name in ("app.js", "style.css"):
        status, body = call(running["port"], "GET", "/static/" + name)
        assert status == 200 and len(body) > 500
    assert call(running["port"], "GET", "/static/../server.py")[0] in (400, 404)
    assert call(running["port"], "GET", "/static/%2e%2e/server.py")[0] in (400, 404)
    assert call(running["port"], "GET", "/api/session/..%2f..%2fetc")[0] == 404
    assert call(running["port"], "GET", "/api/session/inconnue")[0] == 404


def test_the_page_runs_under_a_strict_policy(running):      # noqa: F811
    """Ni script ni style dans le HTML, aucune adresse extérieure : le site applique la même règle."""
    conn = http.client.HTTPConnection("127.0.0.1", running["port"], timeout=20)
    conn.request("GET", "/")
    resp = conn.getresponse()
    page, policy = resp.read().decode("utf-8"), resp.getheader("Content-Security-Policy")
    conn.close()
    assert "script-src 'self'" in policy and "style-src 'self'" in policy and "unsafe" not in policy
    assert not re.search(r"\son\w+=|\sstyle=|<style|https?://", page) and "<script>" not in page
    for name in ("app.js", "carte.js", "resume.js", "style.js", "accueil.js", "style.css", "style-page.css", "resume.css",
                 "accueil.css"):
        assert '"/static/%s"' % name in page
    for name in ("app.js", "carte.js", "resume.js", "style.js"):
        script = open(os.path.join(pont.web_dir(), name), encoding="utf-8").read()
        assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "eval(" not in script


def test_reprocess_without_images_redoes_the_debrief_from_the_tracks(running, sim_run):      # noqa: F811
    port, sid = running["port"], "20261227-000005"
    d = put_session(sim_run, sid)
    analysis = settings.read_json(os.path.join(d, "analysis.json"))
    analysis.pop("story")
    analysis["app_version"] = "0.1.0"                                                   # un débrief d'avant
    settings.write_json(os.path.join(d, "analysis.json"), analysis)
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    payload = wait_job(port, sid)
    assert payload["job"]["error"] is None and payload["job"]["progress"] == 1.0
    assert payload["analysis"]["app_version"] == payload["version"] and payload["analysis"]["story"]["moments"]
    # les trajets du débrief perdus, ceux de la reconnaissance suffisent encore
    os.remove(os.path.join(d, "tracks.json"))
    assert call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1] == {"ok": True}
    assert wait_job(port, sid)["job"]["error"] is None and os.path.exists(os.path.join(d, "tracks.json"))
    # sans aucun trajet ni image, il n'y a plus rien à refaire
    for name in ("tracks.json", "positions.json"):
        os.remove(os.path.join(d, name))
    out = call(port, "POST", "/api/session/%s/reprocess" % sid, {}, POST)[1]
    assert out["ok"] is False and "effacées" in out["error"]


def test_choosing_a_player_on_a_first_version_debrief_leaves_the_full_reanalysis_to_do(running, sim_run):      # noqa: F811
    """Un débrief de la 0.1 n'est pas refait à moitié (sans les tourelles) au détour d'un changement de joueur."""
    port, sid = running["port"], "20261227-000008"
    d = put_session(sim_run, sid)
    a = settings.read_json(os.path.join(d, "analysis.json"))
    for key in ("story", "economy", "sources", "final_stats", "app_version"):
        a.pop(key, None)
    settings.write_json(os.path.join(d, "analysis.json"), a)
    assert call(port, "POST", "/api/session/%s/me" % sid, {"champion": "LeeSin"}, POST)[1] == {"ok": True}
    after = settings.read_json(os.path.join(d, "analysis.json"))
    assert after["me"] == {"champion": "LeeSin", "team": "red", "source": "choice"} and "story" not in after


def test_choosing_another_player_retells_the_game_from_their_side(running, sim_run):      # noqa: F811
    port, sid = running["port"], "20261227-000006"
    put_session(sim_run, sid)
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


def test_the_rules_page_is_served(running):      # noqa: F811
    status, body = call(running["port"], "GET", "/api/rules")[:2]
    assert status == 200 and [s["id"] for s in body["sections"]][:3] == ["toi", "sources", "conclusion"]


def test_client_timeline_is_read_then_the_debrief_is_redone(running, sim_run, monkeypatch):      # noqa: F811
    game = sim_run["game"]
    client = sim.SimClientServer(game, password="mdp-du-client-de-test").start()
    try:
        monkeypatch.setattr(lcu, "credentials", lambda config=None: (client.port, client.password, "http"))
        port, sid = running["port"], "20261227-000003"
        d = put_session(sim_run, sid, simulated=False)
        call(port, "POST", "/api/config", {"client_data": True}, POST)
        out = call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1]
        assert out == {"ok": True}
        payload = wait_job(port, sid)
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


def test_simulated_capture_reads_a_simulated_client_without_the_option(running, sim_run):      # noqa: F811
    port, sid = running["port"], "20261227-000004"
    put_session(sim_run, sid, simulated=True)
    assert settings.load_config()["client_data"] is False
    assert call(port, "POST", "/api/session/%s/client-data" % sid, {}, POST)[1] == {"ok": True}
    a = wait_job(port, sid)["analysis"]
    assert a["sources"]["client"] is True and len(a["story"]["moments"]) == 2
    assert settings.load_config()["client_data"] is False                              # l'option n'a pas bougé


def test_style_route_filters(running, sim_run):      # noqa: F811
    port = running["port"]
    status, out = call(port, "GET", "/api/style")
    assert status == 200 and out["games"] == [] and "style" in out
    assert call(port, "GET", "/api/style?champion=../x")[0] == 400
    assert call(port, "GET", "/api/style?role=tout")[0] == 400
    assert call(port, "GET", "/api/style?champion=LeeSin&role=all")[0] == 200


def test_brief_uses_earlier_games_only(running, sim_run):      # noqa: F811
    """L'historique d'un résumé : les parties d'avant, jamais celle-ci, les suivantes, ni les simulées."""
    from analyse import brief
    app = running["app"]
    seen = []
    real = brief.payload
    root = settings.sessions_dir()
    for i, (number, simulated) in enumerate([(7000000201, False), (7000000202, False), (7000000203, True)]):
        d = os.path.join(root, "20261201-10000%d" % i)
        shutil.copytree(sim_run["dir"], d, ignore=shutil.ignore_patterns("frames"))
        meta = settings.read_json(os.path.join(d, "meta.json"))
        meta["replay"] = dict(meta["replay"], game_id=number)
        settings.write_json(os.path.join(d, "meta.json"), dict(meta, simulated=simulated, created=1000.0 + i))
    brief.payload = lambda sid, meta, analysis, rows: seen.append([r["id"] for r in rows]) or real(sid, meta, analysis, rows)
    try:
        out = app.brief("20261201-100001")
        app.demo = True
        app.brief("20261201-100001")
    finally:
        brief.payload = real
        app.demo = False
    assert out["stage"] == "complet"
    assert not any("100002" in sid for sid in seen[0])
    assert all(app.brief(sid) is None for sid in ("../secret", "r-1", "inconnu"))
