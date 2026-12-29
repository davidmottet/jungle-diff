"""Lecture par la page du site : les mêmes formes que l'appli Mac, limitées au compte connecté."""
from __future__ import annotations

import gzip
import json
import re

from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from analyse import __version__ as ANALYSIS, geo, rules
from config import __version__ as SITE

from . import journal, style
from .models import EventKind, Game, Moment, Picture, PlayerStat, Portrait

PAGE = 20
_CHAMPION = re.compile(r"[A-Za-z0-9]{1,30}")


def _mine(request, pk) -> Game:
    """La partie `pk` si elle est à ce compte ; sinon 404, comme si elle n'existait pas."""
    return get_object_or_404(Game.objects.defer("payload"), pk=pk, user=request.user)


@require_GET
def version(request):
    return JsonResponse({"version": SITE, "demo": False})


@require_GET
def rules_page(request):
    return JsonResponse(rules.build())


def with_me(games):
    """Ces parties, avec dans `mine` la ligne du joueur du compte (liste vide si personne n'a été désigné)."""
    return games.prefetch_related(Prefetch("players", PlayerStat.objects.filter(is_me=True), to_attr="mine"))


def row(game: Game, moments: dict) -> dict:
    me = game.mine[0] if game.mine else None
    return {"id": str(game.pk), "created": game.created.timestamp(), "received": game.received.timestamp(),
            "simulated": game.simulated, "length": game.length, "champion": me and me.champion,
            "champion_name": me and me.champion_name, "role": (me and me.role) or None, "win": game.win,
            "kills": me and me.kills, "deaths": me and me.deaths, "assists": me and me.assists,
            "moments": moments, "app_version": game.app_version}


def _filtered(request, games):
    champion = request.GET.get("champion", "")
    if not champion:
        return games
    if not _CHAMPION.fullmatch(champion):
        return games.none()
    return games.filter(pk__in=PlayerStat.objects.filter(is_me=True, champion=champion).values("game"))


@require_GET
def games(request):
    """Une page de la liste. Filtres : `?champion=X&win=1|0&page=N`."""
    mine = request.user.games.all()
    champions = PlayerStat.objects.filter(game__user=request.user, is_me=True).values("champion").annotate(
        games=Count("pk"), champion_name=Max("champion_name")).order_by("-games", "champion")
    found = _filtered(request, mine)
    if request.GET.get("win") in ("0", "1"):
        found = found.filter(win=request.GET["win"] == "1")
    total = found.count()
    pages = max(1, -(-total // PAGE))
    asked = request.GET.get("page", "1")
    page = min(pages, max(1, int(asked))) if re.fullmatch(r"\d{1,6}", asked, re.ASCII) else 1
    rows = list(with_me(found.defer("payload", "digest").order_by("-created", "-id"))[(page - 1) * PAGE:page * PAGE])
    moments = {m.pop("game"): m for m in Moment.objects.filter(game__in=[g.pk for g in rows]).values("game").annotate(
        won=Count("pk", Q(verdict="good")), lost=Count("pk", Q(verdict="bad")))}
    return JsonResponse({
        "games": [row(g, moments.get(g.pk)) for g in rows], "total": total, "page": page, "pages": pages,
        "all": mine.count(), "champions": list(champions),
        "devices": request.user.devices.filter(revoked=None).count()})


@require_POST
@transaction.atomic
def delete_game(request, pk):
    request.user.lock()
    _mine(request, pk).delete()
    Picture.drop_orphans(request.user)
    journal.note(request, EventKind.GAME_DELETED, request.user)
    return JsonResponse({"ok": True})


@require_GET
def session(request, pk):
    """Le débrief, dans la forme de l'appli. Les documents sont recollés tels que rangés, sans les relire."""
    game = get_object_or_404(Game.objects.only("id", "payload", "app_version"), pk=pk, user=request.user)
    head = json.dumps({"id": str(game.pk), "readonly": True, "camps": geo.load_camps(), "has_frames": False,
                       "client": {"enabled": False, "have": False}, "version": ANALYSIS, "job": None},
                      ensure_ascii=False).encode()
    body = head[:-1] + b"," + game.payload_bytes()[1:]
    response = HttpResponse(content_type="application/json; charset=utf-8", headers={"Vary": "Accept-Encoding, Cookie"})
    if "gzip" in request.headers.get("Accept-Encoding", ""):
        body = gzip.compress(body, 5, mtime=0)
        response["Content-Encoding"] = "gzip"
    response.content = body
    return response


def _picture(picture: Picture | None):
    if picture is None:
        raise Http404
    return HttpResponse(bytes(picture.data), content_type=picture.mime,
                        headers={"Cache-Control": "private, max-age=3600", "Vary": "Cookie",
                                 "Content-Disposition": "inline"})


@require_GET
def game_map(request, pk):
    return _picture(Picture.objects.filter(pk=_mine(request, pk).map_id).first())


@require_GET
def portrait(request, pk, champion):
    if not _CHAMPION.fullmatch(champion):
        raise Http404
    try:
        found = Portrait.objects.select_related("picture").get(game=_mine(request, pk), champion=champion)
    except Portrait.DoesNotExist:
        raise Http404 from None
    return _picture(found.picture)


@require_GET
def style_page(request):
    """Le style de jeu, comme dans l'appli. Filtres : `?champion=X&role=jungle|all`."""
    champion = request.GET.get("champion", "")
    if champion and not _CHAMPION.fullmatch(champion):
        champion = ""
    games = with_me(request.user.games.only("id", "created", "digest", "skipped").order_by("-created"))
    out = style.report(games, champion or None, request.GET.get("role", "jungle"))
    if out is None:
        return JsonResponse({"ok": False, "error": "Le style de jeu n'a pas pu être calculé."}, status=500)
    return JsonResponse(out)
