"""Envoi des débriefs vers ton site.

Le Mac analyse, le site garde et affiche. Ce qui part : le débrief, les trajets, le fond de carte et les portraits des
champions. Ce qui ne part jamais : les images filmées, la capture d'écran et les pseudos (ni le tien, ni les autres).
Le code de connexion est rangé dans site.json, lisible par toi seul ; il n'est repris ni dans l'état de l'appli,
ni dans le journal, ni dans le fichier de diagnostic, ni dans un message d'erreur.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import http.client
import json
import math
import os
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import __version__, ddragon, rofl, rules, settings

FORMAT = 1
MAX_GZIP = 4_000_000                    # limites du site : au-delà, il refuserait la partie
MAX_JSON = 24_000_000
MAX_MAP = 400_000
MAX_PORTRAIT = 100_000
MAX_PORTRAITS = 10
PING_TIMEOUT = 10.0
SEND_TIMEOUT = 90.0
MAX_ANSWER = 4_000_000
RETRY_S = (5.0, 30.0, 120.0, 600.0)     # délais avant de réessayer quand le site ne répond pas
RETRY_AFTER_MAX = 3600.0
LOCAL_HOSTS = ("localhost", "127.0.0.1")

TOKEN_RE = re.compile(r"^jd_[A-Za-z0-9_-]{43}$")
ANY_TOKEN_RE = re.compile(r"jd_[A-Za-z0-9_-]{8,}")
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
CHAMPION_RE = re.compile(r"^[A-Za-z0-9]{1,30}$")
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
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        raise SyncError(wrong) from None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("https", "http") or not HOST_RE.match(host) or parts.username is not None \
            or parts.password is not None or parts.path not in ("", "/") or parts.query:
        raise SyncError(wrong)
    if parts.scheme == "http" and host not in LOCAL_HOSTS:
        raise SyncError("L'adresse du site doit commencer par https:// : sans ça, ton code circulerait en clair.")
    return "%s://%s%s" % (parts.scheme, host, ":%d" % port if port else ""), token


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
            return b"".join(out)
        size += len(chunk)
        if size > limit:
            raise SyncError("Le site a renvoyé une réponse trop longue. Vérifie que l'adresse est bien celle de ton "
                            "site Jungle Diff.")
        out.append(chunk)


def _answer_error(resp) -> str:
    try:
        data = json.loads(_read(resp, 65536, time.monotonic() + PING_TIMEOUT).decode("utf-8"))
        return str(data.get("error") or "") if isinstance(data, dict) else ""
    except Exception:
        return ""


def _http_error(e: urllib.error.HTTPError, token: str) -> SyncError:
    status, said = e.code, clean_text(_answer_error(e), token)
    if 300 <= status < 400:
        return SyncError("Le site renvoie vers une autre adresse. Crée un nouveau code de connexion depuis son adresse "
                         "définitive et colle-le ici.", status)
    if status == 401:
        return SyncError("Le site ne reconnaît plus ton code de connexion (il a peut-être été révoqué). Crée un "
                         "nouveau code sur le site et colle-le ici.", status, kind="refused")
    if status == 413:
        return SyncError("Le site n'a pas pris cette partie : %s" % (said or "elle est trop lourde pour lui."), status)
    if status == 403 and said:                  # compte pas encore prêt : c'est à toi d'agir sur le site
        return SyncError(said, status, kind="refused")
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


def request(site: dict, method: str, path: str, body: bytes | None = None, timeout: float = PING_TIMEOUT) -> dict:
    """Une requête au site, réponse JSON. Toute erreur ressort en SyncError, sans jamais citer le jeton."""
    url, token = site["url"], site["token"]
    req = urllib.request.Request(url + path, data=body, method=method, headers={
        "User-Agent": "JungleDiff/" + __version__, "Accept": "application/json"})
    req.add_unredirected_header("Authorization", "Bearer " + token)
    if body is not None:
        req.add_header("Content-Type", "application/json")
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


# ------------------------------------------------------------------ pseudos
#: champs qui désignent une personne (minuscules, sans « _ ») : ils ne partent jamais
IDENTITY = {"riotid", "riotidgamename", "riotidtagline", "gamename", "tagline", "tag", "summonername", "summonerid",
            "puuid", "accountid", "currentaccountid", "playername", "killername", "victimname", "recipient", "acer",
            "pseudo", "nickname", "username", "email", "path", "file"}
CHAMPION_FIELDS = {"killer", "victim"}
#: noms de champs et valeurs fixes du débrief. Un pseudo identique à l'un de ces mots ne peut pas être reconnu dans un
#: texte ; il reste retiré de tous les champs faits pour un pseudo.
WORDS = frozenset("""
a absent_far absent_near adc adc_deaths against agency alive allies allies_near alone always answer app_version approx
assisters assists atakhan avant away b bad baron barons base base_blue base_red best better blue blue_blue blue_gromp
blue_krugs blue_raptors blue_red blue_wolves boots boots_done bot bottom buff building buildings calibration camp
camp_team camps case cc cc_time chain chains champion champion_name champions checkpoints choice clear client closest
comeback complete completed conclusion confidence consumable control_wards cost count counter counts cs csm damage
damage_champions damage_magic damage_objectives damage_physical damage_share damage_taken damage_total damage_true
damage_turrets dead dead_approx dead_s dead_share death deaths deaths_alone deaths_exact deaths_first deaths_list
deaths_tower detection_warnings diameter died died_first dist dpm dragon dragons duel duels duos dur early economy
elder empty end end_side enemies enemies_near enemy epic epics even events evidence exact exact_deaths facts farm fight
final final_stats findings first first_clear first_item focus for frames full gain gank ganks gold gold_14 gold_end
gold_series gold_share gold_spent good gpm groups headline heal_team herald hero heroes horde id inconnu inf info
inhibiteurs invade item items items_value jungle jungle_blue_bot jungle_blue_top jungle_cs jungle_cs_enemy
jungle_cs_own jungle_red_bot jungle_red_top junglers kda key keys killer kills kind kp label lane lanes lead length
level limits lines lineup live live_items looking lost marks me mid middle milestones minimap minions mirror mitigated
moment moments multikill name near never next nom none notes objective objectives objectives_stolen other own own_bot
own_top partie peu phases pistes place players po points position present protect purchases quality question recalls
red red_blue red_gromp red_krugs red_raptors red_red red_wolves ref ring_radius ring_seen rival river river_bot
river_top rofl role role_label roles route rows s scenario scoreboard scuttle scuttle_bot scuttle_top second
second_item seconds sector sectors seen share shared shield_team side side_share sides simulation source sources
start_side step stolen story sub subtype summary support support_away support_dead support_there swing t t0 t1 t_end
t_in t_out t_start tags taken tally team team_gold team_kills team_of teams text texte them throw time_dead times
times_a times_b title toi took_part top total totals tourelles tower towers tried trinket trips turn type typical unit
unknown unspent until us utility v verdict views vision visits vpm waits wards wards_killed wards_placed warnings whole
why win won worst x y you zone zone_ids zone_seq zones_8 zones_all zones_early zoom
format uid order meta analysis tracks map portraits jungler cancelled captured done
depends low low_t peak peak_t respawn xp auto manual created captured_until game_version sample_dt speed mode
simulated still_spans verified ambiguous joueur
adc_ahead adc_apart aim avoided behind both caution counts covered dive engage excused fights front gank hard headline lost melt missing mix note open outnumbered plain
profile protect range rows sign state support_ahead window
""".split())
_words: frozenset | None = None


def _vocabulary() -> frozenset:
    """Les mots de l'appli : ceux ci-dessus et tous ceux de la page des règles."""
    global _words
    if _words is None:
        found = set(WORDS)
        for sentence in _strings(rules.build()):
            found.update(w.casefold() for w in re.findall(r"\w+", sentence))
        _words = frozenset(found)
    return _words


