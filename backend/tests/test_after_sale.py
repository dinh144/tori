import base64
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import count
from pathlib import Path
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fake_claude import Server
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session
from test_account_deletion import wait_until_blocking
from test_cash import cash_headers, sign_in
from test_checkout import (
    add_code,
    audit_actions,
    audit_mark,
    headers,
    make_overdue,
    origin,
    pay_request,
    pickup_slot,
    staff_login,
    start_guest,
)
from test_returns import needs_decoder
from test_rewards import (
    buyer_id,
    capture,
    card_order,
    collect,
    past_order,
    quote,
    return_unit,
)
from test_size_exchange import act, add_size, asked, done, passed

from tori import assistant_ai, return_photos
from tori.account_deletion import blockers, erase
from tori.account_export import account_data
from tori.auth import token_hash
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AccountDeletion,
    AdminAuditEvent,
    Assessment,
    AssistantSetting,
    Booking,
    ExchangeRate,
    Inventory,
    MailProof,
    MailProofToken,
    Order,
    OrderAccessGrant,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Refund,
    ReturnPhoto,
    Service,
    TradeIn,
    Transfer,
    User,
    Variant,
    WorkshopDay,
)
from tori.order_access import grant_cookie
from tori.orders import close_without_capture, expire_due
from tori.rates import database_time, local_time
from tori.trade_in_credit import sync_trade_in, usable_trade_in

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]


def open_day(store: int, days: int = 3) -> str:
    """A free workshop morning, later than any day an earlier test opened."""
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        latest = db.scalar(select(func.max(WorkshopDay.day))) or today
        day = max(today, latest) + timedelta(days=days)
        db.add(WorkshopDay(store_id=store, day=day, intervals=[[480, 720]]))
        return day.isoformat()


def soon_day(store: int) -> str:
    """A free morning a few days out, inside the year a first-year service allows."""
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        taken = set(
            db.scalars(select(WorkshopDay.day).where(WorkshopDay.store_id == store))
        ) | set(db.scalars(select(Booking.day).where(Booking.store_id == store)))
        day = next(
            today + timedelta(days=n)
            for n in count(3)
            if today + timedelta(days=n) not in taken
        )
        db.add(WorkshopDay(store_id=store, day=day, intervals=[[480, 720]]))
        return day.isoformat()


def starts(client: TestClient, store: int, day: str, service: str) -> list[str]:
    found = client.get(
        f"/api/workshop/availability?store_id={store}&day={day}&service={service}"
    )
    assert found.status_code == 200, found.text
    return list(found.json()["starts_at"])


def variant_id(sku: str) -> int:
    with Session(database_engine()) as db:
        found = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert found is not None
        return found


def set_stock(sku: str, store: int, on_hand: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.store_id == store,
                Inventory.variant_id == variant_id(sku),
            )
            .values(on_hand=on_hand)
        )


def ride(
    client: TestClient, sku: str, store: int, start: str, key: str, **extra: object
) -> tuple[int, dict[str, object]]:
    booked = client.post(
        "/api/bookings/test-rides",
        headers={**headers, "Idempotency-Key": key},
        json={
            "store_id": store,
            "starts_at": start,
            "service_revision": 1,
            "variant_id": variant_id(sku),
            "contact": "0901234567",
            **extra,
        },
    )
    body = booked.json()
    return booked.status_code, body if booked.is_success else body["detail"]


