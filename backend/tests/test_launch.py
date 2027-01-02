import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_cash import sign_in
from test_checkout import audit_actions, audit_mark, headers, origin, staff_login

from tori import launch
from tori.db import database_engine
from tori.main import app
from tori.models import AccountDeletion, LaunchItem, LaunchVote, LoginLimit, User
from tori.rates import database_time

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
words = {
    "name_vi": "Mũ có lưỡi trai",
    "name_en": "Helmet with a visor",
    "intro_vi": "Che nắng ban ngày.",
    "intro_en": "Shade on daytime rides.",
}
sorry = {
    "outcome": "declined",
    "reason_vi": "Nhà cung cấp ngừng bán.",
    "reason_en": "The supplier stopped selling it.",
}


@pytest.fixture(autouse=True)
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    yield


def browser() -> TestClient:
    return TestClient(app, base_url=origin)


def buyer(*, verified: bool = True) -> TestClient:
    client = browser()
    sign_in(client, verified=verified)
    return client


@pytest.fixture
def admin() -> TestClient:
    client = browser()
    staff_login(client, None)
    return client


def add(admin: TestClient, *, opened: bool = True) -> str:
    made = admin.post("/api/admin/launch/items", headers=headers, json=words)
    assert made.status_code == 201, made.text
    path = f"/api/admin/launch/items/{made.json()['id']}"
    if opened:
        assert admin.post(f"{path}/open", headers=headers).status_code == 200
    return str(made.json()["id"])


def vote(client: TestClient, item: str) -> Any:
    return client.put(f"/api/launch/items/{item}/vote", headers=headers)


def shown(item: str) -> dict[str, Any] | None:
    listed = browser().get("/api/launch/items").json()
    return next((one for one in listed if one["id"] == item), None)


def end(item: str) -> None:
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(LaunchItem, UUID(item))
        now = database_time(db)
        row.opened_at, row.closes_at = now - timedelta(days=7), now


def test_a_buyer_has_one_vote_and_can_take_it_back(admin: TestClient) -> None:
    item, other = add(admin), add(admin)
    first, second = buyer(), buyer()
    assert vote(first, item).json() == {"votes": 1}
    assert vote(first, item).json() == {"votes": 1}
    assert vote(second, item).json() == {"votes": 2}
    assert vote(first, other).json() == {"votes": 1}
    mine = first.get("/api/me/launch-votes").json()
    assert mine["verified"] is True and {item, other} <= set(mine["items"])
    path = f"/api/launch/items/{item}/vote"
    assert first.delete(path, headers=headers).json() == {"votes": 1}
    assert first.delete(path, headers=headers).json() == {"votes": 1}
    assert item not in first.get("/api/me/launch-votes").json()["items"]
    one = shown(item)
    assert one is not None and one["votes"] == 1 and one["state"] == "open"


def test_votes_sent_at_once_count_once(admin: TestClient) -> None:
    item, client = add(admin), buyer()
    barrier = Barrier(4)

    def send(_: int) -> int:
        barrier.wait(timeout=10)
        return int(vote(client, item).status_code)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert set(pool.map(send, range(4))) == {200}
    with Session(database_engine()) as db:
        votes = select(func.count()).where(LaunchVote.item_id == UUID(item))
        assert db.scalar(votes) == 1


def test_only_a_buyer_with_a_verified_email_votes(admin: TestClient) -> None:
    item = add(admin)
    assert browser().get("/api/me/launch-votes").json() is None
    unverified = buyer(verified=False)
    assert unverified.get("/api/me/launch-votes").json()["verified"] is False
    for client, status, code in (
        (browser(), 401, "customer_session_required"),
        (admin, 401, "customer_session_required"),
        (unverified, 403, "email_unverified"),
    ):
        refused = vote(client, item)
        assert (refused.status_code, refused.json()["detail"]["code"]) == (status, code)
    foreign = buyer().put(f"/api/launch/items/{item}/vote")
    assert foreign.status_code == 403
    one = shown(item)
    assert one is not None and one["votes"] == 0


def test_nobody_votes_before_the_opening_or_after_the_end(admin: TestClient) -> None:
    client = buyer()
    draft = add(admin, opened=False)
    assert shown(draft) is None
    assert vote(client, draft).status_code == 404
    assert vote(client, str(uuid4())).status_code == 404
    item = add(admin)
    assert vote(client, item).status_code == 200
    end(item)
    path = f"/api/launch/items/{item}/vote"
    for late in (vote(client, item), client.delete(path, headers=headers)):
        assert late.status_code == 409
        assert late.json()["detail"]["code"] == "voting_closed"
    one = shown(item)
    assert one is not None and one["state"] == "ended" and one["votes"] == 1


