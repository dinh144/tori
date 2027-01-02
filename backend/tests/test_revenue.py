from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import Select, create_engine, func, select
from sqlalchemy.orm import Session
from test_cash import cash_headers, delivery_zone
from test_checkout import origin, pay_request, staff_login
from test_rewards import capture, decide_return, deliver
from test_size_exchange import act, add_size, asked, done, passed

from tori.account_mail import demo_activity_domain
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    BankTransfer,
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
from tori.reconciliation import reconciliation_report
from tori.refunds import ProviderRefund, apply_remote
from tori.revenue import CurrencyReport, ReportPeriod, money, revenue_report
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
            created_at=when,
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

    def report(self, period: ReportPeriod = "30d", demo: bool = True) -> CurrencyReport:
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
    bank, _ = till.sell(at(3, "23:59"), [(store, 13)])
    till.db.get_one(Payment, bank.id).method = "bank_transfer"
    capture = till.db.get_one(CaptureDecision, str(bank.id))
    capture.source, capture.settlement_key = "bank", "bank:api:midnight"
    till.db.add(
        BankTransfer(
            id="api:midnight",
            reference="",
            amount_minor=13,
            transferred_at=at(2, "00:01"),
            order_id=bank.id,
            outcome="paid",
        )
    )
    report = till.report()
    paid = {
        (today - point.first_day).days: point.captured_sales_minor
        for point in report.points
        if point.orders
    }
    assert paid == {3: 110, 2: 20, 5: 1}
    for day, bank_minor in [(3, 0), (2, 13)]:
        [balance] = reconciliation_report(
            till.db, today - timedelta(days=day), "30d", True, store
        ).currencies
        assert balance.bank_minor == bank_minor
    assert len(report.points) == 30
    assert report.points[-1].last_day == today
    assert (report.current.orders, report.current.average_order_minor) == (5, 131 // 5)
    assert report.previous.orders == 0 and report.previous.average_order_minor is None


def test_a_refund_counts_on_the_day_it_was_paid_back(
    till: Till, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = till.stores[0]
    card, card_units = till.sell(at(31), [(store, 100), (store, 60)])
    refund = till.pay_back(card, card_units[:1], at(31), status="checking")
    attempt = till.db.scalars(
        select(RefundAttempt).where(RefundAttempt.refund_id == refund.id)
    ).one()
    remote = ProviderRefund("test-refund", attempt.key, 100, "succeeded")
    with pytest.raises(ValueError, match="identity or amount mismatch"):
        apply_remote(
            attempt,
            refund,
            ProviderRefund(remote.id, attempt.key, 101, "succeeded"),
            newest=True,
        )
    monkeypatch.setattr("tori.refunds.database_time", lambda _: at(1))
    apply_remote(attempt, refund, remote, newest=True)
    monkeypatch.setattr("tori.refunds.database_time", lambda _: at(0))
    apply_remote(attempt, refund, remote, newest=True)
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
    [balance] = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert balance.refunded_minor == 130


@pytest.mark.parametrize(("pending_first", "day"), [(False, 2), (True, 1)])
def test_a_refund_first_seen_paid_counts_on_the_day_stripe_made_it(
    till: Till, monkeypatch: pytest.MonkeyPatch, pending_first: bool, day: int
) -> None:
    order, units = till.sell(at(20), [(till.stores[0], 100)])
    refund = till.pay_back(order, units, at(3), status="checking")
    attempt = till.db.scalars(
        select(RefundAttempt).where(RefundAttempt.refund_id == refund.id)
    ).one()
    monkeypatch.setattr("tori.refunds.database_time", lambda _: at(1, "00:01"))
    remote = ProviderRefund(
        uuid4().hex, attempt.key, 100, "pending", created=at(2, "23:59")
    )
    if pending_first:
        apply_remote(attempt, refund, remote, newest=True)
    apply_remote(attempt, refund, replace(remote, status="succeeded"), newest=True)
    paid_back = {
        (today - point.first_day).days: point.settled_sale_refunds_minor
        for point in till.report().points
        if point.settled_sale_refunds_minor
    }
    assert paid_back == {day: 100}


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


def test_weekly_sellers_count_only_paid_units_in_the_week(till: Till) -> None:
    store = till.stores[0]
    till.sell(at(6), [(store, 10), (store, 20)])
    till.sell(at(7), [(store, 10)])
    till.sell(at(0), [(store, 10)], outcome="reversal")
    # A deposit of the week before, its rest paid in this one.
    deposit, _ = till.sell(at(7), [(store, 10)])
    till.db.add(
        CaptureDecision(
            settlement_key=f"cash:{deposit.id}",
            source="cash",
            order_id=deposit.id,
            outcome="sale",
            amount_minor=90,
        )
    )
    till.note(deposit, "collect", at(1))
    till.db.flush()
    [seller] = revenue_report(till.db, today, "7d", True).best_sellers
    assert (seller.sku, seller.units) == (till.variant.sku, 2)


@pytest.mark.parametrize(
    ("period", "days"), [("7d", 7), ("30d", 30), ("12w", 84), ("6m", 182)]
)
def test_the_period_before_has_the_same_length_and_no_day_is_lost(
    till: Till, period: ReportPeriod, days: int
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
        assert staff.get(f"{path}/report?period=7d").status_code == 403
        assert staff.get(path, params={"demo": False}).status_code == 403
        shown = admin.get(f"{path}/report", params={"period": "12w"})
        assert shown.status_code == 200
        assert shown.headers["cache-control"] == "no-store"
        assert shown.json()["step_days"] == 7
        assert admin.get(f"{path}/report?period=1y").status_code == 422


def test_reconciliation_requires_an_administrator(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    guest, _, stores = checkout_data
    url = "/api/admin/reconciliation"
    with (
        TestClient(app, base_url=origin) as staff,
        TestClient(app, base_url=origin) as admin,
    ):
        assert guest.get(url).status_code == 403
        assert (
            guest.post(
                "/api/auth/login",
                headers=test_checkout.headers,
                json=test_checkout.member_login(),
            ).status_code
            == 200
        )
        staff_login(staff, stores[0])
        staff_login(admin, None)
        assert guest.get(url).status_code == 403
        assert staff.get(url).status_code == 403
        shown = admin.get(url)
        assert shown.status_code == 200
        assert shown.headers["cache-control"] == "no-store"
        assert admin.post(url).status_code == 405
        assert admin.get(url, params={"store_id": 0}).status_code == 422
        unknown = admin.get(url, params={"store_id": 2_147_483_647})
        assert unknown.status_code == 404
        assert unknown.json()["detail"]["code"] == "unknown_store"
        assert staff.get(url, params={"store_id": 2_147_483_647}).status_code == 403


def test_reconciliation_scopes_capture_and_refund_queries() -> None:
    db = MagicMock(spec=Session)
    order_id = uuid4()

    def selected_orders(query: Select[Any]) -> list[UUID]:
        return [order_id] if query.column_descriptions[0]["entity"] is Order else []

    db.scalars.side_effect = selected_orders
    db.scalar.return_value = False
    reconciliation_report(db, today, "30d", False, 42)
    db.scalars.assert_called_once()
    selection: Select[Any] = db.scalars.call_args.args[0]
    dialect = create_engine("postgresql+psycopg://").dialect
    candidates = selection.compile(dialect=dialect)
    assert 42 in candidates.params.values()
    assert "jsonb_to_record" not in str(candidates)
    statements: list[Select[Any]] = [call.args[0] for call in db.execute.call_args_list]
    compiled = [statement.compile(dialect=dialect) for statement in statements]
    ledger_queries = [query for query in compiled if "all_sales AS" in str(query)]
    assert ledger_queries
    for statement in ledger_queries:
        assert statement.params["reconciliation_orders"] == [order_id]
        assert "capture_decisions.order_id = ANY" in str(statement)
    assert any(
        "WHERE refund_units.refund_id IN" in str(query) for query in ledger_queries
    )


def test_reconciliation_sums_each_currency_and_filters_by_shop_day_store_and_demo(
    till: Till,
) -> None:
    first, second = till.stores
    card, units = till.sell(at(29, "00:00"), [(first, 1_000)], fee=50)
    till.pay_back(card, units, at(2))
    cash, _ = till.sell(at(33), [(first, 700)], collected=at(1))
    handover = till.db.scalars(
        select(OrderHistory).where(OrderHistory.order_id == cash.id)
    ).one()
    handover.details = {"amount_minor": 700}
    bank, _ = till.sell(at(2), [(first, 200)])
    bank_payment = till.db.get(Payment, bank.id)
    bank_capture = till.db.get(CaptureDecision, str(bank.id))
    assert bank_payment is not None and bank_capture is not None
    bank_payment.method = "bank_transfer"
    bank_capture.source, bank_capture.settlement_key = "bank", "bank:api:paid"
    till.db.add(
        BankTransfer(
            id="api:paid",
            order_id=bank.id,
            reference="",
            amount_minor=200,
            transferred_at=at(2),
            outcome="paid",
        )
    )
    till.sell(at(1), [(first, 400)], currency="USD")
    till.sell(at(1), [(second, 123)])
    till.sell(at(30, "23:59"), [(first, 123)])
    till.sell(at(-1, "00:00"), [(first, 123)])
    till.sell(at(2), [(first, 300)], email=f"sales@{demo_activity_domain}")

    report = reconciliation_report(till.db, today, "30d", False, first)
    assert report.has_demo
    vnd, usd = report.currencies
    assert (
        vnd.currency,
        vnd.card_minor,
        vnd.cash_minor,
        vnd.bank_minor,
        vnd.refunded_minor,
        vnd.net_minor,
    ) == ("VND", 1050, 700, 200, 1000, 950)
    assert (usd.currency, usd.card_minor, usd.net_minor) == ("USD", 400, 400)
    assert not vnd.differences and not usd.differences
    included = reconciliation_report(till.db, today, "30d", True, first)
    assert included.currencies[0].card_minor == 1350


def test_reconciliation_lists_card_cash_and_payment_differences(till: Till) -> None:
    store = till.stores[0]
    card, _ = till.sell(at(3), [(store, 1_000)])
    capture = till.db.get_one(CaptureDecision, str(card.id))
    capture.amount_minor = 975
    payment = till.db.get_one(Payment, card.id)
    payment.expected_minor, payment.review_reason, payment.currency = (
        990,
        "settlement_mismatch",
        "USD",
    )
    absent, _ = till.sell(at(3), [(store, 400)])
    till.db.delete(till.db.get_one(Payment, absent.id))
    missing, _ = till.sell(at(3), [(store, 300)])
    till.db.delete(till.db.get_one(CaptureDecision, str(missing.id)))
    cash, _ = till.sell(at(3), [(store, 800)], collected=at(2))
    till.db.get_one(CaptureDecision, f"cash:{cash.id}").amount_minor = 750
    handover = till.db.scalars(
        select(OrderHistory).where(OrderHistory.order_id == cash.id)
    ).one()
    handover.details = {"amount_minor": 700}
    legacy, _ = till.sell(at(3), [(store, 600)], collected=at(2))
    reversed_order, _ = till.sell(at(3), [(store, 500)], outcome="reversal")
    reversed_order.state = "closed"
    till.db.get_one(Payment, reversed_order.id).state = "reversal_due"

    vnd, usd = reconciliation_report(till.db, today, "30d", False, store).currencies
    assert (vnd.card_minor, vnd.cash_minor, usd.card_minor) == (900, 1300, 975)
    assert {
        (row.order_id, row.reason, row.amount_minor) for row in vnd.differences
    } == {
        (card.id, "order_stripe", None),
        (card.id, "payment_currency", None),
        (absent.id, "payment_missing", 400),
        (missing.id, "order_stripe", -300),
        (cash.id, "cash_amount", -50),
        (cash.id, "order_cash", -50),
        (legacy.id, "cash_record_missing", 600),
        (reversed_order.id, "card_reversal", 500),
        (reversed_order.id, "refund_missing", -500),
    }
    assert {
        (
            row.reason,
            row.actual.currency,
            row.actual.amount_minor,
            row.expected.currency,
            row.expected.amount_minor,
        )
        for row in vnd.differences
        if row.actual is not None and row.expected is not None
    } == {
        ("payment_currency", "USD", 990, "VND", 1_000),
        ("order_stripe", "USD", 975, "VND", 1_000),
    }
    assert [
        (row.order_id, row.reason, row.amount_minor) for row in usd.differences
    ] == [(card.id, "card_review", 990)]


def test_reconciliation_lists_bank_differences_without_exposing_transfer_text(
    till: Till,
) -> None:
    store = till.stores[0]
    expected = set()
    for outcome in ("paid", "wrong_amount", "late", "second", "not_kept"):
        order, _ = till.sell(at(3), [(store, 100)])
        payment = till.db.get_one(Payment, order.id)
        payment.method = "bank_transfer"
        payment.state = "captured" if outcome == "paid" else "reversal_due"
        capture = till.db.get_one(CaptureDecision, str(order.id))
        transfer_id = f"api:{outcome}"
        capture.source, capture.settlement_key = "bank", f"bank:{transfer_id}"
        capture.outcome = "sale" if outcome in ("paid", "not_kept") else "reversal"
        if outcome == "late":
            till.db.delete(capture)
            expected.add((order.id, "bank_capture_missing", 100))
        elif capture.outcome == "reversal":
            expected.add((order.id, "refund_missing", -100))
        amount = 90 if outcome == "wrong_amount" else 100
        if outcome != "paid":
            expected.add((order.id, f"bank_{outcome}", amount))
        if outcome == "wrong_amount":
            expected.add((order.id, "bank_amount", -10))
        if outcome == "not_kept":
            expected.update(
                {(order.id, "bank_status", 100), (order.id, "order_bank", 100)}
            )
        till.db.add(
            BankTransfer(
                id=transfer_id,
                order_id=order.id,
                reference="private-bank-reference",
                amount_minor=amount,
                transferred_at=at(1),
                outcome=outcome,
            )
        )
    missing, _ = till.sell(at(2), [(store, 100)])
    till.db.get_one(Payment, missing.id).method = "bank_transfer"
    capture = till.db.get_one(CaptureDecision, str(missing.id))
    capture.source, capture.settlement_key = "bank", "bank:api:absent"
    expected.add((missing.id, "bank_record_missing", -100))
    till.db.add(
        BankTransfer(
            id="api:unmatched",
            reference="private-bank-reference",
            content="private-payer-message",
            amount_minor=70,
            transferred_at=at(1),
            outcome="unmatched",
        )
    )

    [scoped] = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert scoped.bank_minor == 490
    assert {
        (row.order_id, row.reason, row.amount_minor) for row in scoped.differences
    } == expected
    report = reconciliation_report(till.db, today, "30d", True, None)
    [all_stores] = report.currencies
    assert all_stores.bank_minor == 560
    assert {
        (row.order_id, row.reason, row.amount_minor) for row in all_stores.differences
    } == expected | {(None, "bank_unmatched", 70)}
    assert "private-" not in report.model_dump_json()


def test_reconciliation_lists_refund_differences_and_keeps_older_related_captures(
    till: Till,
) -> None:
    store = till.stores[0]
    old, units = till.sell(at(35), [(store, 100)])
    till.pay_back(old, units, at(2), fee=0, extra=10)
    older, units = till.sell(at(35), [(store, 250)])
    till.pay_back(older, units, at(0), status="needs_review")
    till.pay_back(older, units, at(31), status="needs_review")
    manual_pending, units = till.sell(at(36), [(store, 120)])
    pending_bank = till.pay_back(manual_pending, units, at(0), status="needs_review")
    pending_bank.next_attempt_at = at(0)
    till.db.delete(
        till.db.scalars(
            select(RefundAttempt).where(RefundAttempt.refund_id == pending_bank.id)
        ).one()
    )
    other, units = till.sell(at(35), [(till.stores[1], 300)])
    till.pay_back(other, units, at(0), status="needs_review")
    order, units = till.sell(at(3), [(store, 500)])
    missing_evidence = till.pay_back(order, units, at(12))
    attempt = till.db.scalars(
        select(RefundAttempt).where(RefundAttempt.refund_id == missing_evidence.id)
    ).one()
    till.db.delete(attempt)
    pending = till.pay_back(order, [], at(2), extra=30, status="needs_review")
    assert pending.status == "needs_review"
    manual, units = till.sell(at(3), [(store, 600)], collected=at(2))
    handover = till.db.scalars(
        select(OrderHistory).where(OrderHistory.order_id == manual.id)
    ).one()
    handover.details = {"amount_minor": 600}
    paid = till.pay_back(manual, units, at(1), cash=True)
    note = till.db.scalars(
        select(OrderHistory).where(OrderHistory.operation == f"cash:refund:{paid.id}")
    ).one()
    note.details = {"amount_minor": 590}
    wrong, units = till.sell(at(4), [(store, 200)])
    wrong_refund = till.pay_back(wrong, units, at(2))
    wrong_refund.settlement_key = str(order.id)

    [vnd] = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert (vnd.card_minor, vnd.cash_minor, vnd.refunded_minor, vnd.net_minor) == (
        700,
        600,
        1400,
        -100,
    )
    assert {
        (row.order_id, row.reason, row.amount_minor) for row in vnd.differences
    } == {
        (old.id, "refund_allocation", 10),
        (old.id, "refund_over_capture", 10),
        (older.id, "refund_outstanding", -250),
        (manual_pending.id, "refund_outstanding", -120),
        (order.id, "refund_evidence_missing", 500),
        (order.id, "refund_outstanding", -30),
        (order.id, "refund_over_capture", 200),
        (manual.id, "refund_amount", -10),
        (wrong.id, "refund_wrong_order", 200),
    }


def test_reconciliation_never_subtracts_refund_allocations_across_currencies(
    till: Till,
) -> None:
    store = till.stores[0]
    order, units = till.sell(at(35), [(store, 1_000)])
    till.db.get_one(Payment, order.id).currency = "USD"
    till.db.get_one(CaptureDecision, str(order.id)).amount_minor = 975
    till.pay_back(order, units, at(0))

    vnd, usd = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert (usd.refunded_minor, usd.net_minor) == (1_000, -1_000)
    assert [(row.reason, row.amount_minor) for row in usd.differences] == [
        ("refund_over_capture", 25)
    ]
    [allocation] = vnd.differences
    assert (allocation.reason, allocation.amount_minor) == ("refund_allocation", None)
    assert allocation.actual is not None and allocation.expected is not None
    assert (allocation.actual.currency, allocation.actual.amount_minor) == (
        "USD",
        1_000,
    )
    assert (allocation.expected.currency, allocation.expected.amount_minor) == (
        "VND",
        1_000,
    )


def test_reconciliation_never_applies_a_refund_to_a_capture_in_another_currency(
    till: Till,
) -> None:
    store = till.stores[0]
    captured, _ = till.sell(at(35), [(store, 975)], currency="USD")
    order, units = till.sell(at(35), [(store, 1_000)])
    repayment = till.pay_back(order, units, at(0))
    repayment.settlement_key = str(captured.id)

    vnd, usd = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert (vnd.refunded_minor, vnd.net_minor, usd.refunded_minor) == (1_000, -1_000, 0)
    [difference] = usd.differences
    assert (difference.reason, difference.amount_minor) == (
        "refund_capture_currency",
        None,
    )
    assert difference.actual is not None and difference.expected is not None
    assert (difference.actual.currency, difference.actual.amount_minor) == (
        "VND",
        1_000,
    )
    assert (difference.expected.currency, difference.expected.amount_minor) == (
        "USD",
        975,
    )
    assert [(row.reason, row.amount_minor) for row in vnd.differences] == [
        ("refund_wrong_order", 1_000)
    ]


@pytest.mark.parametrize("currency", ["USD", "VND"])
@pytest.mark.parametrize("demo", [True, False])
def test_store_reconciliation_hides_the_linked_payment_of_another_store(
    till: Till, currency: str, demo: bool
) -> None:
    store, other_store = till.stores[:2]
    captured, _ = till.sell(
        at(35),
        [(other_store, 975)],
        currency=currency,
        email=f"x@{demo_activity_domain}",
    )
    order, units = till.sell(at(35), [(store, 1_000)])
    repayment = till.pay_back(order, units, at(0))
    repayment.settlement_key = str(captured.id)

    [vnd] = reconciliation_report(till.db, today, "30d", demo, store).currencies
    assert (vnd.currency, vnd.refunded_minor, vnd.net_minor) == ("VND", 1_000, -1_000)
    [difference] = vnd.differences
    assert (difference.order_id, difference.reason) == (order.id, "refund_other_store")
    assert difference.amount_minor is None
    assert difference.actual is None and difference.expected is None


def test_reconciliation_does_not_show_a_refund_before_it_existed(till: Till) -> None:
    store = till.stores[0]
    order, units = till.sell(at(35), [(store, 500), (store, 200)])
    unsent = till.pay_back(order, units[:1], at(29, "00:00"), status="blocked")
    till.db.delete(
        till.db.scalars(
            select(RefundAttempt).where(RefundAttempt.refund_id == unsent.id)
        ).one()
    )
    unsent.next_attempt_at = at(-1)
    older = till.pay_back(order, units[1:], at(31), status="needs_review")
    till.db.add(
        RefundAttempt(
            key=uuid4().hex,
            refund_id=older.id,
            generation=2,
            first_sent_at=at(0),
            status="needs_review",
        )
    )

    [earlier] = reconciliation_report(
        till.db, today - timedelta(days=30), "30d", True, store
    ).currencies
    [current] = reconciliation_report(till.db, today, "30d", True, store).currencies
    assert [(row.reason, row.amount_minor) for row in earlier.differences] == [
        ("refund_outstanding", -200)
    ]
    assert sorted(
        (row.reason, row.amount_minor or 0) for row in current.differences
    ) == [
        ("refund_outstanding", -500),
        ("refund_outstanding", -200),
    ]


def test_reconciliation_dates_an_unmatched_receipt_and_its_return_separately(
    till: Till,
) -> None:
    order, _ = till.sell(at(31), [(till.stores[0], 1_000)])
    for transfer_id, received in (("api:older", at(31)), ("api:current", at(2))):
        till.db.add(
            BankTransfer(
                id=transfer_id,
                reference="private-bank-reference",
                amount_minor=500_000,
                transferred_at=received,
                outcome="returned",
            )
        )
        till.db.add(
            AdminAuditEvent(
                actor_id=order.principal,
                action="bank_transfer.close",
                subject_id=transfer_id,
                occurred_at=at(0),
                changes={"state": ["unmatched", "returned_to_payer"]},
            )
        )
    [current] = reconciliation_report(till.db, today, "30d", True, None).currencies
    assert (current.bank_minor, current.refunded_minor, current.net_minor) == (
        500_000,
        1_000_000,
        -500_000,
    )
    [earlier] = reconciliation_report(
        till.db, today - timedelta(days=30), "30d", True, None
    ).currencies
    assert (earlier.bank_minor, earlier.refunded_minor, earlier.net_minor) == (
        500_000,
        0,
        501_000,
    )
    assert [(row.reason, row.amount_minor) for row in earlier.differences] == [
        ("bank_unmatched", 500_000)
    ]
    assert "private-bank-reference" not in current.model_dump_json()
    assert not reconciliation_report(
        till.db, today, "30d", True, till.stores[0]
    ).currencies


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
