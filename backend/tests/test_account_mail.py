import json
import os
import smtplib
import ssl
from collections import deque
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email import policy
from email.headerregistry import Address
from email.parser import BytesParser
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from time import sleep
from typing import Any, Literal
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from tori.account import Mailbox
from tori.account_mail import (
    Locale,
    MailAccessDenied,
    MailMessage,
    MailOutcomeUnknown,
    MailRejected,
    MailSkipped,
    MailThrottled,
    MailtrapSandbox,
    MailUnavailable,
    SmtpSender,
    account_mail_text,
    deliver_mail,
    deliver_push,
    is_demo_activity,
    main,
    max_mail_attempts,
    notices,
    parse_retry_after,
    paths,
    prepare_message,
    queue_proof,
    render_message,
    run_mail_worker,
    throttled_mail_lifetime,
)
from tori.booking_api import AssessmentRequest
from tori.db import engine_for
from tori.models import (
    Checkout,
    GuestSession,
    LoginLimit,
    MailProof,
    MailProofToken,
    Notice,
    Order,
    OrderClaim,
    OrderLine,
    OutboxJob,
    Payment,
    Product,
    PushSubscription,
    Quote,
    User,
    Variant,
)
from tori.models import Session as LoginSession
from tori.order_access import guest_order
from tori.orders import PayRequest

type SandboxReply = (
    int
    | tuple[int, str]
    | None
    | Literal["slow_headers", "truncated_success", "truncated_error"]
)
type Sandbox = tuple[
    MailtrapSandbox, deque[SandboxReply], list[tuple[str, str | None, Any]]
]


@pytest.fixture
def sandbox() -> Iterator[Sandbox]:
    statuses: deque[SandboxReply] = deque()
    requests: list[tuple[str, str | None, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), data))
            status = statuses.popleft() if statuses else 200
            if status == "slow_headers":
                try:
                    self.wfile.write(b"HTTP/1.0 200 OK\r\n")
                    for _ in range(8):
                        sleep(0.1)
                        self.wfile.write(b"X-Test: slow\r\n")
                    self.wfile.write(b"Content-Length: 0\r\n\r\n")
                except (BrokenPipeError, ConnectionResetError):
                    pass
            elif status in ("truncated_success", "truncated_error"):
                self.send_response(200 if status == "truncated_success" else 422)
                self.send_header("Content-Length", "100")
                self.end_headers()
                self.wfile.write(b"{")
            elif isinstance(status, tuple):
                self.send_response(status[0])
                self.send_header("Retry-After", status[1])
                self.end_headers()
            elif isinstance(status, int):
                self.send_response(status)
                self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield (
                MailtrapSandbox(
                    "test-token", "123", f"http://127.0.0.1:{server.server_port}"
                ),
                statuses,
                requests,
            )
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def queued_mail() -> Iterator[tuple[Engine, str, str]]:
    if "TORI_TEST_DATABASE_URL" not in os.environ:
        pytest.skip("Set TORI_TEST_DATABASE_URL to a migrated disposable database")
    engine = engine_for(os.environ["TORI_TEST_DATABASE_URL"])
    recipient = f"{uuid4().hex}@tori.internal"
    with Session(engine) as db, db.begin():
        # Mail that earlier tests left waiting would be sent in place of this one.
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.status == "pending")
            .values(next_run_at=func.clock_timestamp() + timedelta(days=1))
        )
        queue_proof(db, "verify", recipient)
        proof_id = db.scalar(select(MailProof.id).where(MailProof.email == recipient))
        key = f"send_mail_proof:{proof_id}"
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(next_run_at=func.clock_timestamp() - timedelta(days=1))
        )
    try:
        yield engine, key, recipient
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(OutboxJob).where(OutboxJob.operation_key == key))
            db.execute(delete(MailProof).where(MailProof.id == proof_id))


@pytest.fixture
def queued_account_mail(
    queued_mail: tuple[Engine, str, str], purpose: str
) -> Iterator[tuple[Engine, str, str]]:
    engine, _, recipient = queued_mail
    with Session(engine) as db, db.begin():
        proof = db.scalars(select(MailProof).where(MailProof.email == recipient)).one()
        proof.purpose = purpose
        if purpose == "reset":
            user = User(email=recipient)
            db.add(user)
            db.flush()
            proof.user_id = user.id
    try:
        yield queued_mail
    finally:
        if purpose == "reset":
            with Session(engine) as db, db.begin():
                db.execute(delete(User).where(User.email == recipient))


def job_state(engine: Engine, key: str) -> tuple[str, int]:
    with Session(engine) as db:
        job = db.get(OutboxJob, key)
        assert job is not None
        assert job.lease_until is None
        return job.status, job.lease_generation


def make_due(engine: Engine, key: str, age: timedelta = timedelta(days=1)) -> None:
    with Session(engine) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(next_run_at=func.clock_timestamp() - age)
        )


def retry_wait(engine: Engine, key: str) -> float:
    with Session(engine) as db:
        job = db.get(OutboxJob, key)
        assert job is not None
        now: datetime = db.scalars(select(func.clock_timestamp())).one()
        return (job.next_run_at - now).total_seconds()


@pytest.fixture
def queued_order_mail(
    queued_mail: tuple[Engine, str, str],
) -> Iterator[tuple[Engine, str]]:
    engine, _, recipient = queued_mail
    ids = [uuid4() for _ in range(4)]
    guest_id, checkout_id, quote_id, order_id = ids
    later = datetime.now(UTC) + timedelta(days=1)
    key = f"confirm_order:{checkout_id}"
    rows = [
        GuestSession(id=guest_id, token_hash=guest_id.bytes, expires_at=later),
        Checkout(id=checkout_id, guest_id=guest_id),
        Quote(
            id=quote_id,
            checkout_id=checkout_id,
            cart_revision=1,
            expires_at=later,
            snapshot={},
        ),
        Order(
            id=order_id,
            checkout_id=checkout_id,
            quote_id=quote_id,
            principal=guest_id,
            request_key="mail",
            request_digest="mail",
            state="kept",
            deadline=later,
            currency="VND",
            total_minor=0,
            snapshot={"contact": {"email": recipient}},
        ),
        OutboxJob(operation_key=key, kind="confirm_order", order_id=order_id),
    ]
    with Session(engine) as db, db.begin():
        for row in rows:
            db.add(row)
            db.flush()
    make_due(engine, key)
    try:
        yield engine, key
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(OutboxJob).where(OutboxJob.operation_key == key))
            db.execute(delete(Payment).where(Payment.order_id == order_id))
            db.execute(delete(OrderLine).where(OrderLine.order_id == order_id))
            db.execute(delete(Order).where(Order.id == order_id))
            db.execute(delete(Quote).where(Quote.id == quote_id))
            db.execute(delete(Checkout).where(Checkout.id == checkout_id))
            db.execute(delete(GuestSession).where(GuestSession.id == guest_id))


