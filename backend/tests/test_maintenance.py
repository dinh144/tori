"""When a sold bike is due at the workshop: dates and the kind of bike, no promise."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_rewards import buyer_id, capture, card_order, collect

from tori.db import database_engine
from tori.maintenance import service_days, service_due
from tori.models import (
    Assessment,
    Booking,
    OrderHistory,
    OrderLine,
    OrderUnit,
    RepairQuote,
    User,
    WorkshopDay,
)
from tori.rates import database_time, local_time

needs_database = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]

bought = datetime(2026, 1, 1, 5, tzinfo=UTC)


def days(count: int) -> datetime:
    return bought + timedelta(days=count)


def test_a_new_bike_is_due_after_the_usual_time_for_its_kind() -> None:
    city, trail = service_due("city", bought, []), service_due("mtb", bought, [])
    assert city is not None and trail is not None
    assert city.due_on == date(2026, 1, 1) + timedelta(days=service_days["city"])
    assert city.interval_days == city.usual_days == service_days["city"]
    assert trail.due_on < city.due_on


def test_the_last_visit_starts_the_time_again() -> None:
    due = service_due("city", bought, [days(100)])
    assert due is not None
    assert due.due_on == date(2026, 1, 1) + timedelta(days=100 + service_days["city"])
    # A visit before the handover belongs to the shop, not to the rider.
    assert service_due("city", bought, [days(-3)]) == service_due("city", bought, [])


def test_a_bike_that_comes_in_often_is_due_sooner_but_not_at_once() -> None:
    usual = service_days["city"]
    often = service_due("city", bought, [days(110), days(220)])
    assert often is not None and often.interval_days == 110 < usual
    # Two repairs on one day are one visit.
    once = service_due("city", bought, [days(20), days(20) + timedelta(hours=2)])
    assert once is not None and once.interval_days == usual
    # Two repairs in the first weeks don't mean one every few days.
    early = service_due("city", bought, [days(5), days(10)])
    assert early is not None and early.interval_days == usual // 2
    rare = service_due("city", bought, [days(400), days(800)])
    assert rare is not None and rare.interval_days == usual


def test_an_unknown_kind_of_bike_gets_no_date() -> None:
    assert service_due("cargo", bought, []) is None


def bikes(client: TestClient) -> list[dict[str, object]]:
    found = client.get("/api/me/bikes/next-service")
    assert found.status_code == 200, found.text
    assert found.headers["cache-control"] == "no-store"
    return list(found.json())


def buy(shop: Shop, ago: int) -> UUID:
    """A bike handed over that many days ago; its unit."""
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OrderHistory)
            .where(
                OrderHistory.order_id == order_id, OrderHistory.operation == "collect"
            )
            .values(recorded_at=database_time(db) - timedelta(days=ago))
        )
        return db.scalars(
            select(OrderUnit.id)
            .join(OrderLine)
            .where(OrderLine.order_id == order_id, OrderLine.size.is_not(None))
        ).one()


def repaired(sku: str, store: int, ago: int, reason: str = "finished") -> None:
    """A repair of this customer, done that many days ago."""
    with Session(database_engine()) as db, db.begin():
        at = database_time(db) - timedelta(days=ago)
        day = at.astimezone(local_time).date()
        if db.get(WorkshopDay, (store, day)) is None:
            db.add(WorkshopDay(store_id=store, day=day, intervals=[]))
            db.flush()
        visit, work = (
            Booking(
                id=uuid4(),
                service_code="repair-assessment",
                service_revision=1,
                name="Repair",
                store_id=store,
                day=day,
                starts_at=at,
                ends_at=at + timedelta(minutes=30),
                state="completed",
                reason=why,
                completed_at=at,
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={},
            )
            for why in (None, reason)
        )
        db.add_all([visit, work])
        db.flush()
        db.add(
            Assessment(
                booking_id=visit.id,
                principal=buyer_id(sku),
                request_key=uuid4().hex,
                request_data={},
                response_data={},
            )
        )
        db.flush()
        author = db.scalars(select(User.id).where(User.role == "admin").limit(1)).one()
        db.add(
            RepairQuote(
                assessment_id=visit.id,
                version=1,
                author_id=author,
                issued_at=at,
                reason="Brakes",
                decision="accepted",
                work_booking_id=work.id,
            )
        )


def today() -> date:
    with Session(database_engine()) as db:
        return database_time(db).astimezone(local_time).date()


@needs_database
def test_the_owner_sees_the_date_and_what_it_rests_on(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    assert bikes(buyer) == []
    unit = buy(shop, 100)
    usual = service_days["city"]
    [bike] = bikes(buyer)
    assert bike["bike_unit_id"] == str(unit)
    assert bike["category"] == "city"
    assert bike["last_visit_on"] is None
    assert bike["due_on"] == str(today() + timedelta(days=usual - 100))
    assert (bike["overdue"], bike["free_service"]) == (False, True)
    assert (bike["demo"], bike["unmatched_visits"]) == (False, 0)

    # A paused repair is not done, so it moves nothing.
    repaired(sku, stores[0], 20, "paused")
    assert bikes(buyer) == [bike]
    repaired(sku, stores[0], 30)
    [bike] = bikes(buyer)
    assert bike["last_visit_on"] == str(today() - timedelta(days=30))
    assert bike["due_on"] == str(today() + timedelta(days=usual - 30))


@needs_database
def test_a_late_bike_and_one_without_an_owner(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    buy(shop, 400)
    [bike] = bikes(buyer)
    # The free service ended after a year.
    assert (bike["overdue"], bike["free_service"]) == (True, False)
    assert admin.get("/api/me/bikes/next-service").status_code == 401


@needs_database
def test_a_repair_is_not_guessed_onto_one_of_two_bikes(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    buy(shop, 100)
    buy(shop, 50)
    repaired(sku, stores[0], 10)
    found = bikes(buyer)
    assert len(found) == 2
    assert all(bike["last_visit_on"] is None for bike in found)
    assert all(bike["unmatched_visits"] == 1 for bike in found)


@pytest.mark.parametrize("category", sorted(service_days))
def test_every_kind_has_a_time_between_a_month_and_a_year(category: str) -> None:
    assert 30 <= service_days[category] // 2 and service_days[category] <= 365
