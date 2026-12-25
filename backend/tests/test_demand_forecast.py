"""Expected sales per product group, from the weeks before and nothing else."""

from datetime import datetime, time, timedelta
from uuid import uuid4

import demo_helpers
import pytest
from demo_helpers import run
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_checkout import origin, staff_login

from tori.account_mail import demo_activity_domain
from tori.db import database_engine
from tori.demand_forecast import check_past, predict
from tori.main import app
from tori.models import (
    Checkout,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    Product,
    Quote,
    ReturnClaim,
    Store,
    User,
    Variant,
)
from tori.rates import database_time, local_time

empty_database = demo_helpers.empty_database


def test_steady_sales_continue_and_last_month_is_the_comparison() -> None:
    steady = predict([5] * 8)
    assert steady is not None
    assert (steady.expected, steady.last_month) == (20, 20)
    assert 0 <= steady.low < 20 < steady.high
    # Only the newest eight weeks count; last month is the newest four.
    grown = predict([90] * 5 + [2] * 4 + [4] * 4)
    assert grown is not None
    assert (grown.expected, grown.last_month) == (12, 16)


def test_the_range_widens_with_uneven_weeks_and_never_goes_below_zero() -> None:
    even, uneven = predict([5] * 8), predict([0, 10] * 4)
    assert even is not None and uneven is not None
    assert even.expected == uneven.expected
    assert uneven.high - uneven.low > even.high - even.low
    few = predict([0, 0, 0, 0, 0, 0, 0, 8])
    assert few is not None and few.low == 0


def test_thin_data_gives_no_number() -> None:
    assert predict([5] * 7) is None
    assert predict([1] * 7 + [0]) is None
    assert predict([50] * 10 + [0] * 8) is None
    assert predict([1] * 8) is not None


def test_the_check_uses_only_weeks_before_the_ones_it_predicts() -> None:
    # Eight weeks of 2, then four of 6: one period to check, forecast 8, sold 24.
    [period] = check_past([2] * 8 + [6] * 4)
    assert (period.expected, period.last_month, period.sold) == (8, 8, 24)
    assert not period.inside
    # What came later can't change an earlier forecast.
    first, *_ = check_past([2] * 8 + [6] * 4 + [100] * 3)
    assert first == period
    assert check_past([5] * 11) == []


def seller(db: Session, kind: str) -> Variant:
    product = Product(slug=uuid4().hex, category="city", kind=kind, lifecycle="active")
    db.add(product)
    db.flush()
    variant = Variant(
        product_id=product.id, sku=uuid4().hex, options={}, price_vnd=1000
    )
    db.add(variant)
    db.flush()
    return variant


def sell(
    db: Session,
    variant: Variant,
    days_ago: int,
    units: int = 1,
    *,
    email: str = "buyer@example.test",
    state: str = "kept",
    disposition: str = "active",
) -> None:
    now = database_time(db)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, role="customer")
        db.add(user)
        db.flush()
    checkout = Checkout(user_id=user.id, is_current=False)
    db.add(checkout)
    db.flush()
    quote = Quote(checkout_id=checkout.id, cart_revision=1, expires_at=now, snapshot={})
    db.add(quote)
    db.flush()
    day = now.astimezone(local_time).date() - timedelta(days=days_ago)
    placed = datetime.combine(day, time(12), local_time)
    order = Order(
        checkout_id=checkout.id,
        quote_id=quote.id,
        principal=user.id,
        request_key=uuid4().hex,
        request_digest="test",
        currency="VND",
        state=state,
        deadline=now,
        total_minor=1000 * units,
        snapshot={"reserved_at": placed.isoformat(), "contact": {"email": email}},
    )
    db.add(order)
    db.flush()
    db.add(
        Payment(
            order_id=order.id,
            currency="VND",
            expected_minor=1000 * units,
            state="cash_received",
            method="cash_pickup",
        )
    )
    line = OrderLine(
        order_id=order.id,
        variant_id=variant.id,
        sku=variant.sku,
        name="Lock",
        options={},
        quantity=units,
        unit_minor=1000,
    )
    db.add(line)
    db.flush()
    store = db.scalars(select(Store.id).limit(1)).one()
    db.add_all(
        OrderUnit(
            line_id=line.id,
            ordinal=ordinal,
            source_store_id=store,
            pickup_store_id=store,
            gross_minor=1000,
            discount_minor=0,
            net_minor=1000,
            disposition=disposition,
        )
        for ordinal in range(1, units + 1)
    )


