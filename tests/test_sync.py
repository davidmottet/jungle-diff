"""Envoi vers le site : ce qui part, ce qui ne part jamais, et ce qui se passe quand ça échoue."""
from __future__ import annotations

import base64
import gzip
import io
import json
import os
import re
import shutil
import stat
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import longgame
from jungledebrief import __version__, pipeline, retention, server, settings, sim, sync

TOKEN = "jd_" + "Ab-_9" * 8 + "xyz"
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPG = b"\xff\xd8\xff" + b"j" * 60


class FakeSite:
    """Un faux site : garde ce qu'il reçoit, et répond ce que le test demande (`answers`, consommées une à une)."""

    def __init__(self):
        self.posts, self.requests, self.answers, self.games, self.alive = [], [], [], {}, True
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, data, headers=None, raw=None):
                body = raw if raw is not None else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                site.requests.append((self.command, self.path, dict(self.headers)))
                if self.path == "/ailleurs" or (self.command == "GET" and site.answers and site.answers[0][0] == "GET"):
                    pass
                if self.headers.get("Authorization") != "Bearer " + TOKEN:
                    return self.reply(401, {"ok": False, "error": "Code refusé."})
                if site.answers and site.answers[0][0] == self.command:
                    _, status, data, headers = site.answers.pop(0)
                    raw = data if isinstance(data, bytes) else None
                    return self.reply(status, data, headers, raw)
                if self.path == "/api/v1/ping":
                    return self.reply(200, {"ok": True, "site": "Jungle Diff", "user": "compte", "device": "Mac"})
                if self.path == "/api/v1/games" and self.command == "GET":
                    return self.reply(200, {"games": [{"uid": u, "id": g["id"], "app_version": "x", "sent_at": 1}
                                                      for u, g in site.games.items()]})
                if self.path == "/api/v1/games":
                    package = json.loads(gzip.decompress(body).decode("utf-8"))
                    site.posts.append(package)
                    known = site.games.setdefault(package["uid"], {"id": str(uuid.uuid4())})
                    return self.reply(201, {"ok": True, "id": known["id"], "url": "/#/d/" + known["id"],
                                            "created": True})
                return self.reply(404, {"error": "introuvable"})
            do_GET = do_POST = handle_any

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://localhost:%d" % self.httpd.server_address[1]
        self.code = self.url + "#" + TOKEN
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def site():
    s = FakeSite()
    yield s
    s.stop()


def add_game(sid: str, simulated: bool = False, game_id: int | None = 7000000123, me: bool = True, **meta) -> str:
    """Un débrief minimal, comme l'appli en range (assez pour être envoyé)."""
    d = os.path.join(settings.sessions_dir(), sid)
    os.makedirs(d)
    players = [{"champion": "Evelynn", "champion_name": "Evelynn", "name": "MonPseudoSecret#EUW", "team": "blue",
                "position": "JUNGLE", "me": me},
               {"champion": "LeeSin", "champion_name": "Lee Sin", "name": "Rival Caché#1234", "team": "red",
                "position": "JUNGLE", "me": False}]
    settings.write_json(os.path.join(d, "analysis.json"), {
        "app_version": __version__, "players": players, "length": 60.0, "warnings": [],
        "me": {"champion": "Evelynn", "team": "blue", "source": "name"} if me else None,
        "lineup": {"players": {}}, "story": {"moments": []}, "scoreboard": {}})
    settings.write_json(os.path.join(d, "meta.json"), dict({
        "id": sid, "status": "done", "created": 1767261600.0, "simulated": simulated, "players": players,
        "me": "MonPseudoSecret#EUW", "length": 60.0, "processed": 1.0,
        "replay": {"game_id": game_id, "file": "x.rofl", "path": "/Users/prenom.nom/x.rofl", "players": players},
        "summary": {"champion": "Evelynn", "champion_name": "Evelynn", "team": "blue", "name": "MonPseudoSecret#EUW",
                    "win": True, "length": 60.0}}, **meta))
    settings.write_json(os.path.join(d, "tracks.json"), {"step": 1.0, "length": 60.0, "champions": {
        "Evelynn": {"x": [1, None, 3], "y": [1, None, 3], "inf": [0, 1, 0]},
        "LeeSin": {"x": [4], "y": [5], "inf": [0]}, "../autre": {"x": [1], "y": [1], "inf": [0]}}})
    with open(os.path.join(d, "map.jpg"), "wb") as f:
        f.write(JPG)
    with open(os.path.join(d, "screenshot.jpg"), "wb") as f:
        f.write(JPG + b"CAPTURE-ECRAN")
    os.makedirs(os.path.join(d, "frames"))
    with open(os.path.join(d, "frames", "000001.jpg"), "wb") as f:
        f.write(JPG + b"IMAGE-FILMEE")
    return d


