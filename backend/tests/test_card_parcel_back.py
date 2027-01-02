"""A parcel paid by card that nobody takes: back to the store, then one refund."""

from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_cash import (
    cash_headers,
    delivery_order,
    delivery_zone,
    history,
    on_hand,
    sign_in,
    together,
)
from test_checkout import (
    add_code,
    create_paid_split_delivery,
    headers,
    order_mails,
    pay_mixed_workshop,
    pay_request,
    set_price,
    set_stock,
    staff_login,
)
from test_delivery_trips import (
    client,
    hanoi_order,
    kinds_before,
    rewind,
    shown_trip,
    steer,
)
from test_held_refunds import retry
from test_payment_recovery import RefundProvider, pass_time, refund_state
from test_rewards import (
    ask_return,
    capture,
    card_order,
    collect,
    decide_return,
    deliver,
    grant,
    ledger,
    points,
    split_delivery,
)
from test_warranty import order_units, put_serial

from tori.account_deletion import blockers
from tori.account_export import order_records
from tori.account_mail import render_message
from tori.db import database_engine
from tori.models import (
    AdminAuditEvent,
    Booking,
    DeliveryCoverage,
    DeliveryTrip,
    Order,
    OrderHistory,
    OrderUnit,
    OutboxJob,
    Refund,
    RefundAttempt,
    Shipment,
    User,
)
from tori.orders import decide_capture
from tori.rates import database_time, local_time
from tori.refunds import ChargeSnapshot, submit_refund
from tori.revenue import money, revenue_report

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]
absent: dict[str, object] = {"action": "absent", "failed_attempts": 0, "reason": "Vắng"}
refuse: dict[str, object] = {"action": "refuse", "reason": "Đổi ý"}
back: dict[str, object] = {
    "action": "return",
    "condition": "saleable",
    "reason": "Còn nguyên",
}


def send(staff: TestClient, path: str, key: str, body: Any, code: int = 200) -> Any:
    answer = staff.post(f"{path}/attempt", headers=cash_headers(key), json=body)
    assert answer.status_code == code, answer.text
    return answer.json()


def dispatch(staff: TestClient, path: str) -> None:
    sent = staff.post(f"{path}/dispatch", headers=headers, json={"tracking": "T-1"})
    assert sent.status_code == 200, sent.text


def steps(path: str) -> list[dict[str, int | None] | None]:
    """What the change log says about the parcel that nobody took."""
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(AdminAuditEvent.details)
                .where(
                    AdminAuditEvent.action == "shipment.miss",
                    AdminAuditEvent.subject_id == path[-36:],
                )
                .order_by(AdminAuditEvent.id)
            )
        )


def parcel_paths(buyer: TestClient, order_id: UUID) -> list[str]:
    return [
        f"/api/admin/orders/{order_id}/shipments/{row['id']}"
        for row in buyer.get(f"/api/orders/{order_id}").json()["shipments"]
    ]


def speak(order_id: UUID, locale: str) -> None:
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        words = {**order.snapshot["request"], "locale": locale}
        order.snapshot = {**order.snapshot, "request": words}


