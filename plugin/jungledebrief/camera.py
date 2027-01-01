"""Pendant qu'un replay est filmé : trouver lequel des dix joueurs tu es, et savoir si la caméra du jeu est restée sur lui.

La minimap n'en a pas besoin. C'est pour toi, qui regardes. L'API de replay ne sait pas attacher la caméra à un joueur : elle
accepte un nom dans `selectionName`, mais la caméra ne suit pas, qu'elle soit « dirigée » ou « manuelle » (essayé sur un vrai
replay). Seul ton choix dans la liste de la caméra, en bas à gauche du replay, la fait suivre. Ce choix tient en ×16, mais un
saut dans le temps l'efface : on te le demande donc une fois le replay revenu au début. Le jeu écrit alors le nom choisi dans
`selectionName`, et c'est ce qu'on relit ici. On n'y écrit jamais : on ne saurait plus si le choix vient de toi.
"""
from __future__ import annotations

import time
from collections import Counter

from . import lcu, lol, pipeline, rofl
from .gameapi import ApiError

EVERY_S = 2.0               # un coup d'œil toutes les deux secondes réelles
KEPT = 0.9                  # part des coups d'œil où ton champion est encore choisi, pour dire que la caméra l'a suivi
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


def _squash(name) -> str:
    """Le nom seul : le jeu écrit celui que tu as choisi sans son « #tag »."""
    return "".join(str(name or "").partition("#")[0].split()).casefold()


class Camera:
    """La caméra du jeu, et le joueur sur lequel tu l'as mise. `log` ne reçoit jamais son nom."""

    def __init__(self, api, player: dict, log):
        self.api, self.log = api, log
        self.name = _squash(player.get("name"))
        self.chosen = False                     # tu l'as choisi dans la liste du replay
        self.looks = self.kept = 0
        self.lost_at: float | None = None       # heure de jeu où il n'était plus choisi, la première fois
        self.path: list[list[float]] = []       # [heure de jeu, x, z]
        self._looked = -1e9

    def on_you(self, render: dict) -> bool:
        return bool(self.name) and _squash(render.get("selectionName")) == self.name

    def picked(self) -> bool:
        """Viens-tu de choisir ton champion dans la liste ? ApiError si le jeu ne répond plus."""
        self.chosen = self.on_you(self.api.render()) or self.chosen
        return self.chosen

    def tick(self, t: float) -> None:
        now = time.monotonic()
        if now - self._looked < EVERY_S:
            return
        self._looked = now
        try:
            render = self.api.render()
        except ApiError:
            return                              # la capture, elle, sait quoi faire si le jeu ne répond plus
        self.looks += 1
        if self.on_you(render):
            self.kept += 1
            self.chosen = True                  # choisi en route : c'est bien aussi
        elif self.chosen and self.lost_at is None:
            self.lost_at = round(t, 1)
            self.log("Caméra : ton champion n'est plus choisi dans le replay.")
        where = render.get("cameraPosition")
        try:
            x, z = float(where["x"]), float(where["z"])
        except (KeyError, TypeError, ValueError):
            return                              # le jeu ne dit pas où elle est
        if len(self.path) < KEEP:
            self.path.append([round(t, 1), round(x), round(z)])

    def told(self) -> dict:
        """Pour le diagnostic : ce que le jeu a gardé, sans le nom."""
        return {"follows": self.chosen and self.kept >= KEPT * max(1, self.looks), "chosen": self.chosen, "looks": self.looks,
                "kept": self.kept, "lost_at": self.lost_at, "path": self.path}
