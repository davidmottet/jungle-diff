"""Envoi des parties vers ton site.

Le plugin mesure, le site analyse, garde et affiche. Ce qui part : le relevé (docs/RELEVE.md), c'est-à-dire les trajets,
les événements, les chiffres de la partie, le fond de carte et les portraits des champions. Ce qui ne part jamais :
les images filmées, la capture d'écran et les pseudos (ni le tien, ni les autres).
Le code de connexion est rangé dans site.json, lisible par toi seul ; il n'est repris ni dans l'état de l'appli,
ni dans le journal, ni dans le fichier de diagnostic, ni dans un message d'erreur.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import __version__, ddragon, pipeline, releve, settings
from .releve import uid_for

PING_TIMEOUT = 10.0
SEND_TIMEOUT = 90.0
UNLINK_S = 5.0                          # « Délier » : le temps laissé au site pour retirer cet ordinateur, pas plus
MAX_ANSWER = 4_000_000
RETRY_S = (5.0, 30.0, 120.0, 600.0)     # délais avant de réessayer quand le site ne répond pas
RETRY_AFTER_MAX = 3600.0
LOCAL_HOSTS = ("localhost", "127.0.0.1")
OLD_APP = "plugin_old"                  # le site ne lit plus ce que cette version envoie
#: tant que rien n'a changé de ton côté, les parties suivantes seraient refusées de la même façon
STOPS = ("refused", "account", OLD_APP)

TOKEN_RE = re.compile(r"^jd_[A-Za-z0-9_-]{43}$")
ANY_TOKEN_RE = re.compile(r"jd_[A-Za-z0-9_-]{8,}")
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
UUID_RE = re.compile(r"^[0-9a-fA-F-]{32,36}$")


class SyncError(Exception):
    """Un échec expliqué en clair. `retry` : ça vaut la peine de réessayer ; `after` : délai demandé par le site."""

    def __init__(self, message: str, status: int | None = None, retry: bool = False, after: float | None = None,
                 kind: str = ""):
        super().__init__(message)
        self.status, self.retry, self.after, self.kind = status, retry, after, kind


# ---------------------------------------------------------------- connexion
def parse_code(code: str) -> tuple[str, str]:
    """« https://hôte[:port]#jd_… » → (adresse du site, jeton). Le code n'est jamais recopié dans l'erreur."""
    wrong = "Ce n'est pas un code de connexion. Copie-le en entier : il commence par https:// et contient « #jd_ »."
    text = "".join(str(code or "").split())
    address, sep, token = text.partition("#")
    if not sep or not TOKEN_RE.match(token):
        raise SyncError(wrong)
    return _address(address, wrong, "ton code circulerait"), token


def site_address(text: str) -> str:
    """« mon-site.exemple » ou « https://mon-site.exemple/ » → l'adresse du site, sans rien derrière."""
    text = "".join(str(text or "").split())
    if text and "://" not in text:              # sur cet ordinateur, un site d'essai n'a pas de certificat
        text = ("http://" if text.partition("/")[0].partition(":")[0].lower() in LOCAL_HOSTS else "https://") + text
    return _address(text, "Ce n'est pas l'adresse d'un site. Recopie-la telle que ton navigateur l'affiche, par exemple "
                          "https://mon-site.fr", "ta connexion circulerait")


def _address(address: str, wrong: str, what: str) -> str:
    """Seulement https (ou cet ordinateur), un nom d'hôte et un port : ni compte, ni chemin, ni question."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        raise SyncError(wrong) from None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("https", "http") or not HOST_RE.match(host) or parts.username is not None \
            or parts.password is not None or parts.path not in ("", "/") or parts.query or parts.fragment:
        raise SyncError(wrong)
    if parts.scheme == "http" and host not in LOCAL_HOSTS:
        raise SyncError("L'adresse du site doit commencer par https:// : sans ça, %s en clair." % what)
    return "%s://%s%s" % (parts.scheme, host, ":%d" % port if port else "")


def site_path() -> str:
    return os.path.join(settings.app_dir(), "site.json")


def load_site() -> dict | None:
    data = settings.read_json(site_path())
    if not isinstance(data, dict):
        return None
    try:
        url, token = parse_code("%s#%s" % (data.get("url"), data.get("token")))
    except SyncError:
        return None
    return dict(data, url=url, token=token)


def save_site(data: dict) -> None:
    """Écrit site.json, lisible seulement par le compte qui lance l'appli (0600), dès sa création."""
    tmp = site_path() + ".tmp"
    try:
        os.remove(tmp)                          # un reste d'une écriture interrompue garderait ses anciens droits
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, site_path())


