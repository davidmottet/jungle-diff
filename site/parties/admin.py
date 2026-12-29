"""Administration Django, servie seulement si JD_ADMIN=1. Elle gère les comptes, pas le contenu des parties."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import redirect

from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = ("username", "is_active", "is_staff", "last_login")
    fieldsets = ((None, {"fields": ("username", "password")}), ("Droits", {"fields": ("is_active", "is_staff",
        "is_superuser", "must_change_password")}))


@login_not_required
def _login(request, extra_context=None):
    """Une seule porte d'entrée : le formulaire de Django, lui, ne limite pas les essais."""
    if not request.user.is_authenticated:
        return redirect("/connexion/?next=/admin/")
    if admin.site.has_permission(request):
        return redirect("/admin/")
    raise Http404


admin.site.login = _login
