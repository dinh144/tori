"""Staff tell the customer that the goods of a pickup order wait at the store."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from test_cash import history, pickup_order, sign_in, together
from test_checkout import (
    audit_actions,
    audit_mark,
    headers,
    measured_fit,
    order_mails,
    origin,
    pay_mixed_workshop,
    pay_request,
    pickup_slot,
    purposes,
    quote_mixed_workshop,
    staff_login,
)

from tori.db import database_engine
from tori.main import app
from tori.models import Inventory, Order, Product, Refund, User, Variant
from tori.orders import decide_capture, locked_order
from tori.rates import database_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
type Data = tuple[TestClient, str, list[int]]


def new_client() -> TestClient:
    return TestClient(app, base_url=origin, client=(uuid4().hex, 5000))


def paid_pickup(data: Data) -> UUID:
    order_id = unpaid_pickup(data)
    with Session(database_engine()) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"ready-{data[1]}", 6_500_125, "VND") == "sale"
        )
    return order_id


def unpaid_pickup(data: Data) -> UUID:
    client, sku, stores = data
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "ready"}, json=body
    )
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


def ready_path(order_id: UUID) -> str:
    return f"/api/admin/orders/{order_id}/ready"


def desk_flags(staff: TestClient, order_id: UUID) -> tuple[bool, bool]:
    detail = staff.get(f"/api/admin/orders/{order_id}")
    assert detail.status_code == 200, detail.text
    pickup = detail.json()["pickup"]
    return pickup["ready"], pickup["can_mark_ready"]


def assert_refused(order_id: UUID, store: int, code: str) -> None:
    with new_client() as staff:
        staff_login(staff, store)
        answer = staff.post(ready_path(order_id), headers=headers)
        assert (answer.status_code, answer.json()["detail"]["code"]) == (409, code)
        detail = staff.get(f"/api/admin/orders/{order_id}").json()
        assert not (detail["pickup"] and detail["pickup"]["can_mark_ready"])
    assert history(order_id, "ready") == []
    assert "invite_pickup" not in purposes(order_id)


def test_ready_mails_once_and_shows_to_staff_and_customer(checkout_data: Data) -> None:
    client, _, stores = checkout_data
    order_id = paid_pickup(checkout_data)
    assert purposes(order_id) == ["confirm_order"]
    path = f"/api/orders/{order_id}"
    assert client.get(path).json()["appointment"]["ready"] is False
    mark = audit_mark()
    with new_client() as staff:
        actor = staff_login(staff, stores[0])
        assert desk_flags(staff, order_id) == (False, True)
        for _ in range(2):
            answer = staff.post(ready_path(order_id), headers=headers)
            assert answer.status_code == 200, answer.text
            assert answer.json()["state"] == "booked"
        assert desk_flags(staff, order_id) == (True, False)
        assert "order.ready" in audit_actions(mark)
        assert history(order_id, "ready") == [(actor, {})]
        assert client.get(path).json()["appointment"]["ready"] is True
        [mail] = order_mails(order_id)
        assert mail.purpose == "invite_pickup"
        assert mail.subject == "Hàng đã sẵn sàng để nhận"
        assert "Chọn hoặc kiểm tra giờ nhận trong đơn hàng." in mail.body
        # Another press after the mail left sends no second one.
        assert staff.post(ready_path(order_id), headers=headers).status_code == 200
        assert purposes(order_id) == []

        collected = staff.post(f"/api/admin/orders/{order_id}/collect", headers=headers)
        assert collected.status_code == 200, collected.text
        late = staff.post(ready_path(order_id), headers=headers)
        assert late.json()["detail"]["code"] == "pickup_not_ready"
        assert desk_flags(staff, order_id) == (False, False)
    assert client.get(path).json()["appointment"]["ready"] is False


def test_only_staff_of_the_pickup_store_can_announce(checkout_data: Data) -> None:
    client, _, stores = checkout_data
    order_id = paid_pickup(checkout_data)
    assert client.post(ready_path(order_id), headers=headers).status_code == 403
    with new_client() as other, new_client() as customer, new_client() as admin:
        staff_login(other, stores[1])
        sign_in(customer)
        staff_login(admin, None)
        assert other.post(ready_path(order_id), headers=headers).status_code == 404
        assert customer.post(ready_path(order_id), headers=headers).status_code == 403
        assert admin.post(ready_path(order_id)).status_code == 403
        assert history(order_id, "ready") == []
        assert purposes(order_id) == ["confirm_order"]
        assert admin.post(ready_path(order_id), headers=headers).status_code == 200


def test_two_staff_at_once_send_one_mail(checkout_data: Data) -> None:
    _, _, stores = checkout_data
    order_id = paid_pickup(checkout_data)
    with new_client() as one, new_client() as two:
        staff_login(one, stores[0])
        staff_login(two, stores[0])
        path = ready_path(order_id)
        assert together((one, path, "a", {}), (two, path, "b", {})) == [200, 200]
    assert len(history(order_id, "ready")) == 1
    assert purposes(order_id).count("invite_pickup") == 1


def test_unpaid_order_is_refused(checkout_data: Data) -> None:
    order_id = unpaid_pickup(checkout_data)
    assert_refused(order_id, checkout_data[2][0], "order_not_accepted")


def test_cancelled_order_is_refused(checkout_data: Data) -> None:
    client, _, stores = checkout_data
    order_id = paid_pickup(checkout_data)
    path = f"/api/orders/{order_id}"
    cancelled = client.post(
        f"{path}/cancel",
        headers={**headers, "Idempotency-Key": "cancel"},
        json={"revision": client.get(path).json()["revision"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert_refused(order_id, stores[0], "pickup_not_ready")


def test_refunded_order_is_refused(checkout_data: Data) -> None:
    order_id = paid_pickup(checkout_data)
    with Session(database_engine()) as db, db.begin():
        db.add(
            Refund(
                order_id=order_id,
                settlement_key=f"ready-{checkout_data[1]}",
                operation=f"ready-test:{order_id}",
                amount_minor=1000,
                status="needs_review",
            )
        )
    assert_refused(order_id, checkout_data[2][0], "order_refunded")


def test_transfer_order_is_refused(checkout_data: Data) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "ready"}, json=body
    )
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, f"ready-{sku}", 13_000_250, "VND") == "sale"
    assert_refused(order_id, stores[0], "pickup_not_ready")


def test_goods_waiting_for_the_workshop_are_refused_until_it_is_cancelled(
    checkout_data: Data,
) -> None:
    client, _, stores = checkout_data
    order_id, _, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
    assert_refused(order_id, stores[0], "goods_needed_by_booking")
    booking = client.get(f"/api/orders/{order_id}").json()["workshop"][0]
    assert (booking["name_en"], booking["name_vi"]) == ("Quick Check", "Kiểm tra nhanh")
    path = f"/api/bookings/{booking['id']}"
    cancelled = client.post(
        f"{path}/cancel",
        headers=headers,
        json={"revision": client.get(path).json()["revision"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refund_minor"] > 0
    with new_client() as staff:
        staff_login(staff, stores[0])
        assert staff.post(ready_path(order_id), headers=headers).status_code == 200


def test_cash_order_is_announced_only_before_its_deadline(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    _, sku, stores = checkout_data
    with new_client() as buyer, new_client() as staff:
        sign_in(buyer)
        order_id, _ = pickup_order(buyer, sku, stores[0])
        staff_login(staff, stores[0])
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, order_id)
            deadline = order.deadline
            order.deadline = database_time(db) - timedelta(seconds=1)
        assert_refused(order_id, stores[0], "cash_deadline_passed")
        with Session(database_engine()) as db, db.begin():
            db.get_one(Order, order_id).deadline = deadline
        assert staff.post(ready_path(order_id), headers=headers).status_code == 200
    assert purposes(order_id) == ["invite_pickup"]


def test_order_without_an_address_is_ready_but_sends_no_mail(
    checkout_data: Data,
) -> None:
    order_id = paid_pickup(checkout_data)
    assert purposes(order_id) == ["confirm_order"]
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        order.snapshot["contact"] = {"name": "Buyer"}
        flag_modified(order, "snapshot")
    with new_client() as staff:
        staff_login(staff, checkout_data[2][0])
        assert staff.post(ready_path(order_id), headers=headers).status_code == 200
        assert desk_flags(staff, order_id) == (True, False)
    assert purposes(order_id) == []


def test_second_capture_that_is_sent_back_does_not_block_ready(
    checkout_data: Data,
) -> None:
    order_id = paid_pickup(checkout_data)
    with Session(database_engine()) as db, db.begin():
        again = decide_capture(db, order_id, uuid4().hex, 6_500_125, "VND")
        assert again == "reversal"
    with new_client() as staff:
        staff_login(staff, checkout_data[2][0])
        assert desk_flags(staff, order_id) == (False, True)
        answer = staff.post(ready_path(order_id), headers=headers)
        assert answer.status_code == 200, answer.text


def assert_no_longer_ready(
    client: TestClient, staff: TestClient, order_id: UUID
) -> None:
    order = client.get(f"/api/orders/{order_id}").json()
    assert (order["state"], order["appointment"]["state"]) == ("kept", "booked")
    assert order["appointment"]["ready"] is False
    assert desk_flags(staff, order_id) == (False, False)
    assert "invite_pickup" not in purposes(order_id)


def test_withdrawn_fit_takes_ready_back_and_stops_its_mail(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    order_id, _, amount = pay_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
    path = f"/api/orders/{order_id}"
    booking = client.get(path).json()["workshop"][0]
    view = client.get(f"/api/bookings/{booking['id']}").json()
    with new_client() as admin:
        staff_login(admin, None)
        for step, body in (
            ("check-in", {}),
            ("complete", {"fitted_unit_ids": view["unit_ids"]}),
        ):
            answer = admin.post(
                f"/api/admin/bookings/{booking['id']}/{step}",
                headers=headers,
                json={"revision": view["revision"], **body},
            )
            assert answer.status_code == 200, answer.text
            view = {**view, "revision": answer.json()["revision"]}
        assert admin.post(ready_path(order_id), headers=headers).status_code == 200
        assert client.get(path).json()["appointment"]["ready"] is True
        withdrawn = admin.post(
            f"/api/admin/fit-rules/{pin}/withdraw",
            headers=headers,
            json={"reason": "Measured again"},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        assert_no_longer_ready(client, admin, order_id)


def test_arrived_transfer_is_mailed_while_a_withdrawn_fit_is_open(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    other_sku = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        product = Product(
            slug=other_sku, category="city", kind="part", lifecycle="active"
        )
        db.add(product)
        db.flush()
        variant = Variant(
            product_id=product.id,
            options={},
            sku=other_sku,
            price_vnd=100_000,
            weight_grams=500,
        )
        db.add(variant)
        db.flush()
        db.add(Inventory(store_id=stores[1], variant_id=variant.id, on_hand=1))
    cart = client.get("/api/cart").json()
    added = client.put(
        f"/api/cart/lines/{other_sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    )
    assert added.status_code == 200, added.text
    cart, with_slot, _ = quote_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    # Goods that need a transfer get their pickup time only after they arrive.
    assert with_slot.json()["detail"]["code"] == "transfer_slot_unavailable"
    revision = {"checkout_id": cart["checkout_id"], "revision": cart["revision"]}
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={**revision, "locale": "vi", "pickup_store_id": stores[0]},
    )
    assert quote.status_code == 201, quote.text
    placed = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "transfer"},
        json={
            **revision,
            "quote_id": quote.json()["quote_id"],
            "email": "service@example.test",
            "name": "Buyer",
            "phone": "000123",
        },
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        amount = quote.json()["total_minor"]
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
    order = client.get(f"/api/orders/{order_id}").json()
    assert order["appointment"] is None
    [transfer] = order["transfers"]
    with new_client() as admin:
        staff_login(admin, None)
        withdrawn = admin.post(
            f"/api/admin/fit-rules/{pin}/withdraw",
            headers=headers,
            json={"reason": "Measured again"},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        for step in ("dispatch", "receive"):
            moved = admin.post(
                f"/api/admin/orders/{order_id}/transfers/{transfer['id']}/{step}",
                headers=headers,
            )
            assert moved.status_code == 200, moved.text
    assert client.get(f"/api/orders/{order_id}").json()["can_book"] is True
    assert purposes(order_id).count("invite_pickup") == 1


def test_passed_cash_deadline_takes_ready_back_and_stops_its_mail(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    _, sku, stores = checkout_data
    with new_client() as buyer, new_client() as staff:
        sign_in(buyer)
        order_id, _ = pickup_order(buyer, sku, stores[0])
        staff_login(staff, stores[0])
        assert staff.post(ready_path(order_id), headers=headers).status_code == 200
        assert desk_flags(staff, order_id) == (True, False)
        with Session(database_engine()) as db, db.begin():
            db.get_one(Order, order_id).deadline = database_time(db)
        assert_no_longer_ready(buyer, staff, order_id)


def in_turn(order_id: UUID, *calls: Callable[[], int]) -> list[int]:
    """Let the calls wait for the order's lock at once, in this order."""
    engine = database_engine()
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        with Session(engine) as holder, holder.begin():
            locked_order(holder, order_id)
            answers = []
            for waiting, call in enumerate(calls, 1):
                answers.append(pool.submit(call))
                until = time.monotonic() + 10
                while blocked_sessions() < waiting:
                    assert time.monotonic() < until, "the call never met the lock"
                    time.sleep(0.02)
        return [answer.result(timeout=15) for answer in answers]


