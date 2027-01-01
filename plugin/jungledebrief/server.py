"""Serveur web local de l'appli. Il n'écoute que sur cette machine (127.0.0.1)."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import shutil
import sys
import threading
import traceback
import time
import unicodedata
import urllib.error
import urllib.request
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, unquote, urlparse

from . import (__version__, ddragon, fenetre, gameapi, guide, lcu, lol, pipeline, pont, recorder, releve, retention, rofl, screen, session,
               settings, sync, systeme)
from .ecoute import LocalServer

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
NAME_RE = re.compile(r"^[A-Za-z0-9]{1,40}$")
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml"}
#: la page n'utilise que ses propres fichiers : ni ressource externe, ni script ou style écrit dans le HTML
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; object-src 'none'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
IMAGES_GONE = ("Les images de cette capture ont été effacées : pour refaire la reconnaissance, relance le replay et "
               "capture-le à nouveau.")

#: champs qui portent un pseudo dans les fichiers d'une capture (comparés en minuscules)
NAME_KEYS = {"name", "me", "riotid", "riotidgamename", "summonername", "gamename", "killername", "victimname",
             "assisters", "recipient", "acer", "riot_id", "player", "pseudo"}
#: la fin d'un pseudo (« EUW » dans « Nom#EUW »), rangée à part par le client
TAG_KEYS = {"tagline", "riotidtagline"}
#: mots qu'on ne remplace jamais dans un texte libre, même si un joueur s'appelle ainsi
RESERVED = {"blue", "red", "top", "mid", "bot", "jungle", "middle", "bottom", "utility", "support", "true", "false",
            "none", "null", "tower", "dragon", "baron", "herald", "minimap", "events", "client", "live", "replay"}
#: ce que le jeu nomme lui-même dans ses événements (« Turret_T1_L_03_A ») : personne ne s'appelle ainsi
GAME_UNIT_RE = re.compile(r"^(?:turret|minion|sru|barracks|inhib|nexus|hq|obelisk)_", re.I)


def _nfc(name) -> str:
    """Un pseudo écrit toujours de la même façon : « é » peut tenir en un ou deux caractères."""
    return unicodedata.normalize("NFC", str(name)).strip()


def _short(name: str) -> str:
    return name.split("#")[0].strip().casefold()


class NameScrubber:
    """Remplace les pseudos des joueurs par « Joueur 1 », « Joueur 2 »… dans le fichier de diagnostic.

    Dans les champs connus pour porter un pseudo, la valeur est remplacée telle quelle. Ailleurs (journal,
    phrases), on ne remplace que les pseudos complets « Nom#TAG » et les noms d'au moins 4 caractères qui ne
    sont ni un nom de champion de la partie ni un mot courant des fichiers. `others` : les pseudos trouvés ailleurs que
    dans la liste des joueurs, qui peut être vide ou incomplète. `numbers` : les numéros de la partie chez Riot, qui
    suffiraient à retrouver les dix joueurs ; ils deviennent « partie ».
    """

    def __init__(self, players: list[dict], others=(), numbers=()):
        self.exact: dict[str, str] = {}
        self.numbers = set(numbers)
        self.digits = re.compile(r"(?<!\d)(?:%s)(?!\d)" % "|".join(str(n) for n in sorted(self.numbers))) \
            if self.numbers else None
        champions = set()
        for p in players:
            champions.update(str(p.get(k) or "").casefold() for k in ("champion", "champion_name"))
        free: dict[str, str] = {}
        named = [("Joueur %d" % i, _nfc(p.get("name") or "")) for i, p in enumerate(players, 1)]
        alias_of = {_short(name): alias for alias, name in named if name}
        count = len(players)
        for name in sorted(map(_nfc, others), key=lambda n: ("#" not in n, n)):
            if GAME_UNIT_RE.match(name) or name.casefold() in champions:
                continue
            if _short(name) not in alias_of:
                count += 1
                alias_of[_short(name)] = "Joueur %d" % count
            named.append((alias_of[_short(name)], name))
        for alias, full in named:
            if not full:
                continue
            short = full.split("#")[0].strip()
            for variant in {full, short}:
                if variant:
                    self.exact[variant.casefold()] = alias
            if "#" in full:
                free[full.casefold()] = alias
            if len(short) >= 4 and short.casefold() not in champions and short.casefold() not in RESERVED:
                free[short.casefold()] = alias
        self.free = free
        names = sorted(free, key=len, reverse=True)
        self.pattern = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(re.escape(n) for n in names),
                                  re.IGNORECASE) if names else None

    def text(self, value: str) -> str:
        if self.digits:
            value = self.digits.sub("partie", value)
        if not self.pattern:
            return value
        return self.pattern.sub(lambda m: self.free[m.group(0).casefold()], unicodedata.normalize("NFC", value))

    def walk(self, obj, key: str = ""):
        if isinstance(obj, dict):
            return {self.exact.get(_nfc(k).casefold(), k) if "#" in k else k: self.walk(v, str(k).lower())
                    for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.walk(v, key) for v in obj]
        if isinstance(obj, str):
            if key in TAG_KEYS:
                return ""
            if key in NAME_KEYS and _nfc(obj).casefold() in self.exact:
                return self.exact[_nfc(obj).casefold()]
            return self.text(obj)
        return "partie" if type(obj) is int and obj in self.numbers else obj

    def json_text(self, raw: str) -> str:
        """Un fichier JSON (ou une ligne JSON) sans les pseudos ; le texte tel quel s'il n'est pas lisible."""
        try:
            return json.dumps(self.walk(json.loads(raw)), ensure_ascii=False)
        except ValueError:
            return self.text(raw)


def _json_lines(path: str) -> list:
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                with contextlib.suppress(ValueError):
                    out.append(json.loads(line))
    except OSError:
        pass
    return out


def _sim_client_fetch(game_id, length) -> dict:
    """La chronologie de la partie simulée, lue comme l'appli lirait celle du vrai client (mode démonstration)."""
    from . import sim
    game = sim.SimGame()
    server = sim.SimClientServer(game).start()
    try:
        port, password, scheme = lcu._parse_lockfile(server.lockfile())
        client = lcu.Lcu(port, password, scheme)
        game_id = game_id or lcu._find_game(client, length)
        if not game_id:
            raise lcu.LcuError("je n'ai pas retrouvé cette partie dans l'historique du client")
        return {"game_id": game_id,
                "game": lcu.sanitize(client.get("/lol-match-history/v1/games/%d" % game_id)),
                "timeline": lcu.sanitize(client.get("/lol-match-history/v1/game-timelines/%d" % game_id))}
    finally:
        server.stop()


