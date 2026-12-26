import os
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Bike,
    Brand,
    Inventory,
    Product,
    ProductCategory,
    ProductFinish,
    ProductTranslation,
    ProductVideo,
    Store,
    User,
    Variant,
    unverified_lot,
)
from tori.product_video import parse_poster_path, parse_video_source

origin = "https://tori.test"
headers = {"Origin": origin}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            (
                "youtube",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            ),
        ),
        (
            "https://youtu.be/dQw4w9WgXcQ",
            (
                "youtube",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            ),
        ),
        (
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
            (
                "youtube",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            ),
        ),
        (
            "https://m.youtube.com/shorts/dQw4w9WgXcQ",
            (
                "youtube",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            ),
        ),
        (
            "https://vimeo.com/123456789",
            (
                "vimeo",
                "https://vimeo.com/123456789",
                "https://player.vimeo.com/video/123456789?dnt=1",
            ),
        ),
        (
            "https://player.vimeo.com/video/987654",
            (
                "vimeo",
                "https://vimeo.com/987654",
                "https://player.vimeo.com/video/987654?dnt=1",
            ),
        ),
        (
            "/videos/maker-demo.mp4",
            ("self", "/videos/maker-demo.mp4", "/videos/maker-demo.mp4"),
        ),
        (
            "/videos/maker-demo.WEBM",
            ("self", "/videos/maker-demo.WEBM", "/videos/maker-demo.WEBM"),
        ),
    ],
)
def test_parse_video_source_valid(raw: str, expected: tuple[str, str, str]) -> None:
    assert parse_video_source(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "/videos/a.mp4\n",
        "/videos/a\x00b.mp4",
        "//evil.example/video.mp4",
        "/videos/../secret.mp4",
        "/videos/demo.mp4?x=1",
        "/videos/demo.mp4#t=1",
        "/videos/demo.avi",
        "http://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "javascript:alert(1)",
        "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com:8443/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:99999/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:abc/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:0/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:/watch?v=dQw4w9WgXcQ",
        "https://[invalid/watch?v=dQw4w9WgXcQ",
        "https://evil.example/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=short",
        "https://youtube.com/channel/UC1234567890",
        "https://youtube.com/embed/a/b",
        "https://vimeo.com/not-a-number",
        "https://player.vimeo.com/channels/12345",
        "https://vimeo.com/123/456",
    ],
)
def test_parse_video_source_rejects_invalid(raw: str) -> None:
    with pytest.raises(HTTPException) as exc:
        parse_video_source(raw)
    assert exc.value.status_code == 422


def test_parse_poster_path() -> None:
    assert parse_poster_path(None) is None
    assert parse_poster_path("   ") is None
    assert parse_poster_path("/photos/poster.webp") == "/photos/poster.webp"
    for bad in ("//evil.com/a.webp", "/../a.webp", "https://evil.com/a.webp", "/a?b=1"):
        with pytest.raises(HTTPException) as exc:
            parse_poster_path(bad)
        assert exc.value.status_code == 422


@dataclass
class ExtrasFixture:
    unique: str
    store_id: int
    cat_bike_a: str
    cat_bike_b: str
    cat_gear_a: str
    cat_gear_b: str
    bike_oos: str
    bike_near: str
    bike_far: str
    bike_archived: str
    bike_draft: str
    bike_zero: str
    bike_held: str
    bike_other_cat: str
    gear_oos: str
    gear_other_cat: str
    bike_oos_id: int
    gear_oos_id: int


def _create_product(
    db: Session,
    *,
    slug: str,
    kind: str,
    category: str,
    name: str,
    lifecycle: str,
    price_vnd: int | None,
    store_id: int,
    on_hand: int = 0,
    held: int = 0,
    archived_variant: bool = False,
) -> int:
    bike_id: int | None = None
    if kind == "bike":
        bike = Bike(slug=slug, category=category, demo=True)
        db.add(bike)
        db.flush()
        bike_id = bike.id
    product = Product(
        slug=slug,
        kind=kind,
        category=category,
        bike_id=bike_id,
        specs={},
        provenance={"brand": "TestBrand"},
        lifecycle=lifecycle,
    )
    db.add(product)
    db.flush()
    for locale in ("vi", "en"):
        db.add(
            ProductTranslation(
                product_id=product.id,
                locale=locale,
                name=f"{name} ({locale})",
                description="",
            )
        )
    if kind == "bike":
        db.add(ProductFinish(product_id=product.id, name="Black", paint_hex="#111111"))
        db.flush()
    variant = Variant(
        product_id=product.id,
        bike_id=bike_id,
        sku=f"SKU-{slug.upper()}-1",
        size="M" if kind == "bike" else None,
        finish="Black" if kind == "bike" else None,
        options={"size": "M", "finish": "Black"} if kind == "bike" else {},
        price_vnd=price_vnd,
        archived=archived_variant,
    )
    db.add(variant)
    db.flush()
    if on_hand > 0 or held > 0:
        db.add(
            Inventory(
                store_id=store_id,
                variant_id=variant.id,
                lot=unverified_lot,
                on_hand=on_hand,
                held=held,
            )
        )
    return product.id


