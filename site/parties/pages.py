"""Pages du site : connexion, compte, appareils, et la coquille qui charge l'interface de l'appli."""
from __future__ import annotations

import gzip
import io
import json
import logging
import math
import secrets
import zipfile
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib import auth, messages
from django.contrib.admin.models import LogEntry
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.db import connection, transaction
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST, require_safe

from . import api, appairage, errors, journal, limits, notifications, webpush
from .middleware import allowed_with_temporary_password
from .models import RANKS, Device, EventKind, Releve, User

log = logging.getLogger(__name__)
QUARTER = 900
KNOWN_AGE = 180 * 86400
_SALT = "parties.navigateur-connu"


def _minutes(seconds: int) -> str:
    n = math.ceil(seconds / 60)
    return "une minute" if n <= 1 else f"{n} minutes"


@allowed_with_temporary_password
@login_not_required
@require_safe
def health(request):
    with connection.cursor() as cur:
        cur.execute("SELECT 1")
    return HttpResponse("ok\n", content_type="text/plain; charset=utf-8")


@allowed_with_temporary_password
@login_not_required
@require_safe
def service_worker(request):
    """Le script qui reçoit les notifications. À la racine, pour valoir sur tout le site ; il ne garde aucune page."""
    return HttpResponse((settings.BASE_DIR / "static" / "sw.js").read_bytes(), content_type="text/javascript; charset=utf-8")


@allowed_with_temporary_password
@login_not_required
@require_safe
def manifest(request):
    """Ce qui permet d'ajouter le site à l'écran d'accueil d'un téléphone. Un iPhone ne notifie que dans ce cas."""
    icon = lambda name, size, purpose: {"src": static(name), "sizes": f"{size}x{size}", "type": "image/png",      # noqa: E731
                                        "purpose": purpose}
    return JsonResponse({
        "id": "/", "name": "Jungle Diff", "short_name": "Jungle Diff", "lang": "fr", "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": "#1d5c46", "theme_color": "#1d5c46",
        "icons": [icon("icone-192.png", 192, "any"), icon("icone-512.png", 512, "any"), icon("icone-512.png", 512, "maskable")],
    }, content_type="application/manifest+json")


@require_safe
def home(request):
    return render(request, "appli.html")


def app_link(request) -> str:
    """Le lien qui ouvre l'appli installée et lui donne l'adresse de ce site. Elle demande encore confirmation."""
    return "jungle-diff://relier?" + urlencode({"site": appairage.site_address(request)})


@require_safe
def install(request):
    return render(request, "installer.html", {
        "link": app_link(request), "address": appairage.site_address(request),
        "download": settings.JD_APP_URL or settings.APP_GUIDE, "direct": bool(settings.JD_APP_URL),
        "guide": settings.APP_GUIDE})


