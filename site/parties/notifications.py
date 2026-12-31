"""Prévenir le téléphone du compte quand une partie envoyée est analysée.

Le téléphone s'abonne depuis la page « Compte ». À la fin d'une analyse, `announce` met une ligne par téléphone dans `PushNote`, et le
service `jungle-notifs` (commande `prevenir`), seul à sortir sur Internet, les envoie. Une analyse refaite après une mise à jour, ou
redemandée depuis la page, ne prévient personne : seulement ce qui vient d'arriver de l'appli.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_POST

from analyse import brief

from . import appairage, journal, limits, webpush
from .models import EventKind, Game, PlayerStat, PushNote, PushTarget, Releve, State

log = logging.getLogger(__name__)
MAX_TARGETS = 10                    # téléphones et navigateurs par compte
TOGETHER_S = 90                     # d'autres parties du même envoi sont en route : on les attend, pour une seule notification
LEASE_S = 120                       # le temps d'un envoi : au-delà, un autre essai peut le reprendre
RETRY_S = (30, 120, 600, 1800, 3600)       # après un échec passager, puis toutes les heures
OLD_S = 12 * 3600                   # plus vieille que ça, la nouvelle n'en est plus une
SESSION = "notif"                   # dans la session : l'abonnement de ce navigateur, coupé quand on se déconnecte
#: ce que la page « Compte » dit du dernier envoi
ERRORS = {
    "refused": "Le dernier envoi a été refusé. Retire cet appareil, puis réactive les notifications dessus.",
    "away": "Le dernier envoi n'est pas passé. Le site réessaie tout seul.",
}
_BAD = "Ce navigateur a donné une adresse que le site ne connaît pas."


# ---------------------------------------------------------------- mettre dans la file
def announce(job: Releve) -> None:
    """L'analyse de ce relevé vient de finir, bien ou mal. À appeler dans la même transaction."""
    if not Releve.objects.filter(pk=job.pk, announce=True).update(announce=False):
        return
    now = timezone.now()
    PushNote.objects.bulk_create(
        [PushNote(target=t, game_id=job.pk, created=now, after=now) for t in PushTarget.objects.filter(user=job.game.user_id)],
        ignore_conflicts=True)


@transaction.atomic
def claim() -> tuple[PushTarget, list[PushNote]] | None:
    """Les prochaines notifications à envoyer, toutes pour le même téléphone, ou rien."""
    now = timezone.now()
    PushNote.objects.filter(created__lt=now - timedelta(seconds=OLD_S)).delete()
    coming = Releve.objects.filter(game__user=OuterRef("target__user"), announce=True, state__in=(State.WAITING, State.RUNNING))
    due = PushNote.objects.select_for_update(skip_locked=True, of=("self",)).filter(after__lte=now)
    # Mot de passe remis à zéro sur le serveur : le compte a pu être volé, rien ne part avant que la personne ait choisi le sien.
    first = due.select_related("target").filter(target__user__is_active=True, target__user__must_change_password=False).filter(
        Q(game=None) | Q(created__lt=now - timedelta(seconds=TOGETHER_S)) | ~Exists(coming)).order_by("after", "pk").first()
    if first is None:
        return None
    notes = [first] + (list(due.filter(target=first.target).exclude(Q(pk=first.pk) | Q(game=None)).order_by("pk"))
                       if first.game_id else [])
    for note in notes:
        note.tries += 1
        note.after = now + timedelta(seconds=LEASE_S)
    PushNote.objects.bulk_update(notes, ["tries", "after"])
    return first.target, notes


# ---------------------------------------------------------------- ce que dit la notification
def _hour(at) -> str:
    """« à 21 h 40 », et le jour si ce n'est plus aujourd'hui."""
    at, today = timezone.localtime(at), timezone.localdate()
    clock = f"à {at.hour} h {at.minute:02d}"
    return clock if at.date() == today else f"hier {clock}" if at.date() == today - timedelta(days=1) \
        else f"le {at:%d/%m} {clock}"


def _work(game: Game) -> str:
    """Le titre de l'axe de travail, le même qu'en tête du résumé. Vide s'il n'y en a pas."""
    docs = game.documents()
    if not docs["analysis"]:
        return ""
    history = [{"id": str(pk), "digest": d} for pk, d in game.user.games.exclude(digest=None).values_list("pk", "digest")]
    meta = {**docs["meta"], "order": game.order, "created": game.created.timestamp(), "status": "done"}
    main = (brief.payload(str(game.pk), meta, docs["analysis"], history, game.user.rank)["brief"]["axes"] or {}).get("main")
    if not main or not main.get("title"):
        return ""
    title = main["title"].rstrip(".")
    return f"À travailler : {title[0].lower()}{title[1:]}." if main.get("state") == "rate" else title + "."


