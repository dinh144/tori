from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from test_cash import sign_in
from test_checkout import origin, staff_login
from test_rewards import buyer_id, past_order

from tori.db import database_engine
from tori.main import app
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    Order,
    OrderLine,
    OrderUnit,
    RepairLine,
    RepairQuote,
    RepairStockMovement,
    Variant,
    WorkshopDay,
)
from tori.rates import local_time

needs_database = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
CheckoutData = tuple[TestClient, str, list[int]]

path = "/api/me/service-history"
# UTC is still January 1, but at the shop it is already January 2.
closed_at = datetime(2026, 1, 1, 18, 30, tzinfo=UTC)


def booking(
    db: Session,
    store: int,
    service: str,
    *,
    order: UUID | None = None,
    at: datetime = closed_at,
    state: str = "completed",
) -> Booking:
    day = at.astimezone(local_time).date()
    if db.get(WorkshopDay, (store, day)) is None:
        db.add(WorkshopDay(store_id=store, day=day, intervals=[]))
        db.flush()
    row = Booking(
        id=uuid4(),
        order_id=order,
        service_code=service,
        service_revision=1,
        name="Repair" if service == "repair-assessment" else service,
        store_id=store,
        day=day,
        starts_at=at - timedelta(minutes=30),
        ends_at=at,
        state=state,
        reason="Internal booking note",
        policy={"staff_name": "Private Staff Name"},
        completed_at=at if state == "completed" else None,
        gross_minor=0,
        discount_minor=0,
        net_minor=0,
    )
    db.add(row)
    db.flush()
    return row


def finished_repair(
    db: Session, store: int, owner: UUID, author: UUID, variant: int
) -> UUID:
    intake = booking(db, store, "repair-assessment")
    work = booking(db, store, "repair-assessment")
    work.reason = "finished"
    db.add(
        Assessment(
            booking_id=intake.id,
            principal=owner,
            request_key=uuid4().hex,
            request_data={"note": "Internal intake note"},
            response_data={},
            events=[{"staff": "Private Staff Name"}],
        )
    )
    db.flush()
    db.add(
        RepairQuote(
            assessment_id=intake.id,
            version=1,
            author_id=author,
            issued_at=closed_at,
            reason="Front brake rubs",
            decision="accepted",
            work_booking_id=work.id,
        )
    )
    db.flush()
    db.add_all(
        RepairLine(assessment_id=intake.id, version=1, ordinal=ordinal, scope=scope)
        for ordinal, scope in enumerate(
            [
                {
                    "kind": "labour",
                    "description": "Adjust front brake",
                    "amount_vnd": 0,
                },
                {
                    "kind": "part",
                    "description": "Brake cable",
                    "amount_vnd": 0,
                    "part": {"variant_id": variant, "lot": "unverified", "quantity": 2},
                },
            ]
        )
    )
    db.add(
        RepairStockMovement(
            assessment_id=intake.id,
            version=1,
            operation="release",
            store_id=store,
            variant_id=variant,
            lot="unverified",
            physical_delta=-1,
            held_delta=-2,
            actor_id=author,
            recorded_at=closed_at,
        )
    )
    return work.id


def test_service_history_refuses_signed_out_visitors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    with TestClient(app, base_url=origin) as client:
        response = client.get(path)
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "customer_session_required"}}
    assert response.headers["cache-control"] == "no-store"


@needs_database
def test_service_history_refuses_staff_sessions(checkout_data: CheckoutData) -> None:
    client, _, [store, _] = checkout_data
    staff_login(client, store)
    response = client.get(path)
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "customer_session_required"}}


@needs_database
def test_history_groups_owned_jobs_and_only_shows_customer_fields(
    checkout_data: CheckoutData,
) -> None:
    client, sku, [store, _] = checkout_data
    sign_in(client, email=f"{sku}@example.test")
    owner = buyer_id(sku)
    order_id = past_order(owner)
    with TestClient(app, base_url=origin, client=(f"staff-{sku}", 5000)) as staff:
        author = staff_login(staff, store)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Order, order_id).state = "kept"
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        line = OrderLine(
            order_id=order_id,
            variant_id=variant.id,
            sku=sku,
            name="City bike",
            options={},
            quantity=1,
            unit_minor=0,
        )
        db.add(line)
        db.flush()
        unit = OrderUnit(
            line_id=line.id,
            ordinal=1,
            source_store_id=store,
            pickup_store_id=store,
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
        )
        db.add(unit)
        db.flush()
        bike_id = str(unit.id)
        regular = booking(db, store, "quick-check", order=order_id)
        regular_id = str(regular.id)
        db.add(BookingUnit(booking_id=regular.id, unit_id=unit.id))
        free = booking(
            db,
            store,
            "first-year-service",
            order=order_id,
            at=closed_at + timedelta(minutes=1),
        )
        free.policy = {"visit": {"unit_id": bike_id}}
        free_id = str(free.id)
        repair_id = str(finished_repair(db, store, owner, author, variant.id))
        booking(db, store, "quick-check", order=order_id, state="booked")
        booking(db, store, "test-ride", order=order_id)

    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    bike, unlinked = response.json()
    assert bike["bike_id"] == bike_id
    assert bike["bike_name"] == "City bike"
    assert [job["id"] for job in bike["jobs"]] == [free_id, regular_id]
    assert unlinked["bike_id"] is None
    assert unlinked["bike_name"] is None
    [repair] = unlinked["jobs"]
    assert repair["id"] == repair_id
    assert repair["completed_on"] == "2026-01-02"
    assert repair["service"] == {"en": "Repair", "vi": "Sửa xe"}
    assert repair["work"] == ["Adjust front brake"]
    assert repair["parts"] == [{"name": "Brake cable", "quantity": 1}]
    assert repair["note"] == "Front brake rubs"
    for group in (bike, unlinked):
        for job in group["jobs"]:
            assert set(job) == {
                "id",
                "completed_on",
                "service",
                "store",
                "work",
                "parts",
                "note",
            }
    for private in (
        "Internal booking note",
        "Internal intake note",
        "Private Staff Name",
        str(author),
    ):
        assert private not in response.text

    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        sign_in(other)
        refused = other.get(path)
        assert refused.status_code == 200, refused.text
        assert refused.json() == []


@needs_database
def test_history_is_bounded_and_queries_do_not_grow_per_job(
    checkout_data: CheckoutData,
) -> None:
    client, sku, [store, _] = checkout_data
    sign_in(client, email=f"{sku}@example.test")
    order_id = past_order(buyer_id(sku))
    with Session(database_engine()) as db, db.begin():
        db.get_one(Order, order_id).state = "kept"
        oldest = str(booking(db, store, "quick-check", order=order_id).id)

    def get_jobs() -> tuple[list[str], int]:
        seen: list[str] = []

        def count(*call: object) -> None:
            seen.append(str(call[2]))

        engine = database_engine()
        event.listen(engine, "before_cursor_execute", count)
        try:
            result = client.get(path)
            assert result.status_code == 200, result.text
        finally:
            event.remove(engine, "before_cursor_execute", count)
        [group] = result.json()
        return [job["id"] for job in group["jobs"]], len(seen)

    assert get_jobs()[0] == [oldest]
    expected = []
    with Session(database_engine()) as db, db.begin():
        for i in range(50):
            expected.append(
                str(
                    booking(
                        db,
                        store,
                        "quick-check",
                        order=order_id,
                        at=closed_at + timedelta(minutes=i + 1),
                    ).id
                )
            )
    jobs, queries = get_jobs()
    assert jobs == expected[::-1]
    assert queries <= 5