def _strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)
    elif isinstance(obj, str):
        yield obj


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _flat(key) -> str:
    return str(key).replace("_", "").lower()


def _is_player(obj: dict) -> bool:
    return any(_flat(k) in ("champion", "championname", "championid", "team", "teamid", "position", "riotid")
               for k in obj)


def collect_names(*docs) -> set[str]:
    """Tous les pseudos cités dans ces fichiers, d'après les champs qui servent à ça."""
    out: set[str] = set()

    def add(value) -> None:
        if isinstance(value, str) and value.strip():
            out.add(_nfc(value.strip()))

    def walk(obj) -> None:
        if isinstance(obj, dict):
            player = _is_player(obj)
            flat = {_flat(k): v for k, v in obj.items()}
            for name, tag in (("gamename", "tagline"), ("riotidgamename", "riotidtagline")):
                if isinstance(flat.get(name), str) and isinstance(flat.get(tag), str) and flat[tag].strip():
                    add("%s#%s" % (flat[name].strip(), flat[tag].strip()))
            for k, v in obj.items():
                key = _flat(k)
                if key in ("riotid", "riotidgamename", "gamename", "summonername", "playername", "killername",
                           "victimname", "recipient", "acer", "pseudo", "nickname", "me") or (key == "name" and player):
                    add(v)
                elif key == "assisters" and isinstance(v, list):
                    for n in v:
                        add(n)
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
    for doc in docs:
        walk(doc)
    return out


