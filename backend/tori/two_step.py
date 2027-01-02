import os
import secrets
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, hmac
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete
from sqlalchemy.orm import Session

from tori.models import TwoStepChallenge, TwoStepFactor, User

staff_roles = frozenset({"admin", "staff"})


class TwoStepCode(BaseModel):
    code: SecretStr = Field(min_length=1, max_length=64)


def two_step_cipher() -> Fernet | None:
    key = os.environ.get("TORI_TWO_STEP_KEY", "")
    try:
        return Fernet(key.encode("ascii"))
    except ValueError:
        return None


def seal_secret(cipher: Fernet, user_id: UUID, secret: bytes) -> bytes:
    return cipher.encrypt(user_id.bytes + secret)


def open_secret(
    cipher: Fernet, user_id: UUID, encrypted_secret: bytes, *, ttl: int | None = None
) -> bytes:
    plaintext = cipher.decrypt(encrypted_secret, ttl=ttl)
    if not plaintext.startswith(user_id.bytes):
        raise InvalidToken
    return plaintext[len(user_id.bytes) :]


def totp(secret: bytes, step: int, digits: int = 6) -> str:
    mac = hmac.HMAC(secret, hashes.SHA1())
    mac.update(step.to_bytes(8, "big"))
    digest = mac.finalize()
    offset = digest[-1] & 15
    number = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFF_FFFF
    return str(number % 10**digits).zfill(digits)


def accept_totp(
    cipher: Fernet | None, factor: TwoStepFactor, code: str, *, pending: bool = False
) -> bool:
    if cipher is None or len(code) != 6 or not code.isascii() or not code.isdecimal():
        return False
    try:
        secret = open_secret(
            cipher,
            factor.user_id,
            factor.encrypted_secret,
            ttl=600 if pending else None,
        )
    except InvalidToken:
        return False
    current = int(datetime.now(UTC).timestamp()) // 30
    matching_steps = [
        step
        for step in (current - 1, current, current + 1)
        if secrets.compare_digest(totp(secret, step), code)
    ]
    # Multiple steps can yield the same digits while their acceptance windows overlap.
    last = factor.last_accepted_step
    if not matching_steps or (last is not None and matching_steps[0] <= last):
        return False
    factor.last_accepted_step = matching_steps[-1]
    return True


def recovery_digest(code: str) -> str:
    return sha256(code.encode()).hexdigest()


def accept_code(cipher: Fernet | None, factor: TwoStepFactor, code: str) -> bool:
    code = code.strip()
    if accept_totp(cipher, factor, code):
        return True
    digest = recovery_digest(code)
    if digest not in factor.recovery_hashes:
        return False
    factor.recovery_hashes = [
        stored for stored in factor.recovery_hashes if stored != digest
    ]
    return True


def enabled_factor(db: Session, user: User) -> TwoStepFactor | None:
    if user.role not in staff_roles:
        return None
    factor = db.get(TwoStepFactor, user.id)
    return (
        factor if factor is not None and factor.last_accepted_step is not None else None
    )


def end_challenges(db: Session, user_id: UUID) -> None:
    db.execute(delete(TwoStepChallenge).where(TwoStepChallenge.user_id == user_id))
