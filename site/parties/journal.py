"""Le journal de sécurité : ce qui touche à l'accès d'un compte, visible sur sa page « Compte ».

Ni mot de passe, ni jeton, ni nom tapé : seulement ce qui s'est passé, quand, et depuis quel réseau.
"""
from __future__ import annotations

import ipaddress
from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.db.models import Count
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
    """`request` : None quand le geste vient d'une commande lancée sur le serveur ou de /admin/."""
    SecurityEvent.objects.create(user=user, at=timezone.now(), kind=kind, detail=detail[:40],
                                 network=truncated(request.visitor) if request else "")


def note_once_a_day(request, kind: EventKind, user, detail: str) -> None:
    """Une ligne par jour et par réseau : pour ce qui se répète, comme les parties renvoyées après une analyse."""
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    same = user.events.filter(kind=kind, detail=detail[:40], network=truncated(request.visitor))
    if not same.filter(at__gte=today).exists():
        note(request, kind, user, detail)


def refused(user) -> dict | None:
    """Les connexions refusées, en une seule ligne : même par centaines, elles ne cachent pas le reste."""
    failed = user.events.filter(kind=EventKind.LOGIN_FAILED)
    last = failed.order_by("-at", "-id").first()
    return last and {"at": last.at, "network": last.network,
                     **failed.aggregate(times=Count("pk"), networks=Count("network", distinct=True))}


def recent(user) -> list[dict]:
    """Les derniers événements, hors connexions refusées. Les mêmes à la suite tiennent sur une ligne."""
    out: list[dict] = []
    for e in user.events.exclude(kind=EventKind.LOGIN_FAILED).order_by("-at", "-id")[:READ]:
        last = out[-1] if out else None
        if last and (last["kind"], last["network"], last["detail"]) == (e.kind, e.network, e.detail):
            last["times"] += 1
            last["since"] = e.at
            continue
        if len(out) == SHOWN:
            break
        out.append({"kind": e.kind, "text": e.get_kind_display(), "at": e.at, "since": e.at, "times": 1,
                    "network": e.network, "detail": e.detail})
    return out


def purge() -> int:
    """Efface les vieux événements, et ce que /admin/ note de son côté (avec le nom des comptes)."""
    old = timezone.now() - timedelta(days=KEEP_DAYS)
    LogEntry.objects.filter(action_time__lt=old).delete()
    return SecurityEvent.objects.filter(at__lt=old).delete()[0]