def edit(d: str, name: str, change) -> None:
    path = os.path.join(d, name)
    data = settings.read_json(path)
    change(data)
    settings.write_json(path, data)


def wait_for(test, timeout: float = 15.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if test():
            return
        time.sleep(0.02)
    raise AssertionError("trop long")


def states(app) -> dict:
    return {s["id"]: (s["site"] or {}).get("state") for s in app.sessions()}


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


def test_the_code_is_kept_private(site):
    app = server.App()
    os.umask(0o022)
    out = app.outbox.connect(site.code)
    assert out["ok"] is True and out["site"]["host"] == site.url[len("http://"):] and out["site"]["auto"] is True
    assert stat.S_IMODE(os.stat(sync.site_path()).st_mode) == 0o600
    app.outbox.set_auto(False)
    assert stat.S_IMODE(os.stat(sync.site_path()).st_mode) == 0o600
    assert sync.load_site()["token"] == TOKEN and app.outbox.state()["auto"] is False
    assert TOKEN not in json.dumps(app.outbox.state())
    assert app.outbox.disconnect() == {"ok": True, "site": {"connected": False}}
    assert not os.path.exists(sync.site_path()) and app.outbox.set_auto(True)["ok"] is False


def test_a_refused_or_wrong_address_is_not_saved(site):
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


# --------------------------------------------------------------------- paquet
def test_package_follows_the_contract():
    d = add_game("20260101-100000")
    package, _key, scrub = sync.build("20260101-100000", d, lambda c: PNG, None)
    assert set(package) == {"format", "app_version", "uid", "created", "order", "simulated", "meta", "analysis",
                            "tracks", "map", "portraits"}
    assert package["format"] == 1 and re.fullmatch("[0-9a-f]{64}", package["uid"]) and package["order"] == 7000000123
    assert package["created"] == 1767261600.0 and package["simulated"] is False
    assert set(package["meta"]) == {"created", "app_version", "length", "captured_until", "game_version", "sample_dt",
                                    "speed", "mode", "simulated", "summary", "still_spans", "minimap"}
    assert "name" not in package["meta"]["summary"] and package["meta"]["summary"]["win"] is True
    assert set(package["tracks"]["champions"]) == {"Evelynn", "LeeSin"}
    assert package["tracks"]["champions"]["Evelynn"]["x"] == [1, None, 3]
    assert base64.b64decode(package["map"]) == JPG and set(package["portraits"]) == {"Evelynn", "LeeSin"}
    raw = gzip.decompress(sync.pack(package, scrub))
    for secret in (b"CAPTURE-ECRAN", b"IMAGE-FILMEE", b"prenom.nom", b"x.rofl", b"screenshot"):
        assert secret not in raw and base64.b64encode(secret)[:-4] not in raw


def test_two_captures_of_one_game_share_an_identity_but_simulated_games_do_not():
    uid = [sync.uid_for(sid, {"replay": {"game_id": 7}}) for sid in ("a", "b")]
    assert uid[0] == uid[1]
    fake = [sync.uid_for(sid, {"simulated": True, "replay": {"game_id": 7}}) for sid in ("a", "b")]
    assert len({uid[0], *fake}) == 3 and sync.game_number({"simulated": True, "replay": {"game_id": 7}}) is None
    assert sync.uid_for("a", {}) != sync.uid_for("b", {})
    assert sync.game_number({"replay": {"file": "EUW1-7000000001.rofl"}}) == 7000000001


def test_no_player_name_ever_leaves_the_mac(tmp_path):
    """Des pseudos partout, y compris là où l'appli n'en met jamais : aucun ne doit partir."""
    names = ["MonPseudoSecret#EUW", "Rival Caché#1234", "김민수#KR1", "l'Été d'Ève#été", "x_DarkOne_x#EUW",
             "Lulu Fan 92#EUW", "Zoë#0001", "RegEx(.*)+[a]#EUW", "good#EUW", "Garen#EUW"]
    champs = ["Evelynn", "LeeSin", "Garen", "Darius", "Ahri", "Zed", "Jinx", "Caitlyn", "Thresh", "Lulu"]
    d = add_game("20260101-100000")
    players = [{"champion": c, "champion_name": c, "name": n, "team": "blue" if i < 5 else "red", "me": i == 0,
                "tag": n.split("#")[1], "riotIdGameName": n.split("#")[0], "summonerName": n, "puuid": "puuid-secret"}
               for i, (c, n) in enumerate(zip(champs, names))]
    others = ["AutreCompte#99", "NomDansLeJeu", "AncienPseudo"]

    def stuff(a):
        a["players"] = players
        a["me"]["name"] = names[0]
        a["warnings"] = ["%s a quitté la partie, puis %s aussi." % (n, n.split("#")[0].upper()) for n in names]
        a["story"] = {"moments": [{"views": {"blue": {"title": "Mort de " + n, "verdict": "good", "events": [
            {"text": n + " tombe — par (" + names[1].split("#")[0] + ")", "t": 1.0}], "pistes": [n]}}} for n in names],
            "par_joueur": {n: {"x": 1} for n in names}, "KillerName": names[1], "victim_name": names[2],
            "Assisters": names, "recipient": names[3], "inattendu": [[{"valeur": n}] for n in names]}
        a["deaths"] = {"Evelynn": [{"killer": names[1], "assisters": [names[2], "Zed"], "t": 3.0}]}
        a["lineup_error"] = "KeyError : '%s'" % names[0]
        a["champ_inconnu"] = {"pseudos": names}
        a["economy"] = {"blue": {"items": {"hero": {"final": [{"id": 1, "name": "Coiffe de Rabadon"},
                                                              {"id": 2, "name": names[4]}]}}, "name": names[5]}}
        a["scoreboard"] = {"note": "Bravo %s et %s" % (others[0], others[2]), "vu": others[1]}
        a["detection_warnings"] = ["fini %s!" % names[7]]

    edit(d, "analysis.json", stuff)
    edit(d, "meta.json", lambda m: m.update({
        "players": players, "me": others[2], "mode": names[0], "game_version": names[1], "app_version": names[2],
        "summary": dict(m["summary"], name=names[0], jungler=names[3], note=names[4]),
        "still_spans": [[1, 2], [names[0], 3]], "minimap": {"verified": True, "monitor": names[0]}, "divers": names}))
    settings.write_json(os.path.join(d, "live_final.json"), {"allPlayers": [
        {"riotIdGameName": others[1], "summonerName": others[1], "championName": "Zed"}]})
    settings.write_json(os.path.join(d, "client_game.json"), {"participantIdentities": [
        {"participantId": 1, "player": {"gameName": "AutreCompte", "tagLine": "99"}}]})
    edit(d, "tracks.json", lambda t: t["champions"].update({names[0]: {"x": [1], "y": [1]}, "note": names[1]}))

    def decode(package, scrub):
        text = gzip.decompress(sync.pack(package, scrub)).decode("utf-8")
        assert "\\u" not in text                                       # rien de caché derrière un échappement
        return text

    package, _key, scrub = sync.build("20260101-100000", d, lambda c: PNG, "MonAutreMoi#EUW")
    text = decode(package, scrub).casefold()
    for n in names + others:
        assert n.casefold() not in text, n
        short = n.split("#")[0].casefold()
        if short not in ("good", "garen"):                             # un mot du débrief et un champion
            assert short not in text, short
    assert "puuid" not in text and "monautremoi" not in text
    a = package["analysis"]
    assert a["story"]["moments"][0]["views"]["blue"]["verdict"] == "good"                # les valeurs fixes restent
    assert a["story"]["moments"][0]["views"]["blue"]["title"] == "Mort de un joueur"
    assert a["economy"]["blue"]["items"]["hero"]["final"][0]["name"] == "Coiffe de Rabadon"
    assert a["deaths"]["Evelynn"][0] == {"killer": None, "assisters": ["Zed"], "t": 3.0}
    assert a["lineup_error"] == "KeyError" and "champ_inconnu" not in a
    assert [p["champion"] for p in a["players"]] == champs and all("name" not in p for p in a["players"])


def test_nothing_leaves_if_a_name_is_still_there():
    d = add_game("20260101-100000")
    package, _key, scrub = sync.build("20260101-100000", d, None, None)
    package["analysis"]["oubli"] = "MonPseudoSecret"
    with pytest.raises(sync.SyncError, match="rien n'a été envoyé"):
        sync.pack(package, scrub)


@pytest.fixture(scope="module")
def full_game(tmp_path_factory):
    """Une vraie analyse complète d'une longue partie fabriquée."""
    home = tmp_path_factory.mktemp("sync-home")
    old = os.environ.get("JUNGLEDEBRIEF_HOME")
    os.environ["JUNGLEDEBRIEF_HOME"] = str(home)
    try:
        base, out = str(home / "base"), str(home / "partie")
        os.makedirs(base)
        players = [{k: p[k] for k in ("champion", "name", "team", "position", "me")} for p in sim.SimGame().players]
        settings.write_json(os.path.join(base, "analysis.json"), {"players": players, "calibration": {"quality": 0.9}})
        settings.write_json(os.path.join(base, "meta.json"), {"created": 1767261600.0, "simulated": True})
        longgame.write_session(base, out, seed=3, client=True, diver=("blue", 6))
        pipeline.reanalyse(out)
        return out
    finally:
        if old is None:
            os.environ.pop("JUNGLEDEBRIEF_HOME", None)
        else:
            os.environ["JUNGLEDEBRIEF_HOME"] = old


def test_a_name_made_of_digits_does_not_block_the_game():
    scrub = sync.Anonymizer({"12345"}, [])
    assert sync.pack({"tracks": {"gold": 12345}}, scrub)
    with pytest.raises(sync.SyncError):
        sync.pack({"analysis": {"text": "Mort de 12345."}}, scrub)


def test_a_full_debrief_arrives_whole_except_the_names(full_game):
    package, _key, scrub = sync.build("20260101-100000", full_game, None, "Moi")
    body = sync.pack(package, scrub)
    assert len(body) < sync.MAX_GZIP
    original = settings.read_json(os.path.join(full_game, "analysis.json"))
    assert set(original) <= set(sync.ANALYSIS_FIELDS), "nouveau champ d'analyse : l'ajouter à sync.ANALYSIS_FIELDS"
    for p in original["players"]:
        p.pop("name")
    assert package["analysis"] == original
    assert package["tracks"] == settings.read_json(os.path.join(full_game, "tracks.json"))


def test_every_fixed_word_of_a_debrief_is_known(full_game):
    """Un mot fixe absent de sync.WORDS serait abîmé si un joueur portait ce pseudo."""
    package, _key, scrub = sync.build("20260101-100000", full_game, None, None)
    found = set()

    def walk(obj):
        if isinstance(obj, dict):
            found.update(k for k in obj if k not in scrub.champions)
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str) and re.fullmatch("[a-z_0-9]+", obj):
            found.add(obj)
    walk(dict(package, uid=None))
    assert {w for w in found if w.casefold() not in sync._vocabulary()} == set()


