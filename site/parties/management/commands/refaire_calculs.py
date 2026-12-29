"""Refait ce qui se calcule à partir des débriefs rangés : tableau des joueurs, moments clés, résumé de style.

Lancé à chaque démarrage, il ne touche qu'aux parties calculées par une autre version du site. `--tout` : toutes.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from jungledebrief import __version__
from parties import journal, limits, tables
from parties.models import Game


class Command(BaseCommand):
    help = "Refait les tables calculées à partir des débriefs rangés."

    def add_arguments(self, parser):
        parser.add_argument("--tout", action="store_true", help="même les parties déjà calculées par cette version")

    def handle(self, *args, tout, **options):
        journal.purge()
        limits.purge()
        games = Game.objects.all() if tout else Game.objects.exclude(computed_version=__version__)
        done, failed = 0, 0
        for pk in list(games.values_list("pk", flat=True)):
            try:
                with transaction.atomic():
                    game = (
                        Game.objects.select_for_update().filter(pk=pk).first()
                    )  # un renvoi peut arriver en même temps
                    if game:
                        docs = game.documents()
                        tables.fill(game, docs["meta"], docs["analysis"])
                        done += 1
            except Exception as e:  # une partie illisible n'empêche pas de refaire les autres
                failed += 1
                self.stderr.write(f"Partie {pk} : calcul impossible ({type(e).__name__}).")
        if done or failed:
            self.stdout.write(f"Parties recalculées : {done}." + (f" En échec : {failed}." if failed else ""))
