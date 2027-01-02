"""Order mails are checked again when prepared, so late ones are not sent."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, update
from sqlalchemy.orm import Session
from test_checkout import (
    headers,
    order_mails,
    origin,
    pay_request,
    pickup_slot,
    purposes,
    staff_login,
)

from tori.account_mail import mails_per_recipient, recipient_allowed
from tori.auth import half_hour
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Checkout,
    GuestSession,
    Order,
    OutboxJob,
    Quote,
    Shipment,
)
from tori.orders import decide_capture

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


@pytest.fixture
def mailed_order(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[UUID, UUID]]:
    monkeypatch.setenv("APP_ORIGIN", origin)
    guest_id, checkout_id, quote_id, order_id, shipment_id = (uuid4() for _ in range(5))
    later = datetime.now(UTC) + timedelta(days=1)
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
            snapshot={
                "contact": {"email": "buyer@example.test"},
                "request": {"locale": "en"},
            },
        ),
        Shipment(
            id=shipment_id,
            order_id=order_id,
            store_id=1,
            status="shipped",
            promised_on=later.date(),
            coverage_revision=1,
            fee_vnd=0,
        ),
    ]
    with Session(database_engine()) as db, db.begin():
        for row in rows:
            db.add(row)
            db.flush()
    try:
        yield order_id, shipment_id
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(OutboxJob).where(OutboxJob.order_id == order_id))
            db.execute(delete(Shipment).where(Shipment.order_id == order_id))
            db.execute(delete(Order).where(Order.id == order_id))
            db.execute(delete(Quote).where(Quote.id == quote_id))
            db.execute(delete(Checkout).where(Checkout.id == checkout_id))
            db.execute(delete(GuestSession).where(GuestSession.id == guest_id))


def queue_job(order_id: UUID, kind: str, age: timedelta, **payload: Any) -> str:
    key = f"{kind}:{order_id}"
    with Session(database_engine()) as db, db.begin():
        db.add(
            OutboxJob(operation_key=key, kind=kind, order_id=order_id, payload=payload)
        )
        db.flush()
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.operation_key == key)
            .values(next_run_at=func.clock_timestamp() - age)
        )
    return key


def status(key: str) -> str:
    with Session(database_engine()) as db:
        job = db.get(OutboxJob, key)
        assert job is not None
        return job.status


@pytest.mark.parametrize("kind", ["invite_pickup", "notify_shipped"])
def test_old_waiting_jobs_are_closed_without_mail(
    mailed_order: tuple[UUID, UUID], kind: str
) -> None:
    order_id, shipment_id = mailed_order
    payload: dict[str, Any] = {"shipment_id": str(shipment_id), "evidence_id": 1}
    key = queue_job(order_id, kind, timedelta(hours=25), **payload)
    assert order_mails(order_id) == []
    assert status(key) == "done"


def test_a_late_safety_warning_is_still_sent(mailed_order: tuple[UUID, UUID]) -> None:
    order_id, _ = mailed_order
    with Session(database_engine()) as db, db.begin():
        db.get_one(Order, order_id).abandoned = True
    queue_job(order_id, "notify_fit_withdrawal", timedelta(hours=25), evidence_id=1)
    assert len(order_mails(order_id)) == 1


@pytest.mark.parametrize(
    "locale, subject, body",
    [
        (
            "vi",
            "Hàng đã sẵn sàng để nhận",
            ("Chọn hoặc kiểm tra giờ nhận trong đơn hàng."),
        ),
        (
            "en",
            "Ready for pickup",
            ("Choose or check your pickup time in the order."),
        ),
    ],
)
def test_pickup_mail_promises_only_that_the_goods_are_there(
    mailed_order: tuple[UUID, UUID], locale: str, subject: str, body: str
) -> None:
    """A transfer sends it too, while the workshop may still work on the goods."""
    order_id, _ = mailed_order
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        order.snapshot = {**order.snapshot, "request": {"locale": locale}}
    queue_job(order_id, "invite_pickup", timedelta(minutes=1))
    [message] = order_mails(order_id)
    assert message.subject == subject
    assert message.body.splitlines()[-1] == body
    assert str(order_id)[:8].upper() in message.body
    assert message.action == ("Xem giờ nhận hàng", "View pickup times")


def test_shipped_mail_follows_the_order_language(
    mailed_order: tuple[UUID, UUID],
) -> None:
    order_id, shipment_id = mailed_order
    queue_job(
        order_id, "notify_shipped", timedelta(hours=23), shipment_id=str(shipment_id)
    )
    [message] = order_mails(order_id)
    assert message.subject == "One parcel is on its way"
    assert message.recipient == "buyer@example.test"
    assert "Estimated delivery" in message.body
    assert "Tracking number" not in message.body
    assert message.action[1] == "Track order"


@pytest.mark.parametrize(
    "kind, shipment_status, subject",
    [
        ("notify_shipped", "shipped", "Một kiện hàng đang được giao"),
        ("notify_delivered", "delivered", "Đã giao một kiện hàng"),
    ],
)
def test_parcel_mail_speaks_of_one_parcel_not_of_the_order(
    mailed_order: tuple[UUID, UUID], kind: str, shipment_status: str, subject: str
) -> None:
    """Another parcel of the order can still be in the store."""
    order_id, shipment_id = mailed_order
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        order.snapshot = {**order.snapshot, "request": {"locale": "vi"}}
        db.get_one(Shipment, shipment_id).status = shipment_status
    queue_job(order_id, kind, timedelta(minutes=1), shipment_id=str(shipment_id))
    [message] = order_mails(order_id)
    assert message.subject == subject


@pytest.mark.parametrize(
    "order_state, shipment_status",
    [("kept", "delivered"), ("kept", "returning"), ("closed", "shipped")],
)
def test_overtaken_shipment_mail_is_not_sent(
    mailed_order: tuple[UUID, UUID], order_state: str, shipment_status: str
) -> None:
    order_id, shipment_id = mailed_order
    with Session(database_engine()) as db, db.begin():
        db.execute(update(Order).where(Order.id == order_id).values(state=order_state))
        db.execute(
            update(Shipment)
            .where(Shipment.id == shipment_id)
            .values(status=shipment_status)
        )
    key = queue_job(
        order_id, "notify_shipped", timedelta(), shipment_id=str(shipment_id)
    )
    assert order_mails(order_id) == []
    assert status(key) == "done"


@pytest.mark.parametrize("then", ["cancel", "collect"])
def test_overtaken_ready_mail_is_not_sent(
    checkout_data: tuple[TestClient, str, list[int]], then: str
) -> None:
    client, sku, stores = checkout_data
    # Two units from two stores: one has to be transferred before pickup.
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "pickup"}, json=body
    )
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"{then}-{sku}", 13_000_250, "VND") == "sale"
        )
    path = f"/api/orders/{order_id}"
    transfer = client.get(path).json()["transfers"][0]["id"]
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        for action in ("dispatch", "receive"):
            moved = admin.post(
                f"/api/admin/orders/{order_id}/transfers/{transfer}/{action}",
                headers=headers,
            )
            assert moved.status_code == 200, moved.text
        revision = client.get(path).json()["revision"]
        if then == "cancel":
            done = client.post(
                f"{path}/cancel",
                headers={**headers, "Idempotency-Key": "cancel"},
                json={"revision": revision},
            )
        else:
            booked = client.post(
                f"{path}/appointments",
                headers=headers,
                json={"slot_id": pickup_slot(stores[0]), "revision": revision},
            )
            assert booked.status_code == 200, booked.text
            done = admin.post(f"/api/admin/orders/{order_id}/collect", headers=headers)
        assert done.status_code == 200, done.text
    # The page of a cancelled order says so: no mail may still call it confirmed.
    assert purposes(order_id) == ([] if then == "cancel" else ["confirm_order"])


def test_a_card_capture_confirms_past_the_inbox_cap(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, sku, stores = checkout_data
    # One window for the whole test, also across a :00 or :30 boundary.
    window = half_hour()
    monkeypatch.setattr("tori.account_mail.half_hour", lambda: window)
    email = f"{sku}@example.test"
    body = {
        **pay_request(
            client,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        ),
        "email": email,
    }
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "capped"}, json=body
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        for _ in range(mails_per_recipient):
            assert recipient_allowed(db, email, f"order_mail:{order.principal}")
        total = order.total_minor
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, f"capped-{sku}", total, "VND") == "sale"
    # A paid order always confirms: the cap is for orders that cost nothing to place.
    assert purposes(order_id) == ["confirm_order"]