# ---------------------------------------------------------------------- envoi
def test_simulated_games_only_go_to_a_local_site_in_demo_mode(site):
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


def test_each_analysis_is_sent_once_ready(site, full_game):
    app = server.App(demo=True)
    sid = "20260101-100000"
    d = os.path.join(settings.sessions_dir(), sid)
    shutil.copytree(full_game, d)
    app.outbox.connect(site.code)
    assert states(app) == {sid: "new"} and site.posts == []                              # rien ne part à la connexion
    assert app.reprocess(sid)["ok"] is True
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())
    info = app.sessions()[0]["site"]
    assert info["state"] == "sent" and info["url"].startswith(site.url + "/#/d/") and info["error"] is None
    # changer de joueur renvoie le débrief, à la même place
    assert app.set_me(sid, "LeeSin")["ok"] is True
    wait_for(lambda: len(site.posts) == 2 and app.outbox.idle())
    assert site.posts[1]["analysis"]["me"]["champion"] == "LeeSin" and len(site.games) == 1
    # envoi automatique coupé : le changement est signalé, rien ne part
    app.outbox.set_auto(False)
    assert app.set_me(sid, "Evelynn")["ok"] is True
    assert states(app) == {sid: "changed"} and app.outbox.idle() and len(site.posts) == 2
    assert app.outbox.send(sid)["ok"] is True
    wait_for(lambda: len(site.posts) == 3 and app.outbox.idle())
    assert states(app) == {sid: "sent"}