def test_administrators_read_the_forecast_of_each_group(
    empty_database: None,
) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    path = "/api/admin/demand-forecast"
    with TestClient(app, base_url=origin) as admin:
        assert admin.get(path).status_code == 403
        staff_login(admin, None)
        empty = admin.get(path)
        assert empty.status_code == 200, empty.text
        assert empty.headers["cache-control"] == "no-store"
        assert (empty.json()["weeks"], empty.json()["groups"]) == (0, [])
        assert empty.json()["demo"] is False

        with Session(database_engine()) as db, db.begin():
            lock, pump = seller(db, "accessory"), seller(db, "tool")
            for week in range(12):
                sell(db, lock, 1 + 7 * week, 3)
            sell(db, pump, 84)
            # Today is not over, a cancelled order sold nothing, an unpaid one neither.
            sell(db, lock, 0, 50)
            sell(db, lock, 8, 50, disposition="restored")
            sell(db, lock, 8, 50, state="pending")
        report = admin.get(path).json()
        assert report["weeks"] == 12
        assert report["demo"] is False
        locks, tools = report["groups"]
        assert (locks["kind"], tools["kind"]) == ("accessory", "tool")
        assert (locks["estimate"]["expected"], locks["estimate"]["last_month"]) == (
            12,
            12,
        )
        assert locks["check"] == {
            "periods": 1,
            "sold": 12,
            "forecast_error": 0,
            "last_month_error": 0,
            "inside": 1,
        }
        # One pump in three months is no basis for a number.
        assert (tools["estimate"], tools["check"]["periods"]) == (None, 0)
        assert (tools["recent_units"], tools["last_month"]) == (0, 0)
        assert report["check"] == locks["check"]
        first = datetime.fromisoformat(report["first_day"]).date()
        last = datetime.fromisoformat(report["last_day"]).date()
        assert (last - first).days == 27

        with Session(database_engine()) as db, db.begin():
            demo = seller(db, "wear")
            sell(db, demo, 3, email=f"khach@{demo_activity_domain}")
        assert admin.get(path).json()["demo"] is True


def units_of(db: Session, variant: Variant) -> list[OrderUnit]:
    return list(
        db.scalars(
            select(OrderUnit)
            .join(OrderLine)
            .where(OrderLine.variant_id == variant.id)
            .order_by(OrderUnit.ordinal)
        )
    )


def test_a_sale_is_counted_once_whatever_happens_to_its_items(
    empty_database: None,
) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        with Session(database_engine()) as db, db.begin():
            swapped, split, back = (
                seller(db, "helmet"),
                seller(db, "tool"),
                seller(db, "wear"),
            )
            for variant in (swapped, split, back):
                sell(db, variant, 7, 2)
            now = database_time(db)

            def claim(unit: OrderUnit, status: str) -> None:
                order_id = db.get_one(OrderLine, unit.line_id).order_id
                db.add(
                    ReturnClaim(
                        unit_id=unit.id,
                        order_id=order_id,
                        status=status,
                        reason="Too small",
                        requested_at=now,
                        cutoff_at=now,
                    )
                )

            # One of two helmets is exchanged: the shop sold two, not three.
            old, new = units_of(db, swapped)
            order_id = db.get_one(OrderLine, old.line_id).order_id
            extra = OrderUnit(
                line_id=old.line_id,
                ordinal=3,
                source_store_id=old.source_store_id,
                pickup_store_id=old.pickup_store_id,
                gross_minor=1000,
                discount_minor=0,
                net_minor=1000,
            )
            db.add(extra)
            db.flush()
            old.disposition = "restored"
            claim(old, "exchanged")
            db.add(
                OrderHistory(
                    order_id=order_id,
                    operation=f"return:exchange:{uuid4()}",
                    actor_id=new.id,
                    recorded_at=now,
                    details={"unit": str(extra.id)},
                )
            )
            # One of two parcels is cancelled before it leaves: one tool sold.
            units_of(db, split)[0].disposition = "restored"
            # A jersey that came back was still wanted.
            gone = units_of(db, back)[0]
            gone.disposition = "restored"
            claim(gone, "completed")
        groups = admin.get("/api/admin/demand-forecast").json()["groups"]
        assert {group["kind"]: group["last_month"] for group in groups} == {
            "helmet": 2,
            "tool": 1,
            "wear": 2,
        }


def test_a_new_group_in_an_old_shop_gets_no_number_yet(empty_database: None) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        with Session(database_engine()) as db, db.begin():
            lock, helmet = seller(db, "accessory"), seller(db, "helmet")
            for week in range(12):
                sell(db, lock, 7 + 7 * week, 3)
            # Twenty a week since two weeks: empty weeks before are not weak sales.
            sell(db, helmet, 7, 20)
            sell(db, helmet, 14, 20)
        locks, helmets = admin.get("/api/admin/demand-forecast").json()["groups"]
        assert (locks["weeks"], locks["estimate"]["expected"]) == (12, 12)
        assert (helmets["weeks"], helmets["estimate"]) == (2, None)


def test_store_staff_do_not_see_the_forecast(empty_database: None) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    with TestClient(app, base_url=origin) as staff:
        with Session(database_engine()) as db:
            store = db.scalars(select(Store.id).limit(1)).one()
        staff_login(staff, store)
        assert staff.get("/api/admin/demand-forecast").status_code == 403


@pytest.mark.parametrize("weeks", [[], [0] * 30])
def test_no_sales_is_never_a_forecast_of_zero(weeks: list[int]) -> None:
    assert predict(weeks) is None
    assert check_past(weeks) == []
