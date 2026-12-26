import os
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_cash import sign_in
from test_checkout import (
    audit_actions,
    audit_mark,
    checkout_data,
    headers,
    origin,
    staff_login,
)

from tori import builds
from tori.auth import half_hour
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AccountDeletion,
    LaunchBuild,
    LoginLimit,
    Product,
    ProductPhoto,
    User,
)

__all__ = ["checkout_data"]
pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
Data = tuple[TestClient, str, list[int]]
words = {"name": "Xe đi chợ", "body": "Giỏ mây phía trước."}


@pytest.fixture(autouse=True)
def fresh_minute(checkout_data: Data) -> Iterator[None]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    yield


def browser() -> TestClient:
    return TestClient(app, base_url=origin)


def setup(client: TestClient, sku: str) -> str:
    item = {"sku": sku, "mode": "bike", "variant_revision": 1, "product_revision": 1}
    saved = client.post(
        "/api/setups",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={"items": [item]},
    )
    assert saved.status_code == 201, saved.text
    return str(saved.json()["id"])


def send(client: TestClient, setup_id: str, **extra: object) -> Any:
    body = {"setup_id": setup_id, **words, **extra}
    return client.post("/api/launch/builds", headers=headers, json=body)


def review(
    client: TestClient, build: str, state: str = "pending", **data: object
) -> Any:
    """`state` is what the page of the staff member showed."""
    return client.patch(
        f"/api/staff/launch/builds/{build}",
        headers=headers,
        json={"state": state, **data},
    )


def public(build: str) -> dict[str, Any] | None:
    listed = browser().get("/api/launch/builds").json()
    return next((one for one in listed if one["id"] == build), None)


@pytest.fixture
def staff(checkout_data: Data) -> TestClient:
    client = browser()
    staff_login(client, checkout_data[2][0])
    return client


def test_a_build_shows_only_after_staff_approve_it(
    checkout_data: Data, staff: TestClient
) -> None:
    mark = audit_mark()
    _, sku, _ = checkout_data
    author = browser()
    email = sign_in(author)
    saved = setup(author, sku)
    sent = send(author, saved)
    assert sent.status_code == 201, sent.text
    build = sent.json()["id"]
    assert sent.json()["state"] == "pending" and public(build) is None
    assert send(author, saved).json()["detail"]["code"] == "already_sent"
    waiting = staff.get("/api/staff/launch/builds").json()
    assert next(one for one in waiting if one["id"] == build)["state"] == "pending"
    assert review(staff, build, approved=True).status_code == 204
    shown = public(build)
    assert shown is not None and shown["name"] == words["name"]
    assert [part["slug"] for part in shown["parts"]] == [sku]
    # Neither who wrote it nor what the shop said about it.
    assert shown["author"] is None
    assert not {"state", "reason", "setup_id", "author_id"} & shown.keys()
    assert email not in browser().get("/api/launch/builds").text
    assert audit_actions(mark) == {"build.review"}


def test_a_name_shows_only_when_the_author_gives_one(
    checkout_data: Data, staff: TestClient
) -> None:
    author = browser()
    sign_in(author)
    build = send(author, setup(author, checkout_data[1]), author="Minh").json()["id"]
    review(staff, build, approved=True)
    shown = public(build)
    assert shown is not None and shown["author"] == "Minh"


def test_a_refusal_needs_a_reason_that_only_the_author_reads(
    checkout_data: Data, staff: TestClient
) -> None:
    author = browser()
    sign_in(author)
    build = send(author, setup(author, checkout_data[1])).json()["id"]
    assert review(staff, build, approved=False).status_code == 422
    assert review(staff, build, approved=False, reason=" ").status_code == 422
    assert review(staff, build, approved=True, reason="x").status_code == 422
    review(staff, build, approved=True)
    refused = review(staff, build, "approved", approved=False, reason="Có số nhà")
    assert refused.status_code == 204
    assert public(build) is None
    mine = author.get("/api/me/launch-builds").json()["builds"]
    assert [(one["state"], one["reason"]) for one in mine] == [
        ("rejected", "Có số nhà")
    ]