def test_a_debrief_without_a_chosen_player_waits(site):
    add_game("20260101-100000", me=False)
    app = server.App()
    app.outbox.connect(site.code)
    assert states(app) == {"20260101-100000": "no_me"}
    out = app.outbox.send("20260101-100000")
    assert out["ok"] is False and "ton joueur" in out["error"]
    app.outbox.after_analysis("20260101-100000")
    assert app.outbox.send_all() == {"ok": True, "queued": 0, "no_me": 1} and site.posts == []


def test_send_all_refreshes_old_analyses_and_skips_what_is_there(site, monkeypatch):
    app = server.App()
    old = add_game("20260101-100000", game_id=7000000001)
    add_game("20260102-100000", game_id=7000000002)
    add_game("20260103-100000", game_id=7000000002)                                     # la même, capturée deux fois
    add_game("20260104-100000", game_id=7000000004, status="error")
    edit(old, "analysis.json", lambda a: a.update(app_version="0.3.0"))
    redone = []

    def reanalyse(d, progress=None, log=None, keep_better=False):
        redone.append(os.path.basename(d))
        edit(d, "analysis.json", lambda a: a.update(app_version=__version__))
        edit(d, "meta.json", lambda m: m.update(processed=2.0))

    monkeypatch.setattr(pipeline, "reanalyse", reanalyse)
    app.outbox.connect(site.code)
    assert app.outbox.send_all() == {"ok": True, "queued": 2, "no_me": 0}
    wait_for(app.outbox.idle)
    assert redone == ["20260101-100000"] and [p["order"] for p in site.posts] == [7000000001, 7000000002]
    assert site.posts[0]["app_version"] == __version__
    assert states(app) == {"20260101-100000": "sent", "20260102-100000": "older", "20260103-100000": "sent",
                           "20260104-100000": None}
    assert "à nouveau" in app.outbox.send("20260102-100000")["error"]
    assert app.outbox.send_all()["queued"] == 0
    # une partie effacée sur le site redevient « pas encore envoyée »
    del site.games[site.posts[0]["uid"]]
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle)
    assert len(site.posts) == 3
    # une version plus récente de l'appli : l'analyse est refaite, puis renvoyée
    edit(old, "analysis.json", lambda a: a.update(app_version="0.4.1"))
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle)
    assert redone == ["20260101-100000"] * 2 and len(site.posts) == 4


