"""A card order above the limit of one charge: a deposit online, the rest at the store."""

import os
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_abuse_limits import at, open_days
from test_after_sale import credit_order, credit_purchase, quoted_credit, refuse
from test_cash import (
    cash_headers,
    cash_offer,
    delivery_zone,
    history,
    on_hand,
    pickup_order,
    restock,
    sign_in,
    together,
    twins,
)
from test_checkout import checkout_data as checkout_data  # noqa: PLC0414
from test_checkout import (
    headers,
    make_overdue,
    origin,
    pay_request,
    pickup_slot,
    staff_login,
)
from test_counter import close_all, close_till, open_till, sell
from test_rewards import card_order, grant, ledger, points
from test_rewards import shop as shop_with_points

from tori.account_mail import prepare_message
from tori.aftercare import capture_for_refund, reserve_refund
from tori.assistant_tools import own_orders
from tori.db import database_engine
from tori.discounts import deposit_for
from tori.handover import received
from tori.main import app
from tori.models import (
    Appointment,
    CaptureDecision,
    ExchangeRate,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    PickupSlot,
    Quote,
    Refund,
    RefundUnit,
    TradeIn,
    Variant,
    WorkshopDay,
)
from tori.orders import (
    close_without_capture,
    decide_capture,
    expire_due,
    expire_order,
    locked_order,
)
from tori.rates import database_time, local_time
from tori.revenue import money
from tori.warranty import purchased

pytestmark = test_checkout.pytestmark
price = 120_158_574
deposit = 12_016_000
rest = price - deposit


reward_shop = shop_with_points


@pytest.fixture
def shop(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, str, int]]:
    client, sku, stores = checkout_data
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    set_price(sku, price)
    yield client, sku, stores[0]


def set_price(sku: str, amount: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(update(Variant).where(Variant.sku == sku).values(price_vnd=amount))


def bike_request(
    client: TestClient, sku: str, store: int, quantity: int = 1
) -> dict[str, object]:
    slot = pickup_slot(store)
    return {
        **pay_request(client, sku, quantity, pickup_store_id=store, pickup_slot_id=slot)
    }


def order_bike(client: TestClient, sku: str, store: int, quantity: int = 1) -> UUID:
    body = bike_request(client, sku, store, quantity)
    placed = client.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


def capture(order_id: UUID, amount: int = deposit, intent: str = "") -> str:
    with Session(database_engine()) as db, db.begin():
        return decide_capture(db, order_id, intent or f"pi_{order_id}", amount, "VND")


def state(order_id: UUID) -> tuple[str, str]:
    with Session(database_engine()) as db:
        order, payment = db.get(Order, order_id), db.get(Payment, order_id)
        assert order is not None and payment is not None
        return order.state, payment.state


def refunds(order_id: UUID) -> list[tuple[str, int, str]]:
    with Session(database_engine()) as db:
        return [
            (source, amount, status)
            for source, amount, status in db.execute(
                select(CaptureDecision.source, Refund.amount_minor, Refund.status)
                .join(Refund, Refund.settlement_key == CaptureDecision.settlement_key)
                .where(Refund.order_id == order_id)
                .order_by(CaptureDecision.source.desc())
            )
        ]


@pytest.fixture
def desk(shop: tuple[TestClient, str, int]) -> Iterator[TestClient]:
    _, sku, store = shop
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as staff:
        staff_login(staff, store)
        yield staff


def collect(desk: TestClient, order_id: UUID, amount: int = rest) -> int:
    return int(
        desk.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers(f"collect-{amount}"),
            json={"action": "collect", "amount_minor": amount, "reference": "slip 7"},
        ).status_code
    )


def end(client: TestClient, desk: TestClient, order_id: UUID, ending: str) -> None:
    """Close an order before pickup; the repeat must change nothing."""
    for _ in range(2):
        if ending == "cancel":
            revision = client.get(f"/api/orders/{order_id}").json()["revision"]
            client.post(
                f"/api/orders/{order_id}/cancel",
                headers=cash_headers("cancel"),
                json={"revision": revision, "shipment_ids": []},
            )
        elif ending == "refuse":
            refused = desk.post(
                f"/api/admin/orders/{order_id}/cash/pickup",
                headers=cash_headers("refuse"),
                json={"action": "refuse", "reason": "The bike is damaged"},
            )
            assert refused.status_code == 200, refused.text
        else:
            make_overdue(order_id)
            expire_due(database_engine(), cash_only=True)


def test_deposit_is_a_tenth_rounded_up() -> None:
    assert deposit_for(100_000_000) == 10_000_000
    assert deposit_for(100_000_001) == 10_001_000
    assert deposit_for(price) == deposit