def test_mailtrap_sends_once(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key, recipient = queued_mail
    adapter, _, requests = sandbox
    assert deliver_mail(engine, adapter)
    assert not deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("done", 1)
    [(path, authorization, data)] = requests
    assert path == "/api/send/123"
    assert authorization == "Bearer test-token"
    assert data["to"] == [{"email": recipient}]
    assert "/account/verify#token=" in data["text"]


@pytest.mark.parametrize(
    "reply, status", [("truncated_success", "done"), ("truncated_error", "failed")]
)
def test_mailtrap_classifies_headers_without_reading_body(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    reply: SandboxReply,
    status: str,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, requests = sandbox
    statuses.append(reply)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == (status, 1)
    assert not deliver_mail(engine, adapter)
    assert len(requests) == 1


def test_mailtrap_accepts_test_addresses_but_not_demo_or_staff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = []
    client = httpx.AsyncClient

    def receive(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content)["to"])
        return httpx.Response(200)

    transport = httpx.MockTransport(receive)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: client(transport=transport, **kwargs)
    )
    adapter = MailtrapSandbox("test-token", "123")
    adapter.send(
        MailMessage("buyer@example.test", "verify", "https://tori.test/verify")
    )
    for recipient, purpose in (
        ("buyer@demo-activity.test", "verify"),
        ("buyer@example.test", "staff_invite"),
    ):
        with pytest.raises(MailSkipped):
            adapter.send(MailMessage(recipient, purpose, "link"))
    assert requests == [[{"email": "buyer@example.test"}]]


