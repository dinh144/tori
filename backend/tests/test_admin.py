import json
import os
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from struct import pack, unpack
from typing import Any
from unicodedata import normalize
from uuid import UUID, uuid4
from zlib import compress, crc32

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from tori import admin, product_photos
from tori.admin_audit import audit_change
from tori.auth import passwords
from tori.db import database_engine
from tori.demo import catalogue_path
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Bike,
    Inventory,
    Product,
    ProductCategory,
    ProductFinish,
    ProductPhoto,
    Store,
    User,
    Variant,
)

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"


@pytest.fixture
def workspace(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str, str]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex
    slug = f"trek-precaliber-20-7-speed-{unique}"
    with Session(database_engine()) as db:
        stores = {store.code: store.id for store in db.scalars(select(Store))}
        bike = Bike(slug=slug, category="kids", published=False)
        db.add(bike)
        db.flush()
        # The legacy catalogue can already hold a product with no fit or media data.
        product = Product(bike_id=bike.id, slug=slug, kind="bike", category="kids")
        db.add(product)
        db.flush()
        db.add(ProductFinish(product_id=product.id, name=""))
        db.flush()
        variant = Variant(
            bike_id=bike.id,
            product_id=product.id,
            sku=slug,
            size="",
            finish="",
            options={"size": "", "finish": ""},
            price_vnd=7_900_000,
        )
        db.add(variant)
        db.flush()
        db.add_all(
            Inventory(store_id=stores[code], variant_id=variant.id, on_hand=stock)
            for code, stock in (("hcmc", 3), ("hanoi", 17))
        )
        db.add_all(
            User(
                email=f"{unique}-{role}@example.test",
                password_hash=passwords.hash("test-password"),
                role=role,
                store_id=stores["hanoi"] if role == "staff" else None,
            )
            for role in ("admin", "staff", "customer")
        )
        db.commit()
        bike_id, variant_id = bike.id, variant.id
    try:
        yield unique, f"/api/admin/products/{slug}", slug
    finally:
        with Session(database_engine()) as db:
            db.execute(
                delete(ProductPhoto).where(
                    ProductPhoto.product_id
                    == select(Product.id)
                    .where(Product.bike_id == bike_id)
                    .scalar_subquery()
                )
            )
            db.execute(delete(Inventory).where(Inventory.variant_id == variant_id))
            db.execute(delete(Variant).where(Variant.id == variant_id))
            db.execute(delete(Bike).where(Bike.id == bike_id))
            db.execute(delete(User).where(User.email.startswith(unique)))
            db.commit()


def sign_in(client: TestClient, unique: str, role: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": f"{unique}-{role}@example.test", "password": "test-password"},
        headers={"Origin": origin},
    )
    assert response.status_code == 200