# ---------------------------------------------------------------- connexion
class LoginForm(forms.Form):
    username = forms.CharField(label="Nom du compte", max_length=150, widget=forms.TextInput(
        attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false", "autofocus": True}))
    password = forms.CharField(label="Mot de passe", max_length=1024, strip=False, widget=forms.PasswordInput(
        attrs={"autocomplete": "current-password"}))


def _mark(user) -> str:
    """Ce qui lie un navigateur connu à un compte et à son mot de passe : en changer fait oublier les navigateurs."""
    return limits.key("navigateur", user.get_username(), user.get_session_auth_hash())


def _remember(response, user) -> None:
    response.set_cookie(settings.JD_KNOWN_COOKIE_NAME, signing.dumps([_mark(user), secrets.token_hex(16)], salt=_SALT),
                        max_age=KNOWN_AGE, httponly=True, secure=settings.HTTPS, samesite="Lax")


def _known_browser(request, username: str) -> str | None:
    """Le numéro du navigateur s'il s'est déjà connecté à ce compte avec le mot de passe actuel."""
    try:
        who, number = signing.loads(request.COOKIES.get(settings.JD_KNOWN_COOKIE_NAME, ""), salt=_SALT,
                                    max_age=KNOWN_AGE)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    user = User.objects.filter(username=username).first()
    return number if user and who == _mark(user) else None


class Attempt:
    """Les compteurs d'un essai de connexion.

    Un navigateur qui s'est déjà connecté a son propre compteur : quelqu'un d'autre peut épuiser celui du compte
    ou d'une adresse sans jamais t'empêcher de revenir. Ailleurs, on compte par adresse, par adresse et compte, puis
    par compte ; une adresse bloquée n'entame plus le compteur du compte.
    """

    def __init__(self, request, username: str):
        known = _known_browser(request, username)
        where = limits.network(request.visitor)
        self.shared: list[tuple[str, int, int]] = []
        if known:
            self.own = (limits.key("connu", known), 10, QUARTER)
        else:
            self.own = (limits.key("couple", where, username), 8, QUARTER)
            self.shared = [(limits.key("adresse", where), 30, QUARTER), (limits.key("compte", username), 100, 3600)]

    def wait(self) -> int:
        """Compte l'essai ; rend le nombre de secondes à attendre, ou 0."""
        for counter in self.shared[:1] + [self.own] + self.shared[1:]:
            left = limits.hit(*counter)
            if left:
                return left
        return 0

    def succeeded(self) -> None:
        limits.clear(self.own[0])
        for counter, _limit, _window in self.shared:
            limits.release(counter)


def next_page(request) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    safe = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
        require_https=request.is_secure())
    return target if safe else "/"


@allowed_with_temporary_password
@login_not_required
def login(request):
    if request.user.is_authenticated:
        return redirect(next_page(request))
    form, error, status, wait = LoginForm(request.POST or None), None, 200, 0
    if request.method == "POST":
        error, status = "Nom de compte ou mot de passe incorrect.", 400
        if form.is_valid():
            username = form.cleaned_data["username"]
            if settings.JD_TRUSTED_PROXIES and \
                    journal.truncated(request.visitor) == journal.truncated(request.META.get("REMOTE_ADDR", "")):
                log.warning("Le proxy n'annonce pas l'adresse du visiteur : tout le monde partage alors la même limite "
                            "d'essais de connexion. Voir « L'installer derrière un reverse proxy » dans README.md.")
            attempt = Attempt(request, username)
            wait = attempt.wait()
            if wait:
                error, status = f"Trop d'essais. Réessaie dans {_minutes(wait)}.", 429
            else:
                user = auth.authenticate(request, username=username, password=form.cleaned_data["password"])
                if user:
                    attempt.succeeded()
                    auth.login(request, user)
                    journal.note(request, EventKind.LOGIN, user)
                    limits.purge()
                    journal.purge()
                    appairage.tidy()
                    request.session.clear_expired()
                    response = HttpResponseRedirect(next_page(request))
                    _remember(response, user)
                    return response
                # Un compte inconnu laisse aussi une ligne, sans nom : les deux réponses prennent le même temps.
                journal.note(request, EventKind.LOGIN_FAILED, User.objects.filter(username=username).first())
            log.warning("Connexion refusée (%s).", "trop d'essais" if wait else "identifiants")
    response = render(request, "connexion.html", {"form": form, "error": error, "next": next_page(request)},
                      status=status)
    if wait:
        response["Retry-After"] = str(wait)
    return response


@allowed_with_temporary_password
@login_not_required
@require_POST
def logout(request):
    notifications.forget_this_browser(request)
    auth.logout(request)
    response = redirect("/connexion/")
    response["Clear-Site-Data"] = '"cache"'            # le fond de carte et les portraits gardés par le navigateur
    return response


# ------------------------------------------------------------------- compte
def _password_field(label: str, autocomplete: str) -> forms.CharField:
    return forms.CharField(label=label, max_length=1024, strip=False,
                           error_messages={"max_length": "Ce mot de passe est trop long."},
                           widget=forms.PasswordInput(attrs={"autocomplete": autocomplete}))


class PasswordForm(forms.Form):
    old_password = _password_field("Mot de passe actuel", "current-password")
    new_password = _password_field("Nouveau mot de passe (12 caractères au moins)", "new-password")
    again = _password_field("Nouveau mot de passe, encore une fois", "new-password")

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, prefix="mdp", **kwargs)
        self.user = user

    def clean_old_password(self):
        if not self.user.check_password(self.cleaned_data["old_password"]):
            raise forms.ValidationError("Ce n'est pas ton mot de passe actuel.")
        return self.cleaned_data["old_password"]

    def clean_new_password(self):
        if self.user.check_password(self.cleaned_data["new_password"]):
            raise forms.ValidationError("C'est ton mot de passe actuel : choisis-en un autre.")
        validate_password(self.cleaned_data["new_password"], self.user)
        return self.cleaned_data["new_password"]

    def clean(self):
        data = super().clean()
        if data.get("new_password") and data.get("again") and data["new_password"] != data["again"]:
            self.add_error("again", "Les deux mots de passe ne sont pas les mêmes.")
        return data


class DeleteForm(forms.Form):
    password = _password_field("Ton mot de passe", "current-password")
    sure = forms.BooleanField(label="Je veux supprimer mon compte et toutes mes parties",
                              error_messages={"required": "Coche la case pour confirmer."})


