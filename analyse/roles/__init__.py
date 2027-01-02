"""Un module par rôle. Le tronc commun (`axes.py`) demande ici lequel sert, et ne connaît aucun rôle en particulier.

Ajouter un rôle : une classe qui part de `commun.Role`, dans son propre fichier, et son nom dans `ALL`.
"""
from __future__ import annotations

from .commun import Role
from .jungle import JUNGLE

ALL: tuple[Role, ...] = (JUNGLE,)
DEFAULT: Role = JUNGLE           # quand rien ne dit le rôle : le site est né pour la jungle


def of(digest) -> Role | None:
    """Le module du rôle joué dans cette partie. None s'il n'existe pas encore."""
    return next((r for r in ALL if r.holds(digest)), None)
