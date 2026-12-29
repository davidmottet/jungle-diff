"""Pages d'erreur, et leur équivalent JSON pour l'API."""
from __future__ import annotations

from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.shortcuts import render

_TEXTS = {
    400: ("Requête refusée", "Le site n'a pas compris cette demande."),
    403: ("Accès refusé", "Tu n'as pas accès à cette page."),
    404: ("Page introuvable", "Cette adresse ne mène à rien, ou la partie n'est pas dans ton compte."),
    429: ("Trop d'essais", "Attends un peu avant de réessayer."),
    500: ("Le site a rencontré un problème", "Ce n'est pas de ton fait. Réessaie dans un instant."),
}


PASSWORD_FIRST = "Ton mot de passe est provisoire : choisis le tien sur le site avant de continuer."


def password_first() -> JsonResponse:
    """La réponse de l'API tant que le mot de passe provisoire n'a pas été changé."""
    return JsonResponse({"ok": False, "error": PASSWORD_FIRST, "change_password": True}, status=403)


def respond(request, status: int, text: str | None = None, title: str | None = None):
    known = _TEXTS[status]
    text = text or known[1]
    if request.path.startswith("/api/"):
        return JsonResponse({"ok": False, "error": text}, status=status)
    return render(request, "erreur.html", {"title": title or known[0], "text": text, "code": status,
                                           "bare": status == 500}, status=status)


@login_not_required
def bad_request(request, exception=None):
    return respond(request, 400)


@login_not_required
def forbidden(request, exception=None):
    return respond(request, 403)


@login_not_required
def not_found(request, exception=None):
    return respond(request, 404)


@login_not_required
def server_error(request):
    return respond(request, 500)


@login_not_required
def csrf_failure(request, reason=""):
    return respond(request, 403, "Cette page est restée ouverte trop longtemps. Recharge-la, puis recommence.",
                   "Page expirée")