def test_mailtrap_times_out_despite_slow_progress(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, requests = sandbox
    monkeypatch.setattr("tori.account_mail.mail_send_deadline", 0.4, raising=False)
    statuses.append("slow_headers")
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("pending", 1)
    assert len(requests) == 1


@pytest.mark.parametrize("temporary_status", [None, 429, 503])
def test_mailtrap_transient_retry(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    temporary_status: int | None,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, requests = sandbox
    statuses.append(temporary_status)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("pending", 1)
    assert not deliver_mail(engine, adapter)
    make_due(engine, key)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("done", 2)
    assert len(requests) == 2


@pytest.mark.parametrize("status, attempts", [(422, 1), (503, max_mail_attempts)])
def test_mailtrap_failure_is_terminal(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    status: int,
    attempts: int,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, requests = sandbox
    statuses.extend([status] * attempts)
    for _ in range(attempts):
        make_due(engine, key)
        assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("failed", attempts)
    make_due(engine, key)
    assert not deliver_mail(engine, adapter)
    assert len(requests) == attempts


def test_only_a_clear_failure_says_that_nothing_was_sent(sandbox: Sandbox) -> None:
    adapter, statuses, _ = sandbox
    message = MailMessage("a@example.test", "verify", "https://tori.test/verify")
    statuses.append(503)
    with pytest.raises(MailUnavailable):
        adapter.send(message)
    with pytest.raises(MailUnavailable):
        MailtrapSandbox("test-token", "123", "http://127.0.0.1:1").send(message)
    # The connection closes after the mail was handed over.
    statuses.append(None)
    with pytest.raises(OSError) as lost:
        adapter.send(message)
    assert not isinstance(lost.value, MailUnavailable)


def test_throttling_does_not_use_up_attempts(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, requests = sandbox
    waits = []
    for _ in range(max_mail_attempts + 2):
        statuses.append(429)
        assert deliver_mail(engine, adapter)
        assert job_state(engine, key)[0] == "pending"
        waits.append(retry_wait(engine, key))
        make_due(engine, key)
    assert waits == pytest.approx([15, 30, 60, 120, 240, 300, 300], abs=5)
    # The real attempts are all still there, with their own backoff.
    statuses.extend([503] * max_mail_attempts)
    for expected in (15, 30, 60, 120):
        assert deliver_mail(engine, adapter)
        assert job_state(engine, key)[0] == "pending"
        assert retry_wait(engine, key) == pytest.approx(expected, abs=5)
        make_due(engine, key)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("failed", 2 * max_mail_attempts + 2)
    assert len(requests) == 2 * max_mail_attempts + 2


def test_throttling_honours_retry_after(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key, _ = queued_mail
    adapter, statuses, _ = sandbox
    statuses.append((429, "400"))
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key)[0] == "pending"
    assert retry_wait(engine, key) == pytest.approx(400, abs=5)


@pytest.mark.parametrize(
    "value",
    [None, "", "0", "-5", "3601", "9" * 30, "9" * 5000, "soon", "\u00b2", "1.5"],
)
def test_unbelievable_retry_after_is_ignored(value: str | None) -> None:
    assert parse_retry_after(value) is None


def test_retry_after_accepts_a_date() -> None:
    moment = datetime.now(UTC) + timedelta(seconds=90)
    delay = parse_retry_after(format_datetime(moment, usegmt=True))
    assert delay is not None and delay.total_seconds() == pytest.approx(90, abs=5)
    past = format_datetime(moment - timedelta(hours=1), usegmt=True)
    assert parse_retry_after(past) is None


def test_throttling_stops_when_the_proof_expires(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key, recipient = queued_mail
    adapter, statuses, requests = sandbox
    with Session(engine) as db, db.begin():
        db.execute(
            update(MailProof)
            .where(MailProof.email == recipient)
            .values(expires_at=func.clock_timestamp() + timedelta(seconds=30))
        )
    statuses.extend([429, (429, "60")])
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("pending", 1)
    make_due(engine, key)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("failed", 2)
    make_due(engine, key)
    assert not deliver_mail(engine, adapter)
    assert len(requests) == 2


def test_throttled_order_mail_has_a_bounded_lifetime(
    queued_order_mail: tuple[Engine, str],
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key = queued_order_mail
    adapter, statuses, requests = sandbox
    with Session(engine) as db, db.begin():
        db.execute(delete(OutboxJob).where(OutboxJob.operation_key == queued_mail[1]))
    for _ in range(max_mail_attempts + 1):
        statuses.append(429)
        assert deliver_mail(engine, adapter)
        assert job_state(engine, key)[0] == "pending"
        make_due(engine, key)
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None
        since = datetime.fromisoformat(job.payload["throttled_since"])
        assert abs(datetime.now(UTC) - since) < timedelta(minutes=1)
        job.payload = {
            **job.payload,
            "throttled_since": (since - throttled_mail_lifetime).isoformat(),
        }
    statuses.append(429)
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key)[0] == "failed"
    assert len(requests) == max_mail_attempts + 2


@pytest.mark.parametrize("generation", [1, max_mail_attempts])
def test_mailtrap_reclaims_expired_lease(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    generation: int,
) -> None:
    engine, key, _ = queued_mail
    adapter, _, requests = sandbox
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None
        job.status = "leased"
        job.lease_generation = generation
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(lease_until=func.clock_timestamp() + timedelta(minutes=1))
        )
    assert not deliver_mail(engine, adapter)
    with Session(engine) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(lease_until=func.clock_timestamp() - timedelta(seconds=1))
        )
    assert deliver_mail(engine, adapter)
    if generation == max_mail_attempts:
        assert job_state(engine, key) == ("failed", generation)
        assert not requests
    else:
        assert job_state(engine, key) == ("done", generation + 1)
        assert len(requests) == 1


def test_mail_message_repr_excludes_proof_link() -> None:
    message = MailMessage(
        "buyer@example.test", "verify", "https://example.test/#token=secret"
    )
    assert message.link not in repr(message)


def test_mailtrap_missing_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAILTRAP_API_TOKEN", raising=False)
    monkeypatch.delenv("MAILTRAP_SANDBOX_ID", raising=False)
    with pytest.raises(ValueError, match="MAILTRAP_API_TOKEN and MAILTRAP_SANDBOX_ID"):
        MailtrapSandbox.from_env()


@pytest.mark.parametrize("status", [401, 403])
def test_refused_key_stops_the_worker_and_keeps_the_mail(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
) -> None:
    engine, key, recipient = queued_mail
    adapter, statuses, requests = sandbox
    monkeypatch.setattr(MailtrapSandbox, "from_env", lambda: adapter)
    monkeypatch.setattr("tori.db.database_engine", lambda: engine)
    monkeypatch.setattr("tori.account_mail.signal.signal", lambda *_: None)

    class Stop(Event):
        def wait(self, timeout: float | None = None) -> bool:
            raise AssertionError("The worker went on without its key")

    monkeypatch.setattr("tori.account_mail.Event", Stop)
    # More restarts than attempts: a wrong key must never use up the mail.
    for restart in range(1, max_mail_attempts + 2):
        statuses.append(status)
        with pytest.raises(SystemExit) as stopped:
            main()
        text = str(stopped.value.code)
        assert str(status) in text and "MAILTRAP_API_TOKEN" in text
        assert adapter.api_token not in text and recipient not in text
        assert job_state(engine, key) == ("pending", restart)
        assert len(requests) == restart
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key)[0] == "done"


def test_vapid_only_worker_starts_without_a_mail_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = engine_for("postgresql+psycopg://unused/unused")
    worker = Mock()
    monkeypatch.delenv("MAILTRAP_API_TOKEN", raising=False)
    monkeypatch.delenv("MAILTRAP_SANDBOX_ID", raising=False)
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "fixture")
    monkeypatch.setattr("tori.db.database_engine", lambda: engine)
    monkeypatch.setattr("tori.account_mail.signal.signal", lambda *_: None)
    monkeypatch.setattr("tori.account_mail.run_mail_worker", worker)
    main()
    assert worker.call_args.args[:2] == (engine, None)


@pytest.mark.parametrize("key", [" ", "malformed"])
def test_an_unusable_push_key_is_named_at_the_start(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.delenv("MAILTRAP_API_TOKEN", raising=False)
    monkeypatch.delenv("MAILTRAP_SANDBOX_ID", raising=False)
    monkeypatch.setenv("VAPID_PRIVATE_KEY", key)
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "")
    with pytest.raises(SystemExit, match="VAPID_PRIVATE_KEY"):
        main()


def test_push_waits_while_the_key_is_unusable(
    queued_order_mail: tuple[Engine, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, mail_key = queued_order_mail
    with Session(engine) as db, db.begin():
        job = db.get_one(OutboxJob, mail_key)
        job.kind, job.payload = "push_order_confirmed", {"user_id": str(uuid4())}
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "")
    assert not deliver_push(engine)
    assert job_state(engine, mail_key) == ("pending", 0)


@pytest.mark.parametrize("rejected", [False, True])
def test_push_retries_only_failed_devices_after_releasing_the_lease_transaction(
    queued_order_mail: tuple[Engine, str],
    monkeypatch: pytest.MonkeyPatch,
    rejected: bool,
) -> None:
    engine, mail_key = queued_order_mail
    user_id = uuid4()
    notice_id = uuid4()
    subscriptions = [uuid4() for _ in range(4)]
    with Session(engine) as db, db.begin():
        mail = db.get(OutboxJob, mail_key)
        assert mail is not None and mail.order_id is not None
        order_id = mail.order_id
        key = f"push:{order_id}:order_shipped"
        db.add(User(id=user_id, email=f"{user_id}@example.test"))
        db.flush()
        db.add(OrderClaim(order_id=order_id, user_id=user_id))
        db.add(
            Notice(
                id=notice_id, user_id=user_id, kind="order_shipped", reference=order_id
            )
        )
        for sub_id in subscriptions:
            db.add(
                LoginSession(
                    id=sub_id,
                    token_hash=sub_id.bytes,
                    user_id=user_id,
                    role="customer",
                    expires_at=func.now() + timedelta(days=1),
                )
            )
        db.flush()
        for sub_id in subscriptions:
            db.add(
                PushSubscription(
                    id=sub_id,
                    user_id=user_id,
                    session_id=sub_id,
                    endpoint=f"https://fcm.googleapis.com/{sub_id}",
                    p256dh="fixture",
                    auth="fixture",
                )
            )
        db.add(
            OutboxJob(
                operation_key=key,
                kind="push_order_shipped",
                order_id=order_id,
                payload={
                    "user_id": str(user_id),
                    "notice_id": str(notice_id),
                    "pending_subscriptions": [str(one) for one in subscriptions],
                },
                next_run_at=func.now() - timedelta(days=30),
            )
        )
    attempts: list[str] = []

    def send(endpoint: str, p256dh: str, auth: str, payload: dict[str, str]) -> str:
        assert engine.pool.checkedout() == 0  # type: ignore[attr-defined]
        with Session(engine) as db:
            job = db.get_one(OutboxJob, key)
            assert job.status == "leased" and job.lease_until is not None
        assert payload == {
            "subscription_id": endpoint.rsplit("/", 1)[-1],
            "notice_id": str(notice_id),
        }
        identifier = payload["subscription_id"]
        result = "sent"
        if identifier == str(subscriptions[1]) and identifier not in attempts:
            result = "retry"
        if identifier == str(subscriptions[2]):
            result = "gone"
        if identifier == str(subscriptions[3]) and rejected:
            result = "rejected"
        attempts.append(identifier)
        return result

    monkeypatch.setattr("tori.push.send_push", send)
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "fixture")
    try:
        assert deliver_push(engine)
        assert job_state(engine, key) == ("pending", 1)
        assert retry_wait(engine, key) > 0
        with Session(engine) as db:
            assert db.get(PushSubscription, subscriptions[2]) is None
        make_due(engine, key)
        assert deliver_push(engine)
        assert job_state(engine, key) == ("failed" if rejected else "done", 2)
        assert len(attempts) == 5 and attempts[-1] == str(subscriptions[1])
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(OutboxJob).where(OutboxJob.operation_key == key))
            db.execute(delete(Notice).where(Notice.id == notice_id))
            db.execute(delete(OrderClaim).where(OrderClaim.order_id == order_id))
            db.execute(delete(User).where(User.id == user_id))


