"""Crée un compte avec un mot de passe provisoire, à changer dès la première connexion.

    python manage.py create_account NOM [--superuser] < fichier-du-mot-de-passe

Le mot de passe provisoire est lu sur l'entrée standard, ou demandé au clavier : jamais en argument, où il resterait
dans l'historique et la liste des processus. Si le compte existe déjà, rien n'est changé.
"""

from __future__ import annotations

import getpass
import sys

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from parties.models import User

MAX_PASSWORD = 1024


class Command(BaseCommand):
    help = "Crée un compte avec un mot de passe provisoire (lu sur l'entrée standard), à changer à la connexion."

    def add_arguments(self, parser):
        parser.add_argument("nom")
        parser.add_argument("--superuser", action="store_true", help="donne aussi accès à /admin/ (si JD_ADMIN=1)")

    def handle(self, *args, nom, superuser, **options):
        nom = User.normalize_username(nom)
        if User.objects.filter(username=nom).exists():
            self._exists(nom)
            return
        user = User(username=nom, is_staff=superuser, is_superuser=superuser, must_change_password=True)
        # Ses règles de solidité ne s'appliquent pas : tant qu'il n'est pas remplacé, il ne sert qu'à le changer.
        password = self._password()
        user.set_password(password)
        try:
            user.full_clean()
            with transaction.atomic():
                user.save()
        except ValidationError as e:
            raise CommandError("\n".join(e.messages)) from None
        except IntegrityError:  # créé entre-temps par une autre commande
            self._exists(nom)
            return
        self.stdout.write(
            f"Compte « {nom} » créé. Son mot de passe est provisoire : le site en demandera un autre à la "
            "première connexion."
        )

    def _exists(self, nom: str) -> None:
        self.stdout.write(f"Le compte « {nom} » existe déjà : rien n'a été changé, son mot de passe non plus.")

    @staticmethod
    def _password() -> str:
        if sys.stdin.isatty():
            password = getpass.getpass("Mot de passe provisoire : ")
        else:
            password = sys.stdin.readline(MAX_PASSWORD + 2).rstrip("\r\n")
        if not password:
            raise CommandError("Aucun mot de passe reçu : donne-le sur l'entrée standard.")
        if len(password) > MAX_PASSWORD:
            raise CommandError("Ce mot de passe est trop long.")
        return password
