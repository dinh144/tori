from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_admin_csv import encode, post_file
from test_after_sale import collect_checked, credit_purchase, quoted_credit
from test_cash import cash_headers, sign_in
from test_checkout import (
    audit_actions,
    audit_mark,
    headers,
    origin,
    pay_request,
    pickup_slot,
    staff_login,
)
from test_counter import close_till, open_till, sold
from test_rewards import buyer_id, capture, card_order, collect, return_unit

from tori.admin_csv import fingerprint
from tori.db import database_engine
from tori.main import app
from tori.models import AdminAuditEvent, Brand, Product, ProductPhoto, Store, TradeIn
from tori.orders import expire_due
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]


def create_listing(client: TestClient, payload: dict[str, Any]) -> HTTPResponse:
    return client.post(
        "/api/admin/pre-owned", headers=cash_headers(uuid4().hex), json=payload
    )


def sample_payload(store_id: int, **overrides: Any) -> dict[str, Any]:
    return {
        "store_id": store_id,
        "category": "city",
        "name_vi": "Giant Escape 2 cũ",
        "name_en": "Pre-owned Giant Escape 2",
        "description_vi": "Xe đã được xưởng kiểm tra kỹ.",
        "description_en": "Workshop-inspected pre-owned bike.",
        "size": "M",
        "colour": "Matte Black",
        "price_vnd": 7_500_000,
        "weight_grams": 11_500,
        "condition_grade": "good",
        "condition_vi": "Khung còn đẹp, phanh vừa thay má mới.",
        "condition_en": "Clean frame, brake pads replaced during check.",
        "inspection_checks": {
            "frame": "excellent",
            "brakes": "replaced",
            "drivetrain": "good",
            "wheels": "good",
            "tyres": "fair",
        },
        "frame_serial": "SN-TORI-40",
        "warranty_months": 6,
        "publish": False,
        **overrides,
    }


def add_listing_photo(slug: str) -> None:
    with Session(database_engine()) as db, db.begin():
        product_id = db.scalars(select(Product.id).where(Product.slug == slug)).one()
        db.add(
            ProductPhoto(product_id=product_id, position=0, alt_vi="Xe", alt_en="Bike")
        )


def publish_listing(admin: TestClient, row: dict[str, Any]) -> dict[str, Any]:
    add_listing_photo(row["slug"])
    published = admin.patch(
        f"/api/admin/pre-owned/{row['id']}",
        headers=headers,
        json={
            "revision": row["revision"],
            "product_revision": row["product_revision"],
            "lifecycle": "active",
        },
    )
    assert published.status_code == 200, published.text
    return dict(published.json())


