"""Lecture, sur ce Mac, de l'historique de partie que garde le client League of Legends.

Le client (la fenêtre d'où l'on lance les parties et les replays) sert sur 127.0.0.1 une
interface locale, protégée par un mot de passe qui change à chaque lancement. On n'y lit que
trois choses, sans rien modifier : ton nom en jeu (pour savoir lequel des dix tu es), le résumé d'une partie et sa chronologie (or, expérience et
sbires de chaque joueur minute par minute, achats d'objets, éliminations, objectifs). Ce sont
les données de l'onglet « Graphiques » de l'historique du client.

Riot ne documente pas officiellement cette interface : l'appli ne s'en sert que si tu l'as
activée, et se débrouille sans elle sinon. Le mot de passe du client reste en mémoire le temps
de la lecture : il n'est écrit ni sur le disque ni dans le journal.
"""
from __future__ import annotations

import base64
import json
import os
import re
import ssl
import urllib.error
import urllib.request

from . import lol
from .systeme import LOCKFILE_RELATIVE, processes

# Identifiants de compte : jamais gardés dans les fichiers de l'appli.
PRIVATE_KEYS = {"accountid", "currentaccountid", "summonerid", "puuid", "profileicon", "matchhistoryuri",
                "currentplatformid"}


class LcuError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _parse_lockfile(text: str) -> tuple[int, str, str] | None:
    """« nom:pid:port:mot de passe:protocole » → (port, mot de passe, protocole)."""
    parts = text.strip().split(":")
    if len(parts) >= 5 and parts[2].isdigit() and parts[3]:
        return int(parts[2]), parts[3], ("http" if parts[4].strip().lower() == "http" else "https")
    return None


def _from_process() -> tuple[int, str, str] | None:
    """Le port et le mot de passe tels que le client les reçoit sur sa ligne de commande."""
    for _pid, line in processes():
        low = line.lower()
        if "leagueclient" not in low or "--remoting-auth-token=" not in low:
            continue
        token = re.search(r"--remoting-auth-token=([^\s\"']+)", line)
        port = re.search(r"--app-port=(\d+)", line)
        if token and port:
            return int(port.group(1)), token.group(1), "https"
    return None


def credentials(config: dict | None = None) -> tuple[int, str, str] | None:
    """(port, mot de passe, protocole) du client s'il est ouvert, sinon None."""
    app = lol.find_app(config)
    if app:
        for rel in LOCKFILE_RELATIVE:
            try:
                with open(os.path.join(app, rel), encoding="utf-8", errors="replace") as f:
                    found = _parse_lockfile(f.read())
            except OSError:
                continue
            if found:
                return found
    return _from_process()


class Lcu:
    """Client minimal : des lectures (GET) uniquement, et uniquement vers cette machine."""

    def __init__(self, port: int, password: str, scheme: str = "https", timeout: float = 8.0):
        self._base = "%s://127.0.0.1:%d" % ("http" if scheme == "http" else "https", int(port))
        self._auth = "Basic " + base64.b64encode(("riot:" + password).encode("utf-8")).decode("ascii")
        self.timeout = timeout
        handlers: list = [urllib.request.ProxyHandler({})]      # jamais de proxy pour une adresse locale
        if scheme != "http":
            # Certificat auto-signé de Riot : on ne lève la vérification que pour 127.0.0.1.
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self._opener = urllib.request.build_opener(*handlers)

    def get(self, path: str):
        req = urllib.request.Request(self._base + path,
                                     headers={"Authorization": self._auth, "Accept": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            raise LcuError("le client a répondu %d" % e.code, status=e.code)
        except (urllib.error.URLError, OSError, ValueError):
            raise LcuError("le client League of Legends ne répond pas")
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            raise LcuError("réponse illisible du client")


def sanitize(obj):
    """Copie sans les identifiants de compte (on ne garde que les pseudos, comme dans le fichier replay)."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items() if str(k).lower() not in PRIVATE_KEYS}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj


def duration_seconds(game: dict) -> float | None:
    d = game.get("gameDuration") if isinstance(game, dict) else None
    if not isinstance(d, (int, float)) or d <= 0:
        return None
    return d / 1000.0 if d > 100000 else float(d)      # selon les versions : secondes ou millisecondes


def _find_game(client: Lcu, length: float | None) -> int | None:
    """Retrouve la partie par sa durée dans les 20 dernières de l'historique (quand on n'a pas son numéro)."""
    if not length:
        return None
    data = client.get("/lol-match-history/v1/products/lol/current-summoner/matches?begIndex=0&endIndex=19")
    games = data.get("games") if isinstance(data, dict) else None
    if isinstance(games, dict):
        games = games.get("games")
    found = []
    for g in games or []:
        d = duration_seconds(g) if isinstance(g, dict) else None
        if d is not None and abs(d - float(length)) <= 25 and g.get("gameId"):
            found.append(int(g["gameId"]))
    return found[0] if len(found) == 1 else None


def account(config: dict | None = None) -> str | None:
    """« nom#tag » du compte connecté au client ouvert sur ce Mac. Rien d'autre de ce compte n'est gardé."""
    cred = credentials(config)
    if not cred:
        raise LcuError("le client League of Legends n'est pas ouvert sur ce Mac (ou je ne le trouve pas)")
    me = Lcu(cred[0], cred[1], cred[2], timeout=3.0).get("/lol-summoner/v1/current-summoner")
    name, tag = (me.get("gameName"), me.get("tagLine")) if isinstance(me, dict) else (None, None)
    return ("%s#%s" % (name, tag) if tag else str(name)) if name else None


def fetch(config: dict | None = None, game_id: int | None = None, length: float | None = None) -> dict:
    """Résumé et chronologie d'une partie, lus dans le client ouvert sur ce Mac.

    Renvoie {"game_id", "game", "timeline"} ; lève LcuError avec un message à afficher sinon.
    """
    cred = credentials(config)
    if not cred:
        raise LcuError("le client League of Legends n'est pas ouvert sur ce Mac (ou je ne le trouve pas)")
    client = Lcu(cred[0], cred[1], cred[2])
    if not game_id:
        game_id = _find_game(client, length)
        if not game_id:
            raise LcuError("je n'ai pas retrouvé cette partie dans l'historique du client")
    try:
        game = client.get("/lol-match-history/v1/games/%d" % int(game_id))
        timeline = client.get("/lol-match-history/v1/game-timelines/%d" % int(game_id))
    except LcuError as e:
        if e.status == 404:
            raise LcuError("le client ne connaît pas cette partie (n° %d)" % int(game_id), status=404)
        raise
    if not isinstance(timeline, dict) or not isinstance(timeline.get("frames"), list) or len(timeline["frames"]) < 2:
        raise LcuError("le client n'a pas renvoyé de chronologie pour cette partie")
    if not isinstance(game, dict) or not isinstance(game.get("participants"), list):
        raise LcuError("le client n'a pas renvoyé le résumé de cette partie")
    return {"game_id": int(game_id), "game": sanitize(game), "timeline": sanitize(timeline)}
