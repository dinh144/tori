from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_admin_products import edit
from test_checkout import audit_mark, headers, origin, set_price, staff_login

from tori.account_mail import demo_activity_domain
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Checkout,
    DeskStockMovement,
    DiscountCode,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    PriceDecision,
    PriceLimits,
    Product,
    ProductTranslation,
    Quote,
    User,
    Variant,
)
from tori.price_suggestions import asked_percent, stock_age, units_range
from tori.rates import database_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
page_path = "/api/admin/price-suggestions"
limits_path = "/api/admin/price-limits"
now = datetime.fromisoformat("2026-12-25T00:00:00+00:00")


def ago(days: int) -> datetime:
    return now - timedelta(days=days)


def test_stock_age_counts_the_oldest_unit_still_here() -> None:
    receipts = [(ago(10), 2), (ago(100), 5), (ago(300), 5)]
    assert stock_age(2, receipts, None, now) == (10, True)
    assert stock_age(3, receipts, None, now) == (100, True)
    assert stock_age(12, receipts, None, now) == (300, True)
    # The rest came before the oldest record, nobody knows when.
    assert stock_age(13, receipts, None, now) == (300, False)
    assert stock_age(13, receipts, ago(400), now) == (400, False)
    assert stock_age(1, [], ago(70), now) == (70, False)
    assert stock_age(1, [], None, now) is None


def test_the_asked_percent_grows_with_cover_and_age() -> None:
    assert asked_percent(stock=2, sold=1, age=100) is None  # 180 days of stock
    assert asked_percent(stock=3, sold=1, age=59) is None
    assert asked_percent(stock=4, sold=1, age=60) == 10
    assert asked_percent(stock=5, sold=1, age=90) == 15
    assert asked_percent(stock=1, sold=0, age=60) == 15
    assert asked_percent(stock=1, sold=0, age=180) == 20
    assert asked_percent(stock=1, sold=0, age=365) == 25


def test_expected_units_are_a_range_that_stock_limits() -> None:
    assert units_range(sold=0, days=90, stock=20, percent=0) == (0, 3)
    assert units_range(sold=0, days=90, stock=20, percent=20) == (0, 5)
    assert units_range(sold=0, days=90, stock=2, percent=20) == (0, 2)
    # Seen for a shorter time, so the next 90 days are less certain.
    assert units_range(sold=0, days=60, stock=20, percent=0) == (0, 5)
    low, high = units_range(sold=9, days=90, stock=100, percent=10)
    # A discount that changes nothing is always inside the range.
    assert low < 9 < high


@pytest.fixture
def shop(
    checkout_data: tuple[TestClient, str, list[int]],
) -> Iterator[tuple[TestClient, TestClient, str, list[int]]]:
    """A visitor, an administrator, and one bike in M and L; no limits are set."""
    visitor, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(PriceLimits))
        first = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        large = Variant(
            product_id=first.product_id,
            bike_id=first.bike_id,
            sku=f"{sku}-L",
            size="L",
            finish="black",
            options={"size": "L", "finish": "black"},
            price_vnd=6_500_125,
        )
        db.add(large)
        db.add_all(
            ProductTranslation(
                product_id=first.product_id, locale=locale, name="Bike", description=""
            )
            for locale in ("vi", "en")
        )
        db.flush()
        db.add(Inventory(store_id=stores[0], variant_id=large.id, on_hand=1))
    with TestClient(app, base_url=origin, client=(f"admin-{sku}", 5000)) as admin:
        staff_login(admin, None)
        yield visitor, admin, sku, stores
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(PriceLimits))
        db.execute(
            update(Product).where(Product.slug == sku).values(lifecycle="archived")
        )


def receive(sku: str, store: int, units: int, days: int, *, demo: bool = False) -> None:
    """All of this shelf's stock came in one delivery so many days ago."""
    with Session(database_engine()) as db, db.begin():
        name = demo_activity_domain if demo else "example.test"
        person = User(email=f"{uuid4().hex}@{name}", password_hash="x")
        db.add(person)
        db.flush()
        row = db.scalars(
            select(Inventory)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.store_id == store)
        ).one()
        row.on_hand = units
        row.revision += 1
        db.add(
            DeskStockMovement(
                store_id=store,
                variant_id=row.variant_id,
                lot=row.lot,
                revision=row.revision,
                actor_id=person.id,
                action="receive",
                delta=units,
                reason="Test",
                recorded_at=database_time(db) - timedelta(days=days),
            )
        )