def test_mail_worker_waits_out_database_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    engine = engine_for("postgresql+psycopg://unused/unused")
    outcomes: deque[Exception | bool] = deque(
        [OperationalError("SELECT 'buyer@example.test'", {}, Exception()), True, False]
    )
    waits: list[float | None] = []

    class Stop(Event):
        def wait(self, timeout: float | None = None) -> bool:
            waits.append(timeout)
            if not outcomes:
                self.set()
            return self.is_set()

    def deliver(*_: object) -> bool:
        outcome = outcomes.popleft()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("tori.account_mail.deliver_mail", deliver)
    monkeypatch.setattr("tori.account_mail.deliver_push", lambda _: False)
    monkeypatch.setattr("tori.account_mail.queue_stock_mail", lambda _: False)
    run_mail_worker(engine, MailtrapSandbox("test-token", "123"), Stop())
    assert waits == [5, 1]
    assert "OperationalError" in caplog.text
    assert "buyer@example.test" not in caplog.text


def test_database_error_after_sending_keeps_the_lease(
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, key, _ = queued_mail
    adapter, _, requests = sandbox

    def lost(*_: object) -> None:
        raise OperationalError("UPDATE", {}, Exception())

    with monkeypatch.context() as patch:
        patch.setattr("tori.account_mail.record_send", lost)
        with pytest.raises(OperationalError):
            deliver_mail(engine, adapter)
    with Session(engine) as db:
        job = db.get(OutboxJob, key)
        assert job is not None and job.status == "leased"
        assert job.lease_until is not None
    assert not deliver_mail(engine, adapter)
    assert len(requests) == 1


def test_mail_worker_stops_when_requested(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = engine_for("postgresql+psycopg://unused/unused")
    adapter = MailtrapSandbox("test-token", "123")
    stop = Event()

    def deliver(passed_engine: Engine, passed_adapter: MailtrapSandbox) -> bool:
        assert (passed_engine, passed_adapter) == (engine, adapter)
        assert not stop.is_set()
        stop.set()
        return False

    monkeypatch.setattr("tori.account_mail.deliver_mail", deliver)
    run_mail_worker(engine, adapter, stop)
    assert stop.is_set()


def test_mailtrap_gets_the_order_subject_and_text(
    queued_order_mail: tuple[Engine, str],
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
) -> None:
    engine, key = queued_order_mail
    adapter, _, requests = sandbox
    with Session(engine) as db, db.begin():
        db.execute(delete(OutboxJob).where(OutboxJob.operation_key == queued_mail[1]))
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        job.kind = "invite_pickup"
        order_id = job.order_id
    make_due(engine, key, timedelta(minutes=1))
    assert deliver_mail(engine, adapter)
    [(_, _, data)] = requests
    vi = "Hàng đã sẵn sàng để nhận"
    assert data["subject"] in (vi, f"{vi} / Ready for pickup")
    assert any(
        line.endswith(f"/orders/{order_id}") for line in data["text"].splitlines()
    )
    assert "giờ nhận" in data["text"]


def test_only_the_demo_activity_domain_is_kept_quiet() -> None:
    assert is_demo_activity("Khach-Demo-01@Demo-Activity.test")
    assert not is_demo_activity("someone@example.test")
    assert not is_demo_activity("someone@not-demo-activity.test")


@pytest.mark.parametrize(
    "email",
    [
        '"someone"@example.test',
        '"some one"@example.test',
        "someone@example.test.",
        "someone@example.test\u3002",
        "someone@example.test\uff0e",
        "someone@example.test\uff61",
        "someone@example..test",
        "someone@.example.test",
        f"someone@{'a' * 64}.test",
    ],
)
def test_mailbox_refuses_addresses_the_inbox_cap_cannot_key(email: str) -> None:
    with pytest.raises(ValidationError):
        Mailbox(email=email)


def test_mailbox_keeps_an_international_domain_as_typed() -> None:
    assert Mailbox(email=" Someone@Bücher.Test ").email == "someone@bücher.test"


@pytest.mark.parametrize(
    "email", ['"someone"@example.test', "someone@example.test.", "a@example.test\u3002"]
)
def test_checkout_refuses_addresses_order_access_cannot_take(email: str) -> None:
    order = {
        "checkout_id": str(uuid4()),
        "quote_id": str(uuid4()),
        "revision": 1,
        "name": "Buyer",
        "phone": "000123",
    }
    typed = PayRequest.model_validate({**order, "email": "Buyer@Example.test"})
    assert typed.email == "Buyer@Example.test"
    with pytest.raises(ValidationError):
        PayRequest.model_validate({**order, "email": email})


@pytest.mark.parametrize(
    "purpose, path, vi_hint, en_hint",
    [
        (
            "verify",
            "/account/verify#token=secret",
            "Xác nhận email",
            "Verify your email",
        ),
        (
            "reset",
            "/account/reset#token=secret",
            "Đặt lại mật khẩu",
            "Reset your password",
        ),
    ],
)
def test_account_mail_content_is_bilingual_and_sent_to_mailtrap(
    sandbox: Sandbox,
    purpose: str,
    path: str,
    vi_hint: str,
    en_hint: str,
) -> None:
    adapter, _, requests = sandbox
    subject, body = account_mail_text[purpose]
    link = f"https://tori.test{path}"
    message = MailMessage("buyer@example.test", purpose, link, subject, body)
    assert render_message(message) == (
        subject,
        (
            f"Tori\n\n{subject}\n\n{body}\n\nMở liên kết / Open link\n{link}\n\n"
            "Liên hệ cửa hàng / Contact the shop: https://tori.test/support"
        ),
    )
    assert message.link not in repr(message)
    assert message.body not in repr(message)
    adapter.send(message)
    [(_, _, data)] = requests
    assert data["subject"] == subject
    assert vi_hint in data["subject"] and en_hint in data["subject"]
    assert "30 phút" in data["text"] and "30 minutes" in data["text"]
    assert link in data["text"].splitlines()


@pytest.mark.parametrize(
    "purpose", [purpose for purpose in (*paths, *notices) if purpose != "staff_invite"]
)
def test_every_account_mail_speaks_vietnamese_and_english(
    queued_account_mail: tuple[Engine, str, str], sandbox: Sandbox, purpose: str
) -> None:
    engine, _, _ = queued_account_mail
    adapter, _, requests = sandbox
    assert deliver_mail(engine, adapter)
    [(_, _, data)] = requests
    vietnamese, english = data["subject"].split(" / ")
    assert not vietnamese.isascii() and english.isascii()
    _, _, *sections = data["text"].split("\n\n")
    action = next(block for block in sections if "\nhttp" in block)
    label, link = action.splitlines()
    assert label != "Mở liên kết / Open link"
    assert label in data["html"].replace('<span lang="en">', "").replace("</span>", "")
    # Only a link with a token runs out.
    assert ("#token=" in link) == (purpose in paths)
    invited = purpose == "staff_invite"
    before_action = "\n\n".join(sections[: sections.index(action)])
    assert ("30 phút" in before_action) == (purpose in paths and not invited)
    assert ("30 minutes" in before_action) == (purpose in paths and not invited)
    assert ("72 giờ" in before_action, "72 hours" in before_action) == (
        invited,
        invited,
    )
    if purpose in {"access", "claim", "staff_invite"}:
        assert data["text"].index(link) < data["text"].lower().index("chuyển tiếp")
    if purpose == "claim":
        assert before_action.index("1. Đăng nhập") < before_action.index(
            "2. Mở liên kết"
        )
    if purpose == "stock_alert":
        assert "Save this email to reopen the link and cancel" in data["text"]


@pytest.mark.parametrize(
    "purpose, expected_path",
    [("verify", "/account/verify#token="), ("reset", "/account/reset#token=")],
)
def test_mailtrap_gets_bilingual_account_mail_content(
    queued_account_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    purpose: str,
    expected_path: str,
) -> None:
    engine, key, recipient = queued_account_mail
    adapter, _, requests = sandbox
    assert deliver_mail(engine, adapter)
    assert not deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("done", 1)
    expected_subject, _ = account_mail_text[purpose]
    [(_, _, data)] = requests
    assert data["to"] == [{"email": recipient}]
    assert data["subject"] == expected_subject
    assert "30 phút" in data["text"] and "30 minutes" in data["text"]
    assert expected_path in data["text"]


@pytest.mark.parametrize("purpose", list(paths))
def test_expired_proof_cannot_render_or_mint_an_action_link(
    queued_account_mail: tuple[Engine, str, str], purpose: str
) -> None:
    engine, key, recipient = queued_account_mail
    with Session(engine) as db, db.begin():
        proof = db.scalars(select(MailProof).where(MailProof.email == recipient)).one()
        proof.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        job = db.get_one(OutboxJob, key)
        assert prepare_message(db, job) is None
        assert (
            db.scalar(
                select(MailProofToken.proof_id).where(
                    MailProofToken.proof_id == proof.id
                )
            )
            is None
        )


@pytest.mark.parametrize(
    "request_locale, expected",
    [
        (None, "Đơn hàng đã được xác nhận / Order confirmed"),
        ("vi", "Đơn hàng đã được xác nhận"),
        ("en", "Order confirmed"),
    ],
)
def test_mailtrap_gets_confirm_order_subject_and_text_by_locale(
    queued_order_mail: tuple[Engine, str],
    queued_mail: tuple[Engine, str, str],
    sandbox: Sandbox,
    request_locale: str | None,
    expected: str,
) -> None:
    engine, key = queued_order_mail
    adapter, _, requests = sandbox
    with Session(engine) as db, db.begin():
        db.execute(delete(OutboxJob).where(OutboxJob.operation_key == queued_mail[1]))
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        if request_locale is not None:
            order.snapshot = {**order.snapshot, "request": {"locale": request_locale}}
        order_id = order.id
    make_due(engine, key, timedelta(minutes=1))
    assert deliver_mail(engine, adapter)
    [(_, _, data)] = requests
    assert data["subject"] == expected
    assert str(order_id)[:8].upper() in data["text"]
    assert "0 ₫" in data["text"]
    assert str(order_id) not in data["html"].split('<a class="mail-action"')[0]
    assert any(
        line.endswith(f"/orders/{order_id}") for line in data["text"].splitlines()
    )


def test_standard_confirmation_uses_recorded_money_and_refuses_cancelled_order(
    queued_order_mail: tuple[Engine, str],
) -> None:
    engine, key = queued_order_mail
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        order.currency = "USD"
        order.total_minor = 25_025
        order.snapshot = {
            **order.snapshot,
            "reserved_at": "2027-01-01T20:00:00Z",
            "request": {"locale": "en"},
            "quote": {
                "currency": "USD",
                "fee_minor": 1_000,
                "discount_minor": 500,
                "reward_minor": 100,
                "trade_in_minor": 65,
            },
        }
        product = Product(slug=uuid4().hex, category="city", kind="accessory")
        db.add(product)
        db.flush()
        variant = Variant(
            product_id=product.id, sku=uuid4().hex, options={}, price_vnd=3_000_000
        )
        db.add(variant)
        db.flush()
        db.add(
            OrderLine(
                order_id=order.id,
                variant_id=variant.id,
                sku=variant.sku,
                name="Bottle cage",
                finish="Black",
                options={"finish": "Black", "material": "Alloy"},
                quantity=2,
                unit_minor=12_345,
            )
        )
        db.flush()

        message = prepare_message(db, job)
        assert message is not None
        _, body = render_message(message)
        assert body.splitlines()[5:13] == [
            "Order date: 02/01/2027",
            "Bottle cage · Black · Alloy",
            "2 × 123.45 USD: 246.90 USD",
            "Delivery fee: 10.00 USD",
            "Discount: −5.00 USD",
            "Reward credit: −1.00 USD",
            "Trade-in credit: −0.65 USD",
            "Order total: 250.25 USD",
        ]
        assert "View and track order" in body
        assert "paid" not in body.casefold()

        order.state = "closed"
        db.flush()
        assert prepare_message(db, job) is None
        db.rollback()


@pytest.mark.parametrize(
    "locale, subject, balance",
    [
        ("vi", "Đã nhận tiền cọc", "Còn trả tại cửa hàng: 1.000.000 ₫"),
        ("en", "Deposit received", "Due at pickup: 1,000,000 ₫"),
        (
            None,
            "Đã nhận tiền cọc / Deposit received",
            "Còn trả tại cửa hàng / Due at pickup: 1.000.000 ₫",
        ),
    ],
)
def test_deposit_confirmation_prioritizes_balance_and_deadline(
    queued_order_mail: tuple[Engine, str],
    locale: Locale | None,
    subject: str,
    balance: str,
) -> None:
    engine, key = queued_order_mail
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        order.total_minor = 1_500_000
        order.snapshot = {**order.snapshot, "request": {"locale": locale}}
        order.deadline = datetime(2099, 1, 5, 3, tzinfo=UTC)
        db.add(
            Payment(
                order_id=order.id,
                currency="VND",
                expected_minor=500_000,
                state="deposit_paid",
                method="card",
            )
        )
        db.flush()
        message = prepare_message(db, job)
        assert message is not None
        assert message.locale == locale
        assert render_message(message)[0] == subject
        lines = render_message(message)[1].splitlines()
        assert lines[4].endswith(str(order.id)[:8].upper())
        assert lines[5] == balance
        assert "10:00 05/01/2099" in lines[6]
        assert "Việt Nam" in lines[6] if locale != "en" else "Vietnam time" in lines[6]
        assert str(order.id) not in message.body
        assert message.link.endswith(f"/orders/{order.id}")


def test_deposit_confirmation_refuses_inconsistent_money_and_expired_pickup(
    queued_order_mail: tuple[Engine, str],
) -> None:
    engine, key = queued_order_mail
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        order.total_minor = 499_999
        payment = Payment(
            order_id=order.id,
            currency="VND",
            expected_minor=500_000,
            state="deposit_paid",
            method="card",
        )
        db.add(payment)
        db.flush()
        assert prepare_message(db, job) is None

        order.total_minor = 1_500_000
        order.deadline = datetime(2000, 1, 1, tzinfo=UTC)
        db.flush()
        message = prepare_message(db, job)
        assert message is not None
        assert "Đã hết thời gian giữ hàng" in message.body
        assert "Còn trả tại cửa hàng" not in message.body
        order.state = "closed"
        db.flush()
        assert prepare_message(db, job) is None


def test_cash_delivery_confirmation_prioritizes_amount_and_refuses_bad_payment(
    queued_order_mail: tuple[Engine, str],
) -> None:
    engine, key = queued_order_mail
    with Session(engine) as db, db.begin():
        job = db.get(OutboxJob, key)
        assert job is not None and job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        order.total_minor = 500_000
        order.snapshot = {
            **order.snapshot,
            "reserved_at": "2027-01-01T20:00:00Z",
            "request": {"locale": "en"},
        }
        product = Product(slug=uuid4().hex, category="city", kind="accessory")
        db.add(product)
        db.flush()
        variant = Variant(
            product_id=product.id, sku=uuid4().hex, options={}, price_vnd=220_000
        )
        db.add(variant)
        db.flush()
        db.add(
            OrderLine(
                order_id=order.id,
                variant_id=variant.id,
                sku=variant.sku,
                name="Bottle cage",
                options={},
                quantity=2,
                unit_minor=220_000,
            )
        )
        payment = Payment(
            order_id=order.id,
            currency="VND",
            expected_minor=500_000,
            state="cash_due",
            method="cash_delivery",
        )
        db.add(payment)
        db.flush()

        message = prepare_message(db, job)
        assert message is not None
        subject, body = render_message(message)
        assert subject == "Pay cash on delivery"
        assert body.splitlines()[4:7] == [
            "Total with delivery: 500,000 ₫",
            "Unpaid",
            "Pay this amount in cash to the courier when your order arrives.",
        ]
        assert "Order date: 02/01/2027" in body
        assert "2 × Bottle cage" in body

        payment.expected_minor = 499_999
        db.flush()
        assert prepare_message(db, job) is None

        payment.expected_minor = 500_000
        payment.state = "cash_received"
        db.flush()
        message = prepare_message(db, job)
        assert message is not None
        assert "Pay this amount" not in message.body

        order.state = "closed"
        db.flush()
        assert prepare_message(db, job) is None
        db.rollback()


@pytest.mark.parametrize("stop", ["\u3002", "\uff0e", "\uff61"])
def test_signup_checkout_and_booking_agree_on_an_ideographic_stop(stop: str) -> None:
    typed = f"Buyer@Example{stop}com"
    assert Mailbox(email=typed).email == "buyer@example.com"
    order = PayRequest.model_validate(
        {
            "checkout_id": str(uuid4()),
            "quote_id": str(uuid4()),
            "revision": 1,
            "name": "Buyer",
            "phone": "000123",
            # A separator Python strips, though the pattern does not see a space.
            "email": f"{typed}\x1f",
        }
    )
    assert order.email == "Buyer@Example.com"
    visit = {"store_id": 1, "starts_at": "2026-01-05T09:00:00Z", "service_revision": 1}
    # Kept as typed; the account export reads it as an address.
    assert (
        AssessmentRequest.model_validate({**visit, "contact": typed}).contact == typed
    )


def test_a_guest_order_stored_with_an_ideographic_stop_is_found() -> None:
    contact = {"email": "Buyer@mail.example\u3002test"}
    order = Order(id=uuid4(), principal=uuid4(), snapshot={"contact": contact})
    db = Mock()
    # No claim on the order, and its guest exists.
    db.get.side_effect = lambda model, _: (
        GuestSession() if model is GuestSession else None
    )
    assert guest_order(db, order, "buyer@mail.example.test") is order
    # As in a proof the older release wrote.
    assert guest_order(db, order, "buyer@mail.example\uff0etest") is order
    assert guest_order(db, order, "other@mail.example.test") is None


def test_smtp_settings_are_all_or_nothing(monkeypatch: pytest.MonkeyPatch) -> None:

    for key in ("HOST", "PORT", "USER", "PASSWORD", "FROM"):
        monkeypatch.delenv(f"TORI_SMTP_{key}", raising=False)
    assert SmtpSender.from_env() is None
    for name in ("HOST", "PORT", "USER", "PASSWORD", "FROM"):
        monkeypatch.setenv(f"TORI_SMTP_{name}", " ")
    assert SmtpSender.from_env() is None
    monkeypatch.setenv("TORI_SMTP_PASSWORD", "private-test-value")
    with pytest.raises(ValueError, match="TORI_SMTP") as refused:
        SmtpSender.from_env()
    assert "private-test-value" not in str(refused.value)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> tuple[SmtpSender, Mock]:
    server = Mock(spec=smtplib.SMTP)
    server.sock = None
    server.ehlo.return_value = (250, b"OK")
    server.mail.return_value = (250, b"OK")
    server.rcpt.return_value = (250, b"OK")
    server.docmd.return_value = (354, b"Send mail")
    server.getreply.return_value = (250, b"OK")
    server.has_extn.return_value = True
    monkeypatch.setattr(smtplib, "SMTP", lambda *args, **kwargs: server)
    adapter = SmtpSender(
        "localhost",
        587,
        "test",
        "test",
        Address(addr_spec="shop@tori.internal"),
        99999,
        99999,
    )
    return adapter, server


def test_smtp_delivers_one_vietnamese_multipart_message(
    smtp: tuple[SmtpSender, Mock],
) -> None:
    adapter, server = smtp
    adapter.send(
        MailMessage(
            "nguyễn@tori.internal",
            "verify",
            "https://tori.internal/a?a=1&b=2#token=fixture",
            "Xác minh tài khoản",
            "Chào Nguyễn <script>",
        )
    )
    context = server.starttls.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert [call[0] for call in server.method_calls][:3] == [
        "starttls",
        "ehlo",
        "login",
    ]
    server.mail.assert_called_once_with(
        "shop@tori.internal", ("SMTPUTF8", "BODY=8BITMIME")
    )
    server.rcpt.assert_called_once_with("nguyễn@tori.internal")
    server.send.assert_called_once()
    wire = server.send.call_args.args[0]
    assert wire.endswith(b"\r\n.\r\n")
    message = BytesParser(policy=policy.default).parsebytes(wire[:-3])
    assert message["Subject"] == "Xác minh tài khoản"
    plain, html = list(message.iter_parts())
    assert "Chào Nguyễn <script>" in plain.get_content()
    assert "Chào Nguyễn &lt;script&gt;" in html.get_content()
    assert (
        "https://tori.internal/a?a=1&b=2#token=fixture"
        in plain.get_content().splitlines()
    )
    assert "<h1 " in html.get_content()
    assert html.get_content().count('class="mail-action"') == 1
    assert (
        'href="https://tori.internal/a?a=1&amp;b=2#token=fixture"' in html.get_content()
    )
    assert 'href="https://tori.internal/support"' in html.get_content()


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "https://tori.internal@evil.test/#token=fixture",
        "https://tori.internal\\@evil.test/#token=fixture",
        "https://tori.internal:99999/#token=fixture",
    ],
)
def test_proof_destination_is_refused_before_either_transport(
    smtp: tuple[SmtpSender, Mock], sandbox: Sandbox, link: str
) -> None:
    adapter, server = smtp
    api, _, requests = sandbox
    message = MailMessage("buyer@tori.internal", "verify", link, "Verify")
    for transport in (adapter, api):
        with pytest.raises(MailRejected):
            transport.send(message)
    assert not server.method_calls
    assert not requests