def tell(pk) -> dict | None:
    """La notification d'une partie : son résultat, l'heure de l'envoi, et quoi travailler. None si elle n'existe plus."""
    game = Game.objects.select_related("user").defer("digest").filter(pk=pk).first()
    if game is None:
        return None
    sent, path = f"Ta partie envoyée {_hour(game.received)}", f"/#/d/{game.pk}"
    if Releve.objects.filter(pk=pk, state=State.FAILED).exists():
        return {"title": "Analyse ratée", "body": f"{sent} n'a pas pu être analysée. Ouvre-la pour réessayer.", "path": path}
    me = PlayerStat.objects.filter(game=game, is_me=True).first()
    if me is None:
        return {"title": "Qui étais-tu ?", "body": f"{sent} est prête : dis quel champion tu jouais pour lire ton résumé.",
                "path": path}
    result = "Partie finie" if game.win is None else "Victoire" if game.win else "Défaite"
    score = "" if None in (me.kills, me.deaths, me.assists) else f" ({me.kills}/{me.deaths}/{me.assists})"
    try:
        work = _work(game)
    except Exception as e:                      # le résultat part quand même ; le message d'erreur citerait la partie
        log.error("Notification sans axe de travail (%s).", type(e).__name__)
        work = ""
    return {"title": f"{result} avec {me.champion_name}{score}", "body": f"{sent} est analysée. {work}".strip(), "path": path}


def message(target: PushTarget, notes: list[PushNote]) -> dict | None:
    """Ce qui est envoyé. La forme est celle du « Declarative Web Push » : un iPhone récent l'affiche même sans script."""
    if notes[0].game_id is None:
        told = {"title": "C'est bon", "body": "Tu recevras ici le résultat de tes parties.", "path": "/#/"}
    elif len(notes) == 1:
        told = tell(notes[0].game_id)
    else:
        told = {"title": f"{len(notes)} parties analysées", "body": "Tes résumés sont prêts.", "path": "/#/"}
    return told and {"web_push": 8030, "notification": {
        "title": told["title"][:120], "body": told["body"][:400], "lang": "fr", "dir": "ltr", "navigate": target.site + told["path"],
        "tag": _topic(notes)}}


def _topic(notes: list[PushNote]) -> str:
    """Le même pour un envoi refait, et muet : le numéro de la partie n'a pas à être lu par le service du navigateur."""
    what = "lot" if len(notes) > 1 else str(notes[0].game_id)
    return salted_hmac("parties.notifications", what, algorithm="sha256").hexdigest()[:32]


# ---------------------------------------------------------------- envoyer
def deliver(target: PushTarget, notes: list[PushNote]) -> bool:
    """Envoie ce que `claim` a pris. Rend faux si ce n'est pas passé."""
    mine = PushNote.objects.filter(pk__in=[n.pk for n in notes])
    told = message(target, notes)
    if told is None:                            # partie supprimée entre-temps
        mine.delete()
        return True
    wait = 0
    try:
        code, wait = webpush.send(target.endpoint, bytes(target.p256dh), bytes(target.auth), told, _topic(notes))
    except (OSError, http.client.HTTPException) as e:
        code = 0
        log.warning("Notification : le service du navigateur ne répond pas (%s).", type(e).__name__)
    except ValueError:                          # adresse ou clé devenue illisible : réessayer n'y changerait rien
        code = 400
    this = PushTarget.objects.filter(pk=target.pk)
    if code in (200, 201, 202, 204):
        mine.delete()
        this.update(last_ok=timezone.now(), error="")
        return True
    if code in (404, 410):                      # désinstallé, ou notifications coupées dans les réglages du téléphone
        this.delete()
        log.info("Un téléphone ne veut plus de notifications : il est retiré.")
        return False
    if code and code < 500 and code not in (408, 425, 429):
        mine.delete()
        this.update(error="refused")
        log.error("Notification refusée par le service du navigateur (%d).", code)
        return False
    delay = max(wait, RETRY_S[min(notes[0].tries, len(RETRY_S)) - 1])
    mine.update(after=timezone.now() + timedelta(seconds=min(delay, OLD_S)))
    this.update(error="away")
    if code:
        log.warning("Notification à renvoyer (%d).", code)
    return False


