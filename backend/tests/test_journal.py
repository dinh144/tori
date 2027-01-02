import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    JournalPost,
    Product,
    ProductCategory,
    Store,
    User,
)

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"
headers = {"Origin": origin}
admin = "/api/admin/journal"
public = "/api/journal"
photo = "/photos/journal-test/product.jpg"
vi = {"title": "Bản thử", "description": "Mô tả thử", "body": "Nội dung thử"}
en = {
    "title": "Test article",
    "description": "Test description",
    "body": "<script>bad()</script>\n[unsafe](javascript:bad())",
}


@pytest.fixture
def journal(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, int]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    slug = f"journal-{uuid4().hex}"
    digest = passwords.hash("test-password")
    with Session(database_engine()) as db:
        store = db.scalar(select(Store).limit(1))
        assert store is not None
        db.add_all(
            User(
                email=f"{slug}-{role}@example.test",
                password_hash=digest,
                role=role,
                store_id=store.id if role == "staff" else None,
            )
            for role in ("admin", "staff", "customer")
        )
        product = Product(
            slug=slug,
            kind="accessory",
            category="kids",
            lifecycle="active",
            provenance={"photos": [{"url": photo}]},
        )
        db.add(product)
        db.flush()
        product_id = product.id
        db.commit()
    try:
        yield slug, product_id
    finally:
        with Session(database_engine()) as db:
            db.execute(delete(JournalPost).where(JournalPost.slug == slug))
            db.execute(delete(Product).where(Product.id == product_id))
            db.execute(delete(User).where(User.email.startswith(slug)))
            db.commit()


def sign_in(slug: str, role: str) -> TestClient:
    client = TestClient(app, base_url=origin, client=(slug, 5000))
    response = client.post(
        "/api/auth/login",
        json={"email": f"{slug}-{role}@example.test", "password": "test-password"},
        headers=headers,
    )
    assert response.status_code == 200
    return client