@pytest.mark.parametrize(
    ("response", "outcome"),
    [
        (450, MailThrottled),
        (550, MailRejected),
        (None, MailOutcomeUnknown),
    ],
)
def test_smtp_reply_after_data_distinguishes_outcomes(
    smtp: tuple[SmtpSender, Mock], response: int | None, outcome: type[Exception]
) -> None:
    adapter, server = smtp
    if response is None:
        server.getreply.side_effect = smtplib.SMTPServerDisconnected("lost after DATA")
    else:
        server.getreply.return_value = (response, b"Test reply")
    with pytest.raises(outcome):
        adapter.send(
            MailMessage("buyer@tori.internal", "reset", "https://tori.internal/reset")
        )
    server.send.assert_called_once()


@pytest.mark.parametrize(
    ("recipient", "subject", "outcome"),
    [
        ("buyer@demo-activity.test", "Reset", MailSkipped),
        ("buyer@store.example", "Reset", MailSkipped),
        ("buyer@store.invalid", "Reset", MailSkipped),
        ("buyer@localhost", "Reset", MailSkipped),
        ("buyer@shop.localhost", "Reset", MailSkipped),
        ("buyer@MAIL.EXAMPLE.COM.", "Reset", MailSkipped),
        ("buyer@example。com", "Reset", MailSkipped),
        (
            "buyer@tori.internal\r\nBcc: other@tori.internal",
            "Reset",
            MailRejected,
        ),
        (
            "buyer@tori.internal",
            "Reset\r\nBcc: other@tori.internal",
            MailRejected,
        ),
    ],
)
def test_smtp_refuses_reserved_addresses_and_injected_headers(
    smtp: tuple[SmtpSender, Mock],
    recipient: str,
    subject: str,
    outcome: type[Exception],
) -> None:
    adapter, server = smtp
    with pytest.raises(outcome):
        adapter.send(MailMessage(recipient, "reset", "link", subject))
    assert not server.method_calls


