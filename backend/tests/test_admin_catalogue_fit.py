import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tori.admin_catalogue_fit import hotspot_facts, size_rule_facts
from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Bike,
    Booking,
    Brand,
    Checkout,
    FitNotice,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OutboxJob,
    PartHotspot,
    Product,
    ProductFinish,
    ProductMedia,
    ProductTag,
    ProductTagLink,
    ProductTranslation,
    Quote,
    Service,
    SizeRule,
    Store,
    User,
    Variant,
    WorkshopDay,
)
from tori.real_catalogue import brand_slug

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"
headers = {"Origin": origin}


@dataclass
class FixtureData:
    unique: str
    bike_slug: str
    other_bike_slug: str
    part_slug: str
    bike_product_id: int
    other_bike_product_id: int
    part_product_id: int
    bike_variant_id: int
    bike_variant_id_2: int
    bike_variant_sku: str
    other_bike_variant_id: int
    part_variant_id: int
    part_sku: str
    service_code: str
    store_id: int


@pytest.fixture
def cat_workspace(monkeypatch: pytest.MonkeyPatch) -> Iterator[FixtureData]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex[:12]
    bike_slug = f"bike-{unique}"
    other_bike_slug = f"bike2-{unique}"
    part_slug = f"part-{unique}"
    service_code = f"svc-{unique}"

    with Session(database_engine()) as db:
        store = db.scalar(select(Store).order_by(Store.id).limit(1))
        assert store is not None
        bike = Bike(slug=bike_slug, category="city", published=True)
        other_bike = Bike(slug=other_bike_slug, category="road", published=False)
        db.add_all([bike, other_bike])
        db.flush()
        bike_product = Product(
            bike_id=bike.id,
            slug=bike_slug,
            kind="bike",
            category="city",
            lifecycle="active",
        )
        other_bike_product = Product(
            bike_id=other_bike.id,
            slug=other_bike_slug,
            kind="bike",
            category="road",
            lifecycle="draft",
        )
        part_product = Product(
            slug=part_slug,
            kind="part",
            category="city",
            lifecycle="active",
        )
        db.add_all([bike_product, other_bike_product, part_product])
        db.flush()
        db.add_all(
            [
                ProductTranslation(
                    product_id=bike_product.id,
                    locale="vi",
                    name=f"Xe {unique}",
                    description="",
                ),
                ProductTranslation(
                    product_id=bike_product.id,
                    locale="en",
                    name=f"Bike {unique}",
                    description="",
                ),
                ProductTranslation(
                    product_id=other_bike_product.id,
                    locale="vi",
                    name=f"Xe nhap {unique}",
                    description="",
                ),
                ProductTranslation(
                    product_id=part_product.id,
                    locale="vi",
                    name=f"Phu tung {unique}",
                    description="",
                ),
                ProductTranslation(
                    product_id=part_product.id,
                    locale="en",
                    name=f"Part {unique}",
                    description="",
                ),
                ProductFinish(product_id=bike_product.id, name="Black"),
                ProductFinish(product_id=bike_product.id, name="White"),
                ProductFinish(product_id=other_bike_product.id, name="Blue"),
            ]
        )
        db.flush()
        bike_var = Variant(
            product_id=bike_product.id,
            bike_id=bike.id,
            sku=f"SKU-B-{unique}-S",
            size="S",
            finish="Black",
            options={"size": "S", "finish": "Black"},
            price_vnd=12_000_000,
        )
        bike_var_2 = Variant(
            product_id=bike_product.id,
            bike_id=bike.id,
            sku=f"SKU-B-{unique}-M",
            size="M",
            finish="White",
            options={"size": "M", "finish": "White"},
            price_vnd=12_000_000,
        )
        other_var = Variant(
            product_id=other_bike_product.id,
            bike_id=other_bike.id,
            sku=f"SKU-B2-{unique}-M",
            size="M",
            finish="Blue",
            options={"size": "M", "finish": "Blue"},
            price_vnd=15_000_000,
        )
        part_var = Variant(
            product_id=part_product.id,
            sku=f"SKU-P-{unique}-1",
            options={},
            price_vnd=300_000,
        )
        db.add_all([bike_var, bike_var_2, other_var, part_var])
        db.flush()
        db.add_all(
            [
                Inventory(
                    store_id=store.id,
                    variant_id=bike_var.id,
                    lot=f"lot-b-{unique}",
                    on_hand=3,
                ),
                Inventory(
                    store_id=store.id,
                    variant_id=part_var.id,
                    lot=f"lot-p-{unique}",
                    on_hand=5,
                ),
                Service(
                    code=service_code,
                    name_vi="Lap phu kien",
                    name_en="Install part",
                    minutes=30,
                    price_vnd=100_000,
                    assessment=False,
                    active=True,
                ),
            ]
        )
        db.add_all(
            User(
                email=f"{unique}-{role}@example.test",
                password_hash=passwords.hash("test-password"),
                role=role,
                store_id=store.id if role == "staff" else None,
            )
            for role in ("admin", "staff", "customer")
        )
        db.commit()
        data = FixtureData(
            unique=unique,
            bike_slug=bike_slug,
            other_bike_slug=other_bike_slug,
            part_slug=part_slug,
            bike_product_id=bike_product.id,
            other_bike_product_id=other_bike_product.id,
            part_product_id=part_product.id,
            bike_variant_id=bike_var.id,
            bike_variant_id_2=bike_var_2.id,
            bike_variant_sku=bike_var.sku,
            other_bike_variant_id=other_var.id,
            part_variant_id=part_var.id,
            part_sku=part_var.sku,
            service_code=service_code,
            store_id=store.id,
        )
    try:
        yield data
    finally:
        with Session(database_engine()) as db:
            product_ids = [
                data.bike_product_id,
                data.other_bike_product_id,
                data.part_product_id,
            ]
            variant_ids = [
                data.bike_variant_id,
                data.bike_variant_id_2,
                data.other_bike_variant_id,
                data.part_variant_id,
            ]
            ev_ids = list(
                db.scalars(
                    select(HardwareFitEvidence.id).where(
                        HardwareFitEvidence.host_variant_id.in_(variant_ids)
                    )
                )
            )
            if ev_ids:
                db.execute(delete(FitNotice).where(FitNotice.evidence_id.in_(ev_ids)))
            db.execute(delete(Booking).where(Booking.service_code == service_code))
            db.execute(delete(OrderLine).where(OrderLine.variant_id.in_(variant_ids)))
            order_ids = list(
                db.scalars(select(Order.id).where(Order.request_key.startswith(unique)))
            )
            if order_ids:
                db.execute(
                    delete(OrderHistory).where(OrderHistory.order_id.in_(order_ids))
                )
                db.execute(delete(OutboxJob).where(OutboxJob.order_id.in_(order_ids)))
                db.execute(delete(Order).where(Order.id.in_(order_ids)))
            checkout_ids = list(
                db.scalars(
                    select(Quote.checkout_id).where(
                        Quote.checkout_id.in_(
                            select(Checkout.id).where(
                                Checkout.user_id.in_(
                                    select(User.id).where(User.email.startswith(unique))
                                )
                            )
                        )
                    )
                )
            )
            if checkout_ids:
                db.execute(delete(Quote).where(Quote.checkout_id.in_(checkout_ids)))
                db.execute(delete(Checkout).where(Checkout.id.in_(checkout_ids)))
            if ev_ids:
                db.execute(
                    delete(HardwareFitEvidence).where(
                        HardwareFitEvidence.id.in_(ev_ids)
                    )
                )
            db.execute(
                delete(PartHotspot).where(PartHotspot.variant_id.in_(variant_ids))
            )
            db.execute(delete(SizeRule).where(SizeRule.product_id.in_(product_ids)))
            db.execute(
                delete(ProductTagLink).where(ProductTagLink.product_id.in_(product_ids))
            )
            db.execute(
                delete(ProductMedia).where(ProductMedia.product_id.in_(product_ids))
            )
            db.execute(delete(Inventory).where(Inventory.variant_id.in_(variant_ids)))
            db.execute(delete(Variant).where(Variant.id.in_(variant_ids)))
            db.execute(delete(Product).where(Product.id.in_(product_ids)))
            db.execute(
                delete(Bike).where(
                    Bike.slug.in_([data.bike_slug, data.other_bike_slug])
                )
            )
            db.execute(delete(Brand).where(Brand.code.like(f"br-{unique}%")))
            db.execute(delete(ProductTag).where(ProductTag.code.like(f"tg-{unique}%")))
            db.execute(delete(Service).where(Service.code == service_code))
            db.execute(delete(User).where(User.email.startswith(unique)))
            db.commit()