def test_draft_preview_publication_and_archive(journal: tuple[str, int]) -> None:
    slug, product_id = journal
    url = f"{admin}/posts/{slug}"
    article = f"{public}/{slug}"
    cover = {"product_id": product_id, "url": photo}
    vietnamese = {**vi, "body": "\n\n  Nội dung thử\r\n\r\n- Một\n- Hai\n\n "}
    blank_english = {**en, "body": " \n\n "}
    content = {"vi": vietnamese, "en": blank_english, "cover": cover}
    with sign_in(slug, "admin") as client, TestClient(app, base_url=origin) as guest:
        assert {**cover, "product_slug": slug} in client.get(f"{admin}/photos").json()
        create = client.post(
            f"{admin}/posts", json={**content, "slug": slug}, headers=headers
        )
        assert create.status_code == 201
        assert create.json()["state"] == "draft"
        assert (
            client.post(
                f"{admin}/posts", json={**content, "slug": slug}, headers=headers
            ).status_code
            == 409
        )
        preview = client.get(url)
        assert preview.headers["Cache-Control"] == "no-store"
        assert preview.json()["vi"] == vietnamese
        assert preview.json()["en"] == blank_english
        assert guest.get(article).status_code == 404
        assert slug not in {row["slug"] for row in guest.get(public).json()}
        assert (
            client.post(
                f"{url}/publish", json={"revision": 1}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.put(
                url, json={**content, "en": en, "revision": 1}, headers=headers
            ).json()["revision"]
            == 2
        )
        assert (
            client.post(
                f"{url}/publish", json={"revision": 1}, headers=headers
            ).status_code
            == 409
        )
        assert (
            client.post(f"{url}/publish", json={"revision": 2}, headers=headers).json()[
                "state"
            ]
            == "published"
        )
        assert (
            client.put(
                url, json={**content, "revision": 3}, headers=headers
            ).status_code
            == 409
        )
        english = guest.get(article, params={"locale": "en"})
        assert english.headers["Cache-Control"] == "no-store"
        assert english.json() == {
            **en,
            "slug": slug,
            "cover_url": photo,
            "published_at": english.json()["published_at"],
        }
        assert guest.get(article).json()["title"] == vi["title"]
        assert any(
            row["slug"] == slug and "body" not in row
            for row in guest.get(public).json()
        )

        with Session(database_engine()) as db:
            product = db.get(Product, product_id)
            assert product is not None
            product.lifecycle = "archived"
            db.commit()
        assert guest.get(article).json()["cover_url"] is None
        assert (
            client.post(
                f"{url}/unpublish", json={"revision": 3}, headers=headers
            ).json()["state"]
            == "draft"
        )
        assert guest.get(article).status_code == 404
        assert (
            client.post(
                f"{url}/publish", json={"revision": 4}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.put(
                url, json={"vi": vi, "en": en, "revision": 4}, headers=headers
            ).json()["revision"]
            == 5
        )
        assert (
            client.post(
                f"{url}/publish", json={"revision": 5}, headers=headers
            ).status_code
            == 200
        )
        assert (
            client.post(f"{url}/archive", json={"revision": 6}, headers=headers).json()[
                "state"
            ]
            == "archived"
        )
        assert guest.get(article).status_code == 404
        assert slug not in {row["slug"] for row in guest.get(public).json()}
        assert client.get(url).json()["en"] == en
        assert (
            client.post(
                f"{url}/publish", json={"revision": 7}, headers=headers
            ).status_code
            == 409
        )
        assert client.delete(url, headers=headers).status_code == 405
    with Session(database_engine()) as db:
        events = select(AdminAuditEvent.action).where(
            AdminAuditEvent.subject_id == slug
        )
        assert set(db.scalars(events)) >= {
            "journal.create",
            "journal.update",
            "journal.publish",
            "journal.archive",
        }


def test_admin_origin_and_cover_validation(journal: tuple[str, int]) -> None:
    slug, product_id = journal
    url = f"{admin}/posts/{slug}"
    content = {"vi": vi, "en": en}
    with TestClient(app, base_url=origin) as guest:
        assert guest.get(url).status_code == 401
        assert (
            guest.post(
                f"{admin}/posts", json={**content, "slug": slug}, headers=headers
            ).status_code
            == 401
        )
    with sign_in(slug, "admin") as client:
        assert (
            client.post(f"{admin}/posts", json={**content, "slug": slug}).status_code
            == 403
        )
        for bad_photo in (
            "https://example.test/other.jpg",
            "//example.test/product.jpg",
            "javascript:alert(1)",
        ):
            invalid = {
                **content,
                "slug": slug,
                "cover": {"product_id": product_id, "url": bad_photo},
            }
            assert (
                client.post(f"{admin}/posts", json=invalid, headers=headers).status_code
                == 422
            )
        invalid_text = {**content, "slug": slug, "en": {**en, "body": "bad\x00text"}}
        assert (
            client.post(
                f"{admin}/posts", json=invalid_text, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"{admin}/posts", json={**content, "slug": slug}, headers=headers
            ).status_code
            == 201
        )
    for role in ("staff", "customer"):
        with sign_in(slug, role) as client:
            assert client.get(admin).status_code == 403
            assert client.get(f"{admin}/photos").status_code == 403
            assert client.get(url).status_code == 403
            assert (
                client.post(
                    f"{admin}/posts",
                    json={**content, "slug": f"{slug}-other"},
                    headers=headers,
                ).status_code
                == 403
            )
            assert (
                client.put(
                    url, json={**content, "revision": 1}, headers=headers
                ).status_code
                == 403
            )
            for action in ("publish", "unpublish", "archive"):
                assert (
                    client.post(
                        f"{url}/{action}", json={"revision": 1}, headers=headers
                    ).status_code
                    == 403
                )


def test_product_guides_follow_cover_category_and_publication(
    journal: tuple[str, int],
) -> None:
    slug, product_id = journal
    same = f"{slug}-same"
    other = f"{slug}-other"
    with Session(database_engine()) as db:
        db.add(
            ProductCategory(
                code=other, name_vi="Danh mục khác", name_en="Other category"
            )
        )
        db.flush()
        db.add_all(
            [
                Product(
                    slug=same, kind="accessory", category="kids", lifecycle="active"
                ),
                Product(
                    slug=other, kind="accessory", category=other, lifecycle="active"
                ),
            ]
        )
        db.commit()
    try:
        with (
            sign_in(slug, "admin") as client,
            TestClient(app, base_url=origin) as guest,
        ):
            url = f"{admin}/posts/{slug}"
            create = client.post(
                f"{admin}/posts",
                json={
                    "slug": slug,
                    "vi": vi,
                    "en": en,
                    "cover": {"product_id": product_id, "url": photo},
                },
                headers=headers,
            )
            assert create.status_code == 201

            def guides(product: str, locale: str = "vi") -> list[dict[str, str]]:
                response = guest.get(
                    f"/api/products/{product}/guides", params={"locale": locale}
                )
                assert response.status_code == 200
                assert response.headers["Cache-Control"] == "no-store"
                return [row for row in response.json() if row["slug"] == slug]

            assert guides(slug) == guides(same) == []
            publication = client.post(
                f"{url}/publish", json={"revision": 1}, headers=headers
            )
            assert publication.status_code == 200
            assert guides(slug) == [{"slug": slug, "title": vi["title"]}]
            assert guides(same, "en") == [{"slug": slug, "title": en["title"]}]
            assert guides(other) == []
            unpublish = client.post(
                f"{url}/unpublish", json={"revision": 2}, headers=headers
            )
            assert unpublish.status_code == 200
            assert guides(slug) == guides(same) == []
            update = client.put(
                url,
                json={"vi": vi, "en": en, "cover": None, "revision": 3},
                headers=headers,
            )
            assert update.status_code == 200
            publication = client.post(
                f"{url}/publish", json={"revision": 4}, headers=headers
            )
            assert publication.status_code == 200
            assert guides(slug) == guides(same) == []
    finally:
        with Session(database_engine()) as db:
            db.execute(delete(Product).where(Product.slug.in_([same, other])))
            db.execute(delete(ProductCategory).where(ProductCategory.code == other))
            db.commit()
