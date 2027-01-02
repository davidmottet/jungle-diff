"""De quoi tester sans League of Legends : faux fichiers, capture simulée. Rien ici ne touche à une vraie installation."""
from __future__ import annotations

import json
import os
import sys
import time

import pytest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PLUGIN not in sys.path:
    sys.path.insert(0, PLUGIN)


@pytest.fixture(autouse=True)
def app_home(tmp_path, monkeypatch):
    """Chaque test travaille dans son propre dossier de données."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("JUNGLEDEBRIEF_HOME", str(home))
    return home


def stats_for(index: int, name: str, champion: str, team: int, position: str, win: bool) -> dict:
    return {
        "RIOT_ID_GAME_NAME": name, "RIOT_ID_TAG_LINE": "EUW", "NAME": name, "SKIN": champion,
        "TEAM": str(team), "TEAM_POSITION": position, "INDIVIDUAL_POSITION": position,
        "WIN": "Win" if win else "Fail", "CHAMPIONS_KILLED": str(index), "NUM_DEATHS": str(index + 1),
        "ASSISTS": str(2 * index), "MINIONS_KILLED": "120", "NEUTRAL_MINIONS_KILLED": "30",
        "GOLD_EARNED": "9000", "LEVEL": "13", "PUUID": "puuid-%d" % index,
    }


PLAYERS = [
    ("Zed le Vrai", "Garen", 100, "TOP"), ("Moi", "Volibear", 100, "JUNGLE"), ("Mid", "Ahri", 100, "MIDDLE"),
    ("Adc", "Jinx", 100, "BOTTOM"), ("Sup", "Thresh", 100, "UTILITY"),
    ("Top2", "Darius", 200, "TOP"), ("Jgl2", "LeeSin", 200, "JUNGLE"), ("Mid2", "Zed", 200, "MIDDLE"),
    ("Adc2", "Caitlyn", 200, "BOTTOM"), ("Sup2", "Lulu", 200, "UTILITY"),
]


def make_rofl(path, length_ms: int = 1777000, version: str = "16.24.123.4567", players=PLAYERS,
              blue_wins: bool = True, lower_keys: bool = False) -> str:
    """Écrit un faux fichier .rofl : des octets quelconques, puis le bloc JSON lisible, puis d'autres octets."""
    stats = [stats_for(i, n, c, t, pos, (t == 100) == blue_wins) for i, (n, c, t, pos) in enumerate(players)]
    if lower_keys:
        stats = [{k.lower(): v for k, v in s.items()} for s in stats]
    meta = {"gameLength": length_ms, "gameVersion": version, "lastGameChunkId": 60, "lastKeyFrameId": 30,
            "statsJson": json.dumps(stats)}
    blob = b"RIOT\x02\x00" + bytes(range(256)) * 40 + b'{"pas": "le bon bloc"}' + os.urandom(2048)
    blob += json.dumps(meta, separators=(",", ":")).encode("utf-8") + os.urandom(64)
    with open(str(path), "wb") as f:
        f.write(blob)
    return str(path)


@pytest.fixture
def fake_install(tmp_path):
    """Une fausse installation : appli, game.cfg et deux replays."""
    app = tmp_path / "Applications" / "League of Legends.app"
    cfg_dir = app / "Contents" / "LoL" / "Config"
    cfg_dir.mkdir(parents=True)
    cfg = cfg_dir / "game.cfg"
    cfg.write_bytes(b"[General]\r\nWindowMode=1\r\nHeight=1800\r\n\r\n[HUD]\r\nMinimapScale=1.0000\r\n")
    replays = tmp_path / "Documents" / "League of Legends" / "Replays"
    replays.mkdir(parents=True)
    old = make_rofl(replays / "EUW1-7000000001.rofl", length_ms=1777000, blue_wins=False)
    new = make_rofl(replays / "EUW1-7000000002.rofl", length_ms=1553000, blue_wins=True)
    now = time.time()
    os.utime(old, (now - 7200, now - 7200))
    os.utime(new, (now - 60, now - 60))
    return {"app": str(app), "cfg": str(cfg), "replays": str(replays), "old": old, "new": new,
            "config": {"lol_app": str(app), "replays_dir": str(replays)}}


def run_simulated_capture(home: str, mode: str = "auto", speed: float = 40.0, live: bool = False,
                          process: bool = True, timeout: float = 240.0, client: bool = False) -> dict:
    """Fait tourner l'enregistreur sur le replay simulé. Renvoie le dossier de session et l'état final.

    `live` : le faux jeu répond aussi aux « données de jeu en direct » ; `client` : un faux client League of
    Legends sert la chronologie de la partie (lue à travers le même code que le vrai).
    """
    from jungledebrief import gameapi, lcu, recorder, settings, sim

    old = os.environ.get("JUNGLEDEBRIEF_HOME")
    os.environ["JUNGLEDEBRIEF_HOME"] = str(home)
    game = sim.SimGame()
    server = sim.SimApiServer(game, live_ok=live).start()
    screen = sim.SimScreen(game)
    truth: list = []

    class Capturer(sim.SimCapturer):
        def grab(self, region):
            img = super().grab(region)
            truth.append((time.time(), self.clock.now()))
            return img

    client_server = sim.SimClientServer(game).start() if client else None

    def client_fetch(game_id, length):
        reader = lcu.Lcu(client_server.port, client_server.password, "http")
        return {"game_id": game_id, "game": lcu.sanitize(reader.get("/lol-match-history/v1/games/%d" % game_id)),
                "timeline": lcu.sanitize(reader.get("/lol-match-history/v1/game-timelines/%d" % game_id))}

    try:
        cfg = settings.load_config()
        cfg["speed"] = speed
        if mode == "manual":
            server.clock.update({"time": 0.0, "paused": True})        # replay en pause à 0:00, comme demandé
        rec = recorder.Recorder(cfg, mode=mode, api=gameapi.GameApi(server.base_url),
                                capturer_factory=lambda: Capturer(screen, server.clock, server.render),
                                simulated=True, preset_meta=game.metadata(), process=process,
                                client_fetch=client_fetch if client else None)
        rec.start()
        t0 = time.time()
        started = False
        while rec.alive() and time.time() - t0 < timeout:
            st = rec.status()
            if mode == "manual" and st["state"] == "recording":
                if not started and st["frames"] >= 6:
                    server.clock.update({"speed": speed, "paused": False})     # « barre d'espace »
                    started = True
                elif started and server.clock.state()["time"] >= game.length - 0.01 and st["frames"] > 40:
                    time.sleep(0.6)
                    rec.finish_now()                                           # bouton « Terminer »
            time.sleep(0.1)
        if rec.alive():
            rec.cancel()
            rec.join(10)
            raise AssertionError("la capture simulée ne s'est pas terminée à temps")
        return {"dir": rec.session_dir, "status": rec.status(), "game": game, "truth": truth}
    finally:
        server.stop()
        if client_server:
            client_server.stop()
        if old is None:
            os.environ.pop("JUNGLEDEBRIEF_HOME", None)
        else:
            os.environ["JUNGLEDEBRIEF_HOME"] = old


