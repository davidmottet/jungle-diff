"""Ce que lit et demande la page du site, limité au compte connecté. Les formes sont celles des pages de `analyse/web`."""
from __future__ import annotations

import gzip
import json
import re

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F, Max, Prefetch, Q
from django.db.models.functions import Concat
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from analyse import __version__ as ANALYSIS, axes, brief, geo, rules, style as digests
from config import __version__ as SITE

from . import analyses, journal, limits, style
from .models import EventKind, Game, Moment, Picture, PlayerStat, Portrait, Releve, State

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


def with_state(games):
    """Ces parties, avec dans `state` où en est leur analyse (vide : reçues avant la version 0.7, sans relevé), et dans
    `asked_me` le joueur désigné, même si l'analyse ne l'a pas encore pris en compte."""
    return games.annotate(state=F("releve__state"), asked_me=Concat("releve__chosen", "releve__sent_me"))


def _candidates(games) -> dict:
    """Pour les parties où personne n'est désigné : les joueurs parmi lesquels se choisir."""
    unknown = [g.pk for g in games if not g.mine and g.state and not g.asked_me]
    out: dict = {pk: [] for pk in unknown}
    for p in PlayerStat.objects.filter(game__in=unknown).order_by("pk") if unknown else ():
        out[p.game_id].append({"champion": p.champion, "champion_name": p.champion_name, "team": p.team, "role": p.role})
    return out


def row(game: Game, moments: dict, who: list | None = None) -> dict:
    me = game.mine[0] if game.mine else None
    return {"id": str(game.pk), "created": game.created.timestamp(), "received": game.received.timestamp(),
            "simulated": game.simulated, "length": game.length, "champion": me and me.champion,
            "champion_name": me and me.champion_name, "role": (me and me.role) or None, "win": game.win,
            "kills": me and me.kills, "deaths": me and me.deaths, "assists": me and me.assists,
            "moments": moments, "app_version": game.app_version, "analysis": game.state or "alone",
            "who": who or None}


def _filtered(request, games):
    champion = request.GET.get("champion", "")
    if not champion:
        return games
    if not _CHAMPION.fullmatch(champion):
        return games.none()
    return games.filter(pk__in=PlayerStat.objects.filter(is_me=True, champion=champion).values("game"))


def _past(user) -> list[dict]:
    """Les résumés de tes parties, dans l'ordre où elles ont été jouées."""
    return digests.played([{"id": str(pk), "digest": d}
                           for pk, d in user.games.exclude(digest=None).values_list("pk", "digest")])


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
    rows = list(with_me(with_state(found).defer("payload", "digest").order_by("-created", "-id"))[(page - 1) * PAGE:page * PAGE])
    moments = {m.pop("game"): m for m in Moment.objects.filter(game__in=[g.pk for g in rows]).values("game").annotate(
        won=Count("pk", Q(verdict="good")), lost=Count("pk", Q(verdict="bad")))}
    who = _candidates(rows)
    past = _past(request.user)
    mains = dict(zip((d["id"] for d in past), axes.mains(past)))
    return JsonResponse({
        "games": [dict(row(g, moments.get(g.pk), who.get(g.pk)), axis=mains.get(str(g.pk))) for g in rows],
        "trend": axes.trend(past), "total": total, "page": page, "pages": pages,
        "all": mine.count(), "pending": analyses.pending(request.user), "champions": list(champions),
        "devices": request.user.devices.filter(revoked=None).exclude(last_used=None).count()})     # vraiment reliés


@require_POST
@transaction.atomic
def delete_game(request, pk):
    request.user.lock()
    _mine(request, pk).delete()
    Picture.drop_orphans(request.user)
    journal.note(request, EventKind.GAME_DELETED, request.user)
    return JsonResponse({"ok": True})


def _job(request, pk) -> tuple[Game, Releve | None]:
    """La partie, et l'état de son analyse, sans rien charger de lourd."""
    game = _mine(request, pk)
    return game, Releve.objects.defer("data").filter(pk=pk).first()


def _status(game: Game, job: Releve | None) -> dict:
    return {**analyses.status(game, job), "chosen": job.me if job else None}