def test_the_change_log_names_the_bike_and_never_quotes_the_customer(
    checkout_data: Data, staff: TestClient
) -> None:
    author, admin = browser(), browser()
    sign_in(author)
    staff_login(admin, None)
    build = send(author, setup(author, checkout_data[1]), author="Minh").json()["id"]

    def entries() -> list[dict[str, Any]]:
        listed = admin.get("/api/admin/audit", params={"action": "build.review"})
        return [one for one in listed.json()["entries"] if one["subject_id"] == build]

    review(staff, build, approved=False, reason="Có số nhà")
    review(staff, build, "rejected", approved=True)
    review(staff, build, "approved", approved=False, reason="Ảnh mờ")
    log = entries()
    assert [one["changes"] for one in log] == [
        {"state": ["approved", "rejected"]},
        {"state": ["rejected", "approved"]},
        {"state": ["pending", "rejected"]},
    ]
    # Only the newest reason is kept, and an older entry must not show it.
    assert [one["reason"] for one in log] == ["Ảnh mờ", None, None]
    assert (
        log[0]["target"]["vi"]
        == author.get("/api/me/launch-builds").json()["builds"][0]["parts"][0][
            "name_vi"
        ]
    )
    assert words["name"] not in str(log) and "Minh" not in str(log)
    author.delete(f"/api/launch/builds/{build}", headers=headers)
    assert [one["reason"] for one in entries()] == [None, None, None]


def test_nobody_else_removes_a_build_or_sends_a_setup(
    checkout_data: Data, staff: TestClient
) -> None:
    author, other = browser(), browser()
    sign_in(author)
    sign_in(other)
    saved = setup(author, checkout_data[1])
    assert send(other, saved).status_code == 404
    build = send(author, saved).json()["id"]
    path = f"/api/launch/builds/{build}"
    assert other.delete(path, headers=headers).status_code == 404
    assert staff.delete(path, headers=headers).status_code == 401
    assert browser().delete(path, headers=headers).status_code == 401
    assert author.delete(path).status_code == 403
    assert author.delete(path, headers=headers).status_code == 204
    with Session(database_engine()) as db:
        left = select(LaunchBuild).where(LaunchBuild.id == UUID(build))
        assert db.scalar(left) is None
    assert send(author, saved).status_code == 201  # The setup is still theirs.


def test_the_longest_wait_is_read_first(checkout_data: Data, staff: TestClient) -> None:
    author = browser()
    sign_in(author)
    sent = [
        send(author, setup(author, checkout_data[1])).json()["id"] for _ in range(4)
    ]
    review(staff, sent[0], approved=True)
    review(staff, sent[1], approved=True)
    listed = [one["id"] for one in staff.get("/api/staff/launch/builds").json()]
    # Those that wait, oldest first; then those already read, newest first.
    assert [one for one in listed if one in sent] == [
        sent[2],
        sent[3],
        sent[1],
        sent[0],
    ]


def test_a_build_names_the_size_and_colour_that_were_saved(
    checkout_data: Data, staff: TestClient
) -> None:
    _, sku, _ = checkout_data
    author = browser()
    sign_in(author)
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        product.provenance = {
            "photos": [
                {"url": "/photos/red.webp", "color": "red"},
                {"url": "/photos/black.webp", "color": "black"},
            ]
        }
    saved = setup(author, sku)
    [mine] = author.get("/api/me/launch-builds").json()["setups"]
    build = send(author, saved).json()["id"]
    review(staff, build, approved=True)
    shown = public(build)
    assert shown is not None
    for [part] in (mine["parts"], shown["parts"]):
        assert part["poster"] == "/photos/black.webp"
        assert part["options"] == {"size": "M", "finish": "black"}


def test_a_photo_that_staff_added_replaces_the_source_photo(
    checkout_data: Data,
) -> None:
    _, sku, _ = checkout_data
    author = browser()
    sign_in(author)
    setup(author, sku)
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        product.provenance = {"photos": [{"url": "/photos/red.webp"}]}
        retired, photo = (
            ProductPhoto(
                product_id=product.id,
                position=position,
                alt_vi="Ảnh",
                alt_en="Photo",
                retired=position == 0,
            )
            for position in range(2)
        )
        db.add_all([retired, photo])
        db.flush()
        poster = f"/api/catalogue/photos/{photo.id}"
    [mine] = author.get("/api/me/launch-builds").json()["setups"]
    assert mine["parts"][0]["poster"] == poster


def test_a_bike_no_longer_sold_shows_a_photo_that_visitors_may_open(
    checkout_data: Data,
) -> None:
    _, sku, _ = checkout_data
    author = browser()
    sign_in(author)
    setup(author, sku)
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        product.provenance = {"photos": [{"url": "/photos/red.webp"}]}
        product.lifecycle = "archived"
        db.add(
            ProductPhoto(
                product_id=product.id, position=0, alt_vi="Ảnh", alt_en="Photo"
            )
        )
    [mine] = author.get("/api/me/launch-builds").json()["setups"]
    assert mine["parts"][0]["on_sale"] is False
    assert mine["parts"][0]["poster"] == "/photos/red.webp"