def test_smtp_refuses_unverified_tls_before_auth(smtp: tuple[SmtpSender, Mock]) -> None:
    adapter, server = smtp
    server.starttls.side_effect = ssl.SSLCertVerificationError("untrusted")
    with pytest.raises(MailAccessDenied, match="TLS"):
        adapter.send(
            MailMessage("buyer@tori.internal", "reset", "https://tori.internal/reset")
        )
    server.login.assert_not_called()
    server.send.assert_not_called()


@pytest.mark.parametrize(
    ("command", "reply", "outcome"),
    [
        ("ehlo", (550, b"Denied"), MailAccessDenied),
        ("mail", (550, b"Bad sender"), MailAccessDenied),
        ("mail", (550, b"5.4.5 Daily user sending limit exceeded"), MailThrottled),
        ("rcpt", (550, b"5.1.1 No such user"), MailRejected),
        ("rcpt", (421, b"Slow down"), MailThrottled),
        ("rcpt", (452, b"Slow down"), MailThrottled),
        ("getreply", (550, b"5.4.5 Daily user sending limit exceeded"), MailThrottled),
    ],
)
def test_smtp_distinguishes_provider_errors_from_bad_recipients(
    smtp: tuple[SmtpSender, Mock],
    command: str,
    reply: tuple[int, bytes],
    outcome: type[Exception],
) -> None:
    adapter, server = smtp
    getattr(server, command).return_value = reply
    with pytest.raises(outcome):
        adapter.send(
            MailMessage("buyer@tori.internal", "reset", "https://tori.internal/reset")
        )


