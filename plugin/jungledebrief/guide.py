"""La petite appli : un écran à la fois, et aucun résultat.

Ce fichier décide de l'écran à montrer et fait avancer les choses toutes seules : relier l'ordinateur au compte, attendre
un replay, le filmer, l'envoyer, puis renvoyer vers le site. Il ne filme pas, n'analyse pas et n'envoie pas lui-même :
c'est le travail de recorder.py et de sync.py. Les phrases et les dessins sont dans web/petite.js.

Il reprend le guetteur de « J'enchaîne » (session.py), avec une différence : ici, tout replay que tu ouvres est pris,
même un vieux, après quelques secondes où tu peux dire non. Une vraie partie, elle, ne déclenche jamais rien.

Filmer demande le replay et l'écran ; lire les images, non. Dès qu'un replay est filmé, le suivant peut donc s'ouvrir : les
parties filmées sont lues l'une après l'autre derrière, et chacune part vers le site quand elle est lue.
"""
from __future__ import annotations

import os
import threading
import time

from . import __version__, appairage, lol, releve, retention, rofl, screen, session, settings, sync, systeme

COUNTDOWN_S = 8.0          # replay trouvé : le temps de dire non
KNOWN_S = 4.0              # temps laissé au site pour dire s'il a déjà cette partie
MISSES = 2                 # coups d'œil de suite sans replay avant de dire qu'il est fermé
RESEND_S = 600.0           # le site ne répondait pas : on réessaie toutes les dix minutes, sans rien demander
CHECK_S = 5.0              # autorisation de l'écran et réglage du jeu : relus de temps en temps
DEMO_OPENS_S = 4.0         # mode test : le faux replay « s'ouvre » après ce délai
IMAGE_DAYS = (1, 3, 7, 14, 30, 60)
SPEEDS = (2, 4, 8, 16)
#: ce que la fenêtre appelle un réglage → son nom dans le fichier de réglages
SETTINGS = {"vitesse": "speed", "suivre": "follow_me", "nom": "me", "tout_seul": "auto_start", "revoir": "replay_back",
            "annonces": "announce", "client": "client_data", "jours": "frames_days"}

#: enregistrement en cours → écran. Le reste (« paused_hidden », ce qui gêne) est lu dans _filming
FILMING = {"idle": "prepare", "waiting_game": "prepare", "waiting_screen": "prepare", "preparing": "prepare",
           "choosing": "choisir", "recording": "capture", "processing": "lecture"}
STEP = {"adresse": 0, "confirmer": 0, "connexion": 0, "code": 0, "refus": 0, "expire": 0, "delie": 0, "autorisation": 0,
        "prepare": 2, "choisir": 2, "capture": 2, "lecture": 2, "pause": 2, "minimap": 2, "autre_image": 2, "trop_court": 2, "echec": 2,
        "partie_commencee": 2, "envoi": 3, "fini": 3, "deja": 3, "site_muet": 3, "appli_ancienne": 3, "compte": 3,
        "refusee": 3, "simulee": 3}


