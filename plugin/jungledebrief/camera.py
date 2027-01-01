"""Pendant qu'un replay est filmé : trouver lequel des dix joueurs tu es, et garder la caméra du jeu sur lui.

La minimap n'en a pas besoin. C'est pour toi, qui regardes : sans ça, il faut cliquer sur ton champion à chaque replay.
L'API de replay a deux champs pour ça, `selectionName` et `cameraAttached`, mais Riot ne dit pas quel nom elle attend, et la
caméra automatique du jeu peut reprendre la main. On relit donc ce que le jeu a retenu, on redemande s'il a lâché, et on
essaie une autre écriture du nom si la caméra ne bouge pas. Rien de tout cela ne peut faire échouer une capture.
"""
from __future__ import annotations

import time
from collections import Counter

from . import lcu, lol, pipeline, rofl
from .gameapi import ApiError

EVERY_S = 2.0               # un coup d'œil toutes les deux secondes réelles
STUCK_S = 120.0             # temps de jeu sans que la caméra bouge avant d'essayer une autre écriture du nom
STUCK_FROM_S = 90.0         # avant, tout le monde attend à la base
MOVED = 150.0               # en unités de la carte : en dessous, la caméra n'a pas bougé
RECENT = 8                  # replays relus pour reconnaître le joueur qui est dans tous
RECENT_MIN = 3              # en dessous, on ne devine pas
KEEP = 400                  # positions de la caméra gardées pour le diagnostic


def _full(player: dict) -> str:
    return "%s#%s" % (player["name"], player["tag"]) if player.get("tag") else str(player.get("name") or "")


def who(players: list[dict], config: dict) -> tuple[dict | None, str]:
    """(le joueur que tu es, d'où on le sait). Ton nom enregistré, sinon ton compte dans le client si tu le permets,
    sinon le seul nom présent dans tous tes derniers replays. Dans le doute, personne."""
    if config.get("me"):
        return pipeline.find_me(players, config["me"]), "réglages"
    if config.get("client_data"):
        try:
            return pipeline.find_me(players, lcu.account(config)), "client"
        except lcu.LcuError:
            pass
    return pipeline.find_me(players, usual(config)), "replays"


def usual(config: dict) -> str | None:
    """Le nom présent dans tous tes derniers replays, s'il n'y en a qu'un. En duo à chaque partie, il y en a deux."""
    games = []
    for r in lol.list_replays(config, limit=RECENT):
        try:
            games.append({_full(p) for p in rofl.read(r["path"]).get("players") or [] if p.get("name")})
        except Exception:                       # un fichier abîmé ou en cours d'arrivée
            continue
    seen = Counter(name for names in games for name in names)
    always = [name for name, n in seen.items() if n == len(games)]
    return always[0] if len(games) >= RECENT_MIN and len(always) == 1 else None


class Camera:
    """La caméra du jeu, attachée à un joueur. `log` ne reçoit jamais son nom."""

    def __init__(self, api, player: dict, log):
        self.api, self.log = api, log
        names = [str(player.get("name") or ""), _full(player), str(player.get("champion") or "")]
        self.names = [n for n in dict.fromkeys(names) if n]
        self.tried = 0                          # l'écriture du nom essayée en ce moment
        self.again = 0                          # fois où il a fallu redemander
        self.path: list[list[float]] = []       # [heure de jeu, x, z]
        self._looked = -1e9
        self._still: tuple[float, float, float] | None = None

    def ask(self) -> None:
        if self.tried < len(self.names):
            try:
                self.api.set_render(selectionName=self.names[self.tried], cameraAttached=True)
            except ApiError as e:
                self.log("Caméra : le jeu a refusé de suivre ton champion (%s)." % e)
                self.tried = len(self.names)

    def tick(self, t: float) -> None:
        now = time.monotonic()
        if self.tried >= len(self.names) or now - self._looked < EVERY_S:
            return
        self._looked = now
        try:
            render = self.api.render()
        except ApiError:
            return                              # la capture, elle, sait quoi faire si le jeu ne répond plus
        if self._stuck(t, render.get("cameraPosition")):
            self.tried += 1
            self.log("Caméra : elle ne bouge pas, j'essaie une autre écriture du nom." if self.tried < len(self.names)
                     else "Caméra : le jeu ne suit pas ton champion, j'arrête de demander.")
            return self.ask()
        if render.get("selectionName") != self.names[self.tried] or render.get("cameraAttached") is not True:
            self.again += 1
            self.ask()

    def _stuck(self, t: float, where) -> bool:
        try:
            x, z = float(where["x"]), float(where["z"])
        except (KeyError, TypeError, ValueError):
            return False                        # le jeu ne dit pas où elle est : rien à en conclure
        if len(self.path) < KEEP:
            self.path.append([round(t, 1), round(x), round(z)])
        if t < STUCK_FROM_S:
            return False
        if self._still is None or abs(x - self._still[1]) + abs(z - self._still[2]) > MOVED:
            self._still = (t, x, z)
        if t - self._still[0] < STUCK_S:
            return False
        self._still = None
        return True

    def told(self) -> dict:
        """Pour le diagnostic : ce qui a marché, sans le nom."""
        works = self.tried < len(self.names)
        return {"follows": works, "written": self.tried if works else None, "asked_again": self.again, "path": self.path}