ANNOUNCE = ("voix", "texte", "rien")


class App:
    """`full` : l'interface complète, gardée pour le développement. Sinon, la petite appli (guide.py)."""

    def __init__(self, demo: bool = False, full: bool = True):
        self.demo, self.full = demo, full
        self.recorder: recorder.Recorder | None = None
        self.earlier: list[recorder.Recorder] = []  # déjà filmées, encore en lecture pendant que la suivante se filme
        self.lock = threading.Lock()
        self._replay_cache: dict = {}
        self._replay_lock = threading.Lock()        # deux pages ouvertes ne lisent pas deux fois les mêmes fichiers
        self._probe: tuple[float, dict] = (0.0, {})
        self._sim = None
        self._jobs: dict[str, dict] = {}
        self._client: tuple[float, bool] = (0.0, False)
        self._busy: dict[str, int] = {}             # débriefs dont les fichiers sont en train d'être refaits
        self._guard = threading.Lock()              # entre l'effacement des images et le début d'une analyse
        self.window: fenetre.Window | None = None   # la vraie fenêtre, quand l'appli en a une
        self.outbox = sync.Outbox(self, demo=demo, small=not full)
        self.chain = (session.Chain if full else guide.Guide)(self, demo=demo)

    def start_background(self) -> None:
        """Ménage des images au démarrage puis une fois par heure, et reprise des envois interrompus."""
        def run():
            while True:
                try:
                    self.clean_images()
                except Exception as e:
                    print("  Ménage des images : %s" % type(e).__name__, file=sys.stderr, flush=True)
                time.sleep(retention.EVERY_S)
        threading.Thread(target=run, name="retention", daemon=True).start()
        self.outbox.resume()
        self.chain.set(not self.full or bool(self.config().get("chain")))

    @staticmethod
    def open_page(url: str) -> bool:
        """Ouvre cette page dans ton navigateur habituel."""
        try:
            return bool(webbrowser.open(url))
        except Exception:
            return False

    # ------------------------------------------------------------- état
    def config(self) -> dict:
        return settings.load_config()

    def probe(self) -> dict:
        now = time.time()
        if self.chain.in_game:                      # une vraie partie : on ne lui demande rien
            return {"replay": False, "live": False, "running": True, "detail": "partie en cours"}
        if now - self._probe[0] > 2.0:
            cfg = self.config()
            try:
                result = gameapi.GameApi(cfg.get("api_url") or settings.DEFAULTS["api_url"], timeout=0.8).probe()
            except Exception as e:
                result = {"replay": False, "live": False, "running": False, "detail": str(e)}
            self._probe = (now, result)
        return self._probe[1]

    def client_open(self) -> bool:
        """Le client League of Legends est-il ouvert ? (regardé seulement si la lecture du client est activée)"""
        now = time.time()
        if now - self._client[0] > 5.0:
            try:
                found = lcu.credentials(self.config()) is not None
            except Exception:
                found = False
            self._client = (now, found)
        return self._client[1]

    def replays(self) -> list[dict]:
        return [dict(r, **self.replay_info(r["path"], r["mtime"])) for r in lol.list_replays(self.config(), limit=12)]

    def replay_info(self, path: str, mtime: float | None = None) -> dict:
        """Durée, version et joueurs d'un fichier replay, lus une seule fois tant qu'il ne change pas."""
        try:
            key = (path, os.path.getmtime(path) if mtime is None else mtime)
        except OSError as e:
            return {"error": str(e)}
        with self._replay_lock:
            if key not in self._replay_cache:
                try:
                    meta = rofl.read(path)
                    self._replay_cache[key] = {
                        "length": meta.get("game_length"), "version": meta.get("game_version"),
                        "players": [{k: p.get(k) for k in ("name", "champion", "team", "position", "win",
                                                            "kills", "deaths", "assists")}
                                    for p in meta.get("players", [])]}
                except OSError as e:
                    return {"error": str(e)}          # pas retenu : le fichier est peut-être encore en train d'arriver
                except Exception as e:
                    self._replay_cache[key] = {"error": str(e)}
            return self._replay_cache[key]

    def state(self) -> dict:
        cfg = self.config()
        app = lol.find_app(cfg)
        rec = self.record_status() if self.recorder else None
        return {
            "version": __version__, "platform": systeme.NAME, "demo": self.demo, "analysis": pont.present(),
            "lol": {"app": app, "cfg": lol.cfg_state(cfg), "replay_dirs": lol.replay_dirs(cfg)},
            "replays": self.replays(),
            "screen_permission": screen.permission_state(),
            "api": self.probe() if not self.demo else {"replay": True, "live": False, "running": True},
            "config": {"me": cfg.get("me"), "speed": cfg.get("speed"), "client_data": bool(cfg.get("client_data")),
                       "frames_days": retention.days(cfg), "chain": bool(cfg.get("chain"))},
            "images": {"keep": retention.KEEP_LAST, "min": retention.DAYS_MIN, "max": retention.DAYS_MAX},
            "client": {"enabled": bool(cfg.get("client_data")),
                       "open": (self.client_open() if cfg.get("client_data") and not self.demo else None)},
            "recorder": rec,
            "sessions": self.sessions(),
            "chain": self.chain.status(),
            "site": self.outbox.state(),
        }

    def record_status(self) -> dict:
        """État de la capture, avec le temps qui reste avant le débrief et la page qui s'ouvrira à la fin."""
        if not self.recorder:
            return {"state": "idle", "running": False}
        st = self.recorder.status()
        eta = session.remaining(st, self.chain.model())
        return dict(st, eta=None if eta is None else round(eta), brief=self.chain.on)

    def sessions(self) -> list[dict]:
        root = settings.sessions_dir()
        out, metas = [], {}
        for name in sorted(os.listdir(root), reverse=True):
            if not ID_RE.match(name):
                continue
            d = os.path.join(root, name)
            job = self.job_state(name)          # avant la lecture des fichiers, comme dans session_payload
            meta = settings.read_json(os.path.join(d, "meta.json"))
            if not isinstance(meta, dict):
                continue
            metas[name] = meta
            out.append({
                "id": name, "created": meta.get("created"), "status": meta.get("status"),
                "simulated": bool(meta.get("simulated")), "summary": meta.get("summary") or {},
                "replay": (meta.get("replay") or {}).get("file"), "error": meta.get("error"),
                "length": meta.get("length"), "has_frames": retention.has_frames(d),
                "job": job,
            })
        sent = self.outbox.view(metas)
        for entry in out:
            entry["site"] = sent.get(entry["id"])
        return out

    def session_dir(self, sid: str) -> str | None:
        if not ID_RE.match(sid or ""):
            return None
        d = os.path.join(settings.sessions_dir(), sid)
        return d if os.path.isdir(d) else None

    def recording(self, sid: str) -> bool:
        return any(r.session_id == sid and r.alive() for r in self.recorders())

    def recorders(self) -> list[recorder.Recorder]:
        """Les captures de cette ouverture de l'appli, la plus ancienne d'abord : celles en lecture, puis la dernière."""
        last = self.recorder
        return [r for r in list(self.earlier) if r is not last] + ([last] if last else [])

    def filming(self) -> bool:
        return bool(self.recorder and self.recorder.filming())

    def busy(self, sid: str) -> bool:
        """Capture ou analyse en cours pour ce débrief : on ne touche pas à ses fichiers."""
        return self.recording(sid) or bool(self._busy.get(sid)) or bool(self._jobs.get(sid, {}).get("running"))

    @contextlib.contextmanager
    def working(self, sid: str):
        with self._guard:
            self._busy[sid] = self._busy.get(sid, 0) + 1
        try:
            yield
        finally:
            with self._guard:
                self._busy[sid] -= 1
                if not self._busy[sid]:
                    del self._busy[sid]

    # ---------------------------------------------------------- actions
    def _notify(self, *args, **kwargs) -> None:
        """Notification et voix, sauf si une vraie partie a commencé."""
        if not self.chain.muted():
            self.announce(*args, **kwargs)

    def announce(self, title: str, message: str, speak: str | None = None) -> None:
        """La notification de l'ordinateur, comme tu l'as réglée : avec la voix, sans, ou pas du tout."""
        how = self.config().get("announce")
        if how == "texte":
            lol.notify(title, message)
        elif how != "rien":
            lol.notify(title, message, *([speak] if speak else []))

    def start_recording(self, body: dict, chain: bool = False) -> dict:
        with self.lock:
            before = self.recorder
            if before and before.alive() and (self.full or before.filming()):
                return {"ok": False, "error": "Une capture est déjà en cours."}
            cfg = self.config()
            self.clean_images()
            if body.get("speed"):
                cfg["speed"] = max(1.0, min(16.0, float(body["speed"])))
            kwargs = dict(mode=body.get("mode") or "auto", replay_path=body.get("replay") or None,
                          until=float(body["until"]) if body.get("until") else None,
                          manual_start=float(body.get("manual_start") or 0.0),
                          manual_end=float(body["manual_end"]) if body.get("manual_end") else None)
            if self.demo:
                from . import sim
                if self._sim:
                    try:
                        self._sim[1].stop()
                    except Exception:
                        pass
                game = sim.SimGame()
                server = sim.SimApiServer(game, live_ok=bool(body.get("demo_live"))).start()
                server.picks_after = 4.0          # le faux jeu joue aussi la personne qui choisit son champion
                scr = sim.SimScreen(game)
                self._sim = (game, server)
                cfg["client_data"] = False        # en démonstration, on ne lit jamais le vrai client
                kwargs.update(api=gameapi.GameApi(server.base_url),
                              capturer_factory=lambda: sim.SimCapturer(scr, server.clock, server.render),
                              simulated=True, preset_meta=game.metadata(),
                              client_fetch=_sim_client_fetch if body.get("demo_client") else None)
                if kwargs["mode"] == "manual":
                    server.clock.update({"speed": cfg["speed"], "paused": False})
            new = recorder.Recorder(cfg, on_done=self.chain.finished, notify=self._notify, chain=chain,
                                    calm=self.filming, **kwargs)
            if before and not self.full:
                self.earlier.append(before)         # la petite appli l'enlève quand elle a vu sa fin
            self.recorder = new
            self.recorder.start()
            return {"ok": True, "session": self.recorder.session_id}

    def stop_recording(self, action: str) -> dict:
        rec = self.recorder
        if not rec or not rec.alive():
            return {"ok": False, "error": "Aucune capture en cours."}
        if action == "finish":
            rec.finish_now()
        else:
            rec.cancel()
        return {"ok": True}

    def test_capture(self) -> dict:
        import cv2
        from . import locate
        out: dict = {"ok": False, "permission": screen.permission_state()}
        if self.demo:
            from . import sim
            game = sim.SimGame()
            shots = [sim.SimScreen(game).frame(30.0)]
            out["method"] = "simulation"
        else:
            if out["permission"] is False:
                screen.request_permission()
            try:
                cap = screen.open_capturer()
            except Exception as e:
                out["error"] = str(e)
                return out
            try:
                shots = [cap.grab(mon) for mon in cap.monitors()]      # tous les écrans, le principal d'abord
                out["method"] = cap.name
            except Exception as e:
                out["error"] = str(e)
                return out
            finally:
                cap.close()
        # On montre l'écran où se trouve la minimap ; à défaut, l'écran principal.
        index, img, loc = 0, shots[0], None
        for i, shot in enumerate(shots):
            found = locate.find_minimap(shot)
            if found:
                index, img, loc = i, shot, found
                break
        out.update({"ok": True, "found": bool(loc), "width": int(img.shape[1]), "height": int(img.shape[0]),
                    "screens": len(shots), "screen": index + 1})
        f = min(1.0, 1100.0 / img.shape[1])
        small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else img.copy()
        if loc:
            out.update({"matched": loc.matched})
            cv2.rectangle(small, (int(loc.x * f), int(loc.y * f)),
                          (int((loc.x + loc.size) * f), int((loc.y + loc.size) * f)), (0, 255, 255), 3)
        ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            out["image"] = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()
        return out

    def reprocess(self, sid: str) -> dict:
        d = self.session_dir(sid)
        if not d:
            return {"ok": False, "error": "Débrief introuvable."}
        if self._jobs.get(sid, {}).get("running"):
            return {"ok": True}
        if not retention.has_frames(d):
            if releve.recognised(d):
                return self._start_job(sid, d, light=True)      # les trajets suffisent pour refaire l'analyse
            return {"ok": False, "error": IMAGES_GONE}
        return self._start_job(sid, d, light=False)

    def _start_job(self, sid: str, d: str, light: bool) -> dict:
        job = {"running": True, "progress": 0.0, "label": "Analyse", "error": None}
        with self._guard:
            self._jobs[sid] = job

        log = settings.session_log(d)

        def run():
            log("Analyse relancée (%s), version %s." % ("à partir des trajets" if light else "à partir des images",
                                                        __version__))
            try:
                work = pipeline.reanalyse if light else pipeline.process
                work(d, progress=lambda f, label: job.update(progress=f, label=label), log=log)
            except Exception as e:
                job["error"] = str(e)
                log("ERREUR : " + "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1800:])
            job["running"] = False
            if not job["error"]:
                self.outbox.after_analysis(sid)

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def fetch_client_data(self, sid: str) -> dict:
        """Lit la chronologie de cette partie dans le client League of Legends, puis refait l'analyse."""
        d = self.session_dir(sid)
        if not d:
            return {"ok": False, "error": "Débrief introuvable."}
        if self._jobs.get(sid, {}).get("running"):
            return {"ok": False, "error": "Une analyse est déjà en cours pour ce débrief."}
        meta = settings.read_json(os.path.join(d, "meta.json"), {}) or {}
        cfg = self.config()
        replay = meta.get("replay") or {}
        if meta.get("simulated"):
            fetch = _sim_client_fetch
        elif not cfg.get("client_data"):
            return {"ok": False, "error": "La lecture du client League of Legends n'est pas activée."}
        else:
            fetch = lambda game_id, length: lcu.fetch(cfg, game_id, length)     # noqa: E731
        game_id = replay.get("game_id") or rofl.game_id_from_name(replay.get("file") or "")
        length = replay.get("game_length") or meta.get("replay_length") or meta.get("length")
        with self.working(sid):
            ok, error = recorder.save_client_data(d, fetch, game_id, length)
            meta = settings.read_json(os.path.join(d, "meta.json"), {}) or meta
            meta["client_data"] = {"ok": ok, "error": error}
            settings.write_json(os.path.join(d, "meta.json"), meta)
        if not ok:
            return {"ok": False, "error": "Chronologie non récupérée : %s." % error}
        light = releve.recognised(d) is not None
        if not light and not retention.has_frames(d):
            return {"ok": False, "error": "Chronologie récupérée, mais cette capture n'a jamais été analysée. "
                                          + IMAGES_GONE}
        return self._start_job(sid, d, light=light)

    def delete_session(self, sid: str) -> dict:
        d = self.session_dir(sid)
        if not d:
            return {"ok": False, "error": "Débrief introuvable."}
        if self.recording(sid):
            return {"ok": False, "error": "Cette capture est en cours."}
        shutil.rmtree(d, ignore_errors=True)
        return {"ok": True}

    def update_config(self, body: dict) -> dict:
        changes: dict = {}
        if "me" in body:
            changes["me"] = str(body["me"] or "").strip()[:60]
        if "speed" in body:
            try:
                changes["speed"] = max(1.0, min(16.0, float(body["speed"])))
            except (TypeError, ValueError):
                return {"ok": False, "error": "Vitesse invalide."}
        if "frames_days" in body:
            value = body["frames_days"]
            if not isinstance(value, int) or isinstance(value, bool) \
                    or not retention.DAYS_MIN <= value <= retention.DAYS_MAX:
                return {"ok": False, "error": "Choisis un nombre de jours entre %d et %d."
                        % (retention.DAYS_MIN, retention.DAYS_MAX)}
            changes["frames_days"] = value
        if "chain" in body:
            changes["chain"] = body["chain"] is True
            if self.full:
                self.chain.set(changes["chain"])
        for key in ("follow_me", "auto_start", "replay_back"):
            if key in body:
                changes[key] = body[key] is True
        if "announce" in body:
            if body["announce"] not in ANNOUNCE:
                return {"ok": False, "error": "Choix inconnu."}
            changes["announce"] = body["announce"]
        if "client_data" in body:
            changes["client_data"] = body["client_data"] is True
            self._client = (0.0, False)
        if "game_cfg" in body:
            path = os.path.expanduser(str(body["game_cfg"] or "").strip())
            if path and (os.path.basename(path).lower() != "game.cfg" or not os.path.isfile(path)):
                return {"ok": False, "error": "Ce chemin ne mène pas à un fichier game.cfg."}
            changes["game_cfg"] = path
        for key in ("replays_dir", "lol_app"):
            if key in body:
                path = os.path.expanduser(str(body[key] or "").strip())
                if path and not os.path.isdir(path):
                    return {"ok": False, "error": "Ce dossier n'existe pas."}
                changes[key] = path
        return {"ok": True, "config": settings.save_config(changes)}

    def set_me(self, sid: str, champion: str) -> dict:
        """Retient quel joueur tu étais dans cette partie (et ton pseudo pour les suivantes)."""
        d = self.session_dir(sid)
        if not d or not NAME_RE.match(champion or ""):
            return {"ok": False, "error": "Débrief introuvable."}
        if self.busy(sid):
            return {"ok": False, "error": "Une analyse est en cours pour ce débrief : réessaie dans un instant."}
        with self.working(sid):
            out = self._set_me(d, champion)
        if out["ok"]:
            self.outbox.after_analysis(sid)
        return out

    def _set_me(self, d: str, champion: str) -> dict:
        path, base = os.path.join(d, "meta.json"), releve.recognised(d)
        meta = settings.read_json(path, {}) or {}
        player = next((p for p in (base or {}).get("players", []) if p.get("champion") == champion), None)
        if not player:
            return {"ok": False, "error": "Champion inconnu dans cette partie."}
        players = [dict(p, me=p is player) for p in base["players"]]
        meta.update(me_source="choice", me=player.get("name") or meta.get("me"), players=players)
        meta["summary"] = pipeline.summarize(d, meta, base)
        old_path = os.path.join(d, "analysis.json")
        old = settings.read_json(old_path)
        if isinstance(old, dict):                   # reste juste même si l'analyse ne peut pas être refaite
            settings.write_json(old_path, dict(old, players=players, me={
                "champion": champion, "team": player.get("team"), "source": "choice"}))
        settings.write_json(path, meta)
        if player.get("name") and not meta.get("simulated"):
            settings.save_config({"me": player["name"]})
        if isinstance(old, dict) and "story" not in old:
            return {"ok": True}                     # débrief d'une version précédente : il sera refait à la demande
        log = settings.session_log(d)
        try:
            pipeline.reanalyse(d, log=log)          # les moments clés se lisent du point de vue de ce joueur
        except Exception as e:
            log("Changement de joueur : l'analyse n'a pas pu être refaite (%s : %s)." % (type(e).__name__, e))
        return {"ok": True}

    # ---------------------------------------------------------- images filmées
    def clean_images(self, now: float | None = None) -> list[str]:
        """Efface les images trop vieilles, ou au-delà des derniers débriefs. Renvoie les captures nettoyées."""
        root = settings.sessions_dir()
        out = []
        for sid in retention.expired(root, retention.days(self.config()), now):
            if ID_RE.match(sid) and self._delete_images(sid, now) is None:
                out.append(sid)
        return out

    def _delete_images(self, sid: str, now: float | None = None) -> str | None:
        d = self.session_dir(sid)
        if not d:
            return "Débrief introuvable."
        with self._guard:                   # une analyse ne peut pas commencer pendant l'effacement
            if self.recording(sid):
                return "Cette capture est en cours."
            if self.busy(sid):
                return "Une analyse est en cours pour ce débrief : réessaie quand elle est finie."
            if not retention.delete_images(d, now):
                return "Les images n'ont pas pu être toutes effacées. Vérifie les droits du dossier de l'appli."
        settings.session_log(d)("Images filmées et capture d'écran effacées.")
        return None

    def delete_images(self, sid: str) -> dict:
        error = self._delete_images(sid)
        return {"ok": False, "error": error} if error else {"ok": True}

    def style(self, champion: str | None, role: str) -> dict:
        """Le style de jeu, calculé sur les débriefs présents sur ce Mac."""
        return pont.style(self._dirs(), champion, role, self.demo)

    def _dirs(self) -> list[str]:
        root = settings.sessions_dir()
        return [os.path.join(root, name) for name in sorted(os.listdir(root)) if ID_RE.match(name)]

    def brief(self, sid: str) -> dict | None:
        """Le résumé court d'une partie. `sid` : une capture, ou un premier jet (« r-… ») tiré du fichier replay."""
        if not ID_RE.match(sid or ""):
            return None
        d = self.chain.draft_dir(sid) if sid.startswith(session.DRAFT) else self.session_dir(sid)
        if not d:
            return None
        out = pont.brief(d, self._dirs(), self.demo)
        now = os.path.basename(d)
        if now != sid:                      # la partie de ce premier jet a été enregistrée depuis : la page y passe
            out["brief"]["full"] = now
        return out

    def job_state(self, sid: str) -> dict | None:
        """Copie de l'état du travail en cours (ou du dernier) pour ce débrief."""
        job = self._jobs.get(sid)
        return dict(job) if job else None

    def session_payload(self, sid: str) -> dict | None:
        d = self.session_dir(sid)
        if not d:
            return None
        # L'état du travail est relevé AVANT de lire les fichiers : s'il dit « terminé », l'analyse lue
        # ensuite est bien la nouvelle. Dans l'autre ordre, une analyse qui se termine entre les deux
        # lectures donnerait « terminé » avec l'ancien débrief.
        job = self.job_state(sid)
        meta = settings.read_json(os.path.join(d, "meta.json"), {})
        return {"id": sid, "meta": meta,
                "analysis": settings.read_json(os.path.join(d, "analysis.json")),
                "tracks": settings.read_json(os.path.join(d, "tracks.json")),
                "camps": pont.camps(),
                "has_frames": retention.has_frames(d),
                "images": dict(retention.info(d, meta if isinstance(meta, dict) else {}, retention.days(self.config())),
                               busy=self.busy(sid)),
                "client": {"enabled": bool(self.config().get("client_data")),
                           "have": os.path.exists(os.path.join(d, "client_timeline.json"))},
                "version": pont.version() or __version__,       # à comparer à la version qui a fait le débrief
                "job": job}

    def portrait(self, sid: str, champion: str) -> bytes | None:
        draft = ID_RE.match(sid or "") and sid.startswith(session.DRAFT)
        d = self.chain.draft_dir(sid) if draft else self.session_dir(sid)
        if not d or not NAME_RE.match(champion or ""):
            return None
        meta = settings.read_json(os.path.join(d, "meta.json"), {}) or {}
        if meta.get("simulated"):
            import cv2
            from . import sim
            ok, buf = cv2.imencode(".png", sim.synthetic_portrait(champion))
            return buf.tobytes() if ok else None
        try:
            # Avant l'analyse, la version des images se déduit de celle du jeu.
            game = meta.get("game_version")
            version = meta.get("ddragon_version") or (ddragon.pick_version(game) if game else None)
            if not version:
                return None
            with open(ddragon.portrait_path(version, champion), "rb") as f:
                return f.read()
        except Exception:
            return None

    def diagnostic_zip(self, sid: str | None) -> bytes | None:
        """Le fichier de diagnostic d'une capture ; sans capture (`sid` None), l'ordinateur et le jeu seulement."""
        d = self.session_dir(sid) if sid else ""
        if d is None:
            return None
        buf = io.BytesIO()
        home = os.path.expanduser("~")

        def anonymous(text: str) -> str:
            # Le chemin du dossier personnel contient le nom du compte du Mac : on l'écrit « ~ ».
            if len(home) < 4:
                return text
            return text.replace(home, "~").replace(json.dumps(home)[1:-1], "~")

        meta = settings.read_json(os.path.join(d, "meta.json"), {}) or {}
        known = list(meta.get("players") or []) + list(((meta.get("replay") or {}).get("players")) or [])
        seen, players = set(), []
        for p in known:                              # les mêmes dix joueurs, une seule fois chacun
            if isinstance(p, dict) and p.get("name") and str(p["name"]).casefold() not in seen:
                seen.add(str(p["name"]).casefold())
                players.append(p)
        # La liste des joueurs peut manquer (replay illisible) : on cherche aussi les pseudos dans les autres fichiers.
        client = settings.read_json(os.path.join(d, "client_game.json"))
        names = releve.collect_names(meta, client, {"me": self.config().get("me")}, *(
            settings.read_json(os.path.join(d, n)) for n in ("analysis.json", "live_final.json")), *_json_lines(
            os.path.join(d, "live.jsonl")))
        replay = meta.get("replay") or {}
        numbers = {replay.get("game_id"), rofl.game_id_from_name(replay.get("file") or ""),
                   client.get("gameId") if isinstance(client, dict) else None}
        scrub = NameScrubber(players, names, {n for n in numbers if type(n) is int and n > 0})
        with_names = {"meta.json", "analysis.json", "facts.json", "live_final.json", "client_game.json",
                      "client_timeline.json"}
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("meta.json", "log.txt", "frames.csv", "analysis.json", "positions.json", "tracks.json", "markers.json",
                         "structs.json", "facts.json", "live.jsonl", "live_final.json", "client_game.json",
                         "client_timeline.json", "screenshot.jpg", "map.jpg"):
                path = os.path.join(d, name)
                if not d or not os.path.exists(path):
                    continue
                if name.endswith(".jpg"):
                    z.write(path, name)
                    continue
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                if name in with_names:
                    text = scrub.json_text(text)
                elif name == "live.jsonl":
                    text = "\n".join(scrub.json_text(line) for line in text.splitlines() if line.strip()) + "\n"
                elif name == "log.txt":
                    text = scrub.text(text)
                z.writestr(name, anonymous(text))
            frames = os.path.join(d, "frames")
            if d and os.path.isdir(frames):
                names = sorted(os.listdir(frames))
                step = max(1, len(names) // 16)
                for name in names[::step][:18]:
                    z.write(os.path.join(frames, name), "frames/" + name)
            env = dict(systeme.about(), app_version=__version__, analysis_version=pont.version(), lol={
                "app": lol.find_app(self.config()), "cfg": lol.cfg_state(self.config())})
            z.writestr("environnement.json", anonymous(json.dumps(env, ensure_ascii=False, indent=2)))
        return buf.getvalue()


def web_dirs() -> list[str]:
    """Les pages du plugin, puis celles du débrief si l'analyse est là."""
    return [d for d in (WEB_DIR, pont.web_dir()) if d]


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "JungleDebrief"

        def log_message(self, *args):
            pass

        # -- utilitaires
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0].strip("[]")
            return host in ("127.0.0.1", "localhost", "::1")

        def _from_elsewhere(self) -> bool:
            """Demandé par la page d'un autre site : elle apprendrait sinon quelles captures existent."""
            return self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site")

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 1_000_000:
                return {}
            try:
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except ValueError:
                return {}

        # -- lecture
        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "hôte refusé"}, 403)
            url = urlparse(self.path)
            path = unquote(url.path)
            try:
                if path in ("/", "/index.html"):            # un lien vers l'appli, lui, reste permis
                    return self._static("petite.html" if not app.full else
                                        "complet.html" if pont.present() else "index.html")
                if self._from_elsewhere():
                    return self._json({"error": "requête refusée"}, 403)
                if path.startswith("/static/"):
                    return self._static(path[len("/static/"):])
                if path == "/api/version":
                    return self._json({"version": __version__, "demo": app.demo,
                                       "fenetre": app.window.state if app.window else None})
                if not app.full:                            # la petite appli n'a rien d'autre à montrer
                    if path == "/api/petite":
                        if app.window:
                            app.window.page_asked(self.headers.get("User-Agent") or "")
                        return self._json(app.chain.view())
                    if path == "/api/petite/reglages":
                        return self._json(app.chain.options())
                    return self._json({"error": "introuvable"}, 404)
                if path == "/api/state":
                    return self._json(app.state())
                if path == "/api/rules":
                    return self._json(pont.rules())
                if path == "/api/style":
                    query = parse_qs(url.query)
                    champion, role = (query.get("champion") or [""])[0], (query.get("role") or [""])[0]
                    if (champion and not NAME_RE.match(champion)) or role not in ("", "jungle", "all"):
                        return self._json({"error": "filtre inconnu"}, 400)
                    return self._json(app.style(champion or None, role or "jungle"))
                if path == "/api/record/status":
                    return self._json(app.record_status())
                if path == "/api/chain":
                    return self._json(app.chain.status())
                if path == "/api/record/preview.jpg":
                    data = app.recorder.preview() if app.recorder else None
                    return self._send(200, data, "image/jpeg") if data else self._json({"error": "rien"}, 404)
                m = re.match(r"^/api/brief/([^/]+)$", path)
                if m:
                    payload = app.brief(m.group(1))
                    return self._json(payload) if payload else self._json({"error": "introuvable"}, 404)
                m = re.match(r"^/api/session/([^/]+)(?:/(.*))?$", path)
                if m:
                    return self._session_get(m.group(1), m.group(2) or "")
                self._json({"error": "introuvable"}, 404)
            except pont.NoAnalysis as e:
                self._json({"error": str(e)}, 404)
            except Exception as e:
                self._json({"error": str(e)}, 500)

        def _static(self, rel: str) -> None:
            rel = rel.replace("\\", "/")
            if ".." in rel or rel.startswith("/"):
                return self._json({"error": "chemin refusé"}, 400)
            path = next((p for p in (os.path.join(d, rel) for d in web_dirs()) if os.path.isfile(p)), None)
            if not path:
                return self._json({"error": "introuvable"}, 404)
            with open(path, "rb") as f:
                data = f.read()
            ctype = MIME.get(os.path.splitext(path)[1], "application/octet-stream")
            self._send(200, data, ctype, {"Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer"}
                       if ctype.startswith("text/html") else None)

        def _session_get(self, sid: str, rest: str) -> None:
            if rest == "":
                payload = app.session_payload(sid)
                return self._json(payload) if payload else self._json({"error": "introuvable"}, 404)
            m = re.match(r"^portrait/([A-Za-z0-9]+)\.png$", rest)
            if m:
                data = app.portrait(sid, m.group(1))
                return self._send(200, data, "image/png") if data else self._json({"error": "introuvable"}, 404)
            d = app.session_dir(sid)
            if not d:
                return self._json({"error": "introuvable"}, 404)
            if rest in ("map.jpg", "screenshot.jpg"):
                path = os.path.join(d, rest)
                if os.path.exists(path):
                    with open(path, "rb") as f:
                        return self._send(200, f.read(), "image/jpeg")
                return self._json({"error": "introuvable"}, 404)
            if rest == "diagnostic.zip":
                data = app.diagnostic_zip(sid)
                if data:
                    return self._send(200, data, "application/zip", {
                        "Content-Disposition": f'attachment; filename="jungle-diff-diagnostic-{sid}.zip"'})
            self._json({"error": "introuvable"}, 404)

        # -- actions
        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-Jungle-Debrief") != "1":
                return self._json({"error": "requête refusée"}, 403)
            path = unquote(urlparse(self.path).path)
            body = self._body()
            try:
                if not app.full:
                    if path.startswith("/api/petite/"):
                        return self._json(app.chain.do(path[len("/api/petite/"):], body))
                    return self._json({"error": "introuvable"}, 404)
                if path == "/api/enable-replay-api":
                    return self._json({"ok": True, "cfg": lol.enable_replay_api(app.config())})
                if path == "/api/test-capture":
                    return self._json(app.test_capture())
                if path == "/api/record/start":
                    return self._json(app.start_recording(body))
                if path == "/api/record/stop":
                    return self._json(app.stop_recording(str(body.get("action") or "cancel")))
                if path == "/api/chain/take":
                    return self._json(app.chain.take(str(body.get("name") or "")))
                if path == "/api/config":
                    return self._json(app.update_config(body))
                if path == "/api/site/connect":
                    return self._json(app.outbox.connect(str(body.get("code") or "")))
                if path == "/api/site/disconnect":
                    return self._json(app.outbox.disconnect())
                if path == "/api/site/auto":
                    return self._json(app.outbox.set_auto(body.get("auto") is True))
                if path == "/api/site/send-all":
                    return self._json(app.outbox.send_all())
                m = re.match(r"^/api/session/([^/]+)/(delete|reprocess|me|client-data|delete-images|send)$", path)
                if m:
                    if m.group(2) == "delete-images":
                        return self._json(app.delete_images(m.group(1)))
                    if m.group(2) == "send":
                        return self._json(app.outbox.send(m.group(1)))
                    if m.group(2) == "delete":
                        return self._json(app.delete_session(m.group(1)))
                    if m.group(2) == "me":
                        return self._json(app.set_me(m.group(1), str(body.get("champion") or "")))
                    if m.group(2) == "client-data":
                        return self._json(app.fetch_client_data(m.group(1)))
                    return self._json(app.reprocess(m.group(1)))
                self._json({"error": "introuvable"}, 404)
            except FileNotFoundError as e:
                self._json({"ok": False, "error": str(e)}, 200)
            except PermissionError:
                self._json({"ok": False, "error": (
                    "macOS a refusé la modification du fichier. Deux solutions : autoriser « Terminal » dans "
                    "Réglages Système → Confidentialité et sécurité → Gestion des apps puis réessayer, ou ajouter "
                    "toi-même la ligne EnableReplayApi=1 sous [General] dans le fichier game.cfg.")}, 200)
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 200)

    return Handler