@pytest.mark.parametrize("version,missing", [
    (None, ("app_version", "story", "economy", "sources", "lineup", "scoreboard", "final_stats", "detection_warnings")),
    ("0.2.1", ("lineup", "scoreboard", "final_stats")), ("0.3.0", ("scoreboard",)), ("0.4.0", ())])
def test_debriefs_of_every_older_version_reach_the_site_complete(site, full_game, version, missing):
    """Faits par les versions 0.1 à 0.4, images effacées et fichier du replay absent."""
    sid = "20260101-100000"
    d = os.path.join(settings.sessions_dir(), sid)
    shutil.copytree(full_game, d, ignore=shutil.ignore_patterns("frames"))
    edit(d, "analysis.json", lambda a: ([a.pop(k, None) for k in missing], a["me"].pop("source", None),
                                        a.update(app_version=version) if version else None))
    edit(d, "meta.json", lambda m: m.update(replay={"file": "EUW1-7000000123.rofl", "path": "/absent/x.rofl"}))
    app = server.App(demo=True)
    assert app.outbox.connect(site.code)["to_send"] == 1
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle, 60)
    assert states(app) == {sid: "sent"} and app.sessions()[0]["site"]["old"] is False
    sent = site.posts[0]["analysis"]
    assert sent["app_version"] == __version__ and sent["me"]["champion"] == "Evelynn"
    assert all(sent[k] for k in ("story", "economy", "lineup", "scoreboard"))
    assert settings.read_json(os.path.join(d, "analysis.json"))["app_version"] == __version__


