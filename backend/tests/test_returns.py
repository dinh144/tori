import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_admin import png
from test_cash import cash_headers, history, on_hand, sign_in, together
from test_checkout import headers, origin, staff_login
from test_rewards import (
    ask_return,
    capture,
    card_order,
    collect,
    days_pass,
    decide_return,
    ledger,
    points,
    refunds,
    waiting,
)

from tori import product_photos, return_photos
from tori.db import database_engine
from tori.main import app
from tori.models import OrderUnit, ReturnClaim, ReturnPhoto
from tori.rates import database_time
from tori.return_photos import drop_left_photos

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]


def bought(shop: Shop, quantity: int = 1) -> UUID:
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0], quantity)
    capture(order_id)
    collect(admin, order_id)
    return order_id


def withdraw_path(order_id: UUID, claim: str) -> str:
    return f"/api/orders/{order_id}/returns/{claim}/withdraw"


def claim_status(claim: str) -> str:
    with Session(database_engine()) as db:
        return db.get_one(ReturnClaim, UUID(claim)).status


@pytest.mark.parametrize("last", ["requested", "approved"])
def test_withdrawing_leaves_no_trace_on_points_stock_or_refund(
    shop: Shop, last: str
) -> None:
    buyer, admin, sku, _ = shop
    order_id = bought(shop, 2)
    path = f"/api/orders/{order_id}"
    before = buyer.get(path).json()["aftercare"]
    wallet = buyer.get("/api/me/rewards").json()
    stock, entries = on_hand(sku), ledger(order_id)
    claim = ask_return(buyer, order_id, 0)
    if last == "approved":
        decide_return(admin, order_id, claim, "approve")
    assert waiting(buyer) == [(13_000, None)]
    done = buyer.post(withdraw_path(order_id, claim), headers=cash_headers("back"))
    assert done.status_code == 200 and done.json() == {"status": "withdrawn"}
    after = buyer.get(path).json()["aftercare"]
    # The same units with the same deadline, and the same wallet.
    assert after["return_units"] == before["return_units"]
    assert [row["status"] for row in after["return_claims"]] == ["withdrawn"]
    assert buyer.get("/api/me/rewards").json() == wallet
    assert (on_hand(sku), ledger(order_id)) == (stock, entries)
    assert refunds(order_id) == []
    assert len(history(order_id, f"return:withdraw:{claim}")) == 1
    # A repeat of the same request answers the same and changes nothing.
    again = buyer.post(withdraw_path(order_id, claim), headers=cash_headers("back"))
    assert again.json() == done.json()
    other = buyer.post(withdraw_path(order_id, claim), headers=cash_headers("new"))
    assert other.json()["detail"]["code"] == "return_transition_unavailable"
    assert len(history(order_id, "return:withdraw")) == 1
    # Staff cannot go on with it, and the unit can be returned for its whole price.
    refused = admin.post(
        f"/api/admin/orders/{order_id}/returns/{claim}",
        headers=cash_headers("late"),
        json={"action": "approve", "reason": "Late"},
    )
    assert refused.status_code == 409
    second = buyer.post(
        f"{path}/returns",
        headers=cash_headers("second"),
        json={
            "unit_ids": [after["return_units"][0]["unit_id"]],
            "reason": "Again",
            "issue": "change_of_mind",
        },
    )
    assert second.status_code == 201, second.text
    claim = second.json()["claim_ids"][0]
    path = f"/api/admin/orders/{order_id}/returns/{claim}"
    for action, reason in (
        ("approve", "Within the return window"),
        ("receive", "Still saleable"),
        ("settle", "Refund the returned item"),
    ):
        if action != "receive":
            denied = buyer.post(
                path,
                headers=cash_headers(action),
                json={"action": action, "reason": reason},
            )
            assert denied.status_code == 403
        done = admin.post(
            path,
            headers=cash_headers(action),
            json={
                "action": action,
                "reason": reason,
                "condition": "saleable",
                "verified_issue": "unused",
            },
        )
        assert done.status_code == 200, done.text
    amount = done.json()["refund_minor"]
    assert refunds(order_id) == [amount] == [6_500_125]
    log = admin.get("/api/admin/audit", params={"limit": 3}).json()["entries"]
    assert [(row["action"], row["subject_id"], row["order_id"]) for row in log] == [
        (f"return.{outcome}", claim, str(order_id))
        for outcome in ("completed", "received", "approved")
    ]
    assert [row["reason"] for row in log] == [
        "Refund the returned item",
        "Still saleable",
        "Within the return window",
    ]


