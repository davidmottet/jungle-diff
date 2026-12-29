"""Le lien avec `jungledebrief.style` : résumé de chaque partie, puis profil. Un calcul raté ne perd rien."""
from __future__ import annotations

import json
import logging

from jungledebrief import style

log = logging.getLogger(__name__)
MAX_DIGEST = 16_000


def digest(meta: dict, analysis: dict, order: int | None, created: float) -> tuple[dict | None, str]:
    """(résumé de la partie, calculé ici, ou None ; pourquoi elle ne compte pas, ou texte vide)."""
    try:
        meta = {**meta, "order": order, "created": created}
        reason = style.why_not(meta, analysis)
        if reason:
            return None, reason
        out = style.digest(meta, analysis)
        if out is None or len(json.dumps(out, allow_nan=False)) > MAX_DIGEST:
            return None, "failed"
        return out, ""
    except Exception as e:                      # le type suffit : le message pourrait citer la partie
        log.error("Résumé du style de jeu impossible (%s).", type(e).__name__)
        return None, "failed"


def report(games, champion: str | None, role: str) -> dict | None:
    """La réponse de /api/style pour ces parties (avec `mine`, voir `api.with_me`), ou None si le calcul échoue."""
    rows, skipped = [], []
    for g in games:
        if g.digest is not None:
            rows.append({"id": str(g.pk), "digest": g.digest})
        else:
            reason = g.skipped if g.skipped in style.REASONS else "failed"
            me = g.mine[0] if g.mine else None
            skipped.append({"id": str(g.pk), "champion": me and me.champion, "champion_name": me and me.champion_name,
                            "created": g.created.timestamp(), "reason": reason, "text": style.REASONS[reason]})
    try:
        out = style.report(rows, champion, role, skipped)
        json.dumps(out, allow_nan=False)
        return out
    except Exception as e:
        log.error("Profil de style de jeu impossible (%s).", type(e).__name__)
        return None
