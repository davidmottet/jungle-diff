"""Le mode « J'enchaîne » : tu télécharges ton replay, tu le lances, et ton résumé arrive tout seul.

Tant que l'interrupteur est allumé, l'appli regarde deux choses sur ce Mac :
- le dossier des replays : un fichier apparu depuis, et fini d'écrire, donne un premier jet (ses chiffres de fin) ;
- le replay ouvert : si c'est ce fichier-là, et lui seul, l'enregistrement démarre.

Dans le doute, elle ne fait rien. Un replay qui était déjà là, une partie en cours, une durée qui correspond à deux
fichiers : rien ne démarre. Elle ne pilote pas le client, ne lit rien de la draft, et pendant une vraie partie elle se
tait (ni fenêtre, ni notification, ni son, ni envoi) et passe en priorité basse.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import statistics
import sys
import threading
import time

from . import gameapi, lol, pont, rofl, settings
from .gameapi import ApiError

TICK_S = 1.5               # un coup d'œil toutes les secondes et demie…
GAME_TICK_S = 5.0          # … et toutes les cinq secondes pendant une partie
STABLE_TICKS = 2           # coups d'œil de suite où la taille du fichier n'a pas bougé : il est fini d'écrire
UNREADABLE_S = 120.0       # un fichier qui ne bouge plus et reste illisible pendant ce temps est abandonné
SAME_TICKS = 2             # coups d'œil de suite où le même replay est ouvert, avant de démarrer
MATCH_S = 3.0              # écart de durée toléré entre le replay ouvert et son fichier, quand son nom est caché
PENDING_S = 2 * 3600.0     # un replay téléchargé et pas lancé dans ce délai redevient un vieux replay
RECENT_S = 30 * 60.0       # replay déjà là à l'allumage : proposé (jamais pris) s'il a moins d'une demi-heure
API_WAIT_S = 20.0          # replay ouvert sans que son API réponde : on le dit après ce délai (il charge peut-être)

SETUP_S = 12.0             # retour au début, minimap repérée et vérifiée
#: analyse tant que ce Mac n'a rien mesuré : (réglage en secondes, secondes par image), 30 s pour une demi-heure
MODEL = (7.0, 23.0 / 1800)
LEARN_FROM = 5             # nombre de résumés récents dont on retient la durée d'analyse
LOOP = (0.12, 0.84)        # avancement au début et à la fin de la lecture des images, la longue étape (voir pipeline)
USUAL = (20, 30, 40)       # durées de partie données en exemple sur l'accueil
DRAFT = "r-"               # identifiant d'un premier jet sans capture : « r- » et le numéro de la partie


# ---------------------------------------------------------------------------
# Combien de temps encore ?
# ---------------------------------------------------------------------------

def learned(root: str) -> tuple[float, float]:
    """Durée du réglage et temps par image sur ce Mac, d'après ses derniers résumés ; à défaut, MODEL."""
    known = []
    for name in sorted(os.listdir(root), reverse=True):
        meta = settings.read_json(os.path.join(root, name, "meta.json"))
        timing = meta.get("timing") if isinstance(meta, dict) else None
        # Lue en priorité basse, ou pendant qu'une autre était filmée : pas représentatif.
        if not isinstance(timing, dict) or meta.get("interrupted") == "game" or timing.get("slowed"):
            continue
        total, setup, images = (timing.get(k) for k in ("analysis_s", "setup_s", "images"))
        if all(isinstance(v, (int, float)) for v in (total, setup, images)) and images > 0 and 0 <= setup < total:
            known.append((setup, (total - setup) / images))
        if len(known) == LEARN_FROM:
            break
    return tuple(statistics.median(column) for column in zip(*known)) if known else MODEL


def analysis(images: float, model: tuple[float, float]) -> float:
    return model[0] + model[1] * images


def whole(length: float, speed: float, model: tuple[float, float], sample_dt: float = 1.0) -> float:
    """Du lancement du replay au résumé, en secondes, pour une partie de cette durée."""
    return SETUP_S + length / max(0.5, speed) + analysis(length / max(0.1, sample_dt), model)