def host_of(url: str) -> str:
    return urlsplit(url).netloc


def is_local(url: str) -> bool:
    return (urlsplit(url).hostname or "") in LOCAL_HOSTS


def clean_text(text, token: str | None = None, limit: int = 200) -> str:
    """Un texte venu d'ailleurs (réponse du site, erreur système), sans jeton ni caractère de contrôle."""
    text = str(text or "")
    if token:
        text = text.replace(token, "…")
    text = ANY_TOKEN_RE.sub("…", text)
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.split())[:limit]


# ----------------------------------------------------------------- requêtes
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Une redirection n'est jamais suivie : le jeton ne doit pas partir vers une autre adresse."""

    def redirect_request(self, *args, **kwargs):
        return None


def _opener(url: str) -> urllib.request.OpenerDirector:
    handlers: list = [_NoRedirect()]
    if is_local(url):
        handlers.append(urllib.request.ProxyHandler({}))        # jamais de proxy pour une adresse locale
    if url.startswith("https:"):
        context = ddragon._context()
        extra = settings.load_config().get("site_ca")
        if extra:
            try:
                context.load_verify_locations(cafile=os.path.expanduser(str(extra)))
            except (OSError, ssl.SSLError):
                raise SyncError("Le certificat indiqué par « site_ca » dans config.json est introuvable ou "
                                "illisible.") from None
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers)


def _read(resp, limit: int, deadline: float) -> bytes:
    out, size = [], 0
    while True:
        if time.monotonic() > deadline:
            raise socket.timeout("trop long")
        chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
        if not chunk:
            if getattr(resp, "length", None):    # la ligne s'est coupée au milieu de la réponse : ce n'est pas un refus
                raise http.client.IncompleteRead(b"", resp.length)
            return b"".join(out)
        size += len(chunk)
        if size > limit:
            raise SyncError("Le site a renvoyé une réponse trop longue. Vérifie que l'adresse est bien celle de ton "
                            "site Jungle Diff.")
        out.append(chunk)


def _answer_error(resp) -> tuple[str, bool]:
    """(ce que le site a écrit, le site trouve-t-il cette appli trop ancienne ?)"""
    try:
        data = json.loads(_read(resp, 65536, time.monotonic() + PING_TIMEOUT).decode("utf-8"))
        said = str(data.get("error") or "") if isinstance(data, dict) else ""
        return said, "trop ancien" in said or isinstance(data, dict) and data.get("code") == OLD_APP
    except Exception:
        return "", False


def _http_error(e: urllib.error.HTTPError, token: str) -> SyncError:
    status = e.code
    said, old = _answer_error(e)
    said = clean_text(said, token)
    if status == 426 or old and 400 <= status < 500:
        return SyncError("Le site demande une version plus récente de l'appli. Mets-la à jour, puis renvoie la partie.",
                         status, kind=OLD_APP)
    if 300 <= status < 400:
        return SyncError("Le site renvoie vers une autre adresse. Ouvre-le dans ton navigateur, puis relie cet ordinateur "
                         "à nouveau avec l'adresse qui s'affiche.", status)
    if status == 401:
        return SyncError("Le site ne reconnaît plus ton code de connexion (il a peut-être été révoqué). Crée un "
                         "nouveau code sur le site et colle-le ici.", status, kind="refused")
    if status == 413:
        return SyncError("Le site n'a pas pris cette partie : %s" % (said or "elle est trop lourde pour lui."), status)
    if status == 403 and said:                  # compte pas encore prêt : c'est à toi d'agir sur le site
        return SyncError(said, status, kind="account")
    if status == 429 or status == 408:
        try:
            after = max(1.0, min(RETRY_AFTER_MAX, float(e.headers.get("Retry-After"))))
        except (TypeError, ValueError):         # absent, ou donné sous forme de date
            after = None
        return SyncError("Le site a reçu trop d'envois d'un coup : l'appli réessaie un peu plus tard.", status,
                         retry=True, after=after)
    if status in (400, 415, 422):
        return SyncError("Le site a refusé cette partie%s. Si l'appli vient d'être mise à jour, mets aussi le site à "
                         "jour." % (" : " + said.rstrip(".") if said else ""), status)
    if status >= 500:
        return SyncError("Le site a rencontré une erreur (code %d). Regarde s'il tourne correctement, puis réessaie."
                         % status, status, retry=True)
    return SyncError("Cette adresse ne répond pas comme un site Jungle Diff (code %d). Vérifie l'adresse, ou crée un "
                     "nouveau code." % status, status)


