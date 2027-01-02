from datetime import UTC, datetime
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet, InvalidToken

from tori.models import TwoStepFactor
from tori.two_step import (
    accept_code,
    accept_totp,
    open_secret,
    recovery_digest,
    seal_secret,
    totp,
    two_step_cipher,
)


def test_two_step_storage_encrypts_the_secret_for_one_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TORI_TWO_STEP_KEY", Fernet.generate_key().decode("ascii"))
    cipher = two_step_cipher()
    assert cipher is not None
    account_id = uuid4()
    secret = b"01234567890123456789"
    encrypted = seal_secret(cipher, account_id, secret)

    assert secret not in encrypted
    assert open_secret(cipher, account_id, encrypted) == secret
    with pytest.raises(InvalidToken):
        open_secret(cipher, uuid4(), encrypted)
    with pytest.raises(InvalidToken):
        open_secret(Fernet(Fernet.generate_key()), account_id, encrypted)


@pytest.mark.parametrize("key", [None, "", "not-a-fernet-key"])
def test_two_step_storage_unavailable_without_a_valid_key(
    monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    if key is None:
        monkeypatch.delenv("TORI_TWO_STEP_KEY", raising=False)
    else:
        monkeypatch.setenv("TORI_TWO_STEP_KEY", key)

    assert two_step_cipher() is None


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_rfc_6238_sha1_vectors(timestamp: int, expected: str) -> None:
    assert totp(b"12345678901234567890", timestamp // 30, digits=8) == expected


def test_recovery_uses_only_the_hash_and_remains_available_without_the_key() -> None:
    code = "195926a8ae4e3835e394236ec6a8cec4"
    digest = recovery_digest(code)
    factor = TwoStepFactor(recovery_hashes=[digest])
    assert code not in factor.recovery_hashes
    assert not accept_code(None, factor, "wrong")
    assert factor.recovery_hashes == [digest]
    assert accept_code(None, factor, code)
    assert not accept_code(None, factor, code)


@pytest.mark.parametrize("advance", [0, 1])
def test_matching_codes_in_overlapping_time_windows_are_single_use(
    monkeypatch: pytest.MonkeyPatch, advance: int
) -> None:
    cipher = Fernet(Fernet.generate_key())
    account_id = uuid4()
    current = int(datetime.now(UTC).timestamp()) // 30
    factor = TwoStepFactor(
        user_id=account_id,
        encrypted_secret=seal_secret(cipher, account_id, b"01234567890123456789"),
    )

    class Clock:
        step = current

        @classmethod
        def now(cls, _tz: object) -> datetime:
            return datetime.fromtimestamp(cls.step * 30, UTC)

    def matching_codes(_secret: bytes, step: int) -> str:
        return "123456" if step in (current, current + 1 + advance) else "654321"

    monkeypatch.setattr("tori.two_step.datetime", Clock)
    monkeypatch.setattr("tori.two_step.totp", matching_codes)
    assert accept_totp(cipher, factor, "123456")
    Clock.step += advance
    assert not accept_totp(cipher, factor, "123456")