@pytest.mark.parametrize("submitting", [False, True])
def test_smtp_has_one_deadline_and_cannot_start_sending_after_it(
    smtp: tuple[SmtpSender, Mock], monkeypatch: pytest.MonkeyPatch, submitting: bool
) -> None:
    adapter, server = smtp
    monkeypatch.setattr("tori.account_mail.mail_send_deadline", 0.15)
    release, closed = Event(), Event()
    command = server.getreply if submitting else server.docmd
    command.side_effect = lambda *_: (
        release.wait(2) and (250 if submitting else 354),
        b"OK",
    )
    server.close.side_effect = closed.set
    try:
        with pytest.raises(MailOutcomeUnknown if submitting else MailUnavailable):
            adapter.send(
                MailMessage(
                    "buyer@tori.internal", "reset", "https://tori.internal/reset"
                )
            )
    finally:
        release.set()
    assert closed.wait(2)
    assert server.send.call_count == int(submitting)


@pytest.mark.parametrize("submitting", [False, True])
def test_smtp_recovers_only_jobs_that_crashed_before_submission(
    queued_mail: tuple[Engine, str, str],
    smtp: tuple[SmtpSender, Mock],
    submitting: bool,
) -> None:
    engine, key, _ = queued_mail
    adapter, server = smtp
    # An exception outside the handled send failures simulates a worker crash.
    if submitting:
        server.send.side_effect = RuntimeError("stopped")
    else:
        server.ehlo.side_effect = RuntimeError("stopped")
    with pytest.raises(RuntimeError, match="stopped"):
        deliver_mail(engine, adapter)
    with Session(engine) as db, db.begin():
        db.get_one(OutboxJob, key).lease_until = datetime.now(UTC) - timedelta(
            seconds=1
        )
    server.send.reset_mock(side_effect=True)
    server.ehlo.side_effect = None
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == (("unknown", 1) if submitting else ("done", 2))
    assert server.send.call_count == int(not submitting)


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        ((550, b"5.4.5 Daily user sending limit exceeded"), "pending"),
        ((550, b"5.1.1 No such user"), "failed"),
        (None, "unknown"),
    ],
)
def test_smtp_queue_retries_only_a_temporary_refusal(
    queued_mail: tuple[Engine, str, str],
    smtp: tuple[SmtpSender, Mock],
    reply: tuple[int, bytes] | None,
    status: str,
) -> None:
    engine, key, _ = queued_mail
    adapter, server = smtp
    if reply is None:
        server.getreply.side_effect = smtplib.SMTPServerDisconnected
    else:
        server.getreply.return_value = reply
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == (status, 1)
    make_due(engine, key)
    if status == "pending":
        assert not deliver_mail(engine, adapter)
        with Session(engine) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client == "smtp:pause"))
    server.getreply.side_effect = None
    server.getreply.return_value = (250, b"Accepted")
    assert deliver_mail(engine, adapter) == (status == "pending")
    assert server.send.call_count == (2 if status == "pending" else 1)


