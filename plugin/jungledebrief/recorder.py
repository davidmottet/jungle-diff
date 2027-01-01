"""Enregistrement d'un replay : on pilote la lecture et on capture la minimap.

Mode automatique : l'API de replay du jeu donne l'heure exacte de chaque image
et permet de revenir au début, d'accélérer et de mettre en pause.
Mode manuel (si l'API ne répond pas) : on capture à cadence fixe pendant que
tu lis le replay toi-même, et l'heure de jeu est reconstituée après coup.
"""
from __future__ import annotations

import collections
import csv
import json
import os
import shutil
import threading
import time
import traceback

import cv2
import numpy as np

from . import __version__, camera, gameapi, lcu, locate, lol, pont, rofl, screen, settings
from .gameapi import ApiError

STATE_LABELS = {
    "idle": "Prêt",
    "waiting_game": "En attente du replay",
    "waiting_screen": "En attente de la minimap du jeu",
    "preparing": "Préparation du replay",
    "choosing": "En attente de ton champion",
    "recording": "Capture en cours",
    "paused_hidden": "Capture en pause : la minimap du jeu n'est plus visible",
    "processing": "Analyse des images",
    "done": "Terminé",
    "error": "Erreur",
    "cancelled": "Annulé",
}
CHOOSE_S = 45.0            # le temps de choisir ton champion dans la liste du replay ; ensuite, on filme sans
MAX_FRAME_W = 560          # largeur maximale des images enregistrées
MARGIN = 0.06              # marge gardée autour de la minimap
MANUAL_FPS = 6.0
MIN_STRUCTURES = 3
PICK_HIDE_S = 4.0            # plusieurs minimaps à l'écran : temps laissé à celle du jeu pour disparaître...
PICK_SHOW_S = 6.0            # ... puis pour revenir
PICK_TESTS = 2               # nombre de fois où ce test est tenté pendant une capture
PICK_RETRY_S = 15.0          # délai avant de retester une image déjà écartée
STILL_FROM_S = 60.0          # avant, la minimap peut vraiment rester immobile (tout le monde attend)
STILL_MIN_S = 20.0           # image identique pendant ce temps de jeu : ce qu'on filme n'est plus le replay en direct
MIN_PARTIAL_S = settings.MIN_PARTIAL_S
CLOSE_IT, SOON = "Enregistré : tu peux fermer le replay. ", "Ton résumé arrive."
READING = "Tu peux ouvrir le suivant."          # sans l'analyse : le résumé se lit sur le site
MIN_ROWS = 20                # nombre d'images en dessous duquel l'analyse n'est pas possible (voir pipeline)
REFUSED_MAX = 8              # appels refusés de suite (plus personne n'écoute) : le replay est fermé
ERRORS_MAX = 25              # appels sans réponse de suite, quelle que soit la raison
GAMES_EVERY_S = 2.0          # pendant une capture : une vraie partie vient-elle de se lancer ?
OTHER_REPLAY_S = 15.0        # durée qui change d'autant pendant la capture : ce n'est plus le même replay
PACE_S = 30.0                # la vitesse réelle de lecture est mesurée sur les dernières secondes
#: une seule lecture d'images à la fois : les parties filmées à la suite attendent leur tour
READING_TURN = threading.Lock()
REFERENCE_MATCH = 0.55       # ressemblance minimale avec le fond de carte vu au début (1 = identique)


class Cancelled(Exception):
    pass


class TooShort(RuntimeError):
    """Le replay a été fermé trop tôt pour qu'on puisse en tirer quelque chose."""


def live_sample(t: float, live: dict) -> dict:
    """Ce qu'on garde d'un relevé des données du jeu : niveau, score, sbires et objets de chaque joueur."""
    return {"t": round(t, 2), "players": [
        {"champion": str(p.get("rawChampionName") or p.get("championName") or "").rsplit("_", 1)[-1],
         "name": p.get("riotIdGameName") or p.get("summonerName"), "level": p.get("level"),
         "dead": p.get("isDead"), "respawn": p.get("respawnTimer"), "scores": p.get("scores"),
         "items": [[i.get("itemID"), i.get("count") or 1, i.get("price")]
                   for i in (p.get("items") or []) if isinstance(i, dict)]}
        for p in live["allPlayers"] if isinstance(p, dict)]}


def save_client_data(session_dir: str, fetch, game_id, length) -> tuple[bool, str | None]:
    """Lit la partie dans le client et la range dans le dossier de la capture. Renvoie (réussi, raison)."""
    try:
        data = fetch(game_id, length)
        settings.write_json(os.path.join(session_dir, "client_game.json"), data["game"])
        settings.write_json(os.path.join(session_dir, "client_timeline.json"), data["timeline"])
        return True, None
    except lcu.LcuError as e:
        return False, str(e)
    except Exception as e:                      # une réponse d'une forme inattendue ne doit pas gêner la capture
        return False, "réponse inattendue du client (%s)" % type(e).__name__


def new_session_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