def test_an_item_is_open_for_seven_days(admin: TestClient) -> None:
    item = add(admin)
    with Session(database_engine()) as db:
        row = db.get_one(LaunchItem, UUID(item))
        assert row.opened_at and row.closes_at
        assert row.closes_at - row.opened_at == timedelta(days=7)
    again = admin.post(f"/api/admin/launch/items/{item}/open", headers=headers)
    assert again.status_code == 409


def test_closing_tells_the_outcome_and_the_reason(admin: TestClient) -> None:
    mark = audit_mark()
    item, stocked = add(admin), add(admin)
    client = buyer()
    vote(client, item)
    path = f"/api/admin/launch/items/{item}/close"
    for wrong in (
        {"outcome": "declined"},
        {**sorry, "reason_en": " "},
        {**sorry, "outcome": "stocked"},
    ):
        assert admin.post(path, headers=headers, json=wrong).status_code == 422
    assert admin.post(path, headers=headers, json=sorry).status_code == 200
    assert admin.post(path, headers=headers, json=sorry).status_code == 409
    one = shown(item)
    assert one is not None and one["state"] == "declined" and one["votes"] == 1
    assert one["reason_vi"] == sorry["reason_vi"]
    assert vote(client, item).status_code == 409
    end(stocked)  # What happens after the seven days is decided then.
    path = f"/api/admin/launch/items/{stocked}/close"
    done = admin.post(path, headers=headers, json={"outcome": "stocked"})
    assert done.status_code == 200 and done.json()["state"] == "stocked"
    assert audit_actions(mark) == {"launch.create", "launch.open", "launch.close"}


def test_only_an_admin_manages_items(admin: TestClient) -> None:
    item = add(admin, opened=False)
    assert item in [one["id"] for one in admin.get("/api/admin/launch/items").json()]
    with browser() as staff:
        staff_login(staff, 1)
        for client in (browser(), buyer(), staff):
            assert client.get("/api/admin/launch/items").status_code in (401, 403)
            for path in ("", f"/{item}/open", f"/{item}/close"):
                sent = client.post(
                    f"/api/admin/launch/items{path}", headers=headers, json=words
                )
                assert sent.status_code in (401, 403)
    assert admin.post("/api/admin/launch/items", json=words).status_code == 403


def test_a_photo_shows_when_the_item_does(
    admin: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    item = add(admin, opened=False)
    path = f"/api/admin/launch/items/{item}/photo"
    assert admin.put(path, content=b"not an image").status_code == 403
    invalid = admin.put(path, headers=headers, content=b"not an image")
    assert invalid.status_code == 415, invalid.text
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(
        launch, "reencode", lambda content, output: output.write_bytes(content)
    )
    saved = admin.put(path, headers=headers, content=b"photo")
    assert saved.status_code == 200, saved.text
    photo = saved.json()["photo_url"]
    assert browser().get(photo).status_code == 404
    assert admin.get(photo).content == b"photo"
    admin.post(f"/api/admin/launch/items/{item}/open", headers=headers)
    assert browser().get(photo).content == b"photo"
    assert buyer().put(path, headers=headers, content=b"x").status_code == 403
    admin.post(f"/api/admin/launch/items/{item}/close", headers=headers, json=sorry)
    assert admin.put(path, headers=headers, content=b"other").status_code == 409
    assert browser().get(photo).content == b"photo"
    assert len(list(tmp_path.iterdir())) == 1


def test_a_vote_is_in_the_data_file_and_counts_on_after_the_account_is_deleted(
    admin: TestClient,
) -> None:
    item, client = add(admin), browser()
    email = sign_in(client)
    vote(client, item)
    [mine] = client.post("/api/me/export", headers=headers).json()["votes"]
    assert mine["name"] == words["name_vi"] and mine["created_at"]
    assert buyer().post("/api/me/export", headers=headers).json()["votes"] == []

    assert client.post("/api/me/deletion", headers=headers).status_code == 200
    with Session(database_engine()) as db:
        asked = db.scalar(
            select(AccountDeletion.id)
            .join(User, User.id == AccountDeletion.user_id)
            .where(User.email == email)
        )
    gone = admin.post(f"/api/admin/account-deletions/{asked}/confirm", headers=headers)
    assert gone.status_code == 204, gone.text
    now = shown(item)
    assert now is not None and now["votes"] == 1