def _sign_in(client: TestClient, unique: str, role: str) -> None:
    response = client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": f"{role}-{unique}@example.test", "password": "pw"},
    )
    assert response.status_code == 200, response.text


@pytest.fixture
def extras_workspace(monkeypatch: pytest.MonkeyPatch) -> Iterator[ExtrasFixture]:
    if "TORI_TEST_DATABASE_URL" not in os.environ:
        pytest.skip("Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL DB")
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex[:10]
    cat_bike_a = f"cb-a-{unique}"
    cat_bike_b = f"cb-b-{unique}"
    cat_gear_a = f"cg-a-{unique}"
    cat_gear_b = f"cg-b-{unique}"
    slugs = {
        "bike_oos": f"b-oos-{unique}",
        "bike_near": f"b-near-{unique}",
        "bike_far": f"b-far-{unique}",
        "bike_archived": f"b-arch-{unique}",
        "bike_draft": f"b-draft-{unique}",
        "bike_zero": f"b-zero-{unique}",
        "bike_held": f"b-held-{unique}",
        "bike_other_cat": f"b-other-{unique}",
        "gear_oos": f"g-oos-{unique}",
        "gear_other_cat": f"g-other-{unique}",
    }
    product_ids: list[int] = []
    user_emails = [
        f"{role}-{unique}@example.test" for role in ("admin", "staff", "customer")
    ]
    created_store = False
    with Session(database_engine()) as db, db.begin():
        store = db.scalar(select(Store).order_by(Store.id).limit(1))
        if store is None:
            store = Store(code=f"s-{unique}", name_vi="HN", name_en="Hanoi")
            db.add(store)
            db.flush()
            created_store = True
        store_id = store.id
        for code in (cat_bike_a, cat_bike_b, cat_gear_a, cat_gear_b):
            db.add(
                ProductCategory(code=code, name_vi=f"DM {code}", name_en=f"Cat {code}")
            )
        hashed = passwords.hash("pw")
        for role in ("admin", "staff", "customer"):
            db.add(
                User(
                    email=f"{role}-{unique}@example.test",
                    password_hash=hashed,
                    role=role,
                    store_id=store_id if role == "staff" else None,
                )
            )
        product_ids.append(
            bike_oos_id := _create_product(
                db,
                slug=slugs["bike_oos"],
                kind="bike",
                category=cat_bike_a,
                name="Bike OOS",
                lifecycle="active",
                price_vnd=10_000_000,
                store_id=store_id,
                on_hand=0,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_near"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Near",
                lifecycle="active",
                price_vnd=11_000_000,
                store_id=store_id,
                on_hand=3,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_far"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Far",
                lifecycle="active",
                price_vnd=25_000_000,
                store_id=store_id,
                on_hand=2,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_archived"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Archived",
                lifecycle="archived",
                price_vnd=10_100_000,
                store_id=store_id,
                on_hand=5,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_draft"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Draft",
                lifecycle="draft",
                price_vnd=10_200_000,
                store_id=store_id,
                on_hand=5,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_zero"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Zero",
                lifecycle="active",
                price_vnd=10_300_000,
                store_id=store_id,
                on_hand=0,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_held"],
                kind="bike",
                category=cat_bike_a,
                name="Bike Held",
                lifecycle="active",
                price_vnd=10_400_000,
                store_id=store_id,
                on_hand=2,
                held=2,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["bike_other_cat"],
                kind="bike",
                category=cat_bike_b,
                name="Bike Other Cat",
                lifecycle="active",
                price_vnd=10_500_000,
                store_id=store_id,
                on_hand=4,
            )
        )
        product_ids.append(
            gear_oos_id := _create_product(
                db,
                slug=slugs["gear_oos"],
                kind="helmet",
                category=cat_gear_a,
                name="Gear OOS",
                lifecycle="active",
                price_vnd=None,
                store_id=store_id,
                on_hand=0,
            )
        )
        product_ids.append(
            _create_product(
                db,
                slug=slugs["gear_other_cat"],
                kind="helmet",
                category=cat_gear_b,
                name="Gear Other Cat",
                lifecycle="active",
                price_vnd=1_200_000,
                store_id=store_id,
                on_hand=3,
            )
        )

    yield ExtrasFixture(
        unique=unique,
        store_id=store_id,
        cat_bike_a=cat_bike_a,
        cat_bike_b=cat_bike_b,
        cat_gear_a=cat_gear_a,
        cat_gear_b=cat_gear_b,
        bike_oos_id=bike_oos_id,
        gear_oos_id=gear_oos_id,
        **slugs,
    )

    with Session(database_engine()) as db, db.begin():
        variant_ids = list(
            db.scalars(select(Variant.id).where(Variant.product_id.in_(product_ids)))
        )
        db.execute(delete(Inventory).where(Inventory.variant_id.in_(variant_ids)))
        db.execute(delete(ProductVideo).where(ProductVideo.product_id.in_(product_ids)))
        db.execute(delete(Variant).where(Variant.product_id.in_(product_ids)))
        db.execute(
            delete(ProductFinish).where(ProductFinish.product_id.in_(product_ids))
        )
        db.execute(
            delete(ProductTranslation).where(
                ProductTranslation.product_id.in_(product_ids)
            )
        )
        bike_ids = list(
            db.scalars(select(Product.bike_id).where(Product.id.in_(product_ids)))
        )
        db.execute(delete(Product).where(Product.id.in_(product_ids)))
        db.execute(
            delete(Bike).where(
                Bike.id.in_([bid for bid in bike_ids if bid is not None])
            )
        )
        db.execute(
            delete(ProductCategory).where(
                ProductCategory.code.in_(
                    (cat_bike_a, cat_bike_b, cat_gear_a, cat_gear_b)
                )
            )
        )
        if created_store:
            db.execute(delete(Store).where(Store.id == store_id))
        db.execute(delete(User).where(User.email.in_(user_emails)))


