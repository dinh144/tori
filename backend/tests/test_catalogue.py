import itertools
import json
import os
import re
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.colours import names, no_colour, order, plain_colours
from tori.db import database_engine, db_session
from tori.demo import catalogue_path, seed_demo
from tori.main import app
from tori.models import (
    Bike,
    Brand,
    Inventory,
    Product,
    ProductCategory,
    ProductFinish,
    ProductTag,
    ProductTagLink,
    ProductTranslation,
    ProductView,
    Store,
    Variant,
    unverified_lot,
)
from tori.rates import local_time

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


def test_topeak_price_has_dated_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db, db.begin():
        seed_demo(db)
    with TestClient(app) as client:
        response = client.get("/api/products/topeak-cagemount")
    assert response.status_code == 200
    product = response.json()
    price = product["provenance"]["price"]
    assert price["original_amount"] == 7.95
    assert price["converted"] is True
    assert price["rate_vnd_per_unit"] == 26200
    assert price["rate_date"] == "2027-01-02"
    assert (
        price["source"]["url"] == "https://www.topeak.com/us/en/product/332-CAGEMOUNT"
    )
    assert price["source"]["accessed_on"] == "2027-01-02"
    assert product["variants"][0]["price_vnd"] == price["vnd"] == 208290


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


def test_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    # Rolled back at the end, as above.
    with Session(database_engine()) as db:
        db.add(ProductCategory(code="findme", name_vi="Khóa Zubat", name_en="Lock"))
        db.flush()
        shop = db.scalars(select(Store).order_by(Store.id)).first()
        assert shop is not None

        def add(
            slug: str,
            vi: str,
            en: str,
            *skus: tuple[str, int, bool],
            brand: str = "Quokkamaker",
            lifecycle: str = "active",
            kind: str = "accessory",
        ) -> None:
            bike = Bike(slug=slug, category="findme", published=True)
            if kind == "bike":
                db.add(bike)
                db.flush()
            product = Product(
                slug=slug,
                kind=kind,
                category="findme",
                bike_id=bike.id if kind == "bike" else None,
                lifecycle=lifecycle,
                provenance={"brand": brand},
            )
            db.add(product)
            db.flush()
            for locale, name in (("vi", vi), ("en", en)):
                db.add(
                    ProductTranslation(
                        product_id=product.id, locale=locale, name=name, description=""
                    )
                )
            db.add(ProductFinish(product_id=product.id, name="Black"))
            db.flush()
            for sku, price, archived in skus:
                variant = Variant(
                    product_id=product.id,
                    bike_id=product.bike_id,
                    sku=sku,
                    size=sku if product.bike_id else None,
                    finish="Black" if product.bike_id else None,
                    options={"size": sku, "finish": "Black"},
                    price_vnd=price,
                    archived=archived,
                )
                db.add(variant)
                db.flush()
                db.add(
                    Inventory(
                        variant_id=variant.id,
                        store_id=shop.id,
                        on_hand=3,
                        lot=unverified_lot,
                    )
                )

        add(
            "findme-d",
            "Đèn Wombat Đỏ",
            "Red Wombat Lamp",
            ("ZQ-10-A", 900, False),
            ("ZQ-20-B", 500, False),
            ("ZQ-30-C", 100, True),
        )
        add("findme-c", "Wombat 100% Pro", "Wombat 100% Pro", ("ZR_7", 700, False))
        add("findme-b", "Bơm", "Pump", ("ZS-1", 300, False), brand="Wombat")
        add("findme-a", "Kệ", "Rack", ("WOMBAT-1", 200, False), kind="bike")
        add("findme-e", "Wombat Ẩn", "Hidden", ("ZT-1", 1, False), lifecycle="archived")
        add("findme-f", "Wombat Nháp", "Draft", ("ZU-1", 1, False), lifecycle="draft")
        add("findme-g", "Wombat Cũ", "Old", ("ZV-1", 1, True))
        db.flush()
        previous = app.dependency_overrides.copy()
        app.dependency_overrides[db_session] = lambda: db
        try:
            client = TestClient(app)

            def find(q: str, **params: str | int) -> list[str]:
                rows = client.get(
                    "/api/products", params={"category": "findme", "q": q, **params}
                ).json()
                return [row["slug"][-1] for row in rows]

            # The start of a name, a name, the brand, a SKU; a chosen price order wins.
            assert find("wombat") == ["c", "d", "b", "a"]
            assert find("wombat", sort="price_asc") == ["a", "b", "d", "c"]
            seen = db.scalars(select(Product).where(Product.slug == "findme-b")).one()
            today = datetime.now(local_time).date()
            db.add(ProductView(day=today, product_id=seen.id, views=1))
            db.flush()
            # Then how good the match is, for those nobody opened.
            assert find("wombat", sort="popular") == ["b", "c", "d", "a"]
            assert find("zubat") == ["a", "b", "c", "d"]
            assert find("zubat", sort="price_desc") == ["c", "d", "b", "a"]
            for page in range(5):
                assert (
                    find("wombat", limit=1, offset=page)
                    == ["c", "d", "b", "a"][page : page + 1]
                )
            for q in ("đèn đỏ", "den do", "ĐÈN ĐỎ", "do  wom den", "De\u0300n", "red"):
                assert find(q) == ["d"], q
                assert find(q, locale="en") == ["d"], q
            assert find("ombat") == []
            assert find("wombat kangaroo") == []
            assert find("XE ĐẠP") == find("xe dap") == ["a"]
            assert find("khoa") == ["a", "b", "c", "d"]
            for sign in ("%", "_", "\\", "wom%", "w_mbat", ".*", "'", "\0", "🚲"):
                assert find(sign) == (["c", "d", "b", "a"] if sign == "wom%" else [])
            assert find("100%") == ["c"]
            assert find("zr_7") == ["c"]
            assert find(" ") == ["a", "b", "c", "d"]
            assert find("wombat", max_price_vnd=600, in_stock="true") == ["d", "b", "a"]

            # A SKU finds the whole product, not one of its variants.
            plain = client.get("/api/products", params={"category": "findme"}).json()
            card = next(row for row in plain if row["slug"] == "findme-d")
            [found] = client.get("/api/products", params={"q": "zq-10-a"}).json()
            assert (found["from_price_vnd"], found["available"]) == (500, 6)
            assert found | {"search_rank": None} == card
            assert find("ZQ-30") == []

            bikes = client.get("/api/bikes", params={"q": "wombat"}).json()
            assert [row["slug"] for row in bikes] == ["findme-a"]
            for path in ("/api/products", "/api/bikes"):
                for length, status in ((80, 200), (81, 422)):
                    answer = client.get(path, params={"q": "a" * length})
                    assert answer.status_code == status
        finally:
            app.dependency_overrides = previous
            db.rollback()