def empty(sku: str, store: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.store_id == store,
                Inventory.variant_id
                == select(Variant.id).where(Variant.sku == sku).scalar_subquery(),
            )
            .values(on_hand=0)
        )


def sell(
    sku: str,
    store: int,
    units: int,
    days: int,
    *,
    email: str = "buyer@example.test",
    state: str = "kept",
    disposition: str = "active",
) -> None:
    with Session(database_engine()) as db, db.begin():
        user = User(email=f"{uuid4().hex}@example.test", password_hash="x")
        db.add(user)
        db.flush()
        checkout = Checkout(user_id=user.id, is_current=False)
        db.add(checkout)
        db.flush()
        at = database_time(db)
        quote = Quote(
            checkout_id=checkout.id, cart_revision=1, expires_at=at, snapshot={}
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=user.id,
            request_key=uuid4().hex,
            request_digest="test",
            currency="VND",
            total_minor=0,
            state=state,
            deadline=at,
            snapshot={
                "reserved_at": (at - timedelta(days=days)).isoformat(),
                "contact": {"email": email},
            },
        )
        db.add(order)
        db.flush()
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        line = OrderLine(
            order_id=order.id,
            variant_id=variant.id,
            sku=sku,
            name=sku,
            options={},
            quantity=units,
            unit_minor=1,
        )
        db.add(line)
        db.flush()
        db.add_all(
            OrderUnit(
                line_id=line.id,
                ordinal=number + 1,
                source_store_id=store,
                pickup_store_id=store,
                gross_minor=1,
                discount_minor=0,
                net_minor=1,
                disposition=disposition,
            )
            for number in range(units)
        )


def set_limits(admin: TestClient, **changes: Any) -> dict[str, Any]:
    current = admin.get(page_path).json()["limits"]
    terms = {
        "max_percent": 30,
        "lowest_vnd": 50_000,
        "left_out": [],
        "revision": current["revision"] if current else 0,
        **changes,
    }
    saved = admin.put(limits_path, headers=headers, json=terms)
    assert saved.status_code == 200, saved.text
    return dict(saved.json())


def found(page: dict[str, Any], slug: str) -> dict[str, Any] | None:
    return next((row for row in page["suggestions"] if row["slug"] == slug), None)


def suggested(admin: TestClient, slug: str) -> dict[str, Any]:
    row = found(admin.get(page_path).json(), slug)
    assert row is not None
    return row


def decide(admin: TestClient, row: dict[str, Any], action: str) -> Any:
    return admin.post(
        f"{page_path}/{row['slug']}",
        headers=headers,
        json={"action": action, "fingerprint": row["fingerprint"]},
    )


def prices(sku: str) -> dict[str, tuple[int | None, int]]:
    with Session(database_engine()) as db:
        return {
            row.sku: (row.price_vnd, row.revision)
            for row in db.scalars(select(Variant).where(Variant.sku.startswith(sku)))
        }


Shop = tuple[TestClient, TestClient, str, list[int]]


def slow_bike(sku: str, stores: list[int]) -> None:
    """Size M: four here for 200 days and none sold. Size L: sells well."""
    empty(sku, stores[1])
    receive(sku, stores[0], 4, 200)
    receive(f"{sku}-L", stores[0], 2, 200)
    sell(f"{sku}-L", stores[0], 6, 20)


