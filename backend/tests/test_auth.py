import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Event, Lock
from typing import Self
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tori.account_mail import mail_kind, mails_per_recipient
from tori.auth import (
    account_failures,
    address_attempts,
    login_provider,
    oauth_user,
    passwords,
    session_cookie,
    token_hash,
)
from tori.checkout import guest_cookie
from tori.db import database_engine
from tori.login_providers import ProviderError, VerifiedIdentity
from tori.main import app
from tori.models import (
    GuestSession,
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
    assert client.get("/api/me").json() == {
        "email": email,
        "role": "customer",
        "name": None,
        "phone": None,
    }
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


def test_two_password_checks_run_at_once_and_the_rest_wait(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    email, client = account
    lock = Lock()
    running = most = checks = 0
    verify = Argon2Hasher.verify

    def counted(self: Argon2Hasher, password: str | bytes, hash: str | bytes) -> bool:
        nonlocal running, most, checks
        with lock:
            running += 1
            checks += 1
            most = max(most, running)
        try:
            time.sleep(0.05)
            return verify(self, password, hash)
        finally:
            with lock:
                running -= 1

    monkeypatch.setattr(Argon2Hasher, "verify", counted)

    def sign_in(address: str) -> int:
        return client.post(
            "/api/auth/login",
            json={"email": address, "password": "test-password"},
            headers={"Origin": origin},
        ).status_code

    # More than there are database turns, and most without an account.
    unknown = [f"{number}-{email}" for number in range(23)]
    with ThreadPoolExecutor(max_workers=24) as pool:
        answers = list(pool.map(sign_in, [email, *unknown]))
    assert answers == [200] + [401] * 23
    assert (checks, most) == (24, 2)


def test_sign_in_past_the_queue_is_told_at_once_to_try_again(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    email, client = account
    checked = Event()
    verify = Argon2Hasher.verify

    def held(self: Argon2Hasher, password: str | bytes, hash: str | bytes) -> bool:
        checked.wait(20)
        return verify(self, password, hash)

    monkeypatch.setattr(Argon2Hasher, "verify", held)

    def attempt(address: str) -> Response:
        return sign_in(client, address, "test-password")

    with ThreadPoolExecutor(max_workers=25) as pool:
        try:
            waiting = {pool.submit(attempt, f"{n}-{email}") for n in range(25)}
            refused = next(as_completed(waiting, timeout=10))
            assert refused.result().status_code == 429
            known, unknown = attempt(email), attempt(f"nobody-{email}")
            for answer in (known, unknown):
                assert answer.status_code == 429
                assert answer.headers["retry-after"] == "10"
            assert known.json() == unknown.json() == refused.result().json()
            # Those who wait keep no database turn from the rest of the shop.
            assert not checked.is_set() and client.get("/api/me").status_code == 401
        finally:
            checked.set()
        answers = [future.result().status_code for future in waiting]
    assert sorted(answers) == [401] * 24 + [429]
    assert attempt(email).status_code == 200


def test_an_address_past_its_limit_takes_no_place_in_the_queue(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    email, client = account
    address = email.partition("@")[0]
    checked = Event()
    verify = Argon2Hasher.verify

    def held(self: Argon2Hasher, password: str | bytes, hash: str | bytes) -> bool:
        checked.wait(30)
        return verify(self, password, hash)

    monkeypatch.setattr(Argon2Hasher, "verify", held)
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    monkeypatch.setattr(
        "tori.auth.client_address",
        lambda request: request.headers.get("x-test-address", address),
    )

    def attempt(number: int) -> Response:
        if number % 2:
            return sign_in(client, f"{number}-{email}", "wrong")
        # The other routes with a password share the queue.
        path = "verify" if number % 4 else "reset"
        response: Response = client.post(
            f"/api/auth/email/{path}",
            json={"token": "x" * 43, "password": "a-new-password"},
            headers={"Origin": origin},
        )
        return response

    def attempts() -> int:
        with Session(database_engine()) as db:
            return db.get_one(LoginLimit, address).attempts

    with Session(database_engine()) as db, db.begin():
        db.add(
            LoginLimit(
                client=address,
                window_start=FixedClock(2026, 1, 1, tzinfo=UTC),
                attempts=address_attempts - 4,
            )
        )
    with ThreadPoolExecutor(max_workers=29) as pool:
        try:
            working = [
                pool.submit(sign_in, client, f"{n}-{email}", "wrong") for n in range(4)
            ]
            until = time.monotonic() + 10
            while attempts() < address_attempts and time.monotonic() < until:
                time.sleep(0.05)
            flood = [pool.submit(attempt, number) for number in range(4, 28)]
            done = wait(flood, timeout=10).done
            assert len(done) == 24 and not checked.is_set()
            for answer in (future.result() for future in done):
                assert answer.status_code == 429
                assert answer.headers["retry-after"] == "60"
            other = pool.submit(
                client.post,
                "/api/auth/login",
                json={"email": email, "password": "test-password"},
                headers={"Origin": origin, "x-test-address": f"{address}-other"},
            )
        finally:
            checked.set()
        assert other.result().status_code == 200
        assert [future.result().status_code for future in working] == [401] * 4


def test_a_request_without_a_database_turn_gets_an_answer_and_leaks_no_turn(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    email, _ = account
    monkeypatch.setattr("tori.db.max_turns", 1)
    monkeypatch.setattr("tori.db.longest_turn_wait", 0.2, raising=False)
    checking, checked = Event(), Event()

    def held(self: Argon2Hasher, password: str | bytes, hash: str | bytes) -> bool:
        checking.set()
        checked.wait(5)
        return False

    monkeypatch.setattr(Argon2Hasher, "verify", held)
    # A client of its own: the limits belong to its event loop.
    with (
        TestClient(app, base_url=origin, client=(email, 5000)) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        client.cookies.set(session_cookie, "nobody")
        holder = pool.submit(sign_in, client, email, "wrong")
        try:
            assert checking.wait(5)
            for _ in range(3):
                answer = client.get("/api/me")
                assert answer.status_code == 503
                assert answer.json() == {"detail": {"code": "busy"}}
                assert answer.headers["retry-after"] == "5"
        finally:
            checked.set()
        assert holder.result().status_code == 401
        assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("path", ["/api/logout", "/api/auth/login"])
def test_signing_in_or_out_takes_the_session_before_the_guest(
    account: tuple[str, TestClient], path: str
) -> None:
    """A cart request takes them in this order; the other way round can deadlock."""
    email, client = account
    engine = database_engine()
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as browser:
        started = browser.post(
            "/api/bookings/assessment-session", headers={"Origin": origin}
        )
        assert started.status_code == 204
        client.cookies.set(guest_cookie, browser.cookies[guest_cookie])
    assert sign_in(client, email, "test-password").status_code == 200
    session = LoginSession.token_hash == token_hash(client.cookies[session_cookie])
    guest = GuestSession.token_hash == token_hash(client.cookies[guest_cookie])
    # The holder closes first: a failed assert must free its lock before the pool joins.
    with ThreadPoolExecutor(1) as pool, Session(engine) as cart:
        cart.execute(
            update(LoginSession).where(session).values(last_used_at=func.now())
        )
        pid = cart.scalar(select(func.pg_backend_pid()))
        answer = pool.submit(
            client.post,
            path,
            json={"email": email, "password": "test-password"},
            headers={"Origin": origin},
        )
        waiting, deadline = False, time.monotonic() + 30
        while not waiting and time.monotonic() < deadline:
            time.sleep(0.05)
            with engine.connect() as probe:
                waiting = probe.scalar(
                    text(
                        "select exists (select from pg_stat_activity"
                        " where :pid = any(pg_blocking_pids(pid)))"
                    ),
                    {"pid": pid},
                )
        assert waiting
        # It waits for the session and holds no lock on the guest yet.
        assert cart.scalar(
            select(GuestSession.id).where(guest).with_for_update(nowait=True)
        )
        cart.commit()
        assert answer.result(timeout=30).is_success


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


@pytest.mark.parametrize("stop", ["\u3002", "\uff0e", "\uff61"])
def test_an_ideographic_stop_signs_in_to_the_same_account(
    account: tuple[str, TestClient], stop: str
) -> None:
    email, client = account
    answer = sign_in(client, email.replace(".", stop), "test-password")
    assert answer.status_code == 200
    assert answer.json()["email"] == email


def test_guessing_one_account_is_blocked_without_blocking_its_neighbours(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, client = account
    stopped = email.replace(".", "\u3002")
    for spelling in [email, f" {email.upper()} ", stopped] * 4:
        assert sign_in(client, spelling, "wrong").status_code == 401
    for _ in range(address_attempts):
        response = sign_in(client, email, "test-password")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"
    assert sign_in(client, f"other-{email}", "wrong").status_code == 401


def test_guesses_from_many_addresses_lock_the_account_for_half_an_hour(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, _ = account
    unique = email.partition("@")[0]
    missing = f"missing-{email}"
    # Ten per address stays under the per-address limit of each one.
    for host in range(account_failures // 10):
        with TestClient(app, base_url=origin, client=(f"{unique}-{host}", 5000)) as ip:
            for _ in range(10):
                assert sign_in(ip, email, "wrong").status_code == 401
                assert sign_in(ip, missing, "wrong").status_code == 401
    with TestClient(app, base_url=origin, client=(f"{unique}-new", 5000)) as fresh:
        for address, password in ((email, "test-password"), (missing, "wrong")):
            capped = sign_in(fresh, address, password)
            assert capped.status_code == 429
            assert capped.json() == {"detail": "Too many sign-in attempts"}
            assert capped.headers["retry-after"] == "1800"
            assert fresh.get("/api/me").status_code == 401

        class HalfHourLater(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> Self:
                return cls(2026, 1, 1, tzinfo=tz) + timedelta(minutes=30)

        monkeypatch.setattr("tori.auth.datetime", HalfHourLater)
        assert sign_in(fresh, email, "test-password").status_code == 200
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit).where(LoginLimit.client.like("login-fail:%")))


def test_guesses_waiting_on_the_account_cannot_pass_its_cap(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, _ = account
    unique = email.partition("@")[0]
    failures = f"login-fail:{token_hash(email).hex()}"
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(
            LoginLimit(
                client=failures,
                window_start=datetime(2026, 1, 1, tzinfo=UTC),
                attempts=account_failures - 1,
            )
        )

    def guess(host: int) -> int:
        with TestClient(app, base_url=origin, client=(f"{unique}-{host}", 5000)) as ip:
            return sign_in(ip, email, "wrong").status_code

    guesses = 3
    try:
        # The holder closes first: a failed assert must free its lock before the pool joins.
        with ThreadPoolExecutor(guesses) as pool, Session(engine) as holder:
            holder.execute(select(User).where(User.email == email).with_for_update())
            answers = [pool.submit(guess, host) for host in range(guesses)]
            waiting, deadline = 0, time.monotonic() + 30
            while waiting < guesses and time.monotonic() < deadline:
                time.sleep(0.05)
                with engine.connect() as probe:
                    waiting = probe.scalar(
                        text(
                            "select count(*) from pg_stat_activity where datname ="
                            " current_database() and wait_event_type = 'Lock'"
                        )
                    )
            assert waiting == guesses
            holder.rollback()
            assert sorted(answer.result() for answer in answers) == [401, 429, 429]
        with Session(engine) as db:
            counted = db.scalar(
                select(LoginLimit.attempts).where(LoginLimit.client == failures)
            )
            assert counted == account_failures
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client == failures))


def test_parallel_guesses_at_a_missing_account_stop_at_its_cap(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, _ = account
    unique = email.partition("@")[0]
    missing = f"missing-{email}"
    failures = f"login-fail:{token_hash(missing).hex()}"
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(
            LoginLimit(
                client=failures,
                window_start=datetime(2026, 1, 1, tzinfo=UTC),
                attempts=account_failures - 1,
            )
        )

    def guess(host: int) -> int:
        with TestClient(app, base_url=origin, client=(f"{unique}-{host}", 5000)) as ip:
            return sign_in(ip, missing, "wrong").status_code

    guesses = 3
    try:
        # The holder closes first: a failed assert must free its lock before the pool joins.
        with ThreadPoolExecutor(guesses) as pool, Session(engine) as holder:
            # No account row to wait on: the guesses must queue on this lock.
            holder.execute(
                text("select pg_advisory_xact_lock(15025, hashtext(:key))"),
                {"key": failures},
            )
            answers = [pool.submit(guess, host) for host in range(guesses)]
            waiting, deadline = 0, time.monotonic() + 10
            while waiting < guesses and time.monotonic() < deadline:
                time.sleep(0.05)
                with engine.connect() as probe:
                    waiting = probe.scalar(
                        text(
                            "select count(*) from pg_stat_activity where datname ="
                            " current_database() and wait_event_type = 'Lock'"
                        )
                    )
            holder.rollback()
            assert waiting == guesses
            assert sorted(answer.result() for answer in answers) == [401, 429, 429]
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client == failures))


def test_social_mails_share_the_inbox_cap(
    account: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    email, client = account

    class FakeProvider:
        state = ""

        def authorization_url(self, state: str, verifier: str) -> str:
            self.state = state
            return f"https://provider.example.test/?state={state}"

        def exchange(self, code: str, verifier: str) -> VerifiedIdentity:
            address = email if code == "existing" else f"new-{email}"
            return VerifiedIdentity(f"subject-{code}", address, False)

    adapter = FakeProvider()
    app.dependency_overrides[login_provider] = lambda: adapter
    for code in ("existing", "new"):
        for _ in range(mails_per_recipient + 1):
            client.get("/api/auth/facebook/start", follow_redirects=False)
            answer = client.get(
                "/api/auth/facebook/callback",
                params={"state": adapter.state, "code": code},
                follow_redirects=False,
            )
            assert answer.headers["location"] == "/account/social-check"
    with Session(database_engine()) as db:
        sent = db.scalars(
            select(MailProof.purpose).where(
                MailProof.email.in_([email, f"new-{email}"])
            )
        ).all()
    assert (
        sorted(sent)
        == ["social_existing"] * mails_per_recipient
        + ["social_signup"] * mails_per_recipient
    )


def test_database_errors_do_not_show_bound_parameters(
    account: tuple[str, TestClient],
) -> None:
    email, _ = account
    with Session(database_engine()) as db, pytest.raises(IntegrityError) as error:
        db.add(User(email=email.upper(), password_hash="secret-password-hash"))
        db.commit()
    assert email.upper() not in str(error.value)
    assert "secret-password-hash" not in str(error.value)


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
            "name": None,
            "phone": None,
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
    # From the checkout, the visitor goes back to it.
    client.get(f"{path}/start", params={"next": "checkout"}, follow_redirects=False)
    back = client.get(
        f"{path}/callback",
        params={"state": adapter.state, "code": "new"},
        follow_redirects=False,
    )
    assert back.headers["location"] == (
        "/checkout" if provider == "google" else "/account/social-check"
    )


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


def test_a_provider_identity_opens_only_its_own_account(
    account: tuple[str, TestClient],
) -> None:
    one, two = f"{account[0]}-1", f"{account[0]}-2"
    with Session(database_engine()) as db:
        owners = {}
        for key in (("google", one), ("google", two), ("facebook", one)):
            user = User(email=f"{uuid4().hex}@example.test")
            db.add(user)
            db.flush()
            db.add(Identity(provider=key[0], subject=key[1], user_id=user.id))
            owners[key] = user
        db.flush()
        assert all(oauth_user(db, *key) is user for key, user in owners.items())
        assert oauth_user(db, "facebook", two) is None


def test_an_expired_session_opens_nothing(account: tuple[str, TestClient]) -> None:
    email, client = account
    assert sign_in(client, email, "test-password").status_code == 200
    paths = ("/api/me", "/api/me/orders")
    assert [client.get(path).status_code for path in paths] == [200, 200]
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
        mine = select(LoginSession).where(LoginSession.user_id == user_id)
        db.scalars(mine).one().expires_at = datetime.now(UTC)
    assert [client.get(path).status_code for path in paths] == [401, 401]
