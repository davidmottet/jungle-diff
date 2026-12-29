"""Argon2id, réglé pour un petit conteneur."""
from __future__ import annotations

import threading

from django.contrib.auth.hashers import Argon2PasswordHasher

#: chaque calcul prend 46 Mo : on n'en fait que deux à la fois par processus, pour qu'une rafale de
#: connexions ne remplisse pas la mémoire du conteneur
_SLOTS = threading.BoundedSemaphore(2)


class SiteArgon2Hasher(Argon2PasswordHasher):
    time_cost = 2
    memory_cost = 47_104        # en Kio ; au-dessus du minimum conseillé par l'OWASP
    parallelism = 1

    def encode(self, password, salt):
        with _SLOTS:
            return super().encode(password, salt)

    def verify(self, password, encoded):
        with _SLOTS:
            return super().verify(password, encoded)