def test_standalone_create_replays_per_admin(shop: Shop) -> None:
    _, admin, _, stores = shop
    path = "/api/admin/pre-owned"
    payload = sample_payload(stores[0])
    key = cash_headers(uuid4().hex)
    barrier = Barrier(2)

    def create() -> HTTPResponse:
        barrier.wait(timeout=5)
        return admin.post(path, headers=key, json=payload)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = (
            future.result(timeout=15)
            for future in [workers.submit(create), workers.submit(create)]
        )
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert first.json()["on_hand"] == 1
    assert admin.post(path, headers=headers, json=payload).status_code == 422
    conflict = admin.post(path, headers=key, json={**payload, "name_en": "Different"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "idempotency_conflict"
    with TestClient(app, base_url=origin) as other:
        staff_login(other, None)
        separate = other.post(path, headers=key, json=payload)
        assert separate.status_code == 201
        assert separate.json()["id"] != first.json()["id"]


@pytest.mark.parametrize("ending", ["in_transit", "arrived", "returned"])
def test_restored_resale_belongs_to_receiving_store(shop: Shop, ending: str) -> None:
    buyer, admin, seed, stores = shop
    source, destination = stores[:2]
    credit = quoted_credit(seed, source, 2_000_000)
    intake = credit_purchase(buyer, seed, source, credit)
    capture(intake)
    collect_checked(admin, intake)
    created = create_listing(admin, sample_payload(source, trade_in_id=str(credit)))
    assert created.status_code == 201, created.text
    listing = publish_listing(admin, created.json())
    sku = listing["unit_code"]
    placed = buyer.post(
        "/api/orders",
        headers=cash_headers(uuid4().hex),
        json=pay_request(buyer, sku, 1, pickup_store_id=destination),
    )
    assert placed.status_code == 201, placed.text
    order = UUID(placed.json()["order_id"])
    capture(order)
    customer_path = f"/api/orders/{order}"
    detail = buyer.get(customer_path).json()
    transfer = f"/api/admin/orders/{order}/transfers/{detail['transfers'][0]['id']}"
    assert admin.post(f"{transfer}/dispatch", headers=headers).status_code == 200
    if ending != "in_transit":
        assert admin.post(f"{transfer}/receive", headers=headers).status_code == 200
    if ending == "returned":
        current = buyer.get(customer_path).json()
        booked = buyer.post(
            f"{customer_path}/appointments",
            headers=headers,
            json={"revision": current["revision"], "slot_id": pickup_slot(destination)},
        )
        assert booked.status_code == 200, booked.text
        collect(admin, order)
        assert return_unit(buyer, admin, order, 0) == 7_500_000
    else:
        current = buyer.get(customer_path).json()
        cancelled = buyer.post(
            f"{customer_path}/cancel",
            headers=cash_headers(uuid4().hex),
            json={"revision": current["revision"]},
        )
        assert cancelled.status_code == 200, cancelled.text
        if ending == "in_transit":
            assert admin.post(f"{transfer}/receive", headers=headers).status_code == 200

    path = "/api/admin/pre-owned"
    edit = f"{path}/{listing['id']}"
    [receipt] = buyer.get("/api/me/trade-ins").json()
    assert (receipt["received_order_id"], receipt["received_store_id"]) == (
        str(intake),
        source,
    )
    for store, allowed in ((source, False), (destination, True)):
        with TestClient(
            app, base_url=origin, client=(f"resale-{seed}-{store}", 5000)
        ) as staff:
            staff_login(staff, store)
            available = [
                row
                for row in staff.get(f"{path}?status=available").json()
                if row["id"] == listing["id"]
            ]
            assert len(available) == int(allowed)
            status = staff.patch(
                edit,
                headers=headers,
                json={
                    "revision": available[0]["revision"]
                    if allowed
                    else listing["revision"],
                    "warranty_months": 9,
                },
            )
            assert status.status_code == (200 if allowed else 404), status.text
            stock = staff.get(f"/api/admin/stock/{store}", params={"sku": sku}).json()
            assert sum(row["on_hand"] for row in stock) == int(allowed)
    shift = open_till(admin, source)
    checkout = {
        "locale": "en",
        "lines": [{"sku": sku, "quantity": 1}],
        "total_minor": 7_500_000,
        "received_minor": 7_500_000,
    }
    refused = admin.post(
        f"/api/admin/counter/{source}/sales",
        headers=cash_headers(uuid4().hex),
        json=checkout,
    )
    assert refused.status_code == 409, refused.text
    close_till(admin, source, shift, 500_000)
    shift = open_till(admin, destination)
    sold(admin, destination, checkout)
    close_till(admin, destination, shift, 8_000_000)


@pytest.mark.parametrize("paid", [True, False])
def test_both_editors_use_sale_not_order_history_to_republish(
    shop: Shop, paid: bool
) -> None:
    buyer, admin, _, stores = shop
    store = stores[0]
    created = create_listing(admin, sample_payload(store))
    assert created.status_code == 201, created.text
    listing = publish_listing(admin, created.json())
    sku = listing["unit_code"]
    order = card_order(buyer, sku, store)
    if paid:
        capture(order)
        collect(admin, order)
    else:
        test_checkout.make_overdue(order)
        assert expire_due(database_engine()) == 1
        stock_path = f"/api/admin/stock/{store}"
        [stock] = admin.get(stock_path, params={"sku": sku}).json()
        adjusted = admin.post(
            stock_path,
            headers=headers,
            json={
                "sku": sku,
                "lot": stock["lot"],
                "action": "adjust",
                "delta": -1,
                "revision": stock["revision"],
                "reason": "Count correction",
            },
        )
        assert adjusted.status_code == 200, adjusted.text

    path = f"/api/admin/pre-owned/{listing['id']}"
    archived = admin.patch(
        path,
        headers=headers,
        json={
            "revision": listing["revision"],
            "product_revision": listing["product_revision"],
            "lifecycle": "archived",
        },
    )
    assert archived.status_code == 200, archived.text
    row = archived.json()
    catalogue_path = f"/api/admin/products/{listing['slug']}"
    catalogue_edit = {
        "revision": row["product_revision"],
        "lifecycle": "active",
        "vi": {"name": row["name_vi"], "description": row["description_vi"]},
        "en": {"name": row["name_en"], "description": row["description_en"]},
    }
    if not paid:
        assert row["sold"] is False
    product = admin.patch(catalogue_path, headers=headers, json=catalogue_edit)
    assert product.status_code == (409 if paid else 200), product.text
    if paid:
        assert product.json()["detail"]["code"] == "pre_owned_sold"
    else:
        assert (
            admin.patch(
                catalogue_path,
                headers=headers,
                json={
                    **catalogue_edit,
                    "revision": row["product_revision"] + 1,
                    "lifecycle": "archived",
                },
            ).status_code
            == 200
        )
    resale = admin.patch(
        path,
        headers=headers,
        json={
            "revision": row["revision"],
            "product_revision": row["product_revision"] + (0 if paid else 2),
            "lifecycle": "active",
        },
    )
    assert resale.status_code == (409 if paid else 200), resale.text
    if paid:
        assert resale.json()["detail"]["code"] == "pre_owned_sold"


@pytest.mark.parametrize("tyres", [None, "", "unsafe"])
def test_pre_owned_draft_requires_a_valid_outcome_for_each_check(
    shop: Shop, tyres: str | None
) -> None:
    _, admin, _, stores = shop
    body = sample_payload(stores[0], price_vnd=None)
    if tyres is None:
        del body["inspection_checks"]["tyres"]
    else:
        body["inspection_checks"]["tyres"] = tyres
    response = create_listing(admin, body)
    assert response.status_code == 422, response.text


def test_staff_inspect_but_cannot_price_or_publish(shop: Shop) -> None:
    _, admin, sku, stores = shop
    path = "/api/admin/pre-owned"
    with TestClient(app, base_url=origin, client=(f"inspector-{sku}", 5000)) as staff:
        staff_login(staff, stores[0])
        for overrides in ({"publish": False}, {"publish": True, "price_vnd": None}):
            forbidden = staff.post(
                path, headers=headers, json=sample_payload(stores[0], **overrides)
            )
            assert forbidden.status_code == 403, forbidden.text
        draft = create_listing(
            staff,
            sample_payload(stores[0], publish=False, price_vnd=None),
        )
        assert draft.status_code == 201, draft.text
        row = draft.json()
        for changes in ({"price_vnd": 1_000}, {"lifecycle": "active"}):
            forbidden = staff.patch(
                f"{path}/{row['id']}",
                headers=headers,
                json={"revision": row["revision"], **changes},
            )
            assert forbidden.status_code == 403, forbidden.text
        inspected = staff.patch(
            f"{path}/{row['id']}",
            headers=headers,
            json={"revision": row["revision"], "warranty_months": 3},
        )
        assert inspected.status_code == 200, inspected.text
    assert admin.get(f"/api/bikes/{row['slug']}").status_code == 404


def test_admin_uses_catalogue_checks_for_pre_owned_price_and_publication(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    path = "/api/admin/pre-owned"
    premature = create_listing(admin, sample_payload(stores[0], publish=True))
    assert premature.status_code == 422, premature.text
    assert premature.json()["detail"] == {"code": "no_photo", "missing": ["photo"]}
    draft = create_listing(admin, sample_payload(stores[0], publish=False))
    assert draft.status_code == 201, draft.text
    row = draft.json()
    catalogue = f"/api/admin/products/{row['slug']}"
    edit = f"{path}/{row['id']}"
    revisions = {
        key: row[key] for key in ("revision", "product_revision", "sku_revision")
    }
    listing = admin.patch(
        edit, headers=headers, json={**revisions, "lifecycle": "active"}
    )
    assert listing.json()["detail"]["code"] == "no_photo"
    listing = admin.patch(
        catalogue,
        headers=headers,
        json={
            "revision": row["product_revision"],
            "lifecycle": "active",
            "without_photo": True,
            "vi": {"name": row["name_vi"], "description": row["description_vi"]},
            "en": {"name": row["name_en"], "description": row["description_en"]},
        },
    )
    assert listing.json()["detail"]["code"] == "no_photo"
    item = admin.get(f"{catalogue}/skus").json()["skus"][0]
    sku_path = f"{catalogue}/skus/{item['id']}"
    renamed = admin.patch(
        sku_path,
        headers=headers,
        json={"revision": item["revision"], "sku": "RENAMED-USED"},
    )
    assert renamed.status_code == 409, renamed.text
    price = admin.patch(
        edit, headers=headers, json={**revisions, "price_vnd": 2_000_000}
    )
    assert price.json()["detail"]["code"] == "big_price_change"
    price = admin.patch(
        edit,
        headers=headers,
        json={**revisions, "price_vnd": 2_000_000, "big_change": True},
    )
    assert price.status_code == 200, price.text
    current = price.json()
    add_listing_photo(row["slug"])
    retired = admin.patch(
        sku_path,
        headers=headers,
        json={"revision": current["sku_revision"], "archived": True},
    )
    assert retired.status_code == 200, retired.text
    current_sku = retired.json()["skus"][0]
    stale = admin.patch(
        edit,
        headers=headers,
        json={
            "revision": current["revision"],
            "sku_revision": current["sku_revision"],
            "price_vnd": 1_900_000,
        },
    )
    assert stale.json()["detail"]["code"] == "pre_owned_changed"
    revisions = {
        "revision": current["revision"],
        "product_revision": current["product_revision"],
        "sku_revision": current_sku["revision"],
    }
    missing = admin.patch(
        edit, headers=headers, json={**revisions, "lifecycle": "active"}
    )
    assert missing.json()["detail"] == {
        "code": "not_ready",
        "missing": ["sku", "price"],
    }
    unarchived = admin.patch(
        sku_path,
        headers=headers,
        json={"revision": current_sku["revision"], "archived": False},
    )
    assert unarchived.status_code == 200, unarchived.text
    revisions["sku_revision"] = unarchived.json()["skus"][0]["revision"]
    listing = admin.patch(
        edit, headers=headers, json={**revisions, "lifecycle": "active"}
    )
    assert listing.status_code == 200, listing.text
    assert buyer.get(f"/api/bikes/{row['slug']}").status_code == 200
    stale = admin.patch(
        edit,
        headers=headers,
        json={
            "revision": listing.json()["revision"],
            "product_revision": revisions["product_revision"],
            "lifecycle": "draft",
        },
    )
    assert stale.status_code == 409, stale.text


def quoted_trade_in(sku: str, store: int, credit_vnd: int = 2_000_000) -> UUID:
    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        row = TradeIn(
            user_id=buyer_id(sku),
            store_id=store,
            request_key=uuid4().hex,
            bike="Trek FX 2 (2023)",
            condition="Light scuffs on chainstay",
            status="quoted",
            credit_vnd=credit_vnd,
            requested_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        return row.id


def test_trade_in_to_pre_owned_resale_end_to_end(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    credit = quoted_trade_in(sku, stores[0])

    # Before the store collects the old bike, it cannot be listed for resale.
    unreceived = admin.post(
        "/api/admin/pre-owned",
        headers=headers,
        json=sample_payload(stores[0], trade_in_id=str(credit)),
    )
    assert unreceived.status_code == 409
    assert unreceived.json()["detail"]["code"] == "trade_in_not_received"
    assert all(
        row["id"] != str(credit)
        for row in admin.get("/api/admin/trade-ins?view=received").json()
    )

    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        trade_in_id=str(credit),
    )
    placed = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    collected = admin.post(
        f"/api/admin/orders/{order_id}/collect",
        headers=headers,
        json={"trade_in_confirmed": True},
    )
    assert collected.status_code == 200, collected.text

    received_rows = admin.get("/api/admin/trade-ins?view=received").json()
    match = next(row for row in received_rows if row["id"] == str(credit))
    assert match["received_order_id"] == str(order_id)
    assert match["received_store_id"] == stores[0]
    assert match["resale_code"] is None

    # Listing at the wrong store is refused.
    wrong_store = admin.post(
        "/api/admin/pre-owned",
        headers=headers,
        json=sample_payload(stores[1], trade_in_id=str(credit)),
    )
    assert wrong_store.status_code == 409
    assert wrong_store.json()["detail"]["code"] == "trade_in_wrong_store"

    created = admin.post(
        "/api/admin/pre-owned",
        headers=headers,
        json=sample_payload(stores[0], trade_in_id=str(credit)),
    )
    assert created.status_code == 201, created.text
    resale = created.json()
    assert resale["trade_in_id"] == str(credit)
    assert resale["available"] == 1
    assert resale["sold"] is False
    assert resale["unit_code"].startswith("TI-")
    for field in ("name_vi", "name_en", "condition_vi", "condition_en"):
        assert resale[field] == sample_payload(stores[0])[field]

    # The received trade-in list now points to the resale listing.
    updated_rows = admin.get("/api/admin/trade-ins?view=received").json()
    updated_match = next(row for row in updated_rows if row["id"] == str(credit))
    assert updated_match["resale_code"] == resale["unit_code"]
    assert updated_match["resale_slug"] == resale["slug"]

    # The same trade-in bike cannot be listed twice.
    duplicate = admin.post(
        "/api/admin/pre-owned",
        headers=headers,
        json=sample_payload(stores[0], trade_in_id=str(credit)),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "trade_in_already_listed"


def test_standalone_pre_owned_codes_permissions_and_guardrails(shop: Shop) -> None:
    buyer, admin, sku, stores = shop

    with TestClient(app, base_url=origin, client=(f"guest-{sku}", 5000)) as guest:
        assert guest.get("/api/admin/pre-owned").status_code == 403
    assert buyer.get("/api/admin/pre-owned").status_code == 403
    assert (
        buyer.post(
            "/api/admin/pre-owned",
            headers=headers,
            json=sample_payload(stores[0]),
        ).status_code
        == 403
    )

    # Auto-generated code without trade_in_id.
    auto_res = create_listing(admin, sample_payload(stores[0]))
    assert auto_res.status_code == 201, auto_res.text
    assert auto_res.json()["trade_in_id"] is None
    assert auto_res.json()["unit_code"].startswith("TI-")

    # Custom unique code, case-insensitively unique.
    custom_res = create_listing(
        admin, sample_payload(stores[0], unit_code="USED-26-001")
    )
    assert custom_res.status_code == 201, custom_res.text
    custom = custom_res.json()
    assert custom["unit_code"] == "USED-26-001"

    clash = create_listing(admin, sample_payload(stores[0], unit_code="used-26-001"))
    assert clash.status_code == 409
    assert clash.json()["detail"]["code"] == "sku_taken"

    # Store scoping: staff of store B cannot view, create, or edit store A listings.
    with (
        TestClient(app, base_url=origin, client=(f"staff-b-{sku}", 5000)) as staff_b,
        TestClient(app, base_url=origin, client=(f"staff-a-{sku}", 5000)) as staff_a,
    ):
        staff_login(staff_b, stores[1])
        staff_login(staff_a, stores[0])

        assert all(
            row["store_id"] == stores[1]
            for row in staff_b.get("/api/admin/pre-owned").json()
        )
        assert (
            staff_b.post(
                "/api/admin/pre-owned",
                headers=headers,
                json=sample_payload(stores[0]),
            ).status_code
            == 404
        )
        assert (
            staff_b.patch(
                f"/api/admin/pre-owned/{custom['id']}",
                headers=headers,
                json={"revision": custom["revision"], "price_vnd": 7_000_000},
            ).status_code
            == 404
        )
        assert any(
            row["id"] == custom["id"]
            for row in staff_a.get("/api/admin/pre-owned").json()
        )

    # 1-of-1 guardrails: cannot add a second SKU or raise/transfer stock beyond 1.
    prod = admin.get(f"/api/admin/products/{custom['slug']}").json()
    second_sku = admin.post(
        f"/api/admin/products/{custom['slug']}/skus",
        headers=headers,
        json={
            "revision": prod["revision"],
            "sku": "USED-26-001-B",
            "size": "L",
            "colour": "Blue",
            "price_vnd": 7_500_000,
        },
    )
    assert second_sku.status_code == 409
    assert second_sku.json()["detail"]["code"] == "pre_owned_single_unit"

    lots = admin.get(f"/api/admin/stock/{stores[0]}?sku=USED-26-001").json()
    assert len(lots) == 1
    more_stock = admin.post(
        f"/api/admin/stock/{stores[0]}",
        headers=headers,
        json={
            "sku": "USED-26-001",
            "lot": lots[0]["lot"],
            "action": "adjust",
            "delta": 1,
            "revision": lots[0]["revision"],
            "reason": "Count check",
        },
    )
    assert more_stock.status_code == 409
    assert more_stock.json()["detail"]["code"] == "pre_owned_single_unit"

    other_store_stock = admin.post(
        f"/api/admin/stock/{stores[1]}",
        headers=headers,
        json={
            "sku": "USED-26-001",
            "lot": "resale",
            "action": "receive",
            "delta": 1,
            "revision": 0,
            "reason": "Duplicate transfer",
        },
    )
    assert other_store_stock.status_code == 409
    assert other_store_stock.json()["detail"]["code"] == "pre_owned_single_unit"


@pytest.mark.parametrize("sold_unit", [False, True])
def test_downgrade_refuses_to_strip_pre_owned_metadata(
    shop: Shop, sold_unit: bool
) -> None:
    buyer, admin, _, stores = shop
    created = create_listing(admin, sample_payload(stores[0]))
    assert created.status_code == 201, created.text
    row = publish_listing(admin, created.json())
    if sold_unit:
        order_id = card_order(buyer, row["unit_code"], stores[0])
        capture(order_id)
        collect(admin, order_id)
        order = buyer.get(f"/api/orders/{order_id}")
        assert order.status_code == 200, order.text

    path = "/api/admin/pre-owned?status=" + ("sold" if sold_unit else "available")
    before = next(item for item in admin.get(path).json() if item["id"] == row["id"])
    assert before["on_hand"] == (0 if sold_unit else 1)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_pre_owned_bikes"
    )
    assert revision is not None
    with (
        database_engine().begin() as connection,
        Operations.context(MigrationContext.configure(connection)),
        pytest.raises(DBAPIError, match="Cannot downgrade with pre-owned bikes"),
        connection.begin_nested(),
    ):
        revision.module.downgrade()

    after = next(item for item in admin.get(path).json() if item["id"] == row["id"])
    assert after == before
    if sold_unit:
        after_order = buyer.get(f"/api/orders/{order_id}")
        assert after_order.status_code == 200, after_order.text
        assert {
            key: value
            for key, value in after_order.json().items()
            if key != "server_time"
        } == {key: value for key, value in order.json().items() if key != "server_time"}


def test_public_catalogue_search_detail_and_single_unit_purchase(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    created = create_listing(
        admin,
        sample_payload(
            stores[0],
            unit_code="TORI-USED-42",
            condition_grade="like_new",
            warranty_months=9,
        ),
    )
    assert created.status_code == 201, created.text
    resale = created.json()
    slug = resale["slug"]
    resale = publish_listing(admin, resale)

    only_used = buyer.get("/api/bikes?pre_owned=true").json()
    assert any(card["slug"] == slug for card in only_used)
    assert all(card["pre_owned"] is not None for card in only_used)

    only_new = buyer.get("/api/bikes?pre_owned=false").json()
    assert all(card["slug"] != slug and card["pre_owned"] is None for card in only_new)

    by_code = buyer.get("/api/bikes?q=TORI-USED-42").json()
    assert [card["slug"] for card in by_code] == [slug]
    assert by_code[0]["pre_owned"]["unit_code"] == "TORI-USED-42"

    detail_vi = buyer.get(f"/api/bikes/{slug}?locale=vi").json()
    assert (
        detail_vi["pre_owned"]["condition"] == sample_payload(stores[0])["condition_vi"]
    )
    assert detail_vi["pre_owned"]["condition_grade"] == "like_new"
    assert detail_vi["pre_owned"]["warranty_months"] == 9
    assert detail_vi["pre_owned"]["frame_serial"] == "SN-TORI-40"
    assert detail_vi["pre_owned"]["inspection_checks"]["brakes"] == "replaced"

    detail_en = buyer.get(f"/api/bikes/{slug}?locale=en").json()
    assert (
        detail_en["pre_owned"]["condition"] == sample_payload(stores[0])["condition_en"]
    )

    # Buy the single unit.
    order_id = card_order(buyer, "TORI-USED-42", stores[0])
    capture(order_id)
    collect(admin, order_id)

    # Pre-owned bikes do not receive the new-bike first-year free service.
    assert buyer.get(f"/api/orders/{order_id}/first-service").json() == []

    # Second buyer cannot buy the sold unit.
    with TestClient(app, base_url=origin, client=(f"buyer2-{sku}", 5000)) as buyer2:
        sign_in(buyer2, email=f"buyer2-{sku}@example.test")
        cart = buyer2.get("/api/cart").json()
        blocked = buyer2.put(
            "/api/cart/lines/TORI-USED-42",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": 1,
            },
        )
        assert blocked.status_code == 409
        assert blocked.json()["detail"]["code"] == "stock_unavailable"

    sold_rows = admin.get("/api/admin/pre-owned?status=sold").json()
    sold = next(row for row in sold_rows if row["id"] == resale["id"])
    assert sold["sold"] is True
    assert sold["on_hand"] == 0
    assert sold["available"] == 0

    republish = admin.patch(
        f"/api/admin/pre-owned/{resale['id']}",
        headers=headers,
        json={
            "revision": sold["revision"],
            "product_revision": sold["product_revision"],
            "lifecycle": "active",
            "warranty_months": 8,
        },
    )
    assert republish.status_code == 200, republish.text


@pytest.mark.parametrize("after_sale", [False, True])
def test_stock_changes_cannot_duplicate_or_restock_a_sold_bike(
    shop: Shop, after_sale: bool
) -> None:
    buyer, admin, _, stores = shop
    store = stores[0]
    created = create_listing(admin, sample_payload(store))
    assert created.status_code == 201, created.text
    sku = created.json()["unit_code"]
    path = f"/api/admin/stock/{store}"
    with Session(database_engine()) as db:
        store_code = db.get_one(Store, store).code

    def stock() -> dict[str, Any]:
        (lot,) = admin.get(path, params={"sku": sku}).json()
        return dict(lot)

    def csv_refused(count: int, code: str) -> None:
        lot = stock()
        raw = encode(
            [
                {
                    "store": store_code,
                    "sku": sku,
                    "lot": lot["lot"],
                    "on_hand": str(count),
                    "revision": str(lot["revision"]),
                }
            ]
        )
        preview = post_file(admin, "stock/preview", raw).json()
        applied = post_file(admin, "stock/apply", raw, fingerprint(raw, "stock")).json()
        assert preview["errors"] == applied["errors"] == [{"row": 2, "code": code}]

    if not after_sale:
        csv_refused(5, "pre_owned_single_unit")
        assert stock()["on_hand"] == 1
        return
    publish_listing(admin, created.json())
    order_id = card_order(buyer, sku, store)
    capture(order_id)
    collect(admin, order_id)
    lot = stock()
    refused = admin.post(
        path,
        headers=headers,
        json={
            "sku": sku,
            "lot": lot["lot"],
            "action": "adjust",
            "delta": 1,
            "revision": lot["revision"],
            "reason": "Count check",
        },
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "pre_owned_return_required"
    csv_refused(1, "pre_owned_return_required")
    assert stock()["on_hand"] == 0

    assert return_unit(buyer, admin, order_id, 0) == 7_500_000
    assert stock()["on_hand"] == 1
    second_order = card_order(buyer, sku, store)
    assert second_order != order_id
    capture(second_order)
    assert stock()["on_hand"] == 0


def test_distinct_lots_cannot_both_receive_the_same_bike(shop: Shop) -> None:
    _, admin, _, stores = shop
    store = stores[0]
    created = create_listing(admin, sample_payload(store))
    assert created.status_code == 201, created.text
    sku = created.json()["unit_code"]
    path = f"/api/admin/stock/{store}"
    removed = admin.post(
        path,
        headers=headers,
        json={
            "sku": sku,
            "lot": "resale",
            "action": "adjust",
            "delta": -1,
            "revision": 1,
            "reason": "Count check",
        },
    )
    assert removed.status_code == 200, removed.text
    both = Barrier(2)

    def receive(lot: str) -> int:
        with TestClient(app, base_url=origin, client=(lot + sku, 5000)) as operator:
            staff_login(operator, store)
            both.wait(timeout=10)
            result = operator.post(
                path,
                headers=headers,
                json={
                    "sku": sku,
                    "lot": lot,
                    "action": "receive",
                    "delta": 1,
                    "revision": 0,
                    "reason": "Count check",
                },
            )
            if result.status_code == 409:
                assert result.json()["detail"]["code"] == "pre_owned_single_unit"
            return result.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(receive, ("lot-a", "lot-b"))) == [200, 409]
    lots = admin.get(path, params={"sku": sku}).json()
    assert sum(lot["on_hand"] for lot in lots) == 1


@pytest.mark.parametrize("at_counter", [False, True])
def test_pre_owned_sale_keeps_its_shop_warranty(shop: Shop, at_counter: bool) -> None:
    buyer, admin, _, stores = shop
    months = 0 if at_counter else 6
    if not at_counter:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                insert(Brand)
                .values(code="giant", name="Giant")
                .on_conflict_do_nothing()
            )
    created = create_listing(
        admin,
        sample_payload(
            stores[0],
            brand_code=None if at_counter else "giant",
            warranty_months=months,
        ),
    )
    assert created.status_code == 201, created.text
    listing = publish_listing(admin, created.json())
    (public_term,) = buyer.get(f"/api/products/{listing['slug']}/warranty").json()
    provenance = {
        "source_url": f"{origin}/bikes/{listing['slug']}",
        "read_on": (
            datetime.fromisoformat(listing["inspected_at"])
            .astimezone(local_time)
            .date()
            .isoformat()
        ),
        "source_kind": "shop",
    }
    assert {key: public_term[key] for key in provenance} == provenance
    if at_counter:
        shift = open_till(admin, stores[0])
        order_id = sold(
            admin,
            stores[0],
            {
                "locale": "en",
                "lines": [{"sku": listing["unit_code"], "quantity": 1}],
                "total_minor": 7_500_000,
                "received_minor": 7_500_000,
            },
        )
        close_till(admin, stores[0], shift, 8_000_000)
        path = f"/api/admin/orders/{order_id}/warranty"
    else:
        web_order = card_order(buyer, listing["unit_code"], stores[0])
        capture(web_order)
        collect(admin, web_order)
        path = f"/api/orders/{web_order}/warranty"

    edited = admin.patch(
        f"/api/admin/pre-owned/{listing['id']}",
        headers=headers,
        json={"revision": listing["revision"], "warranty_months": 12},
    )
    assert edited.status_code == 200, edited.text
    response = (admin if at_counter else buyer).get(path)
    assert response.status_code == 200, response.text
    (unit,) = response.json()
    assert unit["saved_with_order"] is True
    (term,) = unit["terms"]
    assert term["part"]["en"] == "Shop warranty"
    assert term["term"] == months
    assert {key: term[key] for key in provenance} == provenance
    assert (term["ends_on"] is None) == at_counter


def test_pre_owned_edit_optimistic_lock_and_audit(shop: Shop) -> None:
    _, admin, _, stores = shop
    mark = audit_mark()
    created = create_listing(admin, sample_payload(stores[0], unit_code="AUDIT-USED-1"))
    assert created.status_code == 201, created.text
    row = created.json()

    updated = admin.patch(
        f"/api/admin/pre-owned/{row['id']}",
        headers=headers,
        json={
            "revision": row["revision"],
            "price_vnd": 6_900_000,
            "sku_revision": row["sku_revision"],
            "condition_grade": "fair",
            "condition_vi": "Sơn xước nhẹ, xe vận hành ổn định.",
            "condition_en": "Minor paint scuffs, runs smoothly.",
            "frame_serial": None,
            "warranty_months": 3,
        },
    )
    assert updated.status_code == 200, updated.text
    saved = updated.json()
    assert saved["revision"] == 2
    assert saved["price_vnd"] == 6_900_000
    assert saved["condition_grade"] == "fair"
    assert saved["frame_serial"] is None
    assert saved["warranty_months"] == 3

    stale = admin.patch(
        f"/api/admin/pre-owned/{row['id']}",
        headers=headers,
        json={"revision": 1, "price_vnd": 5_000_000},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"] == {"code": "pre_owned_changed", "revision": 2}

    assert audit_actions(mark) >= {"pre_owned.create", "pre_owned.update"}
    with Session(database_engine()) as db:
        events = list(
            db.scalars(
                select(AdminAuditEvent)
                .where(
                    AdminAuditEvent.id > mark,
                    AdminAuditEvent.action.in_(
                        ("pre_owned.create", "pre_owned.update")
                    ),
                )
                .order_by(AdminAuditEvent.id)
            )
        )
    assert len(events) == 2
    assert events[0].changes and "unit_code" in events[0].changes
    assert events[1].changes and "price_vnd" in events[1].changes
