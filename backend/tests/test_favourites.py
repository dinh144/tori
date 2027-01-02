import os
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_builds import browser, review, send, setup
from test_cash import sign_in
from test_checkout import checkout_data, headers, staff_login

from tori import favourites, notices
from tori.db import database_engine
from tori.models import (
    Favourite,
    LaunchBuild,
    LoginLimit,
    Notice,
    Product,
    ProductTranslation,
    User,
)
from tori.models import Session as LoginSession

__all__ = ["checkout_data"]
pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
Data = tuple[TestClient, str, list[int]]


@pytest.fixture(autouse=True)
def fresh_minute(checkout_data: Data) -> Iterator[None]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    yield
    # Other files roll the schema back, which refuses to drop favourites.
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(Favourite))
        db.execute(delete(LaunchBuild))


def person(email: str) -> UUID:
    with Session(database_engine()) as db:
        return db.scalars(select(User.id).where(User.email == email)).one()


def on_sale(slug: str, lifecycle: str) -> None:
    with Session(database_engine()) as db, db.begin():
        db.scalars(
            select(Product).where(Product.slug == slug)
        ).one().lifecycle = lifecycle


def save(client: TestClient, slug: str) -> Any:
    return client.put(f"/api/me/favourites/{slug}", headers=headers)


def test_a_customer_keeps_and_removes_a_product(checkout_data: Data) -> None:
    _, sku, _ = checkout_data
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product.id).where(Product.slug == sku)).one()
        db.add(
            ProductTranslation(
                product_id=product, locale="vi", name="Xe thử", description="-"
            )
        )
    client = browser()
    sign_in(client)
    assert save(client, sku).status_code == 204
    assert save(client, sku).status_code == 204  # A second press changes nothing.
    assert client.get("/api/me/favourites/slugs").json() == {
        "customer": True,
        "slugs": [sku],
    }
    page = client.get("/api/me/favourites?locale=vi").json()
    assert [card["slug"] for card in page["cards"]] == [sku] and page["gone"] == []
    on_sale(sku, "archived")
    try:
        page = client.get("/api/me/favourites").json()
        assert page["cards"] == [] and [one["slug"] for one in page["gone"]] == [sku]
        assert save(client, sku).status_code == 404
        gone = client.delete(f"/api/me/favourites/{sku}", headers=headers)
        assert gone.status_code == 204
    finally:
        on_sale(sku, "active")
    assert client.get("/api/me/favourites/slugs").json()["slugs"] == []


def test_guests_and_staff_have_none(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, sku, stores = checkout_data
    guest = browser()
    for path in ("/api/me/favourites", "/api/me/favourites/slugs", "/api/me/notices"):
        answer = guest.get(path)
        assert (answer.status_code, answer.json()) == (200, None)
        if path.endswith("/notices"):
            assert answer.headers["X-Tori-Shop-Sound"] == "on"
            assert answer.headers["Cache-Control"] == "no-store"
    guest_headers = dict(answer.headers)
    del guest_headers["x-tori-shop-sound"]
    assert save(guest, sku).status_code == 401
    staff = browser()
    staff_id = staff_login(staff, stores[0])
    assert staff.get("/api/me/favourites/slugs").json()["customer"] is False
    staff_notices = staff.get("/api/me/notices")
    assert staff_notices.json() is None
    assert dict(staff_notices.headers) == guest_headers
    assert save(staff, sku).status_code == 401
    admin = browser()
    staff_login(admin, None)
    admin_notices = admin.get("/api/me/notices")
    assert (admin_notices.status_code, admin_notices.json()) == (200, None)
    assert dict(admin_notices.headers) == guest_headers
    assert save(admin, sku).status_code == 401

    with Session(database_engine()) as db, db.begin():
        login = db.scalars(
            select(LoginSession).where(LoginSession.user_id == staff_id)
        ).one()
        login.expires_at = login.created_at
    expired = staff.get("/api/me/notices")
    assert (expired.status_code, expired.json()) == (200, None)
    assert expired.headers["X-Tori-Shop-Sound"] == "on"
    assert expired.headers["Cache-Control"] == "no-store"
    assert save(staff, sku).status_code == 401
    monkeypatch.setattr(favourites, "most", 0)
    customer = browser()
    sign_in(customer)
    customer_notices = customer.get("/api/me/notices")
    assert customer_notices.headers["X-Tori-Shop-Sound"] == "on"
    assert customer_notices.headers["Cache-Control"] == "no-store"
    assert set(customer_notices.headers) == set(answer.headers)
    assert save(customer, sku).json()["detail"]["code"] == "favourite_limit"


def test_a_decision_on_a_build_reaches_the_bell(checkout_data: Data) -> None:
    _, sku, stores = checkout_data
    staff = browser()
    staff_login(staff, stores[0])
    author = browser()
    sign_in(author)
    build = send(author, setup(author, sku)).json()["id"]
    assert review(staff, build, approved=True).status_code == 204
    bell = author.get("/api/me/notices").json()
    [one] = bell["items"]
    assert bell["unread"] == 1
    assert (one["kind"], one["reference"], one["read"]) == (
        "build_approved",
        build,
        False,
    )
    other = browser()
    sign_in(other)
    read = {"ids": [one["id"]]}
    assert (
        other.post("/api/me/notices/read", headers=headers, json=read).status_code
        == 204
    )
    assert author.get("/api/me/notices").json()["unread"] == 1  # Not the other's.
    assert (
        author.post("/api/me/notices/read", headers=headers, json=read).status_code
        == 204
    )
    assert author.get("/api/me/notices").json()["unread"] == 0


def test_the_same_news_is_one_line_and_old_ones_go(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = browser()
    user = person(sign_in(client))
    monkeypatch.setattr(notices, "kept", 3)
    thing = uuid4()
    for reference in (thing, thing, *(uuid4() for _ in range(3))):
        with Session(database_engine()) as db, db.begin():
            notices.note(db, user, "support_reply", reference)
    with Session(database_engine()) as db:
        theirs = select(func.count()).where(Notice.user_id == user)
        assert db.scalar(theirs) == 3
    with Session(database_engine()) as db, db.begin():
        notices.note(db, user, "support_reply", thing)
        notices.note(db, uuid4(), "support_reply", thing)  # Nobody: no row.
    with Session(database_engine()) as db:
        assert db.scalar(select(func.count()).where(Notice.reference == thing)) == 1