def test_an_old_debrief_that_cannot_be_redone_leaves_as_it_is(site, monkeypatch):
    d = add_game("20260101-100000")
    edit(d, "analysis.json", lambda a: a.update(app_version="0.3.0"))
    before = {n: open(os.path.join(d, n), "rb").read() for n in ("analysis.json", "meta.json", "tracks.json")}
    app = server.App()
    assert app.outbox.connect(site.code)["to_send"] == 1
    # la relance échoue après avoir déjà réécrit des fichiers
    real, tries = settings.write_json, []

    def full_disk(path, data):
        if path.endswith("meta.json") and data.get("processed") != 1.0:
            tries.append(path)
            raise OSError("disque plein")
        real(path, data)

    monkeypatch.setattr(settings, "write_json", full_disk)
    assert app.outbox.send_all()["queued"] == 1
    wait_for(app.outbox.idle)
    assert len(tries) == 1 and [p["app_version"] for p in site.posts] == ["0.3.0"]
    assert before == {n: open(os.path.join(d, n), "rb").read() for n in before}
    assert not [n for n in os.listdir(d) if n.endswith(".tmp") and "meta" not in n]
    info = app.sessions()[0]["site"]
    assert info["state"] == "sent" and info["old"] is True and app.outbox.to_send() == 0
    assert app.outbox.send_all()["queued"] == 0                                 # déjà essayé avec cette version
    monkeypatch.setattr(sync, "__version__", "9.9.9")
    assert app.outbox.send_all()["queued"] == 1                                 # une autre version aura sa chance
    wait_for(app.outbox.idle)


def test_retries_then_success(site, monkeypatch):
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


def test_a_site_that_stays_down_stops_the_queue_and_resumes_next_time(site, monkeypatch):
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
def test_refusals_are_not_retried(site, status, words):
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


def test_a_revoked_code_stops_everything(site):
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


def test_disconnecting_empties_the_queue(site, monkeypatch):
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


def test_another_site_does_not_get_what_was_meant_for_the_first(site, monkeypatch):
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


def test_the_worker_waits_for_a_running_analysis(site):
    add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    with app.working("20260101-100000"):
        app.outbox.send("20260101-100000")
        time.sleep(0.5)
        assert site.posts == []
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())


def test_the_token_shows_up_nowhere(site, monkeypatch, capsys):
    """Ni dans l'état, ni dans les fichiers, ni dans le diagnostic, ni dans les erreurs, même au pire moment."""
    d = add_game("20260101-100000")
    app = server.App()
    app.outbox.connect(site.code)
    app.outbox.send("20260101-100000")
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())

    def crash(*a, **k):
        raise ValueError("en-tête invalide : Bearer " + TOKEN)

    monkeypatch.setattr(sync, "build", crash)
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
    assert "Débrief envoyé au site." in log and "localhost" not in log                   # ni l'adresse du site
    # le jeton part dans l'en-tête, jamais dans l'adresse ni dans le corps
    assert all(TOKEN not in path for _m, path, _h in site.requests) and TOKEN not in json.dumps(site.posts)


def test_deleted_images_do_not_prevent_sending(site):
    d = add_game("20260101-100000")
    assert retention.delete_images(d)
    app = server.App()
    app.outbox.connect(site.code)
    app.outbox.send("20260101-100000")
    wait_for(lambda: len(site.posts) == 1 and app.outbox.idle())
    assert "frames_deleted" not in json.dumps(site.posts[0])
