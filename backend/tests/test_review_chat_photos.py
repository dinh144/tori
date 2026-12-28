"""Photos in reviews and support chats use the upload and limits of return photos."""

from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
import test_checkout
import test_reviews
import test_support
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_admin import png
from test_returns import needs_decoder

from tori.db import Base, database_engine
from tori.models import ReturnPhoto
from tori.return_photos import drop_left_photos

pytestmark = [test_checkout.pytestmark, needs_decoder]
checkout_data = test_checkout.checkout_data
full_cap = test_checkout.full_cap
shop = test_reviews.shop
headers = test_checkout.headers


@pytest.fixture(autouse=True)
def app_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ORIGIN", test_checkout.origin)


def uploaded(client: TestClient, path: str = "/api/review-photos") -> str:
    saved = client.post(path, headers=headers, content=png())
    assert saved.status_code == 201, saved.text
    return str(saved.json()["id"])


def age() -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(ReturnPhoto).values(
                created_at=ReturnPhoto.created_at - timedelta(days=2)
            )
        )


def count(*ids: str) -> int:
    with Session(database_engine()) as db:
        return (
            db.scalar(
                select(func.count())
                .select_from(ReturnPhoto)
                .where(ReturnPhoto.id.in_([UUID(i) for i in ids]))
            )
            or 0
        )


def test_review_photos_are_shown_until_hidden_or_deleted(
    shop: test_reviews.Shop,
) -> None:
    line = shop.buy()
    first, second, left = (uploaded(shop.buyer) for _ in range(3))
    assert shop.write(line, photo_ids=[first] * 4)[0] == 422
    status, saved = shop.write(line, photo_ids=[first, second])
    assert (status, saved["photo_ids"]) == (201, [first, second])
    [public] = shop.admin.get(shop.path).json()["items"]
    assert public["photo_ids"] == [first, second]
    seen = shop.admin.get(f"/api/review-photos/{first}")
    assert seen.headers["cache-control"] == "no-store"
    assert seen.headers["content-type"] == "image/jpeg"
    # Re-encoded: what the file said about itself is gone.
    assert b"private-metadata" not in seen.content
    # Nothing shows a photo that no review uses.
    assert shop.admin.get(f"/api/review-photos/{left}").status_code == 404
    export = shop.buyer.post("/api/me/export", headers=headers)
    assert f"/api/me/review-photos/{first}" in export.text

    age()
    drop_left_photos(database_engine())
    assert (count(first, second), count(left)) == (2, 0)

    review_id = saved["id"]
    assert shop.moderate(review_id, True) == 204
    [own] = shop.own()
    assert own["photo_ids"] == [first, second]
    assert own["reason"] == "Off topic"
    assert shop.admin.get(f"/api/review-photos/{first}").status_code == 404
    assert shop.admin.get(f"/api/admin/review-photos/{first}").status_code == 200
    assert shop.buyer.get(f"/api/me/review-photos/{first}").status_code == 200
    assert shop.buyer.get(f"/api/admin/review-photos/{first}").status_code == 403
    assert shop.moderate(review_id, False) == 204
    assert shop.admin.get(f"/api/review-photos/{first}").status_code == 200

    path = f"/api/me/reviews/{review_id}"
    words = {"rating": 3, "body": "Again", "display_name": None}
    third = uploaded(shop.buyer)
    edit = shop.buyer.patch(path, headers=headers, json=words)
    assert edit.json()["photo_ids"] == [first, second]
    edit = shop.buyer.patch(
        path, headers=headers, json={**words, "photo_ids": [second, third]}
    )
    assert edit.json()["photo_ids"] == [second, third]
    assert count(first) == 0
    gone = shop.buyer.patch(path, headers=headers, json={**words, "photo_ids": [first]})
    assert gone.json()["detail"] == {"code": "photos_unavailable"}
    assert shop.buyer.delete(path, headers=headers).status_code == 204
    assert count(second, third) == 0


def test_a_moderated_review_loses_its_photos_when_deleted(
    shop: test_reviews.Shop,
) -> None:
    photo = uploaded(shop.buyer)
    review_id = shop.write(shop.buy(), photo_ids=[photo])[1]["id"]
    assert shop.moderate(review_id, True) == 204
    path = f"/api/me/reviews/{review_id}"
    assert shop.buyer.delete(path, headers=headers).status_code == 204
    assert count(photo) == 0


def test_a_photo_serves_only_its_own_uploader(shop: test_reviews.Shop) -> None:
    other = test_support.actor()
    theirs = uploaded(other)
    assert shop.write(shop.buy(), photo_ids=[theirs])[0] == 409
    assert count(theirs) == 1
    # Staff and guests of a chat do not upload review photos.
    staff = test_support.actor("admin")
    assert (
        staff.post("/api/review-photos", headers=headers, content=png()).status_code
        == 401
    )


def test_chat_photos_open_only_for_the_thread(shop: test_reviews.Shop) -> None:
    # Signed in just now, as the export asks.
    owner, stranger = shop.buyer, test_support.actor()
    owner.headers["Origin"] = test_checkout.origin
    staff, admin = test_support.actor("staff"), test_support.actor("admin")
    photos = [uploaded(owner, "/api/support/photos") for _ in range(2)]
    start = {**test_support.message(""), "photo_ids": photos}
    assert (
        owner.post(test_support.root, json={**start, "photo_ids": []}).status_code
        == 422
    )
    created = owner.post(test_support.root, json=start)
    assert created.status_code == 200, created.text
    thread = created.json()["id"]
    # A second press is the same message; other photos under the same key are not.
    assert owner.post(test_support.root, json=start).status_code == 200
    changed = owner.post(test_support.root, json={**start, "photo_ids": photos[:1]})
    assert changed.status_code == 409
    messages = f"{test_support.root}/{thread}/messages"
    [sent] = owner.get(messages).json()["messages"]
    assert (sent["body"], sent["photo_ids"]) == ("", photos)
    own = f"{test_support.root}/{thread}/photos/{photos[0]}"
    seen = owner.get(own)
    assert seen.status_code == 200
    assert seen.headers["cache-control"] == "no-store"
    assert stranger.get(own).status_code == 404
    # Staff read it once the chat is theirs, as the messages.
    assert staff.get(own).status_code == admin.get(own).status_code == 404
    assert staff.post(f"{test_support.root}/{thread}/claim").status_code == 200
    assert staff.get(own).status_code == 200
    assert admin.get(own).status_code == 404

    reply = uploaded(staff, "/api/support/photos")
    again = {**test_support.message("Here"), "photo_ids": [photos[0]]}
    assert staff.post(messages, json=again).status_code == 409
    answered = staff.post(
        messages, json={**test_support.message("Here"), "photo_ids": [reply]}
    )
    assert answered.status_code == 200, answered.text
    assert owner.get(f"{test_support.root}/{thread}/photos/{reply}").status_code == 200
    export = owner.post("/api/me/export", headers=headers)
    assert own in export.text and reply in export.text
    age()
    drop_left_photos(database_engine())
    assert count(*photos, reply) == 3


def test_the_downgrade_keeps_photos_that_were_sent(
    shop: test_reviews.Shop,
) -> None:
    assert shop.write(shop.buy(), photo_ids=[uploaded(shop.buyer)])[0] == 201
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    revision = ScriptDirectory.from_config(config).get_revision("f_review_chat_photos")
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(
            MigrationContext.configure(
                connection, opts={"target_metadata": Base.metadata}
            )
        ),
    ):
        with (
            pytest.raises(DBAPIError, match="Refusing to discard"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()
        connection.exec_driver_sql("DELETE FROM return_photos")
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()
