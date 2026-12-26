import itertools
import json
import os
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.db import database_engine, db_session
from tori.demo import catalogue_path, seed_demo
from tori.main import app
from tori.models import (
    Bike,
    Inventory,
    Product,
    ProductCategory,
    ProductFinish,
    ProductTranslation,
    Store,
    Variant,
    unverified_lot,
)

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)


def cards(
    client: TestClient, path: str, **params: str | int
) -> dict[str, dict[str, Any]]:
    """Every page of a list: other tests leave products in the same database."""
    found: dict[str, dict[str, Any]] = {}
    for offset in itertools.count(0, 100):
        rows = client.get(
            path, params={"limit": 100, "offset": offset, **params}
        ).json()
        found |= {row["slug"]: row for row in rows}
        if len(rows) < 100:
            return found
    raise AssertionError


def test_catalogue_price_sort(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()

    client = TestClient(app)
    for path in ("/api/products", "/api/bikes"):
        assert client.get(path, params={"sort": "invalid"}).status_code == 422
        for sort in ("price_asc", "price_desc"):
            rows: list[dict[str, Any]] = []
            while page := client.get(
                path, params={"sort": sort, "limit": 7, "offset": len(rows)}
            ).json():
                rows.extend(page)
            priced = [row for row in rows if row["from_price_vnd"] is not None]
            unpriced = [row for row in rows if row["from_price_vnd"] is None]
            assert len(priced) > 1
            assert rows == priced + unpriced
            assert priced == sorted(
                sorted(priced, key=lambda row: row["slug"]),
                key=lambda row: row["from_price_vnd"],
                reverse=sort == "price_desc",
            )
            assert len({row["slug"] for row in rows}) == len(rows)
        default = client.get(path, params={"limit": 100}).json()
        assert [row["slug"] for row in default] == sorted(
            row["slug"] for row in default
        )


@pytest.mark.parametrize("sort", ["price_asc", "price_desc"])
def test_price_ties_across_pages(monkeypatch: pytest.MonkeyPatch, sort: str) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    # Roll back all fixture rows; other tests and the developer's catalogue stay intact.
    with Session(database_engine()) as db:
        category = "issue2-pagination"
        db.add(ProductCategory(code=category, name_vi=category, name_en=category))
        db.flush()
        fixtures = [("e", 200), ("c", 200), ("a", 100), ("d", 200), ("b", 300)]
        for suffix, price in fixtures:
            slug = f"issue2-{suffix}"
            bike = Bike(slug=slug, category=category, published=True)
            db.add(bike)
            db.flush()
            product = Product(
                slug=slug,
                kind="bike",
                category=category,
                bike_id=bike.id,
                lifecycle="active",
            )
            db.add(product)
            db.flush()
            db.add(
                ProductTranslation(
                    product_id=product.id,
                    locale="vi",
                    name=slug,
                    description="Pagination fixture",
                )
            )
            db.add(ProductFinish(product_id=product.id, name="Black"))
            db.flush()
            db.add(
                Variant(
                    product_id=product.id,
                    bike_id=bike.id,
                    sku=slug,
                    size="M",
                    finish="Black",
                    options={"size": "M", "finish": "Black"},
                    price_vnd=price,
                )
            )
        db.flush()
        previous = app.dependency_overrides.copy()
        app.dependency_overrides[db_session] = lambda: db
        try:
            with TestClient(app) as client:
                expected = [
                    f"issue2-{suffix}"
                    for suffix, _ in sorted(
                        sorted(fixtures),
                        key=lambda item: item[1],
                        reverse=sort == "price_desc",
                    )
                ]
                for path in ("/api/bikes", "/api/products"):
                    pages = []
                    for offset in (0, 2, 4, 6):
                        params: dict[str, str | int] = {
                            "category": category,
                            "sort": sort,
                            "limit": 2,
                            "offset": offset,
                        }
                        response = client.get(path, params=params)
                        assert response.status_code == 200
                        assert client.get(path, params=params).json() == response.json()
                        pages.append(response.json())
                    # The 200 VND tie deliberately straddles the first page boundary.
                    assert (
                        pages[0][-1]["from_price_vnd"]
                        == pages[1][0]["from_price_vnd"]
                        == 200
                    )
                    slugs = [row["slug"] for page in pages for row in page]
                    assert slugs == expected
                    assert len(slugs) == len(set(slugs)) == len(fixtures)
                    assert pages[-1] == []
        finally:
            app.dependency_overrides = previous
            db.rollback()


def test_catalogue_demo_translations_and_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        assert seed_demo(db) == 0
        db.commit()

    records = json.loads(catalogue_path.read_bytes())
    slug = "giant-escape-disc-2"
    sku = "TORI-GIANT-ESCAPE-DISC-2-3"
    path = f"/api/bikes/{slug}"
    descriptions = next(row["description"] for row in records if row["id"] == slug)
    client = TestClient(app)
    converted = {row["id"] for row in records if (row["price"] or {}).get("converted")}
    listed = list(cards(client, "/api/products").values())
    assert {row["slug"] for row in listed if row["price_converted"]} == converted
    assert converted and len(converted) < len(listed)
    assert len(client.get("/api/bikes").json()) >= 6
    brands = client.get("/api/catalogue/brands").json()
    assert {row["brand"] for row in records} <= set(brands)
    assert len(brands) == len(set(brands))
    bikes = client.get("/api/bikes", params={"limit": 100}).json()
    assert {bike["brand"] for bike in bikes} - {None} <= set(brands)
    matches = client.get(
        "/api/bikes",
        params={
            "locale": "en",
            "category": "city",
            "size": "M",
            "in_stock": True,
            "max_price_vnd": 14_790_000,
        },
    ).json()
    card = next(bike for bike in matches if bike["slug"] == slug)
    assert card["name"] == "Giant Escape Disc 2"
    assert not card["demo"] and card["available"] == 8
    # The card of an unfiltered list names every size once, so the shop can offer them.
    whole = next(row for row in listed if row["slug"] == slug)
    assert sorted(whole["sizes"]) == ["L", "M", "S"]
    assert (
        next(row for row in listed if row["slug"] == "shimano-pd-r550")["sizes"] == []
    )
    assert client.get("/api/bikes", params={"size": "no-such-size"}).json() == []
    assert (
        client.get(
            "/api/bikes", params={"min_price_vnd": 2, "max_price_vnd": 1}
        ).status_code
        == 422
    )
    detail = client.get(path).json()
    assert detail["name"] == "Giant Escape Disc 2"
    assert detail["description"] == descriptions["vi"]
    english = client.get(path, params={"locale": "en"}).json()
    assert english["description"] == descriptions["en"]
    index = next(i for i, row in enumerate(detail["variants"]) if row["sku"] == sku)
    assert detail["variants"][index]["price_vnd"] == 14_790_000
    assert detail["variants"][index]["available"] == 4
    assert detail["media"] is None
    assert client.get("/api/bikes/missing").status_code == 404

    with Session(database_engine()) as db:
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        bike = db.scalar(select(Bike).where(Bike.slug == slug))
        store = db.scalar(select(Store).where(Store.code == "hcmc"))
        assert variant is not None and bike is not None and store is not None
        inventory = db.get(Inventory, (store.id, variant.id, unverified_lot))
        assert inventory is not None
        inventory.held = 1
        db.commit()
        try:
            assert client.get(path).json()["variants"][index]["available"] == 3
        finally:
            inventory.held = 0
            db.commit()


def test_catalogue_in_stock_at_one_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    slug = "giant-escape-disc-2"
    client = TestClient(app)

    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
        rows = db.execute(
            select(Inventory, Variant.sku)
            .join(Variant, Variant.id == Inventory.variant_id)
            .join(Store, Store.id == Inventory.store_id)
            .where(
                Store.code == "hanoi", Variant.sku.like("TORI-GIANT-ESCAPE-DISC-2-%")
            )
        ).all()
        assert len(rows) > 1
        held = {sku: inventory.held for inventory, sku in rows}
        both = cards(client, "/api/bikes")
        # Reserved units are not for sale: with all of them held the store is sold out.
        for inventory, _ in rows:
            inventory.held = inventory.on_hand
        db.commit()
        try:
            saigon, hanoi = (
                cards(client, "/api/bikes", store=code) for code in ("hcmc", "hanoi")
            )
            assert slug in saigon and slug not in hanoi
            assert slug in cards(client, "/api/products", store="hcmc", kind="bike")
            assert slug in cards(client, "/api/bikes", in_stock=True)
            shelf = client.get("/api/stock", params={"store": "hcmc"}).json()
            assert saigon[slug]["available"] == sum(
                entry["available"]
                for entry in shelf["entries"]
                if entry["sku"].startswith("TORI-GIANT-ESCAPE-DISC-2-")
            )
            assert both[slug]["available"] != saigon[slug]["available"]
            assert slug not in cards(client, "/api/bikes", store="hanoi", size="M")

            # Pages of a filtered list hold every product once, without the sold-out one.
            paged: list[str] = []
            while page := client.get(
                "/api/bikes",
                params={"store": "hanoi", "limit": 7, "offset": len(paged)},
            ).json():
                paged += [row["slug"] for row in page]
            assert paged == sorted(hanoi) and len(paged) > 7

            # One size back on the shelf brings the bike back with that size only.
            rows[0][0].held = 0
            db.commit()
            again = cards(client, "/api/bikes", store="hanoi")[slug]
            assert again["available"] == rows[0][0].on_hand
            assert len(again["sizes"]) == 1
        finally:
            for inventory, sku in rows:
                inventory.held = held[sku]
            db.commit()
    for path in ("/api/bikes", "/api/products"):
        assert client.get(path, params={"store": "danang"}).status_code == 422


def test_only_bikes_carry_bike_spec_tables() -> None:
    # Shop pages reuse the bike table, keyed "Phuộc/Fork" and so on, under other products.
    for record in json.loads(catalogue_path.read_text()):
        if record["department"] != "bikes":
            assert not any("/" in key for key in record["specs"] or {}), record["id"]