def test_similar_products_filters_orders_and_scopes_by_kind(
    extras_workspace: ExtrasFixture,
) -> None:
    w = extras_workspace
    client = TestClient(app, base_url=origin)

    # Bikes stay strictly inside the same bike category, sorted by price closeness.
    vi_rows = client.get(f"/api/products/{w.bike_oos}/similar").json()
    assert [row["slug"] for row in vi_rows] == [w.bike_near, w.bike_far]
    assert all(row["available"] > 0 for row in vi_rows)
    assert all(
        row["slug"]
        not in {
            w.bike_archived,
            w.bike_draft,
            w.bike_zero,
            w.bike_held,
            w.bike_other_cat,
        }
        for row in vi_rows
    )

    # Respects limit & locale=en
    limited = client.get(
        f"/api/products/{w.bike_oos}/similar", params={"locale": "en", "limit": 1}
    ).json()
    assert [row["slug"] for row in limited] == [w.bike_near]
    assert limited[0]["name"] == "Bike Near (en)"

    # Gear also stays strictly inside its own category (no cross-category fallback).
    gear_rows = client.get(
        f"/api/products/{w.gear_oos}/similar", params={"limit": 12}
    ).json()
    assert gear_rows == []

    # Missing or archived source product -> 404.
    assert client.get(f"/api/products/missing-{w.unique}/similar").status_code == 404
    assert client.get(f"/api/products/{w.bike_archived}/similar").status_code == 404


def test_similar_products_follow_brand_rename_and_retirement(
    extras_workspace: ExtrasFixture,
) -> None:
    w = extras_workspace
    client = TestClient(app, base_url=origin)
    code = f"br-{w.unique}"

    def near_brand() -> str | None:
        rows = client.get(f"/api/products/{w.bike_oos}/similar").json()
        brand: str | None = next(r for r in rows if r["slug"] == w.bike_near)["brand"]
        return brand

    near = select(Product).where(Product.slug == w.bike_near)
    with Session(database_engine()) as db, db.begin():
        db.add(Brand(code=code, name=f"Old {w.unique}"))
        db.flush()
        db.scalars(near).one().brand_code = code
    try:
        with Session(database_engine()) as db, db.begin():
            db.get_one(Brand, code).name = f"New {w.unique}"
        assert near_brand() == f"New {w.unique}"

        with Session(database_engine()) as db, db.begin():
            db.get_one(Brand, code).retired = True
        assert near_brand() is None
    finally:
        with Session(database_engine()) as db, db.begin():
            db.scalars(near).one().brand_code = None
            db.flush()
            db.execute(delete(Brand).where(Brand.code == code))


