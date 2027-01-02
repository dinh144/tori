import os
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from pathlib import Path
from threading import Barrier
from time import sleep
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from test_after_sale import switched_off
from test_cash import cash_headers, sign_in, together
from test_checkout import (
    audit_actions,
    audit_mark,
    headers,
    origin,
    pay_request,
    pickup_slot,
    set_price,
    staff_login,
)
from test_maintenance import bikes, repaired
from test_rewards import (
    ask_return,
    buyer_id,
    capture,
    card_order,
    collect,
    days_pass,
    decide_return,
    ledger,
    past_order,
    points,
    publish,
    return_unit,
    settle_again,
    waiting,
)

from tori.db import database_engine
from tori.main import app
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    Order,
    OrderLine,
    OrderUnit,
    PickupSlot,
    PointClaim,
    PointOffer,
    RepairQuote,
    RewardAccount,
    User,
    WorkshopDay,
)
from tori.orders import close_without_capture, locked_order
from tori.point_offers import CustomerOffer, current_offer, reserve_offer
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
desk = "/api/admin/point-offers"
mine = "/api/me/offers"
Shop = tuple[TestClient, TestClient, str, list[int]]
rewards_shop = test_rewards.shop


def clear_offers() -> None:
    # Offers are shop-wide: none may reach another test.
    with Session(database_engine()) as db, db.begin():
        db.execute(update(PointOffer).values(active=False))


def agree(buyer: TestClient, enabled: bool = True) -> dict[str, Any]:
    answer = buyer.put(mine, headers=headers, json={"enabled": enabled})
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


@pytest.fixture
def shop(rewards_shop: Shop) -> Iterator[Shop]:
    """The buyer has asked for personal offers."""
    clear_offers()
    agree(rewards_shop[0])
    yield rewards_shop
    clear_offers()


def offer_terms(**changes: object) -> dict[str, object]:
    now = datetime.now(local_time)
    return {
        "revision": 0,
        "rule": "service_due",
        "service_code": "ride-ready",
        "after_days": 180,
        "min_vnd": None,
        "points": 300,
        "budget_points": 1_000,
        "starts_at": (now - timedelta(days=1)).isoformat(),
        "ends_at": (now + timedelta(days=30)).isoformat(),
        "active": True,
        **changes,
    }


def comeback(**changes: object) -> dict[str, object]:
    return offer_terms(
        rule="comeback",
        service_code=None,
        after_days=90,
        **{"min_vnd": 1_000_000, **changes},
    )


def create(admin: TestClient, data: dict[str, object]) -> dict[str, Any]:
    saved = admin.post(desk, headers=headers, json=data)
    assert saved.status_code == 201, saved.text
    return dict(saved.json())


def edit(admin: TestClient, offer: dict[str, Any], **changes: object) -> Any:
    body = {
        key: value for key, value in offer.items() if key not in ("id", "used_points")
    }
    return admin.put(f"{desk}/{offer['id']}", headers=headers, json=body | changes)


def seen(buyer: TestClient) -> dict[str, Any] | None:
    answer = buyer.get(mine)
    assert answer.status_code == 200, answer.text
    offer = answer.json()["offer"]
    return dict(offer) if offer else None


def used(offer: dict[str, Any]) -> int:
    with Session(database_engine()) as db:
        row = db.get(PointOffer, offer["id"])
        assert row is not None
        claimed = db.scalar(
            select(func.coalesce(func.sum(PointClaim.points), 0)).where(
                PointClaim.offer_id == row.id
            )
        )
        assert row.used_points == claimed
        return row.used_points


def old_bike(shop: Shop, days: int = 400) -> UUID:
    """The buyer got a bike this many days ago; its free service ends after a year."""
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    days_pass(order_id, days)
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id)
        assert order is not None
        placed = datetime.fromisoformat(order.snapshot["reserved_at"])
        order.snapshot = {
            **order.snapshot,
            "reserved_at": (placed - timedelta(days=days)).isoformat(),
        }
    return order_id


def open_day(store: int) -> datetime:
    with Session(database_engine()) as db, db.begin():
        last = db.scalar(select(func.max(WorkshopDay.day)))
        today = database_time(db).astimezone(local_time).date()
        day = max(today, last or today) + timedelta(days=3)
        db.add(WorkshopDay(store_id=store, day=day, intervals=[[480, 1020]]))
    return datetime.combine(day, time(9), local_time)


