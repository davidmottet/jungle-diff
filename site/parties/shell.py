"""Ce que toutes les pages montrent autour de leur contenu : la version, dans le pied de page."""
from __future__ import annotations

from config import __version__


def shell(request) -> dict:
    return {"site_version": __version__}
