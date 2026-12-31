"""Le service des notifications : envoie aux téléphones ce que l'analyse a mis dans la file. Ne s'arrête jamais seul.

C'est le seul service qui sort sur Internet, et seulement vers les adresses de `webpush.HOSTS`. Il ne reçoit rien.
`--une-fois` : vide la file, puis s'arrête.
"""
from __future__ import annotations

import logging
import signal
import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection

from parties import notifications

log = logging.getLogger("parties.prevenir")
EVERY_S = 2.0                       # entre deux regards sur une file vide
AWAY_S = 10.0                       # entre deux essais quand la base ne répond pas
ALIVE = Path("/tmp/vivant")         # touché dès que la base a répondu : scripts/healthcheck.py regarde sa date


class Stop(BaseException):
    """Le conteneur s'arrête. Un envoi coupé en route est repris au démarrage suivant."""


class Command(BaseCommand):
    help = "Envoie les notifications (service jungle-notifs)."

    def add_arguments(self, parser):
        parser.add_argument("--une-fois", action="store_true", help="vide la file, puis s'arrête")

    def handle(self, *args, une_fois, **options):
        def stop(*_):
            raise Stop
        signal.signal(signal.SIGTERM, stop)
        log.info("Service des notifications prêt.")
        try:
            while True:
                try:
                    taken = notifications.claim()
                    ALIVE.touch()
                    if taken and notifications.deliver(*taken):
                        log.info("Notification envoyée.")
                except DatabaseError as e:
                    log.error("La base ne répond pas (%s).", type(e).__name__)
                    connection.close()
                    if une_fois:
                        raise
                    time.sleep(AWAY_S)
                    continue
                if not taken:
                    if une_fois:
                        return
                    time.sleep(EVERY_S)
        except (Stop, KeyboardInterrupt):
            log.info("Service des notifications arrêté.")