def sign_in(client: TestClient, unique: str, role: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": f"{unique}-{role}@example.test", "password": "test-password"},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_brand_slug_normalizes_names() -> None:
    assert brand_slug("  Giant  Bicycles! ") == "giant-bicycles"
    assert brand_slug("!!!") == ""


def test_admin_guards_origin_and_no_store(cat_workspace: FixtureData) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    gets = [
        "/api/admin/brands",
        "/api/admin/tags",
        "/api/admin/size-rules",
        f"/api/admin/bikes/{w.bike_slug}/size-rules",
        f"/api/admin/bikes/{w.bike_slug}/hotspots",
        "/api/admin/fit-rules",
    ]
    writes: list[tuple[str, str, Any]] = [
        ("POST", "/api/admin/brands", {"code": f"br-{w.unique}", "name": "X"}),
        ("PATCH", f"/api/admin/brands/br-{w.unique}", {"name": "Y", "revision": 1}),
        ("POST", f"/api/admin/brands/br-{w.unique}/retire", None),
        ("POST", f"/api/admin/brands/br-{w.unique}/reactivate", None),
        ("DELETE", f"/api/admin/brands/br-{w.unique}", None),
        (
            "POST",
            "/api/admin/tags",
            {"code": f"tg-{w.unique}", "name_vi": "A", "name_en": "B"},
        ),
        (
            "PATCH",
            f"/api/admin/tags/tg-{w.unique}",
            {"name_vi": "C", "name_en": "D", "revision": 1},
        ),
        ("POST", f"/api/admin/tags/tg-{w.unique}/retire", None),
        ("POST", f"/api/admin/tags/tg-{w.unique}/reactivate", None),
        ("DELETE", f"/api/admin/tags/tg-{w.unique}", None),
        ("PUT", f"/api/admin/bikes/{w.bike_slug}/size-rules", {"rules": []}),
        (
            "POST",
            f"/api/admin/bikes/{w.bike_slug}/hotspots",
            {
                "variant_id": w.bike_variant_id,
                "vi": "Van",
                "en": "Valve",
                "interface": "valve",
            },
        ),
        (
            "PATCH",
            f"/api/admin/bikes/{w.bike_slug}/hotspots/1",
            {"vi": "Van", "en": "Valve", "interface": "valve"},
        ),
        ("DELETE", f"/api/admin/bikes/{w.bike_slug}/hotspots/1", None),
        ("POST", "/api/admin/fit-rules/1/withdraw", {"reason": "test"}),
    ]
    for path in gets:
        res = client.get(path)
        assert res.status_code in (401, 403), (path, res.status_code)
        assert res.headers["cache-control"] == "no-store"
    for method, path, body in writes:
        res = client.request(method, path, headers=headers, json=body)
        assert res.status_code in (401, 403), (method, path, res.status_code)
        assert res.headers["cache-control"] == "no-store"

    for role in ("customer", "staff"):
        sign_in(client, w.unique, role)
        for path in gets:
            res = client.get(path)
            assert res.status_code == 403, (role, path, res.status_code)
            assert res.headers["cache-control"] == "no-store"
        for method, path, body in writes:
            res = client.request(method, path, headers=headers, json=body)
            assert res.status_code == 403, (role, method, path, res.status_code)
            assert res.headers["cache-control"] == "no-store"

    sign_in(client, w.unique, "admin")
    for method, path, body in writes:
        res = client.request(method, path, json=body)
        assert res.status_code == 403, ("missing origin", method, path, res.status_code)


def test_an_old_brand_name_leads_to_the_new_one(cat_workspace: FixtureData) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")
    code = f"br-{w.unique}-old"
    first, second, third = (f"{word} {w.unique}" for word in ("Bell", "Ring", "Gong"))

    def now(name: str) -> str | None:
        answer = client.get("/api/catalogue/brand-name", params={"name": name})
        assert answer.status_code == 200, answer.text
        found: str | None = answer.json()
        return found

    def send(path: str = "", method: str = "POST", **body: Any) -> None:
        answer = client.request(
            method, f"/api/admin/brands{path}", headers=headers, json=body or None
        )
        assert answer.is_success, answer.text

    send(code=code, name=first)
    assert now(first) is None  # Nothing on sale carries it.
    with Session(database_engine()) as db:
        bike = db.scalars(select(Product).where(Product.slug == w.bike_slug)).one()
        assert bike.lifecycle == "active"
        before, bike.brand_code = bike.brand_code, code
        db.commit()
    try:
        assert now(first) == first
        send(f"/{code}", "PATCH", name=second, revision=1)
        send(f"/{code}", "PATCH", name=third, revision=2)
        assert now(first) == now(second) == now(third) == third
        assert now(f"Never {w.unique}") is None
        send(f"/{code}/retire")
        assert now(first) is None and now(third) is None
    finally:
        with Session(database_engine()) as db:
            row = db.scalars(select(Product).where(Product.slug == w.bike_slug)).one()
            row.brand_code = before
            db.flush()
            db.execute(delete(Brand).where(Brand.code == code))
            db.commit()


def test_brands_crud_retire_delete_and_product_assignment(
    cat_workspace: FixtureData, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")
    code = f"br-{w.unique}-a"
    code2 = f"br-{w.unique}-b"
    legacy_code = f"br-{w.unique}-leg"
    name = f"BrandA {w.unique}"
    renamed = f"BrandARenamed {w.unique}"

    # Create + duplicates + missing 404
    created = client.post(
        "/api/admin/brands", headers=headers, json={"code": code, "name": name}
    )
    assert created.status_code == 201, created.text
    assert created.headers["cache-control"] == "no-store"
    assert created.json()["product_count"] == 0
    assert (
        client.post(
            "/api/admin/brands",
            headers=headers,
            json={"code": code, "name": "Other " + w.unique},
        ).json()["detail"]["code"]
        == "brand_exists"
    )
    assert (
        client.post(
            "/api/admin/brands",
            headers=headers,
            json={"code": code2, "name": name.upper()},
        ).json()["detail"]["code"]
        == "brand_name_exists"
    )
    assert (
        client.patch(
            f"/api/admin/brands/br-{w.unique}-missing",
            headers=headers,
            json={"name": "Nope", "revision": 1},
        ).status_code
        == 404
    )

    created2 = client.post(
        "/api/admin/brands",
        headers=headers,
        json={"code": code2, "name": f"BrandB {w.unique}"},
    )
    assert created2.status_code == 201

    # Update + stale revision + duplicate name clash
    updated = client.patch(
        f"/api/admin/brands/{code}",
        headers=headers,
        json={"name": renamed, "revision": 1},
    )
    assert updated.status_code == 200 and updated.json()["revision"] == 2
    assert (
        client.patch(
            f"/api/admin/brands/{code}",
            headers=headers,
            json={"name": "Stale", "revision": 1},
        ).json()["detail"]["code"]
        == "brand_changed"
    )
    assert (
        client.patch(
            f"/api/admin/brands/{code}",
            headers=headers,
            json={"name": f"brandb {w.unique}", "revision": 2},
        ).json()["detail"]["code"]
        == "brand_name_exists"
    )

    # List brands
    listed = client.get("/api/admin/brands")
    assert listed.status_code == 200
    assert code in {row["code"] for row in listed.json()}

    # Give bike an initial legacy provenance brand before linking to Brand row
    with Session(database_engine()) as db, db.begin():
        bike_prod = db.get_one(Product, w.bike_product_id)
        bike_prod.provenance = {"brand": "OriginalMaker"}

    # Assign brand to product via PATCH /api/admin/products/{slug}
    copy = {"name": f"Xe {w.unique}", "description": ""}
    prod_path = f"/api/admin/products/{w.bike_slug}"
    assert (
        client.patch(
            prod_path,
            headers=headers,
            json={
                "revision": 1,
                "vi": copy,
                "en": copy,
                "brand_code": f"br-{w.unique}-nope",
            },
        ).status_code
        == 404
    )
    assigned = client.patch(
        prod_path,
        headers=headers,
        json={"revision": 1, "vi": copy, "en": copy, "brand_code": code},
    )
    assert assigned.status_code == 200 and assigned.json()["brand_code"] == code
    assert renamed in client.get("/api/catalogue/brands").json()
    bikes = client.get("/api/bikes", params={"limit": 100}).json()
    assert next(b for b in bikes if b["slug"] == w.bike_slug)["brand"] == renamed
    products = client.get("/api/products", params={"limit": 100}).json()
    assert next(p for p in products if p["slug"] == w.bike_slug)["brand"] == renamed
    assert client.get(f"/api/bikes/{w.bike_slug}").json()["brand"] == renamed
    assert client.get(f"/api/products/{w.bike_slug}").json()["brand"] == renamed

    # Rename again and confirm cards & detail both reflect new name (not OriginalMaker)
    renamed2 = f"BrandARenamed2 {w.unique}"
    assert (
        client.patch(
            f"/api/admin/brands/{code}",
            headers=headers,
            json={"name": renamed2, "revision": 2},
        ).status_code
        == 200
    )
    assert renamed2 in client.get("/api/catalogue/brands").json()
    assert renamed not in client.get("/api/catalogue/brands").json()
    bikes = client.get("/api/bikes", params={"limit": 100}).json()
    assert next(b for b in bikes if b["slug"] == w.bike_slug)["brand"] == renamed2
    assert client.get(f"/api/bikes/{w.bike_slug}").json()["brand"] == renamed2

    # Deleting in-use brand is blocked with 409 brand_in_use
    blocked = client.delete(f"/api/admin/brands/{code}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {"code": "brand_in_use", "product_count": 1}

    # Retire hides brand from public list, cards, and detail (never falls back to provenance)
    retired = client.post(f"/api/admin/brands/{code}/retire", headers=headers)
    assert retired.status_code == 200 and retired.json()["retired"] is True
    assert renamed2 not in client.get("/api/catalogue/brands").json()
    assert "OriginalMaker" not in client.get("/api/catalogue/brands").json()
    bikes = client.get("/api/bikes", params={"limit": 100}).json()
    assert next(b for b in bikes if b["slug"] == w.bike_slug)["brand"] is None
    assert client.get(f"/api/bikes/{w.bike_slug}").json()["brand"] is None
    assert client.get(f"/api/products/{w.bike_slug}").json()["brand"] is None
    # Unchanged retired brand stays allowed on product edit; newly assigning retired brand fails 409
    same = client.patch(
        prod_path,
        headers=headers,
        json={"revision": 2, "vi": copy, "en": copy, "brand_code": code},
    )
    assert same.status_code == 200
    assert (
        client.patch(
            f"/api/admin/products/{w.part_slug}",
            headers=headers,
            json={"revision": 1, "vi": copy, "en": copy, "brand_code": code},
        ).status_code
        == 409
    )

    # Reactivate restores visibility across all public endpoints
    reactivated = client.post(f"/api/admin/brands/{code}/reactivate", headers=headers)
    assert reactivated.status_code == 200 and reactivated.json()["retired"] is False
    assert renamed2 in client.get("/api/catalogue/brands").json()
    bikes = client.get("/api/bikes", params={"limit": 100}).json()
    assert next(b for b in bikes if b["slug"] == w.bike_slug)["brand"] == renamed2
    assert client.get(f"/api/bikes/{w.bike_slug}").json()["brand"] == renamed2

    # Clear brand_code -> now brand has 0 references and can be deleted
    cleared = client.patch(
        prod_path,
        headers=headers,
        json={"revision": 3, "vi": copy, "en": copy, "brand_code": None},
    )
    assert cleared.status_code == 200 and cleared.json()["brand_code"] is None
    deleted = client.delete(f"/api/admin/brands/{code}", headers=headers)
    assert deleted.status_code == 204 and deleted.headers["cache-control"] == "no-store"

    # Legacy provenance brand reference is trimmed publicly and blocks deletion
    legacy_name = f"LegacyBrand {w.unique}"
    with Session(database_engine()) as db, db.begin():
        part = db.get_one(Product, w.part_product_id)
        part.provenance = {"brand": f"  {legacy_name}  "}
    assert legacy_name in client.get("/api/catalogue/brands").json()
    products = client.get("/api/products", params={"limit": 100}).json()
    assert next(p for p in products if p["slug"] == w.part_slug)["brand"] == legacy_name
    assert client.get(f"/api/products/{w.part_slug}").json()["brand"] == legacy_name
    assert (
        client.post(
            "/api/admin/brands",
            headers=headers,
            json={"code": legacy_code, "name": legacy_name},
        ).status_code
        == 201
    )
    assert (
        client.delete(f"/api/admin/brands/{legacy_code}", headers=headers).json()[
            "detail"
        ]["code"]
        == "brand_in_use"
    )
    with Session(database_engine()) as db, db.begin():
        db.get_one(Product, w.part_product_id).provenance = {}
    assert (
        client.delete(f"/api/admin/brands/{legacy_code}", headers=headers).status_code
        == 204
    )

    # IntegrityError safety branches on create / update / delete
    orig_flush = Session.flush
    orig_scalar = Session.scalar

    def flush_update_conflict(self: Session, objects: Any = None) -> None:
        if any(isinstance(obj, Brand) for obj in self.dirty):
            raise IntegrityError("stmt", {}, Exception("conflict"))
        orig_flush(self, objects)

    def flush_delete_conflict(self: Session, objects: Any = None) -> None:
        if any(isinstance(obj, Brand) for obj in self.deleted):
            raise IntegrityError("stmt", {}, Exception("conflict"))
        orig_flush(self, objects)

    with monkeypatch.context() as patch:
        patch.setattr(Session, "flush", flush_update_conflict)
        res = client.patch(
            f"/api/admin/brands/{code2}",
            headers=headers,
            json={"name": f"Clash {w.unique}", "revision": 1},
        )
        assert (
            res.status_code == 409
            and res.json()["detail"]["code"] == "brand_name_exists"
        )

    with monkeypatch.context() as patch:
        patch.setattr(Session, "flush", flush_delete_conflict)
        res = client.delete(f"/api/admin/brands/{code2}", headers=headers)
        assert res.status_code == 409 and res.json()["detail"]["code"] == "brand_in_use"

    def scalar_conflict(self: Session, stmt: Any, *args: Any, **kwargs: Any) -> Any:
        if "INSERT INTO brands" in str(stmt):
            raise IntegrityError("stmt", {}, Exception("dup"))
        return orig_scalar(self, stmt, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Session, "scalar", scalar_conflict)
        res = client.post(
            "/api/admin/brands",
            headers=headers,
            json={"code": f"br-{w.unique}-ie", "name": f"BrandIE {w.unique}"},
        )
        assert (
            res.status_code == 409
            and res.json()["detail"]["code"] == "brand_name_exists"
        )

    assert (
        client.delete(f"/api/admin/brands/{code2}", headers=headers).status_code == 204
    )


def test_tags_crud_retire_delete_and_product_assignment(
    cat_workspace: FixtureData, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")
    code = f"tg-{w.unique}-a"
    code2 = f"tg-{w.unique}-b"
    created = client.post(
        "/api/admin/tags",
        headers=headers,
        json={"code": code, "name_vi": "Mới về", "name_en": "New arrival"},
    )
    assert created.status_code == 201 and created.json()["product_count"] == 0
    assert (
        client.post(
            "/api/admin/tags",
            headers=headers,
            json={"code": code, "name_vi": "Dup", "name_en": "Dup"},
        ).json()["detail"]["code"]
        == "tag_exists"
    )
    assert (
        client.patch(
            f"/api/admin/tags/tg-{w.unique}-nope",
            headers=headers,
            json={"name_vi": "A", "name_en": "B", "revision": 1},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/admin/tags",
            headers=headers,
            json={"code": code2, "name_vi": "Bán chạy", "name_en": "Best seller"},
        ).status_code
        == 201
    )

    updated = client.patch(
        f"/api/admin/tags/{code}",
        headers=headers,
        json={"name_vi": "Hàng mới", "name_en": "Fresh stock", "revision": 1},
    )
    assert updated.status_code == 200 and updated.json()["revision"] == 2
    assert (
        client.patch(
            f"/api/admin/tags/{code}",
            headers=headers,
            json={"name_vi": "Stale", "name_en": "Stale", "revision": 1},
        ).json()["detail"]["code"]
        == "tag_changed"
    )

    copy = {"name": f"Xe {w.unique}", "description": ""}
    prod_path = f"/api/admin/products/{w.bike_slug}"
    assert (
        client.patch(
            prod_path,
            headers=headers,
            json={
                "revision": 1,
                "vi": copy,
                "en": copy,
                "tags": [f"tg-{w.unique}-missing"],
            },
        ).status_code
        == 404
    )
    assigned = client.patch(
        prod_path,
        headers=headers,
        json={"revision": 1, "vi": copy, "en": copy, "tags": [code, code]},
    )
    assert assigned.status_code == 200 and assigned.json()["tags"] == [code]

    assert {"code": code, "name": "Hàng mới"} in client.get(
        "/api/catalogue/tags"
    ).json()
    assert {"code": code, "name": "Fresh stock"} in client.get(
        "/api/catalogue/tags", params={"locale": "en"}
    ).json()
    listed = {row["code"]: row for row in client.get("/api/admin/tags").json()}
    assert listed[code]["product_count"] == 1

    blocked = client.delete(f"/api/admin/tags/{code}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {"code": "tag_in_use", "product_count": 1}

    retired = client.post(f"/api/admin/tags/{code}/retire", headers=headers)
    assert retired.status_code == 200 and retired.json()["retired"] is True
    assert code not in {row["code"] for row in client.get("/api/catalogue/tags").json()}
    # Keeping existing retired tag allowed; assigning retired tag to another product fails 409
    assert (
        client.patch(
            prod_path,
            headers=headers,
            json={"revision": 2, "vi": copy, "en": copy, "tags": [code]},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/admin/products/{w.part_slug}",
            headers=headers,
            json={"revision": 1, "vi": copy, "en": copy, "tags": [code]},
        ).status_code
        == 409
    )

    reactivated = client.post(f"/api/admin/tags/{code}/reactivate", headers=headers)
    assert reactivated.status_code == 200 and reactivated.json()["retired"] is False
    assert code in {row["code"] for row in client.get("/api/catalogue/tags").json()}

    cleared = client.patch(
        prod_path,
        headers=headers,
        json={"revision": 3, "vi": copy, "en": copy, "tags": []},
    )
    assert cleared.status_code == 200 and cleared.json()["tags"] == []
    assert client.delete(f"/api/admin/tags/{code}", headers=headers).status_code == 204

    orig_flush = Session.flush

    def flush_conflict(self: Session, objects: Any = None) -> None:
        if any(isinstance(obj, ProductTag) for obj in self.deleted):
            raise IntegrityError("stmt", {}, Exception("fk"))
        orig_flush(self, objects)

    with monkeypatch.context() as patch:
        patch.setattr(Session, "flush", flush_conflict)
        res = client.delete(f"/api/admin/tags/{code2}", headers=headers)
        assert res.status_code == 409 and res.json()["detail"]["code"] == "tag_in_use"

    assert client.delete(f"/api/admin/tags/{code2}", headers=headers).status_code == 204


def test_size_rules_validation_persistence_and_order_safety(
    cat_workspace: FixtureData,
) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")

    def rule(
        size: str, lo: float, hi: float, url: str = "https://example.com/chart"
    ) -> dict[str, Any]:
        return {
            "size": size,
            "min_cm": lo,
            "max_cm": hi,
            "source_url": url,
            "chart_version": "2026-v1",
            "region": "US",
            "model_year": 2026,
            "verified_on": "2026-12-25",
        }

    # Non-bike product rejected; missing bike 404
    assert client.get(f"/api/admin/bikes/{w.part_slug}/size-rules").status_code == 422
    assert (
        client.get(f"/api/admin/bikes/no-such-{w.unique}/size-rules").status_code == 404
    )

    summaries = client.get("/api/admin/size-rules").json()
    match = next(row for row in summaries if row["slug"] == w.bike_slug)
    assert match["variant_sizes"] == ["M", "S"]
    assert match["rule_count"] == 0

    path = f"/api/admin/bikes/{w.bike_slug}/size-rules"
    for bad_rules, expected_code in [
        ([rule("S", 160, 170, "ftp://bad")], "invalid_source_url"),
        ([rule("S", 160, 170, "http://[x")], "invalid_source_url"),
        ([rule("S", 160, 170, "http://example.com:99999")], "invalid_source_url"),
        ([rule("S", 160, 170, "http://bad host/chart")], "invalid_source_url"),
        ([rule("S", 170, 160)], "invalid_size_bounds"),
        ([rule("XL", 160, 170)], "unknown_bike_size"),
        ([rule("S", 160, 170), rule("s", 170, 180)], "duplicate_size"),
        ([rule("S", 160, 172), rule("M", 170, 180)], "size_range_overlap"),
        ([rule("S", 160, 168), rule("M", 170, 180)], "size_range_gap"),
    ]:
        res = client.put(path, headers=headers, json={"rules": bad_rules})
        assert res.status_code == 422, (expected_code, res.text)
        assert res.json()["detail"]["code"] == expected_code
        if expected_code == "unknown_bike_size":
            assert res.json()["detail"]["allowed_sizes"] == ["M", "S"]

    # A height nobody typed is refused, whichever way it is left out
    for empty in ("", None):
        res = client.put(
            path,
            headers=headers,
            json={"rules": [{**rule("S", 160, 170), "max_cm": empty}]},
        )
        assert res.status_code == 422, res.text
    assert client.get(path).json()["rules"] == []

    # Record an existing order line referencing the bike variant
    with Session(database_engine()) as db, db.begin():
        admin_id = db.scalar(
            select(User.id).where(User.email == f"{w.unique}-admin@example.test")
        )
        assert admin_id is not None
        checkout = Checkout(user_id=admin_id, is_current=False)
        db.add(checkout)
        db.flush()
        quote = Quote(
            checkout_id=checkout.id,
            cart_revision=1,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            snapshot={},
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=admin_id,
            request_key=f"{w.unique}-sr",
            request_digest="dig",
            state="kept",
            deadline=datetime.now(UTC) + timedelta(days=1),
            currency="VND",
            total_minor=12_000_000,
            snapshot={},
        )
        db.add(order)
        db.flush()
        line = OrderLine(
            order_id=order.id,
            variant_id=w.bike_variant_id,
            sku=w.bike_variant_sku,
            name="Old Bike",
            size="S",
            finish="Black",
            options={"size": "S", "finish": "Black"},
            quantity=1,
            unit_minor=12_000_000,
        )
        db.add(line)
        db.flush()
        line_id = line.id

    # Save valid contiguous chart (passed unsorted and with lowercase valid size)
    saved = client.put(
        path,
        headers=headers,
        json={"rules": [rule("M", 170, 182), rule("s", 158, 170)]},
    )
    assert saved.status_code == 200, saved.text
    assert [r["size"] for r in saved.json()["rules"]] == ["S", "M"]
    assert client.get(path).json()["rules"] == saved.json()["rules"]

    # Public endpoint serves active bike rules and hides draft bike rules
    pub = client.get(f"/api/bikes/{w.bike_slug}/size-rules")
    assert pub.status_code == 200
    assert [r["size"] for r in pub.json()] == ["S", "M"]
    assert client.get(f"/api/bikes/{w.other_bike_slug}/size-rules").status_code == 404

    # Replace chart & verify existing variant and order line are untouched
    replaced = client.put(
        path,
        headers=headers,
        json={"rules": [rule("S", 155, 168), rule("M", 168, 180)]},
    )
    assert replaced.status_code == 200
    with Session(database_engine()) as db:
        variant = db.get_one(Variant, w.bike_variant_id)
        old_line = db.get_one(OrderLine, line_id)
        assert variant.revision == 1 and variant.size == "S"
        assert old_line.size == "S" and old_line.unit_minor == 12_000_000

    # Clearing rules works
    cleared = client.put(path, headers=headers, json={"rules": []})
    assert cleared.status_code == 200 and cleared.json()["rules"] == []


def test_hotspots_crud_validation_and_public_parts(cat_workspace: FixtureData) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")
    path = f"/api/admin/bikes/{w.bike_slug}/hotspots"

    # Initial GET returns variant/part/service options and empty hotspots
    initial = client.get(path)
    assert initial.status_code == 200
    assert initial.json()["hotspots"] == []
    assert w.part_sku in {p["sku"] for p in initial.json()["part_options"]}
    assert w.service_code in {s["code"] for s in initial.json()["service_options"]}

    # Validation failures
    assert (
        client.post(
            path,
            headers=headers,
            json={
                "variant_id": w.other_bike_variant_id,
                "vi": "Ghi đông",
                "en": "Handlebar",
                "interface": "handlebar_clamp",
            },
        ).json()["detail"]["code"]
        == "invalid_bike_variant"
    )
    assert (
        client.post(
            path,
            headers=headers,
            json={
                "variant_id": w.bike_variant_id,
                "media_id": 999_999,
                "vi": "Ghi đông",
                "en": "Handlebar",
                "interface": "handlebar_clamp",
            },
        ).json()["detail"]["code"]
        == "invalid_product_media"
    )
    # Without ProductMedia, creating a hotspot fails 422 and never mutates media or public bike page
    before_no_media = client.get(f"/api/bikes/{w.bike_slug}").json()
    missing_media = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id,
            "vi": "Ghi đông",
            "en": "Handlebar",
            "interface": "handlebar_clamp",
        },
    )
    assert missing_media.status_code == 422
    assert missing_media.json()["detail"]["code"] == "product_media_required"
    with Session(database_engine()) as db:
        assert (
            list(
                db.scalars(
                    select(ProductMedia).where(
                        ProductMedia.product_id == w.bike_product_id
                    )
                )
            )
            == []
        )
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == before_no_media

    # Unreviewed ProductMedia stays unapproved when creating/deleting a hotspot
    with Session(database_engine()) as db, db.begin():
        unreviewed_media = ProductMedia(
            product_id=w.bike_product_id,
            finish_name="White",
            version="unreviewed-1",
            poster_path=f"/cutouts/{w.bike_slug}.webp",
            angle_paths=[],
            rights_record="test",
            photo_reviewed_at=None,
            reviewed_at=None,
        )
        db.add(unreviewed_media)
        db.flush()
        unreviewed_id = unreviewed_media.id
    unrev_spot = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id_2,
            "vi": "Chân chống",
            "en": "Kickstand",
            "interface": "kickstand_mount",
            "reviewed": True,
        },
    )
    assert unrev_spot.status_code == 201, unrev_spot.text
    assert unrev_spot.json()["media_id"] == unreviewed_id
    with Session(database_engine()) as db:
        stored = db.get_one(ProductMedia, unreviewed_id)
        assert stored.photo_reviewed_at is None and stored.reviewed_at is None
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == before_no_media
    assert (
        client.delete(f"{path}/{unrev_spot.json()['id']}", headers=headers).status_code
        == 204
    )
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == before_no_media
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(ProductMedia).where(ProductMedia.id == unreviewed_id))

    # Add reviewed finish-specific media for Black only; White still has no media
    now = datetime.now(UTC)
    with Session(database_engine()) as db, db.begin():
        black_media = ProductMedia(
            product_id=w.bike_product_id,
            finish_name="Black",
            version="black-1",
            poster_path=f"/cutouts/{w.bike_slug}.webp",
            angle_paths=[],
            glb_path=f"/models/{w.bike_slug}.glb",
            rights_record="test",
            photo_reviewed_at=now,
            reviewed_at=now,
        )
        db.add(black_media)
        db.flush()
        black_media_id = black_media.id

    before_with_media = client.get(f"/api/bikes/{w.bike_slug}").json()
    by_sku = {v["sku"]: v for v in before_with_media["variants"]}
    assert by_sku[w.bike_variant_sku]["media"]["id"] == black_media_id
    white_sku = next(
        v["sku"] for v in before_with_media["variants"] if v["finish"] == "White"
    )
    assert by_sku[white_sku]["media"] is None

    # White cannot auto-select Black's media or pass Black's media_id explicitly
    white_missing = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id_2,
            "vi": "Ghi đông",
            "en": "Handlebar",
            "interface": "handlebar_clamp",
        },
    )
    assert white_missing.status_code == 422
    assert white_missing.json()["detail"]["code"] == "product_media_required"
    wrong_finish_media = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id_2,
            "media_id": black_media_id,
            "vi": "Ghi đông",
            "en": "Handlebar",
            "interface": "handlebar_clamp",
        },
    )
    assert wrong_finish_media.status_code == 422
    assert wrong_finish_media.json()["detail"]["code"] == "invalid_product_media"
    assert (
        client.post(
            path,
            headers=headers,
            json={
                "variant_id": w.bike_variant_id,
                "vi": "Ghi đông",
                "en": "Handlebar",
                "interface": "handlebar_clamp",
                "skus": [w.bike_variant_sku],
            },
        ).json()["detail"]["code"]
        == "unknown_part_sku"
    )
    assert (
        client.post(
            path,
            headers=headers,
            json={
                "variant_id": w.bike_variant_id,
                "vi": "Ghi đông",
                "en": "Handlebar",
                "interface": "handlebar_clamp",
                "services": ["no-such-service"],
            },
        ).json()["detail"]["code"]
        == "unknown_service_code"
    )

    # Create reviewed hotspot on Black using existing Black media (no glb_path field)
    created = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id,
            "vi": "Ghi đông",
            "en": "Handlebar",
            "interface": "handlebar_clamp",
            "position": [0.4, 0.9, 0.0],
            "dimension": "31.8 mm",
            "skus": [w.part_sku, w.part_sku],
            "services": [w.service_code],
            "reviewed": True,
        },
    )
    assert created.status_code == 201, created.text
    spot = created.json()
    assert spot["media_id"] == black_media_id
    assert spot["vi"] == "Ghi đông" and spot["en"] == "Handlebar"
    assert spot["skus"] == [w.part_sku] and spot["services"] == [w.service_code]
    assert spot["position"] == [0.4, 0.9, 0.0] and spot["reviewed"] is True
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == before_with_media

    # Appears on public /api/products/{slug}/parts
    public = client.get(
        f"/api/products/{w.bike_slug}/parts", params={"sku": w.bike_variant_sku}
    )
    assert public.status_code == 200
    assert len(public.json()) == 1 and public.json()[0]["vi"] == "Ghi đông"
    assert public.json()[0]["position"] == [0.4, 0.9, 0.0]

    # Create second hotspot reusing existing media (explicit media_id) as draft
    draft = client.post(
        path,
        headers=headers,
        json={
            "variant_id": w.bike_variant_id,
            "media_id": spot["media_id"],
            "vi": "Yên xe",
            "en": "Saddle",
            "interface": "seatpost_clamp",
            "reviewed": False,
        },
    )
    assert draft.status_code == 201 and draft.json()["reviewed"] is False
    # Draft does not appear publicly and public bike page stays unchanged
    assert (
        len(
            client.get(
                f"/api/products/{w.bike_slug}/parts", params={"sku": w.bike_variant_sku}
            ).json()
        )
        == 1
    )
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == before_with_media

    # Switching hotspot to White fails while White has no media
    blocked_switch = client.patch(
        f"{path}/{spot['id']}",
        headers=headers,
        json={
            "variant_id": w.bike_variant_id_2,
            "vi": "Tay lái mới",
            "en": "New bar",
            "interface": "handlebar_clamp",
            "reviewed": False,
            "sync_revision": False,
        },
    )
    assert blocked_switch.status_code == 422
    assert blocked_switch.json()["detail"]["code"] == "product_media_required"

    # Once White has its own reviewed media, switching works without altering public bike page
    with Session(database_engine()) as db, db.begin():
        white_media = ProductMedia(
            product_id=w.bike_product_id,
            finish_name="White",
            version="white-1",
            poster_path=f"/cutouts/{w.bike_slug}.webp",
            angle_paths=[],
            rights_record="test",
            photo_reviewed_at=now,
            reviewed_at=None,
        )
        db.add(white_media)
        db.flush()
        white_media_id = white_media.id
    after_white_media = client.get(f"/api/bikes/{w.bike_slug}").json()

    # Update: unreview first spot, change variant with media_id=None, sync_revision=False
    updated = client.patch(
        f"{path}/{spot['id']}",
        headers=headers,
        json={
            "variant_id": w.bike_variant_id_2,
            "vi": "Tay lái mới",
            "en": "New bar",
            "interface": "handlebar_clamp",
            "reviewed": False,
            "sync_revision": False,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["media_id"] == white_media_id
    assert updated.json()["vi"] == "Tay lái mới" and updated.json()["reviewed"] is False

    # Re-review spot
    reviewed_again = client.patch(
        f"{path}/{spot['id']}",
        headers=headers,
        json={
            "vi": "Tay lái đã duyệt",
            "en": "Approved bar",
            "interface": "handlebar_clamp",
            "reviewed": True,
            "sync_revision": True,
        },
    )
    assert (
        reviewed_again.status_code == 200 and reviewed_again.json()["reviewed"] is True
    )
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == after_white_media

    # Wrong bike hotspot returns 404
    assert (
        client.delete(
            f"/api/admin/bikes/{w.other_bike_slug}/hotspots/{spot['id']}",
            headers=headers,
        ).status_code
        == 404
    )
    assert client.get(path).json()["hotspots"]

    # Delete both hotspots and confirm public bike page stays identical
    assert client.delete(f"{path}/{spot['id']}", headers=headers).status_code == 204
    assert (
        client.delete(f"{path}/{draft.json()['id']}", headers=headers).status_code
        == 204
    )
    assert client.get(path).json()["hotspots"] == []
    assert client.get(f"/api/bikes/{w.bike_slug}").json() == after_white_media


def test_fit_evidence_list_filter_withdraw_and_audit_actions(
    cat_workspace: FixtureData,
) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")

    source = {
        "kind": "measurement",
        "reference": "Workshop caliper",
        "recorded_on": "2026-12-20",
    }
    with Session(database_engine()) as db, db.begin():
        ev_active = HardwareFitEvidence(
            host_variant_id=w.bike_variant_id,
            attachment_variant_id=w.part_variant_id,
            host_revision=1,
            attachment_revision=1,
            host_lot=f"lot-b-{w.unique}",
            attachment_lot=f"lot-p-{w.unique}",
            interface="handlebar_clamp",
            evidence={
                "dimensions": {
                    "kind": "clamp",
                    "diameter": {"value": "31.8", "unit": "mm"},
                    "minimum": {"value": "25.4", "unit": "mm"},
                    "maximum": {"value": "31.8", "unit": "mm"},
                },
                "host_source": source,
                "attachment_source": source,
                "installation_source": source,
            },
        )
        ev_other = HardwareFitEvidence(
            host_variant_id=w.bike_variant_id,
            attachment_variant_id=w.part_variant_id,
            host_revision=1,
            attachment_revision=1,
            host_lot=f"lot-b-{w.unique}",
            attachment_lot=f"lot-p-{w.unique}",
            interface="valve",
            evidence={
                "dimensions": {
                    "kind": "standard",
                    "host_standard": "presta",
                    "attachment_standard": "presta",
                },
                "host_source": source,
                "attachment_source": source,
                "installation_source": source,
            },
        )
        db.add_all([ev_active, ev_other])
        db.flush()
        ev_active_id = ev_active.id
        ev_other_id = ev_other.id

        admin_id = db.scalar(
            select(User.id).where(User.email == f"{w.unique}-admin@example.test")
        )
        assert admin_id is not None
        day = (datetime.now(UTC) + timedelta(days=3)).date()
        if db.get(WorkshopDay, (w.store_id, day)) is None:
            db.add(WorkshopDay(store_id=w.store_id, day=day, intervals=[[480, 1020]]))
            db.flush()
        checkout = Checkout(user_id=admin_id, is_current=False)
        db.add(checkout)
        db.flush()
        quote = Quote(
            checkout_id=checkout.id,
            cart_revision=1,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            snapshot={},
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=admin_id,
            request_key=f"{w.unique}-fit",
            request_digest="dig",
            state="kept",
            deadline=datetime.now(UTC) + timedelta(days=1),
            currency="VND",
            total_minor=12_000_000,
            snapshot={},
        )
        db.add(order)
        db.flush()
        start = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)
        db.add(
            Booking(
                id=uuid4(),
                order_id=order.id,
                service_code=w.service_code,
                service_revision=1,
                name="Install part",
                store_id=w.store_id,
                day=day,
                starts_at=start,
                ends_at=start + timedelta(minutes=30),
                state="booked",
                gross_minor=100_000,
                discount_minor=0,
                net_minor=100_000,
                fit_pin=str(ev_active_id),
                policy={},
            )
        )

    # Empty search branch
    empty = client.get("/api/admin/fit-rules", params={"search": f"none-{w.unique}"})
    assert empty.status_code == 200 and empty.json() == []
    assert empty.headers["cache-control"] == "no-store"

    active_list = client.get(
        "/api/admin/fit-rules",
        params={
            "status": "active",
            "interface": "handlebar_clamp",
            "search": w.bike_variant_sku,
            "locale": "en",
        },
    )
    assert active_list.status_code == 200
    assert [row["id"] for row in active_list.json()] == [ev_active_id]
    item = active_list.json()[0]
    assert item["verdict"] == "fits"
    assert item["affected_order_count"] == 1
    assert item["host_name"] == f"Bike {w.unique}"

    # Withdraw active evidence via existing endpoint
    reason = f"Lot tolerance issue {w.unique}"
    withdrawn = client.post(
        f"/api/admin/fit-rules/{ev_active_id}/withdraw",
        headers=headers,
        json={"reason": reason},
    )
    assert withdrawn.status_code == 200
    assert withdrawn.headers["cache-control"] == "no-store"

    after = client.get(
        "/api/admin/fit-rules",
        params={"status": "withdrawn", "search": w.bike_variant_sku},
    )
    assert after.status_code == 200
    row = next(r for r in after.json() if r["id"] == ev_active_id)
    assert row["withdrawn_at"] is not None
    assert row["withdrawal_reason"] == reason
    assert row["verdict"] == "unknown"

    # Confirm other evidence remains active
    still_active = client.get(
        "/api/admin/fit-rules",
        params={"status": "active", "interface": "valve", "search": w.bike_variant_sku},
    ).json()
    assert [r["id"] for r in still_active] == [ev_other_id]

    # Verify audit filter accepts all new actions including fit.withdraw
    audit = client.get("/api/admin/audit", params={"action": "fit.withdraw"})
    assert audit.status_code == 200
    assert any(
        entry["subject_id"] == str(ev_active_id) for entry in audit.json()["entries"]
    )
    for action in (
        "brand.create",
        "brand.update",
        "brand.retire",
        "brand.reactivate",
        "brand.delete",
        "tag.create",
        "tag.update",
        "tag.retire",
        "tag.reactivate",
        "tag.delete",
        "size_rule.save",
        "hotspot.create",
        "hotspot.update",
        "hotspot.delete",
    ):
        assert (
            client.get("/api/admin/audit", params={"action": action}).status_code == 200
        )


def test_the_change_log_names_brand_tag_size_and_hotspot_changes(
    cat_workspace: FixtureData,
) -> None:
    w = cat_workspace
    client = TestClient(app, base_url=origin, client=(w.unique, 5000))
    sign_in(client, w.unique, "admin")
    brand, tag = f"br-{w.unique}-log", f"tg-{w.unique}-log"
    bike = f"/api/admin/bikes/{w.bike_slug}"

    def send(method: str, path: str, data: Any = None) -> Any:
        answer = client.request(method, path, headers=headers, json=data)
        assert answer.is_success, answer.text
        return answer.json() if answer.content else None

    def last(action: str, **facts: Any) -> Any:
        params: dict[str, str | int] = {"action": action, "limit": 1}
        entry = client.get("/api/admin/audit", params=params).json()["entries"][0]
        assert entry["changes"] == facts
        return entry["target"]

    old, new = f"Old {w.unique}", f"New {w.unique}"
    send("POST", "/api/admin/brands", {"code": brand, "name": old})
    assert last("brand.create", name=[old]) == {"vi": old, "en": old}
    send("PATCH", f"/api/admin/brands/{brand}", {"name": new, "revision": 1})
    assert last("brand.update", name=[old, new])["vi"] == old
    send("POST", "/api/admin/tags", {"code": tag, "name_vi": "Nhẹ", "name_en": "Light"})
    assert last("tag.create", name_vi=["Nhẹ"], name_en=["Light"])["en"] == "Light"

    shown = send("GET", f"/api/admin/products/{w.bike_slug}")
    copy = {
        language: {key: text[key] for key in ("name", "description")}
        for language, text in shown["translations"].items()
    }
    edit = {"revision": shown["revision"], "vi": copy["vi"], "en": copy["en"]}
    edit |= {"brand_code": brand, "tags": [tag]}
    send("PATCH", f"/api/admin/products/{w.bike_slug}", edit)
    names = {"vi": "Nhẹ", "en": "Light"}
    last("product.edit", brand=[None, new], tags=[None, names])
    edit |= {"revision": edit["revision"] + 1, "brand_code": None, "tags": []}
    send("PATCH", f"/api/admin/products/{w.bike_slug}", edit)
    last("product.edit", brand=[new, None], tags=[names, None])

    for kind, code in (("brand", brand), ("tag", tag)):
        send("POST", f"/api/admin/{kind}s/{code}/retire")
        last(f"{kind}.retire", retired=[False, True])
        send("POST", f"/api/admin/{kind}s/{code}/reactivate")
        last(f"{kind}.reactivate", retired=[True, False])
        send("DELETE", f"/api/admin/{kind}s/{code}")
    assert last("brand.delete", name=[new])["vi"] == new
    assert last("tag.delete", name_vi=["Nhẹ"], name_en=["Light"]) == names

    size = send("GET", f"{bike}/size-rules")["variant_sizes"][0]
    rule = {
        "size": size,
        "min_cm": 160,
        "max_cm": 172.5,
        "source_url": "https://example.test/chart",
        "chart_version": "v1",
        "region": "VN",
        "model_year": 2026,
        "verified_on": "2026-12-01",
    }
    send("PUT", f"{bike}/size-rules", {"rules": [rule]})
    chart = "v1, VN 2026, 2026-12-01, https://example.test/chart"
    sizes = [f"{size}: 160–172.5 cm"]
    last("size_rule.save", sizes=[None, sizes], chart=[None, [chart]])

    now = datetime.now(UTC)
    with Session(database_engine()) as db, db.begin():
        db.add(
            ProductMedia(
                product_id=w.bike_product_id,
                finish_name="Black",
                version="log-1",
                poster_path=f"/cutouts/{w.bike_slug}.webp",
                angle_paths=[],
                glb_path=f"/models/{w.bike_slug}.glb",
                rights_record="test",
                photo_reviewed_at=now,
                reviewed_at=now,
            )
        )
    point = {"vi": "Van", "en": "Valve", "interface": "valve"}
    made = send("POST", f"{bike}/hotspots", point | {"variant_id": w.bike_variant_id})
    at = f"{bike}/hotspots/{made['id']}"
    send("PATCH", at, point | {"dimension": "Presta", "reviewed": False})
    target = last("hotspot.update", dimension=[None, "Presta"], reviewed=[True, False])
    assert target["vi"].endswith("(Van)") and target["en"].endswith("(Valve)")
    send("DELETE", at)
    gone = client.get("/api/admin/audit", params={"action": "hotspot.delete"})
    entry = gone.json()["entries"][0]
    assert entry["target"] == target
    assert entry["changes"]["variant"] == [w.bike_variant_sku]


def test_the_change_log_tells_which_size_or_picture_changed(
    cat_workspace: FixtureData,
) -> None:
    w = cat_workspace
    with Session(database_engine()) as db:
        db.execute(delete(SizeRule).where(SizeRule.product_id == w.bike_product_id))
        rules = [
            SizeRule(
                product_id=w.bike_product_id,
                size=size,
                bounds={"min_cm": low, "max_cm": low + 9},
                source_url="https://example.test/chart",
                chart_version=chart,
                region="VN",
                model_year=2026,
                verified_on=datetime(2026, 12, 1, tzinfo=UTC).date(),
            )
            for size, low, chart in (
                ("S", 150, "v1"),
                ("M", 160, "v1"),
                ("L", 170, "v2"),
            )
        ]
        db.add_all(rules)
        db.flush()
        before = size_rule_facts(db, w.bike_product_id)
        rules[1].chart_version = "v2"
        db.flush()
        after = size_rule_facts(db, w.bike_product_id)
        assert before["sizes"] == after["sizes"]
        assert before["chart"][1].startswith("M: v1")
        assert after["chart"][1].startswith("M: v2")

        photos = [
            ProductMedia(
                product_id=w.bike_product_id,
                finish_name="Black",
                version=version,
                poster_path="/cutouts/same.webp",
                angle_paths=[],
                rights_record="test",
            )
            for version in ("log-1", "log-2")
        ]
        db.add_all(photos)
        db.flush()
        spot = PartHotspot(
            variant_id=w.bike_variant_id,
            revision=1,
            media_id=photos[0].id,
            details={"vi": "Van", "en": "Valve", "interface": "valve"}
            | {"skus": [], "services": []},
        )
        db.add(spot)
        db.flush()
        old = hotspot_facts(db, spot)
        spot.media_id = photos[1].id
        db.flush()
        assert old["model"] != hotspot_facts(db, spot)["model"]