def test_nothing_is_suggested_before_limits_are_set(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    page = admin.get(page_path)
    assert page.headers["cache-control"] == "no-store"
    assert page.json()["limits"] is None
    assert page.json()["suggestions"] == []
    assert found(set_limits(admin), sku) is not None


def test_only_the_slow_size_gets_a_lower_price_with_reason_and_range(
    shop: Shop,
) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    before = prices(sku)
    row = found(set_limits(admin), sku)
    assert row is not None
    assert (row["stock"], row["sold"], row["percent"]) == (4, 0, 20)
    assert (row["age_days"], row["age_exact"], row["demo"]) == (200, True, False)
    slow, fast = row["lines"]
    if slow["sku"] != sku:
        slow, fast = fast, slow
    # 20% off 6,500,125 is 5,200,100; the shop rounds up to a whole thousand.
    assert (slow["price_vnd"], slow["new_vnd"]) == (6_500_125, 5_201_000)
    assert (slow["options"]["size"], slow["stock"], slow["sold"]) == ("M", 4, 0)
    assert (fast["new_vnd"], fast["stock"], fast["sold"]) == (None, 2, 6)
    assert row["kept"] == {"units": [0, 3], "revenue_vnd": [0, 3 * 6_500_125]}
    assert row["lowered"] == {"units": [0, 4], "revenue_vnd": [0, 4 * 5_201_000]}
    assert (slow["age_days"], fast["age_days"]) == (200, 200)
    # The six sales of the other size say nothing about this one.
    assert row["thin"] == ["few_sales"]
    # Looking and setting limits change no price.
    assert prices(sku) == before


def test_accept_changes_the_price_for_everyone_and_the_log_shows_it(
    shop: Shop,
) -> None:
    visitor, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    mark = audit_mark()
    answer = decide(admin, row, "accept")
    assert answer.status_code == 200, answer.text
    assert found(answer.json(), sku) is None
    assert prices(sku) == {sku: (5_201_000, 2), f"{sku}-L": (6_500_125, 1)}
    for client in (visitor, admin):
        shown = client.get(f"/api/bikes/{sku}").json()["variants"]
        assert {item["sku"]: item["price_vnd"] for item in shown} == {
            sku: 5_201_000,
            f"{sku}-L": 6_500_125,
        }
    with Session(database_engine()) as db:
        events = db.scalars(
            select(AdminAuditEvent).where(AdminAuditEvent.id > mark)
        ).all()
        assert [(item.action, item.subject_id, item.changes) for item in events] == [
            ("price.accept", sku, {"price_vnd": [6_500_125, 5_201_000]})
        ]
    log = admin.get("/api/admin/audit", params={"action": "price.accept"})
    assert log.json()["entries"][0]["subject_id"] == sku
    # The same answer again finds no suggestion and lowers nothing twice.
    again = decide(admin, row, "accept")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "suggestion_changed"
    assert prices(sku)[sku] == (5_201_000, 2)


def undo(admin: TestClient, applied: dict[str, Any]) -> Any:
    return admin.post(
        f"/api/admin/price-decisions/{applied['id']}/undo", headers=headers
    )


def applied_price(admin: TestClient, slug: str) -> dict[str, Any] | None:
    applied = admin.get(page_path).json()["applied"]
    return next((row for row in applied if row["slug"] == slug), None)


def test_an_accepted_price_can_be_undone_once(shop: Shop) -> None:
    visitor, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    assert applied_price(admin, sku) is None
    assert decide(admin, row, "accept").status_code == 200
    applied = applied_price(admin, sku)
    assert applied is not None
    assert [
        (line["sku"], line["old_vnd"], line["price_vnd"]) for line in applied["lines"]
    ] == [(sku, 6_500_125, 5_201_000)]
    refused = visitor.post(
        f"/api/admin/price-decisions/{applied['id']}/undo", headers=headers
    )
    assert refused.status_code == 403
    mark = audit_mark()
    answer = undo(admin, applied)
    assert answer.status_code == 200, answer.text
    # The very price it had, not a rounded one; the other size was never touched.
    assert prices(sku) == {sku: (6_500_125, 3), f"{sku}-L": (6_500_125, 1)}
    with Session(database_engine()) as db:
        events = db.scalars(
            select(AdminAuditEvent).where(AdminAuditEvent.id > mark)
        ).all()
        assert [(item.action, item.subject_id, item.changes) for item in events] == [
            ("price.undo", sku, {"price_vnd": [5_201_000, 6_500_125]})
        ]
    # It counts as dismissed now: nothing more to undo, and a rest of 30 days.
    assert applied_price(admin, sku) is None
    assert undo(admin, applied).status_code == 409
    assert found(answer.json(), sku) is None
    rest(sku, 31)
    line = next(line for line in suggested(admin, sku)["lines"] if line["sku"] == sku)
    assert (line["regular_vnd"], line["price_vnd"]) == (6_500_125, 6_500_125)


def test_undo_goes_back_one_cut_at_a_time(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin, max_percent=10)
    assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    first = applied_price(admin, sku)
    assert first is not None
    rest(sku, 31)
    set_limits(admin, max_percent=15)
    assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    second = applied_price(admin, sku)
    assert second is not None and prices(sku)[sku][0] == 5_526_000
    assert undo(admin, first).status_code == 409
    assert undo(admin, second).status_code == 200
    assert prices(sku)[sku][0] == 5_851_000
    assert undo(admin, first).status_code == 200
    assert prices(sku)[sku][0] == 6_500_125


def test_undo_does_not_overwrite_a_price_set_since(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    applied = applied_price(admin, sku)
    assert applied is not None
    set_price(sku, 6_000_000)
    assert applied_price(admin, sku) is None
    refused = undo(admin, applied)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "price_changed"
    assert prices(sku)[sku][0] == 6_000_000


def test_dismiss_keeps_the_price_and_rests_for_thirty_days(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    before = prices(sku)
    mark = audit_mark()
    answer = decide(admin, suggested(admin, sku), "dismiss")
    assert answer.status_code == 200, answer.text
    assert found(answer.json(), sku) is None
    assert prices(sku) == before
    assert test_checkout.audit_actions(mark) == {"price.dismiss"}
    rest(sku, 31)
    assert found(admin.get(page_path).json(), sku) is not None


def rest(sku: str, days: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(PriceDecision)
            .where(
                PriceDecision.product_id
                == select(Product.id).where(Product.slug == sku).scalar_subquery()
            )
            .values(decided_at=PriceDecision.decided_at - timedelta(days=days))
        )


def test_the_largest_percentage_holds_across_accepted_suggestions(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    row = found(set_limits(admin, max_percent=10), sku)
    assert row is not None and row["percent"] == 10
    assert decide(admin, row, "accept").status_code == 200
    first = prices(sku)[sku][0]
    assert first == 5_851_000
    rest(sku, 31)
    # Another ten percent on top would pass the limit.
    assert found(admin.get(page_path).json(), sku) is None
    row = found(set_limits(admin, max_percent=15), sku)
    assert row is not None and row["percent"] == 15
    slow = next(line for line in row["lines"] if line["sku"] == sku)
    assert (slow["regular_vnd"], slow["price_vnd"], slow["new_vnd"]) == (
        6_500_125,
        5_851_000,
        5_526_000,
    )
    # A price set another way since then is the new regular price.
    set_price(sku, 4_000_000)
    slow = next(line for line in suggested(admin, sku)["lines"] if line["sku"] == sku)
    assert (slow["regular_vnd"], slow["new_vnd"]) == (4_000_000, 3_400_000)


def test_a_renamed_sku_keeps_its_regular_price(shop: Shop) -> None:
    """Staff may correct the code of a size that was never sold."""
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    row = found(set_limits(admin, max_percent=10), sku)
    assert row is not None
    decided = decide(admin, row, "accept")
    assert decided.status_code == 200
    item = next(
        item
        for item in admin.get(f"/api/admin/products/{sku}/skus").json()["skus"]
        if item["sku"] == sku
    )
    renamed = edit(admin, sku, item, sku=f"{sku}-m")
    assert renamed.status_code == 200, renamed.text
    rest(sku, 31)
    # Another ten percent on top would pass the limit, under the new code too.
    assert found(admin.get(page_path).json(), sku) is None
    applied = applied_price(admin, sku)
    assert applied is not None
    assert undo(admin, applied).status_code == 200
    assert prices(sku.upper())[f"{sku}-m".upper()][0] == 6_500_125


def test_the_lowest_price_and_goods_left_out_hold(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    row = found(set_limits(admin, lowest_vnd=6_000_000), sku)
    assert row is not None
    assert row["percent"] == 8
    assert [line["new_vnd"] for line in row["lines"] if line["sku"] == sku] == [
        6_000_000
    ]
    assert found(set_limits(admin, lowest_vnd=6_500_125), sku) is None
    stale = suggested_after(admin, sku)
    page = set_limits(admin, left_out=[sku])
    assert page["limits"]["left_out"] == [sku]
    assert found(page, sku) is None
    # An older page cannot get around the new limits.
    refused = decide(admin, stale, "accept")
    assert refused.status_code == 409
    assert prices(sku)[sku] == (6_500_125, 1)


def test_a_running_code_must_not_take_the_new_price_below_the_floor(
    shop: Shop,
) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    assert found(set_limits(admin, lowest_vnd=5_000_000), sku) is not None
    now = datetime.now(UTC)
    code = DiscountCode(
        code=f"FLOOR-{uuid4().hex[:8].upper()}",
        kind="fixed",
        value=900_000,
        stackable=False,
        active=True,
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=1),
    )
    with Session(database_engine(), expire_on_commit=False) as db, db.begin():
        others = db.scalars(select(DiscountCode).where(DiscountCode.active)).all()
        for other in others:
            other.active = False
        db.add(code)
    try:
        row = suggested(admin, sku)
        assert row["code_below_floor"] is True
        refused = decide(admin, row, "accept")
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["code"] == "price_below_floor_with_code"
        assert prices(sku)[sku] == (6_500_125, 1)
        # A code that is over takes nothing off.
        with Session(database_engine()) as db, db.begin():
            db.get_one(DiscountCode, code.code).ends_at = now
        row = suggested(admin, sku)
        assert row["code_below_floor"] is False
        assert decide(admin, row, "accept").status_code == 200
    finally:
        with Session(database_engine()) as db, db.begin():
            db.delete(db.get_one(DiscountCode, code.code))
            for other in others:
                db.get_one(DiscountCode, other.code).active = True


def suggested_after(admin: TestClient, sku: str) -> dict[str, Any]:
    row = found(set_limits(admin), sku)
    assert row is not None
    return row


def test_a_price_changed_since_the_page_loaded_is_not_overwritten(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    set_price(sku, 6_400_000)
    assert decide(admin, row, "accept").status_code == 409
    assert prices(sku)[sku] == (6_400_000, 2)


def test_two_administrators_accept_once(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    with TestClient(app, base_url=origin, client=(f"b-{sku}", 5000)) as other:
        staff_login(other, None)
        with ThreadPoolExecutor(2) as pool:
            answers = pool.map(lambda who: decide(who, row, "accept"), (admin, other))
            assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert prices(sku)[sku] == (5_201_000, 2)


def test_goods_without_a_known_age_are_named_and_not_discounted(shop: Shop) -> None:
    _, admin, sku, _ = shop
    page = set_limits(admin)
    assert found(page, sku) is None
    assert sku in {row["slug"] for row in page["unknown_age"]}
    # Left out on purpose is not missing data.
    page = set_limits(admin, left_out=[sku])
    assert sku not in {row["slug"] for row in page["unknown_age"]}


def test_a_size_without_a_known_age_keeps_its_price_and_says_so(shop: Shop) -> None:
    _, admin, sku, stores = shop
    empty(sku, stores[1])
    receive(sku, stores[0], 4, 200)
    set_limits(admin)
    other = next(line for line in suggested(admin, sku)["lines"] if line["sku"] != sku)
    assert (other["age_days"], other["new_vnd"]) == (None, None)


def test_new_stock_and_goods_that_sell_are_left_alone(shop: Shop) -> None:
    _, admin, sku, stores = shop
    empty(sku, stores[1])
    empty(f"{sku}-L", stores[0])
    receive(sku, stores[0], 4, 30)
    page = set_limits(admin)
    assert found(page, sku) is None
    assert sku not in {row["slug"] for row in page["unknown_age"]}


def test_returned_and_unpaid_goods_are_not_sales(shop: Shop) -> None:
    _, admin, sku, stores = shop
    empty(sku, stores[1])
    empty(f"{sku}-L", stores[0])
    receive(sku, stores[0], 4, 100)
    sell(sku, stores[0], 5, 10, state="closed")
    sell(sku, stores[0], 5, 10, disposition="restored")
    sell(sku, stores[0], 1, 91)
    set_limits(admin)
    assert suggested(admin, sku)["sold"] == 0
    sell(sku, stores[0], 5, 10)
    assert found(admin.get(page_path).json(), sku) is None


@pytest.mark.parametrize("source", ["receipt", "sale"])
def test_demo_data_keeps_its_label_and_thin_data_says_why(
    shop: Shop, source: str
) -> None:
    _, admin, sku, stores = shop
    empty(f"{sku}-L", stores[0])
    receive(sku, stores[0], 4, 70, demo=source == "receipt")
    if source == "sale":
        sell(sku, stores[0], 1, 120, email=f"a@{demo_activity_domain}")
    set_limits(admin)
    row = suggested(admin, sku)
    assert row["demo"] is True
    # One undated unit is still at the other store.
    assert (row["age_exact"], row["stock"]) == (False, 5)
    expected = ["few_sales", "undated_stock"]
    assert row["thin"] == (
        expected if source == "sale" else [*expected, "short_history"]
    )


def test_only_administrators_and_only_valid_limits(shop: Shop) -> None:
    visitor, admin, sku, stores = shop
    terms = {"max_percent": 20, "lowest_vnd": 1000, "left_out": [], "revision": 0}
    body = {"action": "accept", "fingerprint": "0" * 64}
    with TestClient(app, base_url=origin, client=(f"s-{sku}", 5000)) as staff:
        staff_login(staff, stores[0])
        for client in (visitor, staff):
            assert client.get(page_path).status_code == 403
            assert client.put(limits_path, headers=headers, json=terms).status_code == (
                403
            )
            answer = client.post(f"{page_path}/{sku}", headers=headers, json=body)
            assert answer.status_code == 403
    assert admin.put(limits_path, json=terms).status_code == 403  # no Origin
    for wrong in (
        {"max_percent": 0},
        {"max_percent": 91},
        {"lowest_vnd": 0},
        {"left_out": ["no-such-good"]},
        {"left_out": [sku] * 1001},
    ):
        refused = admin.put(limits_path, headers=headers, json={**terms, **wrong})
        assert refused.status_code == 422, wrong
    mark = audit_mark()
    set_limits(admin)
    assert test_checkout.audit_actions(mark) == {"price.limits"}
    log = admin.get("/api/admin/audit", params={"action": "price.limits"})
    assert set(log.json()["entries"][0]["changes"]) >= {"cut_percent", "lowest_vnd"}
    stale = admin.put(limits_path, headers=headers, json=terms)
    assert stale.status_code == 409
    assert stale.json()["detail"] == {"code": "price_limits_changed", "revision": 1}
    assert (
        admin.post(f"{page_path}/{sku}", headers=headers, json=body).json()["detail"][
            "code"
        ]
        == "suggestion_changed"
    )


def test_a_floor_between_whole_thousands_still_gives_a_whole_price(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    row = found(set_limits(admin, lowest_vnd=6_000_500), sku)
    assert row is not None
    slow = next(line for line in row["lines"] if line["sku"] == sku)
    assert slow["new_vnd"] == 6_001_000


def test_a_reduction_of_almost_nothing_is_not_suggested(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    # 125 dong off 6,500,125 would show as 0% and use up the 30 days.
    assert found(set_limits(admin, lowest_vnd=6_500_000), sku) is None


def test_a_count_correction_is_not_an_arrival(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    # Written off by mistake, then put back: the same bikes as 200 days ago.
    with Session(database_engine()) as db, db.begin():
        first = db.scalars(
            select(DeskStockMovement)
            .join(Variant, Variant.id == DeskStockMovement.variant_id)
            .where(Variant.sku == sku)
        ).one()
        for number, delta in enumerate((-4, 4), 1):
            db.add(
                DeskStockMovement(
                    store_id=first.store_id,
                    variant_id=first.variant_id,
                    lot=first.lot,
                    revision=first.revision + number,
                    actor_id=first.actor_id,
                    action="adjust",
                    delta=delta,
                    reason="Count",
                )
            )
    set_limits(admin)
    row = suggested(admin, sku)
    assert (row["age_days"], row["age_exact"], row["stock"]) == (200, True, 4)


def test_an_order_at_the_old_price_is_not_taken_after_an_accept(shop: Shop) -> None:
    visitor, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    body = test_checkout.pay_request(
        visitor,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=test_checkout.pickup_slot(stores[0]),
    )
    assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    placed = visitor.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "old-price"}, json=body
    )
    assert placed.status_code == 409
    assert placed.json()["detail"]["code"] == "quote_changed"


def test_goods_sold_out_since_the_page_loaded_keep_their_price(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    empty(sku, stores[0])
    assert decide(admin, row, "accept").status_code == 409
    assert prices(sku)[sku] == (6_500_125, 1)


def test_an_accepted_price_rests_even_when_the_limits_grow(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin, max_percent=10)
    assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    assert found(set_limits(admin, max_percent=20), sku) is None
    rest(sku, 31)
    assert found(admin.get(page_path).json(), sku) is not None


def test_downgrade_refuses_to_discard_price_decisions(shop: Shop) -> None:
    _, admin, sku, stores = shop
    slow_bike(sku, stores)
    set_limits(admin)
    assert decide(admin, suggested(admin, sku), "dismiss").status_code == 200
    config = Config("alembic.ini")
    revision = ScriptDirectory.from_config(config).get_revision("f_price_suggestions")
    assert revision is not None
    with database_engine().connect() as connection:
        transaction = connection.begin()
        with (
            Operations.context(MigrationContext.configure(connection)),
            pytest.raises(DBAPIError, match="Refusing to discard price decisions"),
        ):
            revision.module.downgrade()
        transaction.rollback()