def test_product_video_crud_guards_audit_and_public_projection(
    extras_workspace: ExtrasFixture,
) -> None:
    w = extras_workspace
    path = f"/api/admin/products/{w.bike_oos}/video"
    payload = {
        "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "title_vi": "Video giới thiệu",
        "title_en": "Launch film",
        "rights_record": "Official maker channel",
        "poster_path": "/photos/poster.webp",
    }

    # Unauthenticated -> 401 and no-store
    anon = TestClient(app, base_url=origin)
    res = anon.get(path)
    assert res.status_code == 401
    assert res.headers["cache-control"] == "no-store"

    # Customer & staff -> 403
    for role in ("customer", "staff"):
        c = TestClient(app, base_url=origin, client=(f"{role}-{w.unique}", 5000))
        _sign_in(c, w.unique, role)
        assert c.get(path).status_code == 403
        assert c.put(path, headers=headers, json=payload).status_code == 403
        assert c.delete(path, headers=headers).status_code == 403

    # Admin without Origin -> 403
    admin = TestClient(app, base_url=origin, client=(f"admin-{w.unique}", 5000))
    _sign_in(admin, w.unique, "admin")
    assert admin.put(path, json=payload).status_code == 403
    assert admin.delete(path).status_code == 403

    # Missing product -> 404
    assert admin.get(f"/api/admin/products/nope-{w.unique}/video").status_code == 404

    # Empty initially
    empty = admin.get(path)
    assert empty.status_code == 200 and empty.json() is None
    assert empty.headers["cache-control"] == "no-store"

    # Create YouTube video
    created = admin.put(path, headers=headers, json=payload)
    assert created.status_code == 200, created.text
    assert created.headers["cache-control"] == "no-store"
    body = created.json()
    assert body["provider"] == "youtube"
    assert (
        body["embed_url"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0"
    )
    assert body["revision"] == 1

    # Public API exposes localized video
    vi_detail = anon.get(f"/api/bikes/{w.bike_oos}", params={"locale": "vi"}).json()
    en_detail = anon.get(f"/api/products/{w.bike_oos}", params={"locale": "en"}).json()
    assert vi_detail["video"]["title"] == "Video giới thiệu"
    assert en_detail["video"]["title"] == "Launch film"
    assert en_detail["video"]["provider"] == "youtube"

    # Replace with Vimeo video (revision 1 -> 2, max 1 video enforced)
    missing_rev = admin.put(path, headers=headers, json=payload)
    assert missing_rev.status_code == 409 and missing_rev.json()["detail"] == {
        "code": "video_changed",
        "revision": 1,
    }
    stale = admin.put(path, headers=headers, json={**payload, "revision": 99})
    assert (
        stale.status_code == 409 and stale.json()["detail"]["code"] == "video_changed"
    )

    updated = admin.put(
        path,
        headers=headers,
        json={
            "source_url": "https://vimeo.com/123456789",
            "title_vi": "Video Vimeo",
            "title_en": "Vimeo clip",
            "rights_record": "Maker Vimeo",
            "poster_path": None,
            "revision": 1,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["provider"] == "vimeo"
    assert updated.json()["revision"] == 2
    assert (
        admin.get(path).json()["embed_url"]
        == "https://player.vimeo.com/video/123456789?dnt=1"
    )

    # Invalid URL and malformed port -> 422 (never 500)
    bad = admin.put(
        path, headers=headers, json={**payload, "source_url": "http://evil.test/x.mp4"}
    )
    assert bad.status_code == 422
    bad_port = admin.put(
        path,
        headers=headers,
        json={
            **payload,
            "source_url": "https://www.youtube.com:99999/watch?v=dQw4w9WgXcQ",
        },
    )
    assert bad_port.status_code == 422

    # Delete video -> 204, second delete -> 404, public video -> None
    deleted = admin.delete(path, headers=headers)
    assert deleted.status_code == 204
    assert deleted.headers["cache-control"] == "no-store"
    assert admin.delete(path, headers=headers).status_code == 404
    assert anon.get(f"/api/bikes/{w.bike_oos}").json()["video"] is None

    # Verify audit trail captured both actions
    with Session(database_engine()) as db:
        events = db.scalars(
            select(AdminAuditEvent)
            .where(
                AdminAuditEvent.subject_id == str(w.bike_oos_id),
                AdminAuditEvent.action.in_(("video.save", "video.delete")),
            )
            .order_by(AdminAuditEvent.id)
        ).all()
    assert [event.action for event in events] == [
        "video.save",
        "video.save",
        "video.delete",
    ]
    assert all(event.target for event in events)
    assert [(event.changes or {}).get("title_vi") for event in events] == [
        ["Video giới thiệu"],
        ["Video giới thiệu", "Video Vimeo"],
        ["Video Vimeo"],
    ]
    logged = admin.get("/api/admin/audit", params={"action": "video.save"}).json()
    newest = next(
        row for row in logged["entries"] if row["subject_id"] == str(w.bike_oos_id)
    )
    assert newest["target"]
    assert newest["changes"]["source_url"][1] == "https://vimeo.com/123456789"
    # A deletion keeps everything the video had.
    assert events[-1].changes is not None
    assert set(events[-1].changes) >= {"source_url", "title_vi", "rights_record"}
