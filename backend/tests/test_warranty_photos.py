"""Photos in warranty requests use the upload, limits and clean-up of returns."""

import os
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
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
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_admin import png
from test_cash import cash_headers
from test_checkout import origin
from test_returns import (
    Shop,
    ask_with_photos,
    bought,
    needs_decoder,
    upload,
    uploaded,
)
from test_warranty import customer, order_units, staff, warranty

from tori import return_photos
from tori.auth import token_hash
from tori.db import Base, database_engine
from tori.main import app
from tori.models import OrderAccessGrant, OrderUnit, ReturnPhoto
from tori.order_access import grant_cookie
from tori.rates import database_time
from tori.return_photos import drop_left_photos

pytestmark = [test_checkout.pytestmark, needs_decoder]
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop


def ask(
    client: TestClient,
    order_id: UUID,
    photos: list[str] | None = None,
    *,
    unit: int = 0,
    key: str | None = None,
) -> HTTPResponse:
    body: dict[str, object] = {
        "unit_id": str(order_units(order_id)[unit].id),
        "fault": "The frame is cracked",
    }
    if photos is not None:
        body["photo_ids"] = photos
    return client.post(
        f"/api/orders/{order_id}/warranty-requests",
        headers=cash_headers(key or uuid4().hex),
        json=body,
    )


def linked(order_id: UUID) -> list[UUID | None]:
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(ReturnPhoto.warranty_id).where(ReturnPhoto.order_id == order_id)
            )
        )


def staff_view(client: TestClient, order_id: UUID) -> list[dict[str, Any]]:
    result = client.get(f"/api/admin/orders/{order_id}/warranty")
    assert result.status_code == 200, result.text
    return list(result.json())


def visitor() -> TestClient:
    return TestClient(app, base_url=origin, client=(uuid4().hex, 5000))


def test_only_the_customer_and_the_responsible_store_see_the_photos(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop)
    (unit,) = order_units(order_id)
    with Session(database_engine()) as db, db.begin():
        # The other store had sent this bike over; the pickup store is responsible.
        db.get_one(OrderUnit, unit.id).source_store_id = stores[1]
    photos = [uploaded(buyer, order_id) for _ in range(3)]
    own = f"/api/orders/{order_id}/return-photos/{photos[0]}"
    desk = f"/api/admin/orders/{order_id}/return-photos/{photos[0]}"
    near, far = staff(stores[0]), staff(stores[1])
    # Staff see a photo once it is part of a request, not before.
    assert near.get(desk).status_code == admin.get(desk).status_code == 404
    asked = ask(buyer, order_id, photos)
    assert asked.status_code == 201, asked.text
    assert linked(order_id) == [UUID(asked.json()["request_id"])] * 3
    assert warranty(buyer, order_id)[0]["requests"][0]["photos"] == photos
    assert staff_view(near, order_id)[0]["requests"][0]["photos"] == photos

    for client, path in ((buyer, own), (near, desk), (admin, desk)):
        shown = client.get(path)
        assert shown.content.startswith(b"\xff\xd8\xff")
        assert b"private-metadata" not in shown.content
        assert shown.headers["Cache-Control"] == "no-store"
        assert shown.headers["X-Content-Type-Options"] == "nosniff"
    assert far.get(desk).status_code == 404
    stranger = customer()
    assert stranger.get(own).status_code == 404
    assert upload(stranger, order_id, png()).status_code == 404
    assert ask(stranger, order_id, photos).status_code == 404
    assert stranger.get(desk).status_code == buyer.get(desk).status_code == 403
    unknown = visitor()
    assert unknown.get(own).status_code == 401
    assert unknown.get(desk).status_code == 403
    assert upload(unknown, order_id, png()).status_code == 401

    # The answer to a step keeps them, so the page never loses them.
    moved = near.post(
        f"/api/admin/orders/{order_id}/warranty-requests/{asked.json()['request_id']}",
        headers=cash_headers("step"),
        json={"previous": "requested", "status": "accepted"},
    )
    assert moved.json()["photos"] == photos