def test_search_uses_the_brand_customers_see(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    # Rolled back at the end, as above.
    with Session(database_engine()) as db:
        db.add(ProductCategory(code="findbrand", name_vi="Nhóm", name_en="Group"))
        brand = Brand(code="findbrand", name="Hãng Đà Điểu")
        db.add(brand)
        db.add(ProductTag(code="findbrand", name_vi="Nhãn Tapir", name_en="Tapir Tag"))
        db.flush()
        for slug, code, source in (
            ("managed", brand.code, "Oldmaker"),
            ("fallback", None, "  Oldmaker Việt  "),
            ("no-text", None, ["Oldmaker"]),
        ):
            product = Product(
                slug=f"findbrand-{slug}",
                kind="accessory",
                category="findbrand",
                brand_code=code,
                lifecycle="active",
                provenance={"brand": source},
            )
            db.add(product)
            db.flush()
            for locale in ("vi", "en"):
                db.add(
                    ProductTranslation(
                        product_id=product.id,
                        locale=locale,
                        name="Item",
                        description="",
                    )
                )
            db.add(ProductTagLink(product_id=product.id, tag_code="findbrand"))
            db.add(
                Variant(
                    product_id=product.id, sku=f"FB-{slug}", options={}, price_vnd=1
                )
            )
        db.flush()
        previous = app.dependency_overrides.copy()
        app.dependency_overrides[db_session] = lambda: db
        try:
            client = TestClient(app)

            def find(q: str) -> dict[str, str | None]:
                rows = client.get(
                    "/api/products", params={"category": "findbrand", "q": q}
                ).json()
                return {row["slug"][10:]: row["brand"] for row in rows}

            def made_by(brand: str) -> set[str]:
                rows = client.get("/api/products", params={"brand": brand}).json()
                return {row["slug"][10:] for row in rows}

            fallback = {"fallback": "Oldmaker Việt"}
            shown = {"managed": "Hãng Đà Điểu"}
            for q in ("Hãng Đà Điểu", "hang da dieu", "dieu hang", "DIEU item da"):
                assert find(q) == shown, q
            # The source record of the managed one names the old maker, but no page does.
            assert find("oldmaker") == find("viet oldmaker") == fallback

            assert made_by("Hãng Đà Điểu") == {"managed"}
            assert made_by("Oldmaker Việt") == {"fallback"}
            assert made_by("Oldmaker") == set()

            brand.name = "Chim Cánh Cụt"
            db.flush()
            assert made_by("Hãng Đà Điểu") == set()
            assert find("cut chim") == {"managed": "Chim Cánh Cụt"}
            assert find("hang da dieu") == {}
            assert find("oldmaker") == fallback

            # A retired brand is not shown; the product is still found by its name.
            brand.retired = True
            db.flush()
            assert find("chim canh cut") == {}
            assert made_by("Chim Cánh Cụt") == set()
            assert find("oldmaker") == fallback
            assert find("item") == {"managed": None, "no-text": None, **fallback}

            # No page shows a product's tags, so a search does not explain itself by one.
            assert find("tapir") == find("nhan") == {}
        finally:
            app.dependency_overrides = previous
            db.rollback()


def test_every_real_finish_has_a_plain_colour() -> None:
    records = json.loads(catalogue_path.read_bytes())
    real = {name.lower() for row in records for name in row["colors"] or []}
    listed = {name for group in names.values() for name in group}
    # A new name must be looked at, not fall into "other" unseen.
    assert {name for name in real if not re.match(no_colour, name)} == listed
    assert not set(names["other"]) & {
        name for colour in order if colour != "other" for name in names[colour]
    }
    assert plain_colours(["Black/Red", "MATT BLACK"]) == ["black", "red"]
    assert plain_colours(["Racing Green", "Unheard-of"]) == ["green", "other"]
    assert plain_colours(["", "standard", "150mm"]) == []


def test_brand_and_colour_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
    client = TestClient(app)
    everything = cards(client, "/api/products")
    # The list filters by the same colours as its cards name, "other" too.
    for colour in order:
        found = cards(client, "/api/products", colour=colour)
        assert found.keys() == {
            slug for slug, card in everything.items() if colour in card["colours"]
        }, colour
    assert everything["fizik-tempo-argo-r3"]["colours"] == []
    assert "other" in everything["brompton-p-line-4-speed"]["colours"]

    trek = cards(client, "/api/bikes", brand="Trek")
    assert len(trek) == 5
    assert {card["brand"] for card in trek.values()} == {"Trek"}
    assert cards(client, "/api/bikes", brand="No Such Maker") == {}
    # Every filter asks about one and the same variant, and pages follow the filters.
    marlin = {"brand": "Trek", "colour": "purple"}
    assert list(cards(client, "/api/bikes", **marlin)) == ["trek-marlin-6-gen-3"]
    first = client.get("/api/products", params={"brand": "Giant", "limit": 5}).json()
    second = client.get(
        "/api/products", params={"brand": "Giant", "limit": 5, "offset": 5}
    ).json()
    assert len({row["slug"] for row in first + second}) == 10
    assert client.get("/api/bikes", params={"colour": "mauve"}).status_code == 422

    # With a colour, a card names the finishes it found, as the maker writes them.
    [purple] = cards(client, "/api/bikes", **marlin).values()
    assert purple["finishes"] == ["Purple"]
    blue = cards(client, "/api/products", colour="blue")["camelbak-podium-620"]
    assert "Navy Blue" in blue["finishes"]
    assert set(plain_colours(blue["finishes"])) == {"blue"}
    assert not any(card["finishes"] for card in everything.values())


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