def service_quote(
    buyer: TestClient, store: int, service: str = "ride-ready"
) -> tuple[dict[str, Any], dict[str, Any]]:
    start = open_day(store)
    cart = buyer.get("/api/cart").json()
    added = buyer.post(
        "/api/cart/services",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "service": service,
            "store_id": store,
            "starts_at": start.isoformat(),
        },
    )
    assert added.status_code == 201, added.text
    cart = added.json()
    quoted = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
        },
    )
    assert quoted.status_code == 201, quoted.text
    return quoted.json(), {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quote_id": quoted.json()["quote_id"],
        "email": "service@example.test",
        "name": "Buyer",
        "phone": "000123",
    }


def pay(buyer: TestClient, body: dict[str, Any]) -> Any:
    return buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)


def book_service(buyer: TestClient, store: int, service: str = "ride-ready") -> UUID:
    _, body = service_quote(buyer, store, service)
    placed = pay(buyer, body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    return order_id


def visit(order_id: UUID) -> tuple[str, int]:
    with Session(database_engine()) as db:
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        return f"/api/admin/bookings/{booking.id}", booking.revision


def serve(admin: TestClient, order_id: UUID) -> None:
    path, revision = visit(order_id)
    arrived = admin.post(
        f"{path}/check-in", headers=headers, json={"revision": revision}
    )
    assert arrived.status_code == 200, arrived.text
    done: dict[str, object] = {"revision": revision + 1}
    # Two clicks at once finish it once.
    assert together(
        (admin, f"{path}/complete", "a", done), (admin, f"{path}/complete", "b", done)
    ) == [200, 409]


def test_only_an_administrator_sets_offers_and_the_terms_are_checked(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    good = offer_terms()
    with TestClient(app, base_url=origin, client=(f"staff-{sku}", 5000)) as staff:
        staff_login(staff, stores[0])
        for other in (buyer, staff):
            assert other.get(desk).status_code == 403
            assert other.post(desk, headers=headers, json=good).status_code == 403
            assert other.put(f"{desk}/1", headers=headers, json=good).status_code == 403
    assert admin.post(desk, json=good).status_code == 403
    mark = audit_mark()
    for wrong in (
        {"points": 0},
        {"points": 1_001},
        {"after_days": 0},
        {"ends_at": good["starts_at"]},
        {"starts_at": "2026-12-01T00:00:00"},
        {"service_code": None},
        {"service_code": "no-such-service"},
        # Free visits are not ordered, so nothing could book the points.
        {"service_code": "first-year-service"},
        {"min_vnd": 5},
        {"rule": "comeback"},
        {"rule": "comeback", "service_code": None, "min_vnd": None},
        {"rule": "birthday"},
    ):
        refused = admin.post(desk, headers=headers, json={**good, **wrong})
        assert refused.status_code == 422, wrong
    assert audit_actions(mark) == set()
    offer = create(admin, good)
    assert offer["used_points"] == 0 and offer["revision"] == 1
    assert audit_actions(mark) == {"reward.offer"}
    assert offer in admin.get(desk).json()
    saved = edit(admin, offer, points=200)
    assert saved.status_code == 200 and saved.json()["revision"] == 2
    stale = edit(admin, offer, points=100)
    assert (stale.status_code, stale.json()["detail"]["code"]) == (
        409,
        "point_offer_changed",
    )
    assert edit(admin, {**offer, "id": 2_000_000_000}).status_code == 404

    def logged() -> dict[str, Any]:
        log = admin.get("/api/admin/audit", params={"action": "reward.offer"})
        entry: dict[str, Any] = log.json()["entries"][0]
        return entry

    assert logged()["changes"] == {"points": [offer["points"], 200]}
    service = logged()["target"]
    swap = {"rule": "comeback", "service_code": None, "min_vnd": 500_000}
    assert edit(admin, saved.json(), **swap).status_code == 200
    assert logged()["changes"] == {
        "min_vnd": [None, 500_000],
        "services": [service, None],
    }


def test_points_worth_more_than_the_minimum_order_are_refused(shop: Shop) -> None:
    _, admin, _, _ = shop
    # A point is worth 10 VND.
    offer = create(admin, comeback(min_vnd=3_000, points=300))
    for answer in (
        admin.post(desk, headers=headers, json=comeback(min_vnd=2_999, points=300)),
        edit(admin, offer, points=301),
        admin.post(
            desk,
            headers=headers,
            json=offer_terms(points=2_000_000, budget_points=2_000_000),
        ),
    ):
        assert answer.status_code == 409, answer.text
        assert answer.json()["detail"]["code"] == "point_offer_above_minimum"
    assert edit(admin, offer, points=301, active=False).status_code == 200


def test_a_customer_sees_one_offer_with_its_reason_and_can_turn_offers_off(
    shop: Shop,
) -> None:
    buyer, admin, sku, _ = shop
    with TestClient(app, base_url=origin, client=(f"guest-{sku}", 5000)) as guest:
        assert guest.get(mine).status_code == 401
        assert (
            guest.put(mine, headers=headers, json={"enabled": False}).status_code == 401
        )
    assert admin.get(mine).json() == {
        "enabled": False,
        "available": False,
        "offer": None,
        "free_visit_order": None,
    }
    offer = create(admin, offer_terms(after_days=390))
    # No bike and no visit: no reason to offer a service.
    assert buyer.get(mine).json() == {
        "enabled": True,
        "available": True,
        "offer": None,
        "free_visit_order": None,
    }
    old_bike(shop, 380)
    assert seen(buyer) is None
    clear_offers()
    soon = create(admin, offer_terms(after_days=100))
    other = create(admin, comeback(points=200))
    shown = seen(buyer)
    assert shown is not None
    # Of the two that fit, the one with more points; never both.
    assert shown["id"] == soon["id"] and shown["points"] == 300
    assert (shown["reason"], shown["service_code"]) == ("bike", "ride-ready")
    assert shown["service_vi"] and shown["service_en"]
    since = datetime.fromisoformat(shown["since"])
    assert timedelta(days=379) < datetime.now(local_time) - since < timedelta(days=381)
    assert "budget_points" not in shown and "used_points" not in shown

    off = buyer.put(mine, headers=headers, json={"enabled": False})
    assert off.json() == {
        "enabled": False,
        "available": True,
        "offer": None,
        "free_visit_order": None,
    }
    assert buyer.put(mine, json={"enabled": True}).status_code == 403
    assert seen(buyer) is None
    on = buyer.put(mine, headers=headers, json={"enabled": True}).json()
    assert on["enabled"] is True and on["offer"]["id"] == soon["id"]

    soon = next(row for row in admin.get(desk).json() if row["id"] == soon["id"])
    assert edit(admin, soon, active=False).status_code == 200
    shown = seen(buyer)
    assert shown is not None and shown["id"] == other["id"]
    assert (shown["reason"], shown["min_vnd"]) == ("order", 1_000_000)
    # Without the points programme, nobody could spend them.
    publish(admin, {})
    assert seen(buyer) is None
    assert offer["id"] != soon["id"]


def test_an_offer_keeps_to_its_dates_and_budget(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    old_bike(shop)
    now = datetime.now(local_time)
    create(admin, offer_terms(starts_at=(now + timedelta(days=1)).isoformat()))
    create(
        admin,
        offer_terms(
            starts_at=(now - timedelta(days=9)).isoformat(),
            ends_at=(now - timedelta(days=1)).isoformat(),
        ),
    )
    assert seen(buyer) is None
    offer = create(admin, offer_terms())
    assert seen(buyer) is not None
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(PointOffer)
            .where(PointOffer.id == offer["id"])
            .values(used_points=701)
        )
    # 299 points are left, and the offer gives 300.
    assert seen(buyer) is None
    lower = edit(admin, offer, budget_points=700)
    assert (lower.status_code, lower.json()["detail"]["code"]) == (
        409,
        "point_offer_budget_used",
    )
    assert edit(admin, offer, budget_points=1_001).status_code == 200
    assert seen(buyer) is not None
    with (
        pytest.raises(IntegrityError),
        Session(database_engine()) as db,
        db.begin(),
    ):
        db.execute(
            update(PointOffer)
            .where(PointOffer.id == offer["id"])
            .values(used_points=1_002)
        )


def test_a_finished_service_books_the_points_once(shop: Shop) -> None:
    buyer, admin, _, stores = shop
    old_bike(shop)
    before = points(buyer)
    offer = create(admin, offer_terms())
    # Another service does not count.
    quoted, _ = service_quote(buyer, stores[0], "quick-check")
    assert quoted["point_offer"] is None
    cart = buyer.get("/api/cart").json()
    buyer.request(
        "DELETE",
        f"/api/cart/services/{cart['services'][0]['id']}",
        headers=headers,
        json={"checkout_id": cart["checkout_id"], "revision": cart["revision"]},
    )
    quoted, body = service_quote(buyer, stores[0])
    assert quoted["point_offer"]["points"] == 300
    placed = pay(buyer, body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    # The points are set aside, so the budget cannot run out before the visit.
    assert used(offer) == 300 and ledger(order_id) == []
    assert seen(buyer) is None
    capture(order_id)
    assert buyer.get(f"/api/orders/{order_id}").json()["offer_points"] == 300
    # New terms do not change what this customer was shown.
    assert edit(admin, offer, points=100, active=False).status_code == 200
    serve(admin, order_id)
    settle_again(order_id)
    assert ledger(order_id) == [("earn", 300)]
    assert points(buyer) == before + 300 and used(offer) == 300
    [entry] = [
        row
        for row in buyer.get("/api/me/rewards").json()["entries"]
        if row["order_id"] == str(order_id)
    ]
    assert entry["offer"] is True and entry["kind"] == "earn"
    # Once for each customer, and the service is no longer due.
    clear_offers()
    create(admin, offer_terms())
    assert seen(buyer) is None
    [later] = [row for row in admin.get(desk).json() if row["id"] == offer["id"]]
    assert edit(admin, later, active=True).status_code == 200
    assert seen(buyer) is None
    exported = buyer.post("/api/me/export", headers=headers).json()["points"]
    [quoted_offer] = exported["offers"].pop("quoted")
    assert (quoted_offer["reason"], quoted_offer["points"]) == ("bike", 300)
    assert exported["offers"] == {
        "enabled": True,
        "taken": [{"order_id": str(order_id), "points": 300}],
    }


@pytest.mark.parametrize("ending", ["cancelled", "no-show", "unpaid"])
def test_a_service_that_does_not_happen_gives_the_budget_back(
    shop: Shop, ending: str
) -> None:
    buyer, admin, _, stores = shop
    old_bike(shop)
    offer = create(admin, offer_terms(budget_points=300))
    if ending == "unpaid":
        _, body = service_quote(buyer, stores[0])
        order_id = UUID(pay(buyer, body).json()["order_id"])
        assert used(offer) == 300
        for _ in range(2):
            with Session(database_engine()) as db, db.begin():
                close_without_capture(db, order_id)
    else:
        order_id = book_service(buyer, stores[0])
        path, revision = visit(order_id)
        if ending == "no-show":
            with Session(database_engine()) as db, db.begin():
                booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
                assert booking is not None
                booking.starts_at = database_time(db) - timedelta(hours=1)
        action = "cancel" if ending == "cancelled" else "no-show"
        done = admin.post(
            f"{path}/{action}",
            headers=headers,
            json={"revision": revision, "reason": "Test"},
        )
        assert done.status_code == 200, done.text
    assert ledger(order_id) == [] and used(offer) == 0
    assert seen(buyer) is not None


def test_a_return_takes_the_offer_points_back_with_the_order_points(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    set_price(sku, 1_000_000)
    old_bike(shop)
    start = points(buyer)
    offer = create(admin, comeback(min_vnd=1_500_000))
    # Below the least amount, the order takes nothing.
    small = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    assert small and used(offer) == 0
    order_id = card_order(buyer, sku, stores[0], 3)
    assert used(offer) == 300
    capture(order_id)
    assert ledger(order_id) == []
    collect(admin, order_id)
    assert ledger(order_id) == [("earn", 300), ("earn", 3_000)]
    # Like all new points, they wait for the return deadline.
    assert sorted(row[0] for row in waiting(buyer)) == [300, 3_000]
    assert points(buyer) == start
    # 2,000,000 VND are kept: still enough.
    return_unit(buyer, admin, order_id, 0)
    assert ledger(order_id) == [("earn", 300), ("earn", 3_000), ("reverse", -1_000)]
    # A refused return takes nothing back.
    claim = ask_return(buyer, order_id, 1)
    decide_return(admin, order_id, claim, "reject")
    assert ("reverse", -300) not in ledger(order_id)
    return_unit(buyer, admin, order_id, 2)
    settle_again(order_id)
    assert ledger(order_id) == [
        ("earn", 300),
        ("earn", 3_000),
        ("reverse", -1_000),
        ("reverse", -1_000),
        ("reverse", -300),
    ]
    assert points(buyer) == start
    assert [row[0] for row in waiting(buyer)] == [1_000]
    # What was once given is not given again.
    assert used(offer) == 300 and seen(buyer) is None
    assert buyer.get(f"/api/orders/{order_id}").json()["offer_points"] == 0


@pytest.mark.parametrize("fitted", [True, False])
def test_returning_what_the_service_fitted_takes_its_points_back(
    shop: Shop, fitted: bool
) -> None:
    buyer, admin, sku, stores = shop
    old_bike(shop)
    offer = create(admin, offer_terms())
    cart = buyer.get("/api/cart").json()
    put = buyer.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    )
    assert put.status_code == 200, put.text
    start = open_day(stores[0])
    added = buyer.post(
        "/api/cart/services",
        headers=headers,
        json={
            "checkout_id": put.json()["checkout_id"],
            "revision": put.json()["revision"],
            "service": "ride-ready",
            "store_id": stores[0],
            "starts_at": start.isoformat(),
            "goods_skus": [sku],
        },
    ).json()
    with Session(database_engine()) as db, db.begin():
        slot = PickupSlot(
            store_id=stores[0],
            starts_at=start + timedelta(days=1),
            ends_at=start + timedelta(days=1, hours=1),
            capacity=1,
        )
        db.add(slot)
        db.flush()
        slot_id = slot.id
    quoted = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": added["checkout_id"],
            "revision": added["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "pickup_slot_id": slot_id,
        },
    )
    assert quoted.status_code == 201, quoted.text
    placed = pay(
        buyer,
        {
            "checkout_id": added["checkout_id"],
            "revision": added["revision"],
            "quote_id": quoted.json()["quote_id"],
            "email": "service@example.test",
            "name": "Buyer",
            "phone": "000123",
        },
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    serve(admin, order_id)
    # The goods still wait at the store.
    assert ledger(order_id) == [] and used(offer) == 300
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(BookingUnit)
            .where(
                BookingUnit.booking_id.in_(
                    select(Booking.id).where(Booking.order_id == order_id)
                )
            )
            .values(fitted=fitted)
        )
    collect(admin, order_id)
    assert ledger(order_id) == [("earn", 300), ("earn", 6_500)]
    return_unit(buyer, admin, order_id, 0, "faulty")
    assert (("reverse", -300) in ledger(order_id)) is fitted


def test_an_offer_that_ends_after_the_quote_asks_for_a_new_quote(shop: Shop) -> None:
    buyer, admin, _, stores = shop
    old_bike(shop)
    offer = create(admin, offer_terms())
    quoted, body = service_quote(buyer, stores[0])
    assert quoted["point_offer"]["id"] == offer["id"]
    assert edit(admin, offer, active=False).status_code == 200
    refused = pay(buyer, body)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "quote_changed",
    )
    assert used(offer) == 0


def due_customer(shop: Shop) -> tuple[UUID, UUID]:
    """A customer whose last visit is long ago, and a new order for one."""
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as client:
        mark = uuid4().hex
        sign_in(client, email=f"{mark}@example.test")
        agree(client)
    user_id = buyer_id(mark)
    visited, order_id = past_order(user_id), past_order(user_id)
    with Session(database_engine()) as db, db.begin():
        day = db.scalar(select(WorkshopDay).limit(1))
        if day is None:
            day = WorkshopDay(
                store_id=shop[3][0],
                day=database_time(db).astimezone(local_time).date(),
                intervals=[],
            )
            db.add(day)
            db.flush()
        then = database_time(db) - timedelta(days=300)
        db.add(
            Booking(
                id=uuid4(),
                order_id=visited,
                service_code="ride-ready",
                service_revision=1,
                name="Service",
                store_id=day.store_id,
                day=day.day,
                starts_at=then,
                ends_at=then + timedelta(hours=1),
                completed_at=then + timedelta(hours=1),
                state="completed",
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={},
            )
        )
    return user_id, order_id


def shown_to(user_id: UUID) -> CustomerOffer | None:
    with Session(database_engine()) as db:
        return current_offer(db, user_id, database_time(db))


def race(attempts: list[tuple[UUID, UUID, CustomerOffer]]) -> int:
    start = Barrier(len(attempts))

    def reserve(attempt: tuple[UUID, UUID, CustomerOffer]) -> int:
        user_id, order_id, shown = attempt
        try:
            with Session(database_engine()) as db, db.begin():
                order = locked_order(db, order_id)
                assert order is not None
                start.wait(timeout=10)
                reserve_offer(db, user_id, order, shown)
            return 1
        except HTTPException as error:
            assert error.status_code == 409
            return 0

    with ThreadPoolExecutor(max_workers=len(attempts)) as pool:
        return sum(pool.map(reserve, attempts))


def test_many_customers_at_once_never_pass_the_budget(shop: Shop) -> None:
    offer = create(shop[1], offer_terms(budget_points=700))
    attempts = []
    for _ in range(8):
        user_id, order_id = due_customer(shop)
        shown = shown_to(user_id)
        assert shown is not None and shown.reason == "service"
        attempts.append((user_id, order_id, shown))
    assert race(attempts) == 2
    assert used(offer) == 600


def test_one_customer_with_two_orders_takes_an_offer_once(shop: Shop) -> None:
    offer = create(shop[1], offer_terms())
    user_id, first = due_customer(shop)
    shown = shown_to(user_id)
    assert shown is not None
    orders = [first, *(past_order(user_id) for _ in range(3))]
    assert race([(user_id, order_id, shown) for order_id in orders]) == 1
    assert used(offer) == 300


def test_a_first_switch_never_deadlocks_with_an_order(shop: Shop) -> None:
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as client,
        ThreadPoolExecutor(max_workers=1) as pool,
        Session(database_engine()) as db,
    ):
        email = sign_in(client)
        # An order holds the user first, and only then the points account.
        user_id = db.scalar(
            select(User.id).where(User.email == email).with_for_update()
        )
        switched = pool.submit(
            client.put, mine, headers=headers, json={"enabled": True}
        )
        pid = db.scalar(select(func.pg_backend_pid()))
        blocked = text("SELECT :pid = ANY(pg_blocking_pids(pid)) FROM pg_stat_activity")
        with Session(database_engine()) as watch:
            for _ in range(200):
                if any(watch.scalars(blocked, {"pid": pid})):
                    break
                sleep(0.05)
                watch.rollback()
            else:
                pytest.fail("The switch did not wait for the order")
        db.execute(
            insert(RewardAccount).values(user_id=user_id).on_conflict_do_nothing()
        )
        db.commit()
        assert switched.result(timeout=10).json() == {
            "enabled": True,
            "available": False,
            "offer": None,
            "free_visit_order": None,
        }


