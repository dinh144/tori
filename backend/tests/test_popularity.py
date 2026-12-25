from collections.abc import Iterator
from datetime import date, datetime, timedelta, tzinfo
from uuid import uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from test_after_sale import Shop, cancel
from test_cash import cash_headers, pickup_order, sign_in
from test_checkout import headers, origin, staff_login
from test_rewards import capture, card_order, collect, return_unit

from tori import popularity
from tori.account_mail import demo_activity_domain
from tori.catalogue import BikeCard, BikeDetail
from tori.db import database_engine
from tori.main import app
from tori.models import Order, Product, ProductTranslation, ProductView, User, Variant
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
browser = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
)


@pytest.fixture(autouse=True)
def forget_visits() -> Iterator[None]:
    popularity.visits.clear()
    popularity.visits_day = date.min
    yield
    popularity.visits.clear()
    popularity.visits_day = date.min


def look(slug: str, address: str = "192.0.2.1", agent: str = browser) -> None:
    with TestClient(app, base_url=origin, client=(address, 5000)) as visitor:
        seen = visitor.post(
            f"/api/products/{slug}/view", headers={**headers, "user-agent": agent}
        )
    # The same answer whether it counted or not.
    assert (seen.status_code, seen.content) == (204, b"")
    assert "set-cookie" not in seen.headers


def views(slug: str) -> list[tuple[int, bool]]:
    with Session(database_engine()) as db:
        return [
            (row.views, row.demo)
            for row in db.scalars(
                select(ProductView).join(Product).where(Product.slug == slug)
            )
        ]


def test_views_count_once_per_visitor_and_day(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, slug, _ = checkout_data
    # From the first to the last minute of one day in the shop, and into the next.
    now = datetime(2026, 12, 24, 0, 1, tzinfo=local_time)

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "Clock":
            return cls.fromtimestamp(now.timestamp(), tz)

    monkeypatch.setattr(popularity, "datetime", Clock)
    look(slug)
    look(slug)
    assert views(slug) == [(1, False)]
    look(slug, "192.0.2.2")
    # One visitor holds a whole /64 of IPv6 addresses.
    look(slug, "2001:db8::1")
    look(slug, "2001:db8::2")
    assert views(slug) == [(3, False)]
    # A page left on reload all day gains nothing.
    for hour in range(1, 24):
        now = now.replace(hour=hour, minute=59)
        look(slug)
    assert views(slug) == [(3, False)]
    now += timedelta(minutes=2)
    look(slug)
    assert sorted(views(slug)) == [(1, False), (3, False)]


@pytest.mark.parametrize(
    "agent",
    [
        "",
        "curl/8.17.0",
        "python-requests/2.32",
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "facebookexternalhit/1.1",
        "Mozilla/5.0 (X11; Linux x86_64) HeadlessChrome/143.0 Safari/537.36",
    ],
)
def test_bots_are_not_counted(
    checkout_data: tuple[TestClient, str, list[int]], agent: str
) -> None:
    look(checkout_data[1], agent=agent)
    assert views(checkout_data[1]) == []


def test_views_need_the_shop_page_and_a_product_on_sale(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, slug, _ = checkout_data
    path = f"/api/products/{slug}/view"
    assert client.post(path, headers={"user-agent": browser}).status_code == 403
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == slug)).one()
        product.lifecycle = "archived"
    look(slug)
    look(f"missing-{slug}")
    assert views(slug) == []
    # What is not on sale takes no room among the visits.
    assert not popularity.visits


