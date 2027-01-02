"""Un module par rôle. Le tronc commun (`axes.py`) demande ici lequel sert, et ne connaît aucun rôle en particulier.

Ajouter un rôle : une classe qui part de `commun.Role`, dans son propre fichier, et son nom dans `ALL`.
"""
from __future__ import annotations

from .adc import ADC
from .commun import Role
from .jungle import JUNGLE
from .mid import MID
from .support import SUPPORT
from .top import TOP

ALL: tuple[Role, ...] = (JUNGLE, TOP, MID, ADC, SUPPORT)          # sans partie, ou à égalité, le premier
DEFAULT: Role = JUNGLE           # quand rien ne dit le rôle : le site est né pour la jungle


def named(name: str | None) -> Role | None:
    """Le module d'un rôle, par son nom dans les données (« JUNGLE »)."""
    return next((r for r in ALL if r.role == name), None)


def seen_in(analysis: dict, champion: str | None) -> Role | None:
    """Le module du rôle que tient ce champion dans cette partie, d'après la composition."""
    line = analysis.get("lineup") if isinstance(analysis.get("lineup"), dict) else {}
    row = (line.get("players") or {}).get(champion or "")
    return named(row.get("role")) if isinstance(row, dict) else None


def of(digest) -> Role | None:
    """Le module du rôle joué dans cette partie. None s'il n'existe pas encore."""
    return next((r for r in ALL if r.holds(digest)), None)
