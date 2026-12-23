import os
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from typing import Self
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.account_mail import mail_kind
from tori.auth import address_attempts, login_provider, passwords
from tori.db import database_engine
from tori.login_providers import ProviderError, VerifiedIdentity
from tori.main import app
from tori.models import (
    Identity,
    LoginLimit,
    MailProof,
    OutboxJob,
    User,
)
from tori.models import (
    Session as LoginSession,
)

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"


@pytest.fixture
def account(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, TestClient]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex
    email = f"{unique}@example.test"
    engine = database_engine()
    with Session(engine) as db:
        db.add(User(email=email, password_hash=passwords.hash("test-password")))
        db.commit()
    try:
        with TestClient(app, base_url=origin, client=(unique, 5000)) as client:
            yield email, client
    finally:
        app.dependency_overrides.clear()
        with Session(engine) as db:
            addresses = [email, f"new-{email}"]
            proof_ids = db.scalars(
                select(MailProof.id).where(MailProof.email.in_(addresses))
            )
            job_keys = [f"{mail_kind}:{proof_id}" for proof_id in proof_ids]
            db.execute(delete(OutboxJob).where(OutboxJob.operation_key.in_(job_keys)))
            db.execute(delete(MailProof).where(MailProof.email.in_(addresses)))
            db.execute(delete(LoginLimit).where(LoginLimit.client.startswith(unique)))
            db.execute(delete(User).where(User.email.in_([email, f"new-{email}"])))
            db.commit()


def test_password_login_rotation_logout_and_origin(
    account: tuple[str, TestClient],
) -> None:
    email, client = account
    data = {"email": email.upper(), "password": "test-password"}
    assert client.post("/api/auth/login", json=data).status_code == 403
    assert (
        client.post(
            "/api/auth/login",
            json={**data, "password": "wrong"},
            headers={"Origin": origin},
        ).status_code
        == 401
    )
    response = client.post("/api/auth/login", json=data, headers={"Origin": origin})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    old_cookie = client.cookies.get("__Host-tori")
    assert client.get("/api/me").json() == {"email": email, "role": "customer"}
    assert (
        client.post(
            "/api/auth/login", json=data, headers={"Origin": origin}
        ).status_code
        == 200
    )
    assert client.cookies.get("__Host-tori") != old_cookie
    assert (
        client.get(
            "/api/me", headers={"Cookie": f"__Host-tori={old_cookie}"}
        ).status_code
        == 401
    )
    assert client.post("/api/logout", headers={"Origin": origin}).status_code == 204
    assert client.get("/api/me").status_code == 401


class FixedClock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls(2026, 1, 1, tzinfo=tz)


def sign_in(client: TestClient, email: str, password: str) -> Response:
    response: Response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": origin},
    )
    return response