def blocked_sessions() -> int:
    with Session(database_engine()) as db:
        blocked = db.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname ="
                " current_database() AND cardinality(pg_blocking_pids(pid)) > 0"
            )
        )
    assert isinstance(blocked, int)
    return blocked


@pytest.mark.parametrize("ready_first", [True, False])
@pytest.mark.parametrize("other", ["cancel", "collect"])
def test_ready_racing_the_end_of_the_order(
    checkout_data: Data, other: str, ready_first: bool
) -> None:
    client, _, stores = checkout_data
    order_id = paid_pickup(checkout_data)
    path = f"/api/orders/{order_id}"
    revision = client.get(path).json()["revision"]
    with new_client() as one, new_client() as two:
        staff_login(one, stores[0])
        staff_login(two, stores[0])

        def ready() -> int:
            return one.post(ready_path(order_id), headers=headers).status_code

        def end() -> int:
            if other == "collect":
                return two.post(
                    f"/api/admin/orders/{order_id}/collect", headers=headers
                ).status_code
            return client.post(
                f"{path}/cancel",
                headers={**headers, "Idempotency-Key": "race"},
                json={"revision": revision},
            ).status_code

        if ready_first:
            # The customer has not seen "ready" yet, so the cancellation asks again.
            expected = [200, 409 if other == "cancel" else 200]
            assert in_turn(order_id, ready, end) == expected
        else:
            assert in_turn(order_id, end, ready) == [200, 409]
        still_waits = ready_first and other == "cancel"
        assert desk_flags(one, order_id) == (still_waits, False)
    assert client.get(path).json()["appointment"]["ready"] is still_waits
    assert len(history(order_id, "ready")) == int(ready_first)
    assert ("invite_pickup" in purposes(order_id)) is still_waits


def test_staff_demoted_while_signed_in_cannot_announce(checkout_data: Data) -> None:
    order_id = paid_pickup(checkout_data)
    with new_client() as staff:
        actor = staff_login(staff, checkout_data[2][0])
        assert desk_flags(staff, order_id) == (False, True)
        with Session(database_engine()) as db, db.begin():
            user = db.get_one(User, actor)
            user.role, user.store_id = "customer", None
        answer = staff.post(ready_path(order_id), headers=headers)
        assert (answer.status_code, answer.json()["detail"]["code"]) == (
            401,
            "session_required",
        )
    assert history(order_id, "ready") == []
    assert purposes(order_id) == ["confirm_order"]
