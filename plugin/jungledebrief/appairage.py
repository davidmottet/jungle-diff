"""Relier cet ordinateur à ton compte, sans rien copier (inspiré de l'autorisation d'appareil, RFC 8628).

1. L'appli demande au site un code court. Elle le montre, et ouvre la page du site qui montre le même.
2. Sur le site, connecté à ton compte, tu choisis « Autoriser » ou « Refuser ».
3. Pendant ce temps, l'appli demande au site où ça en est. Une fois l'accord donné, elle reçoit son code de connexion.

La demande (longue et secrète) et le code de connexion restent en mémoire : ils ne sont ni dans l'état montré à la
fenêtre, ni dans un journal, ni dans un message d'erreur. Seul `Outbox.connect` range le code, comme avant.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from urllib.parse import parse_qsl, urlsplit

from . import __version__, settings, sync, systeme
from .sync import SyncError

ASK, WAIT = "/api/v1/appairage/", "/api/v1/appairage/attente/"
EXPIRE_S, EXPIRE_MAX_S = 600.0, 3600.0     # durée de vie du code si le site ne la dit pas, et la plus longue acceptée
EVERY_S, EVERY_MAX_S = 3.0, 60.0           # délai entre deux questions, de même
SLOWER_S = 5.0                             # le site nous trouve trop pressés sans dire de combien
CONNECT_S = 60.0                           # le site a dit oui puis ne répond plus : le temps laissé au moins pour le vérifier
TAKEN_OFF = "Le site a dit oui, puis il a retiré cet ordinateur. Recommence."

#: ni 0 ni O, ni 1 ni I ni L : le code se compare d'un coup d'œil
CODE_RE = re.compile(r"^[2-9A-HJKMNP-Z]{2,5}(?:-[2-9A-HJKMNP-Z]{2,5}){1,2}\Z")
SECRET_RE = re.compile(r"^[A-Za-z0-9_.~-]{20,300}\Z")
PAGE_RE = re.compile(r"^/(?!/)[A-Za-z0-9/._~?=&%-]{0,200}\Z")
LINK_SCHEME = "jungle-diff"


def default_site() -> str | None:
    """L'adresse mise dans le paquet au moment de le fabriquer. Dans le dépôt, elle est vide."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fabrication.json")
    data = settings.read_json(here)
    text = os.environ.get("JUNGLEDEBRIEF_SITE") or (data.get("site") if isinstance(data, dict) else None)
    try:
        return sync.site_address(text) if text else None
    except SyncError:
        return None


def parse_link(link: str) -> str:
    """« jungle-diff://relier?site=https://… » → l'adresse du site. Ce lien ne peut rien demander d'autre."""
    wrong = SyncError("Ce lien n'est pas un lien pour relier l'appli. Ouvre-le depuis la page « Appareils » de ton site.")
    try:
        parts = urlsplit(str(link or "").strip())
        asked = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise wrong from None
    if parts.scheme != LINK_SCHEME or parts.netloc != "relier" or parts.path not in ("", "/") or parts.fragment \
            or [k for k, _ in asked] != ["site"] or "://" not in asked[0][1]:
        raise wrong
    return sync.site_address(asked[0][1])