def request(site: dict, method: str, path: str, body: bytes | None = None, timeout: float = PING_TIMEOUT,
            packed: bool = True) -> dict:
    """Une requête au site, réponse JSON. Toute erreur ressort en SyncError, sans jamais citer le jeton.

    Sans jeton dans `site`, rien n'est présenté au site (demande pour relier cet ordinateur). `packed` : corps en gzip."""
    url, token = site["url"], site.get("token")
    req = urllib.request.Request(url + path, data=body, method=method, headers={
        "User-Agent": "JungleDiff/" + __version__, "Accept": "application/json"})
    if token:
        req.add_unredirected_header("Authorization", "Bearer " + token)
    if body is not None:
        req.add_header("Content-Type", "application/json")
        if packed:
            req.add_header("Content-Encoding", "gzip")
    down = "Je n'arrive pas à joindre le site. Vérifie qu'il est allumé et que ce Mac est connecté au bon réseau."
    try:
        with _opener(url).open(req, timeout=timeout) as resp:
            raw = _read(resp, MAX_ANSWER, time.monotonic() + timeout)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError
        return data
    except SyncError:
        raise
    except urllib.error.HTTPError as e:
        try:
            raise _http_error(e, token) from None
        finally:
            e.close()
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise SyncError("Le certificat du site n'est pas reconnu : rien n'a été envoyé. Vérifie l'adresse et le "
                            "certificat HTTPS du site.") from None
        raise SyncError(down, retry=True) from None
    except (OSError, http.client.HTTPException):
        raise SyncError(down, retry=True) from None
    except ValueError:                          # du HTML, une page de connexion d'un autre outil…
        raise SyncError("Cette adresse ne répond pas comme un site Jungle Diff. Vérifie l'adresse, ou crée un nouveau "
                        "code.") from None


def ping(site: dict) -> dict:
    data = request(site, "GET", "/api/v1/ping")
    if data.get("ok") is not True or data.get("site") != "Jungle Diff":
        raise SyncError("Cette adresse ne répond pas comme un site Jungle Diff. Vérifie l'adresse, ou crée un nouveau "
                        "code.")
    return data


def unlink(site: dict) -> bool:
    """Demande au site de retirer cet ordinateur. À part : chercher l'adresse d'un site éteint peut prendre plus longtemps
    que le délai d'une requête."""
    done = []

    def ask() -> None:
        try:
            done.append(request(site, "POST", "/api/v1/delier", b"{}", UNLINK_S, packed=False).get("ok") is True)
        except SyncError as e:
            done.append(e.status == 401)        # il ne connaît déjà plus ce jeton
    thread = threading.Thread(target=ask, name="delier", daemon=True)
    thread.start()
    thread.join(UNLINK_S)
    return done == [True]


# ----------------------------------------------------------------- empreinte
def content_key(meta: dict) -> str:
    """Change dès que la partie est relue, complétée, ou racontée du point de vue d'un autre joueur."""
    summary = meta.get("summary") or {}
    raw = json.dumps([releve.FORMAT, meta.get("processed"), summary.get("champion"), summary.get("team")])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def me_known(meta: dict) -> bool:
    return any(isinstance(p, dict) and p.get("me") for p in meta.get("players") or [])


# ------------------------------------------------------------ file d'attente
#: états d'un débrief que « Tout envoyer » fait partir
TO_SEND = ("new", "changed", "error")


