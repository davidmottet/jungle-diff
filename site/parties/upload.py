"""Réception des parties envoyées par l'appli Mac (jeton d'appareil, jamais de cookie)."""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import errors, journal, limits, package, tables
from .models import Device, EventKind, Game, Picture, Portrait

log = logging.getLogger(__name__)
_BEARER = re.compile(r"Bearer (jd_[A-Za-z0-9_-]{43})")
_BAD_CODE = "Code de connexion refusé : il est faux ou a été révoqué. Crée-en un autre sur le site."


def _error(message: str, status: int, **headers) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message}, status=status,
                        headers={k.replace("_", "-"): str(v) for k, v in headers.items()})


def _device(request) -> Device | None:
    """L'appareil du jeton. Avec 256 bits de hasard, un jeton ne se devine pas : inutile de compter les essais."""
    m = _BEARER.fullmatch(request.headers.get("Authorization", ""))
    if not m:
        return None
    device = Device.objects.select_related("user").filter(
        token_hash=Device.fingerprint(m.group(1)), revoked=None, user__is_active=True).first()
    now = timezone.now()
    if device and (device.last_used is None or now - device.last_used > timedelta(minutes=1)):
        Device.objects.filter(pk=device.pk).update(last_used=now)
    return device


def _with_device(view, methods):
    """Vue ouverte sans session, mais fermée sans jeton valable."""
    def wrapped(request):
        if request.method not in methods:
            return _error("Méthode refusée.", 405, Allow=", ".join(methods))
        device = _device(request)
        if not device:
            return _error(_BAD_CODE, 401, WWW_Authenticate="Bearer")
        if device.user.must_change_password:
            return errors.password_first()
        return view(request, device)
    return login_not_required(csrf_exempt(wrapped))


def _slow_down(device: Device, scope: str, limit: int) -> JsonResponse | None:
    wait = limits.hit(limits.key(scope, device.pk), limit, 3600)
    return _error("Trop d'envois d'affilée : réessaie plus tard.", 429, Retry_After=wait) if wait else None


def _ping(request, device: Device):
    return _slow_down(device, "lecture", 1000) or JsonResponse(
        {"ok": True, "site": "Jungle Diff", "user": device.user.get_username(), "device": device.name})


def _games(request, device: Device):
    if request.method == "GET":
        rows = device.user.games.order_by("-received").values_list("uid", "id", "app_version", "received")
        return _slow_down(device, "lecture", 1000) or JsonResponse({"games": [
            {"uid": uid, "id": str(pk), "app_version": version, "sent_at": received.timestamp()}
            for uid, pk, version, received in rows]})
    refused = _slow_down(device, "envoi", settings.JD_UPLOADS_PER_HOUR)
    if refused:
        return refused
    if request.content_type != "application/json" or request.headers.get("Content-Encoding", "").lower() != "gzip":
        return _error("Le site attend du JSON compressé en gzip.", 415)
    try:
        length = int(request.headers.get("Content-Length") or 0)
    except ValueError:
        length = 0
    if length > package.MAX_BODY:
        return _error("Cette partie est trop lourde.", 413)
    body = request.read(package.MAX_BODY + 1)              # la limite vaut aussi sans Content-Length
    if len(body) > package.MAX_BODY:
        return _error("Cette partie est trop lourde.", 413)
    try:
        game, created = store(request, device, package.read(body))
    except package.Refused as e:
        return _error(e.message, e.status)
    log.info("Partie reçue (%s, %d Ko).", "nouvelle" if created else "remplacée", game.size // 1000)
    return JsonResponse({"ok": True, "id": str(game.pk), "url": f"/#/d/{game.pk}", "created": created},
                        status=201 if created else 200)


@transaction.atomic
def store(request, device: Device, pack: package.Package) -> tuple[Game, bool]:
    """Range la partie envoyée par cet appareil, s'il en a toujours le droit."""
    user = device.user
    user.lock()
    # Le corps peut finir d'arriver longtemps après le contrôle du code, qui a pu être révoqué entre-temps.
    if not Device.objects.filter(pk=device.pk, revoked=None, user__is_active=True,
                                 user__must_change_password=False).exists():
        raise package.Refused(_BAD_CODE, 401)
    game, created = keep(user, pack)
    if not created:
        journal.note_once_a_day(request, EventKind.GAME_REPLACED, user, device.name)
    return game, created


@transaction.atomic
def keep(user, pack: package.Package) -> tuple[Game, bool]:
    """Range la partie, ou remplace celle qui a le même identifiant dans ce compte. Sert aussi à la base d'essai."""
    user.lock()
    game, created = Game.objects.update_or_create(user=user, uid=pack.uid, defaults={
        "order": pack.order, "simulated": pack.simulated, "created": pack.created, "received": timezone.now(),
        "app_version": pack.app_version, "win": pack.win, "length": pack.length, "payload": pack.payload,
        "size": len(pack.payload), "map": Picture.keep(user, pack.map) if pack.map else None})
    tables.fill(game, pack.meta, pack.analysis)
    game.portraits.all().delete()
    Portrait.objects.bulk_create(Portrait(game=game, champion=champion, picture=Picture.keep(user, image))
                                 for champion, image in pack.portraits.items())
    Picture.drop_orphans(user)
    usage = user.usage()
    if usage["games"] > settings.JD_MAX_GAMES:             # l'exception annule tout ce qui précède
        raise package.Refused(f"Ton compte garde déjà {settings.JD_MAX_GAMES} parties, le maximum : "
                              "supprimes-en sur le site.", 413)
    if usage["bytes"] > settings.JD_MAX_BYTES:
        raise package.Refused("Ton compte n'a plus de place : supprime des parties sur le site.", 413)
    return game, created


ping = _with_device(_ping, ("GET",))
games = _with_device(_games, ("GET", "POST"))
