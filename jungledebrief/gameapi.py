"""Client des API locales du jeu : l'API de replay et l'API « Live Client Data ».

Les deux sont servies par le jeu lui-même sur https://127.0.0.1:2999 avec un
certificat auto-signé de Riot. On ne désactive la vérification du certificat que
parce que l'adresse est celle de cette machine, et on refuse toute autre adresse.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlparse

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None, refused: bool = False):
        super().__init__(message)
        self.status = status
        self.refused = refused      # True : personne n'écoute (le jeu ne tourne pas)


class GameApi:
    def __init__(self, base_url: str = "https://127.0.0.1:2999", timeout: float = 2.0):
        parsed = urlparse(base_url)
        if parsed.hostname not in LOCAL_HOSTS:
            raise ValueError("l'API du jeu doit être sur cette machine (127.0.0.1)")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        handlers: list = [urllib.request.ProxyHandler({})]     # jamais de proxy pour une adresse locale
        if parsed.scheme == "https":
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self._opener = urllib.request.build_opener(*handlers)

    def _request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            raise ApiError(f"réponse {e.code} pour {path}", status=e.code)
        except urllib.error.URLError as e:
            refused = isinstance(e.reason, ConnectionRefusedError)
            raise ApiError(f"pas de réponse du jeu ({e.reason})", refused=refused)
        except (OSError, ValueError) as e:
            raise ApiError(f"pas de réponse du jeu ({e})", refused=isinstance(e, ConnectionRefusedError))
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            raise ApiError(f"réponse illisible pour {path}")

    # --- API de replay -----------------------------------------------------
    def playback(self) -> dict:
        return self._request("GET", "/replay/playback")

    def set_playback(self, **fields) -> dict:
        return self._request("POST", "/replay/playback", fields)

    def render(self) -> dict:
        return self._request("GET", "/replay/render")

    def set_render(self, **fields) -> dict:
        return self._request("POST", "/replay/render", fields)

    def game(self) -> dict:
        return self._request("GET", "/replay/game")

    # --- Live Client Data ----------------------------------------------------
    def live_all(self) -> dict:
        return self._request("GET", "/liveclientdata/allgamedata")

    def probe(self) -> dict:
        """Dit ce qui répond : {"replay": bool, "live": bool, "running": bool, "detail": str}."""
        out = {"replay": False, "live": False, "running": False, "detail": ""}
        try:
            pb = self.playback()
            out["replay"] = isinstance(pb, dict) and "time" in pb
            out["running"] = True
            if not out["replay"]:
                out["detail"] = "réponse inattendue de l'API de replay"
        except ApiError as e:
            out["detail"] = str(e)
            if e.status is not None:
                out["running"] = True        # le jeu répond, mais pas l'API de replay
        try:
            live = self.live_all()
            out["live"] = isinstance(live, dict) and isinstance(live.get("allPlayers"), list) \
                and len(live["allPlayers"]) > 0
            out["running"] = True
        except ApiError as e:
            if e.status is not None:
                out["running"] = True
        return out


def players_from_live(live: dict) -> list[dict]:
    """Liste des joueurs d'après Live Client Data, au format de rofl.parse_metadata."""
    out = []
    for p in live.get("allPlayers") or []:
        raw = str(p.get("rawChampionName") or "")
        champ = raw.rsplit("_", 1)[-1] if raw else str(p.get("championName") or "")
        riot = str(p.get("riotId") or "")
        name = str(p.get("riotIdGameName") or (riot.split("#")[0] if riot else "") or p.get("summonerName") or "")
        team = "blue" if str(p.get("team", "")).upper() == "ORDER" else "red"
        pos = str(p.get("position") or "").upper()
        out.append({"name": name, "tag": str(p.get("riotIdTagLine") or (riot.split("#")[1] if "#" in riot else "")),
                    "champion": champ, "team": team,
                    "position": pos if pos in ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY") else ""})
    return out