class Anonymizer:
    """Retire les pseudos d'un débrief : les champs faits pour ça disparaissent, le reste est relu mot à mot."""

    def __init__(self, names, champions):
        self.champions = {str(c) for c in champions if c}
        safe = {c.casefold() for c in self.champions} | _vocabulary()
        self.exact, free = set(), set()
        for full in names:
            full = _nfc(str(full)).strip()
            short = full.split("#")[0].strip()
            for n in {full, short, "".join(full.split()), "".join(short.split())}:
                if not n or n.casefold() in safe:
                    continue
                self.exact.add(n.casefold())
                # Trois lettres toutes simples (« Moi ») : dans une phrase, ce serait aussi un mot ordinaire.
                if "#" in n or len(n) >= 4 or any(ord(c) > 127 or c.isdigit() for c in n):
                    free.add(n)
        ordered = sorted(free, key=lambda n: (-len(n), n))
        # « Nom#TAG » est reconnu même collé à autre chose ; un nom seul, en mot entier.
        self.pattern = re.compile("|".join(re.escape(n) if "#" in n else r"(?<!\w)%s(?!\w)" % re.escape(n)
                                           for n in ordered), re.IGNORECASE) if ordered else None

    def text(self, value: str) -> str:
        value = _nfc(value)
        if value.strip().casefold() in self.exact:
            return "un joueur"
        return self.pattern.sub("un joueur", value) if self.pattern else value

    def names_in(self, value: str) -> bool:
        return self.text(value) != _nfc(value)

    def walk(self, obj, in_items: bool = False):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                key, flat = str(k), _flat(k)
                if flat in IDENTITY or self.names_in(key) or (flat == "me" and isinstance(v, str)):
                    continue
                if flat == "name" and not (in_items and not _is_player(obj)):
                    continue                    # seul un objet du jeu garde son nom
                if flat in CHAMPION_FIELDS and v is not None and v not in self.champions:
                    v = None
                if flat == "assisters":
                    v = [a for a in v if a in self.champions] if isinstance(v, list) else []
                out[key] = self.walk(v, in_items or flat == "items")
            return out
        if isinstance(obj, (list, tuple)):
            return [self.walk(v, in_items) for v in obj]
        if isinstance(obj, str):
            return self.text(obj)
        if isinstance(obj, float) and not math.isfinite(obj):
            return None
        return obj if obj is None or isinstance(obj, (bool, int, float)) else None


# ------------------------------------------------------------------- paquet
META_FIELDS = ("created", "app_version", "length", "captured_until", "game_version", "sample_dt", "speed", "mode",
               "simulated")