def test_staff_see_every_build_that_the_public_sees(
    checkout_data: Data, staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builds, "newest", builds.newest.limit(1))
    author = browser()
    sign_in(author)
    first, second = [
        send(author, setup(author, checkout_data[1])).json()["id"] for _ in range(2)
    ]
    review(staff, first, approved=True)
    review(staff, second, approved=False, reason="Ảnh mờ")
    assert public(first) is not None
    listed = {one["id"] for one in staff.get("/api/staff/launch/builds").json()}
    assert {first, second} <= listed


def test_an_old_page_does_not_undo_what_someone_else_decided(
    checkout_data: Data, staff: TestClient
) -> None:
    author = browser()
    sign_in(author)
    build = send(author, setup(author, checkout_data[1])).json()["id"]
    review(staff, build, approved=False, reason="Có số nhà")
    late = review(staff, build, "pending", approved=True)
    assert late.status_code == 409
    assert late.json()["detail"]["code"] == "build_changed"
    [mine] = author.get("/api/me/launch-builds").json()["builds"]
    assert (mine["state"], mine["reason"]) == ("rejected", "Có số nhà")
    assert public(build) is None


def test_sending_needs_a_verified_email(checkout_data: Data) -> None:
    author, verified = browser(), browser()
    sign_in(author, verified=False)
    sign_in(verified)
    refused = send(author, setup(author, checkout_data[1]))
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "email_unverified"
    mine = author.get("/api/me/launch-builds").json()
    assert (mine["verified"], mine["builds"]) == (False, [])
    assert verified.get("/api/me/launch-builds").json()["verified"] is True


def test_sending_again_and_again_stops(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builds, "sends_per_half_hour", 2)
    # A test that starts just before the half hour ends must not count from 0 again.
    window = half_hour()
    monkeypatch.setattr(builds, "half_hour", lambda: window)
    author, other = browser(), browser()
    sign_in(author)
    sign_in(other)
    saved = setup(author, checkout_data[1])
    for _ in range(2):
        build = send(author, saved).json()["id"]
        author.delete(f"/api/launch/builds/{build}", headers=headers)
    full = send(author, saved)
    assert full.status_code == 429
    assert full.json()["detail"]["code"] == "send_limit"
    assert full.headers["Retry-After"] == "1800"
    assert send(other, setup(other, checkout_data[1])).status_code == 201


@pytest.mark.parametrize("field", ["name", "body", "author"])
def test_words_that_nobody_can_see_are_refused(checkout_data: Data, field: str) -> None:
    author = browser()
    sign_in(author)
    saved = setup(author, checkout_data[1])
    assert send(author, saved, **{field: "\u200b\u200b \u200b"}).status_code == 422
    # The same characters between words are part of some scripts and of emoji.
    assert send(author, saved, **{field: "Xe\u200d đỏ"}).status_code == 201


def test_only_staff_review(checkout_data: Data) -> None:
    author = browser()
    assert author.get("/api/me/launch-builds").json() is None
    sign_in(author)
    saved = setup(author, checkout_data[1])
    mine = author.get("/api/me/launch-builds").json()
    assert [one["id"] for one in mine["setups"]] == [saved]
    build = send(author, saved).json()["id"]
    assert author.get("/api/me/launch-builds").json()["setups"] == []
    for client in (author, browser()):
        assert client.get("/api/staff/launch/builds").status_code == 403
        assert review(client, build, approved=True).status_code == 403
    assert public(build) is None


def test_a_person_has_a_limited_number_of_builds(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builds, "max_builds", 1)
    author = browser()
    sign_in(author)
    assert send(author, setup(author, checkout_data[1])).status_code == 201
    full = send(author, setup(author, checkout_data[1]))
    assert full.status_code == 409
    assert full.json()["detail"]["code"] == "build_limit"


def test_a_build_is_in_the_data_file_and_goes_with_the_account(
    checkout_data: Data, staff: TestClient
) -> None:
    author, admin = browser(), browser()
    email = sign_in(author)
    staff_login(admin, None)
    build = send(author, setup(author, checkout_data[1]), author="Minh").json()["id"]
    review(staff, build, approved=True)
    [mine] = author.post("/api/me/export", headers=headers).json()["builds"]
    assert {**words, "author": "Minh", "approved": True}.items() <= mine.items()
    assert "reviewed_by" not in mine

    assert author.post("/api/me/deletion", headers=headers).status_code == 200
    with Session(database_engine()) as db:
        asked = db.scalar(
            select(AccountDeletion.id)
            .join(User, User.id == AccountDeletion.user_id)
            .where(User.email == email)
        )
    gone = admin.post(f"/api/admin/account-deletions/{asked}/confirm", headers=headers)
    assert gone.status_code == 204, gone.text
    assert public(build) is None
    with Session(database_engine()) as db:
        assert db.get(LaunchBuild, UUID(build)) is None
