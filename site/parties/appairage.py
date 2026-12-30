"""Relier un ordinateur à un compte, sans rien copier (inspiré de l'autorisation d'appareil, RFC 8628).

1. L'appli, qui ne présente rien, reçoit une demande secrète (256 bits) et un code court à montrer.
2. Elle ouvre /relier/?code=… : la personne connectée compare le code, puis choisit « Autoriser » ou « Refuser ».
3. L'appli redemande où ça en est avec sa demande secrète. Après un accord, elle reçoit son jeton d'appareil.

La réponse qui donne le jeton peut se perdre en route. Pour la redonner sans garder le jeton, le site ne le tire pas au
hasard : il le calcule à partir de la demande secrète et de sa propre clé (HMAC-SHA-256). La base n'a que l'empreinte de la
demande et celle du jeton. Seul l'ordinateur qui a la demande peut donc faire refaire le calcul, pendant une minute, et
plus du tout dès que le jeton a servi. Une copie de la base, même avec la clé du site, ne permet pas de retrouver un jeton.

Un code faux, périmé ou déjà utilisé par quelqu'un d'autre reçoit la même réponse. Verrous : le compte d'abord, la demande
ensuite, partout dans le même ordre.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import errors, journal, limits
from .models import Device, EventKind, Pairing, PairingState, User

LIFE_S = 600                        # durée de vie d'une demande
EVERY_S = 3                         # délai demandé à l'appli entre deux questions
AGAIN_S = 60                        # après l'accord ou la première remise du jeton : le temps d'une coupure
UNUSED = timedelta(hours=1)         # un ordinateur accordé qui n'a jamais rien demandé est retiré après ce délai
QUARTER = 900
NEW_PER_ADDRESS = 10                # demandes par quart d'heure
WAITING_MAX = 1000                  # demandes en cours dans tout le site : la table ne se remplit pas sans fin
ASKED_PER_MINUTE = 40               # questions d'une même demande ; l'appli en pose une vingtaine
WRONG_SECRETS = 60                  # demandes inconnues, par adresse et par quart d'heure
WRONG_CODES = 20                    # codes faux, par compte et par quart d'heure ; le double par adresse
MAX_BODY = 2000

#: ni 0 ni O, ni 1 ni I ni L, et aucune voyelle : le code se compare d'un coup d'œil et n'écrit jamais un mot
LETTERS = "23456789BCDFGHJKMNPQRSTVWXZ"
_CODE = re.compile(r"[%s]{4}-[%s]{2}" % (LETTERS, LETTERS))
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}")


def connection_code(request, token: str) -> str:
    """« https://ce-site#jd_… » : ce que l'appli attend, ici comme sur la page « Appareils »."""
    return f"{site_address(request)}#{token}"


def site_address(request) -> str:
    return f"{request.scheme}://{request.get_host().replace('[::1]', 'localhost')}"


def room(user) -> bool:
    """Ce compte peut-il relier un ordinateur de plus ? Un accord que l'appli n'a pas encore pris compte aussi."""
    coming = user.pairings.filter(state=PairingState.GRANTED, device=None, expires__gt=timezone.now()).count()
    return user.devices.filter(revoked=None).count() + coming < settings.JD_MAX_DEVICES


# ---------------------------------------------------------------- ce que demande l'appli
def _fingerprint(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _code_key(code: str) -> str:
    return limits.key("code-court", code)


def _token(secret: str) -> str:
    """Toujours le même jeton pour la même demande secrète : voir l'en-tête de ce fichier."""
    digest = salted_hmac("parties.appairage.jeton", secret, algorithm="sha256").digest()
    return "jd_" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _error(message: str, status: int, wait: int = 0) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message}, status=status, headers={"Retry-After": str(wait)} if wait else {})


def _for_the_app(view):
    """Vue ouverte sans session ni jeton : elle ne prend qu'un petit objet JSON, et ne regarde aucun cookie."""
    def wrapped(request):
        if request.method != "POST":
            response = _error("Méthode refusée.", 405)
            response["Allow"] = "POST"
            return response
        if request.content_type != "application/json":
            return _error("Le site attend du JSON.", 415)
        raw = request.read(MAX_BODY + 1)
        try:
            body = json.loads(raw) if len(raw) <= MAX_BODY else None
        except (ValueError, RecursionError):
            body = None
        return view(request, body) if isinstance(body, dict) else _error("Le site n'a pas compris cette demande.", 400)
    return login_not_required(csrf_exempt(wrapped))


