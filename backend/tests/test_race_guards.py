"""Two people change one row at once: the second one sees what the first one did.

The test itself is the first one. It holds the row, waits until the other request
stands in the queue, and only then changes it.
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, code, open_days, visitor
from test_account_deletion import wait_until_blocking
from test_after_sale import quoted_credit
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import add_code, headers, pay_request, pickup_slot, staff_login
from test_launch import add as launch_item
from test_launch import sorry
from test_returns import Shop, bought
from test_rewards import capture, card_order

from tori.account_mail import FakeMailtrap, deliver_mail, queue_proof
from tori.db import database_engine
from tori.models import (
    Appointment,
    Booking,
    DeliveryLocality,
    DiscountCode,
    DiscountPolicy,
    EventInbox,
    Inventory,
    KnowledgeAnswer,
    LaunchItem,
    LaunchVote,
    OutboxJob,
    PickupSlot,
    Review,
    TradeIn,
    Transfer,
    User,
    Variant,
    WorkshopDay,
)
from tori.payments import claim_work

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Data = tuple[TestClient, str, list[int]]


def behind(
    request: Callable[[], Response], model: Any, key: Any, change: Callable[[Any], None]
) -> tuple[int, str]:
    """The answer to a request that arrives while someone else changes this row."""
    with ThreadPoolExecutor(1) as pool:
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(model, key, with_for_update=True)
            answer = pool.submit(request)
            wait_until_blocking(db)
            change(row)
        response = answer.result(timeout=20)
    return response.status_code, "" if response.is_success else code(response)


def test_a_stock_count_never_overwrites_one_that_came_first(
    checkout_data: Data,
) -> None:
    _, sku, (store, _) = checkout_data
    with Session(database_engine()) as db:
        lot = db.scalars(
            select(Inventory)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.store_id == store)
        ).one()
        key = lot.store_id, lot.variant_id, lot.lot
        edit = {
            "sku": sku,
            "lot": lot.lot,
            "action": "adjust",
            "delta": 5,
            "revision": lot.revision,
            "reason": "Recounted",
        }

    def sell(row: Inventory) -> None:
        row.on_hand -= 1
        row.revision += 1

    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, store)
        path = f"/api/admin/stock/{store}"
        late = behind(lambda: clerk.post(path, json=edit), Inventory, key, sell)
    assert late == (409, "stock_changed")
    with Session(database_engine()) as db:
        assert db.get_one(Inventory, key).on_hand == 0


def test_a_quote_never_overwrites_one_that_came_first(shop: Shop) -> None:
    _, admin, sku, stores = shop
    credit = quoted_credit(sku, stores[0], 1_000_000)

    def quote(row: TradeIn) -> None:
        row.credit_vnd = 3_000_000
        row.revision += 1

    late = behind(
        lambda: admin.post(
            f"/api/admin/trade-ins/{credit}/quote",
            headers=headers,
            json={"revision": 1, "credit_vnd": 2_000_000},
        ),
        TradeIn,
        credit,
        quote,
    )
    assert late == (409, "trade_in_changed")
    with Session(database_engine()) as db:
        assert db.get_one(TradeIn, credit).credit_vnd == 3_000_000


def test_workshop_hours_and_codes_keep_the_change_that_came_first(
    checkout_data: Data,
) -> None:
    _, sku, (store, _) = checkout_data
    (day,) = open_days(store, 1)
    promo = add_code(sku)
    with Session(database_engine()) as db:
        hours = db.get_one(WorkshopDay, (store, day)).revision
        saved = db.get_one(DiscountCode, promo).revision

    def shorten(row: WorkshopDay) -> None:
        row.intervals = [[480, 600]]
        row.revision += 1

    with visitor(uuid4().hex) as admin:
        staff_login(admin, None)
        body: dict[str, Any] = {"revision": hours, "intervals": [[480, 720]]}
        path = f"/api/admin/workshop/days/{store}/{day}"
        late = behind(
            lambda: admin.put(path, json=body), WorkshopDay, (store, day), shorten
        )
        assert late == (409, "workshop_day_changed")

        [row] = [
            row
            for row in admin.get("/api/admin/discount-codes").json()
            if row["code"] == promo
        ]
        change = {key: value for key, value in row.items() if key != "code"}
        change["revision"] = saved

        def stop(_: DiscountPolicy) -> None:
            with Session(database_engine()) as db, db.begin():
                code_row = db.get_one(DiscountCode, promo)
                code_row.active, code_row.revision = False, saved + 1

        late = behind(
            lambda: admin.put(f"/api/admin/discount-codes/{promo}", json=change),
            DiscountPolicy,
            1,
            stop,
        )
        assert late == (409, "discount_code_changed")
    with Session(database_engine()) as db:
        assert db.get_one(WorkshopDay, (store, day)).intervals == [[480, 600]]
        assert db.get_one(DiscountCode, promo).active is False


def test_a_pickup_waits_for_the_slot_that_is_being_closed(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    with Session(database_engine()) as db, db.begin():
        db.delete(db.get_one(Appointment, order_id))
        # The bike came from the other store, so the hour is chosen after the payment.
        db.add(
            Transfer(
                order_id=order_id,
                source_store_id=stores[1],
                destination_store_id=stores[0],
                status="arrived",
            )
        )
    slot = pickup_slot(stores[0])
    path = f"/api/orders/{order_id}"
    body = {"slot_id": slot, "revision": buyer.get(path).json()["revision"]}

    def close(row: PickupSlot) -> None:
        row.closed = True

    late = behind(
        lambda: buyer.post(f"{path}/appointments", headers=headers, json=body),
        PickupSlot,
        slot,
        close,
    )
    assert late == (409, "slot_unavailable")


def test_an_order_waits_for_the_slot_that_is_being_closed(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    slot = pickup_slot(stores[0])
    body = pay_request(buyer, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot)

    def close(row: PickupSlot) -> None:
        row.closed = True

    late = behind(
        lambda: buyer.post("/api/orders", headers=cash_headers("late"), json=body),
        PickupSlot,
        slot,
        close,
    )
    assert late == (409, "slot_unavailable")
    with Session(database_engine()) as db:
        taken = select(Appointment.order_id).where(Appointment.slot_id == slot)
        assert db.scalars(taken).all() == []


def test_a_review_cannot_be_rewritten_while_it_is_taken_down(shop: Shop) -> None:
    buyer, _, sku, _ = shop
    bought(shop)
    line = buyer.get(f"/api/me/products/{sku}/review-lines").json()[0]["line_id"]
    made = buyer.post(
        f"/api/products/{sku}/reviews",
        headers=headers,
        json={"line_id": line, "rating": 4, "body": "Fits well"},
    )
    assert made.status_code == 201, made.text
    review = made.json()["id"]

    def hide(row: Review) -> None:
        row.hidden = True

    late = behind(
        lambda: buyer.patch(
            f"/api/me/reviews/{review}",
            headers=headers,
            json={"rating": 1, "body": "Words nobody checked"},
        ),
        Review,
        review,
        hide,
    )
    assert late == (409, "review_hidden")
    with Session(database_engine()) as db:
        assert db.get_one(Review, review).body == "Fits well"


def test_a_vote_waits_for_the_end_of_the_round(shop: Shop) -> None:
    _, admin, _, _ = shop
    item = UUID(launch_item(admin))
    with visitor(uuid4().hex) as voter:
        sign_in(voter)

        def end(row: LaunchItem) -> None:
            row.outcome = "declined"
            row.reason_vi, row.reason_en = "Hết hàng", "Sold out"

        path = f"/api/launch/items/{item}/vote"
        assert behind(lambda: voter.put(path), LaunchItem, item, end) == (
            409,
            "voting_closed",
        )
    with Session(database_engine()) as db:
        votes = select(LaunchVote.user_id).where(LaunchVote.item_id == item)
        assert db.scalars(votes).all() == []


def test_a_round_keeps_the_first_answer_it_was_closed_with(shop: Shop) -> None:
    _, admin, _, _ = shop
    item = UUID(launch_item(admin))

    def answer(row: LaunchItem) -> None:
        row.outcome = "stocked"

    path = f"/api/admin/launch/items/{item}/close"
    late = behind(
        lambda: admin.post(path, headers=headers, json=sorry), LaunchItem, item, answer
    )
    assert late == (409, "launch_item_changed")
    with Session(database_engine()) as db:
        assert db.get_one(LaunchItem, item).outcome == "stocked"


def test_two_administrators_cannot_remove_each_other(checkout_data: Data) -> None:
    """Else the shop can be left without one, or both requests end in a deadlock."""
    with visitor(uuid4().hex) as one, visitor(uuid4().hex) as two:
        ids = [staff_login(client, None) for client in (one, two)]
        body = {
            "role": "customer",
            "store_id": None,
            "previous_role": "admin",
            "previous_store_id": None,
            "reason": "Left the shop",
        }

        def remove(client: TestClient, user_id: UUID) -> Response:
            return client.put(f"/api/admin/users/{user_id}/role", json=body)

        with ThreadPoolExecutor(2) as pool:
            with Session(database_engine()) as db, db.begin():
                db.execute(select(func.pg_advisory_xact_lock(15021, 20)))
                answers = [
                    pool.submit(remove, one, ids[1]),
                    pool.submit(remove, two, ids[0]),
                ]
                wait_until_blocking(db, 2)
            codes = sorted(answer.result(timeout=20).status_code for answer in answers)
    # The one who was removed first has no session left.
    assert codes == [200, 401]
    with Session(database_engine()) as db:
        roles = {db.get_one(User, user_id).role for user_id in ids}
    assert roles == {"admin", "customer"}


@pytest.mark.parametrize("work", ["event", "session", "mail"])
def test_a_second_worker_passes_over_work_that_is_taken(
    checkout_data: Data, work: str
) -> None:
    """Else both take it: the same mail goes out twice, and one waits for the other."""
    engine, key = database_engine(), f"taken-{uuid4().hex}"
    recipient = f"{key}@example.test"
    model = EventInbox if work == "event" else OutboxJob
    # Long overdue, so it stands first in the queue.
    since = datetime(2000, 1, 1, tzinfo=UTC)
    with Session(engine) as db, db.begin():
        if work == "event":
            kind = "checkout.session.expired"
            row: Any = EventInbox(event_id=key, kind=kind, object_id=key)
        elif work == "session":
            row = OutboxJob(operation_key=key, kind="expire_session", payload={})
        else:
            key = f"send_mail_proof:{queue_proof(db, 'verify', recipient)}"
            row = db.get_one(OutboxJob, key)
        row.next_run_at = since
        db.add(row)
    try:
        with ThreadPoolExecutor(1) as pool, Session(engine) as db, db.begin():
            db.get_one(model, key, with_for_update=True)
            if work == "mail":
                fake = FakeMailtrap()
                pool.submit(deliver_mail, engine, fake).result(timeout=10)
                assert recipient not in {mail.recipient for mail in fake.messages}
            else:
                found = pool.submit(claim_work, engine, inbox=work == "event")
                other = found.result(timeout=10)
                assert other is None or other.key != key
    finally:
        with Session(engine) as db, db.begin():
            db.delete(db.get_one(model, key))


def test_a_slot_keeps_the_change_that_came_first(checkout_data: Data) -> None:
    _, _, (store, _) = checkout_data
    slot = pickup_slot(store)
    with Session(database_engine()) as db:
        saved = db.get_one(PickupSlot, slot)
        body = {
            "store_id": store,
            "starts_at": saved.starts_at.isoformat(),
            "ends_at": saved.ends_at.isoformat(),
            "capacity": 9,
            "closed": False,
            "revision": saved.revision,
        }

    def close(row: PickupSlot) -> None:
        row.closed = True
        row.revision += 1

    with visitor(uuid4().hex) as admin:
        staff_login(admin, None)
        path = f"/api/admin/pickup-slots/{slot}"
        late = behind(lambda: admin.put(path, json=body), PickupSlot, slot, close)
    assert late == (409, "slot_changed")
    with Session(database_engine()) as db:
        assert db.get_one(PickupSlot, slot).closed


def test_a_visit_is_not_cancelled_after_the_customer_came(checkout_data: Data) -> None:
    _, _, (store, _) = checkout_data
    (day,) = open_days(store, 1)
    with visitor(uuid4().hex) as guest:
        visit = book(guest, store, at(day, 0)).json()["id"]

        def check_in(row: Booking) -> None:
            row.state = "checked_in"
            row.revision += 1

        path = f"/api/bookings/{visit}/cancel"
        late = behind(
            lambda: guest.post(path, json={"revision": 1}),
            Booking,
            UUID(visit),
            check_in,
        )
        assert late == (409, "booking_changed")
        assert guest.get(f"/api/bookings/{visit}").json()["state"] == "checked_in"


def test_an_order_waits_for_the_area_that_is_being_closed(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    delivery_zone(sku, stores[0])
    body = pay_request(
        buyer, sku, 1, delivery_locality=sku, delivery_address="Test address"
    )

    def close(row: DeliveryLocality) -> None:
        row.active = False

    late = behind(
        lambda: buyer.post("/api/orders", headers=cash_headers("late"), json=body),
        DeliveryLocality,
        sku,
        close,
    )
    assert late[0] == 409, late


def test_two_new_answers_with_one_key_have_one_winner(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, _ = checkout_data
    staff_login(client, None)
    key = f"race-{uuid4().hex}"
    path = f"/api/admin/knowledge/answers/{key}"
    mine = {"title_vi": "Mua xe", "body_vi": "Câu sau.", "published": True}
    with ThreadPoolExecutor() as pool:
        with Session(database_engine()) as db, db.begin():
            first = {"title_vi": "Mua xe", "body_vi": "Câu trước.", "published": True}
            db.add(KnowledgeAnswer(key=key, revision=1, **first))
            db.flush()
            second = pool.submit(
                client.put, path, headers=headers, json={**mine, "questions": []}
            )
            wait_until_blocking(db)
        late = second.result()
    assert (late.status_code, late.json()) == (
        409,
        {"detail": "Answer changed; reload it first"},
    )
    assert client.get(path).json()["body_vi"] == "Câu trước."
    with Session(database_engine()) as db, db.begin():
        db.delete(db.get_one(KnowledgeAnswer, key))