def test_quote_splits_only_above_the_limit_and_only_for_pickup(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    body = pay_request(
        client, sku, 1, pickup_store_id=store, pickup_slot_id=pickup_slot(store)
    )

    def quote(**destination: object) -> tuple[int, dict[str, object]]:
        cart = client.get("/api/cart").json()
        answer = client.post(
            "/api/quotes/preview",
            headers=headers,
            json={
                "checkout_id": body["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                **destination,
            },
        )
        return answer.status_code, answer.json()

    status, offer = quote(pickup_store_id=store)
    assert (status, offer["total_minor"], offer["deposit_minor"]) == (
        200,
        price,
        deposit,
    )
    set_price(sku, 99_999_999)
    status, offer = quote(pickup_store_id=store)
    assert (status, offer["deposit_minor"]) == (200, 0)
    set_price(sku, 100_000_000)
    assert quote(pickup_store_id=store)[1]["deposit_minor"] == 10_000_000
    # Up to here the deposit itself is one charge; above it no choice of store helps.
    set_price(sku, 999_990_000)
    assert quote(pickup_store_id=store)[1]["deposit_minor"] == 99_999_000
    set_price(sku, 999_990_001)
    status, refused = quote(pickup_store_id=store)
    assert (status, refused["detail"]) == (409, {"code": "deposit_above_maximum"})
    set_price(sku, 100_000_000)
    # A slot after the seven days would start when the bike is no longer held.
    with Session(database_engine()) as db, db.begin():
        starts = database_time(db) + timedelta(days=8)
        late = PickupSlot(
            store_id=store,
            starts_at=starts,
            ends_at=starts + timedelta(hours=1),
            capacity=1,
        )
        db.add(late)
        db.flush()
        late_id = late.id
    status, refused = quote(pickup_store_id=store, pickup_slot_id=late_id)
    assert status == 409
    assert refused["detail"]["code"] == "deposit_slot_too_late"  # type: ignore[index]


def test_a_deposit_needs_the_goods_at_the_store_and_no_workshop_visit(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    pay_request(
        client, sku, 1, pickup_store_id=store, pickup_slot_id=pickup_slot(store)
    )

    def deposit_of() -> object:
        cart = client.get("/api/cart").json()
        answer = client.post(
            "/api/quotes/preview",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                "pickup_store_id": store,
            },
        ).json()
        return answer.get("deposit_minor") or answer["detail"]["code"]

    def stock_here(quantity: int) -> None:
        with Session(database_engine()) as db, db.begin():
            here = select(Variant.id).where(Variant.sku == sku)
            db.execute(
                update(Inventory)
                .where(Inventory.variant_id.in_(here), Inventory.store_id == store)
                .values(on_hand=quantity)
            )

    assert deposit_of() == deposit
    stock_here(0)
    # The other store would send it, and then it is too dear for one charge.
    assert deposit_of() == "charge_above_maximum"
    stock_here(1)
    assert deposit_of() == deposit
    (day,) = open_days(store, 1)
    cart = client.get("/api/cart").json()
    added = client.post(
        "/api/cart/services",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "service": "quick-check",
            "store_id": store,
            "starts_at": at(day, 0),
        },
    )
    assert added.status_code == 201, added.text
    assert deposit_of() == "charge_above_maximum"


@pytest.fixture
def dollar_rate(shop: tuple[TestClient, str, int]) -> Iterator[None]:
    source = f"fake-{shop[1]}"
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        db.add(
            ExchangeRate(source=source, effective_on=today, vnd_per_usd=Decimal(25000))
        )
    yield
    # Left behind, it would give every later test a price in dollars.
    with Session(database_engine()) as db, db.begin():
        rate = db.scalars(
            select(ExchangeRate).where(ExchangeRate.source == source)
        ).one()
        db.execute(update(Quote).where(Quote.rate_id == rate.id).values(rate_id=None))
        db.delete(rate)


@pytest.mark.usefixtures("dollar_rate")
def test_an_english_order_above_the_limit_pays_the_same_deposit_in_dong(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    delivery_zone(sku, store)
    slot = pickup_slot(store)
    body = pay_request(
        client, sku, 1, locale="en", pickup_store_id=store, pickup_slot_id=slot
    )

    def preview(locale: str, **destination: object) -> tuple[int, dict[str, object]]:
        answer = client.post(
            "/api/quotes/preview",
            headers=headers,
            json={
                "checkout_id": body["checkout_id"],
                "revision": body["revision"],
                "locale": locale,
                **destination,
            },
        )
        return answer.status_code, answer.json()

    for locale in ("vi", "en"):
        status, refused = preview(
            locale, delivery_locality=sku, delivery_address="12 Lê Lợi"
        )
        assert (status, refused["detail"]) == (
            409,
            {"code": "charge_above_maximum", "limit": 99_999_999, "currency": "VND"},
        )

    placed = client.post("/api/orders", headers=cash_headers("order"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db:
        order, payment = db.get(Order, order_id), db.get(Payment, order_id)
        assert order is not None and payment is not None
        assert (order.currency, order.total_minor) == ("VND", price)
        assert payment.expected_minor == deposit
    assert capture(order_id) == "sale"
    assert state(order_id) == ("kept", "deposit_paid")


@pytest.mark.usefixtures("dollar_rate")
def test_an_english_order_at_the_limit_stays_in_dollars(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    set_price(sku, 99_999_999)
    body = pay_request(
        client,
        sku,
        1,
        locale="en",
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
    )
    placed = client.post("/api/orders", headers=cash_headers("order"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db:
        order, payment = db.get(Order, order_id), db.get(Payment, order_id)
        assert order is not None and payment is not None
        total = order.total_minor
        assert total == 400_000
        assert (order.currency, payment.expected_minor) == ("USD", total)
        job = db.scalars(
            select(OutboxJob).where(
                OutboxJob.order_id == order_id, OutboxJob.kind == "create_session"
            )
        ).one()
        [line] = job.payload["request"]["line_items"]
        assert line["price_data"]["currency"] == "usd"
        assert line["price_data"]["unit_amount"] * line["quantity"] == total
    with Session(database_engine()) as db, db.begin():
        decided = decide_capture(db, order_id, f"pi_{order_id}", total, "USD")
    assert decided == "sale"
    assert state(order_id) == ("kept", "captured")
    seen = client.get(f"/api/orders/{order_id}").json()
    assert (seen["cash"], seen["deposit_minor"]) == (None, 0)


@pytest.mark.usefixtures("dollar_rate")
def test_the_workshop_list_carries_the_rate_its_checkout_charges_with(
    shop: tuple[TestClient, str, int],
) -> None:
    assert Decimal(shop[0].get("/api/services").json()["usd_rate"]["vnd_per_usd"]) == (
        25000
    )


def test_deposit_then_rest_at_the_desk(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    sign_in(client)
    order_id = order_bike(client, sku, store)
    unpaid = client.get(f"/api/orders/{order_id}").json()
    assert (unpaid["cash"], unpaid["deposit_minor"]) == (None, deposit)
    with Session(database_engine()) as db:
        job = db.scalars(
            select(OutboxJob).where(
                OutboxJob.order_id == order_id, OutboxJob.kind == "create_session"
            )
        ).one()
        [line] = job.payload["request"]["line_items"]
        assert line["price_data"]["unit_amount"] * line["quantity"] == deposit
        assert "Đặt cọc" in line["price_data"]["product_data"]["name"]
    with pytest.raises(ValueError):
        capture(order_id, price)
    assert capture(order_id) == "sale"
    assert capture(order_id) == "sale"  # the same event again
    assert state(order_id) == ("kept", "deposit_paid")
    with Session(database_engine()) as db:
        order = db.get(Order, order_id)
        assert order is not None
        held = order.deadline - database_time(db)
        assert timedelta(days=6, hours=23) < held <= timedelta(days=7)
        job = db.scalars(
            select(OutboxJob).where(
                OutboxJob.order_id == order_id, OutboxJob.kind == "confirm_order"
            )
        ).one()
        mail = prepare_message(db, job)
        assert mail is not None
        for amount in ("12.016.000", "108.142.574", "120.158.574"):
            assert amount in mail.body
        buyer = db.scalar(select(Order.principal).where(Order.id == order_id))
        assert "rest_due_on" in str(own_orders(db, buyer))
    cash = {
        "method": "cash_pickup",
        "state": "cash_due",
        "amount_minor": rest,
        "currency": "VND",
        "deposit_minor": deposit,
    }
    assert client.get(f"/api/orders/{order_id}").json()["cash"] == cash
    path = f"/api/admin/orders/{order_id}"
    assert desk.get(path).json()["cash"] == cash
    # The queue lists the pickups of today.
    with Session(database_engine()) as db, db.begin():
        appointment = db.get(Appointment, order_id)
        assert appointment is not None
        slot = db.get(PickupSlot, appointment.slot_id)
        assert slot is not None
        slot.starts_at = database_time(db) - timedelta(hours=1)
    queue = desk.get(f"/api/admin/pickup-queue/{store}").json()["items"]
    assert [row["unpaid_vnd"] for row in queue if row["order_id"] == str(order_id)] == [
        rest
    ]
    handed = desk.post(f"{path}/collect", headers=headers)
    assert handed.json()["detail"]["code"] == "cash_confirmation_required"
    assert collect(desk, order_id, price) == 409
    assert collect(desk, order_id) == 200
    assert collect(desk, order_id) == 200  # the same key again
    assert state(order_id) == ("kept", "cash_received")
    assert history(order_id, "collect")[0][1]["reference"] == "slip 7"
    # The bike is paid in full at the desk: the warranty counts from there.
    with Session(database_engine()) as db:
        order = db.get_one(Order, order_id)
        unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).one()
        paid_at = received(db, order, unit)
        assert paid_at is not None and purchased(db, order, unit) == paid_at
    # A second card payment goes back whole and changes nothing else.
    assert capture(order_id, intent=f"pi_second_{order_id}") == "reversal"
    assert state(order_id) == ("kept", "cash_received")


@pytest.mark.parametrize("ending", ["cancel", "refuse", "expire"])
def test_every_end_before_pickup_returns_the_whole_deposit_once(
    shop: tuple[TestClient, str, int], desk: TestClient, ending: str
) -> None:
    client, sku, store = shop
    before = on_hand(sku)
    order_id = order_bike(client, sku, store)
    capture(order_id)
    end(client, desk, order_id, ending)
    assert state(order_id) == ("closed", "void")
    assert refunds(order_id) == [("stripe", deposit, "due")]
    assert on_hand(sku) == before
    with Session(database_engine()) as db:
        appointment = db.get(Appointment, order_id)
        assert appointment is not None and appointment.state == "released"
    assert collect(desk, order_id) == 409
    # A charge that arrives after the close goes back too.
    assert capture(order_id, intent=f"pi_late_{order_id}") == "reversal"


@pytest.mark.parametrize("ending", ["cancel", "refuse", "expire"])
def test_the_account_list_says_that_a_deposit_waits_for_its_refund(
    shop: tuple[TestClient, str, int], desk: TestClient, ending: str
) -> None:
    client, sku, store = shop
    sign_in(client)
    order_id = order_bike(client, sku, store)
    capture(order_id)

    def shown() -> str:
        (row,) = client.get("/api/me/orders").json()
        return str(row["payment_status"])

    assert shown() == "deposit_paid"
    end(client, desk, order_id, ending)
    assert shown() == "refund_due"
    paid_back(order_id)
    assert shown() == "refunded"


def test_late_capture_after_an_unpaid_close_is_reversed(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
    assert capture(order_id) == "reversal"
    assert state(order_id)[0] == "closed"
    assert refunds(order_id) == [("stripe", deposit, "due")]


def test_collection_and_cancel_together_have_one_outcome(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    revision = client.get(f"/api/orders/{order_id}").json()["revision"]
    statuses = together(
        (
            client,
            f"/api/orders/{order_id}/cancel",
            "cancel",
            {"revision": revision, "shipment_ids": []},
        ),
        (
            desk,
            f"/api/admin/orders/{order_id}/cash/pickup",
            "collect",
            {"action": "collect", "amount_minor": rest},
        ),
    )
    assert statuses == [200, 409]
    assert (state(order_id), refunds(order_id)) in (
        (("kept", "cash_received"), []),
        (("closed", "void"), [("stripe", deposit, "due")]),
    )


def test_returns_use_the_card_first_and_the_reports_agree(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    restock(sku, 2)
    sign_in(client)
    order_id = order_bike(client, sku, store, 2)
    total = 2 * price
    paid = deposit_for(total)
    capture(order_id, paid)
    close_all()
    shift = open_till(desk, store, 500_000)
    assert collect(desk, order_id, total - paid) == 200

    def sums() -> tuple[int, int, int]:
        with Session(database_engine()) as db:
            now = database_time(db)
            rows = money(True, now - timedelta(days=1), now + timedelta(days=9))
            found = db.execute(select(rows.c.kind, rows.c.order_id, rows.c.sale)).all()
            mine = [row for row in found if row.order_id == order_id]
            return (
                sum(row.sale for row in mine),
                sum(row.sale for row in mine if row.kind == "unexplained"),
                sum(row.sale < 0 for row in mine),
            )

    assert sums() == (total, 0, 0)
    with TestClient(app, base_url=origin, client=(f"admin-{sku}", 5000)) as admin:
        staff_login(admin, None)
        units = admin.get(f"/api/admin/orders/{order_id}").json()["units"]
        for unit in (row["id"] for row in units):
            detail = client.get(f"/api/orders/{order_id}").json()
            claimed = client.post(
                f"/api/orders/{order_id}/returns",
                headers=cash_headers(f"return-{unit}"),
                json={
                    "revision": detail["revision"],
                    "unit_ids": [unit],
                    "reason": "Too big",
                },
            )
            assert claimed.status_code in (200, 201), claimed.text
            [claim] = claimed.json()["claim_ids"]
            for body in (
                {"action": "approve"},
                {
                    "action": "receive",
                    "condition": "saleable",
                    "verified_issue": "unused",
                },
                {"action": "settle"},
            ):
                done = admin.post(
                    f"/api/admin/orders/{order_id}/returns/{claim}",
                    headers=cash_headers(f"{claim}-{body['action']}"),
                    json={"reason": "Checked", **body},
                )
                assert done.status_code == 200, done.text
            assert done.json()["refund_minor"] == price
    # First item: the card part, then cash. Second item: cash alone.
    assert sorted(refunds(order_id)) == sorted(
        [
            ("stripe", paid, "due"),
            ("cash", price - paid, "cash_due"),
            ("cash", price, "cash_due"),
        ]
    )
    with Session(database_engine()) as db:
        parts = db.scalars(
            select(RefundUnit.amount_minor)
            .join(Refund, Refund.id == RefundUnit.refund_id)
            .where(Refund.order_id == order_id)
        ).all()
        assert sorted(part or price for part in parts) == sorted(
            [paid, price - paid, price]
        )
    # Only the cash part leaves the till; the card part is not the desk's business.
    with TestClient(app, base_url=origin, client=(f"payer-{sku}", 5000)) as admin:
        staff_login(admin, None)
        page = f"/api/admin/orders/{order_id}"
        rows = admin.get(page).json()["cash_refunds"]
        for refund in (row for row in rows if row["status"] == "cash_due"):
            handed = admin.post(
                f"{page}/cash/refunds/{refund['id']}/pay",
                headers=cash_headers(refund["id"]),
                json={"amount_minor": refund["amount_minor"]},
            )
            assert handed.status_code == 200, handed.text
    closed = close_till(desk, store, shift, 500_000)
    assert (closed["difference_vnd"], closed["takings"]["pickups"]) == (0, total - paid)
    assert closed["takings"]["paid_back"] == total - paid


def test_the_till_counts_the_rest_and_a_counter_sale_needs_no_deposit(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    restock(sku, 2)
    sign_in(client)
    order_id = order_bike(client, sku, store)
    capture(order_id)
    close_all()
    shift = open_till(desk, store, 500_000)
    assert collect(desk, order_id) == 200
    sale = {
        "locale": "vi",
        "lines": [{"sku": sku, "quantity": 1}],
        "total_minor": price,
        "received_minor": price,
    }
    assert sell(desk, store, sale).status_code == 201
    # The deposit went to the card; only the rest is in the till.
    closed = close_till(desk, store, shift, 500_000 + rest + price)
    assert closed["difference_vnd"] == 0
    assert closed["takings"] == {
        "counter": price,
        "pickups": rest,
        "deliveries": 0,
        "paid_back": 0,
    }


@pytest.mark.parametrize(
    ("reduction", "ending"),
    [
        ("trade_in", "cancel"),
        ("trade_in", "expire"),
        ("trade_in", "old bike"),
        ("points", "cancel"),
        ("points", "expire"),
    ],
)
def test_credit_and_points_lower_the_deposit_and_come_back_once(
    reward_shop: tuple[TestClient, TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    reduction: str,
    ending: str,
) -> None:
    client, admin, sku, stores = reward_shop
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    set_price(sku, price)
    grant(sku, 2_000)
    if reduction == "trade_in":
        off = 5_000_000
        credit = quoted_credit(sku, stores[0], off)
        order_id = credit_purchase(client, sku, stores[0], credit)
        assert credit_order(credit) == order_id
    else:
        off = 15_000
        order_id = card_order(client, sku, stores[0], reward_points=1_500)
        assert points(client) == 500
    detail = client.get(f"/api/orders/{order_id}").json()
    paid = deposit_for(price - off)
    assert (detail["total_minor"], detail["deposit_minor"]) == (price - off, paid)
    assert capture(order_id, paid) == "sale"
    if ending == "old bike":
        pickup = admin.get(f"/api/admin/orders/{order_id}").json()["pickup"]
        assert pickup["trade_in_refund_minor"] == paid
        assert [refuse(admin, order_id)[0] for _ in range(2)] == [200, 200]
    else:
        end(client, admin, order_id, ending)
    assert state(order_id) == ("closed", "void")
    assert refunds(order_id) == [("stripe", paid, "due")]
    assert points(client) == 2_000
    if reduction == "trade_in":
        assert credit_order(credit) is None
        with Session(database_engine()) as db:
            row = db.get(TradeIn, credit)
            # Taken by the order, then given back: one change each.
            assert row is not None and (row.status, row.revision) == ("quoted", 3)
    else:
        assert ledger(order_id) == [("redeem", -1_500), ("restore", 1_500)]


def test_expiry_wins_over_a_collection_that_waited_past_the_deadline(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    before = on_hand(sku)
    order_id = order_bike(client, sku, store)
    capture(order_id)
    with ThreadPoolExecutor() as pool:
        with Session(database_engine()) as db, db.begin():
            order = db.get(Order, order_id, with_for_update=True)
            assert order is not None
            # Sent in time, but another change of the order holds it up.
            asked = pool.submit(collect, desk, order_id)
            time.sleep(0.3)
            assert not asked.done()
            order.deadline = database_time(db) - timedelta(seconds=1)
        swept = pool.submit(expire_due, database_engine(), cash_only=True)
        assert asked.result(timeout=20) == 409
        swept.result(timeout=20)
    # The sweep passes over an order that is busy; the next one takes it.
    expire_due(database_engine(), cash_only=True)
    assert state(order_id) == ("closed", "void")
    assert refunds(order_id) == [("stripe", deposit, "due")]
    assert on_hand(sku) == before


def test_collection_at_the_deadline_has_one_outcome(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id)
        assert order is not None
        order.deadline = database_time(db) + timedelta(milliseconds=60)
    with ThreadPoolExecutor() as pool:
        asked = pool.submit(collect, desk, order_id)
        for _ in range(30):
            expire_due(database_engine(), cash_only=True)
            time.sleep(0.01)
        answer = asked.result(timeout=20)
    expire_due(database_engine(), cash_only=True)
    assert (answer, state(order_id), refunds(order_id)) in (
        (200, ("kept", "cash_received"), []),
        (409, ("closed", "void"), [("stripe", deposit, "due")]),
    )


@pytest.mark.parametrize("stock", ["free", "gone"])
@pytest.mark.parametrize("closed", [False, True])
def test_late_capture_keeps_the_order_only_while_open_and_in_stock(
    shop: tuple[TestClient, str, int], stock: str, closed: bool
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    make_overdue(order_id)
    expire_due(database_engine())
    assert state(order_id)[0] == "checking"
    if closed:
        with Session(database_engine()) as db, db.begin():
            close_without_capture(db, order_id)
    if stock == "gone":
        restock(sku, 0)
    before = on_hand(sku)
    kept = stock == "free" and not closed
    for _ in range(2):  # the same event twice
        assert capture(order_id) == ("sale" if kept else "reversal")
    if kept:
        assert state(order_id) == ("kept", "deposit_paid")
        assert refunds(order_id) == []
        with Session(database_engine()) as db:
            order = db.get(Order, order_id)
            assert order is not None
            # The seven days start at the payment, not at the order.
            assert order.deadline > database_time(db) + timedelta(days=6, hours=23)
    else:
        assert state(order_id)[0] == "closed"
        assert refunds(order_id) == [("stripe", deposit, "due")]
        assert on_hand(sku) == before


@pytest.mark.parametrize("keys", [("rest", "rest"), ("rest", "rest-2")])
def test_a_double_click_records_the_rest_once(
    shop: tuple[TestClient, str, int], desk: TestClient, keys: tuple[str, str]
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    path = f"/api/admin/orders/{order_id}/cash/pickup"
    body: dict[str, object] = {"action": "collect", "amount_minor": rest}
    statuses = together(*((desk, path, key, body) for key in keys))
    assert statuses == ([200, 200] if keys[0] == keys[1] else [200, 409])
    assert state(order_id) == ("kept", "cash_received")
    assert len(history(order_id, "collect")) == 1
    with Session(database_engine()) as db:
        taken = db.scalars(
            select(CaptureDecision.amount_minor).where(
                CaptureDecision.order_id == order_id, CaptureDecision.source == "cash"
            )
        ).all()
    assert taken == [rest]


def sold(order_id: UUID) -> int:
    with Session(database_engine()) as db:
        now = database_time(db)
        rows = money(True, now - timedelta(days=1), now + timedelta(days=9))
        return int(
            db.scalar(select(func.sum(rows.c.sale)).where(rows.c.order_id == order_id))
            or 0
        )


def refunded() -> Counter[str]:
    """Refunds of the whole shop by kind: the report names no order for them."""
    with Session(database_engine()) as db:
        now = database_time(db)
        rows = money(True, now - timedelta(days=1), now + timedelta(days=9))
        return Counter(
            {
                kind: int(amount)
                for kind, amount in db.execute(
                    select(rows.c.kind, func.sum(rows.c.refund)).group_by(rows.c.kind)
                )
            }
        )


def paid_back(order_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund).where(Refund.order_id == order_id).values(status="succeeded")
        )


def test_the_order_page_names_the_last_opening_before_a_limit_in_the_night(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    # Friday in two shifts, Saturday closed, Sunday open, Monday not planned.
    planned = {3: [[480, 690], [780, 1020]], 4: [], 5: [[540, 720]]}

    def shown(limit: str) -> datetime | None:
        end = datetime.fromisoformat(f"2031-01-{limit}:00+07:00")
        with Session(database_engine()) as db, db.begin():
            db.execute(update(Order).where(Order.id == order_id).values(deadline=end))
        page = client.get(f"/api/orders/{order_id}").json()
        assert datetime.fromisoformat(page["deadline"]) == end
        return page["collect_by"] and datetime.fromisoformat(page["collect_by"])

    def closing(moment: str) -> datetime:
        return datetime.fromisoformat(f"2031-01-{moment}:00+07:00")

    with Session(database_engine()) as db, db.begin():
        for day, intervals in planned.items():
            db.add(
                WorkshopDay(store_id=store, day=date(2031, 1, day), intervals=intervals)
            )
    try:
        assert shown("05T04:44") == closing("03T17:00")
        assert shown("04T10:00") == closing("03T17:00")
        assert shown("03T12:15") == closing("03T11:30")
        assert shown("05T23:00") == closing("05T12:00")
        # Open at the limit, at the closing minute, or hours nobody planned.
        assert shown("03T09:00") is shown("03T17:00") is shown("06T04:44") is None
    finally:
        with Session(database_engine()) as db, db.begin():
            # Other tests keep bookings on their own days of that year.
            db.execute(
                delete(WorkshopDay).where(
                    WorkshopDay.store_id == store,
                    WorkshopDay.day.in_([date(2031, 1, day) for day in planned]),
                )
            )


def test_the_order_page_follows_the_deposit_the_rest_and_both_refunds(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)

    def shown() -> str:
        return str(client.get(f"/api/orders/{order_id}").json()["payment_status"])

    assert shown() == "unpaid"
    capture(order_id)
    assert shown() == "deposit_paid"
    assert capture(order_id, intent=f"pi_second_{order_id}") == "reversal"
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund)
            .where(Refund.operation == f"reversal:pi_second_{order_id}")
            .values(status="succeeded")
        )
    assert shown() == "deposit_paid"
    assert collect(desk, order_id) == 200
    assert shown() == "paid"
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id, with_for_update=True)
        units = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).all()
        first = capture_for_refund(db, order)
        card = reserve_refund(db, order, first, f"{order_id}:return", list(units))
        assert card is not None
        card.status = "succeeded"
    assert shown() == "paid"  # the cash part is still open
    paid_back(order_id)
    assert shown() == "refunded"


def test_a_returned_deposit_is_in_the_report_as_a_refund_of_the_bike(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    before = refunded()
    end(client, desk, order_id, "cancel")
    assert refunded() == before  # not paid back yet
    paid_back(order_id)
    assert sold(order_id) == deposit
    assert refunded() - before == {"bike": deposit}


def test_partial_returns_never_give_back_more_than_each_payment(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    restock(sku, 2)
    [other] = twins(sku, store, 1)
    cart = client.get("/api/cart").json()
    added = client.put(
        f"/api/cart/lines/{other}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    )
    assert added.status_code == 200, added.text
    order_id = order_bike(client, sku, store, 2)
    total = 3 * price
    paid = deposit_for(total)
    capture(order_id, paid)
    assert collect(desk, order_id, total - paid) == 200
    small = 1_000_000
    with Session(database_engine()) as db, db.begin():
        # One cheap item, so that the first return leaves some of the card payment.
        units = db.scalars(
            select(OrderUnit)
            .join(OrderLine)
            .where(OrderLine.order_id == order_id)
            .order_by(OrderUnit.id)
        ).all()
        for unit, amount in zip(units, (small, 2 * price - small), strict=False):
            unit.gross_minor = unit.net_minor = amount
        unit_ids = [unit.id for unit in units]
    expected = [
        [("stripe", small, "due")],
        [("stripe", paid - small, "due"), ("cash", 2 * price - paid, "cash_due")],
        [("cash", price, "cash_due")],
    ]
    done: list[tuple[str, int, str]] = []
    for index, parts in enumerate(expected):
        with Session(database_engine()) as db, db.begin():
            order = db.get(Order, order_id, with_for_update=True)
            assert order is not None
            unit = db.get_one(OrderUnit, unit_ids[index])
            first = capture_for_refund(db, order)
            reserve_refund(db, order, first, f"{order_id}:part{index}", [unit])
        done += parts
        assert sorted(refunds(order_id)) == sorted(done)
    # Both payments are used up: not one dong more goes back.
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id, with_for_update=True)
        assert order is not None
        unit = db.get_one(OrderUnit, unit_ids[0])
        with pytest.raises(HTTPException) as refused:
            reserve_refund(
                db, order, capture_for_refund(db, order), f"{order_id}:more", [unit]
            )
        assert "refund_balance_unavailable" in str(refused.value.detail)
    before = refunded()
    paid_back(order_id)
    assert sold(order_id) == total
    assert refunded() - before == {"bike": total}


def deposit_offer(
    buyer: TestClient, sku: str, store: int, quantity: int = 1
) -> str | None:
    """Why the preview and the quote refuse this many, or with 0 the cart as it is."""
    cart = buyer.get("/api/cart").json()
    if quantity:
        cart = buyer.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": quantity,
            },
        ).json()
    codes = set()
    for path in ("/api/quotes/preview", "/api/quotes"):
        answer = buyer.post(
            path,
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                "pickup_store_id": store,
                "pickup_slot_id": pickup_slot(store),
            },
        )
        assert answer.status_code in (200, 201, 409), answer.text
        codes.add(answer.json()["detail"]["code"] if answer.is_error else None)
    [code] = codes
    return code


def test_an_account_has_at_most_three_open_cash_and_deposit_orders(
    shop: tuple[TestClient, str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, sku, store = shop
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    first, second, fourth, cheap = twins(sku, store, 4)
    set_price(cheap, 1_000_000)
    pickup_order(buyer, sku, store, "cash")
    paid = [order_bike(buyer, first, store)]
    assert capture(paid[0]) == "sale"
    paid.append(order_bike(buyer, second, store))
    assert capture(paid[1]) == "sale"
    assert deposit_offer(buyer, fourth, store) == "deposit_order_limit"
    cart = buyer.get("/api/cart").json()
    emptied = buyer.delete(
        f"/api/cart/lines/{fourth}",
        headers=headers,
        params={"checkout_id": cart["checkout_id"], "revision": cart["revision"]},
    )
    assert emptied.status_code == 200, emptied.text
    assert cash_offer(buyer, cheap, 1, store) == "cash_order_limit"
    # An order paid in full by card is not limited.
    full = order_bike(buyer, cheap, store)
    assert capture(full, 1_000_000) == "sale"
    revision = buyer.get(f"/api/orders/{paid[0]}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{paid[0]}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision, "shipment_ids": []},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert deposit_offer(buyer, fourth, store) is None


def test_open_deposit_orders_share_the_two_units_of_an_item(
    shop: tuple[TestClient, str, int],
    desk: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, store = shop
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    restock(sku, 10)
    assert deposit_offer(buyer, sku, store, 3) == "deposit_item_limit"
    assert deposit_offer(buyer, sku, store, 2) is None
    order_id = order_bike(buyer, sku, store, 2)
    # The unpaid order of this very cart does not count: paying leads back to it.
    assert deposit_offer(buyer, sku, store, 0) is None
    paid = deposit_for(2 * price)
    assert capture(order_id, paid) == "sale"
    assert deposit_offer(buyer, sku, store) == "deposit_item_limit"
    assert collect(desk, order_id, 2 * price - paid) == 200
    pickup_order(buyer, sku, store, "cash")
    assert deposit_offer(buyer, sku, store, 2) == "deposit_item_limit"
    assert deposit_offer(buyer, sku, store) is None


def test_racing_guests_share_the_three_deposit_orders_of_one_phone(
    shop: tuple[TestClient, str, int],
) -> None:
    buyer, sku, store = shop
    # One product each: another order's stock change would refuse the frozen quote.
    skus = [sku, *twins(sku, store, 4)]
    number = f"84{uuid4().int % 10**7:07d}"
    phones = [f"0{number}", f"+84 {number}", f"0084-{number}", f"84 0{number}"]
    guests = [
        buyer,
        *(TestClient(app, base_url=origin, client=(f"{n}-{sku}", 1)) for n in range(4)),
    ]
    bodies = [
        {**bike_request(guest, item, store), "phone": phone}
        for guest, item, phone in zip(
            guests, skus, [*phones, f"09{uuid4().int % 10**8:08d}"], strict=True
        )
    ]
    assert together(
        *(
            (guest, "/api/orders", "race", body)
            for guest, body in zip(guests[:4], bodies[:4], strict=True)
        )
    ) == [201, 201, 201, 409]
    # The three are still unpaid. The refused guest reads why, another phone may order.
    answers = [
        guest.post("/api/orders", headers=cash_headers("race"), json=body)
        for guest, body in zip(guests, bodies, strict=True)
    ]
    assert sorted(answer.status_code for answer in answers) == [201, 201, 201, 201, 409]
    assert [
        answer.json()["detail"]["code"]
        for answer in answers
        if answer.status_code == 409
    ] == ["deposit_phone_limit"]


def test_an_order_whose_payment_is_being_checked_still_counts(
    shop: tuple[TestClient, str, int],
) -> None:
    _, sku, store = shop
    phone = f"09{uuid4().int % 10**8:08d}"
    answers = []
    for number, item in enumerate([sku, *twins(sku, store, 3)]):
        with TestClient(app, base_url=origin, client=(f"{number}-{sku}", 1)) as guest:
            body = {**bike_request(guest, item, store), "phone": phone}
            answer = guest.post("/api/orders", headers=cash_headers("check"), json=body)
        answers.append(answer)
        if number < 3:
            assert answer.status_code == 201, answer.text
            with Session(database_engine()) as db, db.begin():
                # The time to pay is over, but the provider has not answered yet.
                order = db.get_one(Order, UUID(answer.json()["order_id"]))
                order.state = "checking"
    assert answers[-1].json()["detail"]["code"] == "deposit_phone_limit"


def test_a_paid_deposit_holds_the_bike_until_its_deadline(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    assert capture(order_id) == "sale"

    def expire() -> bool:
        with Session(database_engine()) as db, db.begin():
            return expire_order(db, order_id)

    # The sweep chose it, but a new look under the lock decides.
    assert not expire()
    assert state(order_id) == ("kept", "deposit_paid") and refunds(order_id) == []
    make_overdue(order_id)
    assert expire()
    assert state(order_id) == ("closed", "void")


def test_a_refund_from_two_payments_names_the_delivery_fee_once(
    shop: tuple[TestClient, str, int], desk: TestClient
) -> None:
    client, sku, store = shop
    order_id = order_bike(client, sku, store)
    capture(order_id)
    assert collect(desk, order_id) == 200
    with Session(database_engine()) as db:
        order = locked_order(db, order_id)
        assert order is not None
        card = capture_for_refund(db, order)
        reserve_refund(db, order, card, "fee", [], delivery_fee=deposit + 1)
        parts = db.execute(
            select(Refund.amount_minor, Refund.includes_delivery_fee)
            .where(Refund.order_id == order_id)
            .order_by(Refund.amount_minor.desc())
        ).all()
        assert [tuple(row) for row in parts] == [(deposit, True), (1, False)]
        db.rollback()


def test_racing_guests_of_one_phone_share_the_two_units_of_an_item(
    shop: tuple[TestClient, str, int],
) -> None:
    buyer, sku, store = shop
    restock(sku, 10)
    phone = f"09{uuid4().int % 10**8:08d}"
    with TestClient(app, base_url=origin, client=(f"second-{sku}", 1)) as other:
        first = {**bike_request(buyer, sku, store, 2), "phone": phone}
        second = {**bike_request(other, sku, store), "phone": f"+84{phone[1:]}"}
        assert together(
            (buyer, "/api/orders", "a", first), (other, "/api/orders", "b", second)
        ) == [201, 409]
        codes = [
            answer.json()["detail"]["code"]
            for answer in (
                buyer.post("/api/orders", headers=cash_headers("a"), json=first),
                other.post("/api/orders", headers=cash_headers("b"), json=second),
            )
            if answer.status_code == 409
        ]
    assert codes == ["deposit_item_limit"]


def test_two_devices_of_one_account_cannot_pass_the_deposit_limit_together(
    shop: tuple[TestClient, str, int],
) -> None:
    buyer, sku, store = shop
    email = sign_in(buyer)
    restock(sku, 10)
    first = bike_request(buyer, sku, store)
    with TestClient(app, base_url=origin, client=(f"second-{sku}", 5000)) as phone:
        # A cart filled as a guest replaces the account's own cart after sign-in.
        bike_request(phone, sku, store, 2)
        login = phone.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        )
        assert login.status_code == 200, login.text
        second = bike_request(phone, sku, store, 2)
        assert first["checkout_id"] != second["checkout_id"]
        assert together(
            (buyer, "/api/orders", "a", first), (phone, "/api/orders", "b", second)
        ) == [201, 404]
    with Session(database_engine()) as db:
        [order_id] = db.scalars(
            select(Order.id)
            .join(OrderLine)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .where(Variant.sku == sku)
        )
    assert capture(order_id, deposit_for(2 * price)) == "sale"
    assert deposit_offer(buyer, sku, store) == "deposit_item_limit"


def test_a_deposit_order_needs_one_phone_number(
    shop: tuple[TestClient, str, int],
) -> None:
    client, sku, store = shop
    body = bike_request(client, sku, store)
    refused = client.post(
        "/api/orders",
        headers=cash_headers("order"),
        json={**body, "phone": "0901234567 #2"},
    )
    assert refused.status_code == 422, refused.text
    assert [row["loc"] for row in refused.json()["detail"]] == [["body", "phone"]]


@pytest.mark.parametrize(
    "found",
    [
        "unpaid",
        "checking",
        "closed unpaid",
        "ordinary order",
        "deposit paid",
        "rest received",
        "cancelled",
        "same release",
    ],
)
def test_rollback_stops_while_a_deposit_order_is_open(
    shop: tuple[TestClient, str, int], desk: TestClient, found: str, tmp_path: Path
) -> None:
    client, sku, store = shop
    if found == "ordinary order":
        set_price(sku, 1_000_000)
    order_id = order_bike(client, sku, store)
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id, with_for_update=True)
        assert order is not None and order.state == "pending"
        if found == "checking":
            order.state = "checking"
        elif found == "closed unpaid":
            close_without_capture(db, order_id)
    if found in ("deposit paid", "rest received", "cancelled", "same release"):
        capture(order_id)
    if found == "rest received":
        assert collect(desk, order_id) == 200
    if found == "cancelled":
        end(client, desk, order_id, "cancel")

    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_deposit.py"
    assert (here / marker).exists()
    for release in ("new", "old"):
        saved = tmp_path / "state/releases" / release / marker
        saved.parent.mkdir(parents=True)
        if release == "new" or found == "same release":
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
        # Other tests leave deposits behind: only this order counts.
        db.execute(text(
            "CREATE TEMP TABLE payments AS SELECT * FROM public.payments "
            "WHERE order_id = '{order_id}'"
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
    if found in ("unpaid", "checking", "deposit paid"):
        assert result.returncode == 1
        assert "cannot handle the open deposit orders" in result.stderr
        assert active.read_text() == "new\nold\n"
    else:
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