def _clean(value, default: str = "") -> str:
    """Un texte court venu de l'appli, sans caractère invisible : il sera lu par quelqu'un qui doit décider."""
    text = "".join(c if c.isprintable() else " " for c in value[:200]) if isinstance(value, str) else ""
    return " ".join(text.split())[:40] or default


@_for_the_app
def start(request, body: dict):
    wait = limits.hit(limits.key("appairage", limits.network(request.visitor)), NEW_PER_ADDRESS, QUARTER)
    if wait:
        return _error("Trop de demandes d'affilée : réessaie plus tard.", 429, wait)
    tidy()
    now = timezone.now()
    if Pairing.objects.filter(expires__gt=now).count() >= WAITING_MAX:
        return _error("Le site a trop de demandes en cours : réessaie dans quelques minutes.", 429, AGAIN_S)
    for _ in range(5):
        secret, picked = secrets.token_urlsafe(32), "".join(secrets.choice(LETTERS) for _ in range(6))
        code = picked[:4] + "-" + picked[4:]
        try:
            with transaction.atomic():
                Pairing.objects.create(
                    secret_hash=_fingerprint(secret), code_hash=_code_key(code), name=_clean(body.get("nom"), "Ordinateur"),
                    system=_clean(body.get("systeme")), network=journal.truncated(request.visitor), created=now,
                    expires=now + timedelta(seconds=LIFE_S))
        except IntegrityError:                             # ce code court est déjà pris : on en tire un autre
            continue
        return JsonResponse({"demande": secret, "code": code, "page": "/relier/?" + urlencode({"code": code}),
                             "expire": LIFE_S, "intervalle": EVERY_S}, status=201)
    return _error("Le site n'a pas pu créer de code : réessaie.", 503)


@_for_the_app
def wait(request, body: dict):
    """Inconnue, périmée ou déjà servie : la réponse est la même, « expire »."""
    secret, over = body.get("demande"), JsonResponse({"etat": "expire"})
    known = isinstance(secret, str) and _SECRET.fullmatch(secret) and Pairing.objects.filter(
        secret_hash=_fingerprint(secret), expires__gt=timezone.now()).first()
    if known:
        left = limits.hit(limits.key("appairage-attente", known.pk), ASKED_PER_MINUTE, 60)
    else:
        left = limits.hit(limits.key("appairage-inconnu", limits.network(request.visitor)), WRONG_SECRETS, QUARTER)
    if left:
        return _error("Trop de questions d'affilée : attends un peu.", 429, left)
    if not known:
        return over
    if known.state != PairingState.GRANTED:
        return JsonResponse({"etat": "refuse" if known.state == PairingState.REFUSED else "attente"})
    token = _hand_over(known, secret)
    return JsonResponse({"etat": "accepte", "code_connexion": connection_code(request, token)}) if token else over


@transaction.atomic
def _hand_over(known: Pairing, secret: str) -> str | None:
    """Le jeton de cette demande accordée. L'appareil est créé la première fois ; ensuite, une minute pour le redemander."""
    try:
        known.user.lock()
    except User.DoesNotExist:                              # compte supprimé à l'instant
        return None
    now = timezone.now()
    pairing = Pairing.objects.select_for_update(of=("self",)).select_related("user", "device").filter(
        pk=known.pk, state=PairingState.GRANTED, expires__gt=now, user__is_active=True).first()
    if pairing is None:
        return None
    token, device = _token(secret), pairing.device
    if device is None:
        pairing.device = Device.issue(pairing.user, pairing.name, token)[0]
        pairing.expires = now + timedelta(seconds=AGAIN_S)
        pairing.save(update_fields=["device", "expires"])
        return token
    # Déjà utilisé : il est arrivé. Une autre empreinte : la clé du site vient de changer.
    fresh = device.revoked is None and device.last_used is None and device.token_hash == Device.fingerprint(token)
    return token if fresh else None


# ---------------------------------------------------------------- la page où l'on répond
def _too_many(request) -> int:
    """Compte un code essayé, avant de le chercher. Un code juste est rendu ensuite (_found)."""
    return max(limits.hit(*counter) for counter in _counters(request))


def _counters(request) -> list[tuple[str, int, int]]:
    return [(limits.key("code-compte", request.user.pk), WRONG_CODES, QUARTER),
            (limits.key("code-adresse", limits.network(request.visitor)), 2 * WRONG_CODES, QUARTER)]


def _find(request, code: str) -> Pairing | None:
    """La demande de ce code, si elle attend une réponse ou si c'est ce compte qui a répondu."""
    pairing = Pairing.objects.select_related("device").filter(code_hash=_code_key(code)).first()
    if pairing is None or not (pairing.user_id == request.user.pk
                               or pairing.state == PairingState.WAITING and pairing.expires > timezone.now()):
        return None
    for counter, _limit, _window in _counters(request):
        limits.release(counter)
    return pairing