def refunds(order_id: UUID) -> list[tuple[int, bool, str]]:
    with Session(database_engine()) as db:
        return [
            (row.amount_minor, row.includes_delivery_fee, row.status)
            for row in db.scalars(select(Refund).where(Refund.order_id == order_id))
        ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_two_missed_visits_bring_the_parcel_back_and_refund_the_goods_once(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    before = on_hand(sku)
    order_id, path, store, other = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("two") as two, client("far") as far:
        staff_login(staff, store)
        staff_login(two, store)
        staff_login(far, other)
        dispatch(staff, path)
        send(far, path, "far", absent, 404)
        early = send(staff, path, "early", back, 409)
        assert early["detail"]["code"] == "parcel_return_unavailable"
        # Two people report one visit: it counts once, and a repeated key too.
        reports = [(staff, f"{path}/attempt", "a", absent)]
        reports.append((two, f"{path}/attempt", "b", absent))
        assert together(*reports) == [200, 409]
        last = send(staff, path, "c", {**absent, "failed_attempts": 1})
        assert last["shipment_status"] == "returning" and last["failed_attempts"] == 2
        assert refunds(order_id) == []
        late = staff.post(f"{path}/deliver", headers=headers)
        assert late.json()["detail"]["code"] == "shipment_not_deliverable"
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, order_id)
            owner = db.get(User, order.principal)
            if owner is not None:
                assert "open_order" in blockers(db, owner)
        returns = [(staff, f"{path}/attempt", "d", back)]
        returns.append((two, f"{path}/attempt", "e", back))
        assert together(*returns) == [200, 409]
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["cancelled"] and detail["shipments"][0]["status"] == "returned"
    goods = sum(unit["net_minor"] for unit in detail["units"])
    assert refunds(order_id) == [(goods, False, "due")]
    assert on_hand(sku) == before
    assert len(history(order_id, "cash:return:")) == 1
    assert steps(path) == [{"absent": 1}, {"absent": 2}, {"return": 1}]
    mails = [m for m in order_mails(order_id) if m.purpose == "notify_returned"]
    assert len(mails) == 1 and "hoàn lại vào thẻ" in mails[0].body
    assert "Phí giao hàng" in mails[0].body and "{" not in mails[0].body


def test_one_key_speaks_of_one_parcel(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores)
    one, two = parcel_paths(buyer, order_id)
    with client("admin") as admin, client("peer") as peer:
        staff_login(admin, None)
        staff_login(peer, None)
        for path in (one, two):
            dispatch(admin, path)
        send(admin, one, "same", refuse)
        # Else the answer of the first parcel comes back and the second stays on the road.
        for person, path in ((admin, two), (peer, one)):
            taken = send(person, path, "same", refuse, 409)
            assert taken["detail"]["code"] == "idempotency_conflict"
        assert send(admin, two, "next", refuse)["shipment_status"] == "returning"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_cash_parcel_is_not_taken_back_as_a_paid_one(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    with client("staff") as staff:
        staff_login(staff, stores[0])
        order_id, path, _ = delivery_order(buyer, sku, staff)
        for body in (absent, refuse, back):
            wrong = send(staff, path, uuid4().hex, body, 409)
            assert wrong["detail"]["code"] == "cash_confirmation_required"
    # The cash is still due at the door, so the parcel stays on its way.
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["shipments"][0]["status"] == "shipped"
    assert detail["cash"]["state"] == "cash_due"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    ("cash", "locale", "last", "missed", "ended"),
    [
        (
            True,
            "vi",
            refuse,
            ("Sẽ giao lại một lần", "không phải trả tiền", "Liên hệ cửa hàng"),
            ("từ chối nhận", "Đơn hàng đã bị hủy và bạn không phải trả tiền"),
        ),
        (
            False,
            "vi",
            {**absent, "failed_attempts": 1},
            ("Sẽ giao lại một lần", "trừ phí giao hàng", "Liên hệ cửa hàng"),
            ("không gặp bạn", "hoàn lại vào thẻ", "Phí giao hàng (nếu có) không"),
        ),
        (
            True,
            "en",
            {**absent, "failed_attempts": 1},
            ("One more delivery attempt", "nothing to pay", "Contact the shop"),
            ("did not meet you", "order is cancelled and you have nothing to pay"),
        ),
        (
            False,
            "en",
            refuse,
            (
                "One more delivery attempt",
                "excluding any delivery fee",
                "Contact the shop",
            ),
            ("refused at the door", "to your card", "delivery fee is not refunded"),
        ),
    ],
)
def test_the_buyer_is_told_once_of_a_missed_visit_and_of_the_end(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    cash: bool,
    locale: str,
    last: dict[str, object],
    missed: tuple[str, ...],
    ended: tuple[str, ...],
) -> None:
    buyer, sku, stores = checkout_data
    with client("staff") as staff:
        if cash:
            monkeypatch.setenv("TORI_CASH_ENABLED", "1")
            sign_in(buyer)
            delivery_zone(sku, stores[0])
            set_price(sku, 200_000)
            staff_login(staff, stores[0])
            order_id, path, _ = delivery_order(buyer, sku, staff)
        else:
            order_id, path, store, _ = hanoi_order(buyer, sku, stores)
            staff_login(staff, store)
            dispatch(staff, path)
        speak(order_id, locale)
        order_mails(order_id)
        door = f"{path}/{'cash' if cash else 'attempt'}"
        for key, body, purpose, told in (
            ("first", absent, "notify_missed", missed),
            ("last", last, "notify_not_delivered", ended),
        ):
            # The same report sent twice, and a worker that runs twice.
            for _ in range(2):
                sent = staff.post(door, headers=cash_headers(key), json=body)
                assert sent.status_code == 200, sent.text
            [mail] = order_mails(order_id)
            assert mail.purpose == purpose and purpose not in kinds_before
            _, rendered = render_message(mail)
            assert all(part in rendered for part in told), rendered
            assert str(order_id)[:8].upper() in mail.body
            assert "{" not in rendered and "mô phỏng" not in rendered.lower()
            assert "simulation" not in rendered.lower()
            assert order_mails(order_id) == []

        # A mail that waited until the parcel was back: only a card order gets another.
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(OutboxJob)
                .where(OutboxJob.order_id == order_id)
                .values(status="pending")
                .where(OutboxJob.kind.in_(("notify_missed", "notify_not_delivered")))
            )
        assert staff.post(door, headers=cash_headers("back"), json=back).is_success
        assert [mail.purpose for mail in order_mails(order_id)] == [
            "notify_not_delivered" if cash else "notify_returned"
        ]


