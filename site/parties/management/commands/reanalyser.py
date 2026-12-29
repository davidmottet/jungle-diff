"""Refait l'analyse des parties à partir de leur relevé, gardé sur le site : le plugin n'a rien à renvoyer.

    python manage.py reanalyser                    les parties analysées par une autre version, et celles en échec
    python manage.py reanalyser --tout             toutes
    python manage.py reanalyser --compte NOM       seulement celles de ce compte

La commande remplit la file ; c'est le service d'analyse qui travaille, une partie à la fois. Il fait aussi ce tri tout
seul quand il démarre : après une mise à jour, il n'y a rien à lancer. Les parties reçues avant la version 0.7 n'ont pas
de relevé : seules leurs tables (joueurs, moments clés, style de jeu) sont refaites, à partir de leur débrief.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from parties import analyses
from parties.models import Game, Releve, State, User


class Command(BaseCommand):
    help = "Refait l'analyse des parties, sans le plugin."

    def add_arguments(self, parser):
        parser.add_argument("--tout", action="store_true", help="même les parties déjà analysées par cette version")
        parser.add_argument("--compte", metavar="NOM", help="seulement les parties de ce compte")

    def handle(self, *args, tout, compte, **options):
        games, releves = Game.objects.filter(releve=None), Releve.objects.all()
        if compte:
            if not User.objects.filter(username=compte).exists():
                raise CommandError(f"Aucun compte « {compte} ».")
            games, releves = games.filter(user__username=compte), releves.filter(game__user__username=compte)
        if not tout:
            games = games.exclude(computed_version=analyses.version())
            releves = releves.filter(pk__in=analyses.outdated().values("pk")) | releves.filter(state=State.FAILED)
        asked = analyses.ask(Releve.objects.filter(pk__in=releves.values("pk")), background=True)
        done = analyses.refill(games)
        self.stdout.write(f"Analyses demandées : {asked}. Le service d'analyse s'en occupe, une partie à la fois.")
        if done:
            self.stdout.write(f"Parties d'avant la version 0.7, tables refaites : {done}.")