class PlayForm(forms.Form):
    rank = forms.ChoiceField(label="Ton rang habituel", required=False, choices=[("", "Je ne le dis pas"), *RANKS],
                             error_messages={"invalid_choice": "Choisis un rang de la liste."})


#: les rôles, dans l'ordre du jeu : le code, le mot du logo, et si le site sait l'analyser
ROLE_LOGOS = [("TOP", "top", False), ("JUNGLE", "jungle", True), ("MIDDLE", "mid", False), ("BOTTOM", "adc", False),
              ("UTILITY", "support", False)]


def _account(request, status: int = 200, password=None, delete=None, play=None):
    usage = request.user.usage()
    return render(request, "compte.html", {
        "here": "compte",
        "play_form": play or PlayForm(initial={"rank": request.user.rank}, prefix="jeu"), "roles": ROLE_LOGOS,
        "password_form": password or PasswordForm(request.user), "delete_form": delete or DeleteForm(prefix="fin"),
        "games": usage["games"], "max_games": settings.JD_MAX_GAMES,
        "push_key": webpush.public_key(), "push_targets": notifications.shown(request.user),
        "events": journal.recent(request.user), "refused": journal.refused(request.user),
        "keep_days": journal.KEEP_DAYS,
        "megabytes": math.ceil(usage["bytes"] / 1e6), "max_megabytes": settings.JD_MAX_BYTES // 1_000_000,
    }, status=status)


@require_GET
def account(request):
    return _account(request)


@require_POST
def play_settings(request):
    form = PlayForm(request.POST, prefix="jeu")
    if not form.is_valid():
        return _account(request, 400, play=form)
    request.user.rank = form.cleaned_data["rank"]
    request.user.save(update_fields=["rank"])
    messages.success(request, "C'est noté.")
    return redirect("/compte/")


def too_many_passwords(request):
    """Une session volée ne doit pas servir à deviner le mot de passe. Rend la page de refus, ou None.

    Compté par session, et non par compte : sinon, qui a volé une session empêcherait de la fermer en changeant de
    mot de passe. En ouvrir une autre demande déjà le mot de passe.
    """
    wait = limits.hit(limits.key("mot-de-passe", request.session.session_key), 10, QUARTER)
    return errors.respond(request, 429, f"Réessaie dans {_minutes(wait)}, ou déconnecte-toi puis reconnecte-toi.") \
        if wait else None


@allowed_with_temporary_password
@require_http_methods(["GET", "POST"])
def change_password(request):
    """Changement de mot de passe : dans la page « Compte », ou seul sur sa page quand il est provisoire."""
    user = request.user

    def page(form, status=200):
        return render(request, "mot-de-passe.html", {"password_form": form, "next": next_page(request)}, status=status) \
            if user.must_change_password else _account(request, status, password=form)
    if request.method == "GET":
        return page(PasswordForm(user)) if user.must_change_password else redirect("/compte/")
    refused = too_many_passwords(request)
    if refused:
        return refused
    form = PasswordForm(user, request.POST)
    if not form.is_valid():
        return page(form, 400)
    first = user.must_change_password
    user.set_password(form.cleaned_data["new_password"])
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    notifications.keep_only_this_browser(request)
    auth.update_session_auth_hash(request, user)           # garde cette session ; toutes les autres tombent
    journal.note(request, EventKind.PASSWORD, user)
    if not first:
        messages.success(request,
                         "Mot de passe changé. Les autres navigateurs connectés à ton compte ont été déconnectés.")
    response = redirect(next_page(request) if first else "/compte/")     # là où menait le lien d'avant la connexion
    _remember(response, user)
    return response


@require_POST
def delete_account(request):
    refused = too_many_passwords(request)
    if refused:
        return refused
    form = DeleteForm(request.POST, prefix="fin")
    if form.is_valid() and not request.user.check_password(form.cleaned_data["password"]):
        form.add_error("password", "Ce n'est pas ton mot de passe.")
    if not form.is_valid():
        return _account(request, 400, delete=form)
    user = request.user
    with transaction.atomic():
        user.lock()
        LogEntry.objects.filter(content_type__model="user", object_id=str(user.pk)).delete()     # /admin/ note le nom
        user.delete()                                      # parties, images et appareils partent avec le compte
    auth.logout(request)
    log.info("Compte supprimé.")
    response = render(request, "message.html", {
        "title": "Compte supprimé",
        "text": "Ton compte, tes parties, leurs images et tes appareils sont effacés du site. "
        "Ce que l'appli garde sur ton Mac y reste. Si le site est sauvegardé, les anciennes copies disparaissent "
        "au fil des sauvegardes suivantes."})
    response.delete_cookie(settings.JD_KNOWN_COOKIE_NAME, samesite="Lax")
    response["Clear-Site-Data"] = '"cache"'
    return response


