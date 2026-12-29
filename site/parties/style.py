"""Le lien avec `analyse.style` : résumé de chaque partie, puis profil. Un calcul raté ne perd rien."""
from __future__ import annotations

import json
import logging

from analyse import style

from .models import State

log = logging.getLogger(__name__)
MAX_DIGEST = 16_000
WAITING = "waiting"                 # la partie n'a pas encore été analysée
FAILED = "Son analyse a échoué : ouvre-la pour la relancer."
#: les phrases de `analyse.style`, quand le site a mieux à dire
TEXTS = {**style.REASONS, WAITING: "Analyse en cours : elle comptera dès qu'elle est prête.", "failed": FAILED,
         "no_player": "Tu n'as pas dit quel joueur tu es : ouvre-la pour le choisir."}
#: une partie reçue avant la version 0.7 du site n'a pas de quoi refaire son analyse
RESEND = "Il manque des calculs récents : renvoie-la depuis l'appli à jour pour la compter."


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
    """La réponse de /api/style pour ces parties, ou None si le calcul échoue.

    `games` : avec `mine` (voir `api.with_me`) et `state`, l'état de leur analyse (vide : pas de relevé).
    """
    rows, skipped = [], []
    for g in games:
        if g.digest is not None:
            rows.append({"id": str(g.pk), "digest": g.digest})
        else:
            reason = g.skipped if g.skipped in TEXTS else "failed"
            text = TEXTS[reason]
            if not g.state and reason != "short":
                text = RESEND
            elif reason == WAITING and g.state == State.FAILED:
                text = FAILED
            me = g.mine[0] if g.mine else None
            skipped.append({"id": str(g.pk), "champion": me and me.champion, "champion_name": me and me.champion_name,
                            "created": g.created.timestamp(), "reason": reason, "text": text})
    try:
        out = style.report(rows, champion, role, skipped)
        json.dumps(out, allow_nan=False)
        return out
    except Exception as e:
        log.error("Profil de style de jeu impossible (%s).", type(e).__name__)
        return None
