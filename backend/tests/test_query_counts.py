"""Pages that every visitor opens read in a fixed number of queries, not one per row."""

from uuid import uuid4

import demo_helpers
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from test_abuse_limits import at, book, open_days, visitor
from test_checkout import origin, staff_login

from tori.db import database_engine
from tori.main import app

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
            assert len(statements) <= 2 * len(rows) + 5, statements
    finally:
        event.remove(engine, "before_cursor_execute", count)
