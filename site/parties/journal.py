"""Le journal de sécurité : ce qui touche à l'accès d'un compte, visible sur sa page « Compte ».

Ni mot de passe, ni jeton, ni nom tapé : seulement ce qui s'est passé, quand, et depuis quel réseau.
"""
from __future__ import annotations

import ipaddress
from datetime import timedelta

from django.utils import timezone

from .models import EventKind, SecurityEvent

KEEP_DAYS = 90
SHOWN = 20                          # lignes affichées
READ = 300                          # événements lus pour les remplir (les mêmes à la suite se regroupent)


def truncated(address: str) -> str:
    """Le réseau du visiteur (/24 en IPv4, /48 en IPv6) : assez pour reconnaître chez toi, pas une machine."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return ""
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return str(ipaddress.ip_network((ip, 24 if ip.version == 4 else 48), strict=False))


def note(request, kind: EventKind, user, detail: str = "") -> None:
    SecurityEvent.objects.create(user=user, at=timezone.now(), kind=kind, network=truncated(request.visitor),
                                 detail=detail[:40])


def recent(user) -> list[dict]:
    """Les derniers événements. Les mêmes à la suite tiennent sur une ligne : une rafale ne cache pas le reste."""
    out: list[dict] = []
    for e in user.events.order_by("-at", "-id")[:READ]:
        last = out[-1] if out else None
        if last and (last["kind"], last["network"], last["detail"]) == (e.kind, e.network, e.detail):
            last["times"] += 1
            last["since"] = e.at
            continue
        if len(out) == SHOWN:
            break
        out.append({"kind": e.kind, "text": e.get_kind_display(), "at": e.at, "since": e.at, "times": 1,
                    "network": e.network, "detail": e.detail, "bad": e.kind == EventKind.LOGIN_FAILED})
    return out


def purge() -> int:
    return SecurityEvent.objects.filter(at__lt=timezone.now() - timedelta(days=KEEP_DAYS)).delete()[0]