@pytest.mark.parametrize(
    ("locale", "missed", "ended"),
    [
        ("vi", "Sẽ giao lại một lần", "Không giao lại kiện hàng này"),
        ("en", "One more delivery attempt", "No further delivery attempt"),
    ],
)
def test_the_mail_about_one_of_two_parcels_does_not_speak_of_the_whole_order(
    checkout_data: tuple[TestClient, str, list[int]],
    locale: str,
    missed: str,
    ended: str,
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores)
    lost, _ = parcel_paths(buyer, order_id)
    speak(order_id, locale)
    with client("admin") as admin:
        staff_login(admin, None)
        dispatch(admin, lost)
        order_mails(order_id)
        for key, body, subject in (("a", absent, missed), ("b", refuse, ended)):
            send(admin, lost, key, body)
            [mail] = order_mails(order_id)
            assert subject in mail.subject


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    ("locale", "back_there", "money"),
    [
        ("vi", "về cửa hàng", ("hoàn", "thẻ")),
        ("en", "to the store", ("refund", "card")),
    ],
)
def test_the_mails_promise_no_refund_where_nothing_was_paid(
    checkout_data: tuple[TestClient, str, list[int]],
    locale: str,
    back_there: str,
    money: tuple[str, str],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    speak(order_id, locale)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OrderUnit)
            .where(OrderUnit.shipment_id == UUID(path[-36:]))
            .values(discount_minor=OrderUnit.gross_minor, net_minor=0)
        )
    with client("staff") as staff:
        staff_login(staff, store)
        dispatch(staff, path)
        order_mails(order_id)
        for key, body in (("a", absent), ("b", refuse)):
            send(staff, path, key, body)
            [mail] = order_mails(order_id)
            _, rendered = render_message(mail)
            assert back_there in rendered
            assert not any(word in rendered for word in money), rendered


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_refused_parcel_keeps_the_delivery_fee_and_damaged_goods_off_sale(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    sent = on_hand(sku)
    with client("staff") as staff:
        staff_login(staff, store)
        steer(staff, path, action="start", pace="demo")
        assert send(staff, path, "a", refuse)["shipment_status"] == "returning"
        assert send(staff, path, "a", refuse)["shipment_status"] == "returning"
        send(staff, path, "b", {**back, "condition": "quarantine"})
    assert on_hand(sku) == sent
    with Session(database_engine()) as db:
        units = db.scalars(
            select(OrderUnit).where(OrderUnit.shipment_id == UUID(path[-36:]))
        ).all()
    assert {unit.disposition for unit in units} == {"quarantined"}
    assert refunds(order_id) == [(sum(u.net_minor for u in units), False, "due")]
    mail = [m for m in order_mails(order_id) if m.purpose == "notify_returned"]
    assert len(mail) == 1 and mail[0].subject.startswith("Mô phỏng · ")
    assert steps(path) == [{"refuse": 1}, {"return": 1}]
    # After a rollback the older mail worker leaves this mail for the next release.
    assert mail[0].purpose not in kinds_before


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_delivered_against_refused_has_one_outcome(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("two") as two:
        staff_login(staff, store)
        staff_login(two, store)
        dispatch(staff, path)
        race = together(
            (staff, f"{path}/deliver", "a", {}), (two, f"{path}/attempt", "b", refuse)
        )
    assert race == [200, 409]
    with Session(database_engine()) as db:
        status = db.get_one(Shipment, UUID(path[-36:])).status
    refused = history(order_id, "cash:refuse:")
    assert (status, len(refused)) in (("delivered", 0), ("returning", 1))


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("visit", [1, 2])
def test_delivered_against_missed_never_refunds_a_delivered_parcel(
    checkout_data: tuple[TestClient, str, list[int]], visit: int
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("two") as two:
        staff_login(staff, store)
        staff_login(two, store)
        dispatch(staff, path)
        if visit == 2:
            send(staff, path, "first", absent)
        missed = {**absent, "failed_attempts": visit - 1}
        race = together(
            (staff, f"{path}/deliver", "a", {}), (two, f"{path}/attempt", "b", missed)
        )
        with Session(database_engine()) as db:
            status = db.get_one(Shipment, UUID(path[-36:])).status
        if status == "returning":
            assert (visit, race) == (2, [200, 409])
            return
        # A first missed visit leaves the parcel on the road, so it may still arrive.
        assert status == "delivered" and race in ([200, 409], [200, 200][: 3 - visit])
        for number, body in enumerate((refuse, missed, back)):
            send(staff, path, f"late-{number}", body, 409)
    assert refunds(order_id) == []


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("once_more", [True, False])
def test_rides_count_as_visits_also_those_the_older_release_did_not_count(
    checkout_data: tuple[TestClient, str, list[int]], once_more: bool
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff:
        staff_login(staff, store)
        steer(staff, path, action="start", pace="demo")
        steer(staff, path, action="fail", revision=1, reason="Vắng")
        again = send(staff, path, "x", {**absent, "failed_attempts": 1}, 409)
        assert again["detail"]["code"] == "new_trip_required"
        steer(staff, path, action="start", pace="demo")
        rewind(5000)
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(Shipment)
                .where(Shipment.id == UUID(path[-36:]))
                .values(cash_delivery_attempts=0)
            )
            trip = db.get_one(DeliveryTrip, UUID(shown_trip(path)))
            trip.failed_at, trip.failed_reason = trip.started_at, "Vắng"
        # Two rides failed there: one more, or straight back to the store.
        if once_more:
            ride = steer(staff, path, action="start", pace="demo")
            assert ride["attempt"] == 3
            last = steer(staff, path, action="fail", revision=1, reason="Vắng")
            assert last["state"] == "returning"
            assert steps(path)[-1] == {"absent": 2}
        else:
            assert send(staff, path, "y", absent)["shipment_status"] == "returning"
        steer(staff, path, 409, action="start", pace="demo")
        send(staff, path, "z", back)
    assert len(refunds(order_id)) == 1


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("asked", ["before", "after"])
def test_one_parcel_back_keeps_the_fee_and_leaves_the_accepted_one_alone(
    shop: Shop, asked: str
) -> None:
    """2 items at 1,000,000 with 10,000 off by points, and a delivery fee of 100,000."""
    buyer, admin, sku, stores = shop
    grant(sku, 1_000)
    order_id = split_delivery(buyer, sku, stores, 1_000)
    accepted, lost = parcel_paths(buyer, order_id)
    deliver(admin, order_id, accepted[-36:])
    dispatch(admin, lost)
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert (detail["total_minor"], detail["fee_minor"]) == (2_090_000, 100_000)
    mine = next(
        index
        for index, unit in enumerate(detail["units"])
        if unit["shipment_id"] == accepted[-36:]
    )
    claim = ask_return(buyer, order_id, mine) if asked == "before" else ""
    assert ledger(order_id) == [("redeem", -1_000)]
    send(admin, lost, "a", refuse)
    # Half of the spent points come back; the accepted item earns only now.
    settled = [("redeem", -1_000), ("restore", 500)]
    assert ledger(order_id) == [("earn", 995), *settled] and points(buyer) == 500
    send(admin, lost, "b", back)
    assert refunds(order_id) == [(995_000, False, "due")]
    assert ledger(order_id) == [("earn", 995), *settled]
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert not detail["cancelled"]
    assert {row["id"]: row["status"] for row in detail["shipments"]} == {
        accepted[-36:]: "delivered",
        lost[-36:]: "returned",
    }
    assert lost[-36:] not in {
        unit["shipment_id"]
        for unit in detail["units"]
        if unit["id"] in {row["unit_id"] for row in detail["aftercare"]["return_units"]}
    }
    claim = claim or ask_return(buyer, order_id, mine)
    assert (
        decide_return(admin, order_id, claim, "approve", "receive", "settle") == 995_000
    )
    # Everything is back: all of the money but the fee, and each point once.
    assert refunds(order_id) == [(995_000, False, "due")] * 2
    assert ledger(order_id) == [
        ("earn", 995),
        ("redeem", -1_000),
        ("restore", 500),
        ("restore", 500),
        ("reverse", -995),
    ]
    assert points(buyer) == 1_000


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_split_discount_comes_back_to_the_last_dong(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    code = add_code(sku, kind="fixed", value=50_000)
    set_price(sku, 100_001)
    set_stock(sku, {stores[0]: 2, stores[1]: 1})
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2))
    body = pay_request(
        buyer,
        sku,
        3,
        delivery_locality=sku,
        delivery_address="Test address",
        discount_codes=[code],
    )
    placed = buyer.post("/api/orders", headers=cash_headers("split"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    detail = buyer.get(f"/api/orders/{order_id}").json()
    # The discount does not divide evenly: the items carry different shares.
    assert len({unit["net_minor"] for unit in detail["units"]}) == 2
    for path in parcel_paths(buyer, order_id):
        dispatch(admin, path)
        send(admin, path, f"a-{path[-36:]}", refuse)
        send(admin, path, f"b-{path[-36:]}", back)
        goods = sum(
            unit["net_minor"]
            for unit in detail["units"]
            if unit["shipment_id"] == path[-36:]
        )
        assert (goods, False, "due") in refunds(order_id)
    paid_back = [amount for amount, _, _ in refunds(order_id)]
    assert len(paid_back) == 2
    assert sum(paid_back) == detail["total_minor"] - 100_000


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_dispute_or_a_refusal_holds_the_refund_and_revenue_keeps_the_fee(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    order_id = split_delivery(buyer, sku, stores, 0)
    total, intent = 2_100_000, f"intent-{order_id}"

    class Provider(RefundProvider):
        def check_charge(self, intent_id: str) -> ChargeSnapshot:
            found = tuple(self.refunds.values())
            return ChargeSnapshot(
                intent_id, "VND", total, intent_id in self.disputed, found
            )

    def paid_back() -> dict[tuple[int | None, str], int]:
        with Session(database_engine()) as db:
            now = database_time(db)
            rows = money(True, now - timedelta(days=1), now + timedelta(days=1))
            found: dict[tuple[int | None, str], int] = {}
            for row in db.execute(select(rows.c.store, rows.c.kind, rows.c.refund)):
                key = (row.store, row.kind)
                found[key] = found.get(key, 0) + row.refund
            return found

    def state(refund_id: UUID) -> tuple[str, str | None]:
        with Session(database_engine()) as db:
            refund = db.get_one(Refund, refund_id)
            return refund.status, refund.review_reason

    def again(refund_id: UUID) -> None:
        with Session(database_engine()) as db, db.begin():
            refund = db.get_one(Refund, refund_id)
            refund.next_attempt_at = database_time(db) - timedelta(seconds=1)
        submit_refund(database_engine(), provider, refund_id)

    provider, engine = Provider(), database_engine()
    provider.disputed.add(intent)
    before = paid_back()
    for path in parcel_paths(buyer, order_id):
        # An open dispute never keeps the goods from the store.
        dispatch(admin, path)
        send(admin, path, f"a-{path[-36:]}", refuse)
        assert send(admin, path, f"b-{path[-36:]}", back)["shipment_status"] == (
            "returned"
        )
    with Session(engine) as db:
        first, second = db.scalars(
            select(Refund.id).where(Refund.order_id == order_id)
        ).all()
    submit_refund(engine, provider, first)
    assert state(first) == ("blocked", "dispute_open") and provider.sent == []
    assert paid_back() == before
    provider.disputed.clear()
    again(first)
    again(second)
    assert state(first)[0] == state(second)[0] == "succeeded"
    assert len(provider.sent) == 2
    after = paid_back()
    # Both items are paid back, each at its store, and the fee stays revenue.
    grown = {key: after[key] - before.get(key, 0) for key in after}
    assert {key: amount for key, amount in grown.items() if amount} == {
        (store, "accessory"): 1_000_000 for store in stores
    }
    with Session(engine) as db:
        order = db.get_one(Order, order_id)
        [exported] = [
            row
            for row in order_records(db, db.get_one(User, order.principal))
            if row["id"] == order_id
        ]
    assert [row["status"] for row in exported["shipments"]] == ["returned"] * 2
    assert [row["amount_minor"] for row in exported["refunds"]] == [1_000_000] * 2


@pytest.mark.parametrize("checkout_data", ["bike"], indirect=True)
def test_a_bike_with_a_finished_visit_comes_back_and_its_serial_is_free_again(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, _, total = pay_mixed_workshop(checkout_data, delivery=True)
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, total, "VND") == "sale"
        db.execute(
            update(Booking)
            .where(Booking.order_id == order_id)
            .values(state="completed")
        )
        order = db.get_one(Order, order_id)
        order.snapshot = {
            **order.snapshot,
            "request": {**order.snapshot["request"], "locale": "en"},
        }
    [path] = parcel_paths(buyer, order_id)
    [unit] = order_units(order_id)
    serial = uuid4().hex[:12].upper()
    with client("staff") as staff:
        staff_login(staff, stores[0])
        dispatch(staff, path)
        assert put_serial(staff, unit, order_id, serial=serial)[0] == 200
        send(staff, path, "a", refuse)
        send(staff, path, "b", back)
        # The work was done, so only the bike is paid back.
        assert refunds(order_id) == [(unit.net_minor, False, "due")]
        assert unit.net_minor < total - 150_000
        [mail] = [m for m in order_mails(order_id) if m.purpose == "notify_returned"]
        assert mail.subject == "Parcel back at the store"
        assert "delivery fee is not refunded" in mail.body
        # The next buyer of this very bike gets its serial.
        with client("next") as other:
            resold = card_order(other, sku, stores[0])
        capture(resold)
        collect(staff, resold)
        [again] = order_units(resold)
        assert put_serial(staff, again, resold, serial=serial)[0] == 200


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_refund_that_stripe_refuses_waits_for_staff_and_is_paid_once(
    shop: Shop,
) -> None:
    buyer, admin, sku, stores = shop
    order_id = split_delivery(buyer, sku, stores, 0)
    path = parcel_paths(buyer, order_id)[0]
    dispatch(admin, path)
    send(admin, path, "a", refuse)
    send(admin, path, "b", back)

    class Provider(RefundProvider):
        def check_charge(self, intent_id: str) -> ChargeSnapshot:
            found = tuple(self.refunds.values())
            return ChargeSnapshot(intent_id, "VND", 2_100_000, False, found)

    provider, engine = Provider(), database_engine()
    provider.status = "failed"
    with Session(engine) as db:
        refund_id = db.scalars(
            select(Refund.id).where(Refund.order_id == order_id)
        ).one()

    def later() -> None:
        pass_time(refund_id, timedelta(days=1))
        submit_refund(engine, provider, refund_id)

    for _ in range(5):
        later()
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    assert len(provider.sent) == 3
    # The goods stay taken back, and recording that again makes no second refund.
    assert send(admin, path, "b", back)["shipment_status"] == "returned"
    again = send(admin, path, "c", back, 409)
    assert again["detail"]["code"] == "parcel_return_unavailable"
    desk = admin.get(f"/api/admin/orders/{order_id}").json()
    assert desk["payment_reviews"] == ["refund_refused"]
    held = {"amount_minor": 1_000_000, "includes_delivery_fee": False}
    assert desk["refunds"] == [{**held, "status": "needs_review"}]
    provider.status = "succeeded"
    assert retry(admin, refund_id).status_code == 204
    later()
    later()
    assert refund_state(refund_id) == ("succeeded", None)
    assert [row.status for row in provider.refunds.values()].count("succeeded") == 1
    assert refunds(order_id) == [(1_000_000, False, "succeeded")]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_revenue_loses_the_goods_on_the_day_they_are_paid_back(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id = split_delivery(buyer, sku, stores, 0)
    path = parcel_paths(buyer, order_id)[0]
    dispatch(admin, path)
    send(admin, path, "a", refuse)
    send(admin, path, "b", back)
    # So far ahead that no other test has money there; nothing of this is kept.
    today = date(2072, 3, 10)

    def noon(days_ago: int) -> datetime:
        day = today - timedelta(days=days_ago)
        return datetime.combine(day, time(12), local_time)

    def by_day() -> dict[int, tuple[int, int]]:
        [report] = revenue_report(db, today, "30d", True).currencies
        return {
            (today - point.first_day).days: (
                point.captured_sales_minor,
                point.settled_sale_refunds_minor,
            )
            for point in report.points
            if point.captured_sales_minor or point.settled_sale_refunds_minor
        }

    with Session(database_engine()) as db:
        order = db.get_one(Order, order_id)
        order.snapshot = {**order.snapshot, "reserved_at": noon(5).isoformat()}
        refund = db.scalars(select(Refund).where(Refund.order_id == order_id)).one()
        db.flush()
        # The goods are back, but the money is still with the shop.
        assert by_day() == {5: (2_100_000, 0)}
        refund.status = "succeeded"
        db.add(
            RefundAttempt(
                key=uuid4().hex,
                refund_id=refund.id,
                generation=1,
                first_sent_at=noon(2),
                status="succeeded",
            )
        )
        db.flush()
        assert by_day() == {5: (2_100_000, 0), 2: (0, 1_000_000)}
        db.rollback()


def written(order_id: UUID, path: str) -> list[tuple[str, UUID, Any]]:
    """What the history of the order says about this parcel, oldest first."""
    with Session(database_engine()) as db:
        return [
            (row.operation.replace(path[-36:], "parcel"), row.actor_id, row.details)
            for row in db.scalars(
                select(OrderHistory)
                .where(
                    OrderHistory.order_id == order_id,
                    OrderHistory.operation.contains(path[-36:]),
                )
                .order_by(OrderHistory.id)
            )
        ]


def change_log(admin: TestClient, path: str) -> list[tuple[str, str, Any]]:
    """What an administrator reads about this parcel, oldest first."""
    page = admin.get("/api/admin/audit?limit=100").json()["entries"]
    return [
        (row["action"], row["actor_id"], row["details"])
        for row in reversed(page)
        if row["subject_id"] == path[-36:]
    ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_history_names_who_recorded_each_step_and_why(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("two") as two, client("boss") as boss:
        first, second = staff_login(staff, store), staff_login(two, store)
        staff_login(boss, None)
        dispatch(staff, path)
        send(staff, path, "a", absent)
        send(two, path, "b", {**absent, "failed_attempts": 1, "reason": "Đi xa"})
        send(staff, path, "c", {**back, "condition": "quarantine"})
        log = change_log(boss, path)
    assert written(order_id, path)[1:] == [
        ("cash:absent:parcel:1", first, {"store_id": store, "reason": "Vắng"}),
        ("cash:absent:parcel:2", second, {"store_id": store, "reason": "Đi xa"}),
        (
            "cash:return:parcel",
            first,
            {"store_id": store, "reason": "Còn nguyên", "condition": "quarantine"},
        ),
    ]
    assert log[1:] == [
        ("shipment.miss", str(first), {"absent": 1}),
        ("shipment.miss", str(second), {"absent": 2}),
        ("shipment.miss", str(first), {"return": 1}),
    ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("ride", [False, True])
def test_a_visit_missed_and_then_delivered_the_same_day_shows_both(
    checkout_data: tuple[TestClient, str, list[int]], ride: bool
) -> None:
    """The second visit may follow at once. The first one stays in the history."""
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("boss") as boss:
        actor = staff_login(staff, store)
        staff_login(boss, None)
        if ride:
            steer(staff, path, action="start", pace="demo")
            steer(staff, path, action="fail", revision=1, reason="Vắng")
        else:
            dispatch(staff, path)
            send(staff, path, "a", absent)
        done = staff.post(f"{path}/deliver", headers=headers)
        assert done.status_code == 200, done.text
        log = change_log(boss, path)
    assert [row[0] for row in written(order_id, path)[-2:]] == [
        "cash:absent:parcel:1",
        "deliver:parcel",
    ]
    assert log[-2:] == [
        ("shipment.miss", str(actor), {"absent": 1}),
        ("shipment.deliver", str(actor), None),
    ]
    [parcel] = buyer.get(f"/api/orders/{order_id}").json()["shipments"]
    assert (parcel["status"], parcel["cash_delivery_attempts"]) == ("delivered", 1)
    assert refunds(order_id) == []