def remaining(st: dict, model: tuple[float, float]) -> float | None:
    """Secondes avant le résumé, d'après l'état de la capture. None quand ça ne peut pas se dire (pause, fin)."""
    state = st.get("state")
    if not st.get("running") or state == "paused_hidden" or st.get("mode") == "manual" and state != "processing":
        return None
    if state == "processing":
        setup, loop = max(1.0, model[0]), model[1] * max(1, st.get("frames") or 1)
        done = min(1.0, max(0.0, (float(st.get("progress") or 0.0) - LOOP[0]) / (LOOP[1] - LOOP[0])))
        spent = float(st.get("phase_s") or 0.0) - float(st.get("loop_s") or 0.0)
        slow = max(1.0, spent / setup)        # le réglage a pris plus longtemps que prévu : la suite aussi, sans doute
        if st.get("loop_s") is None:
            return max(0.0, setup - spent) + loop * slow + 1.0
        if done >= 0.1:                       # assez avancé pour se fier au temps réellement passé
            return st["loop_s"] * (1.0 - done) / done + 1.0
        return loop * slow * (1.0 - done) + 1.0
    total = st.get("length") or 0.0
    if st.get("until"):
        total = min(total, st["until"]) if total else st["until"]
    if not total:
        return None
    dt = st.get("sample_dt") or 1.0
    if state != "recording":
        return whole(total, st.get("speed") or 8.0, model, dt)
    pace = st.get("pace") or st.get("speed") or 8.0
    return max(0.0, total - (st.get("game_time") or 0.0)) / max(0.25, pace) + analysis(total / dt, model)


# ---------------------------------------------------------------------------
# Ce qui tourne sur ce Mac
# ---------------------------------------------------------------------------

def look(api: gameapi.GameApi) -> dict:
    """Vraie partie, replay, ou rien ? {"in_game", "playing": {"path", "length"} | None, "silent"}.

    Un replay se reconnaît à son fichier .rofl, dans la ligne de commande du jeu, ou à son API de lecture, qui n'existe
    pas dans une vraie partie. Tout jeu ouvert qui n'est pas sûrement un replay est traité comme une vraie partie.
    """
    games = lol.games()
    plain = [g for g in games if g["is_game"] and not g["replay"]]
    replays = [g for g in games if g["replay"]]
    if plain and replays:
        return {"in_game": True, "playing": None, "silent": False}
    try:
        pb = api.playback()
        length = float(pb.get("length") or 0.0) if isinstance(pb, dict) and "time" in pb else 0.0
        answers = isinstance(pb, dict) and "time" in pb
    except (ApiError, TypeError, ValueError):
        answers, length = False, 0.0
    if not answers:
        return {"in_game": bool(plain), "playing": None, "silent": bool(replays)}
    path = next((g["rofl"] for g in replays if g["rofl"]), None)
    if not replays and _someone_plays(api):
        return {"in_game": True, "playing": None, "silent": False}
    return {"in_game": False, "silent": False,
            "playing": {"path": os.path.realpath(path) if path else None, "length": length, "named": bool(replays)}
            if length > 0 else None}


def _someone_plays(api: gameapi.GameApi) -> bool:
    """Dans une vraie partie, le jeu donne le nom de la personne qui joue ; dans un replay, une erreur."""
    try:
        name = api._request("GET", "/liveclientdata/activeplayername")
    except ApiError:
        return False
    return isinstance(name, str) and bool(name.strip())


def draft_id(name: str) -> str:
    number = rofl.game_id_from_name(name)
    return DRAFT + (str(number) if number else hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:12])


def captured(root: str) -> dict[int, str]:
    """Numéro de partie → capture la plus récente qui en a un débrief."""
    out = {}
    for name in sorted(os.listdir(root)):
        meta = settings.read_json(os.path.join(root, name, "meta.json"))
        if not isinstance(meta, dict) or meta.get("simulated") or meta.get("status") not in ("done", "captured"):
            continue
        replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
        number = replay.get("game_id") or rofl.game_id_from_name(replay.get("file") or "")
        if number:
            out[number] = name
    return out


