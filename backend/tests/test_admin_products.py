"""Administrators add products, SKUs and prices; orders keep what they had."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Text, cast, select
from sqlalchemy.orm import Session
from test_abuse_limits import code
from test_cash import cash_headers, pickup_order, sign_in
from test_checkout import headers, pay_request, pickup_slot, staff_login
from test_rewards import capture, card_order

from tori.db import database_engine
from tori.main import app
from tori.models import AdminAuditEvent, Inventory, Order, Product, Store, Variant

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]
words = {"name": "Đèn trước", "description": "Sáng"}


@pytest.fixture
def admin(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", test_checkout.origin)
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    with TestClient(app, base_url=test_checkout.origin) as client:
        staff_login(client, None)
        yield client


def draft(admin: TestClient, kind: str = "accessory") -> str:
    slug = f"p-{uuid4().hex}"
    body = {
        "slug": slug,
        "kind": kind,
        "category": "city" if kind == "bike" else "front-light",
        "vi": words,
        "en": words,
    }
    made = admin.post("/api/admin/products", headers=headers, json=body)
    assert made.status_code == 201, made.text
    assert made.json()["lifecycle"] == "draft" and made.json()["revision"] == 1
    return slug


def add(admin: TestClient, slug: str, **more: Any) -> Response:
    body = {"revision": 1, "sku": f"s-{uuid4().hex}", "price_vnd": 200_000}
    return admin.post(
        f"/api/admin/products/{slug}/skus", headers=headers, json={**body, **more}
    )


def only(admin: TestClient, slug: str) -> dict[str, Any]:
    (row,) = admin.get(f"/api/admin/products/{slug}/skus").json()["skus"]
    return dict(row)


def edit(admin: TestClient, slug: str, row: dict[str, Any], **more: Any) -> Response:
    return admin.patch(
        f"/api/admin/products/{slug}/skus/{row['id']}",
        headers=headers,
        json={"revision": row["revision"], **more},
    )


def publish(admin: TestClient, slug: str, **more: Any) -> Response:
    body = {"revision": 1, "vi": words, "en": words, "lifecycle": "active"}
    return admin.patch(
        f"/api/admin/products/{slug}", headers=headers, json={**body, **more}
    )


@pytest.mark.parametrize("kind", ["accessory", "bike"])
def test_a_draft_is_hidden_until_it_is_ready(admin: TestClient, kind: str) -> None:
    slug = draft(admin, kind)
    page = f"/api/products/{slug}"
    refused = publish(admin, slug)
    assert refused.status_code == 422
    assert refused.json()["detail"] == {
        "code": "not_ready",
        "missing": ["sku", "price", "photo"],
    }
    assert add(admin, slug, size="M", price_vnd=None).status_code == 201
    row = only(admin, slug)
    refused = publish(admin, slug, without_photo=True)
    assert refused.json()["detail"]["missing"] == ["price"]
    assert edit(admin, slug, row, price_vnd=250_000).status_code == 200
    # Without a photo only when the administrator says so.
    refused = publish(admin, slug)
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "no_photo"
    assert admin.get(page).status_code == 404
    assert publish(admin, slug, without_photo=True).status_code == 200
    shown = admin.get(page).json()
    assert [(item["price_vnd"], item["available"]) for item in shown["variants"]] == [
        (250_000, 0)
    ]
    # Every store starts at 0; only the stock pages change that.
    with Session(database_engine()) as db:
        stock = db.execute(
            select(Inventory.store_id, Inventory.on_hand)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == row["sku"])
        ).all()
        stores = db.scalars(select(Store.id)).all()
    assert sorted((store, count) for store, count in stock) == [
        (store, 0) for store in sorted(stores)
    ]
    # The last SKU of a product on sale stays; the product is archived instead.
    row = only(admin, slug)
    assert code(edit(admin, slug, row, archived=True)) == "last_sku"
    assert publish(admin, slug, revision=2, lifecycle="archived").status_code == 200
    assert admin.get(page).status_code == 404
    assert edit(admin, slug, row, archived=True).status_code == 200


def test_a_taken_address_code_or_option_is_refused(admin: TestClient) -> None:
    slug = draft(admin)
    for kind in ("accessory", "bike"):
        body = {
            "slug": slug,
            "kind": kind,
            "category": "city" if kind == "bike" else "front-light",
        }
        again = admin.post(
            "/api/admin/products",
            headers=headers,
            json={**body, "vi": words, "en": words},
        )
        assert code(again) == "slug_taken"
    sku = f"Lamp-{uuid4().hex}"
    assert add(admin, slug, sku=sku, colour="Đỏ").status_code == 201
    assert only(admin, slug)["sku"] == sku.upper()
    assert code(add(admin, slug, sku=sku.lower())) == "sku_taken"
    assert code(add(admin, draft(admin), sku=sku.swapcase())) == "sku_taken"
    assert code(add(admin, slug, colour="Đỏ")) == "options_taken"


@pytest.mark.parametrize("kind", ["accessory", "bike"])
def test_versions_that_read_the_same_are_refused(admin: TestClient, kind: str) -> None:
    slug = draft(admin, kind)
    assert add(admin, slug, size="M/L", colour="Đen nhám").status_code == 201
    for size, colour in (
        ("M/L", "đen nhám"),
        ("m / l", "Đen nhám"),
        ("M/L", "Den Nham"),
        ("M/L", "Đen  nhám"),
        ("M/L", "Đennhám"),
    ):
        assert code(add(admin, slug, size=size, colour=colour)) == "options_taken"
    # Another size, or the same words shared out otherwise, is another version.
    assert add(admin, slug, size="L", colour="Đen nhám").status_code == 201
    assert add(admin, slug, size="M/L Đen", colour="nhám").status_code == 201

    rows = admin.get(f"/api/admin/products/{slug}/skus").json()["skus"]
    first, other = (
        next(row for row in rows if row["size"] == size) for size in ("M/L", "L")
    )
    clash = edit(admin, slug, other, size="m/l", colour="đen nhám")
    assert code(clash) == "options_taken"
    # A version may change its own spelling, and its price without a look at the rest.
    assert edit(admin, slug, first, colour="Đen Nhám").status_code == 200
    assert edit(admin, slug, other, price_vnd=210_000).status_code == 200


def test_a_new_product_takes_its_brand_and_tags_from_the_lists(
    admin: TestClient,
) -> None:
    mark = uuid4().hex
    brand, tag = f"Maker {mark}", {"vi": f"Mới {mark}", "en": f"New {mark}"}
    lists = {
        "brands": {"code": f"b-{mark}", "name": brand},
        "tags": {"code": f"t-{mark}", "name_vi": tag["vi"], "name_en": tag["en"]},
    }
    for path, row in lists.items():
        made = admin.post(f"/api/admin/{path}", headers=headers, json=row)
        assert made.status_code == 201, made.text

    def create(**more: Any) -> tuple[str, Response]:
        slug = f"p-{uuid4().hex}"
        body = {"slug": slug, "kind": "part", "category": "chain", **more}
        return slug, admin.post(
            "/api/admin/products",
            headers=headers,
            json={**body, "vi": words, "en": words},
        )

    slug, made = create(brand_code=f"b-{mark}", tags=[f"t-{mark}", f"t-{mark}"])
    assert made.status_code == 201, made.text
    assert (made.json()["brand_code"], made.json()["tags"]) == (
        f"b-{mark}",
        [f"t-{mark}"],
    )
    with Session(database_engine()) as db:
        logged = db.scalar(
            select(AdminAuditEvent.changes)
            .join(Product, AdminAuditEvent.subject_id == cast(Product.id, Text))
            # A version can have the same number as the product.
            .where(Product.slug == slug, AdminAuditEvent.action == "product.create")
        )
    assert logged and (logged["brand"], logged["tags"]) == ([brand], [tag])

    # Free text is no brand, and what is unknown or retired leaves no draft behind.
    assert create(brand=brand)[1].status_code == 422
    slug, refused = create(brand_code=f"no-{mark}")
    assert refused.status_code == 404
    assert create(tags=[f"no-{mark}"])[1].status_code == 404
    for path, row in lists.items():
        retired = admin.post(f"/api/admin/{path}/{row['code']}/retire", headers=headers)
        assert retired.status_code == 200
    assert code(create(brand_code=f"b-{mark}")[1]) == "brand_retired"
    assert code(create(tags=[f"t-{mark}"])[1]) == "tag_retired"
    assert admin.get(f"/api/admin/products/{slug}").status_code == 404


def test_a_new_product_is_found_only_while_it_is_published(admin: TestClient) -> None:
    mark = uuid4().hex
    brand = {"code": f"b-{mark}", "name": f"Hãng{mark}"}
    made = admin.post("/api/admin/brands", headers=headers, json=brand)
    assert made.status_code == 201, made.text
    slug, names = f"p-{uuid4().hex}", {**words, "name": f"Đèn{mark}"}
    body = {"slug": slug, "kind": "accessory", "category": "front-light"}
    made = admin.post(
        "/api/admin/products",
        headers=headers,
        json={**body, "brand_code": brand["code"], "vi": names, "en": names},
    )
    assert made.status_code == 201, made.text
    assert add(admin, slug, sku=f"sku-{mark}").status_code == 201

    def found() -> list[list[str]]:
        return [
            [
                row["slug"]
                for row in admin.get("/api/products", params={"q": word}).json()
            ]
            for word in (f"den{mark}", f"sku-{mark}", f"hang{mark}")
        ]

    assert found() == [[], [], []]
    live = publish(admin, slug, vi=names, en=names, without_photo=True)
    assert live.status_code == 200, live.text
    assert found() == [[slug], [slug], [slug]]
    gone = publish(admin, slug, vi=names, en=names, revision=2, lifecycle="archived")
    assert gone.status_code == 200, gone.text
    assert found() == [[], [], []]


def test_size_rules_and_hotspots_find_a_new_bike(admin: TestClient) -> None:
    slug = draft(admin, "bike")
    assert add(admin, slug, size="M", colour="Đỏ").status_code == 201
    listed = {row["slug"]: row for row in admin.get("/api/admin/size-rules").json()}
    assert (listed[slug]["lifecycle"], listed[slug]["variant_sizes"]) == (
        "draft",
        ["M"],
    )
    rule = {
        "size": "M",
        "min_cm": 160,
        "max_cm": 175,
        "source_url": "https://example.com/chart",
        "chart_version": "1",
        "region": "VN",
        "model_year": 2026,
        "verified_on": "2026-12-01",
    }
    path = f"/api/admin/bikes/{slug}"
    kept = admin.put(f"{path}/size-rules", headers=headers, json={"rules": [rule]})
    assert kept.status_code == 200, kept.text
    spots = admin.get(f"{path}/hotspots")
    assert spots.status_code == 200 and only(admin, slug)["sku"] in spots.text


def test_the_address_of_the_form_is_no_product(admin: TestClient) -> None:
    body = {"slug": "new", "kind": "part", "category": "chain"}
    made = admin.post(
        "/api/admin/products", headers=headers, json={**body, "vi": words, "en": words}
    )
    assert made.status_code == 409 and made.json()["detail"]["code"] == "slug_taken"


@pytest.mark.parametrize(
    ("sku_id", "status"), [(0, 422), (2_147_483_647, 404), (2_147_483_648, 422)]
)
def test_a_sku_id_outside_the_column_is_refused(
    admin: TestClient, sku_id: int, status: int
) -> None:
    row = {"id": sku_id, "revision": 1}
    assert edit(admin, draft(admin), row, archived=True).status_code == status


def test_two_new_skus_with_one_code_at_the_same_time(admin: TestClient) -> None:
    sku = uuid4().hex
    pairs = [(draft(admin), sku), (draft(admin), sku.upper())]
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda pair: add(admin, pair[0], sku=pair[1]), pairs))
    assert sorted(answer.status_code for answer in answers) == [201, 409]


@pytest.mark.parametrize("price", [0, -1, 999, 1_000_000_001, 1500.5, "200000", True])
def test_prices_are_whole_dong_within_limits(admin: TestClient, price: Any) -> None:
    slug = draft(admin)
    assert add(admin, slug, price_vnd=price).status_code == 422
    assert add(admin, slug).status_code == 201
    row = only(admin, slug)
    refused = edit(admin, slug, row, price_vnd=price, big_change=True)
    assert refused.status_code == 422 and only(admin, slug) == row


def test_a_change_of_more_than_half_is_asked_about(admin: TestClient) -> None:
    slug = draft(admin)
    add(admin, slug)
    row = only(admin, slug)
    for price in (99_999, 300_001):
        refused = edit(admin, slug, row, price_vnd=price)
        assert refused.json()["detail"] == {
            "code": "big_price_change",
            "price_vnd": 200_000,
        }
    assert edit(admin, slug, row, price_vnd=300_000).status_code == 200
    row = only(admin, slug)
    assert edit(admin, slug, row, price_vnd=9_000, big_change=True).status_code == 200


def test_the_second_administrator_is_told_and_the_log_keeps_both_values(
    admin: TestClient,
) -> None:
    slug = draft(admin)
    add(admin, slug, size="M")
    row = only(admin, slug)
    with ThreadPoolExecutor(2) as pool:
        answers = list(
            pool.map(
                lambda price: edit(admin, slug, row, price_vnd=price),
                (210_000, 220_000),
            )
        )
    assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert [code(a) for a in answers if a.status_code == 409] == ["sku_changed"]
    now = only(admin, slug)
    # Saving the same again is no change.
    assert edit(admin, slug, now, price_vnd=now["price_vnd"]).status_code == 200
    assert only(admin, slug) == now
    with Session(database_engine()) as db:
        log = db.execute(
            select(AdminAuditEvent.action, AdminAuditEvent.changes)
            .where(
                AdminAuditEvent.subject_id == str(row["id"]),
                AdminAuditEvent.action.startswith("sku."),
            )
            .order_by(AdminAuditEvent.id)
        ).all()
        created = db.scalar(
            select(AdminAuditEvent.changes)
            .join(Product, AdminAuditEvent.subject_id == cast(Product.id, Text))
            .where(Product.slug == slug, AdminAuditEvent.action == "product.create")
        )
    assert created and created["name_vi"] == [words["name"]]
    assert [action for action, _ in log] == ["sku.create", "sku.edit"]
    assert log[0].changes["price_vnd"] == [200_000] and log[0].changes["size"] == ["M"]
    assert log[1].changes == {"price_vnd": [200_000, now["price_vnd"]]}
    # A product that was edited meanwhile takes no SKU from an old page.
    assert publish(admin, slug, lifecycle="draft").status_code == 200
    assert code(add(admin, slug)) == "product_changed"


def test_only_administrators_from_the_shop_itself_write(
    admin: TestClient, checkout_data: Data
) -> None:
    other, _, stores = checkout_data
    slug = draft(admin)
    add(admin, slug)
    row = only(admin, slug)
    skus = f"/api/admin/products/{slug}/skus"
    new = {
        "slug": "x",
        "kind": "tool",
        "category": "mini-pump",
        "vi": words,
        "en": words,
    }
    calls: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", "/api/admin/products", new),
        ("POST", skus, {"revision": 1, "sku": "X-1"}),
        ("PATCH", f"{skus}/{row['id']}", {"revision": 1, "price_vnd": 210_000}),
    ]
    for method, path, body in calls:
        assert admin.request(method, path, json=body).status_code == 403
        assert (
            other.request(method, path, headers=headers, json=body).status_code == 401
        )
    staff_login(other, stores[0])
    assert other.get(skus).status_code == 403
    for method, path, body in calls:
        assert (
            other.request(method, path, headers=headers, json=body).status_code == 403
        )
    assert only(admin, slug) == row


def test_orders_and_payments_keep_the_price_and_name_they_had(
    admin: TestClient, checkout_data: Data
) -> None:
    buyer, slug, stores = checkout_data
    sign_in(buyer)
    path = f"/api/orders/{pickup_order(buyer, slug, stores[0])[0]}"
    before = buyer.get(path).json()
    row = only(admin, slug)
    assert row["fixed"] == "sold"
    for change in ({"sku": "NEW-CODE"}, {"size": "L"}, {"colour": "red"}):
        assert code(edit(admin, slug, row, **change)) == "sku_fixed"
    assert edit(admin, slug, row, price_vnd=7_000_000).status_code == 200
    renamed = {"name": "Tên mới", "description": ""}
    edited = publish(admin, slug, vi=renamed, en=renamed, lifecycle="archived")
    assert edited.status_code == 200, edited.text
    assert edit(admin, slug, only(admin, slug), archived=True).status_code == 200
    after = buyer.get(path).json()
    assert "6500125" in str(after)
    assert {**after, "server_time": None} == {**before, "server_time": None}


def test_a_card_payment_under_way_keeps_its_price(
    admin: TestClient, checkout_data: Data
) -> None:
    buyer, slug, stores = checkout_data
    sign_in(buyer)
    paying = card_order(buyer, slug, stores[0])
    assert edit(admin, slug, only(admin, slug), price_vnd=7_000_000).status_code == 200
    assert publish(admin, slug, lifecycle="archived").status_code == 200
    capture(paying)
    with Session(database_engine()) as db:
        assert db.get_one(Order, paying).total_minor == 6_500_125


@pytest.mark.parametrize("change", ["price_vnd", "sku"])
def test_a_quote_from_before_the_change_is_refused(
    admin: TestClient, checkout_data: Data, change: str
) -> None:
    buyer, slug, stores = checkout_data
    sign_in(buyer)
    body = pay_request(
        buyer,
        slug,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        payment_method="cash_pickup",
    )
    new = 7_000_000 if change == "price_vnd" else f"NEW-{uuid4().hex.upper()}"
    assert edit(admin, slug, only(admin, slug), **{change: new}).status_code == 200
    placed = buyer.post(
        "/api/orders",
        headers=cash_headers("old"),
        json={**body, "payment_method": "cash_pickup"},
    )
    assert code(placed) == "quote_changed"
    (line,) = buyer.get("/api/cart").json()["lines"]
    assert line["unit_vnd" if change == "price_vnd" else "sku"] == new


def test_the_last_sku_with_a_price_stays_on_sale(admin: TestClient) -> None:
    slug = draft(admin)
    assert add(admin, slug, size="M", price_vnd=250_000).status_code == 201
    row = only(admin, slug)
    assert add(admin, slug, size="L", price_vnd=None).status_code == 201
    assert publish(admin, slug, without_photo=True).status_code == 200
    assert code(edit(admin, slug, row, archived=True)) == "last_sku"


def test_an_archived_sku_cannot_be_bought(
    admin: TestClient, checkout_data: Data
) -> None:
    buyer, slug, _ = checkout_data
    row = only(admin, slug)
    assert add(admin, slug, size="L", colour="black").status_code == 201
    assert edit(admin, slug, row, archived=True).status_code == 200
    cart = buyer.get("/api/cart").json()
    refused = buyer.put(
        f"/api/cart/lines/{slug}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    )
    assert code(refused) == "stock_unavailable"


def test_product_category_must_belong_to_its_group(admin: TestClient) -> None:
    slug = f"p-{uuid4().hex}"
    body = {"slug": slug, "kind": "bike", "category": "adult", "vi": words, "en": words}
    refused = admin.post("/api/admin/products", headers=headers, json=body)
    assert refused.status_code == 409
    assert code(refused) == "category_kind_mismatch"
    assert admin.get(f"/api/admin/products/{slug}").status_code == 404
    made = admin.post(
        "/api/admin/products", headers=headers, json={**body, "category": "road"}
    )
    assert made.status_code == 201, made.text
    refused = admin.patch(
        f"/api/admin/products/{slug}",
        headers=headers,
        json={
            "revision": made.json()["revision"],
            "category": "adult",
            "vi": words,
            "en": words,
        },
    )
    assert code(refused) == "category_kind_mismatch"
    assert admin.get(f"/api/admin/products/{slug}").json()["category"] == "road"