def _between(value, least: float, most: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        return default
    return max(least, min(most, float(value)))


class Pairing:
    """Une demande à la fois. `state` : None (rien), waiting, refused, expired, failed, done."""

    def __init__(self, outbox: sync.Outbox, linked=None):
        self.outbox, self.linked = outbox, linked or (lambda: None)     # `linked` : appelé une fois l'ordinateur relié
        self._lock = threading.Lock()
        self._turn = 0                          # change à chaque demande : une ancienne ne peut plus rien écrire
        self._wake = threading.Event()
        self.state: str | None = None
        self.code: str | None = None
        self.page: str | None = None
        self.error: str | None = None
        self.silent = False                     # le site ne répond pas pour l'instant, on réessaie

    def start(self, url: str) -> dict:
        """Demande un code à ce site. Renvoie {"ok"} ; la suite se lit dans `view()`."""
        self.cancel()
        body = {"nom": systeme.computer_name(), "systeme": systeme.system_name(), "version": __version__}
        try:
            got = self._ask(url, ASK, body)
            secret, code, page = (str(got.get(k) or "") for k in ("demande", "code", "page"))
            if not SECRET_RE.match(secret) or not CODE_RE.match(code):
                raise SyncError("Cette adresse ne répond pas comme un site Jungle Diff. Vérifie l'adresse.")
            # Le site ne choisit que la page, jamais l'adresse : on n'ouvre rien d'autre que le site que tu as choisi.
            if not PAGE_RE.match(page) or sync.host_of(url + page) != sync.host_of(url):
                raise SyncError("Le site a voulu ouvrir une autre adresse que la sienne : je m'arrête là.")
        except SyncError as e:
            return {"ok": False, "error": self._words(e)}
        until = time.monotonic() + _between(got.get("expire"), 1.0, EXPIRE_MAX_S, EXPIRE_S)
        every = _between(got.get("intervalle"), 0.05, EVERY_MAX_S, EVERY_S)
        with self._lock:
            self._turn += 1
            self._wake = threading.Event()
            self.state, self.code, self.page, self.error, self.silent = "waiting", code, url + page, None, False
            args = (self._turn, self._wake, url, secret, until, every)
        threading.Thread(target=self._wait, args=args, name="appairage", daemon=True).start()
        return {"ok": True}

    def cancel(self) -> None:
        with self._lock:
            self._turn += 1
            self._wake.set()
            self.state = self.code = self.page = self.error = None
            self.silent = False

    def view(self) -> dict:
        with self._lock:
            return {"state": self.state, "code": self.code, "error": self.error, "silent": self.silent}

    # ---------------------------------------------------------------- en tâche de fond
    @staticmethod
    def _ask(url: str, path: str, body: dict) -> dict:
        return sync.request({"url": url}, "POST", path, json.dumps(body).encode("utf-8"), packed=False)

    @staticmethod
    def _words(e: SyncError) -> str:
        if e.status == 404:
            return ("Ce site ne sait pas encore relier un ordinateur de cette façon. Vérifie l'adresse, ou colle ici un code "
                    "créé sur sa page « Appareils ».")
        if e.status == 429:
            minutes = math.ceil((e.after or 60) / 60)
            return "Trop de demandes d'affilée. Attends %s, puis réessaie." % (
                "une minute" if minutes == 1 else "%d minutes" % minutes)
        if e.kind == sync.OLD_APP:
            return "Ton site demande une version plus récente de l'appli. Mets-la à jour, puis recommence."
        if e.status and 300 <= e.status < 400:
            return "Ce site a changé d'adresse. Ouvre-le dans ton navigateur, puis donne-moi l'adresse qui s'affiche."
        if e.status in (400, 401, 415, 422):    # les phrases de sync.py parlent d'une partie envoyée, pas de ceci
            return "Ce site n'a pas voulu relier cet ordinateur. Vérifie l'adresse, puis réessaie."
        return str(e)

    def _end(self, turn: int, state: str, error: str | None = None) -> None:
        with self._lock:
            if turn == self._turn:
                self.state, self.error, self.code, self.page, self.silent = state, error, None, None, False

    def _wait(self, turn: int, wake: threading.Event, url: str, secret: str, until: float, every: float) -> None:
        pause = every
        while not wake.wait(pause):
            if time.monotonic() >= until:
                return self._end(turn, "expired")
            pause, silent = every, False
            try:
                got = self._ask(url, WAIT, {"demande": secret})
            except SyncError as e:
                if not e.retry:
                    return self._end(turn, "expired" if e.status in (404, 410) else "failed", self._words(e))
                if e.status == 429:
                    pause = max(every, e.after or every + SLOWER_S)
                else:
                    silent = True
                got = {}
            with self._lock:
                if turn != self._turn:
                    return None
                self.silent = silent
            state = got.get("etat")
            if state == "refuse":
                return self._end(turn, "refused")
            if state == "expire":
                return self._end(turn, "expired")
            if state == "accepte":
                return self._accepted(turn, wake, url, str(got.get("code_connexion") or ""), every, until)
        return None

    def _accepted(self, turn: int, wake: threading.Event, url: str, code: str, every: float, until: float) -> None:
        try:
            # Le jeton ne sert qu'au site qui vient de le donner, quelle que soit l'adresse écrite devant.
            token = sync.parse_code(code)[1]
        except SyncError:
            return self._end(turn, "failed", "Le site a dit oui, mais je n'ai pas compris son code. Recommence.")
        until = max(until, time.monotonic() + CONNECT_S)
        while turn == self._turn:
            out = self.outbox.connect("%s#%s" % (url, token), still=lambda: turn == self._turn)
            if out["ok"]:
                settings.save_config({"site_address": url})
                self.linked()
                return self._end(turn, "done")
            if not out.get("retry") or time.monotonic() >= until:
                self._end(turn, "failed", TAKEN_OFF if out.get("kind") == "refused" else out["error"])
                break
            with self._lock:
                if turn == self._turn:
                    self.silent = True          # la fenêtre dit que le site ne répond pas, et qu'on réessaie
            wake.wait(every)
        # Abandonné après ton accord : sans ça, le site garderait un ordinateur relié qui ne l'est pas.
        sync.unlink({"url": url, "token": token})