def test_audit_filters_paging_and_atomic_append(
    workspace: tuple[str, str, str],
) -> None:
    unique, path, _ = workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    audit = "/api/admin/audit"
    headers = {"Origin": origin}
    sign_in(client, unique, "staff")
    assert client.get(audit).status_code == 403
    sign_in(client, unique, "admin")
    with Session(database_engine()) as db:
        actor = db.scalar(
            select(User.id).where(User.email == f"{unique}-admin@example.test")
        )
        assert actor is not None
        audit_change(db, actor, "discount.code")
        db.flush()
        db.rollback()
    params = {"actor_id": str(actor), "action": "product.edit", "limit": "1"}
    copy = {"name": "Private name", "description": "Private message"}
    for revision in (1, 2):
        body = {"revision": revision, "vi": copy, "en": copy}
        assert client.patch(path, json=body, headers=headers).status_code == 200
        assert client.patch(path, json=body, headers=headers).status_code == 409
    first = client.get(audit, params=params).json()
    assert len(first["entries"]) == 1 and first["next_before"] is not None
    second = client.get(audit, params={**params, "before": first["next_before"]}).json()
    assert len(second["entries"]) == 1 and second["next_before"] is None
    assert second["entries"][0]["id"] < first["entries"][0]["id"]
    assert first["entries"][0]["actor_id"] == str(actor)
    assert first["entries"][0]["actor_email"] == f"{unique}-admin@example.test"
    # The shop's own texts are named, and nothing that stayed the same is listed.
    assert first["entries"][0]["target"] == {"vi": "Private name", "en": "Private name"}
    assert first["entries"][0]["changes"] == {}
    assert "Private message" not in json.dumps(first)
    # A change without amounts stores SQL NULL, not the JSON value null.
    with Session(database_engine()) as db:
        empty = select(AdminAuditEvent.details.is_(None))
        assert list(db.scalars(empty.where(AdminAuditEvent.actor_id == actor))) == [
            True,
            True,
        ]
    by_email = {**params, "limit": "2", "actor_email": f" {unique}-ADMIN@example.test"}
    del by_email["actor_id"]
    found = client.get(audit, params=by_email).json()["entries"]
    assert [entry["actor_id"] for entry in found] == [str(actor)] * 2
    by_email["actor_email"] = f"{unique}-nobody@example.test"
    assert client.get(audit, params=by_email).json()["entries"] == []
    by_email["actor_email"] = "\x00"
    assert client.get(audit, params=by_email).status_code == 422
    assert not client.get(audit, params={**params, "action": "discount.code"}).json()[
        "entries"
    ]
    assert not client.get(
        audit, params={**params, "until": "2000-01-01T00:00:00Z"}
    ).json()["entries"]
    assert client.get(audit, params={**params, "since": "2000-01-01T00:00:00Z"}).json()[
        "entries"
    ]
    with (
        Session(database_engine()) as db,
        pytest.raises(DBAPIError, match="append-only"),
    ):
        db.execute(
            text("DELETE FROM admin_audit_events WHERE actor_id = :actor"),
            {"actor": actor},
        )


def test_audit_lists_an_action_from_a_newer_release(
    workspace: tuple[str, str, str],
) -> None:
    unique, _, _ = workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    sign_in(client, unique, "admin")
    with Session(database_engine()) as db, db.begin():
        actor = db.scalar(
            select(User.id).where(User.email == f"{unique}-admin@example.test")
        )
        assert actor is not None
        db.add(AdminAuditEvent(actor_id=actor, action="future.action"))
    listed = client.get("/api/admin/audit", params={"actor_id": str(actor)})
    assert listed.status_code == 200, listed.text
    assert [entry["action"] for entry in listed.json()["entries"]] == ["future.action"]
    # The filter still takes known actions only.
    refused = client.get("/api/admin/audit", params={"action": "future.action"})
    assert refused.status_code == 422


