import os
import secrets
import time
from base64 import b32decode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Barrier
from typing import Self
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from tori.auth import (
    login_provider,
    passwords,
    session_cookie,
    token_hash,
    two_step_cookie,
)
from tori.db import database_engine
from tori.login_providers import VerifiedIdentity
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Identity,
    MailProof,
    MailProofToken,
    Store,
    TwoStepChallenge,
    TwoStepFactor,
    User,
)
from tori.models import Session as LoginSession
from tori.two_step import totp

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"
password = "the staff password"
settings = "/api/me/two-step"
verify = "/api/auth/two-step"


class AuthenticatorClock(datetime):
    step = 60_000_000

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(cls.step * 30, tz)


class SignInClock(datetime):
    timestamp_utc: float

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(cls.timestamp_utc, tz)


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("TORI_TWO_STEP_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr("tori.two_step.datetime", AuthenticatorClock)
    monkeypatch.setattr(AuthenticatorClock, "step", 60_000_000)


def account(role: str = "staff") -> tuple[UUID, str]:
    key = uuid4().hex
    email = f"{key}@example.test"
    with Session(database_engine()) as db, db.begin():
        store_id = None
        if role == "staff":
            store = Store(code=key, name_en="Test shop", name_vi="Cửa hàng thử nghiệm")
            db.add(store)
            db.flush()
            store_id = store.id
        user = User(
            email=email,
            password_hash=passwords.hash(password),
            role=role,
            store_id=store_id,
        )
        db.add(user)
        db.flush()
        return user.id, email


def browser(address: str | None = None) -> TestClient:
    return TestClient(
        app,
        base_url=origin,
        headers={"Origin": origin},
        client=(address or uuid4().hex, 5000),
    )


def login(client: TestClient, email: str, current_password: str = password) -> Response:
    return client.post(
        "/api/auth/login", json={"email": email, "password": current_password}
    )


def code(key: str, offset: int = 0) -> str:
    return totp(b32decode(key), AuthenticatorClock.step + offset)


def enroll(client: TestClient, email: str) -> tuple[str, list[str]]:
    assert login(client, email).status_code == 200
    response = client.post(f"{settings}/setup")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    setup = response.json()
    assert setup["uri"].startswith("otpauth://totp/Tori:")
    key: str = setup["key"]
    answer = client.post(f"{settings}/confirm", json={"code": code(key)})
    assert answer.status_code == 200
    codes: list[str] = answer.json()["recovery_codes"]
    assert len(set(codes)) == 10
    return key, codes


def pending(client: TestClient, email: str) -> None:
    response = login(client, email)
    assert response.status_code == 202
    assert response.json() == {"two_step_required": True}
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    assert "Max-Age=300" in response.headers["set-cookie"]
    assert session_cookie not in response.cookies
    assert client.get("/api/me").status_code == 401


def test_setup_requires_confirmation_revokes_other_sessions_and_protects_disable() -> (
    None
):
    user_id, email = account()
    with browser() as here, browser() as elsewhere, browser() as copy:
        assert (
            login(here, email).status_code == login(elsewhere, email).status_code == 200
        )
        assert here.get(settings).json() == {"available": True, "enabled": False}
        assert (
            here.post(
                f"{settings}/setup", headers={"Origin": "https://other.test"}
            ).status_code
            == 403
        )
        key = here.post(f"{settings}/setup").json()["key"]
        assert login(elsewhere, email).status_code == 200
        assert (
            here.post(f"{settings}/confirm", json={"code": "invalid"}).status_code
            == 400
        )
        assert elsewhere.get("/api/me").status_code == 200
        copy.cookies.update(here.cookies)
        result = here.post(f"{settings}/confirm", json={"code": code(key)})
        recovery: list[str] = result.json()["recovery_codes"]
        assert (
            len(set(recovery)) == 10 and result.headers["cache-control"] == "no-store"
        )
        assert (
            here.post(f"{settings}/confirm", json={"code": code(key)}).status_code
            == 400
        )
        assert here.get(settings).json() == {"available": True, "enabled": True}
        assert elsewhere.get("/api/me").status_code == 401
        assert copy.get("/api/me").status_code == 401
        assert here.get("/api/me").status_code == 200
        assert key not in here.get(settings).text
        assert all(item not in here.get(settings).text for item in recovery)
        with Session(database_engine()) as db:
            factor = db.get_one(TwoStepFactor, user_id)
            assert b32decode(key) not in factor.encrypted_secret
            assert len(factor.recovery_hashes) == 10
            assert not set(recovery) & set(factor.recovery_hashes)
        pending(elsewhere, email)
        assert elsewhere.post(verify, json={"code": recovery[0]}).status_code == 200
        assert (
            here.post(
                f"{settings}/disable", json={"password": "wrong", "code": recovery[1]}
            ).status_code
            == 400
        )
        assert (
            here.post(
                f"{settings}/disable", json={"password": password, "code": "invalid"}
            ).status_code
            == 400
        )
        assert here.get(settings).json()["enabled"]
        copy.cookies.update(here.cookies)
        assert (
            here.post(
                f"{settings}/disable", json={"password": password, "code": recovery[1]}
            ).status_code
            == 204
        )
        assert here.get("/api/me").status_code == 200
        assert elsewhere.get("/api/me").status_code == 401
        assert copy.get("/api/me").status_code == 401
        assert login(elsewhere, email).status_code == 200


def test_request_waiting_for_account_lock_cannot_use_a_revoked_session() -> None:
    user_id, email = account()
    engine = database_engine()
    with browser() as client, ThreadPoolExecutor(1) as pool, Session(engine) as holder:
        assert login(client, email).status_code == 200
        holder.get_one(User, user_id, with_for_update=True)
        pid = holder.scalar(select(func.pg_backend_pid()))
        waiting = pool.submit(client.post, f"{settings}/setup")
        deadline = time.monotonic() + 5
        with engine.connect() as probe:
            while not probe.scalar(
                text(
                    "SELECT EXISTS (SELECT FROM pg_stat_activity "
                    "WHERE :pid = ANY(pg_blocking_pids(pid)))"
                ),
                {"pid": pid},
            ):
                assert time.monotonic() < deadline
                time.sleep(0.02)
        holder.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
        holder.commit()
        assert waiting.result(timeout=5).status_code == 401


def test_replay_and_two_requests_racing_for_one_code() -> None:
    _, email = account()
    with browser() as here:
        key, _ = enroll(here, email)
    with browser() as first, browser() as second:
        pending(first, email)
        pending(second, email)
        assert first.post(verify, json={"code": code(key)}).status_code == 400
        AuthenticatorClock.step += 1
        new_code = code(key)
        arrive = Barrier(2, timeout=5)

        def submit(client: TestClient) -> Response:
            arrive.wait()
            return client.post(verify, json={"code": new_code})

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(submit, (first, second)))
        assert sorted(response.status_code for response in outcomes) == [200, 400]
        assert sum(session_cookie in response.cookies for response in outcomes) == 1
        for client, response in zip((first, second), outcomes, strict=True):
            if response.status_code == 400:
                assert client.get("/api/me").status_code == 401


