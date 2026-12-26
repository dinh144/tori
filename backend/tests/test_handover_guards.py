"""What staff may write into the history of a bike a customer received."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_abuse_limits import code, visitor
from test_checkout import headers, measured_fit, pay_request, pickup_slot, staff_login
from test_returns import Shop, bought
from test_rewards import capture, card_order, collect, collected_at

from tori.db import database_engine
from tori.fulfilment import record
from tori.models import (
    Booking,
    BookingUnit,
    HandoverEvent,
    Order,
    OrderLine,
    OrderUnit,
    WorkshopDay,
)
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop


@dataclass
class Desk:
    """The store that handed over two bikes and a part of one order."""

    clerk: TestClient
    order_id: UUID
    bikes: list[UUID]
    part: UUID
    part_sku: str
    stores: list[int]

    def write(self, bike: UUID, **facts: Any) -> tuple[int, str]:
        written = self.clerk.post(
            f"/api/admin/orders/{self.order_id}/handover",
            json={"bike_unit_id": str(bike), "unit_id": str(bike), "previous": 0}
            | facts,
        )
        return written.status_code, "" if written.is_success else code(written)

    def visit(
        self, unit: UUID, store: int, *, order: bool = True, done: bool = True
    ) -> str:
        """A workshop visit with this bike."""
        with Session(database_engine()) as db, db.begin():
            # Yesterday: other tests plan the days from today on anew.
            now = database_time(db) - timedelta(days=1)
            day = now.astimezone(local_time).date()
            if db.get(WorkshopDay, (store, day)) is None:
                db.add(WorkshopDay(store_id=store, day=day, intervals=[]))
                db.flush()
            row = Booking(
                id=uuid4(),
                order_id=self.order_id if order else None,
                service_code="quick-check",
                service_revision=1,
                name="Quick check",
                store_id=store,
                day=day,
                starts_at=now - timedelta(hours=2),
                ends_at=now - timedelta(hours=1),
                state="completed" if done else "booked",
                completed_at=now if done else None,
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={},
            )
            db.add(row)
            db.flush()
            db.add(BookingUnit(booking_id=row.id, unit_id=unit))
            return str(row.id)


@pytest.fixture
def desk(shop: Shop) -> Iterator[Desk]:
    buyer, _, sku, stores = shop
    _, part_sku = measured_fit(sku, stores[0])
    slot = pickup_slot(stores[0])
    pay_request(buyer, part_sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot)
    order_id = bought(shop, 2)
    with Session(database_engine()) as db:
        units = db.execute(
            select(OrderUnit.id, OrderLine.size)
            .join(OrderLine)
            .where(OrderLine.order_id == order_id)
            .order_by(OrderUnit.ordinal)
        ).all()
    [part] = [unit for unit, size in units if size is None]
    bikes = [unit for unit, size in units if size is not None]
    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, stores[0])
        yield Desk(clerk, order_id, bikes, part, part_sku, stores)


def test_a_service_is_recorded_only_with_its_own_finished_visit(desk: Desk) -> None:
    bike, other = desk.bikes
    own, far = desk.stores
    for wrong in (
        desk.visit(other, own),
        desk.visit(bike, far),
        desk.visit(bike, own, done=False),
        desk.visit(bike, own, order=False),
    ):
        refused = desk.write(bike, kind="service", booking_id=wrong)
        assert refused == (404, "bike_not_found")
    assert desk.write(bike, kind="service") == (409, "invalid_evidence")
    visit = desk.visit(bike, own)
    assert desk.write(bike, kind="inspection", booking_id=visit) == (
        409,
        "invalid_evidence",
    )
    # The desk offers exactly the visit that it then takes.
    offered = desk.clerk.get(f"/api/admin/units/{bike}/completed-visits").json()
    assert [row["id"] for row in offered] == [visit]
    assert desk.write(bike, kind="service", booking_id=visit) == (201, "")
    with Session(database_engine()) as db:
        [event] = db.scalars(
            select(HandoverEvent).where(HandoverEvent.bike_unit_id == bike)
        )
        assert event.facts["booking_id"] == visit
        assert (event.facts["service"], event.facts["service_revision"]) == (
            "Quick check",
            1,
        )


def test_staff_see_a_saved_check_and_a_second_press_adds_none(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    bike = str(desk.bikes[0])
    path = f"/api/admin/orders/{desk.order_id}"
    entry = {"kind": "inspection", "bike_unit_id": bike, "unit_id": bike}
    assert desk.clerk.get(path).json()["checks"] == []
    first = desk.clerk.post(f"{path}/handover", json={**entry, "previous": 0})
    assert first.status_code == 201, first.text
    event = first.json()["id"]
    again = desk.clerk.post(f"{path}/handover", json={**entry, "previous": event})
    assert (again.status_code, again.json()) == (201, {"id": event})
    (check,) = desk.clerk.get(path).json()["checks"]
    assert check["id"] == event
    assert (check["kind"], check["bike_unit_id"]) == ("inspection", bike)
    assert "@" in check["recorded_by"] and check["recorded_at"]
    # The same check on a later day is a new one.
    monkeypatch.setattr(
        "tori.handover.database_time", lambda db: database_time(db) + timedelta(days=1)
    )
    later = desk.clerk.post(f"{path}/handover", json={**entry, "previous": event})
    assert later.status_code == 201 and later.json()["id"] != event


def test_a_part_goes_only_on_a_bike_the_customer_has_from_this_store(
    desk: Desk,
) -> None:
    bike, other = desk.bikes
    part = str(desk.part)

    def change(**values: object) -> None:
        with Session(database_engine()) as db, db.begin():
            unit = db.get_one(OrderUnit, bike)
            for name, value in values.items():
                setattr(unit, name, value)

    change(disposition="restored")
    returned = desk.write(bike, unit_id=part, kind="loose")
    assert returned == (409, "unit_unavailable")
    change(disposition="active", pickup_store_id=desk.stores[1])
    assert desk.write(bike, unit_id=part, kind="loose") == (404, "bike_not_found")
    change(pickup_store_id=desk.stores[0])
    # A part carries nothing, a bike is no part, and only a bike is inspected.
    on_part = desk.write(desk.part, unit_id=part, kind="loose")
    assert on_part == (404, "bike_not_found")
    assert desk.write(bike, kind="loose") == (409, "item_required")
    assert desk.write(bike, unit_id=str(other), kind="loose") == (
        409,
        "unit_already_assigned",
    )
    assert desk.write(bike, unit_id=part, kind="inspection") == (409, "bike_required")
    agreed = {"substitute_lot": "B2", "consent_reference": "Signed note"}
    swapped = desk.write(
        bike, kind="replacement", substitute_sku=desk.part_sku, **agreed
    )
    assert swapped == (404, "bike_not_found")
    with Session(database_engine()) as db:
        written = select(HandoverEvent.id).where(HandoverEvent.bike_unit_id.in_([bike]))
        assert db.scalars(written).all() == []
    assert desk.write(bike, unit_id=part, kind="loose") == (201, "")


def test_a_bike_is_received_when_it_is_collected_and_not_before(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        # Any earlier step, such as a note that the bike is ready.
        before = database_time(db) - timedelta(days=1)
        record(db, order, "pickup:ready", order.principal, before)
    assert buyer.get("/api/me/bikes").json() == []
    [unit] = buyer.get(f"/api/orders/{order_id}/warranty").json()
    assert (unit["received_at"], unit["can_request"]) == (None, False)
    collect(admin, order_id)
    [bike] = buyer.get("/api/me/bikes").json()
    assert datetime.fromisoformat(bike["received_at"]) == collected_at(order_id)


def test_nothing_is_added_for_a_bike_while_the_cart_is_being_paid(
    shop: Shop, desk: Desk
) -> None:
    buyer, _, sku, stores = shop
    card_order(buyer, sku, stores[0])
    cart = buyer.get("/api/cart").json()
    refused = buyer.post(
        f"/api/me/bikes/{desk.bikes[0]}/items",
        headers=headers,
        json={
            "sku": desk.part_sku,
            "loose": True,
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
        },
    )
    assert (refused.status_code, code(refused)) == (409, "payment_unresolved")
    assert buyer.get("/api/cart").json()["revision"] == cart["revision"]