def test_a_guest_adds_photos_only_with_access_to_the_order(shop: Shop) -> None:
    _, admin, sku, stores = shop
    with visitor() as guest, visitor() as link, visitor() as other:
        orders = [
            test_rewards.card_order(who, sku, stores[0]) for who in (guest, other)
        ]
        for order in orders:
            test_rewards.capture(order)
            test_rewards.collect(admin, order)
        order_id = orders[0]
        photo = uploaded(guest, order_id)
        path = f"/api/orders/{order_id}/return-photos/{photo}"
        # A guest of another order, then a browser without any cookie.
        assert other.get(path).status_code == 404
        assert ask(other, order_id, [photo]).status_code == 404
        assert link.get(path).status_code == 401
        assert ask(link, order_id, [photo]).status_code == 401
        token = secrets.token_urlsafe(32)
        with Session(database_engine()) as db, db.begin():
            grant = OrderAccessGrant(
                token_hash=token_hash(token),
                order_id=order_id,
                expires_at=database_time(db) + timedelta(hours=1),
            )
            db.add(grant)
        link.cookies.set(grant_cookie, token)
        second = uploaded(link, order_id)
        assert ask(link, order_id, [photo, second]).status_code == 201
        assert link.get(path).content.startswith(b"\xff\xd8\xff")
        with Session(database_engine()) as db, db.begin():
            for row in db.scalars(select(OrderAccessGrant)):
                row.expires_at = database_time(db)
        assert link.get(path).status_code == 404


def test_a_photo_serves_one_request_and_only_on_its_own_order(shop: Shop) -> None:
    buyer = shop[0]
    order_id, other = bought(shop, 2), bought(shop)
    photos = [uploaded(buyer, order_id) for _ in range(3)]
    foreign = uploaded(buyer, other)
    for wrong, code in (
        ([*photos, foreign], 422),
        ([photos[0], photos[0]], 409),
        ([photos[0], foreign], 409),
        ([str(uuid4())], 409),
    ):
        refused = ask(buyer, order_id, wrong)
        assert refused.status_code == code, refused.text
    # Nothing was made of a refused request.
    assert linked(order_id) == [None] * 3
    assert warranty(buyer, order_id)[0]["requests"] == []
    assert ask(buyer, order_id, photos[:1]).status_code == 201
    # Neither the next warranty request nor a return can take it again.
    assert ask(buyer, order_id, photos[:1], unit=1).status_code == 409
    assert ask_with_photos(buyer, order_id, photos[:1]).status_code == 409
    # A photo of a return is not free for a warranty request either.
    assert ask_with_photos(buyer, order_id, photos[1:2]).status_code == 201
    taken = ask(buyer, order_id, photos[1:2], unit=1)
    assert taken.json()["detail"]["code"] == "photos_unavailable"


def test_a_request_works_without_photos_and_a_lost_answer_repeats(shop: Shop) -> None:
    buyer = shop[0]
    order_id = bought(shop, 3)
    # The app sends no such field; null and an empty list mean the same.
    first = ask(buyer, order_id, key="plain")
    assert first.status_code == 201, first.text
    assert ask(buyer, order_id, key="plain").json() == first.json()
    assert ask(buyer, order_id, [], unit=1).status_code == 201
    photo = uploaded(buyer, order_id)
    sent = ask(buyer, order_id, [photo], unit=2, key="photo")
    assert sent.status_code == 201, sent.text
    again = ask(buyer, order_id, [photo], unit=2, key="photo")
    assert (again.status_code, again.json()) == (201, sent.json())
    assert ask(buyer, order_id, [], unit=2, key="photo").status_code == 409


def test_two_presses_at_once_make_one_request_with_its_photos(shop: Shop) -> None:
    buyer = shop[0]
    order_id = bought(shop)
    photos = [uploaded(buyer, order_id) for _ in range(2)]
    start = Barrier(2)

    def press(key: str) -> tuple[int, Any]:
        start.wait(timeout=10)
        answer = ask(buyer, order_id, photos, key=key)
        return answer.status_code, answer.json().get("request_id")

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.map(press, ["same", "same"])
    assert one == two and one[0] == 201
    assert linked(order_id) == [UUID(one[1])] * 2
    assert len(warranty(buyer, order_id)[0]["requests"]) == 1


