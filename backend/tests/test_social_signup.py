import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Barrier
from typing import Self
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from tori.account_mail import FakeMailtrap, MailMessage, deliver_mail, mail_kind
from tori.auth import (
    address_attempts,
    login_provider,
    passwords,
    session_cookie,
    social_signup_cookie,
)
from tori.db import database_engine
from tori.login_providers import VerifiedIdentity
from tori.main import app
from tori.models import Identity, MailProof, OutboxJob, User

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"
confirmation = "/api/auth/social/confirm"
neutral_page = "/account/social-check"


@dataclass
class FakeProvider:
    identity: VerifiedIdentity

    def authorization_url(self, state: str, verifier: str) -> str:
        return f"https://provider.example.test/?state={state}"

    def exchange(self, code: str, verifier: str) -> VerifiedIdentity:
        assert code == "code" and verifier
        return self.identity


@dataclass
class Flow:
    engine: Engine
    browser: TestClient
    adapter: FakeProvider
    key: str

    @property
    def email(self) -> str:
        return f"{self.key}@example.test"

    def callback(
        self,
        provider: str,
        browser: TestClient | None = None,
        *,
        checkout: bool = False,
    ) -> str:
        client = browser or self.browser
        path = f"/api/auth/{provider}"
        start = client.get(
            f"{path}/start",
            params={"next": "checkout"} if checkout else None,
            follow_redirects=False,
        )
        state = parse_qs(urlsplit(start.headers["Location"]).query)["state"][0]
        response = client.get(
            f"{path}/callback",
            params={"state": state, "code": "code"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        location = response.headers["Location"]
        assert isinstance(location, str)
        return location

    def delivered(self, email: str | None = None) -> MailMessage:
        with Session(self.engine) as db, db.begin():
            proof_id = db.scalar(
                select(MailProof.id).where(MailProof.email == (email or self.email))
            )
            assert proof_id is not None
            db.execute(
                update(OutboxJob)
                .where(OutboxJob.operation_key == f"{mail_kind}:{proof_id}")
                .values(next_run_at=func.clock_timestamp() - timedelta(days=1))
            )
        mail = FakeMailtrap()
        assert deliver_mail(self.engine, mail)
        [message] = mail.messages
        assert message.recipient == (email or self.email)
        return message

    def assert_unregistered(self, provider: str) -> None:
        with Session(self.engine) as db:
            assert db.get(Identity, (provider, self.key)) is None
            assert db.scalar(select(User.id).where(User.email == self.email)) is None


@pytest.fixture
def flow(monkeypatch: pytest.MonkeyPatch) -> Iterator[Flow]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    engine = database_engine()
    key = uuid4().hex
    adapter = FakeProvider(VerifiedIdentity(key, f"{key}@example.test", False))
    app.dependency_overrides[login_provider] = lambda: adapter
    try:
        with TestClient(app, base_url=origin, client=(key, 5000)) as client:
            yield Flow(engine, client, adapter, key)
    finally:
        app.dependency_overrides.pop(login_provider)
        with Session(engine) as db, db.begin():
            emails = [
                f"{prefix}{key}@example.test" for prefix in ("", "changed-", "old-")
            ] + [f"{key}@example\u3002test"]
            proof_ids = db.scalars(
                select(MailProof.id).where(MailProof.email.in_(emails))
            )
            db.execute(
                delete(OutboxJob).where(
                    OutboxJob.operation_key.in_(
                        [f"{mail_kind}:{proof_id}" for proof_id in proof_ids]
                    )
                )
            )
            db.execute(delete(MailProof).where(MailProof.email.in_(emails)))
            db.execute(delete(User).where(User.email.in_(emails)))


def token_from(message: MailMessage) -> str:
    assert message.purpose == "social_signup"
    assert urlsplit(message.link).path == "/account/social-confirm"
    return parse_qs(urlsplit(message.link).fragment)["token"][0]


def confirm(client: TestClient, token: str) -> tuple[int, bool]:
    response = client.post(
        confirmation, json={"token": token}, headers={"Origin": origin}
    )
    return response.status_code, response.json().get("signed_in", False)


def answer(client: TestClient, token: str) -> tuple[int, object, str | None]:
    response = client.post(
        confirmation, json={"token": token}, headers={"Origin": origin}
    )
    return response.status_code, response.json(), response.headers.get("Set-Cookie")


invalid_link = (400, {"detail": {"code": "invalid_mail_proof"}}, None)
other_browser = (409, {"detail": {"code": "other_browser"}}, None)


@pytest.mark.parametrize("provider", ["facebook", "google"])
@pytest.mark.parametrize("checkout", [False, True])
def test_unproved_email_requires_explicit_single_use_confirmation(
    flow: Flow, provider: str, checkout: bool
) -> None:
    assert flow.callback(provider, checkout=checkout) == neutral_page
    flow.assert_unregistered(provider)
    message = flow.delivered()
    assert urlsplit(message.link).query == ("next=checkout" if checkout else "")
    token = token_from(message)
    assert flow.browser.get(confirmation, params={"token": token}).status_code == 405
    assert flow.browser.get("/account/social-confirm").status_code == 404
    assert flow.browser.post(confirmation, json={"token": token}).status_code == 403
    flow.assert_unregistered(provider)
    assert flow.browser.get("/api/me").status_code == 401
    assert confirm(flow.browser, token) == (200, True)
    assert flow.browser.get("/api/me").json()["email"] == flow.email
    assert confirm(flow.browser, token) == (400, False)
    with Session(flow.engine) as db:
        identity = db.get(Identity, (provider, flow.key))
        assert identity is not None
        user = db.get(User, identity.user_id)
        assert user is not None and user.email_verified_at is not None


@pytest.mark.parametrize("claimed", [False, True])
def test_a_proof_in_the_older_spelling_counts_as_the_same_address(
    flow: Flow, claimed: bool
) -> None:
    assert flow.callback("facebook") == neutral_page
    old = f"{flow.key}@example\u3002test"
    with Session(flow.engine) as db, db.begin():
        db.execute(
            update(MailProof).where(MailProof.email == flow.email).values(email=old)
        )
        if claimed:
            db.add(User(email=flow.email))
    message = flow.delivered(old)
    if claimed:
        assert message.purpose == "social_existing"
        return
    assert confirm(flow.browser, token_from(message)) == (200, True)
    # The spelling every other sign-in and look-up uses.
    assert flow.browser.get("/api/me").json()["email"] == flow.email


def test_expired_proof_never_creates_account(flow: Flow) -> None:
    assert flow.callback("facebook") == neutral_page
    token = token_from(flow.delivered())
    with Session(flow.engine) as db, db.begin():
        db.execute(
            update(MailProof)
            .where(MailProof.email == flow.email)
            .values(expires_at=func.clock_timestamp() - timedelta(seconds=1))
        )
    assert confirm(flow.browser, token) == (400, False)
    flow.assert_unregistered("facebook")


def test_confirmation_rate_limit_does_not_consume_proof(
    flow: Flow, monkeypatch: pytest.MonkeyPatch
) -> None:
    timestamp = datetime.now(UTC).timestamp()

    class FrozenTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Self:
            return cls.fromtimestamp(timestamp, tz)

    monkeypatch.setattr("tori.auth.datetime", FrozenTime)
    assert flow.callback("facebook") == neutral_page
    token = token_from(flow.delivered())
    with TestClient(
        app, base_url=origin, client=(f"{flow.key}-limited", 5000)
    ) as limited:
        for _ in range(address_attempts):
            assert confirm(limited, "a" * 43) == (400, False)
        assert confirm(limited, token) == (429, False)
    flow.assert_unregistered("facebook")
    assert confirm(flow.browser, token) == (200, True)


def test_pending_subject_comes_only_from_the_provider(flow: Flow) -> None:
    assert flow.callback("google") == neutral_page
    token = token_from(flow.delivered())
    edited = flow.browser.post(
        confirmation,
        json={"token": token, "subject": "changed"},
        headers={"Origin": origin},
    )
    assert edited.status_code == 422
    other_token = ("a" if token[0] != "a" else "b") + token[1:]
    assert confirm(flow.browser, other_token) == (400, False)
    flow.assert_unregistered("google")
    assert confirm(flow.browser, token) == (200, True)
    with Session(flow.engine) as db:
        assert db.get(Identity, ("google", flow.key)) is not None
        assert db.get(Identity, ("google", "changed")) is None


def test_two_tabs_can_only_consume_the_same_proof_once(flow: Flow) -> None:
    assert flow.callback("facebook") == neutral_page
    token = token_from(flow.delivered())
    ready = Barrier(2, timeout=5)

    def open_tab(index: int) -> tuple[int, bool]:
        with TestClient(
            app, base_url=origin, client=(f"{flow.key}-{index}", 5000)
        ) as tab:
            tab.cookies.update(flow.browser.cookies)
            ready.wait()
            return confirm(tab, token)

    with ThreadPoolExecutor(max_workers=2) as threads:
        assert sorted(threads.map(open_tab, [1, 2])) == [(200, True), (400, False)]


@pytest.mark.parametrize("provider, verified", [("facebook", False), ("google", True)])
def test_existing_email_has_neutral_page_and_usual_signin_notice(
    flow: Flow, provider: str, verified: bool
) -> None:
    with Session(flow.engine) as db, db.begin():
        db.add(User(email=flow.email.upper()))
    flow.adapter.identity = VerifiedIdentity(flow.key, flow.email, verified)
    try:
        assert flow.callback(provider) == neutral_page
        assert flow.browser.get("/api/me").status_code == 401
        notice = flow.delivered()
        assert notice.purpose == "social_existing"
        assert notice.link == f"{origin}/account/login"
        with Session(flow.engine) as db:
            assert db.get(Identity, (provider, flow.key)) is None
    finally:
        with Session(flow.engine) as db, db.begin():
            db.execute(delete(User).where(User.email == flow.email.upper()))


def test_email_claimed_after_delivery_does_not_link_or_sign_in(flow: Flow) -> None:
    assert flow.callback("facebook") == neutral_page
    token = token_from(flow.delivered())
    with Session(flow.engine) as db, db.begin():
        db.add(User(email=flow.email))
    # Nothing tells the claimed address apart from an old link or a free address.
    assert answer(flow.browser, token) == invalid_link
    assert answer(flow.browser, "a" * 43) == invalid_link
    with TestClient(app, base_url=origin, client=(f"{flow.key}-other", 5000)) as other:
        assert answer(other, token) == other_browser
    assert flow.browser.get("/api/me").status_code == 401
    with Session(flow.engine) as db:
        assert db.get(Identity, ("facebook", flow.key)) is None


@pytest.mark.parametrize("started_own_signup", [False, True])
def test_only_the_browser_that_started_can_create_the_account(
    flow: Flow, started_own_signup: bool
) -> None:
    assert flow.callback("facebook") == neutral_page
    token = token_from(flow.delivered())
    with TestClient(app, base_url=origin, client=(f"{flow.key}-other", 5000)) as other:
        if started_own_signup:
            other.cookies[social_signup_cookie] = "b" * 43
        for _ in range(2):
            assert answer(other, token) == other_browser
        assert other.get("/api/me").status_code == 401
    flow.assert_unregistered("facebook")
    with Session(flow.engine) as db:
        [used_at] = db.scalars(
            select(MailProof.used_at).where(MailProof.email == flow.email)
        )
        assert used_at is None
    # The proof is still good where the sign-up started.
    assert confirm(flow.browser, token) == (200, True)
    assert flow.browser.get("/api/me").json()["email"] == flow.email


@pytest.mark.parametrize("planted", ["", "short", "b" * 43 + "="])
def test_tabs_that_finish_together_share_one_browser(flow: Flow, planted: str) -> None:
    if planted:
        flow.browser.cookies.set(
            social_signup_cookie, planted, domain="tori.test", path="/"
        )
    states = {}
    for provider in ("facebook", "google"):
        start = flow.browser.get(f"/api/auth/{provider}/start", follow_redirects=False)
        location = urlsplit(start.headers["Location"])
        states[provider] = parse_qs(location.query)["state"][0]
    marks = set()
    # Both callbacks leave with the cookies from before either answer.
    before = dict(flow.browser.cookies)
    for provider, state in states.items():
        with TestClient(
            app, base_url=origin, client=(f"{flow.key}-{provider}", 5000)
        ) as tab:
            tab.cookies.update(before)
            response = tab.get(
                f"/api/auth/{provider}/callback",
                params={"state": state, "code": "code"},
                follow_redirects=False,
            )
            assert response.headers["Location"] == neutral_page
            marks.add(response.cookies[social_signup_cookie])
    [mark] = marks
    assert mark != planted and len(mark) == 43


def test_changed_provider_email_revokes_stale_pending_proof_and_preserves_linked_account(
    flow: Flow,
) -> None:
    assert flow.callback("google") == neutral_page
    old_token = token_from(flow.delivered())
    changed = f"changed-{flow.email}"
    flow.adapter.identity = VerifiedIdentity(flow.key, changed, False)
    assert flow.callback("google") == neutral_page
    assert confirm(flow.browser, old_token) == (400, False)
    assert confirm(flow.browser, token_from(flow.delivered(changed))) == (200, True)
    assert flow.browser.get("/api/me").json()["email"] == changed
    flow.adapter.identity = VerifiedIdentity(flow.key, None, False)
    assert flow.callback("google") == "/"
    assert flow.browser.get("/api/me").json()["email"] == changed


def test_original_browser_confirmation_rotates_existing_session(flow: Flow) -> None:
    old_email = f"old-{flow.email}"
    with Session(flow.engine) as db, db.begin():
        db.add(User(email=old_email, password_hash=passwords.hash("test-password")))
    login = flow.browser.post(
        "/api/auth/login",
        json={"email": old_email, "password": "test-password"},
        headers={"Origin": origin},
    )
    assert login.status_code == 200
    old_session = flow.browser.cookies[session_cookie]
    assert flow.callback("facebook") == neutral_page
    assert flow.browser.cookies[session_cookie] == old_session
    assert confirm(flow.browser, token_from(flow.delivered())) == (200, True)
    assert flow.browser.cookies[session_cookie] != old_session
    assert flow.browser.get("/api/me").json()["email"] == flow.email
    with TestClient(app, base_url=origin) as previous:
        previous.cookies[session_cookie] = old_session
        assert previous.get("/api/me").status_code == 401
