"""The administrator's list of mails that failed or wait, and sending one again."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_order_mail
import test_repair_guards
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, open_days, visitor
from test_cash import sign_in
from test_checkout import audit_mark, order_mails, staff_login
from test_order_mail import queue_job, status
from test_repair_guards import Bench, labour

from tori.account_mail import (
    FakeMailtrap,
    MailAccessDenied,
    MailMessage,
    MailRejected,
    MailThrottled,
    account_mail_text,
    account_notices,
    deliver_mail,
    mail_kind,
    mails_per_recipient,
    max_mail_attempts,
    order_mail_kinds,
    queue_proof,
    recipient_allowed,
    reminder_mail_kind,
)
from tori.db import database_engine
from tori.failed_mails import mail_names, masked
from tori.models import (
    AdminAuditEvent,
    Booking,
    MailProof,
    MailProofToken,
    Order,
    OrderClaim,
    OutboxJob,
    Shipment,
    User,
)

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
bench = test_repair_guards.bench
mailed_order = test_order_mail.mailed_order
Mailed = tuple[UUID, UUID]
page = "/api/admin/mails"


@pytest.fixture
def admin(mailed_order: Mailed) -> Any:
    order_mails(mailed_order[0])  # What other tests left in the queue.
    with visitor(uuid4().hex) as client:
        staff_login(client, None)
        yield client


def change(key: str, **values: Any) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob).where(OutboxJob.operation_key == key).values(**values)
        )


def failed_job(mailed: Mailed, kind: str = "notify_shipped", **values: Any) -> str:
    key = queue_job(mailed[0], kind, timedelta(minutes=20), shipment_id=str(mailed[1]))
    change(key, **{"status": "failed", "lease_generation": 5, **values})
    return key


def proof_job(purpose: str = "verify", **values: Any) -> tuple[str, str]:
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        proof = queue_proof(db, purpose, email, **values)
    key = f"{mail_kind}:{proof}"
    change(key, status="failed", lease_generation=1)
    return key, email


def listed(client: TestClient) -> dict[str, dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    while True:
        found = client.get(f"{page}?offset={len(rows)}")
        assert found.status_code == 200, found.text
        if not found.json():
            return {row["key"]: row for row in rows}
        rows += found.json()


def retry(client: TestClient, key: str, tries: int = 5) -> Response:
    answer: Response = client.post(f"{page}/{key}/retry", json={"tries": tries})
    return answer


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_only_administrators_see_and_retry_mails(
    checkout_data: tuple[TestClient, str, list[int]], mailed_order: Mailed
) -> None:
    key = failed_job(mailed_order)
    with visitor(uuid4().hex) as guest, visitor(uuid4().hex) as buyer:
        sign_in(buyer)
        with visitor(uuid4().hex) as clerk:
            staff_login(clerk, checkout_data[2][0])
            for client in (guest, buyer, clerk):
                assert client.get(page).status_code in (401, 403)
                assert retry(client, key).status_code in (401, 403)
    assert status(key) == "failed"
    with visitor(uuid4().hex) as admin:
        staff_login(admin, None)
        shown = admin.get(page)
        assert (shown.status_code, shown.headers["cache-control"]) == (200, "no-store")
        assert key in listed(admin)
        foreign = {"Origin": "https://evil.test"}
        path = f"{page}/{key}/retry"
        assert admin.post(path, headers=foreign, json={"tries": 5}).status_code == 403
        assert status(key) == "failed"
        assert retry(admin, key).status_code == 204


@pytest.mark.parametrize(
    "error, reason, tries",
    [
        (MailRejected("no"), "rejected", 1),
        (OSError("down"), "unreachable", max_mail_attempts),
        (MailThrottled(timedelta(hours=1)), "throttled", 1),
        (MailAccessDenied("key"), "refused_key", 1),
        (None, None, 1),
    ],
)
def test_a_row_says_what_failed_why_and_for_which_order(
    admin: TestClient,
    mailed_order: Mailed,
    error: Exception | None,
    reason: str | None,
    tries: int,
) -> None:
    order_id, shipment_id = mailed_order
    key = queue_job(
        order_id, "notify_shipped", timedelta(hours=1), shipment_id=str(shipment_id)
    )

    class Broken:
        def send(self, message: MailMessage) -> None:
            assert error is not None
            raise error

    if error is None:
        change(key, status="failed", lease_generation=1)
    for _ in range(tries if error else 0):
        try:
            assert deliver_mail(database_engine(), Broken())
        except MailAccessDenied:
            pass
        with Session(database_engine()) as db:
            job = db.get_one(OutboxJob, key)
            if job.status == "pending" and reason == "unreachable":
                change(key, next_run_at=func.clock_timestamp())
    if reason in ("throttled", "refused_key"):
        # One that waits is shown once it waits unusually long.
        assert (key in listed(admin)) == (reason == "refused_key")
        with Session(database_engine()) as db, db.begin():
            job = db.get_one(OutboxJob, key)
            since = datetime.fromisoformat(job.payload["failing_since"])
            job.payload = {
                **job.payload,
                "failing_since": (since - timedelta(minutes=16)).isoformat(),
            }
    row = listed(admin)[key]
    assert datetime.fromisoformat(row.pop("at")).tzinfo is not None
    waits = reason in ("throttled", "refused_key")
    assert row == {
        "key": key,
        "name_vi": mail_names["notify_shipped"]["vi"],
        "name_en": mail_names["notify_shipped"]["en"],
        "state": "waiting" if waits else "failed",
        "tries": tries,
        "reason": reason,
        "recipient": "b•••@example.test",
        "order_id": str(order_id),
        "booking_id": None,
        "trade_in_id": None,
        "can_retry": not waits,
    }


def test_the_list_holds_no_address_link_or_text(
    admin: TestClient, mailed_order: Mailed
) -> None:
    failed_job(mailed_order)
    booking = uuid4()
    key, email = proof_job("repair_quote", path=f"/workshop/bookings/{booking}")
    body = "".join(
        admin.get(f"{page}?offset={offset}").text for offset in range(0, 200, 50)
    )
    assert key in body and email not in body and "buyer@example.test" not in body
    assert "http" not in body and "token" not in body and "/workshop" not in body
    row = listed(admin)[key]
    assert row["booking_id"] == str(booking)
    assert row["recipient"] == f"{email[0]}•••@example.test"
    assert masked("a@example.test") == "a•••@example.test"
    assert masked(None) is masked("[deleted]") is None


def test_only_mails_that_wait_unusually_long_are_shown(
    admin: TestClient, mailed_order: Mailed
) -> None:
    order_id, shipment_id = mailed_order
    key = queue_job(
        order_id, "notify_shipped", timedelta(minutes=14), shipment_id=str(shipment_id)
    )
    assert key not in listed(admin)
    change(key, next_run_at=func.clock_timestamp() - timedelta(minutes=16))
    row = listed(admin)[key]
    assert (row["state"], row["can_retry"]) == ("waiting", False)
    assert code(retry(admin, key, 0)) == (409, "mail_not_failed")
    for done in ("done", "cancelled"):
        change(key, status=done)
        assert key not in listed(admin)
        assert code(retry(admin, key, 0)) == (409, "mail_not_failed")
    # A payment job is no mail.
    change(key, status="failed", kind="create_session")
    assert key not in listed(admin)
    assert code(retry(admin, key, 0)) == (404, "mail_not_found")
    assert code(retry(admin, "notify_shipped:none")) == (404, "mail_not_found")


def test_two_people_who_press_at_once_send_one_mail(
    admin: TestClient, mailed_order: Mailed
) -> None:
    key = failed_job(mailed_order)
    mark = audit_mark()
    start = Barrier(2)

    def press(client: TestClient) -> int:
        start.wait()
        return retry(client, key).status_code

    with visitor(uuid4().hex) as other, ThreadPoolExecutor(2) as pool:
        staff_login(other, None)
        assert sorted(pool.map(press, (admin, other))) == [204, 409]
    assert len(order_mails(mailed_order[0])) == 1
    assert status(key) == "done"
    assert code(retry(admin, key)) == (409, "mail_not_failed")
    assert order_mails(mailed_order[0]) == []
    with Session(database_engine()) as db:
        [event] = db.scalars(
            select(AdminAuditEvent).where(
                AdminAuditEvent.id > mark, AdminAuditEvent.action == "mail.retry"
            )
        )
        assert (event.subject_id, event.order_id) == (key, mailed_order[0])
        assert event.target == mail_names["notify_shipped"]
        assert event.changes == {"state": ["failed", "pending"]}


def test_a_retry_has_new_attempts_and_an_old_page_cannot_press_again(
    admin: TestClient, mailed_order: Mailed
) -> None:
    key = failed_job(mailed_order)
    assert retry(admin, key).status_code == 204

    class Refusing:
        def send(self, message: MailMessage) -> None:
            raise MailRejected("no")

    assert deliver_mail(database_engine(), Refusing())
    assert status(key) == "failed"
    assert code(retry(admin, key, 5)) == (409, "mail_changed")
    assert listed(admin)[key]["tries"] == 6
    assert retry(admin, key, 6).status_code == 204


@pytest.mark.parametrize("purpose", ["verify", "staff_invite", "support_reply"])
def test_an_expired_proof_is_refused(admin: TestClient, purpose: str) -> None:
    key, email = proof_job(purpose)
    with Session(database_engine()) as db, db.begin():
        proof = db.scalars(select(MailProof).where(MailProof.email == email)).one()
        kept, proof_id = proof.expires_at, proof.id
        proof.expires_at = func.clock_timestamp()
    assert code(retry(admin, key, 1)) == (409, "mail_expired")
    assert status(key) == "failed"
    with Session(database_engine()) as db, db.begin():
        db.get_one(MailProof, proof_id).expires_at = kept
    assert retry(admin, key, 1).status_code == 204
    with Session(database_engine()) as db:
        made = select(func.count()).where(MailProofToken.proof_id == proof_id)
        assert db.scalar(made) == 0  # The check made no link; the worker does.


def test_a_reminder_after_the_visit_is_refused(
    admin: TestClient, checkout_data: tuple[TestClient, str, list[int]]
) -> None:
    store = checkout_data[2][0]
    with visitor(uuid4().hex) as guest:
        start = at(open_days(store, 1)[0], 0)
        made = book(guest, store, start, "rider@example.test")
    booking_id = UUID(made.json()["id"])
    key = f"{reminder_mail_kind}:{booking_id}:1"
    with Session(database_engine()) as db, db.begin():
        booking = db.get_one(Booking, booking_id)
        booking.service_code = "test-ride"
        db.add(
            OutboxJob(
                operation_key=key,
                kind=reminder_mail_kind,
                payload={
                    "booking_id": str(booking_id),
                    "revision": booking.revision,
                    "starts_at": booking.starts_at.isoformat(),
                },
                status="failed",
                lease_generation=1,
            )
        )
    row = listed(admin)[key]
    assert (row["booking_id"], row["recipient"]) == (
        str(booking_id),
        "r•••@example.test",
    )
    with Session(database_engine()) as db, db.begin():
        booking = db.get_one(Booking, booking_id)
        length = booking.ends_at - booking.starts_at
        kept = booking.starts_at
        booking.starts_at = func.clock_timestamp() - length
        booking.ends_at = func.clock_timestamp()
    assert code(retry(admin, key, 1)) == (409, "mail_visit_passed")
    assert status(key) == "failed"
    with Session(database_engine()) as db, db.begin():
        booking = db.get_one(Booking, booking_id)
        booking.starts_at, booking.ends_at = kept, kept + length
    assert retry(admin, key, 1).status_code == 204


def test_order_news_that_is_old_or_overtaken_is_refused(
    admin: TestClient, mailed_order: Mailed
) -> None:
    order_id, shipment_id = mailed_order
    key = failed_job(mailed_order)
    # Every try moves next_run_at, so the first failure tells the age.
    with Session(database_engine()) as db, db.begin():
        job = db.get_one(OutboxJob, key)
        now = db.scalars(select(func.clock_timestamp())).one()
        fresh = job.payload
        since = (now - timedelta(hours=25)).isoformat()
        job.payload = {**fresh, "failing_since": since}
    assert code(retry(admin, key)) == (409, "mail_outdated")
    change(key, payload=fresh)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Shipment, shipment_id).status = "delivered"
    assert code(retry(admin, key)) == (409, "mail_outdated")
    with Session(database_engine()) as db, db.begin():
        db.get_one(Shipment, shipment_id).status = "shipped"
        db.get_one(Order, order_id).state = "closed"
    assert code(retry(admin, key)) == (409, "mail_outdated")
    assert status(key) == "failed"


def test_a_mail_that_reads_as_a_second_event_is_never_repeated(
    admin: TestClient, mailed_order: Mailed
) -> None:
    keys = {failed_job(mailed_order, "notify_missed"): 5}
    keys |= {
        proof_job(purpose)[0]: 1
        for purpose in ("password_changed", "deletion_requested")
    }
    rows = listed(admin)
    for key, tries in keys.items():
        assert rows[key]["can_retry"] is False
        assert code(retry(admin, key, tries)) == (409, "mail_not_repeatable")
        assert status(key) == "failed"


def test_a_locked_account_gets_no_link(admin: TestClient) -> None:
    key, email = proof_job("reset")
    notice, person = proof_job("support_reply")
    with Session(database_engine()) as db, db.begin():
        users = [User(email=address, active=False) for address in (email, person)]
        db.add_all(users)
        db.flush()
        [user_id, _] = [user.id for user in users]
        proof = db.scalars(select(MailProof).where(MailProof.email == email)).one()
        proof.user_id = user_id
    for job in (key, notice):
        assert code(retry(admin, job, 1)) == (409, "mail_expired")
        assert status(job) == "failed"
    # Locked after the retry: the worker asks once more.
    lock(user_id, active=True)
    assert retry(admin, key, 1).status_code == 204
    lock(user_id, active=False)
    assert sent_to(email) == []


def lock(user_id: UUID, *, active: bool) -> None:
    with Session(database_engine()) as db, db.begin():
        db.get_one(User, user_id).active = active


def sent_to(email: str) -> list[MailMessage]:
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    return [message for message in mail.messages if message.recipient == email]


def test_a_link_that_would_be_refused_is_not_sent(
    admin: TestClient, mailed_order: Mailed
) -> None:
    signup, email = proof_job("verify")
    keys = [signup]
    with Session(database_engine()) as db, db.begin():
        owner = User(email=email)  # Signed up with a newer link.
        db.add(owner)
        db.flush()
        for purpose in ("access", "claim"):
            proof = queue_proof(
                db,
                purpose,
                "buyer@example.test",
                order_id=mailed_order[0],
                user_id=owner.id if purpose == "claim" else None,
            )
            keys.append(f"{mail_kind}:{proof}")
        db.flush()
        owner_id = owner.id
    for key in keys[1:]:
        change(key, status="failed", lease_generation=1)
        assert retry(admin, key, 1).status_code == 204
        change(key, status="failed", lease_generation=1)
    with Session(database_engine()) as db, db.begin():
        db.add(OrderClaim(order_id=mailed_order[0], user_id=owner_id))
    try:
        for key in keys:
            assert code(retry(admin, key, 1)) == (409, "mail_expired")
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(OrderClaim).where(OrderClaim.user_id == owner_id))
            db.execute(delete(MailProof).where(MailProof.order_id == mailed_order[0]))


@pytest.mark.parametrize(
    "purpose, cap",
    [("verify", "mail"), ("reset", "reset"), ("staff_invite", "invite")],
)
def test_a_retry_counts_for_the_inbox(
    admin: TestClient, purpose: str, cap: str
) -> None:
    key, email = proof_job(purpose)
    with Session(database_engine()) as db, db.begin():
        for _ in range(mails_per_recipient - 1):
            assert recipient_allowed(db, email, cap)
    assert retry(admin, key, 1).status_code == 204
    change(key, status="failed")
    assert code(retry(admin, key, 1)) == (409, "mail_limit")
    assert status(key) == "failed"


def test_a_retried_order_confirmation_counts_for_the_inbox(
    admin: TestClient, mailed_order: Mailed
) -> None:
    key = queue_job(mailed_order[0], "confirm_order", timedelta(minutes=20))
    for _ in range(mails_per_recipient):
        change(key, status="failed", lease_generation=1)
        assert retry(admin, key, 1).status_code == 204
    change(key, status="failed")
    assert code(retry(admin, key, 1)) == (409, "mail_limit")


def test_a_try_that_never_answered_is_not_called_unreachable(
    admin: TestClient, mailed_order: Mailed
) -> None:
    key = queue_job(
        mailed_order[0],
        "notify_shipped",
        timedelta(minutes=20),
        shipment_id=str(mailed_order[1]),
    )

    class Down:
        def send(self, message: MailMessage) -> None:
            raise OSError("down")

    class Killed(BaseException):
        pass

    class Dying:
        def send(self, message: MailMessage) -> None:
            raise Killed

    for _ in range(max_mail_attempts - 1):
        assert deliver_mail(database_engine(), Down())
        change(key, next_run_at=func.clock_timestamp())
    with pytest.raises(Killed):
        deliver_mail(database_engine(), Dying())
    assert code(retry(admin, key)) == (409, "mail_not_failed")
    change(key, lease_until=func.clock_timestamp())
    assert deliver_mail(database_engine(), Down())
    row = listed(admin)[key]
    assert (row["state"], row["reason"], row["tries"]) == (
        "failed",
        "interrupted",
        max_mail_attempts,
    )


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_an_answered_quote_is_not_announced_again(
    admin: TestClient, bench: Bench
) -> None:
    key, _ = proof_job("repair_quote", path=f"/workshop/bookings/{bench.booking}")
    version = bench.quote(labour(60))["version"]
    assert retry(admin, key, 1).status_code == 204
    change(key, status="failed")
    assert bench.answer(version) == (200, "")
    assert code(retry(admin, key, 1)) == (409, "mail_expired")
    # A newer quote waits for its answer.
    bench.quote(labour(30))
    assert retry(admin, key, 1).status_code == 204


def test_every_mail_has_a_name_in_both_languages() -> None:
    known = {
        "confirm_order",
        reminder_mail_kind,
        *order_mail_kinds,
        *account_mail_text,
        *account_notices,
    }
    assert known <= set(mail_names)
    assert all(names["vi"] and names["en"] for names in mail_names.values())
