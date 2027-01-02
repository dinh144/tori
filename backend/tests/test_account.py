import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Event
from typing import Self
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from tori.account_mail import (
    FakeMailtrap,
    deliver_mail,
    mails_per_recipient,
    recipient_allowed,
)
from tori.auth import (
    account_failures,
    failure_key,
    half_hour,
    passwords,
    session_cookie,
    token_hash,
)
from tori.db import database_engine
from tori.main import app
from tori.models import LoginLimit, MailProof, MailProofToken, OutboxJob, User
from tori.rates import database_time

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)


class FixedClock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls(2026, 1, 1, 0, 10, tzinfo=tz)


def test_one_inbox_gets_a_few_mails_however_many_addresses_ask(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # One half-hour window for the whole test, whenever it runs.
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    newcomer, member, missing = (f"{uuid4().hex}@example.test" for _ in range(3))
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=member, password_hash=passwords.hash("test-password")))
    for path, email in (("signup", newcomer), ("forgot", member), ("forgot", missing)):
        for address in range(mails_per_recipient + 3):
            with TestClient(
                app, base_url=origin, client=(f"{email}-{address}", 5000)
            ) as client:
                answer = client.post(
                    f"/api/auth/email/{path}",
                    json={"email": f" {email.upper()} "},
                    headers={"Origin": origin},
                )
                assert answer.status_code == 202
                if path == "forgot":
                    assert answer.content == b""
                    assert answer.headers["cache-control"] == "no-store"
        with Session(database_engine()) as db:
            sent = db.scalars(select(MailProof.id).where(MailProof.email == email))
            assert len(sent.all()) == (0 if email == missing else mails_per_recipient)
            if email == missing:
                limit = db.get(LoginLimit, f"reset:{token_hash(missing).hex()}")
                assert limit is not None and limit.attempts == mails_per_recipient + 3
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    assert (
        sum(message.recipient == member for message in mail.messages)
        == mails_per_recipient
    )
    assert all(message.recipient != missing for message in mail.messages)
    with Session(database_engine()) as db:
        assert db.scalar(select(MailProof.id).where(MailProof.email == missing)) is None


@pytest.mark.parametrize("path", ["signup", "forgot"])
def test_an_address_with_an_account_costs_the_same_work(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    engine = database_engine()
    member, stranger = (f"{uuid4().hex}@example.test" for _ in range(2))
    with Session(engine) as db, db.begin():
        db.add(User(email=member, password_hash=passwords.hash("test-password")))
    statements: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_: object) -> None:
        # Keeping or discarding the proof is the one difference left.
        if "SAVEPOINT" not in statement:
            statements.append(statement)

    def ask(email: str) -> tuple[int, bytes, list[str]]:
        statements.clear()
        with TestClient(app, base_url=origin, client=(email, 5000)) as client:
            answer = client.post(
                f"/api/auth/email/{path}",
                json={"email": email},
                headers={"Origin": origin},
            )
        return answer.status_code, answer.content, statements.copy()

    event.listen(engine, "before_cursor_execute", record)
    try:
        assert ask(member) == ask(stranger)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    mailed = {"signup": stranger, "forgot": member}[path]
    with Session(engine) as db:
        proofs = db.scalars(
            select(MailProof.email).where(MailProof.email.in_((member, stranger)))
        )
        assert proofs.all() == [mailed]


def test_forgot_can_queue_while_login_verifies_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("correct-password")))
    entered, release = Event(), Event()
    verify = passwords.verify_and_update

    def wait_for_reset(password: str, hash: str) -> tuple[bool, str | None]:
        entered.set()
        assert release.wait(10)
        return verify(password, hash)

    def post(path: str, body: dict[str, str]) -> int:
        with TestClient(app, base_url=origin) as client:
            return client.post(path, json=body, headers={"Origin": origin}).status_code

    monkeypatch.setattr(passwords, "verify_and_update", wait_for_reset)
    with ThreadPoolExecutor(2) as pool:
        login = pool.submit(
            post, "/api/auth/login", {"email": email, "password": "wrong-password"}
        )
        try:
            assert entered.wait(5)
            forgot = pool.submit(post, "/api/auth/email/forgot", {"email": email})
            assert forgot.result(timeout=5) == 202
        finally:
            release.set()
        assert login.result() == 401