@pytest.fixture(scope="session")
def sim_run(tmp_path_factory):
    """La chaîne complète (capture pilotée + analyse) sur la partie simulée, une fois pour tous les tests."""
    home = tmp_path_factory.mktemp("sim-home")
    return run_simulated_capture(str(home))


def copy_session(sim_run, tmp_path, name: str = "session", frames: bool = False) -> str:
    """Une copie de la capture simulée, pour y ajouter des données sans toucher à l'originale."""
    import shutil
    dst = os.path.join(str(tmp_path), name)
    shutil.copytree(sim_run["dir"], dst, ignore=None if frames else shutil.ignore_patterns("frames"))
    return dst


def add_client_files(session_dir: str, game) -> None:
    """Range dans la capture ce qu'un client League of Legends aurait renvoyé pour cette partie."""
    from jungledebrief import lcu, settings, sim
    settings.write_json(os.path.join(session_dir, "client_game.json"), lcu.sanitize(sim.client_game(game)))
    settings.write_json(os.path.join(session_dir, "client_timeline.json"), lcu.sanitize(sim.client_timeline(game)))


def add_live_files(session_dir: str, game, step: float = 5.0, until: float | None = None) -> None:
    """Range dans la capture ce que le jeu aurait donné pendant le replay (relevés toutes les 5 s, événements)."""
    from jungledebrief import recorder, settings, sim
    end = game.length if until is None else until
    t = 0.0
    with open(os.path.join(session_dir, "live.jsonl"), "w", encoding="utf-8") as f:
        while t <= end:
            f.write(json.dumps(recorder.live_sample(t, sim.live_payload(game, t)), ensure_ascii=False) + "\n")
            t += step
    settings.write_json(os.path.join(session_dir, "live_final.json"), sim.live_payload(game, end))


@pytest.fixture(autouse=True)
def no_download(monkeypatch):
    """Aucun test ne télécharge quoi que ce soit : ce que le cache de test n'a pas se comporte comme sans Internet."""
    from jungledebrief import ddragon

    def refuse(url, timeout=20.0):
        raise OSError("pas de téléchargement pendant les tests : " + url)

    monkeypatch.setattr(ddragon, "_fetch", refuse)


def fake_ddragon(version: str = "16.24.1", names: dict | None = None, portraits: bool = False) -> str:
    """Un cache Data Dragon de test (champions, objets, runes, portraits) : aucun téléchargement n'est tenté ensuite."""
    from jungledebrief import settings, sim
    cache = settings.sub_dir("ddragon")
    with open(os.path.join(cache, "versions.json"), "w", encoding="utf-8") as f:
        json.dump([version, "16.23.1", "lolpatch_7.20"], f)
    os.makedirs(os.path.join(cache, version, "champion"), exist_ok=True)
    names = dict({c: c for c in sim.CHAMPION_KEYS}, **(names or {}))
    champs = {cid: {"name": n, "key": str(sim.CHAMPION_KEYS.get(cid, 9000 + i))}
              for i, (cid, n) in enumerate(names.items())}
    with open(os.path.join(cache, version, "champion.json"), "w", encoding="utf-8") as f:
        json.dump({"data": champs}, f)
    items = {}
    for item_id, it in sim.ITEMS.items():
        row = {"name": it["name"], "gold": {"total": it["total"]}, "tags": []}
        if it["trinket"]:
            row["tags"].append("Trinket")
        if it["consumable"]:
            row["tags"].append("Consumable")
        if it["boots"]:
            row["tags"].append("Boots")
        if it["boots_done"]:
            row["from"] = ["1001"]
        if not it["completed"] and not it["boots_done"]:
            row["into"] = ["9999"]
        if it["completed"]:
            row["gold"]["total"] = max(1600, it["total"])
        items[str(item_id)] = row
    with open(os.path.join(cache, version, "item.json"), "w", encoding="utf-8") as f:
        json.dump({"data": items}, f)
    with open(os.path.join(cache, version, "runes.json"), "w", encoding="utf-8") as f:      # une forme simple : tout à la racine
        json.dump([{"id": i, "name": r["name"], "key": r["key"]} for i, r in sim.RUNES.items()], f)
    if portraits:
        import cv2
        for cid in names:
            cv2.imwrite(os.path.join(cache, version, "champion", cid + ".png"), sim.synthetic_portrait(cid))
    return cache