SUMMARY_FIELDS = ("length", "team", "jungler", "quality", "champion", "champion_name", "win", "kills", "deaths",
                  "assists")
ANALYSIS_FIELDS = ("app_version", "calibration", "deaths", "detection_warnings", "economy", "economy_error",
                   "exact_deaths", "final_stats", "frames", "id", "junglers", "length", "lineup", "lineup_error", "me",
                   "objectives", "players", "scoreboard", "scoreboard_error", "seen", "sources", "story", "story_error",
                   "team_of", "teams", "warnings", "zone_ids")


def game_number(meta: dict) -> int | None:
    """Numéro de la partie chez Riot ; aucun pour une partie simulée (le sien est inventé)."""
    if meta.get("simulated"):
        return None
    replay = meta.get("replay") if isinstance(meta.get("replay"), dict) else {}
    number = replay.get("game_id") or rofl.game_id_from_name(str(replay.get("file") or ""))
    try:
        return int(number) if number else None
    except (TypeError, ValueError):
        return None


def uid_for(sid: str, meta: dict) -> str:
    return hashlib.sha256(("jungle-diff:%s" % (game_number(meta) or sid)).encode("utf-8")).hexdigest()


def content_key(meta: dict) -> str:
    """Change dès que le débrief est refait ou raconté du point de vue d'un autre joueur."""
    summary = meta.get("summary") or {}
    raw = json.dumps([meta.get("processed"), summary.get("champion"), summary.get("team")])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def me_known(meta: dict) -> bool:
    return any(isinstance(p, dict) and p.get("me") for p in meta.get("players") or [])


def _number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _numbers(values) -> list:
    return [_number(v) for v in values] if isinstance(values, list) else []


def _file(path: str, limit: int, magic: bytes) -> bytes | None:
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
    except OSError:
        return None
    return data if data.startswith(magic) and len(data) <= limit else None


def _all_names(session_dir: str, meta: dict, analysis: dict, my_name) -> set[str]:
    docs = [meta, analysis, {"pseudo": my_name}]
    for name in ("client_game.json", "live_final.json"):
        docs.append(settings.read_json(os.path.join(session_dir, name)))
    return collect_names(*docs)


