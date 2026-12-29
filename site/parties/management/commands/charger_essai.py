"""Remplit une base d'essai avec le fichier fait par outils/base_essai.py : des comptes, et leurs parties.

    { printf '%s\\n' "$MDP"; cat base-essai.jsonl.gz; } | python manage.py charger_essai -
    python manage.py charger_essai base-essai.jsonl.gz     le mot de passe est demandé, ou lu sur l'entrée standard
    python manage.py charger_essai --vider                 efface les comptes d'essai et leurs parties, rien d'autre

Refuse de tourner hors du mode local. Chaque partie passe par le même contrôle et le même enregistrement qu'un envoi
de l'appli. Recharger le même fichier remplace les parties déjà là, sans doublon. Pour un fichier refait depuis, ajoute
--vider : ses parties ont d'autres identifiants.

Le mot de passe, commun aux comptes d'essai, est la première ligne de l'entrée standard : jamais un argument, visible
dans la liste des processus. Il n'est pas marqué « à changer », pour passer d'un compte à l'autre sans détour. En
échange, il suit les règles normales du site : une copie de cette base ne contient aucun compte facile à ouvrir.
"""
from __future__ import annotations

import getpass
import gzip
import re
import sys
import zlib

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from parties import package, upload
from parties.models import Releve, State, User

#: écrit dans un champ que le site n'utilise pas : seuls les comptes qui le portent sont remplis ou effacés ici
MARK = "Compte d'essai"
MAX_PASSWORD = 1024
MAX_LINES = 2000
MAX_LINE = package.MAX_JSON + 200
MAX_TOTAL = 4 * 1024 ** 3           # une fois décompressé
#: une ligne telle que l'écrit base_essai.py ; la partie elle-même n'est lue que par `package`
LINE = re.compile(rb'\{"compte":"([a-z][a-z0-9-]{0,29})","partie":(\{.*\}|null)\}\n?', re.DOTALL)


class Command(BaseCommand):
    help = "Remplit une base locale avec des comptes et des parties d'essai."

    def add_arguments(self, parser):
        parser.add_argument("fichier", nargs="?", help="fichier de base_essai.py ; « - » pour l'entrée standard")
        parser.add_argument("--vider", action="store_true", help="efface d'abord les comptes d'essai et leurs parties")

    def handle(self, *args, fichier, vider, **options):
        if not settings.LOCAL:
            raise CommandError("Cette commande ne marche qu'en local (JD_ENV=local) : ici, il y a de vraies parties.")
        if not fichier and not vider:
            raise CommandError("Donne le fichier fait par outils/base_essai.py, ou --vider.")
        if not fichier:
            self._clear()
            return
        password = self._password(fichier)
        try:
            source = sys.stdin.buffer if fichier == "-" else open(fichier, "rb")
        except OSError as e:
            raise CommandError(f"Fichier illisible ({type(e).__name__}).") from None
        try:
            with transaction.atomic(), source:          # un fichier abîmé laisse la base comme avant
                if vider:
                    self._clear()
                self._load(source, password)
        except (OSError, EOFError, zlib.error):
            raise CommandError("Ce fichier est abîmé ou incomplet : rien n'a été changé.") from None

    @staticmethod
    def _password(fichier: str) -> str:
        if sys.stdin.isatty():
            if fichier == "-":
                raise CommandError("Rien sur l'entrée standard : il y faut le mot de passe, puis le fichier.")
            password = getpass.getpass("Mot de passe des comptes d'essai : ")
        else:
            password = sys.stdin.buffer.readline(MAX_PASSWORD + 2).decode("utf-8", "replace").rstrip("\r\n")
        if not password or len(password) > MAX_PASSWORD:
            raise CommandError("Mot de passe absent ou trop long : donne-le en première ligne de l'entrée standard.")
        try:
            validate_password(password)
        except ValidationError as e:
            raise CommandError("Mot de passe trop faible. " + " ".join(e.messages)) from None
        return password

    def _clear(self) -> None:
        users = User.objects.filter(last_name=MARK, is_superuser=False)
        count = users.count()
        users.delete()
        self.stdout.write(f"Comptes d'essai effacés, avec leurs parties : {count}.")

    def _account(self, name: str, password: str) -> User:
        user = User.objects.filter(username=name).first()
        if user is None:
            user = User(username=name, last_name=MARK)
            user.set_password(password)
            user.full_clean()
            user.save()
            self.new += 1
        elif user.last_name != MARK:
            raise CommandError(f"Le compte « {name} » existe déjà et n'est pas un compte d'essai : rien n'a été "
                               "changé.")
        return user

    def _load(self, source, password: str) -> None:
        self.new = 0
        users: dict[str, User] = {}
        done: dict[str, list[int]] = {}                 # compte → [nouvelles, remplacées]
        for number, (name, raw) in enumerate(self._lines(source), 1):
            user = users.get(name) or users.setdefault(name, self._account(name, password))
            counts = done.setdefault(name, [0, 0])
            if raw == b"null":                          # un compte sans partie
                continue
            try:
                _game, created = upload.keep(user, package.read(gzip.compress(raw, 1)))
                counts[0 if created else 1] += 1
            except package.Refused as e:
                self.stderr.write(f"Ligne {number}, compte « {name} » : partie refusée. {e.message}")
        if not users:
            raise CommandError("Ce fichier est vide : rien n'a été changé.")
        for name, (new, again) in done.items():
            self.stdout.write(f"  {name:<12} {new + again} partie{'s' if new + again > 1 else ''}"
                              + (f", dont {again} qui remplace{'nt' if again > 1 else ''} l'ancienne" if again else ""))
        waiting = Releve.objects.filter(game__user__in=users.values(), state=State.WAITING).count()
        if waiting:
            self.stdout.write(f"{waiting} partie{'s attendent leur' if waiting > 1 else ' attend son'} analyse : le service "
                              "jungle-analyse s'en occupe, et le site les montre au fur et à mesure.")
        if self.new < len(users):
            self.stdout.write("Les comptes déjà là gardent leur mot de passe. Pour en changer : --vider.")

    @staticmethod
    def _lines(source):
        total = 0
        with gzip.GzipFile(fileobj=source) as f:
            for number in range(1, MAX_LINES + 2):
                line = f.readline(MAX_LINE + 1)
                if not line:
                    return
                total += len(line)
                if number > MAX_LINES or len(line) > MAX_LINE or total > MAX_TOTAL:
                    raise CommandError("Ce fichier est trop gros pour une base d'essai : rien n'a été changé.")
                m = LINE.fullmatch(line)
                if not m:
                    raise CommandError(f"Ligne {number} illisible : ce fichier ne vient pas de base_essai.py. "
                                       "Rien n'a été changé.")
                yield m.group(1).decode(), m.group(2)