def test_a_withdrawn_claim_moves_neither_the_deadline_nor_the_life_of_points(
    shop: Shop,
) -> None:
    buyer, _, _, _ = shop
    order_id = bought(shop)
    claim = ask_return(buyer, order_id, 0)
    days_pass(order_id)
    assert points(buyer) == 0
    done = buyer.post(withdraw_path(order_id, claim), headers=cash_headers("back"))
    assert done.status_code == 200
    wallet = buyer.get("/api/me/rewards").json()
    assert wallet["balance"] == 6_500 and wallet["waiting"] == []
    # Unlike a refusal, which restarts the lifetime at the decision.
    expiry = datetime.fromisoformat(wallet["next_expiry"]["expires_at"])
    now = datetime.now(expiry.tzinfo)
    assert expiry < now + timedelta(days=364)
    unit = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_units"][0]
    assert not unit["change_of_mind"]
    late = buyer.post(
        f"/api/orders/{order_id}/returns",
        headers=cash_headers("late"),
        json={
            "unit_ids": [unit["unit_id"]],
            "reason": "Late",
            "issue": "change_of_mind",
        },
    )
    assert late.json()["detail"]["code"] == "return_window_unavailable"


def test_only_the_owner_withdraws_and_only_before_the_goods_arrive(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = ask_return(buyer, order_id, 0)
    path = withdraw_path(order_id, claim)
    assert buyer.post(path, headers={"Idempotency-Key": "x"}).status_code == 403
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as stranger:
        assert stranger.post(path, headers=cash_headers("x")).status_code == 401
        sign_in(stranger)
        assert stranger.post(path, headers=cash_headers("x")).status_code == 404
    assert admin.post(path, headers=cash_headers("x")).status_code == 401
    missing = buyer.post(
        withdraw_path(order_id, str(uuid4())), headers=cash_headers("x")
    )
    assert missing.status_code == 404
    decide_return(admin, order_id, claim, "approve", "receive")
    late = buyer.post(path, headers=cash_headers("late"))
    assert late.json()["detail"]["code"] == "return_transition_unavailable"
    assert claim_status(claim) == "received"


def test_withdrawal_racing_receipt_has_one_outcome(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = ask_return(buyer, order_id, 0)
    decide_return(admin, order_id, claim, "approve")
    receive: dict[str, object] = {
        "action": "receive",
        "condition": "saleable",
        "verified_issue": "unused",
        "reason": "Unused",
    }
    assert together(
        (buyer, withdraw_path(order_id, claim), "withdraw", {}),
        (admin, f"/api/admin/orders/{order_id}/returns/{claim}", "receive", receive),
    ) == [200, 409]
    assert claim_status(claim) in ("withdrawn", "received")
    assert (
        len(history(order_id, "return:withdraw"))
        + len(history(order_id, "return:receive"))
        == 1
    )


needs_decoder = pytest.mark.skipif(
    not (shutil.which("magick") or shutil.which("convert")),
    reason="ImageMagick is not installed",
)


def upload(client: TestClient, order_id: UUID, content: bytes) -> HTTPResponse:
    return client.post(
        f"/api/orders/{order_id}/return-photos", headers=headers, content=content
    )


def uploaded(client: TestClient, order_id: UUID) -> str:
    saved = upload(client, order_id, png())
    assert saved.status_code == 201, saved.text
    return str(saved.json()["id"])


def ask_with_photos(
    buyer: TestClient,
    order_id: UUID,
    photos: list[str],
    *,
    issue: str = "faulty",
    units: int = 1,
) -> HTTPResponse:
    detail = buyer.get(f"/api/orders/{order_id}").json()
    return buyer.post(
        f"/api/orders/{order_id}/returns",
        headers=cash_headers(uuid4().hex),
        json={
            "unit_ids": [row["id"] for row in detail["units"][:units]],
            "reason": "Cracked",
            "issue": issue,
            "photo_ids": photos,
        },
    )


def photo_rows(order_id: UUID) -> list[tuple[UUID | None, bool]]:
    with Session(database_engine()) as db:
        return [
            (row.claim_id, row.content is not None)
            for row in db.scalars(
                select(ReturnPhoto).where(ReturnPhoto.order_id == order_id)
            )
        ]


@needs_decoder
def test_defect_photos_are_clean_and_only_for_the_customer_and_their_store(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop, 2)
    photos = [uploaded(buyer, order_id) for _ in range(3)]
    own = f"/api/orders/{order_id}/return-photos/{photos[0]}"
    desk = f"/api/admin/orders/{order_id}/return-photos/{photos[0]}"
    # Staff see a photo once it is part of a request, not before.
    assert buyer.get(own).status_code == 200 and admin.get(desk).status_code == 404
    for wrong, code in (
        (ask_with_photos(buyer, order_id, photos, issue="wrong"), 422),
        (ask_with_photos(buyer, order_id, photos, units=2), 422),
        (ask_with_photos(buyer, order_id, [*photos, photos[0]]), 422),
        (ask_with_photos(buyer, order_id, [photos[0], photos[0]]), 409),
        (ask_with_photos(buyer, order_id, [str(uuid4())]), 409),
    ):
        assert wrong.status_code == code, wrong.text
    asked = ask_with_photos(buyer, order_id, photos)
    assert asked.status_code == 201, asked.text
    claim = asked.json()["claim_ids"][0]
    assert photo_rows(order_id) == [(UUID(claim), True)] * 3
    listed = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_claims"]
    assert listed[0]["photos"] == photos
    assert admin.get(f"/api/admin/orders/{order_id}").json()["returns"][0][
        "photos"
    ] == (photos)
    for client, path in ((buyer, own), (admin, desk)):
        shown = client.get(path)
        assert shown.content.startswith(b"\xff\xd8\xff")
        assert b"private-metadata" not in shown.content
        assert shown.headers["Content-Type"] == "image/jpeg"
        assert shown.headers["Cache-Control"] == "no-store"
        assert shown.headers["X-Content-Type-Options"] == "nosniff"
    # A photo in a request is not a public photo, and cannot be used twice.
    assert buyer.get(f"/api/catalogue/photos/{photos[0]}").status_code == 404
    decide_return(admin, order_id, claim, "reject")
    assert ask_with_photos(buyer, order_id, photos).status_code == 409
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as stranger,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as near,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as far,
    ):
        assert stranger.get(own).status_code == 401
        assert upload(stranger, order_id, png()).status_code == 401
        sign_in(stranger)
        assert stranger.get(own).status_code == 404
        assert upload(stranger, order_id, png()).status_code == 404
        assert stranger.get(desk).status_code == 403
        staff_login(near, stores[0])
        staff_login(far, stores[1])
        assert near.get(desk).status_code == 200
        assert far.get(desk).status_code == 404
    # The photo belongs to this order only.
    other = own.replace(str(order_id), str(bought(shop)))
    assert buyer.get(other).status_code == 404


@needs_decoder
def test_photo_uploads_are_limited_per_person_and_left_behind_ones_are_removed(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, _, sku, stores = shop
    waiting_order = card_order(buyer, sku, stores[0])
    capture(waiting_order)
    # Goods that have not arrived cannot be faulty.
    assert upload(buyer, waiting_order, png()).status_code == 409
    assert photo_rows(waiting_order) == []
    collect(shop[1], waiting_order)
    first, second = waiting_order, bought(shop)
    path = f"/api/orders/{first}/return-photos"
    assert buyer.post(path, content=png()).status_code == 403
    monkeypatch.setattr(return_photos, "max_uploads", 4)
    assert upload(buyer, first, b"<svg/>").status_code == 415
    assert upload(buyer, first, png(4097)).status_code == 422
    too_big = b"0" * (8 * 1024 * 1024 + 1)
    assert upload(buyer, first, too_big).status_code == 413
    # The shop's own trouble is not the customer's fault.
    with product_photos.decoder:
        assert upload(buyer, first, png()).status_code == 503
    # Files that failed count, on every order of the same person.
    kept = uploaded(buyer, second)
    limited = upload(buyer, first, png())
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "photo_limit"
    assert ask_with_photos(buyer, second, [kept]).status_code == 201
    drop_left_photos(database_engine())
    assert [ready for _, ready in photo_rows(first)] == [False] * 3
    with Session(database_engine()) as db, db.begin():
        for row in db.scalars(
            select(ReturnPhoto).where(ReturnPhoto.order_id.in_((first, second)))
        ):
            row.created_at -= timedelta(hours=25)
    abandoned = uploaded(buyer, first)
    drop_left_photos(database_engine())
    # Only what was never sent and is a day old goes away.
    assert len(photo_rows(first)) == 1 and len(photo_rows(second)) == 1
    assert ask_with_photos(buyer, first, [abandoned]).status_code == 201


@needs_decoder
def test_photo_uploads_per_minute_are_limited_so_one_person_cannot_hold_the_decoder(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer = shop[0]
    order_id = bought(shop)
    # One minute for the whole test, whenever it runs.
    with Session(database_engine()) as db:
        now = database_time(db)
    monkeypatch.setattr(return_photos, "database_time", lambda db: now)
    # A busy decoder leaves no photo row, so the daily limit never stops this loop.
    with product_photos.decoder:
        codes = [upload(buyer, order_id, png()).status_code for _ in range(6)]
        limited = upload(buyer, order_id, png())
    assert codes == [503] * 6
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "photo_rate"
    assert limited.headers["Retry-After"] == "60"


@needs_decoder
def test_sending_photos_racing_their_removal_never_loses_a_sent_one(shop: Shop) -> None:
    buyer, _, _, _ = shop
    order_id = bought(shop)
    photo = uploaded(buyer, order_id)
    with Session(database_engine()) as db, db.begin():
        db.get_one(ReturnPhoto, UUID(photo)).created_at -= timedelta(hours=25)
    start = Barrier(2)

    def ask() -> int:
        start.wait(timeout=10)
        return ask_with_photos(buyer, order_id, [photo]).status_code

    def drop() -> None:
        start.wait(timeout=10)
        drop_left_photos(database_engine())

    with ThreadPoolExecutor(max_workers=2) as pool:
        asked, dropped = pool.submit(ask), pool.submit(drop)
        dropped.result(timeout=30)
        status = asked.result(timeout=30)
    assert (status, len(photo_rows(order_id))) in ((201, 1), (409, 0))


@needs_decoder
def test_parallel_uploads_on_two_orders_share_one_limit(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, _, _, _ = shop
    orders = [bought(shop), bought(shop)]
    monkeypatch.setattr(return_photos, "max_uploads", 1)
    start = Barrier(2)

    def send(order_id: UUID) -> int:
        start.wait(timeout=10)
        return upload(buyer, order_id, png()).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, orders)) == [201, 429]


@pytest.mark.parametrize("condition", ["saleable", "damaged"])
def test_settle_refuses_a_unit_that_is_no_longer_active(
    shop: Shop, condition: str
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = ask_return(buyer, order_id, 0, "faulty")
    path = f"/api/admin/orders/{order_id}/returns/{claim}"
    for action in ("approve", "receive"):
        done = admin.post(
            path,
            headers=cash_headers(f"{action}-{claim}"),
            json={
                "action": action,
                "condition": condition,
                "verified_issue": "faulty",
                "reason": "Faulty",
            },
        )
        assert done.status_code == 200, done.text
    with Session(database_engine()) as db, db.begin():
        claimed = db.get_one(ReturnClaim, UUID(claim))
        db.get_one(OrderUnit, claimed.unit_id).disposition = "restored"
    settled = admin.post(
        path,
        headers=cash_headers(f"settle-{claim}"),
        json={"action": "settle", "reason": "Faulty"},
    )
    assert settled.status_code == 409, settled.text
    assert settled.json()["detail"]["code"] == "return_transition_unavailable"
    assert refunds(order_id) == []
    assert claim_status(claim) == "received"


def test_a_customer_key_cannot_take_the_place_of_a_staff_action(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop, 2)
    claim = ask_return(buyer, order_id, 0)
    detail = buyer.get(f"/api/orders/{order_id}").json()
    # The same text the staff approval below is stored under.
    asked = buyer.post(
        f"/api/orders/{order_id}/returns",
        headers=cash_headers(f"staff:approve-{claim}"),
        json={
            "unit_ids": [detail["units"][1]["id"]],
            "reason": "Unused",
            "revision": detail["revision"],
        },
    )
    assert asked.status_code == 201, asked.text
    decide_return(admin, order_id, claim, "approve")
    assert claim_status(claim) == "approved"
