"""Adresse du visiteur, en-têtes de sécurité et accès fermé par défaut."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.http import JsonResponse
from django.shortcuts import redirect

from . import errors

_FORWARDED = ("HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_PROTO", "HTTP_X_FORWARDED_HOST", "HTTP_X_FORWARDED_PORT",
              "HTTP_X_REAL_IP", "HTTP_FORWARDED")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "worker-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
#: une seule règle existe, « notifications » (static/notifs.js) : elle ne sait donner que l'adresse /sw.js
TRUSTED_TYPES = "; require-trusted-types-for 'script'; trusted-types notifications"
PERMISSIONS = ", ".join(f"{name}=()" for name in (
    "accelerometer", "autoplay", "camera", "display-capture", "encrypted-media", "fullscreen",
    "geolocation", "gyroscope", "hid", "magnetometer", "microphone", "midi", "payment", "picture-in-picture",
    "publickey-credentials-get", "screen-wake-lock", "serial", "usb", "xr-spatial-tracking"))


def _ip(text: str):
    text = text.strip()
    if text.startswith("["):                      # [2001:db8::1]:443
        text = text[1:].split("]")[0]
    elif text.count(":") == 1:                    # 203.0.113.7:443
        text = text.split(":")[0]
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _trusted(ip) -> bool:
    return ip is not None and any(ip.version == net.version and ip in net for net in settings.JD_TRUSTED_PROXIES)


def visitor_address(remote: str, forwarded: str) -> str:
    """L'adresse du visiteur.

    `X-Forwarded-For` se lit de droite à gauche : chaque proxy ajoute à la fin l'adresse qu'il a vue. On
    s'arrête à la première qui n'est pas l'un des nôtres ; ce qui est plus à gauche a pu être écrit par le
    visiteur lui-même. Sans proxy de confiance en face, l'en-tête ne compte pas du tout.
    """
    current = _ip(remote)
    if current is None:
        return "0.0.0.0"
    for part in reversed(forwarded.split(",") if forwarded else []):
        if not _trusted(current):
            break
        previous = _ip(part)
        if previous is None:
            break
        current = previous
    return str(current)


class VisitorMiddleware:
    """Pose `request.visitor` et n'accepte « HTTPS » que du reverse proxy déclaré."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        meta = request.META
        remote, sent = meta.get("REMOTE_ADDR", ""), {k: meta.pop(k, "") for k in _FORWARDED}
        request.visitor = visitor_address(remote, sent["HTTP_X_FORWARDED_FOR"])
        if _trusted(_ip(remote)):
            proto = sent["HTTP_X_FORWARDED_PROTO"].split(",")[-1].strip().lower()
            request.environ["wsgi.url_scheme"] = "https" if proto == "https" else "http"
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # L'administration de Django construit ses pages avec jQuery, que « trusted types » bloquerait.
        extra = "" if settings.JD_ADMIN and request.path.startswith("/admin/") else TRUSTED_TYPES
        response["Content-Security-Policy"] = CSP + extra + ("; upgrade-insecure-requests" if settings.HTTPS else "")
        response["Permissions-Policy"] = PERMISSIONS
        response["Cross-Origin-Resource-Policy"] = "same-origin"
        response["X-Robots-Tag"] = "noindex, nofollow"
        if not response.has_header("Cache-Control"):
            response["Cache-Control"] = "private, no-store"
        return response


class LoginRequired(LoginRequiredMiddleware):
    """Comme celui de Django, mais l'API répond 401 au lieu d'envoyer vers la page de connexion."""

    def handle_no_permission(self, request, view_func):
        if request.path.startswith("/api/"):
            return JsonResponse({"ok": False, "error": "Ta session est terminée : reconnecte-toi."}, status=401)
        return super().handle_no_permission(request, view_func)


def allowed_with_temporary_password(view):
    """Marque les quelques vues ouvertes avec un mot de passe provisoire : en changer, ou s'en aller."""
    view.temporary_password_ok = True
    return view


class PasswordChangeRequired:
    """Un mot de passe provisoire n'ouvre que la page pour le changer. Toute nouvelle vue est donc fermée d'office."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or not request.user.must_change_password \
                or getattr(view_func, "temporary_password_ok", False):
            return None
        if request.path.startswith("/api/"):
            return errors.password_first()
        # Le mot de passe choisi, on revient à la page demandée : /relier/ garde ainsi son code.
        asked = "" if request.path == "/" else "?" + urlencode({"next": request.get_full_path()})
        return redirect("/compte/mot-de-passe/" + asked)
