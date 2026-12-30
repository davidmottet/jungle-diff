"""Le service d'analyse : prend les parties reçues une par une, les analyse, range le débrief. Ne s'arrête jamais seul.

Au démarrage, il redemande l'analyse des parties faites par une autre version : c'est ce qui suit une mise à jour.
`--une-fois` : vide la file, puis s'arrête.
"""
from __future__ import annotations

import logging
import signal
import time
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection

from parties import analyses, appairage, journal, limits

log = logging.getLogger("parties.travailler")
EVERY_S = 1.0                       # entre deux regards sur une file vide
AWAY_S = 10.0                       # entre deux essais quand la base ne répond pas
AGAIN_S = 60.0                      # avant de refaire un tour de ménage que la base a interrompu
ROUND = timedelta(hours=1)          # entre deux tours de ménage
ALIVE = Path("/tmp/vivant")         # touché dès que la base a répondu : scripts/healthcheck.py regarde sa date


class Stop(BaseException):
    """Le conteneur s'arrête : l'analyse en cours est rendue à la file. Aucun « except Exception » ne doit l'avaler."""


class Command(BaseCommand):
    help = "Analyse les parties reçues (service jungle-analyse)."

    def add_arguments(self, parser):
        parser.add_argument("--une-fois", action="store_true", help="vide la file, puis s'arrête")

    def handle(self, *args, une_fois, **options):
        def stop(*_):
            raise Stop
        signal.signal(signal.SIGTERM, stop)
        self.last_user, self.next_round, self.dropped = None, 0.0, None
        log.info("Service d'analyse prêt (analyse %s).", analyses.version())
        try:
            while True:
                try:
                    busy = self._turn()
                except DatabaseError as e:      # la base redémarre : on attend qu'elle revienne
                    log.error("La base ne répond pas (%s).", type(e).__name__)
                    connection.close()
                    if une_fois:
                        raise
                    time.sleep(AWAY_S)
                    continue
                if not busy:
                    if une_fois:
                        return
                    time.sleep(EVERY_S)
        except (Stop, KeyboardInterrupt):
            log.info("Service d'analyse arrêté.")

    def _turn(self) -> bool:
        if time.monotonic() >= self.next_round:
            self._round()
        if self.dropped:                        # la base est revenue : la partie en cours à ce moment-là reprend sa place
            analyses.release(self.dropped, counted=True)
            self.dropped = None
        job = analyses.claim(self.last_user)
        ALIVE.touch()
        if job is None:
            return False
        self.last_user, start = job.game.user_id, time.monotonic()
        try:
            if analyses.work(job):
                log.info("Partie analysée en %.1f s.", time.monotonic() - start)
        except (Stop, KeyboardInterrupt):
            analyses.release(job)
            raise
        except DatabaseError:
            self.dropped = job
            raise
        return True

    def _round(self) -> None:
        self.next_round = time.monotonic() + AGAIN_S
        journal.purge()
        limits.purge()
        appairage.tidy()
        asked, done = analyses.refresh(alive=ALIVE.touch)
        self.next_round = time.monotonic() + ROUND.total_seconds()
        if asked or done:
            log.info("Analyse à refaire : %d parties. Tables refaites pour %d parties d'avant la version 0.7.", asked, done)