def build(sid: str, session_dir: str, portrait=None, my_name=None) -> tuple[dict, str, Anonymizer]:
    """(paquet pour le site, empreinte du débrief, filtre à pseudos). SyncError si la partie ne peut pas partir."""
    meta = settings.read_json(os.path.join(session_dir, "meta.json"))
    analysis = settings.read_json(os.path.join(session_dir, "analysis.json"))
    tracks = settings.read_json(os.path.join(session_dir, "tracks.json"))
    if not isinstance(meta, dict) or not isinstance(analysis, dict) or not isinstance(tracks, dict) \
            or not isinstance(tracks.get("champions"), dict) or not isinstance(analysis.get("players"), list):
        raise SyncError("Cette capture n'a pas de débrief complet à envoyer.")
    if not isinstance(analysis.get("me"), dict):
        raise SyncError("Choisis d'abord ton joueur dans ce débrief.", kind="no_me")
    players = [p for p in analysis["players"] if isinstance(p, dict)]
    champions = [p.get("champion") for p in players if CHAMPION_RE.match(str(p.get("champion") or ""))]
    labels = [str(p.get("champion_name") or "") for p in players]
    scrub = Anonymizer(_all_names(session_dir, meta, analysis, my_name), champions + labels)

    body = scrub.walk({k: analysis[k] for k in ANALYSIS_FIELDS if k in analysis})
    for key in ("lineup_error", "economy_error", "scoreboard_error", "story_error"):
        if body.get(key):                       # le détail d'une erreur peut citer n'importe quelle donnée
            kind = re.match(r"\w{1,40}", str(analysis[key]))
            body[key] = scrub.text(kind.group(0) if kind else "erreur")
    summary = meta.get("summary") if isinstance(meta.get("summary"), dict) else {}
    located = meta.get("minimap") if isinstance(meta.get("minimap"), dict) else {}
    sent_meta = scrub.walk({k: meta.get(k) for k in META_FIELDS})
    sent_meta.update({
        "simulated": bool(meta.get("simulated")),
        "summary": scrub.walk({k: summary.get(k) for k in SUMMARY_FIELDS}),
        "still_spans": [_numbers(list(q)) for q in meta.get("still_spans") or [] if isinstance(q, (list, tuple))],
        "minimap": {k: bool(located.get(k)) for k in ("verified", "ambiguous")}})
    paths = {}
    for champion in champions:
        track = tracks["champions"].get(champion)
        if isinstance(track, dict):
            paths[champion] = {k: _numbers(track.get(k)) for k in ("x", "y", "inf")}
    background = _file(os.path.join(session_dir, "map.jpg"), MAX_MAP, b"\xff\xd8\xff")
    portraits = {}
    for champion in champions[:MAX_PORTRAITS]:
        data = portrait(champion) if portrait else None
        if data and len(data) <= MAX_PORTRAIT and data.startswith(b"\x89PNG\r\n\x1a\n"):
            portraits[champion] = base64.b64encode(data).decode("ascii")
    created = _number(meta.get("created"))
    package = {
        "format": FORMAT, "app_version": str(analysis.get("app_version") or __version__), "uid": uid_for(sid, meta),
        "created": float(created if created is not None else os.path.getmtime(session_dir)),
        "order": game_number(meta), "simulated": bool(meta.get("simulated")), "meta": sent_meta, "analysis": body,
        "tracks": {"step": _number(tracks.get("step")) or 1.0, "length": _number(tracks.get("length")),
                   "champions": paths},
        "map": base64.b64encode(background).decode("ascii") if background else None, "portraits": portraits}
    return package, content_key(meta), scrub