def test_type_size_and_daily_limit_are_those_of_returns(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, _, sku, stores = shop
    coming = test_rewards.card_order(buyer, sku, stores[0])
    test_rewards.capture(coming)
    # Goods that have not arrived have no fault to show.
    assert upload(buyer, coming, png()).status_code == 409
    warranty_order, return_order = bought(shop), bought(shop)
    monkeypatch.setattr(return_photos, "max_uploads", 4)
    assert upload(buyer, warranty_order, b"<svg/>").status_code == 415
    assert upload(buyer, warranty_order, png(4097)).status_code == 422
    kept = uploaded(buyer, warranty_order)
    assert ask(buyer, warranty_order, [kept]).status_code == 201
    too_big = b"0" * (8 * 1024 * 1024 + 1)
    assert upload(buyer, return_order, too_big).status_code == 413
    # One limit per person, whatever the photos are for.
    limited = upload(buyer, return_order, png())
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "photo_limit"


def test_only_photos_never_sent_are_removed_after_a_day(shop: Shop) -> None:
    buyer = shop[0]
    order_id = bought(shop)
    sent, left = uploaded(buyer, order_id), uploaded(buyer, order_id)
    asked = ask(buyer, order_id, [sent])
    assert asked.status_code == 201, asked.text
    with Session(database_engine()) as db, db.begin():
        for photo in (sent, left):
            db.get_one(ReturnPhoto, UUID(photo)).created_at -= timedelta(hours=25)
    drop_left_photos(database_engine())
    assert linked(order_id) == [UUID(asked.json()["request_id"])]
    path = f"/api/orders/{order_id}/return-photos"
    assert buyer.get(f"{path}/{sent}").status_code == 200
    assert buyer.get(f"{path}/{left}").status_code == 404


def test_the_downgrade_keeps_photos_that_were_sent(shop: Shop) -> None:
    buyer = shop[0]
    order_id = bought(shop)
    assert ask(buyer, order_id, [uploaded(buyer, order_id)]).status_code == 201
    left = uploaded(buyer, order_id)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    revision = ScriptDirectory.from_config(config).get_revision("f_warranty_photos")
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        # The metadata names the constraints, as in migrations/env.py.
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
        connection.execute(
            delete(ReturnPhoto).where(ReturnPhoto.warranty_id.is_not(None))
        )
        revision.module.downgrade()
        revision.module.upgrade()
        waiting = select(ReturnPhoto.id).where(ReturnPhoto.order_id == order_id)
        assert connection.scalars(waiting).all() == [UUID(left)]
        transaction.rollback()


@pytest.mark.parametrize("sent", [True, False])
def test_rollback_stops_when_the_older_release_would_delete_sent_photos(
    shop: Shop, sent: bool, tmp_path: Path
) -> None:
    buyer = shop[0]
    order_id = bought(shop)
    photo = uploaded(buyer, order_id)
    if sent:
        assert ask(buyer, order_id, [photo]).status_code == 201
    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_warranty_photos.py"
    assert (here / marker).exists()
    for release in ("new", "old"):
        saved = tmp_path / "state/releases" / release / marker
        saved.parent.mkdir(parents=True)
        if release == "new":
            saved.touch()
    active = tmp_path / "state/active"
    active.write_text("new\nold\n")
    (tmp_path / "settings").touch()
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    # Stands in for Docker, but the question goes to the real database.
    docker.write_text(
        f"""#!{sys.executable}
import os, sys
from sqlalchemy import create_engine, text
if "psql" in " ".join(sys.argv):
    with create_engine(os.environ["DATABASE_URL"]).connect() as db:
        # Other tests leave photos behind: only this order counts.
        db.execute(text(
            "CREATE TEMP TABLE return_photos AS SELECT * FROM public.return_photos "
            "WHERE order_id = '{order_id}'"
        ))
        print("t" if db.scalar(text(sys.stdin.read())) else "f")
"""
    )
    docker.chmod(0o755)
    result = subprocess.run(
        [here / "rollback.sh"],
        check=False,
        env={
            **os.environ,
            "PATH": f"{docker.parent}:{os.environ['PATH']}",
            "TORI_DEPLOY_DIR": str(tmp_path / "state"),
            "TORI_ENV_FILE": str(tmp_path / "settings"),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    if sent:
        assert result.returncode == 1
        assert "cannot handle the warranty photos" in result.stderr
        assert active.read_text() == "new\nold\n"
    else:
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
