"""Pages that every visitor opens read in a fixed number of queries, not one per row."""

import os
from typing import Any
from uuid import uuid4

import demo_helpers
import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import Select, event, func, select, text
from test_abuse_limits import at, book, open_days, visitor
from test_checkout import origin, staff_login

from tori import after_sale
from tori.db import database_engine
from tori.main import app
from tori.models import Order
from tori.staff_desk import order_match

empty_database = demo_helpers.empty_database

# The demo has fewer products than a page of the catalogue holds (100).
more_products = (
    """INSERT INTO products (slug, kind, category, lifecycle)
    SELECT 'more-' || n, 'accessory', 'bottle', 'active'
    FROM generate_series(1, 100) AS n""",
    """INSERT INTO product_translations (product_id, locale, name, description)
    SELECT id, locale, slug, slug
    FROM products, unnest(ARRAY['vi', 'en']) AS locale WHERE slug LIKE 'more-%'""",
    """INSERT INTO variants (sku, product_id, options)
    SELECT slug, id, '{}' FROM products WHERE slug LIKE 'more-%'""",
)


def test_lists_do_not_query_per_row(empty_database: None) -> None:
    code, output = demo_helpers.run("alembic", "upgrade", "head")
    assert code == 0, output
    code, output = demo_helpers.run("tori.demo")
    assert code == 0, output
    statements: list[str] = []

    def count(*args: object) -> None:
        statements.append(str(args[2]))

    engine = database_engine()
    with engine.begin() as db:
        for statement in more_products:
            db.execute(text(statement))
    event.listen(engine, "before_cursor_execute", count)
    try:
        with TestClient(app, base_url=origin) as client:
            for path, most in (
                ("/api/pickup-slots?store_id=1", 1),
                ("/api/test-rides/bikes", 2),
                ("/api/journal", 3),
                ("/api/bench/trek-fx-2-gen-4", 4),
            ):
                statements.clear()
                rows = client.get(path).json()
                assert len(rows) > most, path
                assert len(statements) <= most, (path, statements)
            day = open_days(1, 1)[0]
            for slot in range(3):
                with visitor(uuid4().hex) as guest:
                    assert book(guest, 1, at(day, slot)).status_code == 201
            staff_login(client, None)
            statements.clear()
            rows = client.get("/api/admin/workshop/assessments").json()
            assert len(rows) == 3
            # The fit notice and the units of each booking, not its store and service.
            # Six before the rows: account, session again, last use, stores, services, list.
            assert len(statements) <= 2 * len(rows) + 6, statements
    finally:
        event.remove(engine, "before_cursor_execute", count)


def test_a_full_shop_does_not_slow_the_staff_lists(
    empty_database: None, monkeypatch: MonkeyPatch
) -> None:
    code, output = demo_helpers.run("alembic", "upgrade", "head")
    assert code == 0, output
    code, output = demo_helpers.run("tori.demo")
    assert code == 0, output
    statements: list[str] = []

    def count(*args: object) -> None:
        statements.append(str(args[2]))

    engine = database_engine()
    with engine.begin() as db:
        for statement in more_products:
            db.execute(text(statement))
        db.execute(
            text(
                """INSERT INTO users (id, email)
                VALUES (gen_random_uuid(), 'seller@example.test')"""
            )
        )
        db.execute(
            text(
                """INSERT INTO trade_ins (id, user_id, store_id, request_key, bike,
                    condition, status, requested_at, updated_at)
                SELECT gen_random_uuid(), id, 1, n, 'Bike ' || n, 'Good', 'requested',
                    now() + n * interval '1 minute', now()
                FROM users, generate_series(1, 30) AS n
                WHERE email = 'seller@example.test'"""
            )
        )
    event.listen(engine, "before_cursor_execute", count)
    try:
        with TestClient(app, base_url=origin) as client:
            staff_login(client, None)
            for path, rows in (("size-rules", 25), ("trade-ins", 30)):
                statements.clear()
                found = client.get(f"/api/admin/{path}").json()
                assert len(found) == rows, path
                assert len(statements) <= 8, (path, statements)
            assert [row["bike"] for row in found] == [f"Bike {n}" for n in range(1, 31)]

            # Without a limit in the question the answer is still one page.
            assert len(client.get("/api/admin/products").json()) == 100

            every = client.get("/api/test-rides/bikes").json()
            monkeypatch.setattr(after_sale, "most_rides", 5)
            assert client.get("/api/test-rides/bikes").json() == every[:5]
            # A named bike keeps all its sizes and colours.
            named = every[0]["product"]
            whole = [row for row in every if row["product"] == named]
            assert len(whole) > 5
            path = f"/api/test-rides/bikes?product={named}"
            assert client.get(path).json() == whole
    finally:
        event.remove(engine, "before_cursor_execute", count)


def plan(query: Select[Any]) -> str:
    """How PostgreSQL would read it if the shop were too large to read every row."""
    engine = database_engine()
    compiled = query.compile(engine)
    with engine.connect() as db:
        db.execute(text("SET LOCAL enable_seqscan = off"))
        lines = db.exec_driver_sql(f"EXPLAIN {compiled}", compiled.params)
        return "\n".join(line for (line,) in lines)


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ, reason="Needs a test database"
)
def test_the_order_list_and_search_read_their_index(monkeypatch: MonkeyPatch) -> None:
    # An index on an expression helps only a query that writes the very same one.
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    newest = func.order_placed_at(Order.snapshot).desc().nulls_last()
    listed = plan(select(Order.id).order_by(newest, Order.id).limit(25))
    assert "Index Scan using ix_orders_placed_at" in listed
    assert "Sort" not in listed
    # A number also searches the digits of the phone; every part needs the index.
    for term, parts in (("nguyễn văn", 4), ("0901 234 567", 5)):
        found = plan(select(Order.id).where(order_match(term)))
        assert found.count("Bitmap Index Scan on ix_orders_search") == parts, found
        assert "Seq Scan" not in found