class _Pipe(io.RawIOBase):
    """Reçoit ce qu'écrit `zipfile` et le rend morceau par morceau : l'archive n'est jamais entière en mémoire."""

    def __init__(self):
        self.parts: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        out, self.parts = b"".join(self.parts), []
        return out


def _archive(user):
    pipe = _Pipe()
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, value):
            z.writestr(name, value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, indent=2))
        add("compte.json", {
            "nom": user.get_username(), "rang": user.rank, "cree": user.date_joined.isoformat(),
            "appareils": [{"nom": d.name, "debut_du_jeton": d.prefix, "cree": d.created.isoformat(),
                           "dernier_envoi": d.last_used and d.last_used.isoformat(),
                           "revoque": d.revoked and d.revoked.isoformat()} for d in user.devices.all()],
            "notifications": [{"nom": t.name, "cree": t.created.isoformat()} for t in user.push_targets.all()],
            "journal": [{"quand": e.at.isoformat(), "quoi": e.get_kind_display(), "reseau": e.network,
                         "detail": e.detail} for e in user.events.order_by("-at", "-id")]})
        for pk in list(user.games.order_by("created").values_list("pk", flat=True)):
            game = api.with_me(user.games.select_related("map")).filter(pk=pk).first()
            if game is None:                               # supprimée pendant l'export
                continue
            champion = game.mine[0].champion if game.mine else "partie"
            folder = f"parties/{game.created:%Y-%m-%d}-{champion}-{str(pk)[:8]}/"
            docs = game.documents()
            add(folder + "partie.json", {
                "id": str(pk), "uid": game.uid, "numero": game.order, "recue": game.received.isoformat(),
                "version_de_l_appli": game.app_version, "version_de_l_analyse": game.computed_version,
                "style_de_jeu": game.digest})
            for name in ("meta", "analysis", "tracks"):
                if docs[name]:                             # pas encore analysée : il n'y a que « meta »
                    add(folder + name + ".json", json.dumps(docs[name], ensure_ascii=False).encode())
            job = Releve.objects.filter(pk=pk).first()
            if job:
                add(folder + "releve.json", gzip.decompress(bytes(job.data)))
            if game.map:
                add(folder + "map.jpg", bytes(game.map.data))
            for p in game.portraits.select_related("picture"):
                add(folder + f"portraits/{p.champion}.png", bytes(p.picture.data))
            yield pipe.take()
    yield pipe.take()


@require_POST
def export(request):
    wait = limits.hit(limits.key("export", request.user.pk), 5, 3600)
    if wait:
        return errors.respond(request, 429, f"Tu as déjà demandé plusieurs exports. Réessaie dans {_minutes(wait)}.")
    journal.note(request, EventKind.EXPORT, request.user)
    return StreamingHttpResponse(_archive(request.user), content_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="jungle-diff-{timezone.localdate():%Y-%m-%d}.zip"'})


# ---------------------------------------------------------------- appareils
class DeviceForm(forms.Form):
    name = forms.CharField(label="Nom de l'appareil", max_length=40, widget=forms.TextInput(
        attrs={"placeholder": "ex. Mac du salon", "autocomplete": "off"}))


def devices(request):
    code, status = None, 200
    appairage.tidy()
    form = DeviceForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            with transaction.atomic():
                request.user.lock()
                if not appairage.room(request.user):
                    form.add_error("name", f"Tu as déjà {settings.JD_MAX_DEVICES} appareils. Révoques-en un d'abord.")
                else:
                    device, token = Device.issue(request.user, form.cleaned_data["name"])
                    journal.note(request, EventKind.DEVICE_NEW, request.user, device.name)
                    code, form = appairage.connection_code(request, token), DeviceForm()
        status = 200 if code else 400
    return render(request, "appareils.html", {
        "here": "appareils", "form": form, "code": code, "link": app_link(request), "active": request.user.devices.filter(revoked=None),
        "revoked": request.user.devices.exclude(revoked=None)[:20]}, status=status)


@require_POST
def revoke_device(request, pk):
    device = get_object_or_404(Device, pk=pk, user=request.user)
    with transaction.atomic():
        request.user.lock()                                # un envoi en cours finit avant, ou sera refusé
        if device.revoked is None:
            device.revoked = timezone.now()
            device.save(update_fields=["revoked"])
            journal.note(request, EventKind.DEVICE_OFF, request.user, device.name)
    messages.success(request, f"« {device.name} » ne peut plus envoyer de parties.")
    return redirect("/appareils/")
