from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from itertools import count
from threading import Barrier
from uuid import UUID, uuid4

import test_checkout
import test_rewards
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_cash import cash_headers, sign_in
from test_checkout import (
    add_code,
    audit_actions,
    audit_mark,
    headers,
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

from tori.account_deletion import erase
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Booking,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    TradeIn,
    User,
    Variant,
    WorkshopDay,
)
from tori.orders import close_without_capture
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


def credit_order(trade_in_id: UUID) -> UUID | None:
    with Session(database_engine()) as db:
        return db.scalar(select(TradeIn.order_id).where(TradeIn.id == trade_in_id))


def credit_purchase(
    buyer: TestClient, sku: str, store: int, credit: UUID, quantity: int = 1
) -> UUID:
    body = pay_request(
        buyer,
        sku,
        quantity,
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
        trade_in_id=str(credit),
    )
    placed = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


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
    collect(admin, order_id)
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
    collect(admin, order_id)
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 0) == 0
    assert credit_order(credit) is None


def test_the_credit_follows_a_size_exchange_until_the_bike_comes_back(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    large = add_size(sku, "L", stores)
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    capture(order_id)
    collect(admin, order_id)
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
    collect(admin, order_id)
    # The shop refused this one after inspection: the buyer still paid for it.
    assert return_unit(buyer, admin, order_id, 0, "ineligible") == 0
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 1) == 4_500_125
    assert credit_order(credit) == order_id

    credit = quoted_credit(sku, stores[0], 4_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit, 2)
    capture(order_id)
    collect(admin, order_id)
    assert return_unit(buyer, admin, order_id, 0) == 4_500_125
    assert credit_order(credit) == order_id
    assert return_unit(buyer, admin, order_id, 1) == 4_500_125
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
    collect(admin, order_id)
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


def test_the_desk_order_shows_the_trade_in_it_was_paid_with(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[1], 9_000_000)
    order_id = credit_purchase(buyer, sku, stores[0], credit)
    page = f"/api/admin/orders/{order_id}"
    shown = {
        "bike": "Old city bike",
        "amount_minor": 6_500_125,
        "currency": "VND",
        "store_id": stores[1],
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


def test_deleting_the_account_declines_an_open_trade_in(shop: Shop) -> None:
    _, admin, sku, stores = shop
    quoted = quoted_credit(sku, stores[0], 2_000_000)
    asked_for = quoted_credit(sku, stores[0], 2_000_000)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(TradeIn)
            .where(TradeIn.id == asked_for)
            .values(status="requested", credit_vnd=None)
        )
    with Session(database_engine()) as db, db.begin():
        erase(db, db.get_one(User, buyer_id(sku)), [], [])
    with Session(database_engine()) as db:
        row = db.get_one(TradeIn, asked_for)
        assert (row.status, row.note, row.revision) == ("declined", "[deleted]", 2)
        assert db.get_one(TradeIn, quoted).status == "quoted"
    waiting = admin.get("/api/admin/trade-ins").json()
    assert str(asked_for) not in {item["id"] for item in waiting}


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
