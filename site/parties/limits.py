"""Limitation des essais, comptée en base pour être commune à tous les processus.

Chaque compteur a une fenêtre fixe : un essai refusé ne la prolonge jamais, un blocage finit donc toujours.
"""
from __future__ import annotations

import ipaddress
import math

from django.db import connection
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Throttle

_HIT = """
INSERT INTO parties_throttle AS t (key, count, expires)
VALUES (%(key)s, 1, clock_timestamp() + make_interval(secs => %(window)s))
ON CONFLICT (key) DO UPDATE SET
  count = CASE WHEN t.expires <= clock_timestamp() THEN 1 ELSE LEAST(t.count + 1, 1000000) END,
  expires = CASE WHEN t.expires <= clock_timestamp() THEN EXCLUDED.expires ELSE t.expires END
RETURNING count, EXTRACT(EPOCH FROM expires - clock_timestamp())
"""


def key(scope: str, *parts) -> str:
    """Empreinte d'un compteur. Un nom de compte est comparé sans tenir compte des majuscules."""
    value = "\x1f".join(str(p).strip().casefold() for p in parts)
    return salted_hmac("parties.limits." + scope, value, algorithm="sha256").hexdigest()


def network(address: str) -> str:
    """L'adresse, ou le réseau /64 en IPv6 : une seule connexion y dispose de milliards d'adresses."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "inconnue"
    if ip.version == 6:
        return str(ip.ipv4_mapped or ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def hit(counter: str, limit: int, window: int) -> int:
    """Compte un essai. Rend 0 s'il est permis, sinon le nombre de secondes à attendre.

    L'essai est compté avant d'être tenté : des requêtes simultanées ne passent pas sous la limite.
    """
    with connection.cursor() as cur:
        cur.execute(_HIT, {"key": counter, "window": window})
        count, left = cur.fetchone()
    return max(1, math.ceil(left)) if count > limit else 0


def release(counter: str) -> None:
    """Rend un essai compté (une connexion réussie ne doit pas rapprocher du blocage)."""
    with connection.cursor() as cur:
        cur.execute("UPDATE parties_throttle SET count = count - 1 WHERE key = %s AND count > 0", [counter])


def clear(counter: str) -> None:
    Throttle.objects.filter(key=counter).delete()


def purge() -> None:
    Throttle.objects.filter(expires__lt=timezone.now()).delete()