def _texts(obj):
    """Tous les textes, noms de champs compris. Pas les nombres : « 12345 » y serait un chiffre de jeu, pas un pseudo."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _texts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v)
    elif isinstance(obj, str):
        yield obj


def pack(package: dict, scrub: Anonymizer) -> bytes:
    """Le corps compressé. Dernière relecture avant l'envoi : s'il reste un pseudo, rien ne part."""
    light = {k: v for k, v in package.items() if k not in ("map", "portraits")}
    if scrub.pattern and any(scrub.pattern.search(text) for text in _texts(light)):
        raise SyncError("Un pseudo n'a pas pu être retiré de ce débrief : rien n'a été envoyé.")
    raw = json.dumps(package, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    body = gzip.compress(raw, 6)
    if len(raw) > MAX_JSON or len(body) > MAX_GZIP:
        raise SyncError("Cette partie est trop lourde pour le site.")
    return body


# ------------------------------------------------------------ file d'attente
#: états d'un débrief que « Tout envoyer » fait partir
TO_SEND = ("new", "changed", "error")


class Outbox:
    """Les débriefs à envoyer, l'un après l'autre, en tâche de fond.

    `host` fournit ce que l'appli sait faire : session_dir(sid), portrait(sid, champion), busy(sid) (capture ou
    analyse en cours), refresh(sid) (refait l'analyse depuis les trajets ; renvoie une erreur ou None).
    """

    def __init__(self, host, demo: bool = False):
        self.host, self.demo = host, demo
        self._cond = threading.Condition()
        self._queue: list[str] = []
        self._current: str | None = None
        self._tries: dict[str, int] = {}
        self._resume = 0.0                      # pas d'envoi avant cet instant (le site ne répond pas)
        self._error: str | None = None
        self._thread: threading.Thread | None = None
        self._site_lock = threading.Lock()

    # -- connexion
    def connect(self, code: str) -> dict:
        try:
            url, token = parse_code(code)
            site = {"url": url, "token": token}
            who = ping(site)
        except SyncError as e:
            return {"ok": False, "error": str(e)}
        site.update({"user": clean_text(who.get("user"), token, 60), "device": clean_text(who.get("device"), token, 60),
                     "auto": True, "connected_at": time.time(), "last_sent": None})
        with self._site_lock:
            moved = (load_site() or site)["url"] != url
            save_site(site)
        if moved:                               # ce qui attendait était demandé pour l'autre site
            self._drop_queue()
        with self._cond:
            self._error, self._resume = None, 0.0
            self._tries.clear()
        self._reconcile(site)
        self.resume()
        return {"ok": True, "site": self.state(), "to_send": self.to_send()}

    def to_send(self) -> int:
        """Nombre de débriefs déjà faits qui ne sont pas encore sur le site."""
        return sum(1 for info in self.view(self._metas()).values() if info["state"] in TO_SEND)

    def disconnect(self) -> dict:
        with self._site_lock:
            for path in (site_path(), site_path() + ".tmp"):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
        self._drop_queue()
        return {"ok": True, "site": self.state()}

    def _drop_queue(self) -> None:
        with self._cond:
            waiting, self._queue = self._queue, []
            self._error, self._resume = None, 0.0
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
            info = {"sent_at": rec.get("sent_at"), "error": rec.get("error"), "old": bool(rec.get("old")),
                    "url": site["url"] + "/#/d/" + rec["id"] if UUID_RE.match(str(rec.get("id") or "")) else None}
            if sid == current:
                info["state"] = "sending"
            elif sid in queue:
                info["state"] = "waiting"
            elif not me_known(meta):
                info["state"] = "no_me"
            elif uid in newest:
                info["state"] = "older"         # partie capturée à nouveau depuis : c'est l'autre débrief qui compte
            elif rec.get("error"):
                info["state"] = "error"
            elif rec.get("sent_at"):
                info["state"] = "sent" if rec.get("key") == content_key(meta) else "changed"
            else:
                info["state"] = "new"
            if me_known(meta):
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
            return {"ok": False, "error": "Débrief introuvable."}
        if not site:
            return {"ok": False, "error": "Aucun site n'est connecté : colle ton code de connexion sur l'accueil."}
        if meta.get("status") != "done":
            return {"ok": False, "error": "Cette capture n'a pas de débrief à envoyer."}
        if not self.allowed(meta, site):
            return {"ok": False, "error": "Une partie simulée ne part pas sur le site."}
        if not me_known(meta):
            return {"ok": False, "error": "Choisis d'abord ton joueur dans ce débrief."}
        if self._superseded(sid, meta):
            return {"ok": False, "error": "Tu as capturé cette partie à nouveau depuis : envoie le débrief le plus "
                                          "récent."}
        self._enqueue([sid], now=True)
        return {"ok": True, "queued": 1}

    def send_all(self) -> dict:
        """Tout ce qui manque au site, ce qui a changé, et ce qu'une ancienne version de l'appli avait analysé.

        Si une ancienne analyse n'a pas pu être refaite avec cette version, on n'insiste pas : elle est déjà partie.
        """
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
            elif info["state"] in TO_SEND or (info["state"] == "sent" and self._stale(sid)
                                              and self._record(sid).get("old") != __version__):
                todo.append(sid)
        self._enqueue(sorted(todo), now=True)
        return {"ok": True, "queued": len(todo), "no_me": no_me}

    def _superseded(self, sid: str, meta: dict) -> bool:
        """La même partie a-t-elle un débrief plus récent ? Le site n'en garde qu'un par partie."""
        uid = uid_for(sid, meta)
        return any(name > sid and m.get("status") == "done" and me_known(m) and uid_for(name, m) == uid
                   for name, m in self._metas().items())

    def after_analysis(self, sid: str) -> None:
        """Une analyse vient d'aboutir : elle part toute seule si l'envoi automatique est activé."""
        site, d = load_site(), self.host.session_dir(sid)
        if not site or not site.get("auto") or not d:
            return
        meta = settings.read_json(os.path.join(d, "meta.json"))
        if isinstance(meta, dict) and self.allowed(meta, site) and me_known(meta) and not self._superseded(sid, meta):
            self._enqueue([sid])

    def resume(self) -> None:
        """Au démarrage : reprend les envois interrompus par la fermeture de l'appli."""
        site = load_site()
        if not site or not site.get("auto"):
            return
        for sid in reversed(list(self._metas())):
            rec = self._record(sid)
            if rec.get("pending") and rec.get("site") == site["url"]:
                self.after_analysis(sid)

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
                self._resume, self._error = 0.0, None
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
                error = SyncError("Ce débrief n'a pas pu être préparé pour l'envoi (%s)." % type(e).__name__)
            self._settle(sid, error)

    def _stale(self, sid: str) -> bool:
        d = self.host.session_dir(sid)
        analysis = settings.read_json(os.path.join(d, "analysis.json")) if d else None
        return isinstance(analysis, dict) and analysis.get("app_version") != __version__

    def _deliver(self, sid: str) -> SyncError | None:
        while self.host.busy(sid):              # une analyse est en cours : on enverra son résultat
            time.sleep(0.2)
        site, d = self._wanted(sid), self.host.session_dir(sid)
        if not site or not d:
            return None
        old = None
        if self._stale(sid) and self.host.refresh(sid):
            # Le débrief d'avant est intact : il part tel quel, plutôt que de manquer sur le site.
            old = __version__
        package, key, scrub = build(sid, d, lambda champion: self.host.portrait(sid, champion),
                                    settings.load_config().get("me"))
        if package["simulated"] and not self.allowed({"simulated": True}, site):
            raise SyncError("Une partie simulée ne part pas sur le site.")
        try:
            answer = request(site, "POST", "/api/v1/games", pack(package, scrub), SEND_TIMEOUT)
        except SyncError as e:
            if e.retry and e.status is None:    # un refus donné avant la fin de l'envoi ressemble à une coupure
                ping(site)                      # le site répond-il, et reconnaît-il le code ?
            raise
        if answer.get("ok") is not True or not UUID_RE.match(str(answer.get("id") or "")):
            raise SyncError("Cette adresse ne répond pas comme un site Jungle Diff. Vérifie l'adresse, ou crée un "
                            "nouveau code.")
        now = time.time()
        self._note(sid, site=site["url"], uid=package["uid"], id=str(answer["id"]), key=key, sent_at=now, error=None,
                   pending=False, old=old)
        self._update_site(last_sent=now)
        settings.session_log(d)("Débrief envoyé au site.")
        return None

    def _settle(self, sid: str, error: SyncError | None) -> None:
        """Range le résultat d'un envoi : réussi, à retenter plus tard, ou abandonné avec la raison."""
        failed: list[tuple[str, bool]] = []     # (débrief, à reprendre au prochain lancement)
        with self._cond:
            self._current = None
            if error is None:
                self._tries.pop(sid, None)
                self._error = None if not self._queue else self._error
            else:
                self._error = str(error)
                # Le site qui demande d'attendre n'est pas en panne : ça ne compte pas comme un essai raté.
                tries = self._tries[sid] = self._tries.get(sid, 0) + (0 if error.status == 429 else 1)
                if not self._wanted(sid):       # déconnexion, ou autre site, pendant l'envoi
                    self._error, failed = None, []
                elif error.retry and tries <= len(RETRY_S):
                    self._resume = time.monotonic() + (error.after or RETRY_S[max(0, tries - 1)])
                    if sid not in self._queue:
                        self._queue.append(sid)
                elif error.kind == "refused" or (error.retry and error.status is None):
                    # Code refusé, ou site injoignable : les suivants échoueraient de la même façon.
                    failed = [(s, True) for s in [sid] + [q for q in self._queue if q != sid]]
                    self._queue = []
                else:
                    failed = [(sid, error.retry)]
                for s, _again in failed:
                    self._tries.pop(s, None)
        for s, again in failed:
            self._note(s, error=str(error), pending=again)
