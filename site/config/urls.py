"""Adresses du site. Les lectures ont les mêmes formes que dans l'appli Mac."""
from django.conf import settings
from django.urls import path

from parties import api, appairage, notifications, pages, upload

urlpatterns = [
    path("", pages.home),
    path("connexion/", pages.login),
    path("deconnexion/", pages.logout),
    path("compte/", pages.account),
    path("compte/jeu/", pages.play_settings),
    path("compte/mot-de-passe/", pages.change_password),
    path("compte/export/", pages.export),
    path("compte/supprimer/", pages.delete_account),
    path("compte/notifications/<int:pk>/essai/", notifications.test),
    path("compte/notifications/<int:pk>/retirer/", notifications.remove),
    path("appareils/", pages.devices),
    path("appareils/<int:pk>/revoquer/", pages.revoke_device),
    path("appli/", pages.install),
    path("relier/", appairage.link_page),
    path("sante/", pages.health),
    path("sw.js", pages.service_worker),
    path("app.webmanifest", pages.manifest),

    path("api/version", api.version),
    path("api/rules", api.rules_page),
    path("api/style", api.style_page),
    path("api/games", api.games),
    path("api/games/<uuid:pk>/delete", api.delete_game),
    path("api/session/<uuid:pk>", api.session),
    path("api/session/<uuid:pk>/state", api.state),
    path("api/session/<uuid:pk>/me", api.choose_me),
    path("api/session/<uuid:pk>/analyse", api.analyse_again),
    path("api/brief/<uuid:pk>", api.brief_page),
    path("api/session/<uuid:pk>/map.jpg", api.game_map),
    path("api/session/<uuid:pk>/portrait/<str:champion>.png", api.portrait),

    path("api/notifications", notifications.subscribe),
    path("api/notifications/connu", notifications.known),

    path("api/v1/ping", upload.ping),
    path("api/v1/games", upload.games),
    path("api/v1/delier", upload.unlink),
    path("api/v1/appairage/", appairage.start),
    path("api/v1/appairage/attente/", appairage.wait),
]
if settings.JD_ADMIN:
    from django.contrib import admin
    urlpatterns.append(path("admin/", admin.site.urls))

handler400 = "parties.errors.bad_request"
handler403 = "parties.errors.forbidden"
handler404 = "parties.errors.not_found"
handler500 = "parties.errors.server_error"