def test_recovery_code_and_challenge_are_both_single_use() -> None:
    _, email = account()
    with browser() as here, browser() as first, browser() as second:
        _, recovery = enroll(here, email)
        pending(first, email)
        pending(second, email)
        token = first.cookies[two_step_cookie]
        old_cookies = dict(first.cookies)
        with browser() as unrelated:
            unrelated.cookies.set(two_step_cookie, token)
            assert unrelated.post(verify, json={"code": recovery[0]}).status_code == 401
            assert unrelated.get("/api/me").status_code == 401
        with browser() as mismatched:
            mismatched.cookies.update({**dict(second.cookies), two_step_cookie: token})
            assert (
                mismatched.post(verify, json={"code": recovery[0]}).status_code == 401
            )
        assert first.post(verify, json={"code": recovery[0]}).status_code == 200
        assert second.post(verify, json={"code": recovery[0]}).status_code == 400
        with browser() as replay:
            # A consumed challenge still fails with every original browser cookie.
            replay.cookies.update(old_cookies)
            assert replay.post(verify, json={"code": recovery[1]}).status_code == 401
            assert replay.get("/api/me").status_code == 401
        assert second.post(verify, json={"code": recovery[1]}).status_code == 200


def test_disable_shares_password_and_code_limits_across_addresses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    monkeypatch.setattr(SignInClock, "timestamp_utc", now.timestamp(), raising=False)
    monkeypatch.setattr("tori.auth.datetime", SignInClock)
    _, email = account()
    with browser() as here, browser() as sign_in:
        _, recovery = enroll(here, email)
        pending(sign_in, email)
        for _ in range(4):
            assert sign_in.post(verify, json={"code": "wrong"}).status_code == 400
        disable = f"{settings}/disable"
        assert (
            here.post(disable, json={"password": password, "code": "wrong"}).status_code
            == 400
        )
        with browser() as elsewhere:
            elsewhere.cookies.update(here.cookies)
            limited = elsewhere.post(
                disable, json={"password": password, "code": recovery[0]}
            )
            assert limited.status_code == 429
            assert int(limited.headers["Retry-After"]) > 0
        assert here.get(settings).json()["enabled"]

    _, email = account()
    with browser() as here:
        _, recovery = enroll(here, email)
        for _ in range(6):
            with browser() as elsewhere:
                elsewhere.cookies.update(here.cookies)
                assert (
                    elsewhere.post(
                        disable, json={"password": "wrong", "code": recovery[0]}
                    ).status_code
                    == 400
                )
        limited = here.post(disable, json={"password": password, "code": recovery[0]})
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert here.get(settings).json()["enabled"]
        with browser() as sign_in:
            pending(sign_in, email)
            assert sign_in.post(verify, json={"code": recovery[0]}).status_code == 200