def test_smtp_skip_is_recorded_in_the_queue(
    queued_mail: tuple[Engine, str, str],
    smtp: tuple[SmtpSender, Mock],
) -> None:
    engine, key, recipient = queued_mail
    adapter, server = smtp
    with Session(engine) as db, db.begin():
        db.execute(
            update(MailProof)
            .where(MailProof.email == recipient)
            .values(
                email="buyer@demo-activity.test",
                purpose="reset",
            )
        )
    assert deliver_mail(engine, adapter)
    assert job_state(engine, key) == ("skipped", 0)
    assert not server.method_calls


@pytest.mark.parametrize("cap", ["per_minute", "per_day"])
def test_smtp_quota_prioritizes_order_mail(
    queued_mail: tuple[Engine, str, str],
    queued_order_mail: tuple[Engine, str],
    smtp: tuple[SmtpSender, Mock],
    cap: str,
) -> None:
    from dataclasses import replace

    engine, notice, recipient = queued_mail
    _, order = queued_order_mail
    adapter, server = smtp
    with Session(engine) as db, db.begin():
        db.execute(delete(LoginLimit).where(LoginLimit.client.startswith("smtp:")))
        db.execute(
            update(MailProof)
            .where(MailProof.email == recipient)
            .values(purpose="deletion_requested")
        )
    make_due(engine, notice, timedelta(minutes=20))
    make_due(engine, order, timedelta(minutes=1))
    try:
        limited = (
            replace(adapter, per_minute=1)
            if cap == "per_minute"
            else replace(adapter, per_day=1)
        )
        assert deliver_mail(engine, limited)
        assert job_state(engine, notice) == ("done", 1)
        assert not deliver_mail(engine, replace(limited))
        assert job_state(engine, order) == ("pending", 0)
        server.send.assert_called_once()
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client.startswith("smtp:")))


def test_smtp_daily_quota_blocks_delivery_through_reset_expiry(
    queued_mail: tuple[Engine, str, str],
    smtp: tuple[SmtpSender, Mock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    from dataclasses import replace

    engine, key, recipient = queued_mail
    adapter, server = smtp
    adapter = replace(adapter, per_day=1)
    with Session(engine) as db, db.begin():
        db.execute(delete(LoginLimit).where(LoginLimit.client.startswith("smtp:")))
        # This hour is still within the rolling window even across midnight.
        hour = db.scalars(select(func.clock_timestamp())).one().astimezone(UTC)
        hour = hour.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        db.add(
            LoginLimit(
                client=f"smtp:hour:{hour.isoformat()}", window_start=hour, attempts=1
            )
        )
        user = User(email=recipient)
        db.add(user)
        db.flush()
        db.execute(
            update(MailProof)
            .where(MailProof.email == recipient)
            .values(purpose="reset", user_id=user.id)
        )
    try:
        assert not deliver_mail(engine, adapter)
        assert job_state(engine, key) == ("pending", 0)
        assert "SMTP daily limit reached" in caplog.text
        with Session(engine) as db, db.begin():
            db.execute(
                update(MailProof)
                .where(MailProof.email == recipient)
                .values(expires_at=func.clock_timestamp())
            )
        assert deliver_mail(engine, adapter)
        assert job_state(engine, key) == ("skipped", 0)
        server.send.assert_not_called()
    finally:
        with Session(engine) as db, db.begin():
            db.execute(delete(LoginLimit).where(LoginLimit.client.startswith("smtp:")))
            db.execute(delete(User).where(User.email == recipient))