class Guide(session.Chain):
    """`app` est le server.App. Un seul fil regarde l'ordinateur ; l'état se lit à tout moment avec `view()`."""

    def __init__(self, app, demo: bool = False):
        super().__init__(app, demo)
        self.pairing = appairage.Pairing(app.outbox, linked=self._linked)
        self.link: str | None = None            # adresse arrivée par un lien, à confirmer
        self.target: str | None = None          # le site auquel on est en train de se relier
        self.typing = False                     # tu veux donner une autre adresse
        self.asked = False                      # l'autorisation de l'écran vient d'être demandée
        self.allowed: bool | None = None
        self.cfg: dict = {"exists": True, "enabled": True}
        self.skip_cfg = self.prepared = False
        self.locked = False                     # macOS a refusé qu'on touche au réglage du jeu
        self.old = 0                            # parties faites avant la petite appli, à proposer une fois
        self.replay: dict | None = None         # le replay ouvert : {"key", "path", "state", "at", …}
        self.last: dict | None = None           # ce que la dernière capture est devenue
        self._followed: set[str] = set()        # les captures dont la fin a été vue
        self._film_of: dict[str, str] = {}      # capture → le replay filmé
        self._told: str | None = None           # ce que le site attend de toi, déjà dit pour les parties gardées
        self._missed = 0
        self._checked = 0.0
        self._resent = time.monotonic()
        self._idle_since = time.monotonic()     # mode test : le faux replay est refermé depuis
        self.off_since: float | None = None     # un replay est ouvert et ne répond pas, depuis

    # ---------------------------------------------------------------- en tâche de fond
    def set(self, on: bool) -> None:
        """Allumé tant que l'appli est ouverte."""
        with self._lock:
            if on == self.on:
                return
            self.on = on
            if on:
                self._quit = threading.Event()
                self._thread = threading.Thread(target=self._run, args=(self._quit,), name="guide", daemon=True)
                self._thread.start()
                return
            self._quit.set()
        self.pairing.cancel()
        self._leave_game(show=False)

    def _pause(self) -> float:
        r = self.replay
        if r and r["state"] == "count":
            return max(0.05, min(session.TICK_S, r["at"] - time.monotonic()))
        return super()._pause()

    def tick(self) -> None:
        rec = self.app.recorder
        self._check()
        self._follow_captures()
        filming = self.app.filming()
        if filming and not rec.interrupted:
            return
        self._resend()
        self._remind()
        seen = self._look(self.busy())
        with self._lock:
            if not self.on or self._note_game(seen["in_game"]):
                return
            self.off_since = (self.off_since or time.monotonic()) if seen["silent"] else None
            if self._silent() and not self.cfg["exists"]:
                self.skip_cfg = False           # il ne répond pas, et on ne sait pas où est son réglage
        if not filming:
            self._watch_replay(seen["playing"])

    def _look(self, busy: bool) -> dict:
        if not self.demo:
            return session.look(self._api())
        waited, r = time.monotonic() - self._idle_since >= DEMO_OPENS_S, self.replay
        there = r["state"] != "filmed" or busy if r else waited and not busy and self.last is None and self._home()
        return {"in_game": False, "silent": False,
                "playing": {"path": None, "length": 0.0, "named": True} if there else None}

    def _check(self, now: bool = False) -> None:
        """L'autorisation de filmer l'écran, le réglage du jeu, et les parties d'avant : relus toutes les cinq secondes."""
        if not now and time.monotonic() - self._checked < CHECK_S:
            return
        self._checked = time.monotonic()
        if not self.demo:
            self.allowed = screen.permission_state()
            self.cfg = lol.cfg_state(self.app.config())
        if sync.load_site() and not self.app.config().get("old_offered"):
            self.old = self.app.outbox.to_send()
            if not self.old:                    # rien à proposer : les prochaines parties viendront d'ici
                settings.save_config({"old_offered": True})

    def _resend(self) -> None:
        """Le site était muet, ou attendait quelque chose de toi : les parties gardées repartent toutes seules."""
        if not self.in_game and self.app.outbox.trouble() not in ("refused", sync.OLD_APP) and self.app.outbox.idle() \
                and time.monotonic() - self._resent > RESEND_S:
            self._resent = time.monotonic()
            self.app.outbox.resume()

    def _remind(self) -> None:
        """Des parties gardées attendent, et le site attend quelque chose de toi : dit une fois, même après une réouverture."""
        trouble = self.app.outbox.trouble()
        if trouble not in ("account", sync.OLD_APP):
            self._told = None
        elif trouble != self._told and self.last is None and self.replay is None:
            left = self.app.outbox.left()
            if left:
                self._told, self.last = trouble, {"state": "done", "sid": left[0], "reminder": True}

    # ---------------------------------------------------------------- le replay ouvert
    def _home(self) -> bool:
        """Peut-on commencer à filmer ? Oui dès que tout est réglé, même si une partie d'avant est encore lue ou envoyée."""
        return not self._gate() and not self.link

    def _watch_replay(self, playing: dict | None) -> None:
        if playing is None:
            self._missed += 1
            if self._missed >= MISSES or self.demo:
                self.replay = None
                if self.last and self.last["state"] == "known":
                    self.last = None            # la partie déjà faite est refermée : place à la suivante
            return
        self._missed, self.prepared = 0, False
        key = playing["path"] or "durée %d" % round(playing["length"])
        r = self.replay
        if r is None or r["key"] != key:
            if self.last and self.last["state"] in (("short", "game", "error") if r is None else ("known",)) \
                    and not self._other_failed(key):
                self.last = None                # le replay a été relancé : le problème est réglé
            r = self.replay = {"key": key, "path": playing["path"], "length": playing["length"], "state": "new", "at": 0.0}
        if r["state"] == "new" and r["path"] and any(self._film_of.get(x.session_id) == key for x in self._reading()):
            r["state"] = "filmed"               # refermé puis rouvert pendant qu'on le lit : il est déjà filmé
        if r["state"] == "new" and self._home():
            number = self._number(r)
            known = self._known(number) if number else None
            if self.replay is not r or not self._home():
                return                          # tu as fait autre chose pendant que le site répondait
            if known:
                r["state"], self.last = "filmed", known
            else:
                auto = self.app.config().get("auto_start")
                r.update(state="count", at=time.monotonic() + COUNTDOWN_S if auto else float("inf"))
        elif r["state"] == "count":
            if not self._home():
                r["state"] = "new"              # un lien ou un problème est passé devant : on recomptera
            elif time.monotonic() >= r["at"]:
                self._film(r)

    def _number(self, r: dict) -> int | None:
        """Le numéro de la partie : par le nom du fichier, ou par sa durée si un seul fichier a cette durée."""
        if r["path"]:
            return rofl.game_id_from_name(os.path.basename(r["path"]))
        near = [x for x in self._replays()
                if abs((self.app.replay_info(x["path"], x["mtime"]).get("length") or -1e9) - r["length"]) <= session.MATCH_S]
        return rofl.game_id_from_name(near[0]["name"]) if len(near) == 1 else None

    def _known(self, number: int) -> dict | None:
        """Cette partie a-t-elle déjà été filmée ? Le site d'abord (elle a pu partir d'un autre ordinateur), puis ici."""
        there = self.app.outbox.there(KNOWN_S)
        url = (there or {}).get(releve.uid_for("", {"replay": {"game_id": number}}))
        if url:
            return {"state": "known", "sid": None, "url": url}
        sid = session.captured(settings.sessions_dir()).get(number)
        meta = settings.read_json(os.path.join(settings.sessions_dir(), sid, "meta.json")) if sid else None
        if not isinstance(meta, dict) or meta.get("status") != "done" or meta.get("interrupted"):
            return None                         # jamais filmée, ou pas jusqu'au bout
        if self.app.outbox.view({sid: meta}).get(sid, {}).get("state") == "sent" and there is None:
            return {"state": "known", "sid": sid, "url": self.app.outbox.view({sid: meta})[sid]["url"]}
        self.app.outbox.send(sid)               # filmée ici, absente du site : l'envoyer suffit
        return {"state": "done", "sid": sid, "again": True}

    def _film(self, r: dict) -> dict:
        r["state"] = "filmed"
        if not self._other_failed(r["key"]):
            self.last = None
        out = self.app.start_recording({"mode": "auto", "replay": r["path"]}, chain=True)
        if out.get("ok"):
            self._film_of[out["session"]] = r["key"]
        elif not self.app.filming():
            r["state"] = "left"
        return out

    def _other_failed(self, key: str) -> bool:
        """L'échec à l'écran parle-t-il d'un autre replay que celui-là ? Alors il y reste, sinon tu ne le saurais jamais."""
        last = self.last or {}
        return last.get("state") == "error" and self._film_of.get(last.get("sid")) not in (None, key)

    def _silent(self) -> bool:
        """Un replay est ouvert, mais il a démarré avant que le jeu soit préparé : il ne répondra pas."""
        since = self.off_since
        return since is not None and (self.prepared or time.monotonic() - since > session.API_WAIT_S)

    # ---------------------------------------------------------------- la capture
    def _reading(self) -> list:
        """Les captures filmées qui ne sont pas encore lues : celle dont c'est le tour d'abord, puis la file."""
        waiting = [r for r in self.app.recorders() if r.alive() and r.state == "processing"]
        return sorted(waiting, key=lambda r: not r.reading)

    def _follow_captures(self) -> None:
        with self._lock:                        # le guetteur et la fenêtre peuvent les voir finir en même temps
            for rec in self.app.recorders():
                self._note_end(rec)
                if rec is not self.app.recorder and not rec.alive():
                    self.app.earlier.remove(rec)

    def _note_end(self, rec) -> None:
        if rec.session_id in self._followed or rec.state == "idle":                    # « idle » : pas encore partie
            return
        if rec.alive():
            if rec.status()["hint"] == "screen_permission":        # inutile d'attendre : il faut ton accord
                self.allowed = False
                rec.cancel()
            return
        self._followed.add(rec.session_id)
        self._idle_since, self._checked = time.monotonic(), 0.0
        base = {"sid": rec.session_id, "stopped": rec.game_time if rec.interrupted else None}
        if rec.state == "done":
            if not self.last or self.last["state"] != "error":      # un échec reste à l'écran jusqu'à ton clic
                self.last = dict(base, state="done")
        elif rec.state == "error":
            state = ("game" if rec.interrupted == "game" else "short") if rec.too_short else "error"
            self.last = dict(base, state=state, error=rec.error)
        elif self.replay and rec is self.app.recorder:      # arrêtée par toi : on ne la relance pas dans ton dos
            self.replay["state"] = "new" if self.allowed is False else "left"

    # ---------------------------------------------------------------- quel écran ?
    def _gate(self) -> str | None:
        """Ce qu'il faut régler avant de pouvoir filmer, dans l'ordre. None si tout est prêt."""
        pairing = self.pairing.view()["state"]
        if pairing in ("waiting", "refused", "expired"):
            return {"waiting": "code", "refused": "refus", "expired": "expire"}[pairing]
        if self.typing or not sync.load_site() or pairing == "failed":
            return "connexion" if self._address() and not self.typing else "adresse"
        if self.app.outbox.trouble() == "refused":
            return "delie"
        if self.allowed is False:
            return "autorisation"
        if self.old and not self.app.config().get("old_offered"):
            return "anciennes"
        if self.locked:
            return "jeu_protege"
        if self.cfg["exists"] and not self.cfg["enabled"]:
            return "preparation"
        if not self.cfg["exists"] and not self.skip_cfg:
            return "jeu_introuvable"
        return None

    def _address(self) -> str | None:
        """Le site auquel se relier : celui que tu viens de donner, sinon celui où tu l'es déjà, sinon celui du paquet.

        Un site essayé puis abandonné ne prend jamais la place de celui auquel cet ordinateur est relié."""
        site = sync.load_site()
        return self.target or (site or {}).get("url") or self.app.config().get("site_address") or appairage.default_site()

    def _filming(self, st: dict) -> tuple[str, dict]:
        eta = session.remaining(st, self.model())
        more = {"avance": round(st["progress"], 3), "reste": None if eta is None else round(eta)}
        if st["state"] == "paused_hidden":
            return "pause", {}
        if st["state"] == "waiting_screen" and st["hint"] in ("minimap_not_found", "minimap_other", "screen_permission"):
            return "autre_image" if st["hint"] == "minimap_other" else "minimap", {}
        name = FILMING.get(st["state"], "prepare")
        if name == "choisir":
            return name, {"champion": st["champion"], "dans": None if st["choose_s"] is None else round(st["choose_s"])}
        more["a_lire"] = len(self._reading())
        if name == "capture" and eta is not None:       # ce que tu attends, c'est de pouvoir ouvrir le replay suivant
            images = (st["length"] or 0.0) / (st["sample_dt"] or 1.0)
            more["reste"] = max(0, round(eta - session.analysis(images, self.model())))
        if name == "lecture":
            more["coupee"] = st["game_time"] if st["interrupted"] else None
        return name, more if name != "prepare" else {}

    def _after(self, last: dict) -> tuple[str, dict]:
        """La capture est finie : partie envoyée, en route, gardée ici, ou ratée."""
        state, box = last["state"], self.app.outbox
        if state == "known":
            return "deja", {}
        if state in ("short", "game"):
            return {"short": "trop_court", "game": "partie_commencee"}[state], {"minimum": round(settings.MIN_PARTIAL_S / 60)}
        if state == "error":
            return "echec", {"raison": last.get("error")}
        info = self._sent(last)
        more = {"coupee": last.get("stopped"), "encore": bool(last.get("again"))}
        if info is None:
            return "simulee", {}
        if info["state"] in ("sent", "older"):
            return "fini", more
        trouble = box.trouble()
        name = {"down": "site_muet", "account": "compte", sync.OLD_APP: "appli_ancienne", "other": "refusee"}.get(trouble)
        if name and (info["state"] == "error" or trouble in ("down", *sync.STOPS)):
            return name, {"raison": info["error"] or box.message(), "rappel": bool(last.get("reminder"))}
        if info["state"] == "error":
            return "refusee", {"raison": info["error"]}
        return "envoi", more

    def _sent(self, last: dict) -> dict | None:
        meta = settings.read_json(os.path.join(settings.sessions_dir(), last["sid"], "meta.json"))
        return self.app.outbox.view({last["sid"]: meta}).get(last["sid"]) if isinstance(meta, dict) else None

    def _screen(self) -> tuple[str, dict]:
        rec = self.app.recorder
        if rec and rec.filming():
            return self._filming(rec.status())
        self._follow_captures()
        reading = self._reading()
        if self.link:
            site = sync.load_site()
            return "confirmer", {"hote": sync.host_of(self.link), "remplace": sync.host_of(site["url"]) if site else None}
        gate = self._gate()
        if gate:
            p, more = self.pairing.view(), {"hote": sync.host_of(self._address() or "") or None}
            if gate == "code":
                more.update(code=p["code"], muet=p["silent"])
            elif gate in ("connexion", "delie"):
                more.update(erreur=p["error"], annuler=gate == "connexion" and bool(sync.load_site()))
            elif gate == "adresse":
                more["retour"] = bool(self._address())
            elif gate == "autorisation":
                more.update(demandee=self.asked, sous=systeme.host_app())
            elif gate == "anciennes":
                more["combien"] = self.old
            elif gate == "jeu_protege":
                more["sous"] = systeme.host_app()
            return gate, more
        if self.in_game:
            return "en_partie", {"a_lire": len(reading)}
        r = self.replay
        if r and r["state"] == "count" and self._home():
            left = r["at"] - time.monotonic()
            return "trouve", {"dans": None if left == float("inf") else max(0, int(left + 0.99))}
        if reading:                             # un replay ouvert qui ne répond pas, ou que tu as refusé, passe devant
            if self._silent():
                return "relancer", {}
            return ("laisse", {}) if r and r["state"] == "left" else self._filming(reading[0].status())
        if rec and rec.alive():
            return "envoi", {}                  # la partie est lue : l'envoi est en train d'être demandé
        if self.last:
            return self._after(self.last)
        if self._silent():
            return "relancer", {}
        if r and r["state"] == "left":
            return "laisse", {}
        return "attente", {"attendent": len(self.app.outbox.left()), "deja_filme": bool(r and r["state"] == "filmed")}

    def view(self) -> dict:
        """Tout ce que la fenêtre montre : jamais un chiffre de la partie, ni un pseudo, ni un code secret."""
        name, more = self._screen()
        window = self.app.window
        return dict(more, ecran=name, etape=STEP.get(name, 1), occupe=self.busy(), demo=self.demo,
                    fermer=bool(window and window.asked()))

    def busy(self) -> bool:
        """Une capture ou sa lecture est en cours : fermer la fenêtre maintenant la perdrait."""
        return any(r.status()["running"] for r in self.app.recorders())

    # ---------------------------------------------------------------- la fenêtre
    def _do_montrer(self, body: dict) -> dict | None:
        """Une deuxième copie de l'appli vient d'être ouverte : c'est celle-ci qui passe devant."""
        return None if self.app.window and self.app.window.show() else {"ok": False, "error": "Pas de fenêtre."}

    def _do_fermer(self, body: dict) -> dict | None:
        """La réponse à « Fermer maintenant ? », posée quand une capture est en cours."""
        if not self.app.window:
            return {"ok": False, "error": "Ferme toi-même cet onglet."}
        self.app.window.answer(body.get("oui") is True)
        return None

    # ---------------------------------------------------------------- ce que tu demandes
    def do(self, action: str, body: dict) -> dict:
        found = getattr(self, "_do_" + action, None) if action in ACTIONS else None
        if found is None:
            return {"ok": False, "error": "Demande inconnue."}
        return found(body) or {"ok": True}

    # -- relier
    def _do_adresse(self, body: dict) -> dict | None:
        text = str(body.get("texte") or "")[:400]
        if "#" in text:                         # le secours : un code créé sur la page « Appareils »
            self.pairing.cancel()
            out = self.app.outbox.connect(text)
            if not out["ok"]:
                return {"ok": False, "error": out["error"]}
            settings.save_config({"site_address": out["site"]["url"]})
            self.typing, self.target = False, None
            self._check(now=True)
            return None
        try:
            return self._pair(sync.site_address(text))
        except sync.SyncError as e:
            return {"ok": False, "error": str(e)}

    def _do_autre_adresse(self, body: dict) -> None:
        self.pairing.cancel()
        self.typing = True

    def _do_revenir(self, body: dict) -> None:
        self.pairing.cancel()
        self.typing, self.target = False, None

    def _do_relier(self, body: dict) -> dict | None:
        return self._pair(self._address())

    def _linked(self) -> None:
        self.target = None
        self._check(now=True)

    def _pair(self, url: str | None) -> dict | None:
        if not url:
            return {"ok": False, "error": "Donne d'abord l'adresse de ton site."}
        out = self.pairing.start(url)
        if not out["ok"]:
            return out
        self.typing, self.target = False, url
        if not sync.load_site():                # retenue pour la prochaine ouverture ; sinon, seulement après ton accord
            settings.save_config({"site_address": url})
        return self._open(self.pairing.page)

    def _do_lien(self, body: dict) -> dict | None:
        """Un lien ouvert depuis une page web. Il ne relie rien : il amène à un écran qui demande ton accord."""
        try:
            url = appairage.parse_link(str(body.get("lien") or ""))
        except sync.SyncError as e:
            return {"ok": False, "error": str(e)}
        site = sync.load_site()
        if self.busy():
            return {"ok": False, "error": "Une capture est en cours : ouvre ce lien quand elle sera finie."}
        if site and site["url"] == url and self.app.outbox.trouble() != "refused":
            return None                         # déjà relié à ce site
        self.pairing.cancel()
        self.link = url
        return None

    def _do_confirmer(self, body: dict) -> dict | None:
        url, yes = self.link, body.get("oui") is True
        if yes and url and body.get("hote") != sync.host_of(url):       # un autre lien est arrivé juste avant ton clic
            return {"ok": False, "error": "L'adresse vient de changer. Relis-la avant de répondre."}
        out = self._pair(url) if yes and url else None
        if not out:                             # sinon l'écran reste, avec ce qui n'a pas marché
            self.link = None
        return out

    def _do_delier(self, body: dict) -> dict:
        self.pairing.cancel()
        self.last = self.target = None
        keep = {"site_address": self._address()}                        # pour le relier à nouveau sans rien retaper
        if self.app.outbox.left():
            keep["old_offered"] = False         # des parties n'étaient pas encore parties : elles seront proposées
        settings.save_config(keep)
        told = self.app.outbox.disconnect()["told"]
        return {"ok": True, "mot": "Cet ordinateur est délié, ici et sur ton site." if told else
                "Cet ordinateur est délié ici, mais ton site n'a pas confirmé. Quand il répondra, retire-le aussi sur sa page "
                "« Appareils »."}

    # -- préparer
    def _do_autoriser(self, body: dict) -> None:
        self.asked = True
        screen.request_permission()
        systeme.open_settings("screen")

    def _do_verifier(self, body: dict) -> dict | None:
        self._check(now=True)
        if self.allowed is False:
            return {"ok": False, "error": "macOS ne me donne pas encore l'accès. Quitte l'appli, puis rouvre-la : il "
                                          "n'en tient compte qu'à l'ouverture. Si elle est déjà cochée, retire-la de la "
                                          "liste avec le bouton « - », puis autorise-la à nouveau."}
        self.asked = False
        return None

    def _do_preparer(self, body: dict) -> dict | None:
        try:
            lol.enable_replay_api(self.app.config())
        except FileNotFoundError:
            pass
        except PermissionError:
            self.locked = True
            return None
        except (OSError, ValueError) as e:
            return {"ok": False, "error": "Le réglage du jeu n'a pas pu être modifié (%s)." % type(e).__name__}
        self.locked, self.prepared = False, True
        self._check(now=True)
        return None

    def _do_reglages_apps(self, body: dict) -> dict | None:
        self.locked = False
        return None if systeme.open_settings("apps") else {"ok": False, "error": "Ouvre toi-même les Réglages Système."}

    def _do_chercher_jeu(self, body: dict) -> dict | None:
        lol.forget_search()
        self._check(now=True)
        return None if self.cfg["exists"] else {"ok": False, "error": "Toujours rien. Ouvre une partie ou un replay une "
                                                "fois, puis réessaie."}

    def _do_sans_jeu(self, body: dict) -> None:
        self.skip_cfg = True

    # -- filmer
    def _do_pas_celui_la(self, body: dict) -> None:
        if self.replay:
            self.replay["state"] = "left"

    def _do_filmer(self, body: dict) -> dict | None:
        """« Filmer finalement », « La refilmer », « Réessayer » : le replay encore ouvert, tout de suite."""
        gate, r = self._gate(), self.replay
        if self.app.filming() or gate or self.in_game:
            return {"ok": False, "error": "Ce n'est pas possible pour l'instant."}
        other = r is not None and self._other_failed(r["key"])
        self.last = None
        if other:
            return None                         # « Réessayer » une autre partie que celle qui est ouverte : rouvre-la
        if r is None:
            return None                         # il a été fermé : retour à l'accueil, qui attend le suivant
        out = self._film(r)
        return None if out.get("ok") else out

    def _do_arreter(self, body: dict) -> None:
        if self.app.filming():                  # filmée entre-temps : il n'y a plus rien à arrêter
            self.app.recorder.cancel()

    def _do_sans_suivre(self, body: dict) -> None:
        if self.app.filming():
            self.app.recorder.film_alone()

    def _do_accueil(self, body: dict) -> None:
        self.last, self._idle_since = None, time.monotonic()

    # -- envoyer, ouvrir
    def _do_renvoyer(self, body: dict) -> dict | None:
        left = self.app.outbox.left() or ([self.last["sid"]] if self.last and self.last.get("sid") else [])
        for sid in reversed(left):
            out = self.app.outbox.send(sid)
            if not out["ok"]:
                return out
        return None

    def _do_voir(self, body: dict) -> dict | None:
        last = self.last or {}
        url = last.get("url") or ((self._sent(last) or {}).get("url") if last.get("sid") else None)
        return self._open(url)

    def _do_ouvrir_site(self, body: dict) -> dict | None:
        return self._open(((sync.load_site() or {}).get("url") or "") + "/appareils/")

    def _open(self, url: str | None) -> dict | None:
        """N'ouvre que des pages du site choisi, ou de celui auquel cet ordinateur est relié."""
        known = {self._address(), (sync.load_site() or {}).get("url")} - {None}
        if not url or not any(url.startswith(site + "/") for site in known):
            return {"ok": False, "error": "Cette page n'est plus disponible."}
        if not self.app.open_page(url):
            return {"ok": False, "error": "Ton navigateur ne s'est pas ouvert. Va toi-même sur %s." % sync.host_of(url)}
        return None

    def _do_anciennes(self, body: dict) -> dict | None:
        """Proposé une seule fois : oui, tout part ; non, tout reste ici."""
        if body.get("oui") is True:
            out = self.app.outbox.send_all()
            if not out["ok"]:
                return {"ok": False, "error": out["error"]}
        settings.save_config({"old_offered": True})
        self.old = 0
        return None

    # -- réglages
    def options(self) -> dict:
        cfg, site = self.app.config(), self.app.outbox.state()
        values = {mine: cfg.get(key) for mine, key in SETTINGS.items()}
        return {**values, "nom": cfg.get("me") or "", "jours": retention.days(cfg), "choix_jours": IMAGE_DAYS,
                "choix_vitesse": SPEEDS, "annonces": cfg.get("announce") or "voix",
                "relie": {k: site.get(k) for k in ("host", "user", "device")} if site["connected"] else None,
                "version": __version__, "capture": self._latest() is not None}

    def _do_reglages(self, body: dict) -> dict | None:
        out = self.app.update_config({key: body[mine] for mine, key in SETTINGS.items() if mine in body})
        return None if out["ok"] else {"ok": False, "error": out["error"]}

    def _latest(self) -> str | None:
        """La dernière capture, réussie ou non : c'est d'elle que parle le fichier de diagnostic."""
        return next((n for n in sorted(os.listdir(settings.sessions_dir()), reverse=True)
                     if self.app.session_dir(n) and not self.app.recording(n)), None)

    def _do_diagnostic(self, body: dict) -> dict:
        folder = systeme.downloads_dir()
        if not folder:
            return {"ok": False, "error": "Je ne trouve pas ton dossier Téléchargements."}
        name = "jungle-diff-diagnostic-%s.zip" % time.strftime("%Y%m%d-%H%M%S")
        with open(os.path.join(folder, name), "wb") as f:
            f.write(self.app.diagnostic_zip(self._latest()))
        return {"ok": True, "fichier": name}


ACTIONS = frozenset(n[len("_do_"):] for n in vars(Guide) if n.startswith("_do_"))
