"""Envoyer une notification à un navigateur : Web Push (RFC 8030), message chiffré (RFC 8291), clé du site (RFC 8292).

Le message passe par le service du navigateur (Apple, Google, Mozilla ou Microsoft), qui ne peut pas le lire. Seules les adresses
de ces quatre services sont acceptées : sinon, une adresse inventée ferait appeler n'importe quelle machine par le site.
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import re
import ssl
import struct
import time
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings

HOSTS = ("web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com")
DOMAINS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
TIMEOUT_S = 10
KEEP_S = 24 * 3600                  # téléphone éteint : le service garde le message un jour
TOKEN_S = 12 * 3600                 # 24 heures au plus, dit la norme
MAX_TEXT = 3000                     # octets ; les services en acceptent 4096, chiffrement compris
RECORD = 4096
_CURVE = ec.SECP256R1()
_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    """Lève ValueError si ce n'est pas du base64 d'adresse."""
    if not re.fullmatch(r"[A-Za-z0-9_-]*={0,2}", text):
        raise ValueError("base64")
    text = text.rstrip("=")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed(endpoint: str) -> bool:
    """Une adresse en https d'un des services connus, sans port, ni nom, ni mot de passe."""
    if len(endpoint) > 1000 or not re.fullmatch(r"https://[a-z0-9.-]+/[!-~]+", endpoint):
        return False
    host = urlsplit(endpoint).netloc
    return host in HOSTS or host.endswith(DOMAINS)


def _derive(key: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(key)


@lru_cache(maxsize=4)
def _site_key(secret: str) -> ec.EllipticCurvePrivateKey:
    """La clé du site, tirée de JD_SECRET_KEY : rien de plus à garder, et la même dans tous ses services."""
    number = int.from_bytes(_derive(secret.encode(), b"jungle-diff", b"parties.webpush.vapid", 48), "big")
    return ec.derive_private_key(number % (_ORDER - 1) + 1, _CURVE)


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def public_key() -> str:
    """Ce que le navigateur demande pour s'abonner. Change avec JD_SECRET_KEY : il faut alors réactiver les notifications."""
    return b64(_point(_site_key(settings.SECRET_KEY).public_key()))


def readable_key(p256dh: bytes) -> bool:
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, p256dh)
    except ValueError:
        return False
    return len(p256dh) == 65


def signature(endpoint: str, now: float | None = None) -> str:
    """L'en-tête Authorization : le site prouve au service que c'est à lui que le navigateur s'est abonné."""
    key, at = _site_key(settings.SECRET_KEY), urlsplit(endpoint)
    claims = {"aud": f"https://{at.netloc}", "exp": int(now or time.time()) + TOKEN_S, "sub": settings.JD_PUSH_CONTACT}
    body = ".".join(b64(json.dumps(part, separators=(",", ":")).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={body}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public_key()}"


def encrypt(text: bytes, p256dh: bytes, auth: bytes, salt: bytes | None = None,
            own: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """Le message, lisible par ce navigateur seul. `salt` et `own` ne se donnent que pour vérifier l'exemple de la norme."""
    salt, own = salt or os.urandom(16), own or ec.generate_private_key(_CURVE)
    mine = _point(own.public_key())
    shared = own.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, p256dh))
    secret = _derive(shared, auth, b"WebPush: info\0" + p256dh + mine, 32)
    key = _derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _derive(secret, salt, b"Content-Encoding: nonce\0", 12)
    return salt + struct.pack(">IB", RECORD, len(mine)) + mine + AESGCM(key).encrypt(nonce, text + b"\x02", None)


def send(endpoint: str, p256dh: bytes, auth: bytes, message: dict, topic: str) -> tuple[int, int]:
    """Envoie, et rend (code HTTP, secondes d'attente demandées). Lève OSError ou HTTPException si le service ne répond pas.

    `topic` : 32 caractères au plus ; un message en attente avec le même sujet est remplacé. Aucune redirection n'est suivie.
    """
    if not allowed(endpoint):
        raise ValueError("adresse refusée")
    text = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if len(text) > MAX_TEXT:
        raise ValueError("message trop long")
    at = urlsplit(endpoint)
    connection = http.client.HTTPSConnection(at.netloc, timeout=TIMEOUT_S, context=ssl.create_default_context())
    try:
        connection.request("POST", endpoint[len("https://" + at.netloc):], encrypt(text, p256dh, auth), {
            "Authorization": signature(endpoint), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
            "TTL": str(KEEP_S), "Urgency": "high", "Topic": topic})
        answer = connection.getresponse()
        wait = answer.getheader("Retry-After") or ""
        return answer.status, int(wait) if re.fullmatch(r"\d{1,6}", wait) else 0
    finally:
        connection.close()
