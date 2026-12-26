from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_cash import cash_headers, delivery_zone
from test_checkout import origin, pay_request, staff_login
from test_rewards import capture, decide_return, deliver
from test_size_exchange import act, add_size, asked, done, passed

from tori.account_mail import demo_activity_domain
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Booking,
    CaptureDecision,
    Checkout,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    Quote,
    Refund,
    RefundAttempt,
    RefundUnit,
    Service,
    Shipment,
    User,
    Variant,
    WorkshopDay,
)
from tori.rates import local_time
from tori.revenue import CurrencyReport, Period, money, revenue_report
from tori.staff_operations import all_time_revenue

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]
path = "/api/admin/revenue"
# So far ahead that no other test has money in these periods.
today = date(2071, 3, 10)


def at(days_ago: int, clock: str = "12:00") -> datetime:
    day = today - timedelta(days=days_ago)
    return datetime.combine(day, time.fromisoformat(clock), local_time)


@dataclass
class Till:
    """Writes paid orders straight into the tables, inside one transaction."""

    db: Session
    variant: Variant
    stores: list[int]

    def sell(
        self,
        placed: datetime,
        prices: list[tuple[int, int]],
        *,
        fee: int = 0,
        service: int = 0,
        discount: int = 0,
        extra: int = 0,
        shipped: bool = False,
        collected: datetime | None = None,
        email: str | None = None,
        currency: str = "VND",
        outcome: str = "sale",
        dated: bool = True,
    ) -> tuple[Order, list[OrderUnit]]:
        """`prices` is a store and an amount per item; the fee and visit come on top.

        `discount` comes off every item and `extra` is money that nothing explains.
        """
        goods = sum(price - discount for _, price in prices)
        db, total = self.db, goods + fee + service + extra
        user = User(email=email or f"{uuid4().hex}@example.test")
        db.add(user)
        db.flush()
        checkout = Checkout(user_id=user.id)
        db.add(checkout)
        db.flush()
        quote = Quote(
            checkout_id=checkout.id, cart_revision=1, expires_at=placed, snapshot={}
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=user.id,
            request_key=uuid4().hex,
            request_digest="",
            state="kept",
            deadline=placed + timedelta(minutes=30),
            currency=currency,
            total_minor=total,
            snapshot={
                "quote": {"fee_minor": fee},
                **({"reserved_at": placed.isoformat()} if dated else {}),
            },
        )
        db.add(order)
        db.flush()
        cash = collected is not None
        db.add(
            Payment(
                order_id=order.id,
                currency=currency,
                expected_minor=total,
                state="cash_received" if cash else "captured",
                method="cash_pickup" if cash else "card",
            )
        )
        db.add(
            CaptureDecision(
                settlement_key=f"cash:{order.id}" if cash else str(order.id),
                source="cash" if cash else "stripe",
                order_id=order.id,
                outcome=outcome,
                amount_minor=total,
            )
        )
        if collected is not None:
            self.note(order, "collect", collected)
        line = OrderLine(
            order_id=order.id,
            variant_id=self.variant.id,
            sku=self.variant.sku,
            name="Bike",
            options={},
            quantity=len(prices),
            unit_minor=0,
        )
        db.add(line)
        if service:
            db.add(
                WorkshopDay(store_id=self.stores[0], day=placed.date(), intervals=[])
            )
            db.flush()
            db.add(
                Booking(
                    id=uuid4(),
                    order_id=order.id,
                    service_code=self.service_code(),
                    service_revision=1,
                    name="Fit",
                    store_id=self.stores[0],
                    day=placed.date(),
                    starts_at=placed,
                    ends_at=placed + timedelta(hours=1),
                    state="released",
                    gross_minor=service,
                    discount_minor=0,
                    net_minor=service,
                    policy={},
                )
            )
        db.flush()
        parcels = {
            store: Shipment(
                order_id=order.id,
                store_id=store,
                status="preparing",
                promised_on=placed.date(),
                coverage_revision=1,
                fee_vnd=0,
            )
            for store, _ in prices
            if shipped
        }
        db.add_all(parcels.values())
        db.flush()
        units = [
            OrderUnit(
                line_id=line.id,
                ordinal=number,
                source_store_id=store,
                pickup_store_id=None if shipped else store,
                shipment_id=parcels[store].id if shipped else None,
                gross_minor=price,
                discount_minor=discount,
                net_minor=price - discount,
            )
            for number, (store, price) in enumerate(prices, 1)
        ]
        db.add_all(units)
        db.flush()
        return order, units

    def service_code(self) -> str:
        code = self.db.scalar(select(Service.code).limit(1))
        assert code is not None
        return code

    def note(self, order: Order, operation: str, when: datetime) -> None:
        self.db.add(
            OrderHistory(
                order_id=order.id,
                operation=operation,
                actor_id=order.principal,
                recorded_at=when,
            )
        )

    def pay_back(
        self,
        order: Order,
        units: list[OrderUnit],
        when: datetime,
        *,
        fee: int = 0,
        status: str = "succeeded",
        cash: bool = False,
        visit: int = 0,
        extra: int = 0,
    ) -> Refund:
        booked = select(Booking.id).where(Booking.order_id == order.id)
        refund = Refund(
            order_id=order.id,
            settlement_key=f"cash:{order.id}" if cash else str(order.id),
            operation=uuid4().hex,
            booking_id=self.db.scalars(booked).one() if visit else None,
            amount_minor=sum(unit.net_minor for unit in units) + fee + visit + extra,
            includes_delivery_fee=fee > 0,
            status=status,
            # The worker moves this on; it must not date the refund.
            next_attempt_at=when + timedelta(days=9),
        )
        self.db.add(refund)
        self.db.flush()
        self.db.add_all(RefundUnit(refund_id=refund.id, unit_id=u.id) for u in units)
        if cash:
            self.note(order, f"cash:refund:{refund.id}", when)
        else:
            self.db.add(
                RefundAttempt(
                    key=uuid4().hex,
                    refund_id=refund.id,
                    generation=1,
                    first_sent_at=when,
                    status=status,
                )
            )
        self.db.flush()
        return refund

    def report(self, period: Period = "30d", demo: bool = True) -> CurrencyReport:
        [row] = revenue_report(self.db, today, period, demo).currencies
        return row