def _elsewhere(request, pairing: Pairing) -> bool:
    """L'appli et ce navigateur sont-ils sur deux réseaux ? Une adresse IPv4 et une IPv6 ne se comparent pas."""
    here, there = journal.truncated(request.visitor), pairing.network
    return bool(here and there) and (":" in here) == (":" in there) and here != there


def _show(request, case: str, status: int = 200, **more):
    return render(request, "relier.html", {"case": case, "max_devices": settings.JD_MAX_DEVICES, **more}, status=status)


@require_http_methods(["GET", "POST"])
def link_page(request):
    """« Relier cet ordinateur ? » Ouvrir ce lien n'accorde rien : il faut un clic, avec le jeton anti-CSRF de la page."""
    typed = request.GET.get("code", "").strip().upper()
    if not typed:
        return _show(request, "absent", 400)
    left = _too_many(request)
    if left:
        response = errors.respond(request, 429, "Trop de codes essayés. Attends un quart d'heure, puis recommence depuis "
                                                "l'appli.")
        response["Retry-After"] = str(left)
        return response
    pairing = _find(request, typed) if _CODE.fullmatch(typed) else None
    if pairing is None:
        return _show(request, "faux", 404)
    if request.method == "POST":
        answer = request.POST.get("reponse")
        if answer not in ("oui", "non"):
            return errors.respond(request, 400)
        if pairing.state == PairingState.WAITING and not _decide(request, pairing.pk, answer == "oui"):
            return _show(request, "complet", 409)
        return redirect("/relier/?" + urlencode({"code": typed}))      # la page dit ce qui a été répondu, et par qui
    if pairing.state == PairingState.WAITING:
        return _show(request, "question", pairing=pairing, code=typed, elsewhere=_elsewhere(request, pairing))
    if pairing.state == PairingState.REFUSED:
        return _show(request, "refuse", pairing=pairing)
    late = pairing.device is None and pairing.expires <= timezone.now() or pairing.device and pairing.device.revoked
    return _show(request, "tard" if late else "accorde", pairing=pairing)


@transaction.atomic
def _decide(request, pk: str, yes: bool) -> bool:
    """Range la réponse de ce compte. Faux si le compte a déjà trop d'ordinateurs : la demande attend alors toujours."""
    request.user.lock()
    now = timezone.now()
    # Deux réponses en même temps : la deuxième attend ici, puis ne trouve plus rien à décider.
    pairing = Pairing.objects.select_for_update().filter(pk=pk, state=PairingState.WAITING, expires__gt=now).first()
    if pairing is None:
        return True
    if yes and not room(request.user):
        return False
    pairing.user = request.user
    pairing.state = PairingState.GRANTED if yes else PairingState.REFUSED
    pairing.expires = max(pairing.expires, now + timedelta(seconds=AGAIN_S))
    pairing.save(update_fields=["user", "state", "expires"])
    journal.note(request, EventKind.PAIRED if yes else EventKind.PAIR_REFUSED, request.user, pairing.name)
    return True


# ---------------------------------------------------------------- ménage
@transaction.atomic
def _retire(device: Device) -> None:
    try:
        device.user.lock()
    except User.DoesNotExist:                              # le compte vient de partir, avec ses appareils
        return
    if Device.objects.filter(pk=device.pk, last_used=None, revoked=None).update(revoked=timezone.now()):
        journal.note(None, EventKind.UNUSED, device.user, device.name)


def _stale():
    """Les ordinateurs accordés dont le jeton n'a jamais servi. Un code à copier, lui, peut attendre."""
    return Device.objects.select_related("user").filter(
        pairing__isnull=False, last_used=None, revoked=None, created__lt=timezone.now() - UNUSED)


def too_late(device: Device) -> bool:
    """À la première utilisation d'un jeton : est-ce trop tard ? Le ménage n'est peut-être pas encore passé."""
    if not _stale().filter(pk=device.pk).exists():
        return False
    _retire(device)
    return True


def tidy() -> None:
    """Retire les ordinateurs jamais venus, puis efface les demandes finies. Une demande garde sa ligne assez longtemps pour
    que la page dise encore ce qui a été répondu, et pour que son ordinateur ait été retiré avant elle s'il le faut."""
    for device in _stale():
        _retire(device)
    now = timezone.now()
    Pairing.objects.filter(state=PairingState.WAITING, expires__lt=now).delete()
    Pairing.objects.filter(expires__lt=now - UNUSED).delete()