def test_other_mails_to_an_inbox_leave_its_reset_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    member = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=member, password_hash=passwords.hash("test-password")))
        for _ in range(mails_per_recipient):
            assert recipient_allowed(db, member)
        assert not recipient_allowed(db, member)
    with TestClient(app, base_url=origin, client=(member, 5000)) as client:
        answer = client.post(
            "/api/auth/email/forgot", json={"email": member}, headers={"Origin": origin}
        )
    assert answer.status_code == 202
    with Session(database_engine()) as db:
        sent = db.scalars(select(MailProof.purpose).where(MailProof.email == member))
        assert sent.all() == ["reset"]


def test_plus_tags_share_one_inbox_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    local = uuid4().hex
    with Session(database_engine()) as db:
        allowed = [
            recipient_allowed(db, f"{local}+{tag}@example.test")
            for tag in range(mails_per_recipient + 1)
        ]
    assert allowed == [True] * mails_per_recipient + [False]


def test_domain_spellings_share_one_inbox_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    local = uuid4().hex
    spellings = ["bücher.test", "xn--bcher-kva.test", "ｂücher.test", "bücher.test"]
    with Session(database_engine()) as db:
        allowed = [recipient_allowed(db, f"{local}@{domain}") for domain in spellings]
    assert allowed == [True] * mails_per_recipient + [False]


def test_gmail_spellings_share_one_inbox_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    local = uuid4().hex
    dotted = f"{local[:4]}.{local[4:]}"
    spellings = [
        f"{dotted}@gmail.com",
        f"{local}@googlemail.com",
        f"{local[:2]}.{local[2:]}+shop@GMail.com",
        f"{local}@gmail.com",
    ]
    with Session(database_engine()) as db:
        allowed = [recipient_allowed(db, email) for email in spellings]
        # Elsewhere a dot may name another inbox.
        other = recipient_allowed(db, f"{dotted}@example.test")
    assert allowed == [True] * mails_per_recipient + [False]
    assert other


def test_reset_lifts_the_lock_that_guesses_put_on_password_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.auth.datetime", FixedClock)
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    member = f"{uuid4().hex}@example.test"
    failures = f"login-fail:{token_hash(member).hex()}"
    headers = {"Origin": origin}
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=member, password_hash=passwords.hash("test-password")))
        db.add(
            LoginLimit(
                client=failures, window_start=half_hour(), attempts=account_failures
            )
        )
    try:
        with TestClient(app, base_url=origin, client=(member, 5000)) as client:
            login = {"email": member, "password": "a brand new password"}
            locked = client.post("/api/auth/login", json=login, headers=headers)
            assert locked.status_code == 429
            forgot = client.post(
                "/api/auth/email/forgot", json={"email": member}, headers=headers
            )
            assert forgot.status_code == 202
            mail = FakeMailtrap()
            while deliver_mail(database_engine(), mail):
                pass
            (message,) = [m for m in mail.messages if m.recipient == member]
            token = parse_qs(urlsplit(message.link).fragment)["token"][0]
            reset = {"token": token, "password": login["password"]}
            assert (
                client.post(
                    "/api/auth/email/reset", json=reset, headers=headers
                ).status_code
                == 204
            )
            assert (
                client.post("/api/auth/login", json=login, headers=headers).status_code
                == 200
            )
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client == failures))


