"""Lecture des réglages `JD_*`, avec refus de démarrer quand un secret manque hors du mode local."""
from __future__ import annotations

import ipaddress
import os
import re

from django.core.exceptions import ImproperlyConfigured

MODES = ("local", "lan", "production")
#: connus de tous, donc acceptés seulement en local (le site n'écoute alors que sur cette machine)
LOCAL_SECRET = "cle-du-mode-local-connue-de-tous-ne-protege-rien-hors-de-cette-machine"
LOCAL_DB_PASSWORD = "jungle-local"
_PLACEHOLDER = re.compile(r"changer|change.?me|remplace|exemple|example|secret_ici|mot_?de_?passe|password", re.I)


def _read(name: str, default: str = "") -> str:
    """La variable `name`, ou le contenu du fichier donné par `name_FILE` (secrets Docker)."""
    path = os.environ.get(name + "_FILE", "").strip()
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                return f.read().strip()
        except OSError as e:
            raise ImproperlyConfigured(f"{name}_FILE : fichier illisible ({type(e).__name__}).") from None
    return os.environ.get(name, "").strip() or default


def mode() -> str:
    value = _read("JD_ENV", "local")
    if value not in MODES:
        raise ImproperlyConfigured("JD_ENV doit valoir local, lan ou production.")
    return value


def flag(name: str, default: bool = False) -> bool:
    value = _read(name).lower()
    if not value:
        return default
    if value in ("1", "true", "oui"):
        return True
    if value in ("0", "false", "non"):
        return False
    raise ImproperlyConfigured(f"{name} doit valoir 1 ou 0.")


def number(name: str, default: int, low: int, high: int) -> int:
    value = _read(name)
    if not value:
        return default
    if not re.fullmatch(r"\d{1,9}", value) or not low <= int(value) <= high:
        raise ImproperlyConfigured(f"{name} doit être un nombre entre {low} et {high}.")
    return int(value)


def contact(name: str) -> str:
    """Un « mailto: » ou une adresse en https, ou vide."""
    value = _read(name)
    if value and not re.fullmatch(r"(mailto:[\w.+-]+@[\w-]+(\.[\w-]+)+|https://[a-zA-Z0-9.-]+(/[!-~]*)?)", value, re.ASCII):
        raise ImproperlyConfigured(f"{name} : donne « mailto:nom@exemple.org » ou une adresse en https://.")
    return value


def web_address(name: str) -> str:
    """Une adresse complète en https://, ou rien. Elle devient un lien dans une page : aucune autre forme n'est prise."""
    value = _read(name)
    if value and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?/[^\s\"'<>\\]{0,500}", value):
        raise ImproperlyConfigured(f"{name} doit être une adresse complète, qui commence par https://.")
    return value


def _strong(name: str, value: str, length: int, known: str) -> str:
    if not value:
        raise ImproperlyConfigured(f"{name} est obligatoire hors du mode local.")
    if value == known or _PLACEHOLDER.search(value):
        raise ImproperlyConfigured(f"{name} contient une valeur d'exemple : mets-y un vrai secret.")
    if len(value) < length or len(set(value)) < 10:
        raise ImproperlyConfigured(f"{name} est trop court ou trop simple ({length} caractères au moins).")
    return value


def secret_key(env: str) -> str:
    value = _read("JD_SECRET_KEY")
    return (value or LOCAL_SECRET) if env == "local" else _strong("JD_SECRET_KEY", value, 50, LOCAL_SECRET)


def db_password(env: str) -> str:
    value = _read("JD_DB_PASSWORD")
    return (value or LOCAL_DB_PASSWORD) if env == "local" else _strong("JD_DB_PASSWORD", value, 20, LOCAL_DB_PASSWORD)


def hosts(env: str) -> list[str]:
    """Les noms sous lesquels le site répond. En local, seulement cette machine."""
    local = ["localhost", "127.0.0.1", "[::1]"]
    names = [h.strip().lower() for h in _read("JD_HOSTS").split(",") if h.strip()]
    if env == "local":
        if any(h not in local for h in names):
            raise ImproperlyConfigured("En mode local, le site ne répond que sur localhost. "
                                       "Pour un autre nom, passe à JD_ENV=lan ou production.")
        return local
    if not names:
        raise ImproperlyConfigured("JD_HOSTS est obligatoire hors du mode local (nom du site, sans https://).")
    for h in names:
        if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", h):
            raise ImproperlyConfigured("JD_HOSTS : donne des noms complets, sans *, sans https:// et sans port.")
    return names


def proxy_warning(networks: list) -> str:
    """Ce qu'il faut dire au démarrage quand d'autres que le reverse proxy seraient crus. Vide si tout va bien."""
    count = sum(net.num_addresses for net in networks)
    return (f"JD_TRUSTED_PROXY couvre {count} adresses : tout conteneur de ce réseau peut se donner une fausse adresse "
            "et contourner la limite d'essais. Sans danger si le proxy et ce site y sont seuls ; sinon, mets l'adresse du "
            "proxy seul (voir .env.example).") if any(net.num_addresses > 1 for net in networks) else ""


def trusted_proxies(env: str) -> list:
    """Adresses ou réseaux du reverse proxy, seuls crus quand ils annoncent l'adresse du visiteur."""
    out = []
    for part in _read("JD_TRUSTED_PROXY").split(","):
        if not part.strip():
            continue
        try:
            net = ipaddress.ip_network(part.strip(), strict=False)
        except ValueError:
            raise ImproperlyConfigured(
                "JD_TRUSTED_PROXY : donne une adresse ou un réseau (ex. 172.30.0.2).") from None
        if net.prefixlen < (8 if net.version == 4 else 32):
            raise ImproperlyConfigured("JD_TRUSTED_PROXY couvre trop d'adresses : donne celle du reverse proxy.")
        out.append(net)
    if env != "local" and not out:
        raise ImproperlyConfigured("JD_TRUSTED_PROXY est obligatoire hors du mode local : le site attend un "
                                   "reverse proxy qui fait le HTTPS.")
    return out