class Recorder:
    def __init__(self, config: dict, mode: str = "auto", replay_path: str | None = None,
                 until: float | None = None, api: gameapi.GameApi | None = None, capturer_factory=None,
                 manual_start: float = 0.0, manual_end: float | None = None, simulated: bool = False,
                 preset_meta: dict | None = None, process: bool = True, client_fetch=None, on_done=None,
                 notify=None, chain: bool = False, calm=None):
        self.config = dict(config)
        # Lecture de la chronologie dans le client LoL : seulement si elle a été activée dans l'appli.
        if client_fetch is None and self.config.get("client_data"):
            client_fetch = lambda game_id, length: lcu.fetch(self.config, game_id, length)   # noqa: E731
        self.client_fetch = client_fetch
        self.mode = mode if mode in ("auto", "manual") else "auto"
        self.replay_path = replay_path
        self.until = float(until) if until else None
        self.api = api or gameapi.GameApi(self.config.get("api_url") or settings.DEFAULTS["api_url"])
        self.capturer_factory = capturer_factory or screen.open_capturer
        self.manual_start = float(manual_start or 0.0)
        self.manual_end = float(manual_end) if manual_end else None
        self.simulated = simulated
        self.preset_meta = preset_meta
        self.process_after = process
        self.on_done = on_done                  # appelé avec l'identifiant de la capture quand son débrief est prêt
        self.notify = notify or (lambda *a, **k: lol.notify(*a, **k))
        self.chain = chain                      # capture lancée toute seule par le mode « J'enchaîne »
        self.calm = calm                        # dit si un autre replay est filmé pendant qu'on lit celui-ci

        self.session_id = new_session_id()
        self.session_dir = os.path.join(settings.sessions_dir(), self.session_id)
        self.frames_dir = os.path.join(self.session_dir, "frames")
        self.state = "idle"
        self.detail = ""
        self.hint: str | None = None
        self.error: str | None = None
        self.game_time = 0.0
        self.length = 0.0
        self.frames = 0
        self.progress = 0.0
        self.speed = float(self.config.get("speed") or 8)
        self.sample_dt = float(self.config.get("sample_dt") or 1.0)
        self.meta: dict = {}
        self._log_lines: collections.deque = collections.deque(maxlen=300)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._finish = threading.Event()
        self._thread: threading.Thread | None = None
        self._capturer = None
        self._preview: bytes | None = None
        self._rows: list[dict] = []
        self._region: dict | None = None
        self._inner: tuple[float, float, float] | None = None
        self._frame_factor = 1.0
        self._reference: np.ndarray | None = None
        self._live_ok: bool | None = None
        self._live_last = -1e9
        self._live_final: dict | None = None
        self._minimap_note: dict = {"candidates": 1, "verified": False, "ambiguous": False}
        self._pick_tests = 0
        self._still: list = []                  # passages où l'image filmée n'a pas bougé alors que le replay avançait
        self._still_run: float | None = None
        self._last_crop: np.ndarray | None = None
        self._last_t: float | None = None
        self.interrupted: str | None = None     # « closed » : replay fermé ; « game » : une vraie partie a commencé
        self.too_short = False
        self.reading = False                    # « processing » : vrai quand c'est son tour d'être lue
        self._over = threading.Event()          # la capture est finie, quelle que soit son issue
        self._pace: collections.deque = collections.deque()
        self._timing: dict = {}
        self._phase_at = time.monotonic()
        self._loop_at: float | None = None      # début de la lecture des images, la longue étape de l'analyse
        self._verified_rows = 0
        self._warm: threading.Thread | None = None
        self._me: dict | None = None            # le joueur que tu es dans ce replay
        self._follow: camera.Camera | None = None
        self._alone = threading.Event()         # tu préfères filmer sans que la caméra te suive
        self._choose_until: float | None = None

    # ------------------------------------------------------------------ état
    def start(self) -> None:
        os.makedirs(self.frames_dir, exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._stop.set()

    def finish_now(self, reason: str | None = None) -> None:
        """Arrête la capture et analyse ce qui a déjà été enregistré."""
        if reason and not self.interrupted:
            self.interrupted = reason
        self._finish.set()

    def film_alone(self) -> None:
        """« Filmer sans me suivre » : on n'attend pas que tu choisisses ton champion."""
        self._alone.set()

    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def filming(self) -> bool:
        """La capture a besoin du replay et de l'écran. Ensuite, la lecture des images se passe des deux."""
        return self.alive() and self.state not in ("processing", "done", "error", "cancelled")

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict:
        with self._lock:
            return {
                "session": self.session_id, "mode": self.mode, "state": self.state,
                "label": STATE_LABELS.get(self.state, self.state), "detail": self.detail, "hint": self.hint,
                "error": self.error, "game_time": self.game_time, "length": self.length, "frames": self.frames,
                "progress": self.progress, "speed": self.speed, "until": self.until,
                "simulated": self.simulated, "has_preview": self._preview is not None,
                # « idle » avec un fil vivant : la capture vient d'être demandée, elle démarre.
                "running": self.state not in ("done", "error", "cancelled") and (self.state != "idle" or self.alive()),
                "log": list(self._log_lines)[-40:], "reading": self.reading,
                "choose_s": None if self._choose_until is None else max(0.0, round(self._choose_until - time.monotonic(), 1)),
                "chain": self.chain, "interrupted": self.interrupted, "too_short": self.too_short,
                "sample_dt": self.sample_dt, "pace": self._measured_pace(),
                "phase_s": round(time.monotonic() - self._phase_at, 1),
                "loop_s": None if self._loop_at is None else round(time.monotonic() - self._loop_at, 1),
            }

    def players_known(self) -> bool:
        return bool(self.meta.get("players"))

    def _measured_pace(self) -> float | None:
        """Secondes de jeu enregistrées par seconde réelle, mesurées sur les derniers instants."""
        if len(self._pace) < 2:
            return None
        (w0, t0), (w1, t1) = self._pace[0], self._pace[-1]
        return (t1 - t0) / (w1 - w0) if w1 - w0 >= 5.0 and t1 > t0 else None

    def _note_pace(self, t: float) -> None:
        now = time.monotonic()
        with self._lock:
            self._pace.append((now, t))
            while now - self._pace[0][0] > PACE_S:
                self._pace.popleft()

    def preview(self) -> bytes | None:
        with self._lock:
            return self._preview

    def _set(self, state: str, detail: str = "", hint: str | None = None) -> None:
        with self._lock:
            changed = state != self.state
            if changed:
                self._phase_at = time.monotonic()
            self.state, self.detail, self.hint = state, detail, hint
        if changed:
            self._log(f"→ {STATE_LABELS.get(state, state)}" + (f" ({detail})" if detail else ""))

    def _log(self, message: str) -> None:
        line = time.strftime("%H:%M:%S") + "  " + message
        with self._lock:
            self._log_lines.append(line)
        try:
            with open(os.path.join(self.session_dir, "log.txt"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def _check(self) -> None:
        if self._stop.is_set():
            raise Cancelled()
        if self.interrupted == "game" and not self._rows:
            self.too_short = True
            raise TooShort("Une partie a commencé avant que l'enregistrement ait démarré. Relance le replay plus tard.")

    def _sleep(self, seconds: float) -> None:
        if self._stop.wait(max(0.0, seconds)):
            raise Cancelled()

    def _save_meta(self, **extra) -> None:
        self.meta.update(extra)
        settings.write_json(os.path.join(self.session_dir, "meta.json"), self.meta)

    # ------------------------------------------------------------- déroulé
    def _run(self) -> None:
        try:
            self.meta = {
                "id": self.session_id, "created": time.time(), "app_version": __version__, "mode": self.mode,
                "simulated": self.simulated, "status": "recording", "speed": self.speed,
                "sample_dt": self.sample_dt, "until": self.until, "me": self.config.get("me"),
            }
            self._save_meta()
            if self.mode == "auto":
                self._wait_game()
                if not self.simulated:
                    threading.Thread(target=self._watch_games, name="recorder-games", daemon=True).start()
                self._load_replay_meta()
                self._find_me()
                self._warm_up()
                self._rewind()
                self._wait_screen()
                self._record_auto()
            else:
                self._load_replay_meta()
                self._wait_screen()
                self._record_manual()
            self._close_capturer()
            self._write_frames()
            self._save_meta(status="captured", frames=len(self._rows), captured_until=self.game_time)
            self.notify("Jungle Diff", (CLOSE_IT + (SOON if pont.present() else READING)) if self.chain
                        else "Capture terminée. Tu peux revenir dans l'appli.", "Capture terminée")
            if self.process_after:
                self._retry_client_data()
                self._process()
            self._set("done")
            if self.process_after and self.on_done:
                try:
                    self.on_done(self.session_id)
                except Exception as e:          # le débrief est fait : la suite ne doit pas le faire passer en échec
                    self._log("Envoi au site non demandé (%s)." % type(e).__name__)
        except Cancelled:
            if self.state != "processing":      # le replay ouvert maintenant est peut-être déjà celui d'après
                self._pause_replay()
            if self._rows:
                self._write_frames()
                self._save_meta(status="cancelled")
            else:
                shutil.rmtree(self.session_dir, ignore_errors=True)     # rien d'enregistré : on ne garde rien
            self._set("cancelled")
        except Exception as e:      # tout le reste : on garde la trace pour le diagnostic
            if not self.interrupted and self.state != "processing":
                self._pause_replay()
            self._log("ERREUR : " + "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1500:])
            with self._lock:
                self.error = str(e)
            try:
                self._write_frames()
                self._save_meta(status="error", error=str(e))
            except Exception:
                pass
            self._set("error", str(e))
        finally:
            self._over.set()
            self._close_capturer()

    def _close_capturer(self) -> None:
        capturer, self._capturer = self._capturer, None
        if capturer is not None:
            try:
                capturer.close()
            except Exception:
                pass

    def _pause_replay(self) -> None:
        if self.mode != "auto":
            return
        try:
            self.api.set_playback(paused=True)
        except ApiError:
            pass

    # -- pendant la capture
    def _watch_games(self) -> None:
        """Une vraie partie qui se lance pendant la capture : on s'arrête là, sans jamais filmer sa minimap."""
        known = {g["pid"] for g in lol.games()}
        while not self._over.wait(GAMES_EVERY_S):
            if self.state == "processing":
                return
            if any(g["is_game"] and not g["replay"] and g["pid"] not in known for g in lol.games()):
                self._log("Une partie vient de commencer : on s'arrête là et on garde ce qui est enregistré.")
                self.finish_now("game")
                return

    def _warm_up(self) -> None:
        """Télécharge pendant l'enregistrement ce que l'analyse ira chercher ensuite (portraits, tables d'objets).

        Seul le cache sur le disque se remplit : l'analyse refait les mêmes appels et trouve les fichiers déjà là.
        """
        if self.simulated or not self.process_after:
            return
        meta = dict(self.meta)

        def run():
            try:
                from . import pipeline
                _players, _portraits, version = pipeline._resolve_players(meta, lambda m: None)
                pipeline.game_tables(meta, version=version)
            except Exception as e:              # l'analyse refera la demande et dira ce qui ne va pas
                self._log(f"Portraits et tables non préparés à l'avance ({type(e).__name__}).")
        self._warm = threading.Thread(target=run, name="recorder-warm", daemon=True)
        self._warm.start()

    def _retry_client_data(self) -> None:
        """Juste après une partie, l'historique du client a parfois un peu de retard : un second essai à la fin."""
        if self.client_fetch is None or self.interrupted == "game" or (self.meta.get("client_data") or {}).get("ok"):
            return
        self._fetch_client_data((self.meta.get("replay") or {}).get("game_id"))

    def _replay_closed(self) -> None:
        self._log(f"Le replay ne répond plus : il a été fermé à {self.game_time:.0f} s.")
        self.interrupted = self.interrupted or "closed"

    def _keep_partial(self) -> None:
        """Le replay a été coupé : on enlève les dernières images si la minimap n'y est plus, et on garde le reste."""
        for i in range(self._verified_rows, len(self._rows)):
            img = cv2.imread(os.path.join(self.frames_dir, self._rows[i]["file"]), cv2.IMREAD_COLOR)
            if img is None or not self._visible(img):
                self._drop_after(i)
                break
        last = self._rows[-1]["game_time"] if self._rows else 0.0
        with self._lock:
            self.game_time = last
        if len(self._rows) < MIN_ROWS or last < MIN_PARTIAL_S:
            self.too_short = True
            raise TooShort("Le replay a été fermé trop tôt : il faut au moins %d minutes de jeu enregistrées pour en "
                           "tirer quelque chose. Relance-le quand tu veux." % (MIN_PARTIAL_S // 60))

    # -- 1. le replay tourne-t-il ?
    def _wait_game(self) -> None:
        self._set("waiting_game", "Lance le replay depuis le client League of Legends.")
        t0 = time.time()
        while True:
            self._check()
            probe = self.api.probe()
            if probe["replay"]:
                break
            if probe["running"] and time.time() - t0 > 6:
                self._set("waiting_game",
                          "Le jeu tourne, mais son API de replay ne répond pas.", hint="api_disabled")
            self._sleep(1.0)
        pb = self.api.playback()
        self.length = float(pb.get("length") or 0.0)
        self._log(f"Replay détecté, durée {self.length:.0f} s")
        self._save_meta(replay_length=self.length, api={"replay": True, "playback_sample": pb})

    # -- 2. quelle partie est-ce ?
    def _load_replay_meta(self) -> None:
        if self.preset_meta is not None:
            meta = dict(self.preset_meta)
            self.length = self.length or float(meta.get("game_length") or 0.0)
            self._save_meta(replay=meta, players=meta.get("players") or [], players_source="simulation",
                            game_version=meta.get("game_version"))
            self._fetch_client_data(meta.get("game_id"))
            return
        candidates: list[tuple[str, str]] = []
        game = lol.running_game()
        if game and game.get("rofl"):
            candidates.append((game["rofl"], "processus"))
        if self.replay_path:
            candidates.append((self.replay_path, "choisi"))
        for r in lol.list_replays(self.config):
            candidates.append((r["path"], "dossier"))
        chosen, why = None, ""
        best_delta = 15.0            # écart de durée toléré entre le fichier et le replay en cours, en secondes
        fallback = None
        seen: set[str] = set()
        for path, origin in candidates[:16]:
            if path in seen:
                continue
            seen.add(path)
            try:
                meta = rofl.read(path)
            except Exception as e:
                self._log(f"Replay illisible ({os.path.basename(path)}) : {e}")
                continue
            if self.length and meta.get("game_length"):
                delta = abs(meta["game_length"] - self.length)
                if delta < best_delta:
                    chosen, best_delta = meta, delta
                    why = f"durée du replay en cours à {delta:.1f} s près"
            elif not self.length and chosen is None and origin in ("processus", "choisi"):
                chosen, why = meta, origin
            if fallback is None and origin in ("processus", "choisi"):
                fallback = (meta, origin + " (durée différente du replay en cours)")
        if chosen is None and fallback is not None:
            chosen, why = fallback
        players, source = [], None
        if chosen:
            self._log(f"Fichier replay : {chosen['file']} ({why})")
            players = [p for p in chosen.get("players", []) if p.get("champion")]
            source = "fichier replay"
            self.length = self.length or float(chosen.get("game_length") or 0.0)
        else:
            self._log("Aucun fichier replay correspondant trouvé.")
        if len(players) != 10 and self.mode == "auto":
            try:
                live_players = gameapi.players_from_live(self.api.live_all())
                if len(live_players) == 10:
                    players, source = live_players, "jeu en direct"
            except ApiError:
                pass
        if len(players) != 10:
            self._log("Liste des champions inconnue : ils seront reconnus sur la minimap.")
            players, source = [], None
        self._save_meta(replay={k: v for k, v in (chosen or {}).items() if k != "players"},
                        players=players, players_source=source,
                        game_version=(chosen or {}).get("game_version"))
        self._fetch_client_data((chosen or {}).get("game_id"))

    def _find_me(self) -> None:
        """Lequel des dix es-tu ? Ton nom est retenu s'il ne l'était pas ; le journal, lui, ne dit que ton champion."""
        try:
            self._me, source = camera.who(self.meta.get("players") or [], self.config)
        except Exception as e:                  # savoir qui tu es est utile, jamais indispensable
            self._log("Joueur non reconnu (%s)." % type(e).__name__)
            return
        if not self._me:
            self._log("Je ne sais pas quel joueur tu es : la caméra reste libre.")
            return
        self._log("Ton champion : %s (d'après : %s)" % (self._me.get("champion"), source))
        if not self.config.get("me"):
            name = camera._full(self._me)
            self._save_meta(me=name)
            if not self.simulated:
                settings.save_config({"me": name})

    def _fetch_client_data(self, game_id) -> None:
        """Chronologie de la partie lue dans le client (or minute par minute, achats, éliminations)."""
        if self.client_fetch is None:
            return
        ok, error = save_client_data(self.session_dir, self.client_fetch, game_id, self.length or None)
        if ok:
            self._log("Chronologie de la partie lue dans le client League of Legends.")
        else:
            self._log(f"Chronologie du client non disponible : {error}.")
        self._save_meta(client_data={"ok": ok, "error": error})

    # -- 3. retour au début (toutes les tourelles sont debout : la minimap est facile à repérer)
    def _rewind(self) -> None:
        self._set("preparing", "Retour au début du replay.")
        self._restore_interface()
        self.api.set_playback(paused=True)
        self.api.set_playback(time=0.0)
        self._wait_seek()

    def _ask_choice(self) -> bool:
        """Le replay part du début, à vitesse normale : tu choisis ton champion dans sa liste, et la caméra le suivra. Il ne se
        passe rien dans les premières secondes d'une partie. Vrai s'il faut attendre ta réponse ; on filme en attendant, et
        on ne fait plus aucun saut dans le temps ensuite : il effacerait ton choix."""
        if not self._me or not self.config.get("follow_me") or self._alone.is_set():
            return False
        self._follow = self._follow or camera.Camera(self.api, self._me, self._log)
        self._follow.chosen = False
        self._choose_until = time.monotonic() + CHOOSE_S
        self._set("choosing", "Dans le replay, en bas à gauche, ouvre la liste de la caméra et choisis ton champion.")
        self.notify("Jungle Diff", "Choisis ton champion dans la liste, en bas à gauche du replay. Je passe ensuite en accéléré.",
                    "Choisis ton champion dans le replay.")
        return True

    def _choice_over(self, speed: float) -> bool:
        """As-tu choisi, ou n'attend-on plus ? Si oui, le replay passe à cette vitesse."""
        try:
            picked = self._follow.picked()
            if not picked and not self._alone.is_set() and time.monotonic() < self._choose_until:
                return False
            self.api.set_playback(speed=float(speed), paused=False)
        except ApiError:
            return False                        # la boucle de capture s'occupe d'un jeu qui ne répond plus
        self._log("Champion choisi dans le replay : la caméra le suit." if picked
                  else "Champion non choisi dans le replay : je filme sans le suivre.")
        self._choose_until = None
        with self._lock:
            self._pace.clear()                  # la vitesse mesurée jusqu'ici n'est pas celle de la suite
        self._set("recording")
        return True

    def _restore_interface(self) -> None:
        """Réaffiche l'interface et la minimap du replay si elles sont masquées dans le jeu."""
        try:
            render = self.api.render()
            changes = {k: True for k in ("interfaceAll", "interfaceMinimap") if render.get(k) is False}
            if changes:
                self.api.set_render(**changes)
                self._log(f"Affichage rétabli : {', '.join(changes)}")
        except ApiError as e:
            self._log(f"Réglages d'affichage non lus ({e})")

    def _wait_seek(self, timeout: float = 25.0) -> None:
        t0 = time.time()
        while time.time() - t0 < timeout:
            self._check()
            try:
                if not self.api.playback().get("seeking"):
                    return
            except ApiError:
                pass
            self._sleep(0.2)

    # -- 4. où est la minimap ?
    def _wait_screen(self) -> None:
        self._set("waiting_screen", "Affiche le jeu : sa minimap doit être visible à l'écran.")
        self._capturer = self.capturer_factory()
        self._log(f"Capture d'écran : {getattr(self._capturer, 'name', '?')}")
        permission = screen.permission_state()
        if permission is False:
            screen.request_permission()
        previous: list = []
        rejected: list = []          # images du jeu vues à l'écran qui ne sont pas la minimap du replay
        rejected_at = 0.0
        t0 = time.time()
        guessed = False
        refused = 0
        while True:
            self._check()
            if self.mode == "auto":
                refused = refused + 1 if self._refused() else 0
                if refused >= 4:
                    self.interrupted = self.interrupted or "closed"
                    self.too_short = True
                    raise TooShort("Replay fermé avant le début de l'enregistrement. Relance-le quand tu veux.")
            # On regarde tous les écrans : le jeu peut être sur n'importe lequel, au premier plan ou non.
            found = []
            for mon in self._capturer.monitors():
                img = self._capturer.grab(mon)
                loc = locate.find_minimap(img)
                if loc:
                    found.append((mon, img, loc))
            if found:
                steady = [c for c in found if any(self._same_place(c, old) for old in previous)]
                previous = found
                if not steady:
                    self._sleep(0.3)
                    continue
                new = [c for c in found if not any(self._same_place(c, r) for r in rejected)]
                if rejected and not new and time.time() - rejected_at < PICK_RETRY_S:
                    self._sleep(0.5)             # toujours la même image : on attend la minimap du replay
                    continue
                pick = self._pick_live(found, steady[0])
                if pick is not None:
                    self._lock_minimap(*pick)
                    return
                rejected, rejected_at = found, time.time()
                self._set("waiting_screen", "Je vois une image du jeu, mais ce n'est pas la minimap du replay.",
                          hint="minimap_other")
                continue
            previous = []
            waited = time.time() - t0
            if waited > 12:
                hint = "screen_permission" if permission is False else "minimap_not_found"
                self._set("waiting_screen",
                          "La minimap n'est pas visible à l'écran pour l'instant.", hint=hint)
            if waited > 45 and not guessed:
                # Dernier recours : l'emplacement habituel, si ce qu'on y voit ressemble à une minimap.
                guessed = True
                for mon in self._capturer.monitors():
                    img = self._capturer.grab(mon)
                    loc = locate.default_guess(img.shape[1], img.shape[0])
                    crop = img[int(loc.y):int(loc.y + loc.size), int(loc.x):int(loc.x + loc.size)]
                    if locate.looks_like_minimap(crop) > 0.02:
                        self._log("Minimap non repérée : on prend son emplacement habituel.")
                        self._lock_minimap(mon, img, loc)
                        return
            self._sleep(0.8)

    def _refused(self) -> bool:
        """Plus personne n'écoute du côté du jeu : le replay est fermé (ou en train de l'être)."""
        try:
            self.api.playback()
        except ApiError as e:
            return e.refused
        return False

    @staticmethod
    def _same_place(a: tuple, b: tuple) -> bool:
        (mon_a, _img_a, la), (mon_b, _img_b, lb) = a, b
        return mon_a == mon_b and abs(la.x - lb.x) < 0.02 * la.size and abs(la.y - lb.y) < 0.02 * la.size \
            and abs(la.size - lb.size) < 0.02 * la.size

    def _structures_at(self, cand: tuple) -> int:
        """Nombre de bâtiments de minimap visibles, maintenant, à cet endroit de l'écran."""
        mon, img, loc = cand
        scale = img.shape[1] / float(mon["width"])
        crop = self._capturer.grab({"left": mon["left"] + loc.x / scale, "top": mon["top"] + loc.y / scale,
                                    "width": loc.size / scale, "height": loc.size / scale})
        return locate.count_structures(crop) if crop.size else 0

    def _pick_live(self, cands: list, fallback: tuple) -> tuple | None:
        """Parmi les minimaps vues à l'écran, laquelle est celle du replay ?

        Une vidéo, un stream, une capture ou une page de débrief ouverte sur un autre écran ressemblent à
        une minimap. Celle du replay est la seule qui disparaît quand on demande au jeu de masquer la sienne,
        puis qui revient quand on lui demande de la réafficher : on le vérifie avant d'enregistrer.

        Renvoie la minimap à enregistrer, ou None s'il faut continuer à chercher (rien de ce qui est à
        l'écran n'est la minimap du replay). Sans réponse nette du jeu, on garde `fallback` (la première
        repérée, comme le faisait la version précédente) et le débrief le signale si un doute subsiste.
        """
        seen = len(cands)
        self._minimap_note = {"candidates": seen, "verified": False, "ambiguous": seen > 1}
        if seen > 1:
            self._log(f"{seen} minimaps visibles à l'écran.")
        if self.mode != "auto":
            if seen > 1:
                self._log("Mode manuel : impossible de vérifier laquelle est celle du replay, on garde la première.")
            return fallback
        if self._pick_tests >= PICK_TESTS:
            self._log("Vérification déjà tentée sans résultat : on garde la première minimap vue.")
            self._minimap_note["ambiguous"] = True
            return fallback
        self._pick_tests += 1
        if seen > 1:
            self._set("waiting_screen", "Plusieurs minimaps à l'écran : je vérifie laquelle est celle du replay.")
        base = [self._structures_at(c) for c in cands]

        def gone(i: int) -> bool:           # il ne reste presque plus de bâtiments à cet endroit
            return self._structures_at(cands[i]) < max(MIN_STRUCTURES, 0.4 * base[i])

        chosen = None
        accepted = False                    # le jeu dit-il avoir masqué sa minimap ?
        try:
            answer = self.api.set_render(interfaceMinimap=False)
            accepted = isinstance(answer, dict) and answer.get("interfaceMinimap") is False
            last = None
            deadline = time.time() + PICK_HIDE_S
            while time.time() < deadline:
                self._sleep(0.25)
                hidden = [i for i in range(seen) if gone(i)]
                only = hidden[0] if len(hidden) == 1 else None
                if only is not None and only == last:        # deux fois de suite la même, et elle seule
                    chosen = only
                    break
                last = only
        except ApiError as e:
            self._log(f"Vérification de la minimap impossible ({e}).")
        finally:
            try:
                self.api.set_render(interfaceMinimap=True)
            except ApiError as e:
                self._log(f"Minimap du jeu non réaffichée ({e}).")
        if chosen is not None:
            back = False
            deadline = time.time() + PICK_SHOW_S
            while time.time() < deadline and not back:
                self._sleep(0.25)
                back = not gone(chosen)                        # elle doit revenir à l'écran
            if not back:
                self._log("La minimap masquée n'est pas revenue à l'écran : vérification non concluante.")
                chosen = None
        if chosen is not None:
            self._minimap_note = {"candidates": seen, "verified": True, "ambiguous": False}
            self._log("Minimap du replay vérifiée : elle disparaît et revient quand le jeu masque puis réaffiche "
                      "la sienne.")
            if not self.simulated and not self.config.get("minimap_toggle_ok"):
                settings.save_config({"minimap_toggle_ok": True})   # constaté sur ce Mac : le jeu obéit
                self.config["minimap_toggle_ok"] = True
            # Image fraîche de cet écran (minimap revenue), pour un cadrage et une capture de contrôle à jour.
            mon = cands[chosen][0]
            img = self._capturer.grab(mon)
            loc = locate.find_minimap(img)
            if loc is not None and self._same_place((mon, img, loc), cands[chosen]):
                return mon, img, loc
            return cands[chosen]
        # Aucune ne réagit seule. Si le jeu dit avoir masqué sa minimap, et qu'on l'a déjà vu obéir sur ce
        # Mac, ce qui est à l'écran n'est pas la minimap du replay : on continue à chercher.
        sure = accepted and bool(self.config.get("minimap_toggle_ok"))
        if sure and self._pick_tests < PICK_TESTS:
            self._log("Le jeu a masqué sa minimap et rien n'a changé à l'écran : ce que je vois n'est pas la "
                      "minimap du replay (vidéo, capture ou autre page ?). J'attends qu'elle apparaisse.")
            return None
        visible = [c for i, c in enumerate(cands) if not gone(i)]
        pick = fallback if any(c is fallback for c in visible) else (visible[0] if visible else None)
        if pick is not None:
            self._minimap_note["ambiguous"] = seen > 1 or sure
            self._log("Vérification non concluante (%s) : on garde la première minimap vue%s."
                      % ("le jeu n'a pas masqué sa minimap" if not accepted else "rien n'a changé à l'écran",
                         ", sans certitude que ce soit celle du replay" if self._minimap_note["ambiguous"] else ""))
        return pick

    def _lock_minimap(self, mon: dict, img: np.ndarray, loc) -> None:
        scale = img.shape[1] / float(mon["width"])
        bx, by, size = mon["left"] + loc.x / scale, mon["top"] + loc.y / scale, loc.size / scale
        margin = MARGIN * size
        left = max(mon["left"], int(np.floor(bx - margin)))
        top = max(mon["top"], int(np.floor(by - margin)))
        right = min(mon["left"] + mon["width"], int(np.ceil(bx + size + margin)))
        bottom = min(mon["top"] + mon["height"], int(np.ceil(by + size + margin)))
        self._region = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        grabbed_w = self._region["width"] * scale
        self._frame_factor = min(1.0, MAX_FRAME_W / grabbed_w)
        k = scale * self._frame_factor
        self._inner = ((bx - left) * k, (by - top) * k, size * k)
        self._log(f"Minimap repérée ({loc.method}, {loc.matched} bâtiments alignés) : "
                  f"{size:.0f} points de côté, écran x{scale:.1f}")
        shot = img
        if shot.shape[1] > 1600:
            f = 1600.0 / shot.shape[1]
            shot = cv2.resize(shot, (1600, int(round(shot.shape[0] * f))), interpolation=cv2.INTER_AREA)
        else:
            f = 1.0
            shot = shot.copy()
        cv2.rectangle(shot, (int(loc.x * f), int(loc.y * f)),
                      (int((loc.x + loc.size) * f), int((loc.y + loc.size) * f)), (0, 255, 255), 2)
        cv2.imwrite(os.path.join(self.session_dir, "screenshot.jpg"), shot, [cv2.IMWRITE_JPEG_QUALITY, 80])
        self._save_meta(minimap=dict({"monitor": mon, "scale": scale, "box_points": [bx, by, size],
                                      "region": self._region, "inner": list(self._inner),
                                      "method": loc.method, "matched": loc.matched}, **self._minimap_note),
                        capturer=getattr(self._capturer, "name", "?"),
                        screen_permission=screen.permission_state())

    def _grab(self) -> np.ndarray:
        img = self._capturer.grab(self._region)
        if self._frame_factor < 0.999:
            img = cv2.resize(img, None, fx=self._frame_factor, fy=self._frame_factor, interpolation=cv2.INTER_AREA)
        return img

    def _crop(self, frame: np.ndarray) -> np.ndarray:
        x, y, s = self._inner
        x0, y0 = max(0, int(round(x))), max(0, int(round(y)))
        return frame[y0:y0 + int(round(s)), x0:x0 + int(round(s))]

    @staticmethod
    def _signature(crop: np.ndarray) -> np.ndarray | None:
        g = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (48, 48), interpolation=cv2.INTER_AREA)
        g = g.astype(np.float32)
        g -= float(g.mean())
        norm = float(np.linalg.norm(g))
        return g / norm if norm > 1e-3 else None

    def _visible(self, frame: np.ndarray) -> bool:
        """La minimap est-elle bien à l'écran ? On reconnaît ses bâtiments ; en fin de partie, quand il en
        reste peu, on compare aussi l'image au fond de carte vu au début de la capture."""
        crop = self._crop(frame)
        if crop.size == 0:
            return False
        if locate.count_structures(crop) >= MIN_STRUCTURES:
            if self._reference is None:
                self._reference = self._signature(crop)
            return True
        if self._reference is None:
            return False
        sig = self._signature(crop)
        return sig is not None and float((sig * self._reference).sum()) >= REFERENCE_MATCH

    def _store(self, frame: np.ndarray, game_time: float | None, wall: float, **extra) -> None:
        index = len(self._rows) + 1
        name = f"{index:06d}.jpg"
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not ok:
            return
        data = buf.tobytes()
        with open(os.path.join(self.frames_dir, name), "wb") as f:
            f.write(data)
        row = {"file": name, "game_time": game_time, "wall": wall}
        row.update(extra)
        self._rows.append(row)
        with self._lock:
            self.frames = len(self._rows)
            self._preview = data

    def _drop_after(self, count: int) -> None:
        for row in self._rows[count:]:
            try:
                os.remove(os.path.join(self.frames_dir, row["file"]))
            except OSError:
                pass
        del self._rows[count:]
        with self._lock:
            self.frames = len(self._rows)

    def _write_frames(self) -> None:
        path = os.path.join(self.session_dir, "frames.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "game_time", "wall"])
            for row in self._rows:
                gt = "" if row.get("game_time") is None else f"{row['game_time']:.3f}"
                w.writerow([row["file"], gt, f"{row['wall']:.3f}"])
        if self._live_final is not None:
            settings.write_json(os.path.join(self.session_dir, "live_final.json"), self._live_final)

    # -- 5a. capture pilotée par l'API de replay
    def _poll_live(self, t: float, force: bool = False) -> None:
        if self._live_ok is False or (not force and t - self._live_last < 5.0):
            return
        self._live_last = t
        try:
            live = self.api.live_all()
        except ApiError as e:
            if self._live_ok is None:
                self._live_ok = False
                self._log(f"Données de jeu en direct indisponibles en replay ({e}) : on s'en passe.")
            return
        if not isinstance(live, dict) or not isinstance(live.get("allPlayers"), list):
            self._live_ok = False
            return
        if self._live_ok is None:
            self._live_ok = True
            self._log("Données de jeu en direct disponibles (éliminations, niveaux, sbires, objets).")
        with open(os.path.join(self.session_dir, "live.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(live_sample(t, live), ensure_ascii=False) + "\n")
        self._live_final = live

    def _record_auto(self) -> None:
        end_time = min(self.length, self.until) if (self.until and self.length) else (self.until or self.length)
        full = speed = self.speed               # `speed` : celle du moment ; `full` : celle qu'on retrouve après ton choix
        choosing = self._ask_choice()
        if choosing:
            speed = 1.0
        else:
            self._set("recording")
        follow = self._follow
        self.api.set_playback(speed=float(speed), paused=False)
        last_saved = -1e9
        verified_time = 0.0
        bad_checks = 0
        api_errors = refused = 0
        paused_since: float | None = None
        recent: collections.deque = collections.deque(maxlen=12)
        slow_noted = False
        started = time.monotonic()
        moved_t, moved_wall = -1.0, time.monotonic()
        while True:
            self._check()
            if self.interrupted:
                break
            if self._finish.is_set():
                self._log("Arrêt demandé : on analyse ce qui est enregistré.")
                break
            tick = time.monotonic()
            try:
                pb1 = self.api.playback()
                frame = self._grab()
                pb2 = self.api.playback()
                api_errors = refused = 0
            except ApiError as e:
                api_errors += 1
                refused = refused + 1 if e.refused else 0
                if refused >= REFUSED_MAX or api_errors > ERRORS_MAX:
                    self._replay_closed()
                    break
                self._sleep(0.3)
                continue
            lengths = [float(pb.get("length") or self.length) for pb in (pb1, pb2)]
            if self.length and any(abs(v - self.length) > OTHER_REPLAY_S for v in lengths):
                self._log("Un autre replay a été ouvert à la place de celui-ci.")
                self._replay_closed()
                break
            if pb1.get("seeking") or pb2.get("seeking"):
                self._sleep(0.1)
                continue
            t = (float(pb1.get("time") or 0.0) + float(pb2.get("time") or 0.0)) / 2.0
            with self._lock:
                self.game_time = t
                self.progress = min(1.0, t / end_time) if end_time else 0.0
            if t > moved_t + 0.05:
                moved_t, moved_wall = t, time.monotonic()
            elif time.monotonic() - moved_wall > 12:
                if not end_time or t >= end_time - 30:
                    self._log(f"Le replay n'avance plus à {t:.0f} s : on considère qu'il est terminé.")
                    break
                if time.monotonic() - moved_wall > 60:
                    raise RuntimeError("Le replay n'avance plus (il est peut-être resté en pause).")
            if abs(t - last_saved) >= 0.3 * self.sample_dt:
                self._store(frame, t, time.time())
                self._note_pace(t)
                self._watch_still(frame, t)
                recent.append(t - last_saved if last_saved > -1e8 else self.sample_dt)
                last_saved = t
                if len(self._rows) % 8 == 0:
                    if self._visible(frame):
                        bad_checks = 0
                        self._verified_rows, verified_time = len(self._rows), t
                    else:
                        bad_checks += 1
                    if bad_checks >= 2:
                        self._wait_visible(self._verified_rows, verified_time, speed)
                        if follow and (choosing or follow.chosen) and not (self._finish.is_set() or self.interrupted):
                            choosing = self._ask_choice()       # ce retour en arrière a effacé ton choix
                            speed = 1.0 if choosing else full
                            self.api.set_playback(speed=float(speed), paused=False)
                            recent.clear()
                        bad_checks, last_saved = 0, verified_time
                        moved_t, moved_wall = -1.0, time.monotonic()
                        continue
                self._poll_live(t)
            if choosing:
                if self._choice_over(full):
                    choosing, speed = False, full
                    recent.clear()
            elif follow:
                follow.tick(t)
            if end_time and t >= end_time - 0.4:
                break
            if pb2.get("paused"):
                paused_since = paused_since or time.monotonic()
                if time.monotonic() - paused_since > 2.5:
                    self._log("Replay en pause : on relance la lecture.")
                    try:
                        self.api.set_playback(paused=False, speed=float(speed))
                    except ApiError:
                        pass
                    paused_since = None
            else:
                paused_since = None
            # Si la capture ne suit pas, on ralentit le replay plutôt que de sauter des secondes.
            if len(recent) == recent.maxlen and speed > 2 and float(np.median(recent)) > 1.8 * self.sample_dt:
                full = speed = max(2.0, speed / 2.0)
                recent.clear()
                if not slow_noted:
                    self._log("La capture ne suit pas la vitesse du replay : on ralentit.")
                    slow_noted = True
                try:
                    self.api.set_playback(speed=float(speed))
                except ApiError:
                    pass
                with self._lock:
                    self.speed = speed
            wait = self.sample_dt / speed - (time.monotonic() - tick)
            if wait > 0:
                self._sleep(wait)
        self._timing["record_s"] = round(time.monotonic() - started, 1)
        if self.interrupted:            # le jeu ne lit plus ce replay : on ne lui demande plus rien
            self._keep_partial()
        else:
            self._pause_replay()
            self._poll_live(self.game_time, force=True)
            if self.config.get("replay_back"):
                self._back_to_start()
        self._close_still(self._last_t)
        if self._still:
            self._log("Image figée alors que le replay avançait : "
                      + ", ".join(f"{a:.0f}-{b:.0f} s" for a, b in self._still[:8]))
        self._save_meta(camera=follow.told() if follow else None)
        self._save_meta(live_data=bool(self._live_ok), still_spans=self._still, interrupted=self.interrupted)

    def _back_to_start(self) -> None:
        """Filmé : tu le retrouves au début, à vitesse normale et en pause, pour le regarder."""
        try:
            self.api.set_playback(time=0.0, speed=1.0, paused=True)
        except ApiError:
            pass

    def _watch_still(self, frame: np.ndarray, t: float) -> None:
        """Repère les passages où l'image filmée reste identique alors que le replay avance : une fenêtre
        figée en arrière-plan, ou une image fixe prise pour le replay. Sur une vraie minimap, passé le début
        de partie, il y a toujours quelque chose qui bouge d'une seconde à l'autre."""
        crop = self._crop(frame)
        prev, prev_t = self._last_crop, self._last_t
        self._last_crop, self._last_t = crop, t
        same = (prev is not None and prev_t is not None and t > prev_t and prev_t >= STILL_FROM_S
                and prev.shape == crop.shape and int(cv2.absdiff(prev, crop).max()) <= 2)
        if same:
            if self._still_run is None:
                self._still_run = prev_t
        else:
            self._close_still(prev_t)

    def _close_still(self, until: float | None) -> None:
        if self._still_run is not None and until is not None and until - self._still_run >= STILL_MIN_S:
            self._still.append([round(self._still_run, 1), round(until, 1)])
        self._still_run = None

    def _wait_visible(self, verified_rows: int, verified_time: float, speed: float) -> None:
        """Le jeu n'est plus à l'écran : pause, puis reprise au dernier instant vérifié."""
        self._pause_replay()
        self._drop_after(verified_rows)
        # ces images sont jetées et seront refaites : on oublie ce qu'on y avait vu d'immobile
        self._still = [span for span in self._still if span[1] <= verified_time]
        self._still_run, self._last_crop, self._last_t = None, None, None
        with self._lock:
            self._pace.clear()
        self._restore_interface()
        self._set("paused_hidden", "La minimap du jeu n'est plus visible : remets le jeu à l'écran, au même "
                                   "endroit, pour continuer.")
        self.notify("Jungle Diff", "Capture en pause : la minimap de League of Legends n'est plus visible.")
        good = refused = errors = 0
        while good < 2:
            self._check()
            if self._finish.is_set():
                return
            try:
                self.api.playback()
                refused = errors = 0
            except ApiError as e:               # la minimap a disparu parce que le replay a été fermé
                errors += 1
                refused = refused + 1 if e.refused else 0
                if refused >= REFUSED_MAX or errors > ERRORS_MAX:
                    self._replay_closed()
                    return
                self._sleep(0.3)
                continue
            good = good + 1 if self._visible(self._grab()) else 0
            self._sleep(0.5)
        self.api.set_playback(time=max(0.0, verified_time - 0.5))
        self._wait_seek()
        self.api.set_playback(paused=False, speed=float(speed))
        self._set("recording")

    # -- 5b. capture à cadence fixe, sans API
    def _record_manual(self) -> None:
        self._set("recording", "Lance la lecture du replay (barre d'espace). Clique sur « Terminer » à la fin.")
        prev_sig = None
        prev_visible = False
        active_seen = 0.0
        idle_since: float | None = None
        while True:
            self._check()
            if self._finish.is_set():
                break
            tick = time.monotonic()
            frame = self._grab()
            crop = self._crop(frame)
            sig = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (64, 64),
                             interpolation=cv2.INTER_AREA).astype(np.float32)
            diff = float(np.mean(np.abs(sig - prev_sig))) if prev_sig is not None else 0.0
            prev_sig = sig
            visible = self._visible(frame)
            pair = visible and prev_visible      # la minimap était à l'écran sur cette image et la précédente
            prev_visible = visible
            active = pair and diff > 0.25
            self._store(frame, None, time.time(), diff=diff, visible=visible, pair=pair, active=active)
            if active:
                active_seen += 1.0 / MANUAL_FPS
                idle_since = None
            elif visible and active_seen > 30:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since > 15:
                    self._log("Le replay ne bouge plus : fin de la capture.")
                    break
            with self._lock:
                self.game_time = active_seen * self.speed
            wait = 1.0 / MANUAL_FPS - (time.monotonic() - tick)
            if wait > 0:
                self._sleep(wait)
        self._assign_manual_times()

    def _assign_manual_times(self) -> None:
        """Reconstitue l'heure de jeu de chaque image, sans l'API.

        La lecture se fait à vitesse constante. On repère la période où la minimap
        bouge « à pleine vitesse », on en déduit la vitesse réelle (ramenée à la
        vitesse demandée quand elle en est proche : le début est mal connu, rien ne
        bouge sur la minimap dans les premières secondes d'une partie), puis on
        date les images en remontant depuis la fin, dont l'heure est connue.
        """
        rows = self._rows
        moving = sorted(r["diff"] for r in rows if r.get("pair") and r.get("diff", 0.0) > 0.25)
        if len(moving) < 10:
            raise RuntimeError("La lecture du replay n'a pas été vue à l'écran pendant la capture.")
        # Une lecture à vitesse lente (x1 avant de passer en x8) bouge beaucoup moins d'une image à l'autre.
        threshold = max(0.25, 0.35 * moving[len(moving) // 2])
        flags = [bool(r.get("pair")) and r.get("diff", 0.0) > threshold for r in rows]
        win, need = int(2 * MANUAL_FPS), int(1.3 * MANUAL_FPS)
        starts = [i for i in range(len(rows)) if flags[i] and sum(flags[i:i + win]) >= need]
        ends = [i for i in range(len(rows)) if flags[i] and sum(flags[max(0, i - win + 1):i + 1]) >= need]
        if not starts or not ends or ends[-1] - starts[0] < 10:
            raise RuntimeError("La lecture du replay n'a pas été vue à l'écran pendant la capture.")
        i0, i1 = starts[0], ends[-1]
        w0, w1 = rows[max(0, i0 - 1)]["wall"], rows[i1]["wall"]
        t0 = self.manual_start
        t1 = self.manual_end or self.length or None
        nominal = self.speed
        from_end, approx, note = True, False, ""
        estimate = (t1 - t0) / max(1e-6, w1 - w0) if t1 else nominal
        if not t1:
            speed, from_end, approx = nominal, False, True
            note = " ; approximative, la durée du replay n'est pas connue"
        elif nominal <= estimate <= 1.25 * nominal:
            speed = nominal
        elif estimate > 1.25 * nominal and not self.manual_end:
            # Beaucoup trop court pour un replay entier : la capture a été arrêtée avant la fin.
            speed, from_end, approx = nominal, False, True
            note = " ; capture arrêtée avant la fin du replay, heures comptées depuis le début"
        else:
            standard = [c for c in (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0) if c <= estimate <= c * 1.08]
            speed = standard[-1] if standard else estimate
        if not from_end:
            t1 = t0 + (w1 - w0) * speed
        kept = 0
        for r in rows:
            t = t1 - (w1 - r["wall"]) * speed
            if not r.get("visible") or r["wall"] > w1 + 1e-6 or t < t0 - 1e-6:
                r["game_time"] = None
            else:
                r["game_time"] = t
                kept += 1
        if from_end or not self.length:
            self.length = self.length or t1
        with self._lock:
            self.game_time = t1
        self._log(f"Heure de jeu reconstituée jusqu'à {t1:.0f} s : vitesse x{speed:.2f} "
                  f"(durée de lecture observée : x{estimate:.2f}), {kept} images gardées{note}")
        self._save_meta(manual={"start": t0, "end": t1, "speed": speed, "estimate": estimate,
                                "approximate": approx, "from_end": from_end}, replay_length=self.length)

    # -- 6. analyse
    def _process(self) -> None:
        self._set("processing")
        while not READING_TURN.acquire(timeout=0.2):
            self._check()
        try:
            with self._lock:                    # le temps d'attente ne compte pas comme du temps de lecture
                self._phase_at, self.reading = time.monotonic(), True
            self._read()
        finally:
            READING_TURN.release()

    def _read(self) -> None:
        from . import pipeline
        while self._warm is not None and self._warm.is_alive():     # jamais deux écritures du même fichier à la fois
            self._check()
            self._warm.join(0.2)

        def progress(fraction: float, label: str) -> None:
            with self._lock:
                self.progress = fraction
                self.detail = label
                if self._loop_at is None and fraction >= 0.12:
                    self._loop_at = time.monotonic()
            if self._stop.is_set():
                raise Cancelled()

        slowed = []

        def calm() -> bool:
            if self.calm is None or not self.calm():
                return False
            slowed.append(True) if not slowed else None
            return True

        began = time.monotonic()
        pipeline.process(self.session_dir, progress=progress, log=self._log, calm=calm)
        self._timing.update(analysis_s=round(time.monotonic() - began, 1), images=len(self._rows),
                            setup_s=round((self._loop_at or began) - began, 1))
        path = os.path.join(self.session_dir, "meta.json")
        meta = settings.read_json(path)
        if isinstance(meta, dict):                  # sert à estimer la durée des prochains résumés sur ce Mac
            settings.write_json(path, dict(meta, timing=dict(self._timing, slowed=True) if slowed else self._timing))