class Chain:
    """Le guetteur du mode « J'enchaîne ». `app` est le server.App ; tout passe par un seul fil."""

    def __init__(self, app, demo: bool = False):
        self.app = app
        self.demo = demo
        self.on = False
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._quit = threading.Event()
        self.since = 0.0
        self.old: set[str] = set()              # fichiers déjà là à l'allumage : jamais pris tout seuls
        self.files: dict[str, dict] = {}        # fichiers apparus depuis
        self.in_game = False
        self.note: str | None = None            # pourquoi rien ne démarre alors qu'un replay est ouvert
        self.open: dict | None = None           # la page à montrer : {"seq", "id", "stage", "draft"}
        self._draft_of: dict[str, str] = {}     # capture → premier jet de la même partie
        self._held: list[str] = []              # résumés prêts pendant une partie
        self._to_send: list[str] = []           # envois au site remis à la fin de la partie
        self._same: tuple = (None, 0)
        self._silent_since: float | None = None
        self._ended: str | None = None          # dernière capture dont on a déjà tiré les conséquences
        self._just_filmed = False               # le replay encore ouvert est celui qui vient d'être enregistré
        self._model: tuple[float, tuple] = (0.0, MODEL)
        self._offer: dict | None = None

    # ------------------------------------------------------------ interrupteur
    def set(self, on: bool) -> None:
        with self._lock:
            if on == self.on:
                return
            self.on = on
            for f in self.files.values():
                self._close_draft(f)
            self.files, self._offer, self.note, self._same = {}, None, None, (None, 0)
            if on:
                self.open = None                # rallumer ne rouvre pas un ancien résumé
                self.since = time.time()
                self.old = {r["path"] for r in self._replays()}
                self._offer = self._find_offer()
                if not self.demo:               # en mode test, on ne regarde ni le vrai dossier ni le vrai jeu
                    shutil.rmtree(settings.sub_dir("drafts"), ignore_errors=True)
                    self._quit = threading.Event()
                    self._thread = threading.Thread(target=self._run, args=(self._quit,), name="chain", daemon=True)
                    self._thread.start()
                return
            self._quit.set()
        self._leave_game(show=False)

    def _run(self, quit_: threading.Event) -> None:
        said = None
        while not quit_.is_set():
            try:
                self.tick()
                said = None
            except Exception as e:              # un fichier ou une réponse inattendus ne doivent pas l'arrêter
                if type(e).__name__ != said:
                    said = type(e).__name__
                    print("  J'enchaîne : %s" % said, file=sys.stderr, flush=True)
            quit_.wait(self._pause())

    def _pause(self) -> float:
        return GAME_TICK_S if self.in_game else TICK_S

    def tick(self) -> None:
        """Un coup d'œil : ce qui tourne, ce qui est arrivé dans le dossier, et ce qu'il y a à lancer."""
        rec = self.app.recorder
        busy = bool(rec and rec.alive())
        filming = busy and rec.state != "processing" and not rec.interrupted
        seen = {"in_game": False, "playing": None, "silent": False} if filming else look(self._api())
        playing = seen["playing"]
        # Fichier inconnu : on se fie à la durée, et il faut alors connaître celle des vieux replays. Lu sans verrou.
        rivals = self._others_with(playing["length"]) if playing and not playing["named"] and self.files else 0
        with self._lock:
            if not self.on:
                return
            if self._note_game(seen["in_game"]):
                return
            self._scan()
            if not busy:
                self._follow(rec, playing)
            self._silent_since = (self._silent_since or time.time()) if seen["silent"] else None
            self.note = None
            chosen = None if busy else self._choose(playing, rivals)
        if chosen:
            self._launch(chosen)

    def _note_game(self, playing: bool) -> bool:
        """Une vraie partie commence, continue ou finit. Renvoie vrai tant qu'il y en a une : on ne fait rien d'autre."""
        if playing and not self.in_game:
            self.in_game = True
            lol.set_background(True)
        elif not playing and self.in_game:
            self._leave_game(show=True)
        return self.in_game

    def _leave_game(self, show: bool) -> None:
        """La partie est finie (ou le mode est coupé) : priorité normale, et ce qui attendait repart."""
        with self._lock:
            was, self.in_game = self.in_game, False
            held, self._held = self._held, []
            send, self._to_send = self._to_send, []
        if was:
            lol.set_background(False)
        if show and held:
            self._show(held[-1], "complet")
        for sid in send:
            self.app.outbox.after_analysis(sid)

    # ------------------------------------------------------------ le dossier
    def _api(self) -> gameapi.GameApi:
        return gameapi.GameApi(self.app.config().get("api_url") or settings.DEFAULTS["api_url"], timeout=1.0)

    def _replays(self) -> list[dict]:
        return [] if self.demo else lol.list_replays(self.app.config(), limit=2000)

    def _scan(self) -> None:
        now, present = time.time(), set()
        for r in self._replays():
            path = r["path"]
            present.add(path)
            if path in self.old:
                continue
            f = self.files.get(path)
            # Vieux fichier d'un dossier qu'on vient de choisir, ou copié là : la copie ne remet sa date qu'à la fin.
            if (f is None or f["state"] in ("writing", "unreadable")) and r["mtime"] < self.since - 2.0:
                self.files.pop(path, None)
                self.old.add(path)
                continue
            if f is None:
                f = self.files[path] = {"path": path, "name": r["name"], "id": draft_id(r["name"]), "state": "writing",
                                        "size": r["size"], "mark": None, "still": 0, "at": now, "armed": True}
            if f["state"] in ("writing", "unreadable"):
                self._read(f, r, now)
            elif f["state"] == "ready" and now - f["at"] > PENDING_S:
                self._forget(f)
        for path in [p for p, f in self.files.items() if p not in present and f["state"] != "started"]:
            del self.files[path]

    def _read(self, f: dict, r: dict, now: float) -> None:
        mark = (r["size"], r["mtime"])
        if f["mark"] != mark:
            f.update(mark=mark, size=r["size"], still=0, state="writing", at=now)
            return
        f["still"] += 1
        if f["state"] == "unreadable" or f["still"] < STABLE_TICKS or not r["size"]:
            return
        try:
            meta = rofl.read(f["path"])
            if not meta.get("game_length") or len(meta.get("players") or []) != 10:
                raise rofl.RoflError("chiffres de fin absents")
        except Exception:                       # pas fini d'écrire, ou forme inconnue : on réessaie un moment
            if now - f["at"] > UNREADABLE_S:
                f["state"] = "unreadable"
            return
        if meta.get("game_id") in captured(settings.sessions_dir()):
            self._forget(f)
            return
        f.update(state="ready", at=now, length=float(meta["game_length"]))
        self._write_draft(f["id"], meta)
        self._offer = None
        self._show(f["id"], "premier")

    def _forget(self, f: dict) -> None:
        self.files.pop(f["path"], None)
        self.old.add(f["path"])
        self._close_draft(f)

    @staticmethod
    def _close_draft(f: dict) -> None:
        """Le premier jet reste lisible, mais il n'annonce plus de suite."""
        path = os.path.join(settings.app_dir(), "drafts", f["id"], "meta.json")
        meta = settings.read_json(path)
        if isinstance(meta, dict):
            settings.write_json(path, dict(meta, status="cancelled"))

    def _write_draft(self, did: str, meta: dict) -> str:
        """Range les chiffres du fichier comme ceux d'une capture qui commence : le résumé les lit de la même façon."""
        d = os.path.join(settings.sub_dir("drafts"), did)
        os.makedirs(d, exist_ok=True)
        settings.write_json(os.path.join(d, "meta.json"), {
            "id": did, "created": time.time(), "status": "recording", "simulated": False,
            "me": self.app.config().get("me"),
            "replay": {k: v for k, v in meta.items() if k not in ("players", "path", "raw_keys")},
            "players": [p for p in meta["players"] if p.get("champion")], "game_version": meta.get("game_version")})
        return d

    # ------------------------------------------------------------ le replay ouvert
    def _follow(self, rec, playing: dict | None) -> None:
        """Une capture vient de finir (lancée ici ou à la main) : que devient son fichier ?"""
        if rec is not None and rec.session_id != self._ended:
            self._ended, self._just_filmed = rec.session_id, True
            number = (rec.meta.get("replay") or {}).get("game_id")
            for f in list(self.files.values()):
                if f.get("session") == rec.session_id or number and f["id"] == DRAFT + str(number):
                    if rec.too_short:           # fermé trop tôt : il pourra repartir…
                        f.update(state="ready", armed=False, at=time.time())
                    else:
                        self._forget(f)
                elif not rec.chain and rec.state != "done":
                    f["armed"] = False          # arrêtée à la main : on n'enchaîne pas derrière
        if playing is None:
            self._just_filmed = False
            for f in self.files.values():
                f["armed"] = True               # … une fois le replay vraiment refermé

    def _choose(self, playing: dict | None, rivals: int) -> dict | None:
        """Le fichier dont il faut lancer l'enregistrement, seulement si on est sûr que c'est lui qui est ouvert."""
        if playing is None:
            self._same = (None, 0)
            return None
        ready = [f for f in self.files.values() if f["state"] == "ready"]
        if playing["path"]:
            hits = [f for f in ready if os.path.realpath(f["path"]) == playing["path"]]
        elif playing["named"]:                  # un replay, mais son fichier est introuvable : on ne devine pas
            hits = []
        else:
            hits = [f for f in ready if abs(f["length"] - playing["length"]) <= MATCH_S]
            if hits and (len(hits) > 1 or rivals):
                self.note = "ambiguous"
                return None
        if not hits:
            self.note = None if self._just_filmed or self.files and not ready else "old_replay"
            self._same = (None, 0)
            return None
        f = hits[0]
        if not f["armed"]:
            return None
        self._same = (f["path"], self._same[1] + 1 if self._same[0] == f["path"] else 1)
        return f if self._same[1] >= SAME_TICKS else None

    def _others_with(self, length: float) -> int:
        """Nombre de vieux replays de la même durée : l'un d'eux pourrait être celui qui est ouvert."""
        return sum(1 for path in sorted(self.old, reverse=True)
                   if abs((self.app.replay_info(path).get("length") or -1e9) - length) <= MATCH_S)

    def _launch(self, f: dict) -> None:
        with self._lock:
            if not self.on or f["state"] != "ready":
                return
            f["state"] = "started"
            self._same = (None, 0)
        try:
            out = self.app.start_recording({"mode": "auto", "replay": f["path"]}, chain=True)
        except Exception:                       # on ne réessaie pas en boucle : il faudra rouvrir le replay
            f.update(state="ready", armed=False)
            raise
        with self._lock:
            if out.get("ok"):
                f["session"] = out["session"]
                self._draft_of[out["session"]] = f["id"]
            else:                               # quelqu'un a lancé une capture entre-temps : ce sera la sienne
                f["state"] = "ready"

    # ------------------------------------------------------------ résumés prêts
    def finished(self, sid: str) -> None:
        """Appelé quand un débrief vient d'être fait, quelle que soit la façon dont la capture a démarré."""
        cut = any(r.session_id == sid and r.interrupted == "game" for r in self.app.recorders())
        hold = self.on and not self.demo and (cut or self._playing_now())
        with self._lock:
            if hold:
                self._held.append(sid)
                self._to_send.append(sid)
                if not self.in_game:
                    self.in_game = True         # vu avant le prochain coup d'œil
                    lol.set_background(True)
                return
        self.app.outbox.after_analysis(sid)
        if self.on:
            with self._lock:
                newer = any(f["state"] == "ready" for f in self.files.values())
            if not newer:                       # sinon le premier jet de la partie d'après est déjà à l'écran
                self._show(sid, "complet")
            self.app.announce("Jungle Diff", self._ready_words(sid))

    def _ready_words(self, sid: str) -> str:
        """Ce qui est annoncé quand une partie est lue : où lire le débrief, sans rien promettre qui ne soit vrai."""
        if pont.present():
            return "Ton résumé est prêt : à lire pendant la file ou la draft."
        if self.app.outbox.on_its_way(sid):
            return "Partie enregistrée. Elle part sur ton site : ton débrief t'y attend."
        return "Partie enregistrée. Envoie-la sur ton site depuis l'appli pour lire ton débrief."

    def _playing_now(self) -> bool:
        return self.in_game or look(self._api())["in_game"]

    def muted(self) -> bool:
        """Faut-il se taire ? Oui dès qu'une vraie partie a commencé."""
        rec = self.app.recorder
        if self.in_game or rec is None or self.demo:
            return self.in_game
        # Replay fermé en route : le jeu encore ouvert, s'il y en a un, est une vraie partie qui se lance.
        return rec.interrupted == "game" or rec.interrupted == "closed" and look(self._api())["in_game"]

    def _show(self, sid: str, stage: str) -> None:
        with self._lock:
            seq = max(int(time.time() * 1000), (self.open or {}).get("seq", 0) + 1)
            self.open = {"seq": seq, "id": sid, "stage": stage, "draft": self._draft_of.get(sid)}

    # ------------------------------------------------------------ ce qui était déjà là
    def _find_offer(self) -> dict | None:
        """Le dernier replay déjà téléchargé, s'il est tout récent et jamais enregistré : à prendre d'un clic."""
        newest = next(iter(self._replays()), None)
        if not newest or time.time() - newest["mtime"] > RECENT_S:
            return None
        if rofl.game_id_from_name(newest["name"]) in captured(settings.sessions_dir()):
            return None
        return {"name": newest["name"], "path": newest["path"], "mtime": newest["mtime"]}

    def take(self, name: str) -> dict:
        """« Prendre aussi celui-là » : un replay déjà présent devient un nouveau replay, à ta demande."""
        with self._lock:
            offer = self._offer
            if not self.on or not offer or offer["name"] != name:
                return {"ok": False, "error": "Ce replay n'est plus proposé. Lance la capture à la main."}
            self.old.discard(offer["path"])
            self.since = min(self.since, offer["mtime"])
            self._offer = None
        return {"ok": True}

    # ------------------------------------------------------------ pour l'interface
    def model(self) -> tuple[float, float]:
        now = time.time()
        if now - self._model[0] > 60.0:
            self._model = (now, learned(settings.sessions_dir()))
        return self._model[1]

    def draft_dir(self, did: str) -> str | None:
        """Le dossier à résumer pour ce premier jet : la capture de cette partie si elle existe, sinon le fichier."""
        root = settings.sessions_dir()
        rec = self.app.recorder
        with self._lock:
            f = next((f for f in self.files.values() if f["id"] == did), None)
        if f and f["state"] == "started" and rec and rec.session_id == f.get("session") and rec.players_known():
            return os.path.join(root, rec.session_id)
        number = did[len(DRAFT):]
        sid = captured(root).get(int(number)) if number.isdigit() else None
        if sid:
            return os.path.join(root, sid)
        d = os.path.join(settings.app_dir(), "drafts", did)
        return d if os.path.exists(os.path.join(d, "meta.json")) else None

    def status(self) -> dict:
        cfg = self.app.config()
        speed, model = float(cfg.get("speed") or 8), self.model()
        dt = float(cfg.get("sample_dt") or 1.0)
        out = {"on": self.on, "in_game": self.in_game, "phase": "off", "eta": None, "note": None, "file": None,
               "offer": None, "open": None, "session": None, "speed": speed,
               "usual": [{"minutes": m, "eta": round(whole(m * 60.0, speed, model, dt))} for m in USUAL]}
        rec = self.app.recorder.status() if self.app.recorder else None
        if rec and rec["running"]:
            eta = remaining(rec, model)
            out.update(session=rec["session"], eta=None if eta is None else round(eta), state=rec["state"],
                       game_time=rec["game_time"], length=rec["length"], label=rec["label"], hint=rec["hint"],
                       interrupted=rec["interrupted"])
        if not self.on:
            return out
        with self._lock:
            out["open"] = self.open
            shown = sorted((f for f in self.files.values() if f["state"] != "started"), key=lambda f: -f["at"])
            f = shown[0] if shown else None
            if f:
                out["file"] = {"name": f["name"], "id": f["id"], "state": f["state"], "length": f.get("length"),
                               "eta": round(whole(f["length"], speed, model, dt)) if f.get("length") else None}
            out["offer"] = {k: self._offer[k] for k in ("name", "mtime")} if self._offer else None
            silent = self._silent_since is not None and time.time() - self._silent_since > API_WAIT_S
            out["note"] = "api_disabled" if silent else self.note
        out["phase"] = "game" if self.in_game else "busy" if out["session"] else f["state"] if f else "wait"
        ended = self.app.recorder
        if out["phase"] in ("wait", "ready") and ended is not None and ended.chain and ended.state == "error":
            out["error"] = ended.error
        return out