def test_guessing_one_account_is_blocked_without_blocking_its_neighbours(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, client = account
    for spelling in [email, f" {email.upper()} "] * 6:
        assert sign_in(client, spelling, "wrong").status_code == 401
    for _ in range(address_attempts):
        response = sign_in(client, email, "test-password")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"
    assert sign_in(client, f"other-{email}", "wrong").status_code == 401


def test_class_behind_one_address_signs_in_within_a_higher_ceiling(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, client = account
    address = email.partition("@")[0]
    for student in range(20):
        assert sign_in(client, f"{student}-{email}", "wrong").status_code == 401
    assert sign_in(client, email, "test-password").status_code == 200
    with Session(database_engine()) as db, db.begin():
        counted = db.get_one(LoginLimit, address)
        assert counted.attempts == 21
        counted.attempts = address_attempts - 1
    assert sign_in(client, f"last-{email}", "wrong").status_code == 401
    assert sign_in(client, email, "test-password").status_code == 429


def test_one_ipv6_network_counts_as_one_address(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, _ = account
    # A /64 of its own for each run; one home or phone can use every address in it.
    run = uuid4().hex
    network = f"2001:db8:{run[:4]}:{run[4:8]}"
    for host in range(1, 13):
        with TestClient(
            app, base_url=origin, client=(f"{network}::{host:x}", 5000)
        ) as client:
            assert sign_in(client, email, "wrong").status_code == 401
    with TestClient(app, base_url=origin, client=(f"{network}::ff", 5000)) as client:
        assert sign_in(client, email, "wrong").status_code == 429
    for other in ("2001:db9::1", "203.0.113.7", "::ffff:203.0.113.8"):
        with TestClient(app, base_url=origin, client=(other, 5000)) as client:
            assert sign_in(client, email, "wrong").status_code == 401
    with Session(database_engine()) as db:
        counted = set(db.scalars(select(LoginLimit.client)))
    assert {"2001:db9::/64", "203.0.113.7", "203.0.113.8"} <= counted


def test_role_changes_revoke_existing_sessions(account: tuple[str, TestClient]) -> None:
    email, client = account
    assert (
        client.post(
            "/api/auth/login",
            json={"email": email, "password": "test-password"},
            headers={"Origin": origin},
        ).status_code
        == 200
    )
    with Session(database_engine()) as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = "admin"
        db.flush()
        user.role = "customer"
        db.commit()
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("provider", ["google", "facebook"])
def test_oauth_state_verified_email_and_linking(
    account: tuple[str, TestClient], provider: str
) -> None:
    email, client = account

    class FakeProvider:
        state = ""
        verifier = ""

        def authorization_url(self, state: str, verifier: str) -> str:
            self.state, self.verifier = state, verifier
            return f"https://provider.example.test/?state={state}"

        def exchange(self, code: str, verifier: str) -> VerifiedIdentity:
            assert verifier == self.verifier
            if code == "missing":
                return VerifiedIdentity("missing", None, False)
            if code == "existing":
                return VerifiedIdentity("collision", email, True)
            if code == "down":
                raise ProviderError("provider_unavailable")
            assert code == "new"
            return VerifiedIdentity("fake-subject", f"new-{email}", True)

    adapter = FakeProvider()
    app.dependency_overrides[login_provider] = lambda: adapter
    path = f"/api/auth/{provider}"
    assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
    wrong = client.get(
        f"{path}/callback",
        params={"state": "wrong", "code": "new"},
        follow_redirects=False,
    )
    assert wrong.status_code == 303
    assert wrong.headers["location"] == "/account/login?oauth_error=invalid_state"
    cases = (
        (
            {"error": "access_denied", "error_description": "do not reflect"},
            "/account/login?oauth_error=declined",
        ),
        ({"code": "missing"}, "/account/login?oauth_error=email_missing"),
        ({"code": "existing"}, "/account/social-check"),
        ({"code": "down"}, "/account/login?oauth_error=provider_unavailable"),
    )
    for params, location in cases:
        assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
        response = client.get(
            f"{path}/callback",
            params={"state": adapter.state, **params},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == location
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert client.cookies.get(f"__Host-tori-{provider}") is None
        assert client.get("/api/me").status_code == 401
    assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
    success = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "code": "new"},
        follow_redirects=False,
    )
    assert success.status_code == 303
    if provider == "google":
        assert success.headers["location"] == "/"
        assert client.get("/api/me").json() == {
            "email": f"new-{email}",
            "role": "customer",
        }
    else:
        assert success.headers["location"] == "/account/social-check"
        assert client.get("/api/me").status_code == 401
    replay = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "code": "new"},
        follow_redirects=False,
    )
    assert replay.headers["location"] == "/account/login?oauth_error=invalid_state"


def test_inactive_account_cannot_login_or_use_oauth(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    email, client = account
    engine = database_engine()
    with Session(engine) as db, db.begin():
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        user.active = False
        user_id = user.id
        db.add(Identity(provider="google", subject="inactive-sub", user_id=user_id))

    password_login = sign_in(client, email, "test-password")
    assert password_login.status_code == 401
    assert password_login.json()["detail"] == "Invalid credentials"
    assert client.cookies.get("__Host-tori") is None
    with Session(engine) as db:
        assert (
            db.scalars(
                select(LoginSession.token_hash).where(LoginSession.user_id == user_id)
            ).all()
            == []
        )

    class FakeProvider:
        state = ""

        def authorization_url(self, state: str, verifier: str) -> str:
            self.state = state
            return f"https://provider.example.test/?state={state}"

        def exchange(self, code: str, verifier: str) -> VerifiedIdentity:
            return VerifiedIdentity("inactive-sub", email, True)

    adapter = FakeProvider()
    app.dependency_overrides[login_provider] = lambda: adapter
    path = "/api/auth/google"

    assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
    provider_err = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "error": "server_error"},
        follow_redirects=False,
    )
    assert provider_err.status_code == 303
    assert (
        provider_err.headers["location"] == "/account/login?oauth_error=provider_error"
    )
    assert client.cookies.get("__Host-tori-google") is None
    assert client.cookies.get("__Host-tori") is None

    assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
    inactive = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "code": "ok"},
        follow_redirects=False,
    )
    assert inactive.status_code == 303
    assert (
        inactive.headers["location"] == "/account/login?oauth_error=account_unavailable"
    )
    assert client.cookies.get("__Host-tori-google") is None
    assert client.cookies.get("__Host-tori") is None
    with Session(engine) as db:
        assert (
            db.scalars(
                select(LoginSession.token_hash).where(LoginSession.user_id == user_id)
            ).all()
            == []
        )

    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    host = email.partition("@")[0]
    with Session(engine) as db, db.begin():
        # The sign-in and callbacks above already count against this address.
        db.merge(
            LoginLimit(
                client=host,
                window_start=FixedClock(2026, 1, 1, tzinfo=UTC),
                attempts=address_attempts,
            )
        )
    assert client.get(f"{path}/start", follow_redirects=False).status_code == 303
    limited = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "code": "ok"},
        follow_redirects=False,
    )
    assert limited.status_code == 303
    assert limited.headers["location"] == "/account/login?oauth_error=rate_limited"
    assert client.cookies.get("__Host-tori-google") is None
    assert client.cookies.get("__Host-tori") is None
