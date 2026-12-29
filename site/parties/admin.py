"""Administration Django, servie seulement si JD_ADMIN=1. Elle gère les comptes, pas le contenu des parties."""
import time

from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import AdminPasswordChangeForm
from django.http import Http404
from django.shortcuts import redirect, render

from . import journal, pages
from .models import EventKind, User

OPEN_FOR = 900                      # secondes pendant lesquelles /admin/ reste ouvert après le mot de passe
_KEY = "admin_ouvert_jusqu_a"


class TemporaryPasswordForm(AdminPasswordChangeForm):
    """Un mot de passe choisi pour quelqu'un d'autre est provisoire, et cette personne le voit dans son activité."""

    def save(self, commit=True):
        self.user.must_change_password = True
        user = super().save(commit)
        journal.note(None, EventKind.PASSWORD, user, "par l'administration du site")
        return user


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = ("username", "is_active", "is_staff", "last_login")
    fieldsets = ((None, {"fields": ("username", "password")}), ("Droits", {"fields": ("is_active", "is_staff",
        "is_superuser", "must_change_password")}))
    change_password_form = TemporaryPasswordForm

    def save_model(self, request, obj, form, change):
        if not change:
            obj.must_change_password = True
        super().save_model(request, obj, form, change)

    def user_change_password(self, request, id, form_url=""):
        if self.get_object(request, unquote(id)) == request.user:      # le sien : là où l'ancien est demandé
            return redirect("/compte/mot-de-passe/")
        return super().user_change_password(request, id, form_url)


def _open(request) -> bool:
    return request.user.is_active and request.user.is_staff and request.session.get(_KEY, 0) > time.time()


@login_not_required
def _login(request, extra_context=None):
    """La porte de /admin/ : la connexion du site, puis le mot de passe encore une fois.

    Une session volée ne suffit donc pas pour changer les mots de passe des autres. Le formulaire de Django, lui, ne
    limite pas les essais.
    """
    if not request.user.is_authenticated:
        return redirect("/connexion/?next=/admin/")
    if not request.user.is_staff:
        raise Http404
    error = None
    if request.method == "POST":
        refused = pages.too_many_passwords(request)
        if refused:
            return refused
        if request.user.check_password(request.POST.get("password", "")):
            request.session[_KEY] = time.time() + OPEN_FOR
            return redirect(pages.next_page(request))
        error = "Ce n'est pas ton mot de passe."
    return render(request, "admin-ouvrir.html", {"error": error, "next": pages.next_page(request)},
                  status=400 if error else 200)


admin.site.login = _login
admin.site.has_permission = _open
admin.site.password_change = lambda request, extra_context=None: redirect("/compte/mot-de-passe/")