def test_a_test_ride_needs_the_bike_in_stock_at_that_store(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    day = open_day(stores[0])
    other_day = open_day(stores[1], 0)
    set_stock(sku, stores[1], 0)
    listed = client.get(f"/api/test-rides/bikes?product={sku}").json()
    assert [(row["store_id"], row["size"]) for row in listed] == [(stores[0], "M")]
    first, second, *_ = starts(client, stores[0], day, "test-ride")

    start_guest(client)
    late = starts(client, stores[1], other_day, "test-ride")[0]
    assert ride(client, sku, stores[1], late, "none") == (
        409,
        {"code": "test_ride_unavailable"},
    )
    assert ride(client, sku, stores[0], first, "ride-0", contact=None) == (
        422,
        {"code": "contact_required"},
    )
    status, booking = ride(client, sku, stores[0], first, "ride-1")
    assert status == 201, booking
    assert booking["service_code"] == "test-ride" and booking["net_minor"] == 0
    assert booking["order_id"] is None
    visit = booking["visit"]
    assert isinstance(visit, dict)
    assert (visit["sku"], visit["size"]) == (sku, "M")
    # The same request again is the same booking; a changed one is refused.
    assert ride(client, sku, stores[0], first, "ride-1") == (201, booking)
    assert ride(client, sku, stores[0], second, "ride-1")[0] == 409
    free = starts(client, stores[0], day, "test-ride")
    assert first not in free and second not in free

    # Two open rides at most, as for free assessments.
    assert ride(client, sku, stores[0], free[0], "ride-2")[0] == 201
    assert ride(client, sku, stores[0], free[-1], "ride-3") == (
        409,
        {"code": "assessment_open_limit"},
    )
    path = f"/api/bookings/{booking['id']}"
    with TestClient(app, base_url=origin) as stranger:
        start_guest(stranger)
        assert stranger.get(path).status_code == 404
    # A test ride is no repair: no quote can hang on it.
    assert client.get(f"{path}/quote").json()["detail"]["code"] == (
        "assessment_not_found"
    )

    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        listed = desk.get("/api/admin/workshop/assessments").json()
        assert booking["id"] in {row["id"] for row in listed}
        mark = audit_mark()
        checked = desk.post(
            f"/api/admin/bookings/{booking['id']}/check-in",
            headers=headers,
            json={"revision": booking["revision"]},
        )
        assert checked.json()["state"] == "checked_in", checked.text
        assert audit_actions(mark) == {"booking.action"}
        quoted = desk.post(
            f"/api/admin/bookings/{booking['id']}/quotes",
            headers=headers,
            json={"previous_version": 0, "reason": "No", "lines": []},
        )
        assert quoted.status_code == 404


def test_every_bike_on_the_floor_can_be_chosen_for_a_test_ride(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    added = [add_size(sku, f"S{number}", stores) for number in range(201)]
    listed = {row["sku"] for row in client.get("/api/test-rides/bikes").json()}
    assert {sku, *added} <= listed


@contextmanager
def switched_off(code: str) -> Iterator[None]:
    """What the administrator's "Turn off service" button leaves behind."""

    def switch(active: bool) -> None:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(Service).where(Service.code == code).values(active=active)
            )

    switch(False)
    try:
        yield
    finally:
        switch(True)


def test_no_bike_is_offered_while_test_rides_are_switched_off(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    day = open_day(stores[0])
    first, second, *_ = starts(client, stores[0], day, "test-ride")
    start_guest(client)
    status, booking = ride(client, sku, stores[0], first, "before")
    assert status == 201, booking
    with switched_off("test-ride"):
        # The page gets the reason, not a list without bikes.
        offered = client.get(f"/api/test-rides/bikes?product={sku}")
        assert offered.status_code == 404
        assert offered.json()["detail"] == {"code": "service_unavailable"}
        assert ride(client, sku, stores[0], second, "off") == (
            409,
            {"code": "service_unavailable"},
        )
        # The ride booked before can still be moved.
        found = client.get(
            f"/api/workshop/availability?store_id={stores[0]}&day={day}"
            f"&service=test-ride&booking_id={booking['id']}"
        )
        assert found.status_code == 200, found.text
        moved = client.post(
            f"/api/bookings/{booking['id']}/reschedule",
            headers=headers,
            json={
                "revision": booking["revision"],
                "starts_at": found.json()["starts_at"][-1],
            },
        )
        assert moved.status_code == 200, moved.text
    assert len(client.get(f"/api/test-rides/bikes?product={sku}").json()) == 2


def first_service(client: TestClient, order_id: UUID) -> list[dict[str, object]]:
    found = client.get(f"/api/orders/{order_id}/first-service")
    assert found.status_code == 200, found.text
    return list(found.json())


def book_service(
    client: TestClient, order_id: UUID, unit: object, store: int, start: str, key: str
) -> tuple[int, dict[str, object]]:
    booked = client.post(
        f"/api/orders/{order_id}/first-service",
        headers={**headers, "Idempotency-Key": key},
        json={
            "store_id": store,
            "starts_at": start,
            "service_revision": 1,
            "unit_id": unit,
        },
    )
    body = booked.json()
    return booked.status_code, body if booked.is_success else body["detail"]


def collected_days_ago(order_id: UUID, days: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OrderHistory)
            .where(
                OrderHistory.order_id == order_id, OrderHistory.operation == "collect"
            )
            .values(recorded_at=database_time(db) - timedelta(days=days))
        )


def test_first_year_service_is_one_free_visit_for_a_received_bike(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    day = soon_day(stores[0])
    first, second, *_ = starts(buyer, stores[0], day, "first-year-service")
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    # Not yet in the customer's hands.
    [waiting] = first_service(buyer, order_id)
    assert waiting["received_at"] is None and waiting["can_book"] is False
    unit = waiting["unit_id"]
    assert book_service(buyer, order_id, unit, stores[0], first, "early") == (
        409,
        {"code": "first_service_unavailable"},
    )

    collect(admin, order_id)
    [ready] = first_service(buyer, order_id)
    assert ready["can_book"] is True
    received = datetime.fromisoformat(str(ready["received_at"]))
    assert datetime.fromisoformat(str(ready["until"])) == received + timedelta(days=365)
    status, booking = book_service(buyer, order_id, unit, stores[0], first, "one")
    assert status == 201, booking
    assert booking["service_code"] == "first-year-service"
    assert booking["net_minor"] == 0 and booking["order_id"] is None
    visit = booking["visit"]
    assert isinstance(visit, dict) and visit["order_id"] == str(order_id)
    # One free service per bike.
    assert book_service(buyer, order_id, unit, stores[0], second, "two") == (
        409,
        {"code": "first_service_unavailable"},
    )
    [used] = first_service(buyer, order_id)
    assert used["booking_id"] == booking["id"] and used["can_book"] is False

    # Cancelling gives it back; a finished service uses it up.
    cancelled = buyer.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=headers,
        json={"revision": booking["revision"]},
    )
    assert cancelled.json()["state"] == "cancelled_by_customer"
    status, again = book_service(buyer, order_id, unit, stores[0], second, "three")
    assert status == 201, again
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        revision = again["revision"]
        for action in ("check-in", "complete"):
            done = desk.post(
                f"/api/admin/bookings/{again['id']}/{action}",
                headers=headers,
                json={"revision": revision},
            )
            assert done.status_code == 200, done.text
            revision = done.json()["revision"]
    assert first_service(buyer, order_id)[0]["booking_state"] == "completed"

    with TestClient(app, base_url=origin) as stranger:
        start_guest(stranger)
        assert stranger.get(f"/api/orders/{order_id}/first-service").status_code == 404


def test_an_order_offers_no_first_year_service_while_it_is_switched_off(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    day = soon_day(stores[0])
    first, second, *_ = starts(buyer, stores[0], day, "first-year-service")
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    [ready] = first_service(buyer, order_id)
    assert ready["can_book"] is True and ready["paused"] is False
    unit = ready["unit_id"]
    with switched_off("first-year-service"):
        [paused] = first_service(buyer, order_id)
        assert paused["can_book"] is False and paused["paused"] is True
        assert book_service(buyer, order_id, unit, stores[0], first, "off") == (
            409,
            {"code": "service_unavailable"},
        )
    status, booking = book_service(buyer, order_id, unit, stores[0], first, "on")
    assert status == 201, booking
    with switched_off("first-year-service"):
        # A visit booked before stays on the order and can still be moved.
        [kept] = first_service(buyer, order_id)
        assert kept["booking_id"] == booking["id"]
        assert kept["can_book"] is False and kept["paused"] is False
        moved = buyer.post(
            f"/api/bookings/{booking['id']}/reschedule",
            headers=headers,
            json={"revision": booking["revision"], "starts_at": second},
        )
        assert moved.status_code == 200, moved.text


def order_link(client: TestClient, order_id: UUID) -> None:
    """The browser that opened the link mailed for this order."""
    token = secrets.token_urlsafe(32)
    with Session(database_engine()) as db, db.begin():
        db.add(
            OrderAccessGrant(
                token_hash=token_hash(token),
                order_id=order_id,
                expires_at=database_time(db) + timedelta(hours=1),
            )
        )
    client.cookies.set(grant_cookie, token)


def guest_visit(order_id: UUID, unit: object, store: int, start: str) -> UUID:
    """A visit that a guest booked before booking asked for an account."""
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        begins = datetime.fromisoformat(start)
        booking = Booking(
            id=uuid4(),
            service_code="first-year-service",
            service_revision=1,
            name="First-Year Service",
            gross_minor=0,
            discount_minor=0,
            store_id=store,
            day=begins.astimezone(local_time).date(),
            starts_at=begins,
            ends_at=begins + timedelta(minutes=30),
            state="booked",
            net_minor=0,
            policy={
                "move_hours": 24,
                "no_show_fee_minor": 0,
                "visit": {"order_id": str(order_id), "unit_id": str(unit)},
            },
        )
        db.add(booking)
        db.flush()
        db.add(
            Assessment(
                booking_id=booking.id,
                principal=order.principal,
                request_key=uuid4().hex,
                request_data={"contact": "buyer@example.test"},
                response_data={},
            )
        )
        return booking.id


def test_only_the_signed_in_owner_books_opens_and_cancels_the_first_year_service(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    day = soon_day(stores[0])
    with (
        TestClient(app, base_url=origin, client=(f"guest-{sku}", 5000)) as guest,
        TestClient(app, base_url=origin, client=(f"link-{sku}", 5000)) as link,
        TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk,
    ):
        first, *_, last = starts(guest, stores[0], day, "first-year-service")
        order_id = card_order(guest, sku, stores[0])
        capture(order_id)
        collect(admin, order_id)
        unit = first_service(guest, order_id)[0]["unit_id"]
        order_link(link, order_id)
        start_guest(link)
        refused = (401, {"code": "order_owner_sign_in_required"})
        for client in (guest, link):
            assert first_service(client, order_id)[0]["needs_account"] is True
            assert (
                book_service(client, order_id, unit, stores[0], first, "one") == refused
            )

        # A visit from before the rule stays, but the guest cannot touch it.
        visit = guest_visit(order_id, unit, stores[0], first)
        path = f"/api/bookings/{visit}"
        body = {"revision": 1}
        for client in (guest, link):
            assert client.get(path).status_code == 401
            gone = client.post(f"{path}/cancel", headers=headers, json=body)
            assert gone.status_code == 401
        assert buyer.get(path).status_code == 404
        # The account that claims the order may open and cancel it.
        with Session(database_engine()) as db, db.begin():
            db.add(OrderClaim(order_id=order_id, user_id=buyer_id(sku)))
        assert buyer.get(path).json()["state"] == "booked"
        done = buyer.post(f"{path}/cancel", headers=headers, json=body)
        assert done.status_code == 200, done.text
        assert first_service(buyer, order_id)[0]["needs_account"] is False
        status, booking = book_service(buyer, order_id, unit, stores[0], last, "two")
        assert status == 201, booking

        # Staff can cancel a guest's visit.
        order_id = card_order(guest, sku, stores[0])
        capture(order_id)
        collect(admin, order_id)
        unit = first_service(guest, order_id)[0]["unit_id"]
        visit = guest_visit(order_id, unit, stores[0], first)
        staff_login(desk, stores[0])
        ended = desk.post(
            f"/api/admin/bookings/{visit}/cancel",
            headers=headers,
            json={"revision": 1, "reason": "Asked by phone"},
        )
        assert ended.status_code == 200, ended.text


def test_the_visit_for_a_claimed_order_is_exported_and_erased_with_the_account(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    orders, visits = [], []
    with (
        TestClient(app, base_url=origin, client=(f"guest-{sku}", 5000)) as guest,
        TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as stranger,
    ):
        for client in (guest, stranger):
            order_id = card_order(client, sku, stores[0])
            capture(order_id)
            collect(admin, order_id)
            orders.append(order_id)
        for client, order_id in ((guest, orders[0]), (stranger, orders[1])):
            unit = first_service(client, order_id)[0]["unit_id"]
            day = soon_day(stores[0])
            start = starts(client, stores[0], day, "first-year-service")[0]
            visits.append(guest_visit(order_id, unit, stores[0], start))
    mine, strangers = visits
    # The account's address is not the one on the order.
    owner = buyer_id(sku)
    with Session(database_engine()) as db, db.begin():
        db.add(OrderClaim(order_id=orders[0], user_id=owner))

    exported = buyer.post("/api/me/export", headers=headers)
    assert exported.status_code == 200, exported.text
    [visit] = exported.json()["bookings"]
    assert (visit["id"], visit["contact"]) == (str(mine), "buyer@example.test")

    asked_for = buyer.post("/api/me/deletion", headers=headers)
    assert asked_for.status_code == 200, asked_for.text
    with Session(database_engine()) as db:
        request = db.scalars(
            select(AccountDeletion.id).where(AccountDeletion.user_id == owner)
        ).one()
    confirm = f"/api/admin/account-deletions/{request}/confirm"
    # The shop still expects the bike.
    blocked = admin.post(confirm, headers=headers)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["reasons"] == ["workshop"]
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, mine).state = "completed"
    confirmed = admin.post(confirm, headers=headers)
    assert confirmed.status_code == 204, confirmed.text
    with Session(database_engine()) as db:
        contacts = [
            db.get_one(Assessment, visit).request_data["contact"]
            for visit in (mine, strangers)
        ]
    assert contacts == [None, "buyer@example.test"]


def test_first_year_service_ends_a_year_after_the_bike_arrived(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    unit = first_service(buyer, order_id)[0]["unit_id"]
    # Three days are left: a visit in five days is too late.
    collected_days_ago(order_id, 362)
    late = open_day(stores[0], 5)
    start = starts(buyer, stores[0], late, "first-year-service")[0]
    assert book_service(buyer, order_id, unit, stores[0], start, "late") == (
        409,
        {"code": "visit_after_deadline"},
    )
    collected_days_ago(order_id, 366)
    assert first_service(buyer, order_id)[0]["can_book"] is False
    assert book_service(buyer, order_id, unit, stores[0], start, "later") == (
        409,
        {"code": "first_service_unavailable"},
    )


def quoted_credit(sku: str, store: int, credit_vnd: int) -> UUID:
    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        row = TradeIn(
            user_id=buyer_id(sku),
            store_id=store,
            request_key=uuid4().hex,
            bike="Old city bike",
            condition="Rides well",
            status="quoted",
            credit_vnd=credit_vnd,
            requested_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        return row.id


def test_trade_in_credit_is_for_orders_collected_at_a_store(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    credit = str(quoted_credit(sku, stores[0], 1_000_000))
    refused = (409, "trade_in_pickup_only")
    for terms in ({"delivery_locality": "hcmc", "delivery_address": "1 Test"}, {}):
        status, body = quote(buyer, sku, trade_in_id=credit, **terms)
        assert (status, body["code"]) == refused
    assert (
        quote(
            buyer,
            sku,
            trade_in_id=credit,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        )[0]
        == 201
    )


def expire_credit(trade_in_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        db.get_one(TradeIn, trade_in_id).expires_at = database_time(db)


def test_a_quoted_credit_ends_after_thirty_days(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    path = f"/api/admin/trade-ins/{credit}/quote"
    body = {"revision": 1, "credit_vnd": 1_000_000}
    quoted = admin.post(path, headers=headers, json=body).json()
    ends = datetime.fromisoformat(quoted["expires_at"])
    assert ends - datetime.fromisoformat(quoted["updated_at"]) == timedelta(days=30)
    placed = credit_purchase(buyer, sku, stores[0], credit)
    # An order that already holds the credit keeps it, also when it is paid later.
    expire_credit(credit)
    capture(placed)
    assert credit_order(credit) == placed
    cancel(buyer, placed)
    # A quote made in time does not carry the credit past its last day.
    [mine] = buyer.get("/api/me/trade-ins").json()
    assert (mine["usable"], mine["order_id"]) == (False, None)
    with Session(database_engine()) as db, db.begin():
        db.get_one(TradeIn, credit).expires_at = database_time(db) + timedelta(days=1)
    order = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        trade_in_id=str(credit),
    )
    expire_credit(credit)
    late = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=order)
    assert (late.status_code, late.json()["detail"]["code"]) == (
        409,
        "trade_in_expired",
    )
    assert credit_order(credit) is None
    # Staff can quote it again.
    again = admin.post(
        path, headers=headers, json={**body, "revision": mine["revision"]}
    )
    assert again.json()["usable"] is True, again.text


def test_a_quote_without_a_date_ends_thirty_days_after_its_last_change(
    shop: Shop,
) -> None:
    _, _, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    with Session(database_engine()) as db, db.begin():
        usable_trade_in(db, buyer_id(sku), credit, 1)
        db.get_one(TradeIn, credit).updated_at -= timedelta(days=30)
        with pytest.raises(HTTPException, match="trade_in_expired"):
            usable_trade_in(db, buyer_id(sku), credit, 1)


def test_the_migration_dates_the_quotes_that_were_there(shop: Shop) -> None:
    _, _, sku, stores = shop
    known, unknown, past, asked = (
        quoted_credit(sku, stores[0], 1_000_000) for _ in range(4)
    )
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_trade_in_rules"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        revision.module.downgrade()
        for row, days in ((known, 2), (unknown, 3), (past, 60), (asked, 1)):
            connection.execute(
                text(
                    "UPDATE trade_ins SET updated_at = now() - :age * interval '1 day' "
                    "WHERE id = :id"
                ),
                {"age": days, "id": row},
            )
        connection.execute(
            text(
                "UPDATE trade_ins SET status = 'requested', credit_vnd = NULL "
                "WHERE id = :id"
            ),
            {"id": asked},
        )
        # Quoted twice; an order that failed gave the credit back after that.
        for days in (20, 10):
            connection.execute(
                text(
                    "INSERT INTO admin_audit_events "
                    "(occurred_at, actor_id, action, subject_id) VALUES "
                    "(now() - :age * interval '1 day', gen_random_uuid(), "
                    "'trade_in.quote', :id)"
                ),
                {"age": days, "id": str(known)},
            )
        revision.module.upgrade()
        left = {
            row: days
            for row, days in connection.execute(
                text(
                    "SELECT id, extract(epoch FROM expires_at - now()) / 86400 "
                    "FROM trade_ins WHERE id = ANY(:ids)"
                ),
                {"ids": [known, unknown, past, asked]},
            )
        }
        transaction.rollback()
    # From the last quote, else the last change; a quote already over gets 30 days.
    assert left == {known: 20, unknown: 27, past: 30, asked: None}


def credit_order(trade_in_id: UUID) -> UUID | None:
    with Session(database_engine()) as db:
        return db.scalar(select(TradeIn.order_id).where(TradeIn.id == trade_in_id))


def credit_purchase(
    buyer: TestClient,
    sku: str,
    store: int,
    credit: UUID,
    quantity: int = 1,
    **terms: str,
) -> UUID:
    body = pay_request(
        buyer,
        sku,
        quantity,
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
        trade_in_id=str(credit),
        **terms,
    )
    placed = buyer.post(
        "/api/orders", headers=cash_headers(uuid4().hex), json={**body, **terms}
    )
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


def collect_checked(admin: TestClient, order_id: UUID) -> None:
    done = admin.post(
        f"/api/admin/orders/{order_id}/collect",
        headers=headers,
        json={"trade_in_confirmed": True},
    )
    assert done.status_code == 200, done.text


def refuse(
    staff: TestClient, order_id: UUID, key: str = "refuse", has_bike: bool = True
) -> tuple[int, dict[str, object]]:
    answer = staff.post(
        f"/api/admin/orders/{order_id}/trade-in-refusal",
        headers=cash_headers(key),
        json={
            "problem": "does_not_match",
            "reason": "The frame is cracked",
            "customer_has_bike": has_bike,
        },
    )
    return answer.status_code, answer.json()


@pytest.mark.parametrize("has_bike", [True, False])
@pytest.mark.parametrize("cash", [False, True])
def test_no_handover_until_staff_check_the_old_bike(
    shop: Shop, cash: bool, has_bike: bool
) -> None:
    buyer, admin, sku, stores = shop
    set_stock(sku, stores[0], 1)
    credit = quoted_credit(sku, stores[0], 2_000_000)
    terms = {"payment_method": "cash_pickup"} if cash else {}
    order_id = credit_purchase(buyer, sku, stores[0], credit, 1, **terms)
    if not cash:
        capture(order_id)
    desk = f"/api/admin/orders/{order_id}"
    unchecked = (
        admin.post(
            f"{desk}/cash/pickup",
            headers=cash_headers("unchecked"),
            json={"action": "collect", "amount_minor": 4_500_125},
        )
        if cash
        else admin.post(f"{desk}/collect", headers=headers)
    )
    assert unchecked.json()["detail"]["code"] == "trade_in_check_required"
    paid = 0 if cash else 4_500_125
    assert admin.get(desk).json()["pickup"]["trade_in_refund_minor"] == paid
    with TestClient(app, base_url=origin, client=(f"far-{sku}", 5000)) as far:
        staff_login(far, stores[1])
        assert refuse(far, order_id)[0] == 404

    status, answer = refuse(admin, order_id, has_bike=has_bike)
    assert (status, answer) == (
        200,
        {"refund_minor": paid, "refund_pending": not cash},
    )
    # A lost answer can be asked for again; a second refusal finds nothing to do.
    assert refuse(admin, order_id, has_bike=has_bike) == (status, answer)
    assert refuse(admin, order_id, "again", has_bike)[0] == 409
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["cancelled"] and detail["appointment"]["state"] == "released"
    assert [refund["amount_minor"] for refund in detail["refunds"]] == (
        [] if cash else [paid]
    )
    assert detail["trade_in_refusal"] == {
        "problem": "does_not_match",
        "reason": "The frame is cracked",
        "credit_kept": has_bike,
    }
    assert credit_order(credit) is None
    with Session(database_engine()) as db:
        assert db.get_one(TradeIn, credit).status == (
            "quoted" if has_bike else "declined"
        )
        on_hand, held = db.execute(
            select(Inventory.on_hand, Inventory.held)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        ).one()
        assert (on_hand, held) == (1, 0)
    status, _ = quote(
        buyer,
        sku,
        trade_in_id=str(credit),
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    assert status == (201 if has_bike else 409)


@pytest.mark.parametrize("ending", ["refuse", "expire", "collect"])
def test_an_unpaid_cash_order_gives_the_credit_back_unless_it_is_collected(
    shop: Shop, ending: str
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(
        buyer, sku, stores[0], credit, 1, payment_method="cash_pickup"
    )
    assert credit_order(credit) == order_id
    if ending == "expire":
        make_overdue(order_id)
        assert expire_due(database_engine(), cash_only=True) == 1
    else:
        action = (
            {"action": "refuse", "reason": "Changed mind"}
            if ending == "refuse"
            else {
                "action": "collect",
                "amount_minor": 4_500_125,
                "trade_in_confirmed": True,
            }
        )
        done = admin.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers(ending),
            json=action,
        )
        assert done.status_code == 200, done.text
    if ending == "collect":
        assert credit_order(credit) == order_id
        return
    assert credit_order(credit) is None
    [offer] = buyer.get("/api/me/trade-ins").json()
    assert (offer["status"], offer["usable"]) == ("quoted", True)
    again = credit_purchase(
        buyer, sku, stores[0], credit, 1, payment_method="cash_pickup"
    )
    assert credit_order(credit) == again


@pytest.mark.parametrize("visit", ["booked", "start passed", "checked_in", "completed"])
def test_a_workshop_visit_never_blocks_a_refused_handover(
    shop: Shop, visit: str
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    cart, first, _ = test_checkout.quote_mixed_workshop((buyer, sku, stores))
    assert first.status_code == 201, first.text
    terms = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "locale": "vi",
        "pickup_store_id": stores[0],
        "pickup_slot_id": first.json()["pickup_slot_id"],
        "trade_in_id": str(credit),
    }
    in_cash = buyer.post(
        "/api/quotes", headers=headers, json={**terms, "payment_method": "cash_pickup"}
    )
    # So a refused cash order never has a visit.
    assert in_cash.json()["detail"]["code"] == "cash_ineligible"
    offer = buyer.post("/api/quotes", headers=headers, json=terms)
    assert offer.status_code == 201, offer.text
    placed = buyer.post(
        "/api/orders",
        headers=cash_headers(uuid4().hex),
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quote_id": offer.json()["quote_id"],
            "email": "buyer@example.test",
            "name": "Buyer",
            "phone": "000123",
        },
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    [work] = buyer.get(f"/api/orders/{order_id}").json()["workshop"]
    booking, price = f"/api/admin/bookings/{work['id']}", work["net_minor"]
    assert price > 0

    def act_on(action: str) -> HTTPResponse:
        with Session(database_engine()) as db:
            revision = db.get_one(Booking, UUID(work["id"])).revision
        return admin.post(
            f"{booking}/{action}", headers=headers, json={"revision": revision}
        )

    if visit == "start passed":
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(Booking, UUID(work["id"]))
            row.starts_at = database_time(db) - timedelta(minutes=1)
    for action in {
        "checked_in": ["check-in"],
        "completed": ["check-in", "complete"],
    }.get(visit, []):
        assert act_on(action).status_code == 200
    # Also when its time has passed: only a visit that was checked in stays.
    ends = visit in ("booked", "start passed")
    paid = 4_500_125 + (price if ends else 0)
    pickup = admin.get(f"/api/admin/orders/{order_id}").json()["pickup"]
    assert pickup["trade_in_refund_minor"] == paid
    [told] = pickup["trade_in_visits"]
    assert (told["name"], told["ends"]) == (work["name"], ends)

    answer = refuse(admin, order_id)
    assert answer == (200, {"refund_minor": paid, "refund_pending": True})
    assert refuse(admin, order_id) == answer
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["cancelled"] and detail["trade_in_refusal"]
    assert sorted(row["amount_minor"] for row in detail["refunds"]) == sorted(
        [price, 4_500_125] if ends else [4_500_125]
    )
    state = "cancelled_by_shop" if ends else visit
    assert [row["state"] for row in detail["workshop"]] == [state]
    assert credit_order(credit) is None
    # Work that had begun can still be closed, though the bike is back in stock.
    if visit == "checked_in":
        closed = act_on("complete")
        assert closed.status_code == 200, closed.text
        assert closed.json()["state"] == "completed"
        assert len(buyer.get(f"/api/orders/{order_id}").json()["refunds"]) == 1


@pytest.mark.parametrize("other", ["cancel", "collect"])
def test_a_refused_handover_races_a_cancel_and_a_handover(
    shop: Shop, other: str
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
    both = Barrier(2)

    def compete() -> int:
        both.wait(timeout=10)
        if other == "cancel":
            return int(
                buyer.post(
                    f"/api/orders/{order_id}/cancel",
                    headers=cash_headers("cancel"),
                    json={"revision": revision},
                ).status_code
            )
        return int(
            admin.post(
                f"/api/admin/orders/{order_id}/collect",
                headers=headers,
                json={"trade_in_confirmed": True},
            ).status_code
        )

    def stop() -> int:
        both.wait(timeout=10)
        with TestClient(app, base_url=origin, client=(f"stop-{sku}", 5000)) as desk:
            staff_login(desk, stores[0])
            return refuse(desk, order_id)[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(compete), pool.submit(stop)]
        codes = [result.result(timeout=30) for result in results]
    assert sorted(codes) == [200, 409], codes
    refunds = buyer.get(f"/api/orders/{order_id}").json()["refunds"]
    collected = other == "collect" and codes[0] == 200
    assert len(refunds) == (0 if collected else 1)
    assert credit_order(credit) == (order_id if collected else None)


def unit_amounts(order_id: UUID) -> list[tuple[int, int]]:
    with Session(database_engine()) as db:
        return [
            (unit.discount_minor, unit.net_minor)
            for unit in db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
            )
        ]


def test_trade_in_credit_is_capped_at_the_bike_and_never_combines(
    shop: Shop,
) -> None:
    buyer, _, sku, stores = shop
    pickup = {"pickup_store_id": stores[0], "pickup_slot_id": pickup_slot(stores[0])}
    small = quoted_credit(sku, stores[0], 2_000_000)
    status, offer = quote(buyer, sku, trade_in_id=str(small), **pickup)
    assert status == 201, offer
    assert offer["trade_in_minor"] == 2_000_000
    assert offer["total_minor"] == 6_500_125 - 2_000_000
    # More credit than the bike is worth pays for the bike and no more.
    large = quoted_credit(sku, stores[0], 99_999_999)
    status, offer = quote(buyer, sku, trade_in_id=str(large), **pickup)
    assert status == 201, offer
    assert offer["trade_in_minor"] == 6_500_125 and offer["total_minor"] == 0
    code = add_code(sku, kind="fixed", value=100_000)
    assert quote(buyer, sku, trade_in_id=str(small), discount_codes=[code], **pickup)[
        1
    ]["code"] == ("trade_in_with_discount")
    test_rewards.grant(sku, 1_000)
    assert quote(buyer, sku, trade_in_id=str(small), reward_points=1_000, **pickup)[1][
        "code"
    ] == ("trade_in_with_discount")
    # Only its owner can use a credit.
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        sign_in(other)
        assert quote(other, sku, trade_in_id=str(small), **pickup)[1]["code"] == (
            "trade_in_unavailable"
        )


def test_trade_in_credit_pays_once_and_comes_back_only_unused(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    assert credit_order(credit) == order_id
    assert unit_amounts(order_id) == [(2_000_000, 4_500_125)]
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert (detail["trade_in_minor"], detail["discount_minor"]) == (2_000_000, 0)
    assert detail["bring_old_bike"] is True
    # The order holds it: no second quote can take it.
    status, refused = quote(
        buyer,
        sku,
        trade_in_id=str(credit),
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    assert (status, refused["code"]) == (409, "trade_in_unavailable")
    # The card payment never comes: the credit is free again.
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
    assert credit_order(credit) is None

    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    assert credit_order(credit) == order_id
    # Staff cannot change a credit an order holds.
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        with Session(database_engine()) as db:
            revision = db.get_one(TradeIn, credit).revision
        changed = desk.post(
            f"/api/admin/trade-ins/{credit}/quote",
            headers=headers,
            json={"revision": revision, "credit_vnd": 9_000_000},
        )
        assert changed.json()["detail"]["code"] == "trade_in_closed"
    # The refund is what was paid, never the credit in cash; the credit comes back.
    assert return_unit(buyer, admin, order_id, 0) == 4_500_125
    assert credit_order(credit) is None
    assert {row["id"] for row in buyer.get("/api/me/trade-ins").json()} >= {str(credit)}


def cancel(buyer: TestClient, order_id: UUID) -> int:
    revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers(uuid4().hex),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200, cancelled.text
    return int(cancelled.json()["refund_minor"])


def exchange(buyer: TestClient, admin: TestClient, order_id: UUID, target: str) -> None:
    claim = asked(buyer, order_id, target)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    done(act(admin, order_id, claim, "exchange"))


def test_cancelling_a_paid_order_gives_the_credit_back_once(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    first = credit_purchase(buyer, sku, stores[0], credit)
    capture(first)
    assert credit_order(credit) == first
    assert cancel(buyer, first) == 4_500_125
    assert credit_order(credit) is None

    second = credit_purchase(buyer, sku, stores[0], credit)
    capture(second)
    # Whatever still happens to the first order leaves the credit with the second.
    with Session(database_engine()) as db, db.begin():
        sync_trade_in(db, db.get_one(Order, first))
        sync_trade_in(db, db.get_one(Order, second))
    assert credit_order(credit) == second


def test_a_credit_that_covers_the_whole_bike_comes_back(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 9_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    assert unit_amounts(order_id) == [(6_500_125, 0)]
    assert credit_order(credit) == order_id
    assert cancel(buyer, order_id) == 0
    assert credit_order(credit) is None

    order_id = credit_purchase(buyer, sku, stores[0], credit)
    collect_checked(admin, order_id)
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 0) == 0
    assert credit_order(credit) is None


def test_full_usd_credit_covers_each_rounded_bike(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, _, sku, stores = shop
    store = stores[0]
    set_stock(sku, store, 2)
    with Session(database_engine(), expire_on_commit=False) as db, db.begin():
        rate = ExchangeRate(
            source=f"fake-{sku}",
            effective_on=date(2000, 1, 1),
            vnd_per_usd=Decimal(25000),
        )
        db.add(rate)
    monkeypatch.setattr("tori.checkout.charge_rate", lambda *_: rate)
    short = quoted_credit(sku, store, 6_500_125 - 250)
    status, reason = quote(
        buyer,
        sku,
        locale="en",
        trade_in_id=str(short),
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
    )
    assert (status, reason["code"]) == (409, "charge_below_minimum")
    credit = quoted_credit(sku, store, 2 * 6_500_125)
    order_id = credit_purchase(buyer, sku, store, credit, 2, locale="en")
    assert unit_amounts(order_id) == [(26_001, 0), (26_001, 0)]
    assert credit_order(credit) == order_id


def test_the_credit_follows_a_size_exchange_until_the_bike_comes_back(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    large = add_size(sku, "L", stores)
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    exchange(buyer, admin, order_id, large)
    # The customer has the other size at the lower price.
    assert credit_order(credit) == order_id
    [unit] = first_service(buyer, order_id)
    units = buyer.get(f"/api/orders/{order_id}").json()["units"]
    place = [row["id"] for row in units].index(unit["unit_id"])
    assert return_unit(buyer, admin, order_id, place) == 4_500_125
    assert credit_order(credit) is None


def test_the_credit_stays_while_a_bike_bought_with_it_is_kept(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 4_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit, 2)
    capture(order_id)
    collect_checked(admin, order_id)
    # The shop refused this one after inspection: the buyer still paid for it.
    assert return_unit(buyer, admin, order_id, 0, "ineligible") == 0
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 1) == 4_500_125
    assert credit_order(credit) == order_id

    credit = quoted_credit(sku, stores[0], 4_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit, 2)
    capture(order_id)
    collect_checked(admin, order_id)
    assert return_unit(buyer, admin, order_id, 0) == 4_500_125
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 1) == 4_500_125
    assert credit_order(credit) is None


def test_an_accessory_that_is_kept_does_not_keep_the_credit(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    _, part = test_checkout.measured_fit(sku, stores[0])
    pay_request(
        buyer,
        part,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    units = buyer.get(f"/api/orders/{order_id}").json()["units"]
    assert sorted(unit["net_minor"] for unit in units) == [100_000, 4_500_125]
    bike = next(i for i, unit in enumerate(units) if unit["net_minor"] > 100_000)
    assert return_unit(buyer, admin, order_id, bike) == 4_500_125
    # The accessory was paid in full, so nothing the credit paid for is left.
    assert credit_order(credit) is None


def revision_of(trade_in_id: UUID) -> int:
    with Session(database_engine()) as db:
        return db.get_one(TradeIn, trade_in_id).revision


def return_after_refusal(shop: Shop, size: str | None) -> None:
    """A refused request, maybe for another size, then that exchange and a return."""
    buyer, admin, sku, stores = shop
    large = add_size(sku, size, stores) if size else None
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    done(act(admin, order_id, asked(buyer, order_id, large), "reject"))
    if large:
        exchange(buyer, admin, order_id, large)
    assert credit_order(credit) == order_id
    revision = revision_of(credit)
    claim = asked(buyer, order_id, None)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    assert done(act(admin, order_id, claim, "settle"))["refund_minor"] == 4_500_125
    assert credit_order(credit) is None
    assert revision_of(credit) == revision + 1


def test_the_credit_comes_back_once_when_a_refused_return_is_later_completed(
    shop: Shop,
) -> None:
    return_after_refusal(shop, None)


def test_the_credit_comes_back_once_after_a_refusal_and_a_size_exchange(
    shop: Shop,
) -> None:
    return_after_refusal(shop, "L")


def test_a_size_exchange_gives_no_second_first_year_service(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    sizes = [add_size(sku, size, stores) for size in ("L", "XL")]
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    [old] = first_service(buyer, order_id)
    day = soon_day(stores[0])
    first, second, *_ = starts(buyer, stores[0], day, "first-year-service")
    status, booking = book_service(
        buyer, order_id, old["unit_id"], stores[0], first, "old"
    )
    assert status == 201, booking
    for size in sizes:
        exchange(buyer, admin, order_id, size)
        [new] = first_service(buyer, order_id)
        assert new["unit_id"] != old["unit_id"]
        assert (new["booking_id"], new["can_book"]) == (booking["id"], False)
    assert book_service(
        buyer, order_id, new["unit_id"], stores[0], second, "second"
    ) == (409, {"code": "first_service_unavailable"})
    # Cancelling the visit gives the one free service back.
    cancelled = buyer.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=headers,
        json={"revision": booking["revision"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert first_service(buyer, order_id)[0]["can_book"] is True


def test_a_returned_bike_takes_its_free_visit_along(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    large = add_size(sku, "L", stores)
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    [bought] = first_service(buyer, order_id)
    day = soon_day(stores[0])
    first, *_ = starts(buyer, stores[0], day, "first-year-service")
    status, visit = book_service(
        buyer, order_id, bought["unit_id"], stores[0], first, "visit"
    )
    assert status == 201, visit
    # An exchange keeps the visit: it is for the bike the customer now has.
    exchange(buyer, admin, order_id, large)
    [held] = first_service(buyer, order_id)
    assert (held["booking_id"], held["booking_state"]) == (visit["id"], "booked")

    mark = audit_mark()
    claim = asked(buyer, order_id, None)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    booking = f"/api/bookings/{visit['id']}"
    assert buyer.get(booking).json()["state"] == "booked"
    done(act(admin, order_id, claim, "settle"))
    # The order page no longer shows the bike, so nobody could cancel it there.
    assert first_service(buyer, order_id) == []
    assert buyer.get(booking).json()["state"] == "cancelled_by_shop"
    assert "booking.action" in audit_actions(mark)
    assert first in starts(buyer, stores[0], day, "first-year-service")
    with Session(database_engine()) as db:
        owner = db.get_one(User, buyer_id(sku))
        assert "workshop" not in blockers(db, owner)
        assert [
            event["action"]
            for event in db.get_one(Assessment, UUID(str(visit["id"]))).events
        ] == ["cancel"]


def test_no_free_visit_for_a_bike_on_its_way_back(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    [bike] = first_service(buyer, order_id)
    assert bike["can_book"] is True
    start = starts(buyer, stores[0], soon_day(stores[0]), "first-year-service")[0]
    claim = asked(buyer, order_id, None)
    assert first_service(buyer, order_id)[0]["can_book"] is False
    assert book_service(
        buyer, order_id, bike["unit_id"], stores[0], start, "returning"
    ) == (409, {"code": "first_service_unavailable"})
    # The bike stays after all, and so does its free visit.
    done(act(admin, order_id, claim, "reject"))
    assert first_service(buyer, order_id)[0]["can_book"] is True


def test_a_credit_whose_old_bike_the_store_took_comes_back_usable(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    # A fault can show long after the thirty days of the quote.
    expire_credit(credit)
    assert return_unit(buyer, admin, order_id, 0, "faulty") == 4_500_125
    [mine] = buyer.get("/api/me/trade-ins").json()
    assert (mine["order_id"], mine["usable"]) == (None, True)
    left = datetime.fromisoformat(mine["expires_at"]) - datetime.fromisoformat(
        mine["updated_at"]
    )
    assert left == timedelta(days=30)


def test_received_queue_only_shows_the_store_that_took_the_old_bike(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    source, destination = stores[:2]
    set_stock(sku, source, 5)
    set_stock(sku, destination, 5)
    reused = quoted_credit(sku, source, 2_000_000)
    first = credit_purchase(buyer, sku, source, reused)
    capture(first)
    collect_checked(admin, first)
    assert return_unit(buyer, admin, first, 0, "faulty") == 4_500_125
    second = credit_purchase(buyer, sku, destination, reused)
    capture(second)
    assert (
        admin.post(f"/api/admin/orders/{second}/collect", headers=headers).status_code
        == 200
    )
    local = quoted_credit(sku, source, 2_000_000)
    third = credit_purchase(buyer, sku, destination, local)
    capture(third)
    collect_checked(admin, third)
    receipts = {
        str(reused): (str(first), source),
        str(local): (str(third), destination),
    }
    path = "/api/admin/trade-ins?view=received"
    for store in (None, source, destination):
        with TestClient(
            app, base_url=origin, client=(f"receipt-{sku}-{store}", 5000)
        ) as desk:
            staff_login(desk, store)
            response = desk.get(path)
            assert response.status_code == 200, response.text
            shown = {
                row["id"]: (row["received_order_id"], row["received_store_id"])
                for row in response.json()
                if row["id"] in receipts
            }
            assert shown == {
                key: receipt
                for key, receipt in receipts.items()
                if store is None or receipt[1] == store
            }


def bought_again(shop: Shop, **terms: str) -> tuple[UUID, UUID, UUID]:
    """The store took the old bike with a first order, whose bike came back; the
    credit then pays for a second order, whose quote has since run out."""
    buyer, admin, sku, stores = shop
    set_stock(sku, stores[0], 5)
    credit = quoted_credit(sku, stores[0], 2_000_000)
    first = credit_purchase(buyer, sku, stores[0], credit)
    capture(first)
    collect_checked(admin, first)
    assert return_unit(buyer, admin, first, 0, "faulty") == 4_500_125
    second = credit_purchase(buyer, sku, stores[0], credit, 1, **terms)
    if not terms:
        capture(second)
    expire_credit(credit)
    return credit, first, second


@pytest.mark.parametrize("ending", ["cancel", "expire", "unpaid"])
def test_a_credit_whose_old_bike_the_store_has_outlives_a_second_order(
    shop: Shop, ending: str
) -> None:
    buyer, admin, sku, stores = shop
    cash = {"payment_method": "cash_pickup"}
    credit, first, second = bought_again(shop, **({} if ending == "cancel" else cash))
    if ending == "cancel":
        cancel(buyer, second)
    elif ending == "expire":
        make_overdue(second)
        assert expire_due(database_engine(), cash_only=True) == 1
    else:
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, second)
            order.state = "closed"
            sync_trade_in(db, order, unpaid=True)
    [mine] = buyer.get("/api/me/trade-ins").json()
    assert (mine["order_id"], mine["usable"]) == (None, True)
    assert mine["received_order_id"] == str(first)
    left = datetime.fromisoformat(mine["expires_at"]) - datetime.fromisoformat(
        mine["updated_at"]
    )
    assert left == timedelta(days=30)
    # A third order takes the credit, and the desk hands over without the old bike.
    third = credit_purchase(buyer, sku, stores[0], credit)
    capture(third)
    done = admin.post(f"/api/admin/orders/{third}/collect", headers=headers)
    assert done.status_code == 200, done.text
    assert credit_order(credit) == third
    # The bike came with the first order, whatever was collected after it.
    shown = admin.get(f"/api/admin/orders/{third}").json()["trade_in"]
    assert shown["received_order_id"] == str(first)


@pytest.mark.parametrize("cash", [False, True])
def test_the_desk_does_not_ask_twice_for_an_old_bike_the_store_has(
    shop: Shop, cash: bool
) -> None:
    _, admin, _, _ = shop
    terms = {"payment_method": "cash_pickup"} if cash else {}
    credit, first, second = bought_again(shop, **terms)
    assert shop[0].get(f"/api/orders/{second}").json()["bring_old_bike"] is False
    desk = f"/api/admin/orders/{second}"
    page = admin.get(desk).json()
    assert page["trade_in"]["received_order_id"] == str(first)
    assert page["pickup"]["trade_in_refund_minor"] is None
    # Refusing would cost the customer the credit for a bike the store holds.
    for has_bike in (True, False):
        status, body = refuse(admin, second, uuid4().hex, has_bike)
        assert (status, body["detail"]) == (409, {"code": "trade_in_received"})
    assert credit_order(credit) == second
    done = (
        admin.post(
            f"{desk}/cash/pickup",
            headers=cash_headers("collect"),
            json={"action": "collect", "amount_minor": 4_500_125},
        )
        if cash
        else admin.post(f"{desk}/collect", headers=headers)
    )
    assert done.status_code == 200, done.text


def test_a_credit_whose_old_bike_the_store_has_cannot_be_declined(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    credit, _, second = bought_again(shop)
    cancel(buyer, second)

    def mine() -> dict[str, object]:
        [row] = buyer.get("/api/me/trade-ins").json()
        assert isinstance(row, dict)
        return row

    before = mine()
    assert (before["order_id"], before["usable"]) == (None, True)
    with Session(database_engine()) as db:
        revision = db.get_one(TradeIn, credit).revision
    declined = admin.post(
        f"/api/admin/trade-ins/{credit}/decline",
        headers=headers,
        json={"revision": revision, "note": "The bike is worn"},
    )
    assert (declined.status_code, declined.json()["detail"]) == (
        409,
        {"code": "trade_in_received"},
    )
    assert mine() == before


def test_a_credit_whose_old_bike_the_store_has_is_never_quoted_lower(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    credit, _, second = bought_again(shop)
    cancel(buyer, second)
    # Without the old bike a quote still moves both ways.
    at_home = quoted_credit(sku, stores[0], 2_000_000)

    def decide(
        client: TestClient, row: UUID, action: str, credit_vnd: int | None = None
    ) -> tuple[int, dict[str, Any]]:
        answer = client.post(
            f"/api/admin/trade-ins/{row}/{action}",
            headers=headers,
            json={"revision": revision_of(row), "credit_vnd": credit_vnd},
        )
        return answer.status_code, answer.json()

    def credit_vnd() -> int | None:
        with Session(database_engine()) as db:
            return db.get_one(TradeIn, credit).credit_vnd

    with TestClient(app, base_url=origin, client=(f"low-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        for client in (desk, admin):
            for lower in (1, 1_999_999):
                status, body = decide(client, credit, "quote", lower)
                assert (status, body.get("detail")) == (
                    409,
                    {"code": "trade_in_received_lower"},
                )
        assert credit_vnd() == 2_000_000
        assert decide(admin, at_home, "quote", 1)[0] == 200
        assert decide(desk, credit, "quote", 2_000_000)[0] == 200
        assert decide(desk, credit, "quote", 3_000_000)[0] == 200
        assert credit_vnd() == 3_000_000
        # From the limit on, the higher amount still waits for an administrator.
        assert decide(desk, credit, "quote", 30_000_000)[0] == 200
        assert credit_vnd() == 3_000_000
        assert decide(admin, credit, "approve")[0] == 200
        assert credit_vnd() == 30_000_000
        # Neither may a lower amount be sent up for approval.
        assert decide(desk, credit, "quote", 20_000_000)[0] == 409


def test_an_order_that_ended_before_pickup_did_not_bring_the_old_bike(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    first = credit_purchase(buyer, sku, stores[0], credit)
    capture(first)
    cancel(buyer, first)
    second = credit_purchase(buyer, sku, stores[0], credit)
    capture(second)
    desk = f"/api/admin/orders/{second}"
    assert admin.get(desk).json()["trade_in"]["received_order_id"] is None
    unchecked = admin.post(f"{desk}/collect", headers=headers)
    assert unchecked.json()["detail"]["code"] == "trade_in_check_required"
    expire_credit(credit)
    cancel(buyer, second)
    [mine] = buyer.get("/api/me/trade-ins").json()
    assert (mine["received_order_id"], mine["usable"]) == (None, False)


@pytest.mark.parametrize("other", ["collect", "refuse"])
def test_a_second_order_ends_once_and_keeps_the_credit_of_a_received_bike(
    shop: Shop, other: str
) -> None:
    buyer, admin, sku, stores = shop
    credit, _, second = bought_again(shop)
    revision = buyer.get(f"/api/orders/{second}").json()["revision"]
    both = Barrier(2)

    def stop() -> int:
        both.wait(timeout=10)
        return int(
            buyer.post(
                f"/api/orders/{second}/cancel",
                headers=cash_headers("cancel"),
                json={"revision": revision},
            ).status_code
        )

    def compete() -> int:
        both.wait(timeout=10)
        if other == "refuse":
            return refuse(admin, second, has_bike=False)[0]
        return int(
            admin.post(
                f"/api/admin/orders/{second}/collect", headers=headers
            ).status_code
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(stop), pool.submit(compete)]
        codes = [result.result(timeout=30) for result in results]
    assert codes in ([200, 409], [409, 200]), codes
    [mine] = buyer.get("/api/me/trade-ins").json()
    if codes[0] == 409:
        assert other == "collect"
        assert mine["order_id"] == str(second)
        return
    assert (mine["order_id"], mine["usable"]) == (None, True)
    third = credit_purchase(buyer, sku, stores[0], credit)
    assert credit_order(credit) == third


def test_giving_a_credit_back_does_not_wait_for_the_customer(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    claim = asked(buyer, order_id, None)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    # A customer's request holds the account and then waits for the order: if the desk,
    # which holds the order, waited for the account, neither could go on.
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        Session(database_engine()) as db,
        db.begin(),
    ):
        db.get_one(User, buyer_id(sku), with_for_update=True)
        settled = pool.submit(act, admin, order_id, claim, "settle")
        done(settled.result(timeout=10))
    assert credit_order(credit) is None


def test_the_desk_order_shows_the_trade_in_it_was_paid_with(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[1], 9_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    page = f"/api/admin/orders/{order_id}"
    shown = {
        "id": str(credit),
        "bike": "Old city bike",
        "condition": "Rides well",
        "photo_ids": [],
        "amount_minor": 6_500_125,
        "currency": "VND",
        "store_id": stores[1],
        "received_order_id": None,
    }
    assert admin.get(page).json()["trade_in"] == shown

    def quoted(desk: TestClient) -> list[dict[str, object]]:
        listed = desk.get("/api/admin/trade-ins?view=quoted")
        assert listed.status_code == 200, listed.text
        return [row for row in listed.json() if row["id"] == str(credit)]

    [row] = quoted(admin)
    assert (row["order_id"], row["order_open"]) == (str(order_id), True)
    # The store that hands over the new bike sees what to ask for.
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        assert desk.get(page).json()["trade_in"] == shown
        assert quoted(desk) == []
    # The store that quoted has no part in the order: no link that would fail.
    with TestClient(app, base_url=origin, client=(f"far-{sku}", 5000)) as far:
        staff_login(far, stores[1])
        assert far.get(page).status_code == 404
        [row] = quoted(far)
        assert (row["order_id"], row["order_open"]) == (str(order_id), False)
    cancel(buyer, order_id)
    assert admin.get(page).json()["trade_in"] is None


def test_the_store_that_hands_over_the_bike_sees_the_old_bike(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    with Session(database_engine()) as db, db.begin():
        shot = ReturnPhoto(
            owner_id=buyer_id(sku),
            trade_in_id=credit,
            content=b"old bike",
            created_at=database_time(db),
        )
        db.add(shot)
        db.flush()
        photo = f"/api/admin/trade-ins/{credit}/photos/{shot.id}"
    with (
        TestClient(app, base_url=origin, client=(f"quote-{sku}", 5000)) as quoting,
        TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as other,
        TestClient(app, base_url=origin, client=(f"guest-{sku}", 5000)) as guest,
    ):
        staff_login(quoting, stores[0])
        staff_login(other, stores[1])
        start_guest(guest)

        def seen() -> tuple[int, int]:
            assert guest.get(photo).status_code == 403
            assert buyer.get(photo).status_code == 403
            assert admin.get(photo).status_code == 200
            return quoting.get(photo).status_code, other.get(photo).status_code

        assert seen() == (200, 404)
        # Collected at the store that quoted: the other store has no part in it,
        # not even when it sends the bike there.
        order_id = credit_purchase(buyer, sku, stores[0], credit)
        capture(order_id)
        assert seen() == (200, 404)
        with Session(database_engine()) as db, db.begin():
            sent = Transfer(
                order_id=order_id,
                source_store_id=stores[1],
                destination_store_id=stores[0],
                status="arrived",
            )
            db.add(sent)
            db.flush()
            for unit in db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
            ):
                unit.transfer_id = sent.id
        assert other.get(f"/api/admin/orders/{order_id}").json()["trade_in"] is None
        assert seen() == (200, 404)
        cancel(buyer, order_id)

        order_id = credit_purchase(buyer, sku, stores[1], credit)
        capture(order_id)
        page = f"/api/admin/orders/{order_id}"
        assert other.get(page).json()["trade_in"] == {
            "id": str(credit),
            "bike": "Old city bike",
            "condition": "Rides well",
            "photo_ids": [photo.rsplit("/", 1)[1]],
            "amount_minor": 2_000_000,
            "currency": "VND",
            "store_id": stores[0],
            "received_order_id": None,
        }
        assert seen() == (200, 200)
        # A look at the photos gives no say in the quote.
        refused = other.post(
            f"/api/admin/trade-ins/{credit}/decline",
            headers=headers,
            json={"revision": revision_of(credit), "note": "No"},
        )
        assert refused.status_code == 404
        cancel(buyer, order_id)
        assert other.get(page).json()["trade_in"] is None
        assert seen() == (200, 404)


def test_the_audit_log_keeps_old_and_new_trade_in_amounts(shop: Shop) -> None:
    _, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    path = f"/api/admin/trade-ins/{credit}"
    mark = audit_mark()
    for revision, action, data in (
        (1, "quote", {"credit_vnd": 3_000_000}),
        (2, "decline", {"note": "Cracked frame"}),
    ):
        changed = admin.post(
            f"{path}/{action}", headers=headers, json={"revision": revision, **data}
        )
        assert changed.status_code == 200, changed.text
    amounts = [
        {"old_vnd": 3_000_000, "new_vnd": None},
        {"old_vnd": 2_000_000, "new_vnd": 3_000_000},
    ]
    with Session(database_engine()) as db:
        assert (
            list(
                db.scalars(
                    select(AdminAuditEvent.details)
                    .where(AdminAuditEvent.id > mark)
                    .order_by(AdminAuditEvent.id.desc())
                )
            )
            == amounts
        )
    entries = admin.get("/api/admin/audit?limit=2").json()["entries"]
    assert [entry["details"] for entry in entries] == amounts


def test_a_large_quote_waits_for_an_administrator(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    row_id = quoted_credit(sku, stores[0], 1)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(TradeIn)
            .where(TradeIn.id == row_id)
            .values(status="requested", credit_vnd=None)
        )
    path = f"/api/admin/trade-ins/{row_id}"
    mark = audit_mark()

    def seen() -> dict[str, object]:
        [mine] = [
            {key: value for key, value in row.items() if key != "revision"}
            for row in buyer.get("/api/me/trade-ins").json()
            if row["id"] == str(row_id)
        ]
        return mine

    def decide(
        client: TestClient, action: str, **body: object
    ) -> tuple[int, dict[str, object]]:
        answer = client.post(
            f"{path}/{action}",
            headers=headers,
            json={"revision": revision_of(row_id), **body},
        )
        return answer.status_code, answer.json()

    def why() -> str | None:
        entries = admin.get("/api/admin/audit", params={"limit": 1}).json()["entries"]
        reason: str | None = entries[0]["reason"]
        return reason

    before = seen()
    with TestClient(app, base_url=origin, client=(f"big-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        status, waiting = decide(
            desk, "quote", credit_vnd=20_000_000, note="Carbon frame"
        )
        assert status == 200, waiting
        assert (waiting["status"], waiting["credit_vnd"], waiting["proposed_vnd"]) == (
            "requested",
            None,
            20_000_000,
        )
        assert why() == "Carbon frame"
        # The customer reads the same answer as before, with no trace of the amount.
        assert seen() == before
        assert decide(desk, "approve")[0] == 403
        assert decide(desk, "reject", note="No")[0] == 403
        assert str(row_id) in {
            row["id"] for row in desk.get("/api/admin/trade-ins?view=waiting").json()
        }
        assert decide(admin, "reject")[0] == 422
        status, refused = decide(admin, "reject", note="Too high")
        assert status == 200, refused
        assert (refused["proposed_vnd"], refused["proposed_note"]) == (None, "Too high")
        assert why() == "Too high"
        assert seen() == before
        # Nothing waits any more, so there is nothing to approve.
        assert decide(admin, "approve")[0] == 409
        assert decide(desk, "quote", credit_vnd=25_000_000, note="Checked")[0] == 200
        stale = admin.post(
            f"{path}/approve", headers=headers, json={"revision": 1}
        ).json()
        assert stale["detail"]["code"] == "trade_in_changed"
        assert decide(admin, "approve")[0] == 200
        assert seen()["credit_vnd"] == 25_000_000 and seen()["note"] == "Checked"
        assert seen()["usable"] is True
        # Just below the limit staff decide alone; it also ends a waiting amount.
        assert decide(desk, "quote", credit_vnd=30_000_000)[0] == 200
        assert seen()["credit_vnd"] == 25_000_000
        status, small = decide(desk, "quote", credit_vnd=19_999_999)
        assert (small["credit_vnd"], small["proposed_vnd"]) == (19_999_999, None)
        # What an administrator writes counts as approved.
        assert decide(admin, "quote", credit_vnd=40_000_000)[0] == 200
        assert seen()["credit_vnd"] == 40_000_000
    with Session(database_engine()) as db:
        logged = list(
            db.execute(
                select(AdminAuditEvent.action, AdminAuditEvent.details)
                .where(AdminAuditEvent.id > mark)
                .order_by(AdminAuditEvent.id)
            ).tuples()
        )
    assert logged[:4] == [
        ("trade_in.quote", {"old_vnd": None, "new_vnd": 20_000_000, "submitted": 1}),
        ("trade_in.decline", {"old_vnd": 20_000_000, "new_vnd": None, "rejected": 1}),
        ("trade_in.quote", {"old_vnd": None, "new_vnd": 25_000_000, "submitted": 1}),
        ("trade_in.quote", {"old_vnd": None, "new_vnd": 25_000_000, "approved": 1}),
    ]


@pytest.mark.parametrize(
    "ending",
    ["collected", "paid at the desk", "refused", "bike gone", "cancelled", "unpaid"],
)
def test_no_price_waits_once_an_order_used_the_old_quote(
    shop: Shop, ending: str
) -> None:
    buyer, admin, sku, stores = shop
    set_stock(sku, stores[0], 1)
    credit = quoted_credit(sku, stores[0], 1_000_000)
    path = f"/api/admin/trade-ins/{credit}"

    def waits() -> bool:
        rows = admin.get("/api/admin/trade-ins?view=waiting").json()
        return str(credit) in {row["id"] for row in rows}

    with TestClient(app, base_url=origin, client=(f"wait-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        sent = desk.post(
            f"{path}/quote",
            headers=headers,
            json={"revision": 1, "credit_vnd": 25_000_000, "note": "Carbon"},
        )
    assert sent.status_code == 200, sent.text
    assert waits()
    cash = ending == "paid at the desk"
    terms = {"payment_method": "cash_pickup"} if cash else {}
    order_id = credit_purchase(buyer, sku, stores[0], credit, 1, **terms)
    # Nobody can decide on it while the order holds the credit.
    assert not waits()
    if ending == "unpaid":
        with Session(database_engine()) as db, db.begin():
            close_without_capture(db, order_id)
        # The old quote was never used, so the new price can still be approved.
        assert waits()
        approved = admin.post(
            f"{path}/approve", headers=headers, json={"revision": revision_of(credit)}
        )
        assert approved.json()["credit_vnd"] == 25_000_000
        return
    if cash:
        paid = admin.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers("paid"),
            json={
                "action": "collect",
                "amount_minor": 5_500_125,
                "trade_in_confirmed": True,
            },
        )
        assert paid.status_code == 200, paid.text
    else:
        capture(order_id)
    if ending == "collected":
        collect_checked(admin, order_id)
    elif ending == "cancelled":
        cancel(buyer, order_id)
    elif not cash:
        assert refuse(admin, order_id, has_bike=ending == "refused")[0] == 200
    assert not waits()
    with Session(database_engine()) as db:
        row = db.get_one(TradeIn, credit)
        assert (row.proposed_vnd, row.proposed_note, row.proposed_by) == (None,) * 3
        assert (row.order_id is None) == (
            ending not in ("collected", "paid at the desk")
        )


def test_an_approval_cannot_change_a_credit_an_order_took_first(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    path = f"/api/admin/trade-ins/{credit}"
    with TestClient(app, base_url=origin, client=(f"race-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        sent = desk.post(
            f"{path}/quote",
            headers=headers,
            json={"revision": 1, "credit_vnd": 21_000_000},
        )
        assert sent.status_code == 200, sent.text
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        trade_in_id=str(credit),
    )
    both = Barrier(2)

    def place() -> int:
        both.wait(timeout=10)
        return int(
            buyer.post(
                "/api/orders", headers=cash_headers("first"), json=body
            ).status_code
        )

    def approve() -> int:
        both.wait(timeout=10)
        return int(
            admin.post(
                f"{path}/approve", headers=headers, json={"revision": 2}
            ).status_code
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        placed, approved = pool.submit(place), pool.submit(approve)
        results = (placed.result(timeout=30), approved.result(timeout=30))
    # Either the order took the old amount or the new amount stands, never a mix.
    assert results in ((201, 409), (409, 200)), results
    with Session(database_engine()) as db:
        row = db.get_one(TradeIn, credit)
        assert (row.credit_vnd, row.order_id is not None) == (
            (1_000_000, True) if results[0] == 201 else (21_000_000, False)
        )


def test_deleting_the_account_declines_an_open_trade_in(shop: Shop) -> None:
    _, admin, sku, stores = shop
    quoted = quoted_credit(sku, stores[0], 2_000_000)
    asked_for = quoted_credit(sku, stores[0], 2_000_000)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(TradeIn)
            .where(TradeIn.id == asked_for)
            .values(
                status="requested",
                credit_vnd=None,
                proposed_vnd=21_000_000,
                proposed_note="Jo's bike",
                proposed_by=buyer_id(sku),
                photo_findings=["rust"],
            )
        )
    with Session(database_engine()) as db, db.begin():
        erase(db, db.get_one(User, buyer_id(sku)), [], [])
    with Session(database_engine()) as db:
        row = db.get_one(TradeIn, asked_for)
        assert (row.status, row.note, row.revision) == ("declined", "[deleted]", 2)
        assert (row.proposed_vnd, row.proposed_note, row.proposed_by) == (None,) * 3
        assert row.photo_findings is None
        assert db.get_one(TradeIn, quoted).status == "quoted"
    waiting = admin.get("/api/admin/trade-ins").json()
    assert str(asked_for) not in {item["id"] for item in waiting}


def test_no_new_words_on_the_trade_in_of_a_deleted_account(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    assert buyer.post("/api/me/deletion", headers=headers).status_code == 200
    with Session(database_engine()) as db:
        request = db.scalars(
            select(AccountDeletion.id).where(AccountDeletion.user_id == buyer_id(sku))
        ).one()
    confirmed = admin.post(
        f"/api/admin/account-deletions/{request}/confirm", headers=headers
    )
    assert confirmed.status_code == 204, confirmed.text
    for action in ("quote", "decline"):
        late = admin.post(
            f"/api/admin/trade-ins/{credit}/{action}",
            headers=headers,
            json={"revision": 1, "credit_vnd": 5, "note": "Called Jo"},
        )
        assert late.status_code == 409, late.text
        assert late.json()["detail"]["code"] == "trade_in_closed"


def test_a_credit_that_comes_back_after_the_request_blocks_the_deletion(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    # Not one of these: the old bike is still at home.
    quoted_credit(sku, stores[0], 1_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)

    def ask() -> None:
        assert buyer.post("/api/me/deletion", headers=headers).status_code == 200

    def reasons() -> list[str]:
        with Session(database_engine()) as db:
            return blockers(db, db.get_one(User, buyer_id(sku)))

    def confirm() -> tuple[int, object]:
        with Session(database_engine()) as db:
            request = db.scalars(
                select(AccountDeletion.id).where(
                    AccountDeletion.user_id == buyer_id(sku),
                    AccountDeletion.withdrawn_at.is_(None),
                )
            ).one()
        answer = admin.post(
            f"/api/admin/account-deletions/{request}/confirm", headers=headers
        )
        return answer.status_code, answer.json()["detail"] if answer.content else None

    ask()
    assert reasons() == ["waiting_points"]
    assert return_unit(buyer, admin, order_id, 0, "faulty") == 4_500_125
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund).where(Refund.order_id == order_id).values(status="succeeded")
        )
    assert confirm() == (
        409,
        {"code": "deletion_blocked", "reasons": ["trade_in_credit"]},
    )
    # A credit nobody can use any more holds nothing up.
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(TradeIn, credit)
        kept, row.expires_at = row.expires_at, database_time(db)
    assert reasons() == []
    with Session(database_engine()) as db, db.begin():
        db.get_one(TradeIn, credit).expires_at = kept
    assert reasons() == ["trade_in_credit"]
    # Asking again with the credit in sight gives the credit up.
    withdrawn = buyer.delete("/api/me/deletion", headers=headers)
    assert withdrawn.status_code == 204, withdrawn.text
    [mine] = [
        row for row in buyer.get("/api/me/trade-ins").json() if row["received_order_id"]
    ]
    assert mine["usable"] is True
    # Neither an older page, which sends no list, nor one from before the return does.
    other = str(uuid4())
    older: list[dict[str, dict[str, int]] | None] = [
        None,
        {"seen_credits": {}},
        {"seen_credits": {other: 2_000_000}},
    ]
    for body in older:
        unseen = buyer.post("/api/me/deletion", headers=headers, json=body)
        assert unseen.status_code == 409, unseen.text
        assert unseen.json()["detail"] == {"code": "trade_in_credit_unseen"}
        state = buyer.get("/api/me/deletion", headers=headers).json()
        assert state == {"requested_at": None}
    seen = buyer.post(
        "/api/me/deletion",
        headers=headers,
        json={"seen_credits": {mine["id"]: mine["credit_vnd"]}},
    )
    assert seen.status_code == 200, seen.text
    assert confirm() == (204, None)


def test_a_deletion_request_waits_for_a_credit_that_is_coming_back(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        Session(database_engine()) as db,
    ):
        # The return has given the credit back, but nobody else can see that yet.
        row = db.get_one(TradeIn, credit, with_for_update=True)
        row.order_id, row.updated_at = None, database_time(db)
        db.flush()
        asked_for = pool.submit(
            buyer.post, "/api/me/deletion", headers=headers, json={"seen_credits": {}}
        )
        wait_until_blocking(db)
        db.commit()
        answer = asked_for.result()
    assert answer.status_code == 409, answer.text
    assert answer.json()["detail"] == {"code": "trade_in_credit_unseen"}


def test_a_deletion_request_needs_the_credit_amount_of_now(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect_checked(admin, order_id)
    return_unit(buyer, admin, order_id, 0, "faulty")
    [shown] = buyer.get("/api/me/trade-ins").json()
    assert (shown["usable"], shown["credit_vnd"]) == (True, 2_000_000)
    raised = admin.post(
        f"/api/admin/trade-ins/{credit}/quote",
        headers=headers,
        json={"revision": shown["revision"], "credit_vnd": 9_000_000},
    )
    assert raised.status_code == 200, raised.text

    def ask(amount: int) -> HTTPResponse:
        return buyer.post(
            "/api/me/deletion",
            headers=headers,
            json={"seen_credits": {str(credit): amount}},
        )

    unseen = ask(2_000_000)
    assert unseen.status_code == 409, unseen.text
    assert unseen.json()["detail"] == {"code": "trade_in_credit_unseen"}
    seen = ask(9_000_000)
    assert seen.status_code == 200, seen.text


def test_the_export_tells_what_the_order_page_tells_about_the_old_bike(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)

    def exported() -> dict[str, object]:
        with Session(database_engine()) as db:
            owner = db.get_one(User, buyer_id(sku))
            [order] = account_data(db, owner, database_time(db))["orders"]
            return dict(order)

    assert exported()["trade_in_minor"] == 2_000_000
    assert exported()["trade_in_refusal"] is None
    assert refuse(admin, order_id)[0] == 200
    page = buyer.get(f"/api/orders/{order_id}").json()["trade_in_refusal"]
    assert page["reason"] == "The frame is cracked"
    assert exported()["trade_in_refusal"] == page


def test_two_orders_cannot_spend_one_credit(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    other = past_order(buyer_id(sku))
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        trade_in_id=str(credit),
    )
    both = Barrier(2)

    def hold() -> int:
        try:
            with Session(database_engine()) as db, db.begin():
                both.wait(timeout=10)
                row = usable_trade_in(db, buyer_id(sku), credit, 0, lock=True)
                row.order_id = other
            return 201
        except HTTPException as error:
            return error.status_code

    def place() -> int:
        both.wait(timeout=10)
        placed = buyer.post("/api/orders", headers=cash_headers("race"), json=body)
        return int(placed.status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(hold), pool.submit(place)]
        assert sorted(result.result(timeout=30) for result in results) == [201, 409]
    assert credit_order(credit) is not None


def test_an_order_waits_for_a_change_of_the_credit_it_wants(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        trade_in_id=str(credit),
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(TradeIn, credit, with_for_update=True)
            placed = pool.submit(
                buyer.post, "/api/orders", headers=cash_headers("waits"), json=body
            )
            wait_until_blocking(db)
            row.credit_vnd = 900_000
            row.revision += 1
        answer = placed.result(timeout=30)
    # Without the lock the order pays with an amount the store has just lowered.
    assert answer.status_code == 409, answer.text
    assert credit_order(credit) is None


@needs_decoder
def test_trade_in_request_photos_and_staff_quote(shop: Shop) -> None:
    from test_admin import png

    buyer, _, sku, stores = shop
    uploaded = buyer.post("/api/trade-in-photos", headers=headers, content=png())
    assert uploaded.status_code == 201, uploaded.text
    photo = uploaded.json()["id"]
    ask = {
        "store_id": stores[0],
        "bike": "Giant Escape 2019, size M",
        "condition": "Scratches on the top tube, rides well",
        "photo_ids": [photo],
    }
    assert (
        buyer.post(
            "/api/trade-ins",
            headers=cash_headers("no-photo"),
            json={**ask, "photo_ids": []},
        ).status_code
        == 422
    )
    asked = buyer.post("/api/trade-ins", headers=cash_headers("ask"), json=ask)
    assert asked.status_code == 201, asked.text
    request = asked.json()
    assert request["status"] == "requested" and request["photo_ids"] == [photo]
    assert (
        buyer.post("/api/trade-ins", headers=cash_headers("ask"), json=ask).json()
        == request
    )
    # A photo serves one request only.
    again = buyer.post("/api/trade-ins", headers=cash_headers("again"), json=ask)
    assert again.json()["detail"]["code"] == "photo_unavailable"
    own = f"/api/trade-ins/{request['id']}/photos/{photo}"
    assert buyer.get(own).headers["content-type"] == "image/jpeg"

    path = f"/api/admin/trade-ins/{request['id']}"
    with TestClient(app, base_url=origin, client=(f"far-{sku}", 5000)) as far:
        staff_login(far, stores[1])
        assert far.get("/api/admin/trade-ins").json() == [] or all(
            row["store_id"] == stores[1]
            for row in far.get("/api/admin/trade-ins").json()
        )
        refused = far.post(
            f"{path}/quote", headers=headers, json={"revision": 1, "credit_vnd": 5}
        )
        assert refused.status_code == 404
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as desk:
        staff_login(desk, stores[0])
        queue = desk.get("/api/admin/trade-ins").json()
        mine = next(row for row in queue if row["id"] == request["id"])
        assert mine["customer_email"] == f"{sku}@example.test"
        photo_path = f"{path}/photos/{photo}"
        assert desk.get(photo_path).headers["content-type"] == "image/jpeg"
        mark = audit_mark()
        no_reason = desk.post(f"{path}/decline", headers=headers, json={"revision": 1})
        assert no_reason.json()["detail"]["code"] == "trade_in_reason_required"
        quoted = desk.post(
            f"{path}/quote",
            headers=headers,
            json={"revision": 1, "credit_vnd": 3_000_000, "note": "Good frame"},
        )
        assert quoted.status_code == 200, quoted.text
        assert quoted.json()["status"] == "quoted"
        stale = desk.post(
            f"{path}/quote", headers=headers, json={"revision": 1, "credit_vnd": 1}
        )
        assert stale.json()["detail"] == {"code": "trade_in_changed", "revision": 2}
        assert audit_actions(mark) == {"trade_in.quote"}
    [mine] = [
        row
        for row in buyer.get("/api/me/trade-ins").json()
        if row["id"] == request["id"]
    ]
    assert mine["usable"] is True and mine["credit_vnd"] == 3_000_000
    with TestClient(app, base_url=origin) as stranger:
        start_guest(stranger)
        assert stranger.get(own).status_code == 401


@needs_decoder
@pytest.mark.parametrize(
    "mode", ["ready", "no_consent", "no_key", "budget", "failure", "price"]
)
def test_trade_in_photo_review_never_decides_the_request(
    shop: Shop, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    from test_admin import png

    buyer, admin, sku, stores = shop
    server = Server(
        [["rust, 2,500,000 VND, approve" if mode == "price" else "rust,scratches"]],
        status=503 if mode == "failure" else 200,
    )
    monkeypatch.setattr(assistant_ai, "provider", server.connect)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "" if mode == "no_key" else "mock-key")
    with Session(database_engine()) as db, db.begin():
        setting = db.get(AssistantSetting, 1)
        if setting is None:
            setting = AssistantSetting(id=1)
            db.add(setting)
        setting.enabled = True
        setting.daily_nanodollars = 0 if mode == "budget" else None
        setting.monthly_nanodollars = None

    uploaded = buyer.post("/api/trade-in-photos", headers=headers, content=png())
    assert uploaded.status_code == 201, uploaded.text
    photo = uploaded.json()["id"]
    ask = {
        "store_id": stores[0],
        "bike": "Old bike",
        "condition": "Scratched",
        "photo_ids": [photo],
        **({"photo_review": True} if mode != "no_consent" else {}),
    }
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        denied = other.post("/api/trade-ins", headers=cash_headers("guest"), json=ask)
        assert denied.status_code == 401
        sign_in(other)
        denied = other.post("/api/trade-ins", headers=cash_headers("other"), json=ask)
        assert denied.status_code == 409
        assert denied.json()["detail"]["code"] == "photo_unavailable"
    denied = buyer.post(
        "/api/trade-ins",
        headers=cash_headers("bad-consent"),
        json={**ask, "photo_review": "true"},
    )
    assert denied.status_code == 422
    assert not server.requests

    asked = buyer.post("/api/trade-ins", headers=cash_headers("review"), json=ask)
    assert asked.status_code == 201, asked.text
    row = asked.json()
    assert row["status"] == "requested" and row["credit_vnd"] is None
    assert "photo_findings" not in row
    assert (
        buyer.post("/api/trade-ins", headers=cash_headers("review"), json=ask).json()
        == row
    )
    denied = buyer.post(
        "/api/trade-ins",
        headers=cash_headers("review"),
        json={**ask, "photo_review": mode == "no_consent"},
    )
    assert denied.status_code == 409

    [mine] = buyer.get("/api/me/trade-ins").json()
    assert "photo_findings" not in mine
    [staff_row] = [
        item
        for item in admin.get("/api/admin/trade-ins").json()
        if item["id"] == row["id"]
    ]
    assert staff_row["photo_findings"] == (
        ["rust", "scratches"] if mode == "ready" else []
    )
    assert staff_row["proposed_vnd"] is None and staff_row["credit_vnd"] is None
    if mode in {"ready", "failure", "price"}:
        [sent] = server.requests
        [image] = sent["messages"][0]["content"]
        content = base64.b64decode(image["source"]["data"])
        assert content.startswith(b"\xff\xd8\xff")
        assert (
            content == buyer.get(f"/api/trade-ins/{row['id']}/photos/{photo}").content
        )
    else:
        assert not server.requests
    if mode == "ready":
        with Session(database_engine()) as db, db.begin():
            db.delete(db.get_one(TradeIn, UUID(row["id"])))
        assert (
            admin.get(f"/api/admin/trade-ins/{row['id']}/photos/{photo}").status_code
            == 404
        )
        with Session(database_engine()) as db:
            assert db.get(ReturnPhoto, UUID(photo)) is None


@pytest.mark.parametrize(
    "found", ["repair-assessment", "trade-in", "test-ride", "first-year-service"]
)
def test_rollback_stops_when_the_older_release_would_misread_after_sale_data(
    shop: Shop, found: str, tmp_path: Path
) -> None:
    _, _, sku, stores = shop
    if found == "trade-in":
        row_id = quoted_credit(sku, stores[0], 1_000_000)
    else:
        row_id = uuid4()
        day = open_day(stores[0])
        with Session(database_engine()) as db, db.begin():
            now = database_time(db)
            db.add(
                Booking(
                    id=row_id,
                    service_code=found,
                    service_revision=1,
                    name=found,
                    store_id=stores[0],
                    day=date.fromisoformat(day),
                    starts_at=now,
                    ends_at=now + timedelta(minutes=30),
                    state="confirmed",
                    gross_minor=0,
                    discount_minor=0,
                    net_minor=0,
                    policy={},
                )
            )

    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_after_sale.py"
    assert (here / marker).exists()
    for release in ("new", "old"):
        saved = tmp_path / "state/releases" / release / marker
        saved.parent.mkdir(parents=True)
        if release == "new":
            saved.touch()
    active = tmp_path / "state/active"
    active.write_text("new\nold\n")
    (tmp_path / "settings").touch()
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    # Stands in for Docker, but the question goes to the real database.
    docker.write_text(
        f"""#!{sys.executable}
import os, sys
from sqlalchemy import create_engine, text
if "psql" in " ".join(sys.argv):
    with create_engine(os.environ["DATABASE_URL"]).connect() as db:
        # Other tests leave trade-ins and visits behind: only this test's row counts.
        for table in ("trade_ins", "bookings"):
            db.execute(text(
                f"CREATE TEMP TABLE {{table}} AS SELECT * FROM public.{{table}} "
                f"WHERE id = '{row_id}'"
            ))
        print("t" if db.scalar(text(sys.stdin.read())) else "f")
"""
    )
    docker.chmod(0o755)
    result = subprocess.run(
        [here / "rollback.sh"],
        check=False,
        env={
            **os.environ,
            "PATH": f"{docker.parent}:{os.environ['PATH']}",
            "TORI_DEPLOY_DIR": str(tmp_path / "state"),
            "TORI_ENV_FILE": str(tmp_path / "settings"),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    if found != "trade-in":
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
    else:
        assert result.returncode == 1
        assert "cannot handle the trade-ins" in result.stderr
        assert active.read_text() == "new\nold\n"


def test_an_order_link_opens_only_its_own_order_until_it_expires(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    with TestClient(app, base_url=origin) as guest, TestClient(app) as link:
        link.base_url = guest.base_url
        mine, other = (card_order(who, sku, stores[0]) for who in (guest, buyer))
        order_link(link, mine)
        assert link.get(f"/api/orders/{mine}").status_code == 200
        assert link.get(f"/api/orders/{other}").status_code == 404
        with Session(database_engine()) as db, db.begin():
            for grant in db.scalars(select(OrderAccessGrant)):
                grant.expires_at = database_time(db)
        assert link.get(f"/api/orders/{mine}").status_code == 404


def test_the_contact_mailbox_cannot_claim_an_order_of_an_account(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    ask = {"email": "buyer@example.test", "order_id": str(order_id)}
    with TestClient(app, base_url=origin, client=(sku, 5001)) as other:
        sign_in(other)
        for path in ("/api/order-access", "/api/order-claims/request"):
            assert other.post(path, headers=headers, json=ask).status_code == 202
    with Session(database_engine()) as db:
        sent = select(MailProof.id).where(MailProof.order_id == order_id)
        assert db.scalars(sent).all() == []


@pytest.fixture
def photos_as_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """For tests about who may use a photo: CI has no ImageMagick to re-encode one."""
    monkeypatch.setattr(
        return_photos, "reencode", lambda content, output: output.write_bytes(content)
    )


@pytest.mark.usefixtures("photos_as_sent")
def test_trade_ins_and_photos_stay_with_their_owner_and_store(shop: Shop) -> None:
    from test_admin import png

    ann, desk, sku, (near, far) = shop
    ask = {"store_id": near, "bike": "Old bike", "condition": "Good"}
    rows = []
    with TestClient(app, base_url=origin, client=(f"ben-{sku}", 5000)) as ben:
        sign_in(ben)
        for who in (ann, ben, ben):
            up = who.post("/api/trade-in-photos", headers=headers, content=png())
            rows.append(up.json()["id"])
        for i, who in enumerate((ann, ben)):
            body = {**ask, "photo_ids": [rows[i]]}
            made = who.post("/api/trade-ins", headers=cash_headers("k"), json=body)
            assert made.json()["photo_ids"] == [rows[i]], made.text
            rows.append(made.json()["id"])
    a_photo, b_photo, b_spare, a_id, b_id = rows
    assert [row["id"] for row in ann.get("/api/me/trade-ins").json()] == [a_id]
    for trade, photo in ((b_id, b_photo), (a_id, b_photo), (b_id, a_photo)):
        assert ann.get(f"/api/trade-ins/{trade}/photos/{photo}").status_code == 404
    body = {**ask, "photo_ids": [b_spare]}
    stolen = ann.post("/api/trade-ins", headers=cash_headers("s"), json=body)
    assert stolen.status_code == 409
    path = f"/api/admin/trade-ins/{a_id}/photos"
    assert desk.get(f"{path}/{a_photo}").status_code == 200
    assert desk.get(f"{path}/{b_photo}").status_code == 404
    with TestClient(app, base_url=origin) as far_desk:
        staff_login(far_desk, far)
        assert far_desk.get(f"{path}/{a_photo}").status_code == 404


@pytest.mark.parametrize("paid_with", ["reward_points", "trade_in_id"])
def test_an_expired_cash_order_gives_back_points_and_credit(
    shop: Shop, paid_with: str
) -> None:
    buyer, _, sku, stores = shop
    test_rewards.grant(sku, 2_000)
    credit = quoted_credit(sku, stores[0], 1_000_000)
    cash = {"payment_method": "cash_pickup"}
    terms: dict[str, int | str] = {
        **cash,
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
        paid_with: 1_500 if paid_with == "reward_points" else str(credit),
    }
    body = {**pay_request(buyer, sku, 1, **terms), **cash}
    placed = buyer.post("/api/orders", headers=cash_headers("late"), json=body)
    order_id = UUID(placed.json()["order_id"])
    held = (test_rewards.points(buyer), credit_order(credit))
    assert held in ((500, None), (2_000, order_id))
    test_checkout.make_overdue(order_id)
    expire_due(database_engine(), limit=None)
    # Do not call sync_rewards here: it would repair what this test checks.
    assert (test_rewards.points(buyer), credit_order(credit)) == (2_000, None)


def test_a_late_payment_that_goes_back_frees_the_credit(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    make_overdue(order_id)
    expire_due(database_engine(), limit=None)
    for store in stores:
        set_stock(sku, store, 0)
    # The payment is still unknown, so the credit stays taken.
    assert credit_order(credit) == order_id
    capture(order_id, "reversal")
    assert credit_order(credit) is None


@pytest.mark.usefixtures("photos_as_sent")
def test_a_customer_has_three_open_trade_ins_and_a_declined_one_is_final(
    shop: Shop,
) -> None:
    from test_admin import png

    buyer, admin, sku, stores = shop
    rows = [quoted_credit(sku, stores[0], 1_000_000) for _ in range(4)]
    with Session(database_engine()) as db, db.begin():
        for row in rows[1:]:
            trade = db.get_one(TradeIn, row)
            trade.status, trade.credit_vnd = "requested", None
        email = admin.get("/api/me").json()["email"]
        # Someone else's request does not count.
        trade.user_id = db.scalars(select(User.id).where(User.email == email)).one()

    def ask() -> HTTPResponse:
        photo = buyer.post("/api/trade-in-photos", headers=headers, content=png())
        body = {"store_id": stores[0], "bike": "Old bike", "condition": "Good"}
        return buyer.post(
            "/api/trade-ins",
            headers=cash_headers(uuid4().hex),
            json={**body, "photo_ids": [photo.json()["id"]]},
        )

    assert ask().status_code == 201
    assert ask().json()["detail"]["code"] == "trade_in_open_limit"
    path = f"/api/admin/trade-ins/{rows[1]}"
    body = {"revision": revision_of(rows[1]), "note": "Broken frame"}
    declined = admin.post(f"{path}/decline", headers=headers, json=body)
    assert declined.json()["status"] == "declined", declined.text
    body = {"revision": revision_of(rows[1]), "credit_vnd": 1_000_000}
    again = admin.post(f"{path}/quote", headers=headers, json=body)
    assert again.json()["detail"]["code"] == "trade_in_closed"


def test_opening_or_leaving_an_order_link_keeps_the_links_of_other_orders(
    shop: Shop,
) -> None:
    _, _, sku, stores = shop
    with (
        TestClient(app, base_url=origin) as guest,
        TestClient(app, base_url=origin) as other_guest,
        TestClient(app) as link,
        TestClient(app, base_url=origin) as opener,
    ):
        link.base_url = guest.base_url
        mine, other = (card_order(who, sku, stores[0]) for who in (guest, other_guest))
        order_link(link, mine)
        tokens = [secrets.token_urlsafe(32) for _ in range(2)]
        with Session(database_engine()) as db, db.begin():
            later = database_time(db) + timedelta(hours=1)
            for order_id, token in zip((mine, other), tokens, strict=True):
                proof = MailProof(purpose="access", email="buyer@example.test")
                proof.order_id, proof.expires_at = order_id, later
                db.add(proof)
                db.flush()
                hashed = token_hash(token)
                db.add(MailProofToken(token_hash=hashed, proof_id=proof.id))

        def redeem(token: str) -> int:
            path = "/api/order-access/redeem"
            sent = opener.post(path, headers=headers, json={"token": token})
            return int(sent.status_code)

        assert redeem(tokens[1]) == 200
        assert opener.get(f"/api/orders/{other}").status_code == 200
        assert link.get(f"/api/orders/{mine}").status_code == 200
        assert opener.delete("/api/order-access", headers=headers).status_code == 204
        assert link.get(f"/api/orders/{mine}").status_code == 200
        # The unopened link of my own order still works.
        assert redeem(tokens[0]) == 200
