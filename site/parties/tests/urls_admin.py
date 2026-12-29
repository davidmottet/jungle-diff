"""Les adresses du site avec l'administration allumée, pour un test."""
from django.contrib import admin
from django.urls import path

from config.urls import handler404, urlpatterns as site  # noqa: F401  (handler404 est lu par Django)

urlpatterns = [*site, path("admin/", admin.site.urls)]