def test_signup_requires_mailbox_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    email = f"{uuid4().hex}@example.test"
    headers = {"Origin": origin}
    password = "first password only known to the mailbox owner"
    with TestClient(app, base_url=origin, client=(email, 5000)) as client:
        assert (
            client.post("/api/auth/email/signup", json={"email": email}).status_code
            == 403
        )
        requested = client.post(
            "/api/auth/email/signup", json={"email": email}, headers={"Origin": origin}
        )
        assert requested.status_code == 202
        assert requested.json() == {"accepted": True}
        assert requested.headers["Cache-Control"] == "no-store"
        assert client.get("/api/me").status_code == 401
        assert (
            client.post(
                "/api/auth/login",
                json={"email": email, "password": password},
                headers=headers,
            ).status_code
            == 401
        )

        mail = FakeMailtrap()
        while deliver_mail(database_engine(), mail):
            pass
        (message,) = [
            message for message in mail.messages if message.recipient == email
        ]
        link = urlsplit(message.link)
        assert link.path == "/account/verify" and not link.query
        token = parse_qs(link.fragment)["token"][0]
        with Session(database_engine()) as db:
            proof = db.get(MailProofToken, token_hash(token))
            assert proof is not None
            job = db.get(OutboxJob, f"send_mail_proof:{proof.proof_id}")
            assert job is not None and job.payload == {"proof_id": str(proof.proof_id)}

        assert (
            client.get("/api/auth/email/verify", params={"token": token}).status_code
            == 405
        )
        data = {"token": token, "password": password}
        assert (
            client.post("/api/auth/email/reset", json=data, headers=headers).status_code
            == 400
        )
        assert (
            client.post(
                "/api/auth/email/verify", json=data, headers=headers
            ).status_code
            == 204
        )
        assert (
            client.post(
                "/api/auth/email/verify", json=data, headers=headers
            ).status_code
            == 400
        )
        login = {"email": email, "password": password}
        assert (
            client.post("/api/auth/login", json=login, headers=headers).status_code
            == 200
        )
        assert client.get("/api/me").json() == {
            "email": email,
            "role": "customer",
            "name": None,
            "phone": None,
        }

        old_cookie = client.cookies.get(session_cookie)
        assert (
            client.post(
                "/api/auth/email/forgot", json={"email": email}, headers=headers
            ).status_code
            == 202
        )
        mail.messages.clear()
        while deliver_mail(database_engine(), mail):
            pass
        (reset_message,) = [
            message for message in mail.messages if message.recipient == email
        ]
        assert reset_message.purpose == "reset"
        reset_token = parse_qs(urlsplit(reset_message.link).fragment)["token"][0]
        new_password = "a brand new password"
        reset_body = {"token": reset_token, "password": new_password}
        invalid = client.post(
            "/api/auth/email/reset",
            json={**reset_body, "password": "not echoed"},
            headers=headers,
        )
        assert (
            invalid.status_code == 422
            and reset_token not in invalid.text
            and "not echoed" not in invalid.text
        )
        assert (
            client.post(
                "/api/auth/email/reset", json=reset_body, headers=headers
            ).status_code
            == 204
        )
        # Signed in by the reset itself, before more guesses could lock them out.
        assert client.get("/api/me").json() == {
            "email": email,
            "role": "customer",
            "name": None,
            "phone": None,
        }
        assert (
            client.get(
                "/api/me", headers={"Cookie": f"{session_cookie}={old_cookie}"}
            ).status_code
            == 401
        )
        assert (
            client.post("/api/auth/login", json=login, headers=headers).status_code
            == 401
        )
        assert (
            client.post(
                "/api/auth/login",
                json={**login, "password": new_password},
                headers=headers,
            ).status_code
            == 200
        )


def test_expired_mail_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    email = f"{uuid4().hex}@example.test"
    with TestClient(app, base_url=origin, client=(email, 5000)) as client:
        assert (
            client.post(
                "/api/auth/email/signup",
                json={"email": email},
                headers={"Origin": origin},
            ).status_code
            == 202
        )
    with Session(database_engine()) as db, db.begin():
        proof = db.scalar(select(MailProof).where(MailProof.email == email))
        assert proof is not None
        proof.expires_at = database_time(db) - timedelta(seconds=1)
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    assert not any(message.recipient == email for message in mail.messages)


@pytest.mark.parametrize("domain", ["x\u2024y.com", "example.com.\u034f"])
def test_signup_refuses_a_domain_that_hides_a_full_stop(
    monkeypatch: pytest.MonkeyPatch, domain: str
) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as client:
        answer = client.post(
            "/api/auth/email/signup",
            json={"email": f"{uuid4().hex}@{domain}"},
            headers={"Origin": origin},
        )
    assert answer.status_code == 422


