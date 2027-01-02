"""Test-ride booking and workshop visit reminders."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier, Event
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_account_mail import smtp as smtp_fixture
from test_cash import sign_in
from test_checkout import headers, origin, staff_login, start_guest
from test_rewards import buyer_id

from tori.account_mail import (
    FakeMailtrap,
    MailMessage,
    MailThrottled,
    cancel_visit_reminders,
    deliver_mail,
    mails_per_recipient,
    queue_visit_reminder,
    recipient_allowed,
    record_send,
    reminder_mail_kind,
    render_mail_html,
    render_message,
    valid_email_address,
)
from tori.account_mail import visit_reminder_key as reminder_key
from tori.account_mail import visit_reminder_message as reminder_message
from tori.account_mail import visit_reminder_recipient as reminder_recipient
from tori.auth import half_hour
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AccountDeletion,
    Assessment,
    Booking,
    Hold,
    Inventory,
    OutboxJob,
    StockMovement,
    Store,
    Variant,
    WorkshopDay,
)
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]
smtp_server = smtp_fixture.__wrapped__  # type: ignore[attr-defined]


def open_day(
    store: int, days_from_now: int = 4, intervals: list[list[int]] | None = None
) -> str:
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        latest = db.scalar(
            select(func.max(WorkshopDay.day)).where(WorkshopDay.store_id == store)
        )
        day = max(
            today + timedelta(days=days_from_now), (latest or today) + timedelta(days=2)
        )
        db.add(
            WorkshopDay(store_id=store, day=day, intervals=intervals or [[480, 720]])
        )
        return day.isoformat()


def open_soon_day(store: int) -> tuple[str, str, str]:
    """Open today or tomorrow with a 240-minute window inside the next 24 hours."""
    with Session(database_engine()) as db, db.begin():
        now_local = database_time(db).astimezone(local_time)
        start_min = ((now_local.hour * 60 + now_local.minute) // 15 + 2) * 15
        if start_min + 240 <= 1440:
            day = now_local.date()
            intervals = [[start_min, start_min + 240]]
        else:
            day = now_local.date() + timedelta(days=1)
            intervals = [[0, 240]]
        existing = db.get(WorkshopDay, (store, day))
        if existing is None:
            db.add(WorkshopDay(store_id=store, day=day, intervals=intervals))
        else:
            existing.intervals = intervals
            existing.revision += 1
            # Repairs that earlier tests did today would use up the workshop's minutes.
            db.execute(
                update(Booking)
                .where(Booking.store_id == store, Booking.day == day)
                .values(state="released")
            )
        db.flush()
    with TestClient(app, base_url=origin) as client:
        avail = client.get(
            f"/api/workshop/availability?store_id={store}&day={day.isoformat()}&service=test-ride"
        )
        assert avail.status_code == 200, avail.text
        slots = avail.json()["starts_at"]
        assert len(slots) >= 7, slots
        return day.isoformat(), slots[0], slots[2]


def variant_id(sku: str) -> int:
    with Session(database_engine()) as db:
        found = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert found is not None
        return found


def inventory_snapshot(store: int, sku: str) -> list[tuple[str, int, int, int]]:
    vid = variant_id(sku)
    with Session(database_engine()) as db:
        return [
            (row.lot, row.on_hand, row.held, row.revision)
            for row in db.scalars(
                select(Inventory)
                .where(Inventory.store_id == store, Inventory.variant_id == vid)
                .order_by(Inventory.lot)
            )
        ]


def starts(
    client: TestClient,
    store: int,
    day: str,
    service: str = "test-ride",
    booking_id: str | None = None,
) -> list[str]:
    suffix = f"&booking_id={booking_id}" if booking_id else ""
    found = client.get(
        f"/api/workshop/availability?store_id={store}&day={day}&service={service}{suffix}"
    )
    assert found.status_code == 200, found.text
    return list(found.json()["starts_at"])


def book_ride(
    client: TestClient,
    sku: str,
    store: int,
    start: str,
    key: str,
    contact: str | None = "rider@example.test",
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, object]]:
    body: dict[str, object] = {
        "store_id": store,
        "starts_at": start,
        "service_revision": 1,
        "variant_id": variant_id(sku),
    }
    if contact is not None:
        body["contact"] = contact
    req_headers = (
        {**headers, "Idempotency-Key": key}
        if extra_headers is None
        else {**extra_headers, "Idempotency-Key": key}
    )
    res = client.post("/api/bookings/test-rides", headers=req_headers, json=body)
    data = res.json()
    return res.status_code, data


def make_due(key: str) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(next_run_at=func.clock_timestamp() - timedelta(seconds=5))
        )


def job_row(key: str) -> OutboxJob | None:
    with Session(database_engine()) as db:
        return db.get(OutboxJob, key)


@pytest.fixture
def isolated_mail() -> Iterator[FakeMailtrap]:
    engine = database_engine()
    saved: list[tuple[str, datetime]] = []
    with Session(engine) as db, db.begin():
        for job in db.scalars(
            select(OutboxJob).where(OutboxJob.status.in_(("pending", "leased")))
        ):
            saved.append((job.operation_key, job.next_run_at))
            job.next_run_at = func.clock_timestamp() + timedelta(days=365)
    adapter = FakeMailtrap()
    try:
        yield adapter
    finally:
        with Session(engine) as db, db.begin():
            for key, run_at in saved:
                db.execute(
                    update(OutboxJob)
                    .where(OutboxJob.operation_key == key)
                    .values(next_run_at=run_at)
                )


def test_booking_reschedule_cancel_never_touches_inventory(
    checkout_data: tuple[TestClient, str, list[int]],
    isolated_mail: FakeMailtrap,
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store)
    slots = starts(client, store, day)
    before = inventory_snapshot(store, sku)
    with Session(database_engine()) as db:
        holds_before = db.scalar(select(func.count()).select_from(Hold)) or 0
        moves_before = db.scalar(select(func.count()).select_from(StockMovement)) or 0

    start_guest(client)
    status, booking = book_ride(client, sku, store, slots[0], "inv-1")
    assert status == 201, booking
    assert inventory_snapshot(store, sku) == before
    assert booking["reminder_at"] is not None

    moved = client.post(
        f"/api/bookings/{booking['id']}/reschedule",
        headers=headers,
        json={"revision": booking["revision"], "starts_at": slots[4]},
    )
    assert moved.status_code == 200, moved.text
    assert inventory_snapshot(store, sku) == before

    cancelled = client.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=headers,
        json={"revision": moved.json()["revision"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["reminder_at"] is None
    assert inventory_snapshot(store, sku) == before

    with Session(database_engine()) as db:
        assert (db.scalar(select(func.count()).select_from(Hold)) or 0) == holds_before
        assert (
            db.scalar(select(func.count()).select_from(StockMovement)) or 0
        ) == moves_before


def test_concurrent_double_booking_and_security_guards(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store)
    slot = starts(client, store, day)[0]
    before = inventory_snapshot(store, sku)

    # Missing Origin is rejected and NUL contact fails validation.
    start_guest(client)
    bad_origin = client.post(
        "/api/bookings/test-rides",
        headers={"Idempotency-Key": "no-origin"},
        json={
            "store_id": store,
            "starts_at": slot,
            "service_revision": 1,
            "variant_id": variant_id(sku),
            "contact": "rider@example.test",
        },
    )
    assert bad_origin.status_code == 403
    nul_status, _ = book_ride(
        client, sku, store, slot, "nul-key", contact="a\x00b@x.com"
    )
    assert nul_status == 422

    # Two separate guests race for the exact same store/slot.
    barrier = Barrier(2)

    def attempt(idx: int) -> tuple[int, dict[str, object]]:
        with TestClient(
            app, base_url=origin, client=(f"race-{idx}-{sku}", 5000)
        ) as guest:
            start_guest(guest)
            barrier.wait(timeout=10)
            return book_ride(
                guest, sku, store, slot, f"race-key-{idx}", f"race{idx}@example.test"
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (1, 2)))
    statuses = sorted(code for code, _ in results)
    assert statuses == [201, 409], results
    conflict_body = next(body for code, body in results if code == 409)
    assert conflict_body["detail"] == {"code": "workshop_unavailable"}

    with Session(database_engine()) as db:
        count = db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(
                Booking.store_id == store,
                Booking.starts_at == datetime.fromisoformat(slot),
                Booking.state == "booked",
            )
        )
    assert count == 1
    assert inventory_snapshot(store, sku) == before

    # Overlapping 15-minute offset is also refused.
    overlap_slot = (datetime.fromisoformat(slot) + timedelta(minutes=15)).isoformat()
    code, body = book_ride(client, sku, store, overlap_slot, "overlap-1")
    assert code == 409 and body["detail"] == {"code": "workshop_unavailable"}


def test_reminder_lifecycle_reschedule_cancel_and_idempotency(
    checkout_data: tuple[TestClient, str, list[int]],
    isolated_mail: FakeMailtrap,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store, days_from_now=5)
    slots = starts(client, store, day)
    t1, t2 = slots[0], slots[4]

    start_guest(client)
    status, booking = book_ride(client, sku, store, t1, "rem-1", "RIDER@Example.test")
    assert status == 201, booking
    bid = UUID(str(booking["id"]))
    key1 = reminder_key(bid, 1)

    # Idempotency replay returns identical response including reminder_at.
    assert book_ride(client, sku, store, t1, "rem-1", "RIDER@Example.test") == (
        201,
        booking,
    )
    mismatch_code, _ = book_ride(client, sku, store, t2, "rem-1", "RIDER@Example.test")
    assert mismatch_code == 409

    # Queued job stores zero PII and is scheduled 24h before starts_at.
    j1 = job_row(key1)
    assert j1 is not None and j1.status == "pending"
    assert "rider" not in repr(j1.payload).lower()
    expected_run = datetime.fromisoformat(t1) - timedelta(hours=24)
    assert abs((j1.next_run_at - expected_run).total_seconds()) < 2
    assert booking["reminder_at"] == j1.next_run_at.isoformat().replace(
        "+00:00", "Z"
    ) or (datetime.fromisoformat(str(booking["reminder_at"])) == j1.next_run_at)

    # Calling queue_visit_reminder again is idempotent.
    with Session(database_engine()) as db, db.begin():
        b_row = db.get_one(Booking, bid)
        queue_visit_reminder(db, b_row, datetime.now(UTC))
        total_jobs = db.scalar(
            select(func.count())
            .select_from(OutboxJob)
            .where(
                OutboxJob.kind == reminder_mail_kind,
                OutboxJob.payload["booking_id"].astext == str(bid),
            )
        )
    assert total_jobs == 1

    # Not due yet -> worker sends nothing.
    engine = database_engine()
    assert not deliver_mail(engine, isolated_mail)
    assert isolated_mail.messages == []

    # Reschedule to t2 cancels rev-1 reminder and queues rev-2 reminder.
    moved = client.post(
        f"/api/bookings/{bid}/reschedule",
        headers=headers,
        json={"revision": 1, "starts_at": t2},
    )
    assert moved.status_code == 200, moved.text
    assert t1 in starts(client, store, day)
    assert t2 not in starts(client, store, day)

    j1_after = job_row(key1)
    assert j1_after is not None and j1_after.status == "cancelled"
    assert j1_after.lease_until is None

    # Defense in depth: even if the old rev-1 job were forced pending & due, it sends nothing.
    with Session(engine) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key1)
            .values(
                status="pending",
                next_run_at=func.clock_timestamp() - timedelta(minutes=1),
            )
        )
    assert deliver_mail(engine, isolated_mail)
    assert isolated_mail.messages == []
    assert job_row(key1).status == "done"  # type: ignore[union-attr]

    # Rev-2 reminder fires once when due with bilingual VI/EN content for t2.
    key2 = reminder_key(bid, 2)
    j2 = job_row(key2)
    assert j2 is not None and j2.status == "pending"
    make_due(key2)
    assert deliver_mail(engine, isolated_mail)
    assert len(isolated_mail.messages) == 1
    msg = isolated_mail.messages[0]
    assert msg.recipient == "rider@example.test"
    assert msg.purpose == reminder_mail_kind
    assert msg.link == f"{origin}/workshop/bookings/{bid}"
    assert msg.subject == "Nhắc lịch thử xe / Test ride reminder"
    assert msg.action == ("Quản lý lịch thử xe", "Manage test ride")
    assert msg.body.splitlines()[0].startswith("Giờ hẹn (giờ Việt Nam)")
    t2_local = datetime.fromisoformat(t2).astimezone(local_time)
    assert f"{t2_local:%H:%M}" in msg.body
    assert f"{t2_local:%d/%m/%Y}" in msg.body
    assert "giờ Việt Nam" in msg.body and "Vietnam time" in msg.body
    assert job_row(key2).status == "done"  # type: ignore[union-attr]
    fetched = client.get(f"/api/bookings/{bid}")
    assert fetched.status_code == 200 and fetched.json()["reminder_at"] is None

    # Running worker again sends zero duplicates.
    assert not deliver_mail(engine, isolated_mail)
    assert len(isolated_mail.messages) == 1

    # Moving a visit after delivery does not send another reminder.
    moved_back = client.post(
        f"/api/bookings/{bid}/reschedule",
        headers=headers,
        json={"revision": 2, "starts_at": t1},
    )
    assert moved_back.status_code == 200, moved_back.text
    key3 = reminder_key(bid, 3)
    assert job_row(key3) is None
    cancelled = client.post(
        f"/api/bookings/{bid}/cancel", headers=headers, json={"revision": 3}
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["reminder_at"] is None
    assert t1 in starts(client, store, day)
    assert not deliver_mail(engine, isolated_mail)
    assert len(isolated_mail.messages) == 1


@pytest.mark.parametrize(
    "outcome", ["send", "smtp", "crashed", "cancel", "erase_contact"]
)
def test_workshop_reminder_follows_visit(
    checkout_data: tuple[TestClient, str, list[int]],
    isolated_mail: FakeMailtrap,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store, intervals=[[0, 240]])
    first, _, moved_start, *_ = starts(client, store, day, "repair-assessment")
    start_guest(client)
    contact = f"{sku}@example.test"
    booked = client.post(
        "/api/bookings/assessments",
        headers={**headers, "Idempotency-Key": "workshop-reminder"},
        json={
            "store_id": store,
            "starts_at": first,
            "service_revision": 1,
            "contact": contact,
        },
    )
    assert booked.status_code == 201, booked.text
    bid = UUID(booked.json()["id"])
    previous_day = date.fromisoformat(day) - timedelta(days=1)
    assert datetime.fromisoformat(booked.json()["reminder_at"]).astimezone(
        local_time
    ) == datetime.combine(previous_day, datetime.min.time(), local_time)

    moved = client.post(
        f"/api/bookings/{bid}/reschedule",
        headers=headers,
        json={"revision": 1, "starts_at": moved_start},
    )
    assert moved.status_code == 200, moved.text
    assert datetime.fromisoformat(moved.json()["reminder_at"]) == (
        datetime.fromisoformat(moved_start) - timedelta(days=1)
    )
    old_job = job_row(reminder_key(bid, 1))
    assert old_job is not None and old_job.status == "cancelled"
    key = reminder_key(bid, 2)
    job = job_row(key)
    assert job is not None and contact not in repr(job.payload)
    assert job.kind == "remind_workshop"
    assert client.get(f"/api/bookings/{bid}").status_code == 200
    with TestClient(app, base_url=origin) as stranger:
        start_guest(stranger)
        refused = stranger.get(f"/api/bookings/{bid}")
        assert refused.status_code == 404
        assert refused.json() == {"detail": {"code": "booking_not_found"}}

    engine = database_engine()
    if outcome == "send":
        with Session(engine) as db:
            assert reminder_message(db, old_job, origin) is None
        migration = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
            "f_workshop_reminders"
        )
        assert migration is not None
        with (
            engine.begin() as connection,
            Operations.context(MigrationContext.configure(connection)),
        ):
            migration.module.downgrade()
            assert (
                connection.execute(
                    select(OutboxJob.kind).where(OutboxJob.operation_key == key)
                ).scalar_one()
                == "remind_test_ride"
            )
            migration.module.upgrade()
        migrated = job_row(key)
        assert migrated is not None and migrated.kind == "remind_workshop"
        assert migrated.status == job.status and migrated.next_run_at == job.next_run_at

    if outcome == "cancel":
        make_due(key)
        with Session(engine) as db, db.begin():
            db.get_one(Booking, bid, with_for_update=True)
            # The locked visit steps aside, so the mail behind it is not stopped.
            assert deliver_mail(engine, isolated_mail)
            assert not deliver_mail(engine, isolated_mail)
            assert isolated_mail.messages == []
        cancelled = client.post(
            f"/api/bookings/{bid}/cancel", headers=headers, json={"revision": 2}
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["reminder_at"] is None
        job = job_row(key)
        assert job is not None and job.status == "cancelled"
        # A stale job still refuses to send to the cancelled visit's contact.
        with Session(engine) as db, db.begin():
            db.get_one(OutboxJob, key).status = "pending"
        make_due(key)
        assert deliver_mail(engine, isolated_mail)
        assert isolated_mail.messages == []
        return

    make_due(key)
    if outcome == "erase_contact":
        with Session(engine) as db, db.begin():
            assessment = db.get_one(Assessment, bid)
            assessment.request_data = {**assessment.request_data, "contact": None}
        assert deliver_mail(engine, isolated_mail)
        assert isolated_mail.messages == []
        return

    if outcome == "smtp":
        adapter, server = smtp_server(monkeypatch)
        with Session(engine) as db, db.begin():
            assessment = db.get_one(Assessment, bid)
            assessment.request_data = {
                **assessment.request_data,
                "contact": f"{sku}@tori.internal",
            }
        assert deliver_mail(engine, adapter)
        server.getreply.assert_called_once()
        job = job_row(key)
        assert job is not None and job.status == "done"
        assert job.payload["smtp_attempt"] is True
        return
    if outcome == "crashed":
        # A worker died while submitting: neither a new time nor a retry sends again.
        with Session(engine) as db, db.begin():
            dead = db.get_one(OutboxJob, key)
            dead.status, dead.lease_generation = "leased", 1
            dead.lease_until = func.clock_timestamp() + timedelta(minutes=1)
            dead.payload = {**dead.payload, "smtp_attempt": True}
        again = client.post(
            f"/api/bookings/{bid}/reschedule",
            headers=headers,
            json={"revision": 2, "starts_at": first},
        )
        assert again.status_code == 200, again.text
        assert again.json()["reminder_at"] is None
        job = job_row(key)
        assert job is not None and job.status == "unknown"
        assert job_row(reminder_key(bid, 3)) is None
        return

    sending, release = Event(), Event()

    class BlockingMail(FakeMailtrap):
        def send(self, message: MailMessage) -> None:
            sending.set()
            assert release.wait(timeout=10)
            isolated_mail.send(message)

    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(deliver_mail, engine, BlockingMail())
        try:
            assert sending.wait(timeout=10)
            other = pool.submit(deliver_mail, engine, isolated_mail)
            assert other.result(timeout=10) is False
        finally:
            release.set()
        assert worker.result(timeout=10)
    (msg,) = isolated_mail.messages
    assert msg.purpose == "remind_workshop"
    assert msg.recipient == contact
    assert msg.link == f"{origin}/workshop/bookings/{bid}"
    assert msg.subject == "Lịch hẹn tại xưởng / Workshop appointment"
    _, plain = render_message(msg)
    html = render_mail_html(msg)
    when = f"{date.fromisoformat(day):%d/%m/%Y} · 00:30–01:00"
    for rendered in (plain, html):
        assert rendered.count(when) == 1
        assert "giờ Việt Nam" in rendered and "Vietnam time" in rendered
        assert "Dịch vụ" in rendered and "Service" in rendered
        assert "Cửa hàng" in rendered and "Store" in rendered
        assert (
            rendered.index(when)
            < rendered.index("Dịch vụ")
            < rendered.index("Cửa hàng")
            < rendered.index("Mở bằng trình duyệt đã dùng để đặt lịch.")
            < rendered.index("Xem lịch hẹn")
            < rendered.index("Dùng thiết bị khác?")
        )
        assert rendered.count(f"{origin}/support") == 1
        assert "The shop can help you reschedule or cancel." in rendered
    assert f"Xem lịch hẹn / View booking\n{msg.link}" in plain
    assert html.count('class="mail-action"') == 1
    assert f'href="{origin}/support"' in html
    assert 'Nhắn cửa hàng / <span lang="en">Message the store</span></a>' in html
    assert not deliver_mail(engine, isolated_mail)


def test_within_24h_reschedule_and_full_free_cap_availability(
    checkout_data: tuple[TestClient, str, list[int]],
    isolated_mail: FakeMailtrap,
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    day, slot1, slot2 = open_soon_day(store)

    # Book a test ride within 24h -> reminder scheduled immediately (next_run_at ~= now).
    start_guest(client)
    status, booking = book_ride(
        client, sku, store, slot1, "soon-1", "soon@example.test"
    )
    assert status == 201, booking
    bid = UUID(str(booking["id"]))
    key1 = reminder_key(bid, 1)
    assert job_row(key1).status == "pending"  # type: ignore[union-attr]

    # Fill the remaining 90 min of the 120-min free-visit cap without overlapping slot2.
    slot2_dt = datetime.fromisoformat(slot2)
    filler_starts = [
        (slot2_dt + timedelta(minutes=30)).isoformat(),
        (slot2_dt + timedelta(minutes=60)).isoformat(),
    ]
    fill_ids: list[str] = []
    with TestClient(app, base_url=origin, client=(f"filler-{sku}", 5000)) as filler:
        start_guest(filler)
        for idx, candidate in enumerate(filler_starts):
            code, filled_body = book_ride(
                filler, sku, store, candidate, f"fill-{idx}", "0901111222"
            )
            assert code == 201, filled_body
            fill_ids.append(str(filled_body["id"]))
        # Stranger cannot see owner's booking exclusion.
        stranger_slots = starts(filler, store, day, booking_id=str(bid))
        assert slot1 not in stranger_slots

        # Force 120 min total (our 30m + 60m filler + 30m repair-assessment); owner still sees slot2!
        with Session(database_engine()) as db, db.begin():
            b_time = slot2_dt + timedelta(minutes=90)
            db.add(
                Booking(
                    id=uuid4(),
                    order_id=None,
                    cart_service_id=None,
                    service_code="repair-assessment",
                    service_revision=1,
                    name="Repair Assessment",
                    store_id=store,
                    day=date.fromisoformat(day),
                    starts_at=b_time,
                    ends_at=b_time + timedelta(minutes=30),
                    state="booked",
                    revision=1,
                    gross_minor=0,
                    discount_minor=0,
                    net_minor=0,
                    policy={"move_hours": 24, "no_show_fee_minor": 0},
                )
            )
            # Ensure assessment row is linked so free_room counts it.
            latest_booking = db.scalar(
                select(Booking.id).where(
                    Booking.store_id == store, Booking.starts_at == b_time
                )
            )
            assert latest_booking is not None
            db.add(
                Assessment(
                    booking_id=latest_booking,
                    principal=uuid4(),
                    request_key="cap-fill",
                    request_data={"contact": "0909999999"},
                    response_data={},
                )
            )

        # At the exact 120m cap, anonymous/stranger sees no slots while owner sees slot2 (not slot1).
        assert starts(filler, store, day) == []
        assert starts(filler, store, day, booking_id=str(bid)) == []
        owner_slots = starts(client, store, day, booking_id=str(bid))
        assert slot1 not in owner_slots
        assert slot2 in owner_slots

        # Customer can reschedule their test ride even though it starts within 24 hours.
        moved = client.post(
            f"/api/bookings/{bid}/reschedule",
            headers=headers,
            json={"revision": 1, "starts_at": slot2},
        )
        assert moved.status_code == 200, moved.text
        assert job_row(key1).status == "cancelled"  # type: ignore[union-attr]
        assert job_row(reminder_key(bid, 2)).status == "pending"  # type: ignore[union-attr]

        # Free one filler slot so customer can book a repair-assessment inside 24h and verify guards.
        freed = filler.post(
            f"/api/bookings/{fill_ids[1]}/cancel",
            headers=headers,
            json={"revision": 1},
        )
        assert freed.status_code == 200, freed.text
    assessment_res = client.post(
        "/api/bookings/assessments",
        headers={**headers, "Idempotency-Key": "ra-soon"},
        json={
            "store_id": store,
            "starts_at": slot1,
            "service_revision": 1,
            "contact": "0901234567",
        },
    )
    assert assessment_res.status_code == 201, assessment_res.text
    ra = assessment_res.json()
    # Passing a repair-assessment booking_id for service=test-ride does not exclude it.
    assert slot1 not in starts(
        client, store, day, service="test-ride", booking_id=ra["id"]
    )
    refused = client.post(
        f"/api/bookings/{ra['id']}/reschedule",
        headers=headers,
        json={"revision": ra["revision"], "starts_at": filler_starts[1]},
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == {"code": "staff_reschedule_required"}


def test_phone_guest_demo_email_staff_actions_and_throttle(
    checkout_data: tuple[TestClient, str, list[int]],
    isolated_mail: FakeMailtrap,
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store, days_from_now=7, intervals=[[480, 840]])
    slots = starts(client, store, day)

    # Phone-only guest gets no reminder job.
    start_guest(client)
    code, phone_booking = book_ride(
        client, sku, store, slots[0], "phone-1", "0901234567"
    )
    assert code == 201
    assert phone_booking["reminder_at"] is None
    assert job_row(reminder_key(UUID(str(phone_booking["id"])), 1)) is None

    # Demo-activity email gets no reminder job.
    code, demo_booking = book_ride(
        client, sku, store, slots[4], "demo-1", "rider@demo-activity.test"
    )
    assert code == 201
    assert demo_booking["reminder_at"] is None
    assert job_row(reminder_key(UUID(str(demo_booking["id"])), 1)) is None

    # Staff check-in cancels a pending reminder; also test staff cancel.
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, store)
        with TestClient(app, base_url=origin, client=(f"g2-{sku}", 5000)) as g2:
            start_guest(g2)
            c1, b1 = book_ride(g2, sku, store, slots[8], "st-1", "staff1@example.test")
            assert c1 == 201
            b1_id = UUID(str(b1["id"]))
            checked = desk.post(
                f"/api/admin/bookings/{b1_id}/check-in",
                headers=headers,
                json={"revision": 1},
            )
            assert checked.status_code == 200
            assert job_row(reminder_key(b1_id, 1)).status == "cancelled"  # type: ignore[union-attr]

            # Complete on checked_in booking runs cleanly through reminder cancellation branch.
            done = desk.post(
                f"/api/admin/bookings/{b1_id}/complete",
                headers=headers,
                json={"revision": 2},
            )
            assert done.status_code == 200

            c2, b2 = book_ride(g2, sku, store, slots[12], "st-2", "staff2@example.test")
            assert c2 == 201
            b2_id = UUID(str(b2["id"]))
            k2 = reminder_key(b2_id, 1)
            # Test MailThrottled bounded by booking.starts_at (retries while before starts_at, fails after).
            with Session(database_engine()) as db, db.begin():
                job = db.get_one(OutboxJob, k2)
                job.status = "leased"
                job.lease_generation = 1
                db.flush()
                record_send(db, k2, 1, MailThrottled(timedelta(minutes=5)))
            assert job_row(k2).status == "pending"  # type: ignore[union-attr]
            with Session(database_engine()) as db, db.begin():
                job = db.get_one(OutboxJob, k2)
                job.status = "leased"
                job.lease_generation = 2
                db.flush()
                record_send(
                    db,
                    k2,
                    2,
                    MailThrottled(
                        (datetime.fromisoformat(slots[12]) - datetime.now(UTC))
                        + timedelta(hours=1)
                    ),
                )
            assert job_row(k2).status == "failed"  # type: ignore[union-attr]

            # Staff cancel also cancels pending reminder.
            g3_day = open_day(store, days_from_now=9)
            with TestClient(app, base_url=origin, client=(f"g3-{sku}", 5000)) as g3:
                start_guest(g3)
                g3_slot = starts(g3, store, g3_day)[0]
                c3, b3 = book_ride(
                    g3, sku, store, g3_slot, "st-3", "staff3@example.test"
                )
                assert c3 == 201, b3
                b3_id = UUID(str(b3["id"]))
                # Re-verify staff can cancel it
                cancelled = desk.post(
                    f"/api/admin/bookings/{b3_id}/cancel",
                    headers=headers,
                    json={"revision": 1},
                )
                assert cancelled.status_code == 200
                assert job_row(reminder_key(b3_id, 1)).status == "cancelled"  # type: ignore[union-attr]


def test_account_me_test_rides_export_and_deletion(
    shop: Shop,
    isolated_mail: FakeMailtrap,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    buyer, admin, sku, stores = shop
    store = stores[0]
    day = open_day(store, days_from_now=10)
    slots = starts(buyer, store, day)

    # Unauthenticated and staff calls to /api/me/test-rides are refused.
    with TestClient(app, base_url=origin) as anon:
        res = anon.get("/api/me/test-rides")
        assert res.status_code == 401
        assert res.headers["Cache-Control"] == "no-store"
    assert admin.get("/api/me/test-rides").status_code == 401

    # Customer books without contact (uses account email) and sees it in /api/me/test-rides.
    code, ride = book_ride(buyer, sku, store, slots[0], "me-1", contact=None)
    assert code == 201, ride
    assert ride["reminder_at"] is not None
    ride_id = UUID(str(ride["id"]))
    rkey = reminder_key(ride_id, 1)

    # Phone contact on signed-in customer still falls back to account email.
    code2, ride2 = book_ride(buyer, sku, store, slots[4], "me-2", contact="0908887777")
    assert code2 == 201, ride2
    assert ride2["reminder_at"] is not None
    ride2_id = UUID(str(ride2["id"]))
    assert (
        buyer.post(
            f"/api/bookings/{ride2_id}/cancel", headers=headers, json={"revision": 1}
        ).status_code
        == 200
    )

    # Another customer cannot see buyer's test rides.
    with TestClient(app, base_url=origin, client=(f"other-cust-{sku}", 5000)) as other:
        sign_in(other, email=f"other-{sku}@example.test")
        other_list = other.get("/api/me/test-rides")
        assert other_list.status_code == 200
        assert other_list.json() == []

    mine = buyer.get("/api/me/test-rides")
    assert mine.status_code == 200
    assert mine.headers["Cache-Control"] == "no-store"
    assert [row["id"] for row in mine.json()] == [str(ride2_id), str(ride_id)]

    # Export includes test ride with visit details.
    exported = buyer.post("/api/me/export", headers=headers)
    assert exported.status_code == 200, exported.text
    exported_rides = [b for b in exported.json()["bookings"] if b["id"] == str(ride_id)]
    assert len(exported_rides) == 1
    assert exported_rides[0]["visit"]["sku"] == sku
    assert exported_rides[0]["visit"]["size"] == "M"

    # Active booked test ride blocks account deletion.
    owner_id = buyer_id(sku)
    req = buyer.post("/api/me/deletion", headers=headers)
    assert req.status_code == 200, req.text
    with Session(database_engine()) as db:
        deletion_id = db.scalar(
            select(AccountDeletion.id).where(AccountDeletion.user_id == owner_id)
        )
    assert deletion_id is not None
    blocked = admin.post(
        f"/api/admin/account-deletions/{deletion_id}/confirm", headers=headers
    )
    assert blocked.status_code == 409
    assert "workshop" in blocked.json()["detail"]["reasons"]

    # Cancel ride, then confirm deletion (even if a pending reminder row somehow lingered).
    cancel_res = buyer.post(
        f"/api/bookings/{ride_id}/cancel", headers=headers, json={"revision": 1}
    )
    assert cancel_res.status_code == 200
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == rkey)
            .values(
                status="pending",
                next_run_at=func.clock_timestamp() - timedelta(minutes=1),
            )
        )
    buyer_email = str(buyer.get("/api/me").json()["email"]).lower()
    confirmed = admin.post(
        f"/api/admin/account-deletions/{deletion_id}/confirm", headers=headers
    )
    assert confirmed.status_code == 204, confirmed.text
    assert job_row(rkey).status == "cancelled"  # type: ignore[union-attr]
    with Session(database_engine()) as db:
        for payload in db.scalars(select(OutboxJob.payload)):
            assert buyer_email not in repr(payload).lower()
    # Drain any orphaned send_mail_proof job from deletion request; nothing should be sent.
    while deliver_mail(database_engine(), isolated_mail):
        pass
    assert isolated_mail.messages == []
    # Even if the cancelled reminder were forced back to pending & due, erasure prevents sending.
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == rkey)
            .values(
                status="pending",
                next_run_at=func.clock_timestamp() - timedelta(minutes=1),
            )
        )
    while deliver_mail(database_engine(), isolated_mail):
        pass
    assert isolated_mail.messages == []


def test_reminder_helper_edge_cases(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    # valid_email_address edge cases
    assert valid_email_address("USER@Example.COM") == "user@example.com"
    assert valid_email_address("no-at-sign") is None
    assert valid_email_address("a" * 250 + "@example.com") is None
    assert valid_email_address('bad"quote@example.com') is None
    assert valid_email_address("bad@domain") is None
    assert valid_email_address("bad@domain.") is None
    assert valid_email_address("bad\x00@example.com") is None
    assert valid_email_address("bad space@example.com") is None
    assert valid_email_address(f"a@{'b' * 64}.com") is None
    assert valid_email_address("bad@example.com\u034f.") is None
    assert valid_email_address("bad@example.com.\u034f") is None

    engine = database_engine()
    with Session(engine) as db:
        assert cancel_visit_reminders(db, []) == 0

    client, sku, stores = checkout_data
    store = stores[0]
    day = open_day(store, days_from_now=12)
    slot = starts(client, store, day)[0]
    start_guest(client)
    code, booking = book_ride(client, sku, store, slot, "edge-1", "edge@example.test")
    assert code == 201
    bid = UUID(str(booking["id"]))
    key = reminder_key(bid, 1)

    with Session(engine) as db, db.begin():
        b = db.get_one(Booking, bid)
        j = db.get_one(OutboxJob, key)
        now = database_time(db)

        # A past or non-booked visit cannot be reminded.
        assert queue_visit_reminder(db, b, b.starts_at + timedelta(minutes=1)) is None
        b.state = "checked_in"
        assert queue_visit_reminder(db, b, now) is None
        assert reminder_message(db, j, origin) is None
        b.state = "booked"

        # Mismatched starts_at in payload returns None.
        old_payload = dict(j.payload)
        j.payload = {
            **old_payload,
            "starts_at": (b.starts_at + timedelta(hours=1)).isoformat(),
        }
        assert reminder_message(db, j, origin) is None
        j.payload = old_payload

        # Empty visit policy uses fallback label without size/finish.
        old_policy = dict(b.policy)
        b.policy = {"move_hours": 0, "no_show_fee_minor": 0}
        msg = reminder_message(db, j, origin)
        assert (
            msg is not None
            and "xe đạp Tori" in msg.body
            and "a Tori bicycle" in msg.body
        )
        b.policy = old_policy

        # Invalid email in Assessment.request_data returns None (no fallback for guest).
        assessment = db.get_one(Assessment, bid)
        old_req = dict(assessment.request_data)
        assessment.request_data = {**old_req, "contact": "bad@domain"}
        assert reminder_recipient(db, b) is None
        assert queue_visit_reminder(db, b, now) is None
        assert reminder_message(db, j, origin) is None
        assessment.request_data = old_req

        # Missing assessment returns None.
        fake_booking = Booking(
            id=uuid4(),
            service_code="test-ride",
            service_revision=1,
            name="Test Ride",
            store_id=store,
            day=b.day,
            starts_at=b.starts_at,
            ends_at=b.ends_at,
            state="booked",
            revision=1,
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
            policy={},
        )
        assert reminder_recipient(db, fake_booking) is None

        # Missing store guard in reminder_message.
        missing_store_job = OutboxJob(
            operation_key=f"tmp:{uuid4()}",
            kind=reminder_mail_kind,
            payload=old_payload,
        )
        real_get = db.get

        def fake_get(entity: object, ident: object, **kw: object) -> object:
            if entity is Store:
                return None
            return real_get(entity, ident, **kw)  # type: ignore[arg-type]

        db.get = fake_get  # type: ignore[method-assign,assignment]
        try:
            assert reminder_message(db, missing_store_job, origin) is None
        finally:
            db.get = real_get  # type: ignore[method-assign]

        # Throttled when booking is missing gives up at now.
        ghost_key = f"{reminder_mail_kind}:{uuid4()}:1"
        db.add(
            OutboxJob(
                operation_key=ghost_key,
                kind=reminder_mail_kind,
                payload={"booking_id": str(uuid4()), "revision": 1, "starts_at": slot},
                status="leased",
                lease_generation=1,
            )
        )
        db.flush()
        record_send(db, ghost_key, 1, MailThrottled(timedelta(minutes=5)))
        assert db.get_one(OutboxJob, ghost_key).status == "failed"
        db.execute(delete(OutboxJob).where(OutboxJob.operation_key == ghost_key))


def test_a_customer_moves_one_test_ride_three_times_and_staff_move_it_after(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    slots = starts(client, store, open_day(store))
    start_guest(client)
    status, booking = book_ride(client, sku, store, slots[0], "limit-1")
    assert status == 201, booking
    path = f"/bookings/{booking['id']}/reschedule"

    def move(who: TestClient, area: str, revision: int, slot: str) -> tuple[int, str]:
        done = who.post(
            f"{area}{path}",
            headers=headers,
            json={"revision": revision, "starts_at": slot},
        )
        return done.status_code, done.json().get("detail", {}).get("code", "")

    with TestClient(app, base_url=origin, client=(f"move-{sku}", 5000)) as desk:
        staff_login(desk, store)
        # A move by staff does not use up one of the customer's.
        assert move(desk, "/api/admin", 1, slots[2]) == (200, "")
        for revision, slot in ((2, slots[4]), (3, slots[0]), (4, slots[2])):
            assert move(client, "/api", revision, slot) == (200, "")
        assert move(client, "/api", 5, slots[4]) == (409, "test_ride_move_limit")
        kept = client.get(f"/api/bookings/{booking['id']}").json()
        assert kept["revision"] == 5
        assert datetime.fromisoformat(kept["starts_at"]) == datetime.fromisoformat(
            slots[2]
        )
        key = reminder_key(UUID(str(booking["id"])), 5)
        assert job_row(key).status == "pending"  # type: ignore[union-attr]
        assert move(desk, "/api/admin", 5, slots[4]) == (200, "")
        cancelled = client.post(
            f"/api/bookings/{booking['id']}/cancel",
            headers=headers,
            json={"revision": 6},
        )
        assert cancelled.status_code == 200, cancelled.text


def test_reminders_to_one_inbox_are_counted_and_a_waiting_one_moves_along(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, sku, stores = checkout_data
    store = stores[0]
    window = half_hour()
    monkeypatch.setattr("tori.account_mail.half_hour", lambda: window)
    slots = starts(client, store, open_day(store))
    inbox = f"{sku}@example.test"

    def use_up() -> None:
        with Session(database_engine()) as db, db.begin():
            while recipient_allowed(db, inbox, "test_ride"):
                pass

    # The first rides to the inbox are reminded, the next one is booked without.
    for number in range(mails_per_recipient + 1):
        with TestClient(
            app, base_url=origin, client=(f"cap-{number}-{sku}", 5000)
        ) as guest:
            start_guest(guest)
            code, ride = book_ride(
                guest, sku, store, slots[0], "cap", f"{sku}+{number}@example.test"
            )
            assert code == 201, ride
            assert (ride["reminder_at"] is not None) == (number < mails_per_recipient)
            done = guest.post(
                f"/api/bookings/{ride['id']}/cancel",
                headers=headers,
                json={"revision": 1},
            )
            assert done.status_code == 200, done.text
    assert f"booking={ride['id']}" in caplog.text and sku not in caplog.text

    start_guest(client)
    code, booking = book_ride(client, sku, store, slots[0], "cap", inbox)
    assert code == 201 and booking["reminder_at"] is None, booking
    path = f"/bookings/{booking['id']}/reschedule"

    def move(who: TestClient, area: str, revision: int, slot: str) -> OutboxJob | None:
        moved = who.post(
            f"{area}{path}",
            headers=headers,
            json={"revision": revision, "starts_at": slot},
        )
        assert moved.status_code == 200, moved.text
        job = job_row(reminder_key(UUID(str(booking["id"])), revision + 1))
        assert (moved.json()["reminder_at"] is None) == (job is None)
        return job

    with TestClient(app, base_url=origin, client=(f"cap-{sku}", 5000)) as desk:
        staff_login(desk, store)
        use_up()  # The login helper clears every count.
        assert move(client, "/api", 1, slots[2]) is None
        assert move(desk, "/api/admin", 2, slots[4]) is None
        # Half an hour later there is room again.
        window += timedelta(minutes=30)
        assert move(client, "/api", 3, slots[0]) is not None
        # A reminder that still waits follows the ride, whatever else was counted.
        use_up()
        waiting = move(client, "/api", 4, slots[2])
        assert waiting is not None and waiting.status == "pending"
        # After it was sent, or while it is being sent, the next one counts.
        for revision, status, slot in ((5, "done", slots[4]), (6, "leased", slots[0])):
            with Session(database_engine()) as db, db.begin():
                queued = db.get(OutboxJob, reminder_key(UUID(str(booking["id"])), 5))
                assert queued is not None
                queued.status = status
            assert move(desk, "/api/admin", revision, slot) is None
        # Links to sign in or to an order are counted on their own.
        with Session(database_engine()) as db:
            assert recipient_allowed(db, inbox)
        cancelled = client.post(
            f"/api/bookings/{booking['id']}/cancel",
            headers=headers,
            json={"revision": 7},
        )
        assert cancelled.status_code == 200, cancelled.text


def test_only_a_guest_is_told_where_the_link_opens(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    store = stores[0]
    slots = starts(buyer, store, open_day(store))

    def body(client: TestClient, slot: str) -> str:
        status, booking = book_ride(client, sku, store, slot, "where-1")
        assert status == 201, booking
        job = job_row(reminder_key(UUID(str(booking["id"])), 1))
        assert job is not None
        with Session(database_engine()) as db:
            message = reminder_message(db, job, origin)
        assert message is not None
        return render_message(message)[1]

    with TestClient(app, base_url=origin, client=(f"where-{sku}", 5000)) as guest:
        start_guest(guest)
        told = body(guest, slots[0])
    assert "Mở bằng trình duyệt đã dùng để đặt lịch." in told
    assert "Open in the browser you booked with." in told
    assert told.count(f"{origin}/support") == 1
    assert "Open in the browser you booked with." not in body(buyer, slots[2])