def test_category_rename_retire_and_keep_references(
    workspace: tuple[str, str, str],
) -> None:
    unique, path, _ = workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    categories = "/api/admin/categories"
    code = f"family-{unique}"
    names = {"name_vi": "Gia đình", "name_en": "Family"}
    body = {"code": code, **names}
    sign_in(client, unique, "staff")
    assert client.post(categories, headers=headers, json=body).status_code == 403
    sign_in(client, unique, "admin")
    assert client.post(categories, json=body).status_code == 403
    assert client.post(categories, headers=headers, json=body).status_code == 201
    assert client.post(categories, headers=headers, json=body).status_code == 409
    copy = {"name": unique, "description": ""}
    edit = {
        "revision": 1,
        "vi": copy,
        "en": copy,
        "lifecycle": "active",
        "without_photo": True,
        "category": code,
    }
    assert client.patch(path, headers=headers, json=edit).status_code == 200
    names = {"name_vi": "Cả nhà", "name_en": "Whole family"}
    assert (
        client.patch(f"{categories}/{code}", headers=headers, json=names).status_code
        == 200
    )
    public = "/api/catalogue/categories"
    assert {"code": code, "name": names["name_vi"]} in client.get(
        public, params={"kind": "bike"}
    ).json()
    assert {"code": code, "name": names["name_en"]} in client.get(
        public, params={"kind": "bike", "locale": "en"}
    ).json()
    result = client.get(
        "/api/admin/products", params={"category": code, "search": unique, "limit": 1}
    )
    assert len(result.json()) == 1 and result.json()[0]["name"] == unique
    assert (
        client.get(
            "/api/admin/products",
            params={"category": code, "search": unique, "limit": 1, "offset": 1},
        ).json()
        == []
    )
    assert client.post(f"{categories}/{code}/retire", headers=headers).json()["retired"]
    assert code not in {row["code"] for row in client.get(public).json()}
    assert client.get(path).json()["category"] == code
    with Session(database_engine()) as db, pytest.raises(IntegrityError):
        db.execute(delete(ProductCategory).where(ProductCategory.code == code))
    assert (
        client.patch(
            path, headers=headers, json={**edit, "revision": 2, "category": "kids"}
        ).status_code
        == 200
    )
    assert (
        client.patch(path, headers=headers, json={**edit, "revision": 3}).status_code
        == 409
    )


def test_product_search_ignores_accents(workspace: tuple[str, str, str]) -> None:
    unique, path, slug = workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    sign_in(client, unique, "admin")

    def found(term: str) -> bool:
        rows = client.get("/api/admin/products", params={"search": term})
        assert rows.status_code == 200, rows.text
        return slug in {row["slug"] for row in rows.json()}

    names = ("Xe đạp Đường phố", normalize("NFD", "Xe đạp Đường phố"), "XE DAP DUONG")
    for revision, name in enumerate(names, 1):
        copy = {"name": f"{name} {unique}", "description": ""}
        saved = client.patch(
            path,
            headers={"Origin": origin},
            json={"revision": revision, "vi": copy, "en": copy},
        )
        assert saved.status_code == 200, saved.text
        for typed in ("xe dap", "xe đạp", "XE ĐẠP", normalize("NFD", "xe đạp")):
            assert found(f"{typed} duong"), (name, typed)
        assert found(slug.upper())
        assert not found("xe_dap duong")


def png(width: int = 1, height: int = 1) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"Comment\x00private-metadata")
        + chunk(b"IDAT", compress((b"\x00" + bytes(width * 3)) * height))
        + chunk(b"IEND", b"")
    )


