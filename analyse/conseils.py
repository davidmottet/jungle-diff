"""Les mots partagés par tous les rôles. Les conseils eux-mêmes sont dans `roles`, un fichier par rôle.

Les phrases disent ce qui est mesuré, avec l'heure. Quand une position filmée sert, elles écrivent « environ ».
"""
from __future__ import annotations

LEVELS = ("debuter", "consolider", "pro")
MORE = "Pour aller plus haut"
HOLDS = "Ça tient ton rang, ça ne le fait pas monter."

LANE_AT = {"top": "en haut", "mid": "au milieu", "bot": "en bas"}
RESULT = {"elimination": "avec une élimination", "assistance": "avec une assistance",
          "echange": "un échange, une mort de chaque côté", "mort": "tu y meurs", "sans": "sans élimination"}
STATE_AT = {"mort": "tu attendais de réapparaître", "retard": "tu arrives trop tard", "loin": "tu étais loin",
            "place": "tu étais en place", "inconnu": "ta position n'est pas connue"}
VERDICT = {"creuse": "creusé", "garde": "gardé", "rendu": "rendu", "inconnu": "suite inconnue"}


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def to(who: str) -> str:
    """« à Vi », mais « au mid d'en face »."""
    return "au " + who[3:] if who.startswith("le ") else "à " + who


def ordinal(n: int) -> str:
    return "1er" if n == 1 else "%de" % n


def about(seconds: float) -> str:
    """« environ 45 s », « environ 6 min »."""
    return "environ %d s" % seconds if seconds < 120 else "environ %d min" % round(seconds / 60.0)


def camps_wait(n: int) -> str:
    return "un camp t'attend" if n == 1 else "%d camps t'attendent" % n