# ---------------------------------------------------------------- s'abonner, depuis la page « Compte »
def _print(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


def _refused(text: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": text}, status=status)


def _read(request) -> dict:
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@transaction.atomic
def _try_out(target: PushTarget) -> None:
    """Un envoi d'essai, tout de suite, même si le précédent attendait son tour."""
    now = timezone.now()
    target.notes.filter(game=None).delete()
    PushNote.objects.bulk_create([PushNote(target=target, created=now, after=now)], ignore_conflicts=True)


@require_POST
def subscribe(request):
    """Ce navigateur veut être prévenu : {"endpoint", "p256dh", "auth", "name"}. Un premier envoi part aussitôt, pour le voir marcher."""
    wait = limits.hit(limits.key("notif", request.user.pk), 30, 3600)
    if wait:
        return _refused("Trop d'essais d'affilée : réessaie plus tard.", 429)
    data = _read(request)
    endpoint, name = data.get("endpoint"), data.get("name")
    if not isinstance(endpoint, str) or not webpush.allowed(endpoint):
        return _refused(_BAD)
    try:
        p256dh, auth = webpush.unb64(data["p256dh"]), webpush.unb64(data["auth"])
    except (KeyError, TypeError, ValueError):
        return _refused(_BAD)
    if len(auth) != 16 or not webpush.readable_key(p256dh):
        return _refused(_BAD)
    name = re.sub(r"[^\w '.()-]", "", name)[:40].strip() if isinstance(name, str) else ""
    now, user = timezone.now(), request.user
    with transaction.atomic():
        user.lock()
        known = PushTarget.objects.filter(endpoint_hash=_print(endpoint)).first()
        mine = known is not None and known.user_id == user.pk
        if not mine and user.push_targets.count() >= MAX_TARGETS:
            return _refused(f"Tu as déjà {MAX_TARGETS} appareils prévenus : retires-en un d'abord.", 409)
        if known and not mine:                  # le même navigateur, avec un autre compte : il ne reçoit plus que pour celui-ci
            known.delete()
        target, _new = PushTarget.objects.update_or_create(endpoint_hash=_print(endpoint), defaults={
            "user": user, "endpoint": endpoint, "p256dh": p256dh, "auth": auth, "name": name or "Navigateur",
            "site": appairage.site_address(request), "error": ""}, create_defaults={
            "user": user, "endpoint": endpoint, "p256dh": p256dh, "auth": auth, "name": name or "Navigateur",
            "site": appairage.site_address(request), "error": "", "created": now})
        _try_out(target)
        if not mine:
            journal.note(request, EventKind.PUSH_ON, user, target.name)
    request.session[SESSION] = target.pk
    return JsonResponse({"ok": True})


@require_POST
def known(request):
    """Ce navigateur est-il abonné à ce compte ? {"endpoint"} → {"known"}. Le rattache aussi à la session du moment."""
    endpoint = _read(request).get("endpoint")
    target = request.user.push_targets.filter(endpoint_hash=_print(endpoint)).first() if isinstance(endpoint, str) else None
    if target and request.session.get(SESSION) != target.pk:
        request.session[SESSION] = target.pk
    return JsonResponse({"ok": True, "known": target is not None})


@require_POST
def test(request, pk):
    target = get_object_or_404(PushTarget, pk=pk, user=request.user)
    if limits.hit(limits.key("notif", request.user.pk), 30, 3600):
        messages.warning(request, "Trop d'essais d'affilée : réessaie plus tard.")
    else:
        _try_out(target)
        messages.success(request, f"Un essai part vers « {target.name} » : il arrive dans quelques secondes.")
    return redirect("/compte/#notifications")


@require_POST
def remove(request, pk):
    target = get_object_or_404(PushTarget, pk=pk, user=request.user)
    target.delete()
    journal.note(request, EventKind.PUSH_OFF, request.user, target.name)
    messages.success(request, f"« {target.name} » ne reçoit plus de notifications.")
    return redirect("/compte/#notifications")


def forget_this_browser(request) -> None:
    """Déconnexion : ce navigateur ne reçoit plus rien de ce compte."""
    if request.user.is_authenticated and request.session.get(SESSION):
        PushTarget.objects.filter(pk=request.session[SESSION], user=request.user).delete()


def keep_only_this_browser(request) -> int:
    """Mot de passe changé : les autres navigateurs sont déconnectés, ils ne reçoivent donc plus rien non plus."""
    return request.user.push_targets.exclude(pk=request.session.get(SESSION)).delete()[0]


def shown(user) -> list[dict]:
    """Les appareils prévenus, pour la page « Compte »."""
    return [{"pk": t.pk, "name": t.name, "created": t.created, "last_ok": t.last_ok, "error": ERRORS.get(t.error, "")}
            for t in user.push_targets.all()]