def test_a_cancelled_order_is_not_the_last_purchase(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    old_bike(shop)
    offer = create(admin, comeback())
    shown = seen(buyer)
    assert shown is not None
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    assert used(offer) == 300 and seen(buyer) is None
    revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert ledger(order_id) == [] and used(offer) == 0
    # The offer and its reason are the ones from before the order.
    assert seen(buyer) == shown


def test_a_planned_visit_or_another_customers_visit_is_no_reason(shop: Shop) -> None:
    buyer, admin, _, stores = shop
    create(admin, offer_terms())
    due_customer(shop)
    assert seen(buyer) is None
    old_bike(shop)
    clear_offers()
    book_service(buyer, stores[0], "quick-check")
    create(admin, offer_terms())
    assert seen(buyer) is None


def test_an_offer_and_my_bikes_name_the_same_last_visit(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    create(admin, offer_terms(after_days=30))
    old_bike(shop)
    buyer.put("/api/me/home", headers=headers, json={"on": True})
    repaired(sku, stores[0], 60)
    # A repair is found by its quote, not by an order: look a day after the assessment.
    with Session(database_engine()) as db, db.begin():
        work = db.scalars(
            select(Booking)
            .join(RepairQuote, RepairQuote.work_booking_id == Booking.id)
            .join(Assessment, Assessment.booking_id == RepairQuote.assessment_id)
            .where(Assessment.principal == buyer_id(sku))
        ).one()
        assert work.completed_at is not None
        work.completed_at += timedelta(days=1)
        work_id = work.id
    shown, [bike] = seen(buyer), bikes(buyer)
    assert shown is not None and shown["reason"] == "service"
    since = datetime.fromisoformat(shown["since"]).astimezone(local_time).date()
    assert str(since) == bike["last_visit_on"]
    # A repair that is still planned is a visit too.
    with Session(database_engine()) as db, db.begin():
        planned = db.get_one(Booking, work_id)
        planned.state, planned.reason, planned.completed_at = "booked", None, None
    assert seen(buyer) is None


def test_a_paid_service_is_not_offered_while_the_bike_has_its_free_one(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    offer = create(admin, offer_terms(after_days=100))
    order_id = old_bike(shop, 170)
    assert seen(buyer) is None
    # The shop stopped the free visits for a while: the bike still has its own.
    with switched_off("first-year-service"):
        assert seen(buyer) is None
    # Something else to buy is no paid service.
    other = create(admin, comeback(points=200))
    shown = seen(buyer)
    assert shown is not None and shown["id"] == other["id"]
    assert buyer.get(mine).json()["free_visit_order"] is None
    # The free visit was used, and that is long ago too.
    with Session(database_engine()) as db, db.begin():
        unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).one()
        day = db.scalars(
            select(WorkshopDay).where(WorkshopDay.store_id == stores[0]).limit(1)
        ).first()
        then = database_time(db) - timedelta(days=120)
        if day is None:
            day = WorkshopDay(store_id=stores[0], day=then.date(), intervals=[])
            db.add(day)
            db.flush()
        db.add(
            Booking(
                id=uuid4(),
                order_id=order_id,
                service_code="first-year-service",
                service_revision=1,
                name="First-Year Service",
                store_id=day.store_id,
                day=day.day,
                starts_at=then,
                ends_at=then + timedelta(minutes=30),
                completed_at=then,
                state="completed",
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={"visit": {"unit_id": str(unit.id)}},
            )
        )
    shown = seen(buyer)
    assert shown is not None and shown["id"] == offer["id"]
    assert shown["reason"] == "service"


def test_an_offer_for_an_older_bike_names_the_free_visit_of_the_newer(
    shop: Shop,
) -> None:
    buyer, admin, _, _ = shop
    create(admin, offer_terms(after_days=300))
    newer = old_bike(shop, 170)
    old_bike(shop, 400)
    shown = seen(buyer)
    assert shown is not None and shown["reason"] == "bike"
    # The reason is the bike without a free visit, not the first one of the account.
    since = datetime.fromisoformat(shown["since"])
    assert timedelta(days=399) < datetime.now(local_time) - since < timedelta(days=401)
    assert buyer.get(mine).json()["free_visit_order"] == str(newer)
    with switched_off("first-year-service"):
        assert buyer.get(mine).json()["free_visit_order"] is None


def test_a_service_that_was_switched_off_is_not_offered(shop: Shop) -> None:
    buyer, admin, _, stores = shop
    offer = create(admin, offer_terms())
    old_bike(shop)
    quote, body = service_quote(buyer, stores[0])
    assert quote["point_offer"]["id"] == offer["id"]
    with switched_off("ride-ready"):
        assert seen(buyer) is None
        assert pay(buyer, body).status_code == 409
        # The next offer that fits takes its place.
        other = create(admin, comeback(points=200))
        shown = seen(buyer)
        assert shown is not None and shown["id"] == other["id"]
        # An administrator can still end it.
        ended = edit(admin, offer, active=False)
        assert ended.status_code == 200, ended.text
    assert used(offer) == 0


def test_after_a_year_no_free_visit_is_named(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    create(admin, offer_terms())
    old_bike(shop, 400)
    shown = buyer.get(mine).json()
    assert shown["offer"] and shown["free_visit_order"] is None


def test_offers_leave_a_plain_order_as_it_was(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    create(admin, comeback())
    # A first order is no comeback.
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    assert ledger(order_id) == [("earn", 6_500)]
    assert buyer.get(f"/api/orders/{order_id}").json()["offer_points"] == 0


def test_downgrade_refuses_to_discard_offers(shop: Shop) -> None:
    create(shop[1], offer_terms())
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_point_offers"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        with (
            pytest.raises(DBAPIError, match="Refusing to discard point offers"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()
        connection.execute(text("TRUNCATE point_offers CASCADE"))
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()


@pytest.mark.parametrize("offered", [True, False])
def test_rollback_stops_when_the_older_release_would_misread_offer_points(
    shop: Shop, offered: bool, tmp_path: Path
) -> None:
    offer = create(shop[1], offer_terms())["id"] if offered else 0
    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_point_offers.py"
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
        db.execute(text(
            "CREATE TEMP TABLE point_offers AS SELECT * FROM public.point_offers "
            "WHERE id = {offer}"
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
    if offered:
        assert result.returncode == 1
        assert "cannot handle the point offers" in result.stderr
        assert active.read_text() == "new\nold\n"
    else:
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