def test_limits_count_account_and_address(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    monkeypatch.setattr(SignInClock, "timestamp_utc", now.timestamp(), raising=False)
    monkeypatch.setattr("tori.auth.datetime", SignInClock)
    _, email = account()
    with browser() as here:
        _, recovery = enroll(here, email)
    for _ in range(5):
        with browser() as client:
            pending(client, email)
            assert client.post(verify, json={"code": "wrong"}).status_code == 400
    with browser() as client:
        pending(client, email)
        limited = client.post(verify, json={"code": recovery[0]})
        assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
        assert client.get("/api/me").status_code == 401
    with browser() as client:
        for _ in range(30):
            assert client.post(verify, json={"code": "wrong"}).status_code == 401
        assert client.post(verify, json={"code": "wrong"}).status_code == 429


def test_password_reset_keeps_factor_and_invalidates_old_challenges_and_sessions() -> (
    None
):
    user_id, email = account("admin")
    with browser() as here, browser() as old, browser() as reset:
        _, recovery = enroll(here, email)
        pending(old, email)
        token = secrets.token_urlsafe(32)
        proof_id = uuid4()
        with Session(database_engine()) as db, db.begin():
            db.add(
                MailProof(
                    id=proof_id,
                    purpose="reset",
                    email=email,
                    user_id=user_id,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                )
            )
            db.flush()
            db.add(MailProofToken(proof_id=proof_id, token_hash=token_hash(token)))
        new_password = "a replacement password"
        response = reset.post(
            "/api/auth/email/reset", json={"token": token, "password": new_password}
        )
        assert response.status_code == 202 and session_cookie not in response.cookies
        assert (
            here.get("/api/me").status_code == reset.get("/api/me").status_code == 401
        )
        assert old.post(verify, json={"code": recovery[0]}).status_code == 401
        assert reset.post(verify, json={"code": "wrong"}).status_code == 400
        assert reset.post(verify, json={"code": recovery[0]}).status_code == 200
        assert reset.get(settings).json()["enabled"]
        assert login(old, email).status_code == 401
        assert login(old, email, new_password).status_code == 202


@pytest.mark.parametrize("provider", ["google", "facebook"])
def test_provider_requires_and_honors_second_step(provider: str) -> None:
    user_id, email = account()
    identity = uuid4().hex
    with browser() as here:
        _, recovery = enroll(here, email)
    with Session(database_engine()) as db, db.begin():
        db.add(Identity(provider=provider, subject=identity, user_id=user_id))

    class Provider:
        state: str

        def authorization_url(self, state: str, verifier: str) -> str:
            self.state = state
            return f"https://provider.example.test/?state={state}"

        def exchange(self, code: str, verifier: str) -> VerifiedIdentity:
            return VerifiedIdentity(identity, email, True)

    adapter = Provider()
    app.dependency_overrides[login_provider] = lambda: adapter
    try:
        with browser() as client:
            path = f"/api/auth/{provider}"
            assert (
                client.get(
                    f"{path}/start?next=checkout", follow_redirects=False
                ).status_code
                == 303
            )
            callback = client.get(
                f"{path}/callback",
                params={"state": adapter.state, "code": "fixture"},
                follow_redirects=False,
            )
            assert callback.headers["Location"] == "/account/two-step?next=checkout"
            assert session_cookie not in callback.cookies
            assert client.get("/api/me").status_code == 401
            assert client.post(verify, json={"code": recovery[0]}).status_code == 200
            assert client.get("/api/me").json()["role"] == "staff"
    finally:
        app.dependency_overrides.pop(login_provider)


def test_expired_challenge_and_missing_deployment_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, email = account()
    _, unenrolled = account("admin")
    with browser() as here, browser() as client, browser() as without_key:
        _, recovery = enroll(here, email)
        pending(client, email)
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(TwoStepChallenge)
                .where(TwoStepChallenge.user_id == user_id)
                .values(expires_at=func.clock_timestamp() - timedelta(seconds=1))
            )
        assert client.post(verify, json={"code": recovery[0]}).status_code == 401
        monkeypatch.delenv("TORI_TWO_STEP_KEY")
        assert login(without_key, unenrolled).status_code == 200
        assert without_key.get(settings).json() == {
            "available": False,
            "enabled": False,
        }
        assert without_key.post(f"{settings}/setup").status_code == 403
        pending(client, email)
        assert client.get("/api/me").status_code == 401
        assert client.post(verify, json={"code": "000000"}).status_code == 400
        assert client.post(verify, json={"code": recovery[0]}).status_code == 200
        assert client.post(verify, json={"code": recovery[0]}).status_code == 401