def dot_stored_addresses(db: Session) -> None:
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_email_stops"
    )
    assert revision is not None
    db.flush()
    with Operations.context(MigrationContext.configure(db.connection())):
        revision.module.upgrade()
    db.expire_all()


def test_stored_ideographic_stops_become_dots_without_merging_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    mark = uuid4().hex
    joined = datetime(2026, 1, 1, tzinfo=UTC)
    # In order of age: what is stored, and what it becomes.
    rows = [
        ("match@a.b\u3002test", "match@a.b.test"),
        ("three@a\uff0eb.c\uff61test", "three@a.b.c.test"),
        ("local\u3002part@a.test", "local\u3002part@a.test"),
        ("b\u00fccher@b\u00fccher.test", "b\u00fccher@b\u00fccher.test"),
        ("taken@a.b\u3002test", "taken@a.b\u3002test"),
        ("TAKEN@a.b.test", "TAKEN@a.b.test"),
        ("twice@a.b\u3002test", "twice@a.b.test"),
        ("twice@a\u3002b.test", "twice@a\u3002b.test"),
    ]
    with Session(database_engine()) as db:
        users = [
            User(email=mark + old, created_at=joined + timedelta(days=day))
            for day, (old, _) in enumerate(rows)
        ]
        db.add_all(users)
        db.flush()
        proofs = [
            MailProof(
                purpose="reset", email=user.email, user_id=user.id, expires_at=joined
            )
            for user in users
        ]
        # Not an account yet: a sign-up, and a guest's order.
        proofs.append(
            MailProof(
                purpose="verify", email=f"{mark}new@a.b\uff0etest", expires_at=joined
            )
        )
        db.add_all(proofs)
        dot_stored_addresses(db)
        wanted = [mark + new for _, new in rows]
        assert [user.email for user in users] == wanted
        # A link keeps the spelling of its account, or its reset would be refused.
        assert [proof.email for proof in proofs] == [*wanted, f"{mark}new@a.b.test"]


@pytest.mark.parametrize("queued", ["before the migration", "during the deploy"])
def test_links_and_accounts_from_before_the_dots_still_sign_in(
    monkeypatch: pytest.MonkeyPatch, queued: str
) -> None:
    origin = "https://tori.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    mark = uuid4().hex
    old = {
        name: f"{mark}-{name}@mail.example\u3002test" for name in ("reset", "verify")
    }
    tokens = {name: secrets.token_urlsafe(32) for name in old}
    with Session(database_engine()) as db, db.begin():
        member = User(email=old["reset"], password_hash=passwords.hash("old-password"))
        db.add(member)
        db.flush()
        if queued == "during the deploy":
            # The older release still writes its spelling once the accounts have dots.
            dot_stored_addresses(db)
        # A reset ends the lock on the spelling the sign-in looks up.
        db.add(
            LoginLimit(
                client=failure_key(old["reset"].replace("\u3002", ".")),
                window_start=half_hour(),
                attempts=account_failures,
            )
        )
        for name, email in old.items():
            proof = MailProof(
                purpose=name,
                email=email,
                user_id=member.id if name == "reset" else None,
                expires_at=database_time(db) + timedelta(minutes=30),
            )
            db.add(proof)
            db.flush()
            db.add(
                MailProofToken(token_hash=token_hash(tokens[name]), proof_id=proof.id)
            )
        if queued == "before the migration":
            dot_stored_addresses(db)
    for name, email in old.items():
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as client:
            for path, data in (
                (f"email/{name}", {"token": tokens[name]}),
                ("login", {"email": email}),
            ):
                answer = client.post(
                    f"/api/auth/{path}",
                    json={**data, "password": "a new password"},
                    headers={"Origin": origin},
                )
                assert answer.is_success, answer.text
            assert client.get("/api/me").json()["email"] == email.replace("\u3002", ".")