def test_a_full_list_of_visits_counts_no_more(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(popularity, "max_visits", 1)
    look(checkout_data[1])
    look(checkout_data[1], "192.0.2.2")
    assert views(checkout_data[1]) == [(1, False)]


def test_a_view_that_fails_takes_no_room_among_the_visits(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, slug, _ = checkout_data
    # The database refuses NUL, so nothing is counted: one address could send such
    # names without end and fill the list for every visitor.
    failed = client.post(
        f"/api/products/{slug}%00/view", headers={**headers, "user-agent": browser}
    )
    assert failed.status_code == 422
    assert not popularity.visits


def test_a_view_says_nothing_about_the_visitor() -> None:
    assert set(ProductView.__table__.columns.keys()) == {
        "day",
        "product_id",
        "demo",
        "views",
    }


def test_popular_sort_adds_recent_views_and_paid_orders(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, sold, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    monkeypatch.setenv("TORI_DEMO_SHOP", "1")
    today = datetime.now(local_time).date()
    # The sold bike's slug is hexadecimal: no first letter in common, as the database skips "-" in its order.
    unseen, seen, faded = (f"{name}-{uuid4().hex}" for name in ("x", "y", "z"))
    with Session(database_engine()) as db, db.begin():
        bike = db.scalars(select(Product).where(Product.slug == sold)).one()
        db.add(
            ProductTranslation(
                product_id=bike.id, locale="vi", name=sold, description=""
            )
        )
        ids = {sold: bike.id}
    # Accessories of one kind and category of their own, to list nothing else.
    category = f"popular-{uuid4().hex}"
    with Session(database_engine()) as db, db.begin():
        db.execute(
            text(
                "INSERT INTO product_categories (code, name_vi, name_en) "
                "VALUES (:code, :code, :code)"
            ),
            {"code": category},
        )
        for slug in (unseen, seen, faded):
            product = Product(
                slug=slug, kind="accessory", category=category, lifecycle="active"
            )
            db.add(product)
            db.flush()
            ids[slug] = product.id
            db.add(
                ProductTranslation(
                    product_id=product.id, locale="vi", name=slug, description=""
                )
            )
            db.add(Variant(product_id=product.id, sku=slug, options={}))
        moved = db.get_one(Product, ids[sold])
        moved.category = category
        last_day = today - timedelta(days=popularity.recent_days - 1)
        db.add_all(
            [
                ProductView(day=today, product_id=ids[seen], views=1),
                # Demonstration views count as well in a demo shop.
                ProductView(day=last_day, product_id=ids[seen], views=1, demo=True),
                ProductView(day=today, product_id=ids[sold], views=2),
                ProductView(
                    day=last_day - timedelta(days=1), product_id=ids[faded], views=99
                ),
            ]
        )

    def order(path: str = "/api/products", **params: str | int) -> list[str]:
        rows = buyer.get(
            path, params={"category": category, "sort": "popular", **params}
        )
        assert rows.status_code == 200, rows.text
        assert all(row.keys() == BikeCard.model_fields.keys() for row in rows.json())
        return [row["slug"] for row in rows.json()]

    # Equal scores and products without any keep the order of the default list.
    tied = [*sorted([seen, sold]), unseen, faded]
    assert order() == tied
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sold, stores[0])
    assert order() == tied  # not paid yet
    with TestClient(app, base_url=origin, client=(f"staff-{sold}", 5000)) as staff:
        staff_login(staff, stores[0])
        paid = staff.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers("collect"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert paid.status_code == 200, paid.text
    popular = [sold, seen, unseen, faded]
    assert order() == popular
    assert order(limit=2) + order(limit=2, offset=2) == popular
    assert order("/api/bikes") == [sold]
    assert order(sort="default") == sorted(popular)
    assert buyer.get("/api/products", params={"sort": "sold"}).status_code == 422

    with Session(database_engine()) as db, db.begin():
        old = db.get_one(Order, order_id)
        placed = datetime.now(local_time) - timedelta(days=popularity.recent_days + 1)
        old.snapshot = {**old.snapshot, "reserved_at": placed.isoformat()}
    assert order() == tied


def test_a_cancelled_order_gives_no_point_and_a_returned_one_keeps_it(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop

    def score() -> int:
        popular = popularity.popularity()
        with Session(database_engine()) as db:
            return (
                db.scalar(
                    select(popular.c.score)
                    .join(Product, Product.id == popular.c.product_id)
                    .where(Product.slug == sku)
                )
                or 0
            )

    # Paying and cancelling costs nothing, so it must not push a product up.
    for _ in range(3):
        order_id = card_order(buyer, sku, stores[0])
        capture(order_id)
        assert score() == 1
        assert cancel(buyer, order_id) == 6_500_125
        assert score() == 0
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    collect(admin, order_id)
    return_unit(buyer, admin, order_id, 0)
    assert score() == 1


def test_demo_orders_and_views_count_only_in_a_demo_shop(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, _, sku, stores = shop

    def score() -> int:
        popular = popularity.popularity()
        with Session(database_engine()) as db:
            return (
                db.scalar(
                    select(popular.c.score)
                    .join(Product, Product.id == popular.c.product_id)
                    .where(Product.slug == sku)
                )
                or 0
            )

    monkeypatch.delenv("TORI_DEMO_SHOP", raising=False)
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    assert score() == 1
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        person = User(email=f"{uuid4().hex}@{demo_activity_domain}", password_hash="x")
        db.add(person)
        db.flush()
        buyer_id, order.principal = order.principal, person.id
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        today = datetime.now(local_time).date()
        db.add(ProductView(day=today, product_id=product.id, views=4, demo=True))
        db.add(ProductView(day=today, product_id=product.id, views=2))
    try:
        assert score() == 2
        monkeypatch.setenv("TORI_DEMO_SHOP", "1")
        assert score() == 7
    finally:
        # Other tests expect a shop without demo orders.
        with Session(database_engine()) as db, db.begin():
            db.get_one(Order, order_id).principal = buyer_id


def test_no_answer_tells_customers_a_count() -> None:
    spec = app.openapi()
    assert (
        "content"
        not in spec["paths"]["/api/products/{slug}/view"]["post"]["responses"]["204"]
    )
    for model in (BikeCard, BikeDetail):
        assert not model.model_fields.keys() & {"views", "sold", "score", "popularity"}


def test_the_migration_goes_down_and_up() -> None:
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_product_views"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        revision.module.downgrade()
        assert not inspect(connection).has_table("product_views")
        revision.module.upgrade()
        assert inspect(connection).has_table("product_views")
        transaction.rollback()