class Outbox:
    """Les débriefs à envoyer, l'un après l'autre, en tâche de fond.

    `host` fournit ce que l'appli sait faire : session_dir(sid), portrait(sid, champion), busy(sid) (capture ou
    analyse en cours). `small` : la petite appli, qui n'a que ça à faire. Tout part, même quand on ne sait pas quel
    joueur tu es : ça se choisit sur le site.
    """

    def __init__(self, host, demo: bool = False, small: bool = False):
        self.host, self.demo, self.small = host, demo, small
        self._cond = threading.Condition()
        self._queue: list[str] = []
        self._current: str | None = None
        self._tries: dict[str, int] = {}
        self._resume = 0.0                      # pas d'envoi avant cet instant (le site ne répond pas)
        self._error: str | None = None
        self._kind = ""                         # d'où vient cette erreur : voir trouble()
        self._thread: threading.Thread | None = None
        self._site_lock = threading.Lock()

    # -- connexion
    def connect(self, code: str, still=lambda: True) -> dict:
        """`still` : est-ce toujours voulu ? Demandé une fois que le site a répondu, ce qui peut prendre du temps."""
        try:
            url, token = parse_code(code)
            site = {"url": url, "token": token}
            who = ping(site)
        except SyncError as e:
            return {"ok": False, "error": str(e), "retry": e.retry, "kind": e.kind}
        if not still():
            return {"ok": False, "error": "Abandonné : rien n'est relié."}
        site.update({"user": clean_text(who.get("user"), token, 60), "device": clean_text(who.get("device"), token, 60),
                     "auto": True, "connected_at": time.time(), "last_sent": None})
        with self._site_lock:
            moved = (load_site() or site)["url"] != url
            save_site(site)
        if moved:                               # ce qui attendait était demandé pour l'autre site
            self._drop_queue()
        with self._cond:
            self._error, self._kind, self._resume = None, "", 0.0
            self._tries.clear()
        self._reconcile(site)
        self.resume()
        return {"ok": True, "site": self.state(), "to_send": self.to_send()}

    def to_send(self) -> int:
        """Nombre de débriefs déjà faits qui ne sont pas encore sur le site."""
        return sum(1 for info in self.view(self._metas()).values() if info["state"] in TO_SEND)

    def disconnect(self) -> dict:
        """Oublie le site ici d'abord, puis lui demande de retirer cet ordinateur. `told` : il l'a fait (vrai s'il n'y avait
        rien à retirer). Un site muet ou trop ancien ne bloque rien : le jeton est déjà effacé d'ici."""
        site = load_site()
        with self._site_lock:
            for path in (site_path(), site_path() + ".tmp"):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
        self._drop_queue()
        return {"ok": True, "site": self.state(), "told": site is None or unlink(site)}

    def _drop_queue(self) -> None:
        with self._cond:
            waiting, self._queue = self._queue, []
            self._error, self._kind, self._resume = None, "", 0.0
            self._cond.notify_all()
        for sid in waiting:
            self._note(sid, pending=False)

    def _wanted(self, sid: str) -> dict | None:
        """Le site relié, si c'est bien vers lui que cet envoi a été demandé."""
        site = load_site()
        return site if site and self._record(sid).get("site") == site["url"] else None

    def set_auto(self, on: bool) -> dict:
        if not self._update_site(auto=bool(on)):
            return {"ok": False, "error": "Aucun site n'est connecté."}
        return {"ok": True, "site": self.state()}

    def _update_site(self, **changes) -> bool:
        with self._site_lock:
            site = load_site()
            if not site:
                return False
            save_site(dict(site, **changes))
            return True

    def state(self) -> dict:
        """Ce que l'interface peut voir : jamais le jeton."""
        site = load_site()
        if not site:
            return {"connected": False}
        with self._cond:
            waiting = len(self._queue) + (1 if self._current else 0)
            pause = self._resume - time.monotonic()
            return {"connected": True, "host": host_of(site["url"]), "url": site["url"], "user": site.get("user"),
                    "device": site.get("device"), "auto": bool(site.get("auto")), "last_sent": site.get("last_sent"),
                    "waiting": waiting, "error": self._error,
                    "retry_in": int(pause) + 1 if waiting and pause > 0 else None}

    def trouble(self) -> str | None:
        """Ce qui empêche les envois : « refused » (compte délié), « account » (compte à compléter), « plugin_old » (appli
        trop ancienne), « down » (site injoignable), « other » (cette partie-là) ; None si tout va bien."""
        with self._cond:
            return (self._kind or "other") if self._error else None

    def message(self) -> str | None:
        with self._cond:
            return self._error

    def there(self, timeout: float = PING_TIMEOUT) -> dict[str, str] | None:
        """Les parties que le site a déjà : empreinte → adresse. None s'il n'a pas répondu ; le problème est alors noté
        s'il demande que tu fasses quelque chose."""
        site = load_site()
        if not site:
            return None
        try:
            games = request(site, "GET", "/api/v1/games", timeout=timeout).get("games")
        except SyncError as e:
            if e.kind in STOPS:
                with self._cond:
                    self._error, self._kind = str(e), e.kind
            return None
        with self._cond:                        # il répond et reconnaît cet ordinateur : ce n'est plus le problème
            if self._kind in STOPS and self._kind != OLD_APP:
                self._error, self._kind = None, ""
        return {str(g["uid"]): "%s/#/d/%s" % (site["url"], g["id"]) for g in games or []
                if isinstance(g, dict) and g.get("uid") and UUID_RE.match(str(g.get("id") or ""))} \
            if isinstance(games, list) else None

    def left(self) -> list[str]:
        """Les parties demandées qui ne sont pas encore arrivées, y compris celles qu'on a cessé d'essayer d'envoyer."""
        site = load_site()
        return [sid for sid in self._metas() for rec in [self._record(sid)]
                if site and rec.get("pending") and rec.get("site") == site["url"]]

    # -- suivi de chaque débrief
    def _record(self, sid: str) -> dict:
        d = self.host.session_dir(sid)
        data = settings.read_json(os.path.join(d, "sent.json")) if d else None
        return data if isinstance(data, dict) else {}

    def _note(self, sid: str, **changes) -> None:
        d = self.host.session_dir(sid)
        if not d:
            return
        try:
            settings.write_json(os.path.join(d, "sent.json"), dict(self._record(sid), **changes))
        except OSError:
            pass

    def allowed(self, meta: dict, site: dict) -> bool:
        """Une partie simulée ne part jamais, sauf en mode test vers un site qui tourne sur ce Mac."""
        return not meta.get("simulated") or (self.demo and is_local(site["url"]))

    def _ready(self, meta: dict) -> bool:
        return self.small or me_known(meta)

    def view(self, metas: dict[str, dict]) -> dict[str, dict | None]:
        """État d'envoi de chaque débrief. `metas` : identifiant → meta.json, les plus récents d'abord."""
        site = load_site()
        out: dict[str, dict | None] = {}
        if not site:
            return out
        with self._cond:
            queue, current = list(self._queue), self._current
        newest: set[str] = set()
        for sid, meta in metas.items():
            if meta.get("status") != "done" or not self.allowed(meta, site):
                continue
            rec = self._record(sid)
            rec = rec if rec.get("site") in (None, site["url"]) else {}
            uid = uid_for(sid, meta)
            info = {"sent_at": rec.get("sent_at"), "error": rec.get("error"),
                    "url": site["url"] + "/#/d/" + rec["id"] if UUID_RE.match(str(rec.get("id") or "")) else None}
            if sid == current:
                info["state"] = "sending"
            elif sid in queue:
                info["state"] = "waiting"
            elif not self._ready(meta):
                info["state"] = "no_me"
            elif uid in newest:
                info["state"] = "older"         # partie capturée à nouveau depuis : c'est l'autre débrief qui compte
            elif rec.get("error"):
                info["state"] = "error"
            elif rec.get("sent_at"):
                info["state"] = "sent" if rec.get("key") == content_key(meta) else "changed"
            else:
                info["state"] = "new"
            if self._ready(meta):
                newest.add(uid)
            out[sid] = info
        return out

    # -- demandes
    def _metas(self) -> dict[str, dict]:
        out = {}
        for name in sorted(os.listdir(settings.sessions_dir()), reverse=True):
            d = self.host.session_dir(name)
            meta = settings.read_json(os.path.join(d, "meta.json")) if d else None
            if isinstance(meta, dict):
                out[name] = meta
        return out

    def _reconcile(self, site: dict, strict: bool = False) -> None:
        """Compare avec ce que le site a vraiment : une partie effacée là-bas redevient « pas encore envoyée »."""
        try:
            games = request(site, "GET", "/api/v1/games").get("games")
        except SyncError:
            if strict:
                raise
            return
        there = {g.get("uid"): g for g in games or [] if isinstance(g, dict)} if isinstance(games, list) else None
        if there is None:
            return
        for sid, meta in self._metas().items():
            rec = self._record(sid)
            if rec.get("sent_at") and rec.get("site") == site["url"] and uid_for(sid, meta) not in there:
                self._note(sid, sent_at=None, id=None, key=None)

    def send(self, sid: str) -> dict:
        site = load_site()
        d = self.host.session_dir(sid)
        meta = settings.read_json(os.path.join(d, "meta.json")) if d else None
        if not isinstance(meta, dict):
            return {"ok": False, "error": "Partie introuvable."}
        if not site:
            return {"ok": False, "error": "Aucun site n'est connecté : colle ton code de connexion sur l'accueil."}
        if meta.get("status") != "done":
            return {"ok": False, "error": "Cette capture n'est pas prête à partir : l'analyse n'est pas finie."}
        if not self.allowed(meta, site):
            return {"ok": False, "error": "Une partie simulée ne part pas sur le site."}
        if not self._ready(meta):
            return {"ok": False, "error": "Choisis d'abord ton joueur dans cette partie."}
        if self._superseded(sid, meta):
            return {"ok": False, "error": "Tu as capturé cette partie à nouveau depuis : envoie la dernière "
                                          "capture."}
        self._enqueue([sid], now=True)
        return {"ok": True, "queued": 1}

    def send_all(self) -> dict:
        """Tout ce qui manque au site et ce qui a changé, y compris ce qui était parti dans un ancien format."""
        site = load_site()
        if not site:
            return {"ok": False, "error": "Aucun site n'est connecté : colle ton code de connexion sur l'accueil."}
        try:
            self._reconcile(site, strict=True)
        except SyncError as e:
            return {"ok": False, "error": str(e)}
        metas = self._metas()
        view = self.view(metas)
        todo, no_me = [], 0
        for sid, info in view.items():
            if info["state"] == "no_me":
                no_me += 1
            elif info["state"] in TO_SEND:
                todo.append(sid)
        self._enqueue(sorted(todo), now=True)
        return {"ok": True, "queued": len(todo), "no_me": no_me}

    def _superseded(self, sid: str, meta: dict) -> bool:
        """La même partie a-t-elle un débrief plus récent ? Le site n'en garde qu'un par partie."""
        uid = uid_for(sid, meta)
        return any(name > sid and m.get("status") == "done" and self._ready(m) and uid_for(name, m) == uid
                   for name, m in self._metas().items())

    def after_analysis(self, sid: str) -> None:
        """Une analyse vient d'aboutir : elle part toute seule si l'envoi automatique est activé."""
        site, d = load_site(), self.host.session_dir(sid)
        if not site or not self._auto(site) or not d:
            return
        meta = settings.read_json(os.path.join(d, "meta.json"))
        if isinstance(meta, dict) and self.allowed(meta, site) and self._ready(meta) and not self._superseded(sid, meta):
            self._enqueue([sid])

    def on_its_way(self, sid: str) -> bool:
        """Cette partie attend son tour, est en train de partir, ou est déjà arrivée."""
        site, rec = load_site(), self._record(sid)
        return bool(site and rec.get("site") == site["url"] and (rec.get("pending") or rec.get("sent_at")))

    def resume(self) -> None:
        """Au démarrage : reprend les envois interrompus par la fermeture de l'appli."""
        site = load_site()
        if not site or not self._auto(site):
            return
        for sid in reversed(self.left()):
            self.after_analysis(sid)

    def _auto(self, site: dict) -> bool:
        return self.small or bool(site.get("auto"))

    def _enqueue(self, sids: list[str], now: bool = False) -> None:
        if not sids:
            return
        site = load_site()
        for sid in sids:
            old = self._record(sid)
            fresh = {} if old.get("site") == (site or {}).get("url") else {"sent_at": None, "id": None, "key": None}
            self._note(sid, pending=True, error=None, site=(site or {}).get("url"), **fresh)
        with self._cond:
            if now:
                self._resume, self._error, self._kind = 0.0, None, ""
            for sid in sids:
                self._tries.pop(sid, None)
                if sid not in self._queue:
                    self._queue.append(sid)
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="outbox", daemon=True)
                self._thread.start()
            self._cond.notify_all()

    def idle(self) -> bool:
        with self._cond:
            return not self._queue and self._current is None

    # -- envoi
    def _run(self) -> None:
        while True:
            with self._cond:
                while True:
                    pause = self._resume - time.monotonic()
                    if self._queue and pause <= 0:
                        break
                    self._cond.wait(pause if self._queue else None)
                sid = self._queue.pop(0)
                self._current = sid
            try:
                error = self._deliver(sid)
            except SyncError as e:
                error = e
            except Exception as e:              # une donnée inattendue ne doit pas arrêter la file
                error = SyncError("Cette partie n'a pas pu être préparée pour l'envoi (%s)." % type(e).__name__)
            self._settle(sid, error)

    def _deliver(self, sid: str) -> SyncError | None:
        while self.host.busy(sid):              # une analyse est en cours : on enverra son résultat
            time.sleep(0.2)
        site, d = self._wanted(sid), self.host.session_dir(sid)
        if not site or not d:
            return None
        # L'empreinte est prise avant de lire : si la partie change pendant l'envoi, elle repartira.
        key = content_key(settings.read_json(os.path.join(d, "meta.json"), {}) or {})
        try:
            doc = releve.write(sid, d, pipeline.game_tables, lambda champion: self.host.portrait(sid, champion))
            body = releve.pack(doc, releve.names_of(d, settings.load_config().get("me")))
        except releve.ReleveError as e:
            raise SyncError(str(e)) from None
        if doc["simulated"] and not self.allowed({"simulated": True}, site):
            raise SyncError("Une partie simulée ne part pas sur le site.")
        try:
            answer = request(site, "POST", "/api/v1/games", body, SEND_TIMEOUT)
        except SyncError as e:
            if e.retry and e.status is None:    # un refus donné avant la fin de l'envoi ressemble à une coupure
                ping(site)                      # le site répond-il, et reconnaît-il le code ?
            raise
        if answer.get("ok") is not True or not UUID_RE.match(str(answer.get("id") or "")):
            raise SyncError("Cette adresse ne répond pas comme un site Jungle Diff. Vérifie l'adresse, ou crée un "
                            "nouveau code.")
        now = time.time()
        self._note(sid, site=site["url"], uid=doc["uid"], id=str(answer["id"]), key=key, sent_at=now, error=None,
                   pending=False)
        self._update_site(last_sent=now)
        settings.session_log(d)("Partie envoyée au site.")
        return None

    def _settle(self, sid: str, error: SyncError | None) -> None:
        """Range le résultat d'un envoi : réussi, à retenter plus tard, ou abandonné avec la raison."""
        failed: list[tuple[str, bool]] = []     # (débrief, à reprendre au prochain lancement)
        with self._cond:
            self._current = None
            if error is None:
                self._tries.pop(sid, None)
                if not self._queue:
                    self._error, self._kind = None, ""
            else:
                self._error = str(error)
                self._kind = error.kind or ("down" if error.retry else "")
                # Le site qui demande d'attendre n'est pas en panne : ça ne compte pas comme un essai raté.
                tries = self._tries[sid] = self._tries.get(sid, 0) + (0 if error.status == 429 else 1)
                if not self._wanted(sid):       # déconnexion, ou autre site, pendant l'envoi
                    self._error, self._kind, failed = None, "", []
                elif error.retry and tries <= len(RETRY_S):
                    self._resume = time.monotonic() + (error.after or RETRY_S[max(0, tries - 1)])
                    if sid not in self._queue:
                        self._queue.append(sid)
                elif error.kind in STOPS or (error.retry and error.status is None):
                    # Code refusé, ou site injoignable : les suivants échoueraient de la même façon.
                    failed = [(s, True) for s in [sid] + [q for q in self._queue if q != sid]]
                    self._queue = []
                else:
                    # Le site répond mais va mal : à reprendre plus tard. Il refuse cette partie : non.
                    failed = [(sid, error.retry)]
                for s, _again in failed:
                    self._tries.pop(s, None)
        for s, again in failed:
            self._note(s, error=str(error), pending=again)