def test_roles_and_audited_admin_recovery() -> None:
    staff_id, staff_email = account()
    admin_id, admin_email = account("admin")
    _, customer_email = account("customer")
    path = f"/api/admin/users/{staff_id}/two-step/reset"
    with (
        browser() as staff,
        browser() as admin,
        browser() as customer,
        browser() as old,
    ):
        _, codes = enroll(staff, staff_email)
        _, _ = enroll(admin, admin_email)
        assert login(customer, customer_email).status_code == 200
        assert customer.get(settings).json() == {"available": False, "enabled": False}
        assert customer.post(f"{settings}/setup").status_code == 403
        assert customer.post(path).status_code == 403
        assert staff.post(path).status_code == 403
        assert (
            admin.post(f"/api/admin/users/{admin_id}/two-step/reset").status_code == 404
        )
        own_lock = admin.put(
            f"/api/admin/users/{admin_id}/lock",
            json={"locked": True, "reason": "Checking the account lock"},
        )
        assert own_lock.status_code == 409
        assert own_lock.json()["detail"]["code"] == "cannot_lock_self"
        assert admin.get("/api/me").status_code == 200
        pending(old, staff_email)
        assert admin.post(path).status_code == 204
        assert staff.get("/api/me").status_code == 401
        assert old.post(verify, json={"code": codes[0]}).status_code == 401
        assert login(staff, staff_email).status_code == 200
        with Session(database_engine()) as db:
            event = db.scalar(
                select(AdminAuditEvent).where(
                    AdminAuditEvent.action == "staff.two_step_reset",
                    AdminAuditEvent.subject_id == str(staff_id),
                )
            )
            assert (
                event is not None
                and event.actor_id == admin_id
                and event.details is None
            )


def test_recovery_material_is_private(caplog: pytest.LogCaptureFixture) -> None:
    user_id, email = account()
    _, admin_email = account("admin")
    with browser() as here, browser() as sign_in, browser() as admin:
        key, recovery = enroll(here, email)
        refused = here.post("/api/me/export")
        assert refused.status_code == 401
        pending(sign_in, email)
        malformed = sign_in.post(verify, json={"code": recovery[0] * 3})
        assert malformed.status_code == 422
        assert malformed.headers["Cache-Control"] == "no-store"
        assert sign_in.get("/api/me").status_code == 401
        accepted = sign_in.post(verify, json={"code": recovery[0]})
        assert accepted.status_code == 200
        with Session(database_engine()) as db:
            store_id = db.get_one(User, user_id).store_id
        assert login(admin, admin_email).status_code == 200
        changed = admin.put(
            f"/api/admin/users/{user_id}/role",
            json={
                "role": "customer",
                "store_id": None,
                "previous_role": "staff",
                "previous_store_id": store_id,
                "reason": "End staff access",
            },
        )
        assert changed.status_code == 200
        assert login(here, email).status_code == 200
        export = here.post("/api/me/export")
        assert export.status_code == 200
        for output in (
            refused.text,
            malformed.text,
            accepted.text,
            export.text,
            caplog.text,
        ):
            assert key not in output
            assert all(item not in output for item in recovery)
