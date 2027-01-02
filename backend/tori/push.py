"""Web Push transport for order alerts."""

import json
import logging
import os
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import Error as BadBase64
from typing import Literal
from uuid import UUID

import httpx
import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ec import (
    ECDH,
    SECP256R1,
    EllipticCurvePrivateKey,
    EllipticCurvePublicKey,
    derive_private_key,
    generate_private_key,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy.orm import Session

from tori.models import Order, OrderClaim

log = logging.getLogger(__name__)

_PUSH_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})
max_subscriptions = 5
PushResult = Literal["sent", "gone", "retry", "rejected"]

_private_key: EllipticCurvePrivateKey | None = None
_public_key_bytes: bytes = b""
_vapid_subject: str = ""


def _load_vapid() -> None:
    global _private_key, _public_key_bytes, _vapid_subject
    raw = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not raw:
        return
    key_bytes = urlsafe_b64decode(raw + "==")
    _private_key = derive_private_key(int.from_bytes(key_bytes, "big"), SECP256R1())
    _public_key_bytes = _private_key.public_key().public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )
    _vapid_subject = os.environ.get("VAPID_SUBJECT", "").strip() or os.environ.get(
        "APP_ORIGIN", ""
    )


try:
    _load_vapid()
except (ValueError, BadBase64, UnsupportedAlgorithm):
    log.warning(
        "VAPID_PRIVATE_KEY is malformed; push notifications wait for a valid key"
    )


def vapid_public_key() -> str:
    """The unpadded base64url of the application server key, for the frontend."""
    return urlsafe_b64encode(_public_key_bytes).rstrip(b"=").decode()


def validate_push_endpoint(endpoint: str) -> httpx.URL:
    if "#" in endpoint or any(character.isspace() for character in endpoint):
        raise ValueError("Unsupported push endpoint")
    try:
        url = httpx.URL(endpoint)
    except httpx.InvalidURL:
        raise ValueError("Unsupported push endpoint") from None
    authority = endpoint.partition("://")[2].partition("/")[0].partition("?")[0]
    if (
        url.scheme != "https"
        or url.host not in _PUSH_HOSTS
        or authority.lower() not in (url.host, f"{url.host}:443")
    ):
        raise ValueError("Unsupported push endpoint")
    return url


def _vapid_token(endpoint: httpx.URL) -> str:
    assert _private_key is not None
    audience = f"https://{endpoint.host}"
    return jwt.encode(
        {"aud": audience, "exp": int(time.time()) + 3600, "sub": _vapid_subject},
        _private_key,
        algorithm="ES256",
    )


def _encrypt(
    data: bytes, client_pub_bytes: bytes, auth_secret: bytes
) -> tuple[bytes, bytes]:
    """RFC 8291 aes128gcm content encryption."""
    server_key = generate_private_key(SECP256R1())
    server_pub = server_key.public_key()
    server_pub_bytes = server_pub.public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )

    client_pub = EllipticCurvePublicKey.from_encoded_point(
        SECP256R1(), client_pub_bytes
    )
    shared = server_key.exchange(ECDH(), client_pub)

    # IKM
    ikm_info = b"WebPush: info\x00" + client_pub_bytes + server_pub_bytes
    ikm = HKDF(SHA256(), 32, auth_secret, ikm_info).derive(shared)

    salt = os.urandom(16)
    # Content encryption key
    cek = HKDF(SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    # Nonce
    nonce = HKDF(SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)

    padded = data + b"\x02"
    encrypted = AESGCM(cek).encrypt(nonce, padded, None)

    # aes128gcm header: salt(16) + rs(4) + idlen(1) + keyid(65) + encrypted
    rs = (len(encrypted) + 86).to_bytes(4, "big")
    header = salt + rs + len(server_pub_bytes).to_bytes(1, "big") + server_pub_bytes
    return header + encrypted, server_pub_bytes


def _pad(key: str) -> bytes:
    return urlsafe_b64decode(key + "==")


def send_push(
    endpoint: str, p256dh: str, auth: str, payload: dict[str, str]
) -> PushResult:
    if _private_key is None:
        return "rejected"
    try:
        url = validate_push_endpoint(endpoint)
    except ValueError:
        return "gone"
    try:
        body, _ = _encrypt(
            json.dumps(payload, ensure_ascii=False).encode(),
            _pad(p256dh),
            _pad(auth),
        )
    except (ValueError, BadBase64, UnsupportedAlgorithm):
        return "gone"
    try:
        token = _vapid_token(url)
        pub_b64 = urlsafe_b64encode(_public_key_bytes).rstrip(b"=").decode()
        response = httpx.post(
            url,
            content=body,
            headers={
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": "86400",
                "Authorization": f"vapid t={token}, k={pub_b64}",
            },
            timeout=10,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx.RequestError:
        return "retry"
    except (ValueError, UnsupportedAlgorithm, jwt.PyJWTError):
        log.warning("Web Push delivery failed")
        return "rejected"
    status = response.status_code
    if 200 <= status < 300:
        return "sent"
    if status in (404, 410):
        return "gone"
    return "retry" if status in (408, 429) or status >= 500 else "rejected"


def push_order(db: Session, order_id: UUID | None, user_id: UUID) -> Order | None:
    if order_id is None or (order := db.get(Order, order_id)) is None:
        return None
    claim = db.get(OrderClaim, order_id)
    return order if (claim.user_id if claim else order.principal) == user_id else None