@require_GET
def session(request, pk):
    """Le débrief, dans la forme de l'appli. Les documents sont recollés tels que rangés, sans les relire."""
    # L'état d'abord : si l'analyse finit entre les deux lectures, la page le verra et rechargera.
    status = _status(*_job(request, pk))
    game = get_object_or_404(Game.objects.only("id", "payload", "app_version"), pk=pk, user=request.user)
    head = json.dumps({"id": str(game.pk), "readonly": True, "camps": geo.load_camps(), "has_frames": False,
                       "client": {"enabled": False, "have": False}, "version": ANALYSIS, "job": None, "site": status},
                      ensure_ascii=False).encode()
    body = head[:-1] + b"," + game.payload_bytes()[1:]
    response = HttpResponse(content_type="application/json; charset=utf-8", headers={"Vary": "Accept-Encoding, Cookie"})
    if "gzip" in request.headers.get("Accept-Encoding", ""):
        body = gzip.compress(body, 5, mtime=0)
        response["Content-Encoding"] = "gzip"
    response.content = body
    return response


@require_GET
def state(request, pk):
    """Où en est l'analyse : ce que la page redemande en attendant."""
    return JsonResponse(_status(*_job(request, pk)))


def _refused(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message}, status=status)


def _ask(request, pk, chosen: str | None = None) -> JsonResponse:
    """Redemande l'analyse de cette partie, au besoin en changeant de joueur."""
    game, job = _job(request, pk)
    if job is None:
        return _refused("Cette partie vient d'une ancienne version de l'appli : renvoie-la depuis ton Mac pour changer ça.",
                        409)
    if chosen is not None and not PlayerStat.objects.filter(game=game, champion=chosen).exists():
        return _refused("Ce champion n'est pas dans cette partie.")
    wait = limits.hit(limits.key("analyse", request.user.pk), settings.JD_ACTIONS_PER_HOUR, 3600)
    if wait:
        return _refused("Trop d'analyses demandées d'affilée : réessaie plus tard.", 429)
    mine = Releve.objects.filter(pk=pk)
    if chosen is not None:
        if chosen == job.me and job.state != State.FAILED:
            return JsonResponse({"ok": True, **_status(game, job)})
        mine.update(chosen=chosen)
    analyses.ask(mine)
    return JsonResponse({"ok": True, **_status(*_job(request, pk))})


@require_POST
@transaction.atomic
def choose_me(request, pk):
    """« Qui es-tu dans cette partie ? » : {"champion": …}. L'analyse est refaite de ce point de vue."""
    try:
        champion = json.loads(request.body)["champion"]
    except (ValueError, KeyError, TypeError):
        champion = None
    if not isinstance(champion, str) or not _CHAMPION.fullmatch(champion):
        return _refused("Choisis un champion de cette partie.")
    request.user.lock()
    return _ask(request, pk, champion)


@require_POST
@transaction.atomic
def analyse_again(request, pk):
    request.user.lock()
    return _ask(request, pk)


@require_GET
def brief_page(request, pk):
    """Le résumé court, avec les parties d'avant pour « d'habitude » et l'objectif."""
    job = _job(request, pk)[1]
    game = get_object_or_404(Game.objects.only("payload", "order", "created"), pk=pk, user=request.user)
    docs = game.documents()
    history = [{"id": str(g), "digest": d} for g, d in
               request.user.games.exclude(digest=None).values_list("pk", "digest")]
    coming = bool(job) and job.state in (State.WAITING, State.RUNNING)
    meta = {**docs["meta"], "order": game.order, "created": game.created.timestamp(),
            "status": "done" if docs["analysis"] else "captured"}
    out = brief.payload(str(game.pk), meta, docs["analysis"], history, request.user.rank)
    told = out["brief"]
    told["pending"] = coming
    if not docs["analysis"]:                                # les phrases de l'appli parlent du replay : ici, il est déjà lu
        if out["stage"] == "attente" or told["case"] == "qui":
            told["made"], told["missing"] = None, "Le résumé complet arrive avec l'analyse : cette page se complète toute seule."
        if not coming:
            told["missing"] = analyses.status(game, job)["text"] + " Ouvre la partie pour la relancer."
            told["action"] = {"text": "Ouvrir la partie", "tab": "conclusion"}
            told["title"] = "Pas de résumé pour l'instant." if out["stage"] == "attente" else told["title"]
    elif job is None and told["case"] == "incomplet":
        told["missing"] = style.RESEND
    return JsonResponse(out)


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
    """Le style de jeu, comme dans l'appli. Filtres : `?champion=X&role=jungle|top|middle|bottom|utility|all` ; sans rôle, celui que tu joues le plus."""
    champion = request.GET.get("champion", "")
    if champion and not _CHAMPION.fullmatch(champion):
        champion = ""
    games = with_me(with_state(request.user.games.only("id", "created", "digest", "skipped")).order_by("-created"))
    out = style.report(games, champion or None, request.GET.get("role"))
    if out is None:
        return JsonResponse({"ok": False, "error": "Le style de jeu n'a pas pu être calculé."}, status=500)
    return JsonResponse(out)