@pytest.fixture
def till(checkout_data: tuple[TestClient, str, list[int]]) -> Iterator[Till]:
    _, sku, stores = checkout_data
    with Session(database_engine()) as db:
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        yield Till(db, variant, stores)
        db.rollback()


def test_money_counts_on_the_shop_day_it_was_received(till: Till) -> None:
    store = till.stores[0]
    # Card: the day of the order. Half past midnight here is the day before in UTC.
    till.sell(at(3, "00:30"), [(store, 100)])
    till.sell(at(3, "23:59"), [(store, 10)])
    # Cash: the day it was handed over, not the day of the order.
    till.sell(at(40), [(store, 7)], collected=at(2, "09:00"))
    # An old row without the order time still counts, near its deadline.
    till.sell(at(5), [(store, 1)], dated=False)
    # Not kept, so never revenue.
    till.sell(at(3), [(store, 5000)], outcome="reversal")
    report = till.report()
    paid = {
        (today - point.first_day).days: point.captured_sales_minor
        for point in report.points
        if point.orders
    }
    assert paid == {3: 110, 2: 7, 5: 1}
    assert len(report.points) == 30
    assert report.points[-1].last_day == today
    assert (report.current.orders, report.current.average_order_minor) == (4, 118 // 4)
    assert report.previous.orders == 0 and report.previous.average_order_minor is None


def test_a_refund_counts_on_the_day_it_was_paid_back(till: Till) -> None:
    store = till.stores[0]
    card, card_units = till.sell(at(31), [(store, 100), (store, 60)])
    till.pay_back(card, card_units[:1], at(1))
    till.pay_back(card, card_units[1:], at(1), status="checking")
    cash, cash_units = till.sell(at(9), [(store, 30)], collected=at(8))
    till.pay_back(cash, cash_units, at(4), cash=True)
    report = till.report()
    paid_back = {
        (today - point.first_day).days: point.settled_sale_refunds_minor
        for point in report.points
        if point.settled_sale_refunds_minor
    }
    assert paid_back == {1: 100, 4: 30}
    assert report.current.net_minor == 30 - 130
    assert report.previous.net_minor == 160


def test_a_refund_paid_by_hand_counts_on_the_day_staff_closed_it(till: Till) -> None:
    order, units = till.sell(at(20), [(till.stores[0], 100)])
    # Stripe said yes on this day and took it back later.
    refund = till.pay_back(order, units, at(15))
    till.note(order, f"cash:by_hand:{refund.id}", at(2))
    till.db.flush()
    paid_back = {
        (today - point.first_day).days: point.settled_sale_refunds_minor
        for point in till.report().points
        if point.settled_sale_refunds_minor
    }
    assert paid_back == {2: 100}


@pytest.mark.parametrize(("period", "days"), [("30d", 30), ("12w", 84), ("6m", 182)])
def test_the_period_before_has_the_same_length_and_no_day_is_lost(
    till: Till, period: Period, days: int
) -> None:
    store = till.stores[0]
    for days_ago, amount in (
        (0, 1),
        (days - 1, 10),
        (days, 100),
        (2 * days - 1, 1000),
        (2 * days, 10000),
        (-1, 100000),
    ):
        till.sell(at(days_ago), [(store, amount)])
    report = till.report(period)
    assert report.current.captured_sales_minor == 11
    assert report.previous.captured_sales_minor == 1100
    assert report.points[0].captured_sales_minor == 10
    assert report.points[-1].captured_sales_minor == 1
    days_shown = [
        (point.last_day - point.first_day).days + 1 for point in report.points
    ]
    assert sum(days_shown) == days and len(set(days_shown)) == 1


def test_stores_and_kinds_each_add_up_to_the_period(till: Till) -> None:
    near, far = till.stores
    order, units = till.sell(at(2), [(near, 100), (far, 40)], fee=15, service=9)
    till.sell(at(1), [(far, 60)])
    till.pay_back(order, [units[1]], at(1), fee=15)
    report = till.report()
    assert [
        (row.store_id, row.captured_sales_minor, row.net_minor, row.orders)
        for row in report.stores
    ] == [(near, 109, 109, 1), (far, 100, 60, 2), (None, 15, 0, 1)]
    assert [
        (row.kind, row.captured_sales_minor, row.net_minor) for row in report.kinds
    ] == [("bike", 200, 160), ("service", 9, 9), ("delivery", 15, 0)]
    for rows in (report.stores, report.kinds, report.points):
        assert sum(row.net_minor for row in rows) == report.current.net_minor == 169
    assert report.current.orders == 2


def parts(report: CurrencyReport) -> tuple[list[object], list[object]]:
    return (
        [
            (row.store_id, row.kind, row.captured_sales_minor, row.net_minor)
            for row in report.stores
        ],
        [(row.kind, row.captured_sales_minor, row.net_minor) for row in report.kinds],
    )


def test_discounted_items_in_parcels_count_for_the_store_that_sends_them(
    till: Till,
) -> None:
    near, far = till.stores
    order, units = till.sell(
        at(2), [(near, 100), (far, 40)], discount=10, fee=15, shipped=True
    )
    assert parts(till.report()) == (
        [(near, None, 90, 90), (far, None, 30, 30), (None, "delivery", 15, 15)],
        [("bike", 120, 120), ("delivery", 15, 15)],
    )
    till.pay_back(order, units[1:], at(1))
    assert parts(till.report()) == (
        [(near, None, 90, 90), (far, None, 30, 0), (None, "delivery", 15, 15)],
        [("bike", 120, 90), ("delivery", 15, 15)],
    )


def test_a_refunded_visit_comes_off_the_service_of_its_store(till: Till) -> None:
    near, far = till.stores
    order, _ = till.sell(at(2), [(far, 100)], fee=15, service=50)
    # A customer who did not come gets a part back.
    till.pay_back(order, [], at(1), visit=35)
    assert parts(till.report()) == (
        [(near, None, 50, 15), (far, None, 100, 100), (None, "delivery", 15, 15)],
        [("bike", 100, 100), ("delivery", 15, 15), ("service", 50, 15)],
    )


def test_money_that_nothing_explains_is_not_called_a_delivery_fee(till: Till) -> None:
    store = till.stores[0]
    order, units = till.sell(at(2), [(store, 100)], fee=15, extra=7)
    till.pay_back(order, units, at(1), fee=15, extra=2)
    till.sell(at(1), [(store, 50)], extra=-3)
    report = till.report()
    assert parts(report) == (
        [
            (store, None, 150, 50),
            (None, "delivery", 15, 0),
            (None, "unexplained", 4, 2),
        ],
        [("bike", 150, 50), ("unexplained", 4, 2), ("delivery", 15, 0)],
    )
    for rows in (report.stores, report.kinds, report.points):
        assert sum(row.net_minor for row in rows) == report.current.net_minor


def test_only_money_of_the_period_is_cut_into_parts(till: Till) -> None:
    near, far = till.stores
    # Paid before the period, so only its refund belongs here, with its store and kind.
    old, old_units = till.sell(at(31), [(near, 100), (far, 40)], fee=15, service=9)
    till.pay_back(old, old_units[1:], at(1))
    # Refunded after the period, so only its sale does.
    new, new_units = till.sell(at(2), [(near, 70)])
    till.pay_back(new, new_units, at(-1))
    every = money(True, at(29, "00:00"), at(-1, "00:00"))
    assert set(
        till.db.execute(
            select(every.c.store, every.c.kind, every.c.sale, every.c.refund)
        ).all()
    ) == {(far, "bike", 0, 40), (near, "bike", 70, 0)}


def test_currencies_stay_apart(till: Till) -> None:
    till.sell(at(2), [(till.stores[0], 100)])
    till.sell(at(2), [(till.stores[0], 5)], currency="USD")
    rows = revenue_report(till.db, today, "30d", True).currencies
    assert [(row.currency, row.current.net_minor) for row in rows] == [
        ("VND", 100),
        ("USD", 5),
    ]


def test_demo_orders_are_marked_and_can_be_left_out(till: Till) -> None:
    store = till.stores[0]
    till.sell(at(2), [(store, 100)])
    assert not revenue_report(till.db, today, "30d", True).has_demo
    order, units = till.sell(
        at(2), [(store, 40)], email=f"x{uuid4().hex}@{demo_activity_domain.upper()}"
    )
    till.pay_back(order, units, at(1))
    assert revenue_report(till.db, today, "30d", True).has_demo
    assert till.report().current.captured_sales_minor == 140
    without = till.report(demo=False)
    assert without.current.captured_sales_minor == without.current.net_minor == 100
    assert revenue_report(till.db, today, "30d", False).has_demo


def test_all_days_add_up_to_the_all_time_total(till: Till) -> None:
    """Over whatever the database holds, and money on both sides of the change."""
    near, far = till.stores
    demo = f"y{uuid4().hex}@{demo_activity_domain}"
    order, units = till.sell(at(900), [(near, 100), (far, 40)], fee=15, service=9)
    till.pay_back(order, units[:1], at(2))
    till.sell(at(5), [(near, 7)], dated=False, currency="USD")
    till.sell(at(5), [(near, 70)], collected=at(1), email=demo)
    for demo_too in (True, False):
        every = money(demo_too, at(365 * 200), at(-1))
        days = till.db.execute(
            select(
                every.c.currency, func.sum(every.c.sale), func.sum(every.c.refund)
            ).group_by(every.c.currency)
        ).all()
        assert len(days) >= 2
        assert {currency: (sold, back) for currency, sold, back in days} == {
            row.currency: (row.captured_sales_minor, row.settled_sale_refunds_minor)
            for row in all_time_revenue(till.db, demo_too)
        }


def test_only_administrators_read_the_report(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    guest, _, stores = checkout_data
    with (
        TestClient(app, base_url=origin) as staff,
        TestClient(app, base_url=origin) as admin,
    ):
        staff_login(staff, stores[0])
        staff_login(admin, None)
        assert guest.get(f"{path}/report").status_code == 403
        assert staff.get(f"{path}/report").status_code == 403
        assert staff.get(path, params={"demo": False}).status_code == 403
        shown = admin.get(f"{path}/report", params={"period": "12w"})
        assert shown.status_code == 200
        assert shown.headers["cache-control"] == "no-store"
        assert shown.json()["step_days"] == 7
        assert admin.get(f"{path}/report?period=1y").status_code == 422


def split(admin: TestClient) -> Counter[tuple[str, str | int, str]]:
    """What the last 30 days hold for each store and kind, as administrators see it."""
    found: Counter[tuple[str, str | int, str]] = Counter()
    for row in admin.get(f"{path}/report").json()["currencies"]:
        if row["currency"] == "VND":
            for name in ("stores", "kinds"):
                for part in row[name]:
                    # Money of no store has a row for each kind.
                    key = part.get("store_id") or part["kind"]
                    for sum_ in ("captured_sales_minor", "settled_sale_refunds_minor"):
                        found[name, key, sum_] = part[sum_]
    return found


def change(
    before: Counter[tuple[str, str | int, str]], admin: TestClient
) -> dict[tuple[str, str | int, str], int]:
    after = split(admin)
    after.subtract(before)
    return {key: amount for key, amount in after.items() if amount}


def test_an_exchanged_item_counts_once(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    near, sender = stores
    delivery_zone(sku, sender)
    large = add_size(sku, "L", [sender, near])
    before = split(admin)
    body = pay_request(
        buyer, sku, 1, delivery_locality=sku, delivery_address="Test address"
    )
    placed = buyer.post("/api/orders", headers=cash_headers("swap"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    path = f"/api/orders/{order_id}"
    detail = buyer.get(path).json()
    fee, price = detail["fee_minor"], detail["units"][0]["net_minor"]
    assert fee > 0 and detail["total_minor"] == price + fee
    deliver(admin, order_id, detail["shipments"][0]["id"])
    paid = {
        ("stores", sender, "captured_sales_minor"): price,
        ("stores", "delivery", "captured_sales_minor"): fee,
        ("kinds", "bike", "captured_sales_minor"): price,
        ("kinds", "delivery", "captured_sales_minor"): fee,
    }
    assert change(before, admin) == paid

    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    done(act(admin, order_id, claim, "exchange"))
    assert len(buyer.get(path).json()["units"]) == 2
    assert change(before, admin) == paid

    # The item that was handed over carries the price, so its return counts too.
    [new] = buyer.get(path).json()["aftercare"]["return_units"]
    back = buyer.post(
        f"{path}/returns",
        headers=cash_headers("back"),
        json={
            "unit_ids": [new["unit_id"]],
            "reason": "Neither fits",
            "issue": "change_of_mind",
        },
    )
    claim = back.json()["claim_ids"][0]
    assert decide_return(admin, order_id, claim, "approve", "receive", "settle")
    with Session(database_engine()) as db, db.begin():
        db.scalars(
            select(Refund).where(Refund.order_id == order_id)
        ).one().status = "succeeded"
    assert change(before, admin) == {
        **paid,
        ("stores", sender, "settled_sale_refunds_minor"): price,
        ("kinds", "bike", "settled_sale_refunds_minor"): price,
    }