PORTS = 12                  # ports essayés à la suite quand le premier est pris


def listen(app: App, port: int) -> LocalServer:
    for candidate in range(port, port + PORTS):
        try:
            return LocalServer(("127.0.0.1", candidate), make_handler(app))
        except OSError:
            continue
    raise SystemExit("Impossible d'ouvrir un port local pour l'interface.")


def address_file() -> str:
    return os.path.join(settings.app_dir(), "ouverte.json")


def already_open(link: str | None = None, timeout: float = 5.0) -> tuple[str, bool] | None:
    """L'adresse de l'appli déjà ouverte, si elle répond, et si sa fenêtre est passée devant. Le lien lui est transmis."""
    deadline = time.monotonic() + timeout                   # elle est peut-être en train de démarrer
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ask(url: str, action: str, body: dict) -> bool:
        request = urllib.request.Request(url + "api/petite/" + action, json.dumps(body).encode("utf-8"),
                                         {"X-Jungle-Debrief": "1", "Content-Type": "application/json"})
        with opener.open(request, timeout=2.0) as answer:
            return json.loads(answer.read().decode("utf-8")).get("ok") is True
    while time.monotonic() < deadline:
        try:
            url = "http://127.0.0.1:%d/" % int((settings.read_json(address_file()) or {}).get("port"))
            opener.open(url + "api/version", timeout=2.0).close()
            if link:
                ask(url, "lien", {"lien": link})
            return url, ask(url, "montrer", {})
        except urllib.error.HTTPError:                      # l'interface complète ne connaît ni les liens ni la fenêtre
            return url, False
        except (OSError, TypeError, ValueError):
            time.sleep(0.2)
    return None