def test_photo_upload_validation_permissions_and_ordering(
    workspace: tuple[str, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unique, product_path, slug = workspace
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin, "Content-Type": "image/jpeg"}
    path = f"{product_path}/photos"
    alt = {"alt_vi": "Khung xe", "alt_en": "Frame"}
    sign_in(client, unique, "staff")
    assert (
        client.post(path, headers=headers, params=alt, content=png()).status_code == 403
    )
    sign_in(client, unique, "admin")
    assert client.post(path, params=alt, content=png()).status_code == 403
    assert (
        client.post(path, headers=headers, params=alt, content=b"<svg/>").status_code
        == 415
    )
    assert (
        client.post(
            path, headers=headers, params=alt, content=b"0" * (8 * 1024 * 1024 + 1)
        ).status_code
        == 413
    )
    if not (shutil.which("magick") or shutil.which("convert")):
        pytest.skip("The backend image does not have ImageMagick")
    assert (
        client.post(path, headers=headers, params=alt, content=png(4097)).status_code
        == 422
    )
    assert (
        client.post(path, headers=headers, params=alt, content=png()[:25]).status_code
        == 422
    )
    assert (
        client.post(
            path, headers=headers, params={**alt, "alt_en": " "}, content=png()
        ).status_code
        == 422
    )
    copy = {"name": "Test bike", "description": ""}
    assert (
        client.patch(
            product_path,
            headers={"Origin": origin},
            json={
                "revision": 1,
                "vi": copy,
                "en": copy,
                "lifecycle": "active",
                "without_photo": True,
            },
        ).status_code
        == 200
    )
    first, second = [
        client.post(
            path, headers=headers, params={**alt, "alt_en": text}, content=png()
        )
        for text in ("First", "Second")
    ]
    assert first.status_code == second.status_code == 201, (first.text, second.text)
    before, after = first.json(), second.json()
    original = client.get(before["url"])
    assert original.headers["Content-Type"] == "image/jpeg"
    assert (
        original.content.startswith(b"\xff\xd8\xff")
        and b"private-metadata" not in original.content
    )
    assert {entry.name for entry in tmp_path.iterdir()} == {
        f"{UUID(row['id'])}{end}"
        for row in (before, after)
        for end in (".jpg", "-320.webp", "-720.webp", "-1200.webp")
    }
    ids = [before["id"], after["id"]]
    reorder = {"previous": ids, "ids": ids[::-1]}
    assert (
        client.put(
            f"{path}/order", headers={"Origin": origin}, json=reorder
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"{path}/order", headers={"Origin": origin}, json=reorder
        ).status_code
        == 409
    )
    public = f"/api/products/{slug}"
    assert client.get(public, params={"locale": "en"}).json()["photos"] == [
        {"url": after["url"], "alt": "Second"},
        {"url": before["url"], "alt": "First"},
    ]
    listed = client.get("/api/bikes", params={"category": "kids"}).json()
    assert (
        next(row for row in listed if row["slug"] == slug)["poster_path"]
        == after["url"]
    )
    assert (
        client.patch(
            f"{path}/{before['id']}", headers={"Origin": origin}, json=alt
        ).status_code
        == 200
    )
    assert client.post(f"{path}/{after['id']}/retire", headers=headers).json()[
        "retired"
    ]
    assert client.get(public).json()["photos"] == [
        {"url": before["url"], "alt": alt["alt_vi"]}
    ]
    assert client.get(after["url"]).headers["Cache-Control"] == "private, no-store"
    assert client.get(before["url"]).content == original.content
    visitor = TestClient(app, base_url=origin)
    assert visitor.get(before["url"]).status_code == 200
    assert visitor.get(after["url"]).status_code == 404
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(select(Product).where(Product.slug == slug))
        assert product is not None
        product.lifecycle = "draft"
    assert visitor.get(before["url"]).status_code == 404
    assert client.get(before["url"]).status_code == 200
    assert client.get(path).status_code == 200
    for role, gallery_status in (("staff", 403), ("customer", 403)):
        viewer = TestClient(app, base_url=origin, client=(f"{unique}-{role}", 5000))
        sign_in(viewer, unique, role)
        assert viewer.get(path).status_code == gallery_status
        for photo in (before, after):
            assert viewer.get(photo["url"]).status_code == 404
            assert viewer.get(f"{photo['url']}/320.webp").status_code == 404


def test_photo_writes_are_admin_only_and_reject_other_formats(
    workspace: tuple[str, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unique, product_path, _ = workspace
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    alt = {"alt_vi": "Khung xe", "alt_en": "Frame"}
    photo = f"{product_path}/photos/{uuid4()}"
    category = "/api/admin/categories/kids"
    writes: list[tuple[str, str, Any]] = [
        ("POST", f"{product_path}/photos", None),
        ("PUT", f"{product_path}/photos/order", {"previous": [], "ids": []}),
        ("PATCH", photo, alt),
        ("POST", f"{photo}/retire", None),
        ("PATCH", category, {"name_vi": "Tên", "name_en": "Name"}),
        ("POST", f"{category}/retire", None),
    ]
    for status in (401, 403):
        if status == 403:
            sign_in(client, unique, "staff")
        for method, path, body in writes:
            response = client.request(
                method, path, headers=headers, params=alt, json=body
            )
            assert response.status_code == status, (method, path, response.text)
    sign_in(client, unique, "admin")
    for method, path, body in writes:
        response = client.request(method, path, params=alt, json=body)
        assert response.status_code == 403, (method, path, "no Origin")
    for content in (
        b"push graphic-context\nimage over 0,0 0,0 'label:@/etc/passwd'",
        b'<?xml version="1.0"?><image><read filename="/etc/passwd"/></image>',
        b"%PDF-1.7",
        b"%!PS-Adobe-3.0",
        b"https://example.test/photo.png",
        b"GIF89a",
    ):
        response = client.post(
            f"{product_path}/photos", headers=headers, params=alt, content=content
        )
        assert response.status_code == 415, content
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "path", ["/api/review-photos", "/api/support/photos", "/api/trade-in-photos"]
)
def test_private_photo_uploads_require_a_session_and_reject_non_images(
    workspace: tuple[str, str, str], path: str
) -> None:
    unique, _, _ = workspace
    with TestClient(app, base_url=origin, client=(unique, 5000)) as client:
        refused = client.post(path, headers={"Origin": origin}, content=png())
        assert refused.status_code == 401, refused.text
        sign_in(client, unique, "customer")
        assert client.post(path, content=png()).status_code == 403
        invalid = client.post(path, headers={"Origin": origin}, content=b"not an image")
        assert invalid.status_code == 415, invalid.text


@pytest.mark.skipif(
    not (shutil.which("magick") or shutil.which("convert")),
    reason="ImageMagick is not installed",
)
def test_largest_photo_is_accepted_and_failed_commit_leaves_nothing(
    workspace: tuple[str, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unique, product_path, _ = workspace
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    path = f"{product_path}/photos"
    alt = {"alt_vi": "Khung xe", "alt_en": "Frame"}
    sign_in(client, unique, "admin")

    def fail(_: Session) -> None:
        raise RuntimeError("commit failed")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail)
        with pytest.raises(RuntimeError, match="commit failed"):
            client.post(path, headers=headers, params=alt, content=png())
    assert not list(tmp_path.iterdir())
    assert client.get(path).json() == []
    with product_photos.decoder:
        busy = client.post(path, headers=headers, params=alt, content=png())
    assert busy.status_code == 503
    assert not list(tmp_path.iterdir())
    response = client.post(path, headers=headers, params=alt, content=png(4096, 4096))
    assert response.status_code == 201, response.text
    with monkeypatch.context() as patch:
        patch.setattr(product_photos, "max_uploads", 1)
        full = client.post(path, headers=headers, params=alt, content=png())
    assert full.status_code == 409
    stored = client.get(response.json()["url"])
    assert stored.headers["X-Content-Type-Options"] == "nosniff"
    start = stored.content.index(b"\xff\xc0")
    assert unpack(">HH", stored.content[start + 5 : start + 9]) == (2048, 2048)


@pytest.mark.skipif(
    not (shutil.which("magick") or shutil.which("convert")),
    reason="ImageMagick is not installed",
)
def test_photo_copies_are_made_for_earlier_uploads(
    workspace: tuple[str, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unique, product_path, slug = workspace
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    visitor = TestClient(app, base_url=origin)
    headers = {"Origin": origin}
    path = f"{product_path}/photos"
    alt = {"alt_vi": "Khung xe", "alt_en": "Frame"}
    sign_in(client, unique, "admin")
    row = client.post(path, headers=headers, params=alt, content=png(1000, 500)).json()
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(select(Product).where(Product.slug == slug))
        assert product is not None
        product.lifecycle = "active"

    def width_of(content: bytes) -> int:
        assert (content[:4], content[8:16]) == (b"RIFF", b"WEBPVP8 ")
        return int(unpack("<H", content[26:28])[0]) & 0x3FFF

    # A photo is never enlarged.
    for width, real in ((320, 320), (720, 720), (1200, 1000)):
        copy = visitor.get(f"{row['url']}/{width}.webp")
        assert copy.headers["Content-Type"] == "image/webp"
        assert copy.headers["Cache-Control"] == "public, max-age=300"
        assert copy.headers["X-Content-Type-Options"] == "nosniff"
        assert width_of(copy.content) == real
    assert visitor.get(f"{row['url']}/640.webp").status_code == 404
    assert visitor.get(f"{path}/{uuid4()}/320.webp").status_code == 404

    # A photo from before the copies: the first visitor makes them.
    copies = list(tmp_path.glob("*.webp"))
    assert len(copies) == 3
    for file in copies:
        file.unlink()
    small = f"{row['url']}/320.webp"
    with product_photos.decoder:
        busy = visitor.get(small)
    assert busy.headers["Content-Type"] == "image/jpeg"
    assert busy.headers["Cache-Control"] == "public, max-age=300"
    assert not list(tmp_path.glob("*.webp"))
    assert width_of(visitor.get(small).content) == 320
    assert {file.name for file in tmp_path.iterdir()} == {
        f"{row['id']}.jpg",
        *(file.name for file in copies),
    }
    # A file that no longer decodes is still answered as it is.
    for file in copies:
        file.unlink()
    (tmp_path / f"{row['id']}.jpg").write_bytes(b"\xff\xd8\xffbroken")
    assert visitor.get(small).headers["Content-Type"] == "image/jpeg"
    with monkeypatch.context() as patch:
        patch.setattr(product_photos, "reencode", pytest.fail)
        assert visitor.get(small).headers["Content-Type"] == "image/jpeg"

    client.post(f"{path}/{row['id']}/retire", headers=headers)
    assert visitor.get(small).status_code == 404
    assert client.get(small).headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize(
    "configured", ["", "photos", str(Path(__file__).resolve().parents[1] / "tests")]
)
def test_photo_storage_must_be_absolute_and_outside_the_code(
    configured: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", configured)
    with pytest.raises(HTTPException) as error:
        product_photos.storage_root()
    assert error.value.status_code == 503


def test_flat_backend_container_can_use_external_photo_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(product_photos, "__file__", "/app/tori/product_photos.py")
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    assert product_photos.storage_root() == tmp_path


def test_bike_maker_notes_are_sourced_localized_and_optional(
    workspace: tuple[str, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        admin, "database_time", lambda db: datetime(2026, 12, 27, 18, tzinfo=UTC)
    )
    unique, path, slug = workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    visitor = TestClient(app, base_url=origin)
    public = f"/api/bikes/{slug}"
    headers = {"Origin": origin}
    copy = {"name": "Test bike", "description": ""}
    body = {
        "revision": 1,
        "vi": copy,
        "en": copy,
        "lifecycle": "active",
        "without_photo": True,
    }
    box = {
        "vi": "Nội dung thử nghiệm trong hộp",
        "en": "Fixture box contents",
        "source_url": "https://maker.example.test/model/manual",
        "accessed_on": "2026-12-28",
    }
    assembly = {**box, "vi": "", "en": "Fixture assembly notes"}
    sign_in(client, unique, "staff")
    assert (
        client.patch(
            path, json={**body, "box_contents": box}, headers=headers
        ).status_code
        == 403
    )
    sign_in(client, unique, "admin")
    assert client.get(path).json()["box_contents"] is None
    for invalid in (
        {"en": box["en"]},
        {**box, "source_url": "javascript:alert(1)"},
        {**box, "accessed_on": "not a date"},
        {**box, "accessed_on": 0},
        {**box, "accessed_on": "0"},
        {**box, "vi": " ", "en": " "},
    ):
        assert (
            client.patch(
                path, json={**body, "box_contents": invalid}, headers=headers
            ).status_code
            == 422
        )
    for field in ("box_contents", "assembly"):
        future = client.patch(
            path,
            json={**body, field: {**box, "accessed_on": "2026-12-29"}},
            headers=headers,
        )
        assert (
            future.status_code == 422
            and future.json()["detail"]["code"] == "maker_source_future"
        )
    saved = client.patch(
        path, json={**body, "box_contents": box, "assembly": assembly}, headers=headers
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["box_contents"] == box and saved.json()["assembly"] == assembly
    for locale in ("vi", "en"):
        row = visitor.get(public, params={"locale": locale}).json()
        source = {key: box[key] for key in ("source_url", "accessed_on")}
        assert row["box_contents"] == {**source, "text": box[locale]}
        assert row["assembly"] == (
            {**source, "text": assembly["en"]} if locale == "en" else None
        )
    preserved = client.patch(path, json={**body, "revision": 2}, headers=headers)
    assert preserved.status_code == 200 and preserved.json()["box_contents"] == box
    cleared = client.patch(
        path, json={**body, "revision": 3, "box_contents": None}, headers=headers
    )
    assert cleared.status_code == 200 and cleared.json()["assembly"] == assembly
    assert visitor.get(public).json()["box_contents"] is None


def test_staff_stock_is_store_scoped_and_catalogue_edits_are_admin_only(
    workspace: tuple[str, str, str],
) -> None:
    unique, path, slug = workspace
    bike = next(
        row
        for row in json.loads(catalogue_path.read_bytes())
        if row["id"] == "trek-precaliber-20-7-speed"
    )
    body = {
        "revision": 1,
        "vi": {"name": bike["name"], "description": bike["description"]["vi"]},
        "en": {
            "name": f"Trek {bike['name']}",
            "description": bike["description"]["en"],
        },
    }
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    assert client.get(path).status_code == 401
    sign_in(client, unique, "customer")
    assert client.get("/api/admin/products").status_code == 403
    assert client.get(path).status_code == 403

    sign_in(client, unique, "staff")
    assert client.get("/api/admin/products").status_code == 200
    response = client.get(path, params={"locale": "en", "store": "hcmc"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    staff = response.json()
    assert staff["translations"] == {}
    assert staff["stock"] == [{"sku": slug, "store": "Hanoi", "available": 17}]
    assert client.patch(path, json=body, headers={"Origin": origin}).status_code == 403

    sign_in(client, unique, "admin")
    data = client.get(path, params={"locale": "en"}).json()
    assert sorted(stock["available"] for stock in data["stock"]) == [3, 17]
    assert client.patch(path, json=body).status_code == 403
    modified = client.patch(path, json=body, headers={"Origin": origin})
    assert modified.status_code == 200
    assert modified.json()["revision"] == 2
    assert modified.json()["translations"] == {"vi": body["vi"], "en": body["en"]}
    assert client.patch(path, json=body, headers={"Origin": origin}).status_code == 409
    assert (
        next(
            item
            for item in client.get("/api/admin/products?locale=en").json()
            if item["slug"] == slug
        )["name"]
        == 'Trek Precaliber 20" 7-Speed'
    )


def test_the_names_of_categories_replace_only_codes() -> None:
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_category_names"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        connection.execute(
            text(
                "INSERT INTO product_categories (code, name_vi, name_en) VALUES"
                " ('tyre', 'tyre', 'Our tyres'), ('own-kind', 'own-kind', 'own-kind')"
                " ON CONFLICT (code) DO UPDATE SET name_vi = excluded.name_vi,"
                " name_en = excluded.name_en"
            )
        )
        revision.module.upgrade()
        names = connection.execute(
            text(
                "SELECT code, name_vi, name_en FROM product_categories"
                " WHERE code IN ('tyre', 'lock', 'own-kind') ORDER BY code"
            )
        ).all()
        transaction.rollback()
    assert names == [
        ("lock", "Khóa xe", "Locks"),
        ("own-kind", "own-kind", "own-kind"),
        ("tyre", "Lốp xe", "Our tyres"),
    ]
