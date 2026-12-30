"""Lecture et contrôle d'un relevé envoyé par le plugin.

Rien n'est cru sur parole. Le contenu est vérifié champ par champ par `analyse.releve` (docs/RELEVE.md) ; ici s'ajoutent
les images, réécrites sans leurs annexes, et ce qui dépend du site : la réponse HTTP et le refus des parties simulées.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

from django.conf import settings

from analyse import releve as reader

from . import images

MAX_BODY, MAX_JSON = reader.MAX_BODY, reader.MAX_JSON
MAP_SIDE, PORTRAIT_SIDE = 2048, 512
#: Relire un gros JSON prend de la mémoire : un seul à la fois par processus.
_PARSING = threading.BoundedSemaphore(1)

#: Un plugin d'avant la version 0.7 n'affiche que 200 caractères. Il montre cette phrase telle quelle parce que la réponse
#: est un 403, et il garde alors ses parties « à renvoyer » : c'est ce qu'on veut.
TOO_OLD = ("Ce site attend une version plus récente de l'appli. Rien n'est perdu : tes parties restent sur ton Mac. "
           "Mets l'appli à jour, relance-la, puis clique sur « Tout envoyer ».")
STATUS = {"too_big": 413, "plugin_old": 403, "plugin_new": 403}


class Refused(Exception):
    """Un envoi refusé, avec le code HTTP et la phrase à montrer. `code` : la raison, pour l'appli, quand elle doit agir."""

    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


@dataclass
class Package:
    releve: dict                   # contrôlé, sans les images
    data: bytes                    # le même, prêt à ranger
    map: images.Image | None = None
    portraits: dict[str, images.Image] = field(default_factory=dict)


def read(body: bytes) -> Package:
    with _PARSING:
        try:
            releve = reader.read(body)
        except reader.Refused as e:
            old = e.code == "plugin_old"                   # l'appli demande alors sa mise à jour, et garde la partie
            raise Refused(TOO_OLD if old else e.message, STATUS.get(e.code, 400), e.code if old else "") from None
        if releve["simulated"] and not settings.LOCAL:
            raise Refused("C'est une partie simulée : le site ne garde que de vraies parties.")
        try:
            background = releve["map"] and images.jpeg(releve["map"], MAP_SIDE)
            portraits = {champion: images.png(data, PORTRAIT_SIDE) for champion, data in releve["portraits"].items()}
        except images.BadImage as e:
            raise Refused(f"Image refusée : {e}.") from None
        releve = reader.without_images(releve)
        return Package(releve, reader.dump(releve), background, portraits)