def serve(port: int = 8765, demo: bool = False, open_browser: bool = True, full: bool = False,
          link: str | None = None, window: bool = False) -> None:
    held = systeme.hold(os.path.join(settings.app_dir(), "ouverte.verrou"))
    if held is None:                                        # une seule copie à la fois : on montre celle qui tourne
        found = already_open(link)
        if not found:
            raise SystemExit("Jungle Diff est déjà ouverte, mais ne répond pas. Ferme-la, puis réessaie.")
        print("\n  Jungle Diff est déjà ouverte : %s\n" % found[0], flush=True)
        if open_browser and not found[1]:
            App.open_page(found[0])
        return
    if not full:
        pont.close()                                        # aucun résultat ici : c'est ton site qui explique
    app = App(demo=demo, full=full)
    httpd = listen(app, port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if window:
        app.window = fenetre.Window(url, app.chain.busy)    # avant d'annoncer l'adresse : une deuxième copie la demandera
    settings.write_json(address_file(), {"port": httpd.server_address[1], "pid": os.getpid()})
    print(f"\n  Jungle Diff {__version__} est lancé : {url}")
    if not window:
        print("  Laisse cette fenêtre ouverte pendant que tu utilises l'appli. Ctrl+C pour quitter.\n", flush=True)
    ended, waiter = threading.Lock(), threading.Thread(target=httpd.serve_forever, name="serveur", daemon=True)

    def end() -> None:
        """Le ménage de la fin, une seule fois : en sortant d'ici, ou quand macOS arrête l'appli sans y revenir."""
        if not ended.acquire(blocking=False):
            return
        app.chain.set(False)
        alive = [r for r in app.recorders() if r.alive()]
        for rec in alive:
            rec.cancel()
        for rec in alive:
            rec.join(5)
        if waiter.is_alive():
            httpd.shutdown()
        httpd.server_close()
        with contextlib.suppress(OSError):
            os.remove(address_file())
        held.close()

    def open_link(address: str) -> None:
        app.chain.do("lien", {"lien": address})
        app.window.show()
    try:
        app.start_background()
        if link and not full:
            app.chain.do("lien", {"lien": link})
        if window:
            waiter.start()
            app.window.run(open_link, end)                  # rend la main quand la fenêtre est fermée
            return
        if open_browser:
            threading.Timer(0.6, App.open_page, [url]).start()
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  À bientôt.")
    finally:
        end()
