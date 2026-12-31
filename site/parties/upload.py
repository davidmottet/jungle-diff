"""Réception des relevés envoyés par le plugin (jeton d'appareil, jamais de cookie).

Rien n'est analysé ici : la partie est contrôlée, rangée, et mise dans la file du service d'analyse (analyses.py).
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import analyses, appairage, errors, journal, limits, package
from .models import Device, EventKind, Game, Picture, Portrait, Releve, State

log = logging.getLogger(__name__)
_BEARER = re.compile(r"Bearer (jd_[A-Za-z0-9_-]{43})")
_BAD_CODE = "Code de connexion refusé : il est faux ou a été révoqué. Crée-en un autre sur le site."


def _error(message: str, status: int, code: str = "", **headers) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message, **({"code": code} if code else {})}, status=status,
                        headers={k.replace("_", "-"): str(v) for k, v in headers.items()})


def _device(request) -> Device | None:
    """L'appareil du jeton. Avec 256 bits de hasard, un jeton ne se devine pas : inutile de compter les essais."""
    m = _BEARER.fullmatch(request.headers.get("Authorization", ""))
    if not m:
        return None
    device = Device.objects.select_related("user").filter(
        token_hash=Device.fingerprint(m.group(1)), revoked=None, user__is_active=True).first()
    if device and device.last_used is None and appairage.too_late(device):
        return None
    now = timezone.now()
    if device and (device.last_used is None or now - device.last_used > timedelta(minutes=1)):
        Device.objects.filter(pk=device.pk).update(last_used=now)
    return device


def _with_device(view, methods, temporary_password_ok: bool = False):
    """Vue ouverte sans session, mais fermée sans jeton valable."""
    def wrapped(request):
        if request.method not in methods:
            return _error("Méthode refusée.", 405, Allow=", ".join(methods))
        device = _device(request)
        if not device:
            return _error(_BAD_CODE, 401, WWW_Authenticate="Bearer")
        if device.user.must_change_password and not temporary_password_ok:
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
        return _error(e.message, e.status, e.code)
    log.info("Partie reçue (%s, %d Ko).", "nouvelle" if created else "remplacée", len(body) // 1000)
    return JsonResponse({"ok": True, "id": str(game.pk), "url": f"/#/d/{game.pk}", "created": created},
                        status=201 if created else 200)


@transaction.atomic
def _unlink(request, device: Device):
    """« Délier » dans l'appli : cet ordinateur se retire lui-même. Son jeton ne permet pas d'en retirer un autre."""
    device.user.lock()                                     # un envoi en cours finit avant, ou sera refusé
    if Device.objects.filter(pk=device.pk, revoked=None).update(revoked=timezone.now()):
        journal.note(request, EventKind.UNLINKED, device.user, device.name)
    return JsonResponse({"ok": True})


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
    releve = pack.releve
    known = {"order": releve["order"], "simulated": releve["simulated"], "app_version": releve["plugin"],
             "created": datetime.fromtimestamp(releve["created"], UTC), "received": timezone.now(),
             "map": Picture.keep(user, pack.map) if pack.map else None}
    game, created = Game.objects.defer("payload", "digest").update_or_create(
        user=user, uid=releve["uid"], defaults=known,
        create_defaults={**known, "length": releve["capture"]["length"], "payload": b"{}", "size": 1})
    _queue(game, pack)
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


def _queue(game: Game, pack: package.Package) -> None:
    """Range le relevé et demande son analyse. Le débrief déjà là reste en place jusqu'au suivant."""
    me = (pack.releve["me"] or {}).get("champion", "")
    job = Releve.objects.select_for_update().filter(pk=game.pk).first() or Releve(game=game, ticket=0)
    if job.ticket and bytes(job.data) == pack.data and job.state == State.DONE and game.computed_version == job.version:
        return                                             # le même relevé, déjà analysé
    if me != job.sent_me:                                  # joueur corrigé sur le Mac : c'est le dernier choix qui compte
        job.chosen = ""
    if job.chosen not in {p["champion"] for p in pack.releve["players"]}:
        job.chosen = ""
    job.data, job.size, job.plugin, job.sent_me = pack.data, len(pack.data), pack.releve["plugin"], me
    job.state, job.ticket, job.background, job.asked = State.WAITING, job.ticket + 1, False, timezone.now()
    job.started, job.tries, job.error, job.announce = None, 0, "", True
    job.save()
    if not game.computed_version:                          # jamais analysée : la liste montre au moins ses chiffres de fin
        analyses.put_stand_in(game, job)


ping = _with_device(_ping, ("GET",))
games = _with_device(_games, ("GET", "POST"))
unlink = _with_device(_unlink, ("POST",), temporary_password_ok=True)
