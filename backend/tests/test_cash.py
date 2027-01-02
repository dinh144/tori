from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_checkout import (
    add_code,
    headers,
    make_overdue,
    order_mails,
    origin,
    pay_request,
    pickup_slot,
    purposes,
    quote_mixed_workshop,
    set_price,
    staff_login,
)

from tori import staff_pickup_queue
from tori.account_mail import mails_per_recipient, recipient_allowed
from tori.aftercare import reserve_refund
from tori.auth import half_hour, passwords
from tori.checkout import cash_phone
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Appointment,
    CaptureDecision,
    DeliveryCoverage,
    DeliveryLocality,
    DiscountCode,
    Inventory,
    Order,
    OrderAction,
    OrderHistory,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    PickupSlot,
    Refund,
    ReturnClaim,
    Shipment,
    ShippingWeightBand,
    StockMovement,
    Store,
    User,
    Variant,
)
from tori.orders import decide_capture, expire_due
from tori.rates import database_time, local_time
from tori.refunds import ChargeSnapshot, ProviderRefund, submit_refund

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


def sign_in(
    client: TestClient, *, email: str | None = None, verified: bool = True
) -> str:
    email = email or f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(
                email=email,
                password_hash=passwords.hash("local-test"),
                email_verified_at=database_time(db) if verified else None,
            )
        )
    login = client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": email, "password": "local-test"},
    )
    assert login.status_code == 200, login.text
    return email


def cash_headers(key: str) -> dict[str, str]:
    return {**headers, "Idempotency-Key": key}


def test_cash_order_confirmation_keeps_to_the_inbox_cap_of_its_account(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    guest, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    # One window for the whole test, also across a :00 or :30 boundary.
    window = half_hour()
    monkeypatch.setattr("tori.account_mail.half_hour", lambda: window)
    victim = f"victim-{sku}@example.test"

    def place(client: TestClient, store: int) -> UUID:
        slot_id = pickup_slot(store)
        body = pay_request(
            client, sku, 1, pickup_store_id=store, pickup_slot_id=slot_id
        )
        quoted = client.post(
            "/api/quotes",
            headers=headers,
            json={
                "checkout_id": body["checkout_id"],
                "revision": body["revision"],
                "locale": "en",
                "pickup_store_id": store,
                "pickup_slot_id": slot_id,
                "payment_method": "cash_pickup",
            },
        )
        assert quoted.status_code == 201, quoted.text
        body = {
            **body,
            "quote_id": quoted.json()["quote_id"],
            "payment_method": "cash_pickup",
            "email": victim,
        }
        placed = client.post("/api/orders", headers=cash_headers(sku), json=body)
        assert placed.status_code == 201, placed.text
        return UUID(placed.json()["order_id"])

    def confirmations(order_id: UUID) -> list[str]:
        with Session(database_engine()) as db:
            return list(
                db.scalars(
                    select(OutboxJob.kind).where(
                        OutboxJob.order_id == order_id,
                        OutboxJob.kind == "confirm_order",
                    )
                )
            )

    sender = sign_in(guest)
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalar(select(User.id).where(User.email == sender))
        for _ in range(mails_per_recipient):
            assert recipient_allowed(db, victim, f"order_mail:{user_id}")
    capped = place(guest, stores[0])
    assert confirmations(capped) == []
    assert f"order={capped}" in caplog.text and victim not in caplog.text
    # Another account still reaches the same inbox.
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        sign_in(other)
        sent = place(other, stores[1])
    assert confirmations(sent) == ["confirm_order"]


@pytest.mark.parametrize("pickup_index", [0, 1])
def test_cash_pickup_exact_amount_store_and_replay(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    pickup_index: int,
) -> None:
    guest, sku, stores = checkout_data
    sign_in(guest, email=f"{sku}@example.test")
    store = stores[pickup_index]
    slot_id = pickup_slot(store)
    body = pay_request(guest, sku, 1, pickup_store_id=store, pickup_slot_id=slot_id)
    body["email"] = f"{sku}@example.test"
    selection = {
        "checkout_id": body["checkout_id"],
        "revision": body["revision"],
        "locale": "en",
        "pickup_store_id": store,
        "pickup_slot_id": slot_id,
        "payment_method": "cash_pickup",
    }
    monkeypatch.delenv("TORI_CASH_ENABLED", raising=False)
    assert guest.get("/api/checkout/payment-methods").json()["cash_methods"] == []
    disabled = guest.post("/api/quotes", headers=headers, json=selection)
    assert (
        disabled.status_code == 409
        and disabled.json()["detail"]["code"] == "cash_disabled"
    )
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    assert guest.get("/api/checkout/payment-methods").json()["cash_methods"] == [
        "cash_pickup",
        "cash_delivery",
    ]
    quoted = guest.post("/api/quotes", headers=headers, json=selection)
    assert quoted.status_code == 201, quoted.text
    quote = quoted.json()
    assert quote["currency"] == "VND" and quote["rate_id"] is None
    amount = quote["total_minor"]
    assert amount == 6_500_125
    body["quote_id"] = quote["quote_id"]
    assert (
        guest.post("/api/orders", headers=cash_headers("mismatch"), json=body).json()[
            "detail"
        ]["code"]
        == "payment_method_changed"
    )
    body["payment_method"] = "cash_pickup"
    accepted = guest.post("/api/orders", headers=cash_headers("purchase"), json=body)
    assert accepted.status_code == 201, accepted.text
    order_id = UUID(accepted.json()["order_id"])
    assert accepted.json()["cash"] == {
        "method": "cash_pickup",
        "state": "cash_due",
        "amount_minor": amount,
        "currency": "VND",
        "deposit_minor": 0,
    }
    assert (
        guest.post(
            "/api/orders",
            headers=cash_headers("purchase"),
            json={**body, "payment_method": "cash_delivery"},
        ).json()["detail"]["code"]
        == "idempotency_conflict"
    )
    with Session(database_engine()) as db:
        slot = db.get(PickupSlot, slot_id)
        assert slot is not None
        assert datetime.fromisoformat(
            accepted.json()["deadline"]
        ) == slot.ends_at + timedelta(hours=24)
        assert db.scalars(
            select(OutboxJob.kind).where(
                OutboxJob.order_id == order_id,
                ~OutboxJob.kind.startswith("push_"),
            )
        ).all() == ["confirm_order"]
        assert (
            db.scalar(
                select(CaptureDecision).where(CaptureDecision.order_id == order_id)
            )
            is None
        )
    with (
        TestClient(app, base_url=origin, client=(f"cash-staff-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"cash-other-{sku}", 5000)) as other,
    ):
        staff_login(staff, store)
        staff_login(other, stores[1 - pickup_index])
        desk = f"/api/admin/orders/{order_id}"
        path = f"{desk}/cash/pickup"
        before = staff.get(desk).json()
        assert before["cash"]["state"] == "cash_due"
        assert before["total_minor"] == before["amount_due_minor"] == amount
        assert before["payment_method"] == "cash_pickup"
        assert before["payment_status"] == "unpaid"
        assert before["pickup"]["collected_at"] is None
        assert before["customer_email"] is None
        assert before["customer_phone"] is None
        assert other.get(desk).status_code == 404
        assert guest.get(desk).status_code == 403
        assert staff.post(f"{desk}/collect", headers=headers).status_code == 409
        receipt = {
            "action": "collect",
            "amount_minor": amount,
            "reference": "register 1",
        }
        assert (
            other.post(path, headers=cash_headers("cash"), json=receipt).status_code
            == 404
        )
        assert (
            staff.post(
                path,
                headers=cash_headers("cash"),
                json={**receipt, "amount_minor": amount - 1},
            ).json()["detail"]["code"]
            == "cash_amount_mismatch"
        )
        assert (
            guest.get(f"/api/orders/{order_id}").json()["cash"]["state"] == "cash_due"
        )
        monkeypatch.delenv("TORI_CASH_ENABLED")
        collected = staff.post(path, headers=cash_headers("cash"), json=receipt)
        assert collected.status_code == 200, collected.text
        assert collected.json()["cash"]["state"] == "cash_received"
        cash_record = staff.get(desk).json()["cash_receipt"]
        assert cash_record["amount_minor"] == amount
        assert cash_record["recorded_by"].endswith("@example.test")
        assert cash_record["store_id"] == store
        after = staff.get(desk).json()
        assert after["payment_status"] == "paid"
        assert after["amount_due_minor"] == 0
        assert after["pickup"]["collected_at"] == collected.json()["recorded_at"]
        assert (
            staff.post(path, headers=cash_headers("cash"), json=receipt).json()
            == collected.json()
        )
        assert (
            staff.post(
                path,
                headers=cash_headers("cash"),
                json={**receipt, "amount_minor": amount + 1},
            ).json()["detail"]["code"]
            == "idempotency_conflict"
        )
        assert (
            staff.post(path, headers=cash_headers("repeat"), json=receipt).status_code
            == 409
        )
    with Session(database_engine()) as db:
        payment = db.get(Payment, order_id)
        assert (
            payment is not None
            and payment.provider_intent_id is None
            and payment.provider_session_id is None
        )
        assert [
            (row.source, row.amount_minor)
            for row in db.scalars(
                select(CaptureDecision).where(CaptureDecision.order_id == order_id)
            )
        ] == [("cash", amount)]
    with TestClient(app, base_url=origin, client=(f"cash-guest-{sku}", 5000)) as fresh:
        assert fresh.get(f"/api/orders/{order_id}").status_code == 401
    detail = guest.get(f"/api/orders/{order_id}").json()
    assert detail["cash"]["state"] == "cash_received"


def test_cash_last_unit_and_expiry_racing_collection(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guest, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    engine = database_engine()
    with (
        TestClient(app, base_url=origin) as second,
        TestClient(app, base_url=origin, client=(f"cash-race-{sku}", 5000)) as staff,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        sign_in(guest)
        sign_in(second)
        bodies = [
            {
                **pay_request(
                    buyer,
                    sku,
                    1,
                    pickup_store_id=stores[0],
                    pickup_slot_id=pickup_slot(stores[0]),
                    payment_method="cash_pickup",
                ),
                "payment_method": "cash_pickup",
            }
            for buyer in (guest, second)
        ]
        reserve_barrier = Barrier(2)

        def purchase(buyer: TestClient, body: dict[str, str | int]) -> HTTPResponse:
            reserve_barrier.wait(timeout=10)
            result: HTTPResponse = buyer.post(
                "/api/orders", headers=cash_headers("last"), json=body
            )
            return result

        orders = [
            pool.submit(purchase, buyer, body)
            for buyer, body in zip((guest, second), bodies, strict=True)
        ]
        results = [order.result(timeout=15) for order in orders]
        assert sorted(result.status_code for result in results) == [201, 409]
        accepted = next(
            result.json() for result in results if result.status_code == 201
        )
        order_id = UUID(accepted["order_id"])
        staff_login(staff, stores[0])
        expiry_barrier = Barrier(2)

        def sweep() -> int:
            expiry_barrier.wait(timeout=10)
            return expire_due(engine, cash_only=True)

        def collect_cash() -> HTTPResponse:
            expiry_barrier.wait(timeout=10)
            result: HTTPResponse = staff.post(
                f"/api/admin/orders/{order_id}/cash/pickup",
                headers=cash_headers("race"),
                json={
                    "action": "collect",
                    "amount_minor": accepted["cash"]["amount_minor"],
                },
            )
            return result

        with Session(engine) as db, db.begin():
            order = db.get(Order, order_id, with_for_update=True)
            assert order is not None
            order.deadline = database_time(db)
        expired = pool.submit(sweep)
        collected = pool.submit(collect_cash)
        assert collected.result(timeout=15).status_code == 409
        assert expired.result(timeout=15) == 1
    assert expire_due(engine, cash_only=True) == 0
    with Session(engine) as db:
        payment, appointment = db.get(Payment, order_id), db.get(Appointment, order_id)
        assert payment is not None and payment.state == "void"
        assert appointment is not None and appointment.state == "released"
        assert (
            db.scalar(
                select(CaptureDecision).where(CaptureDecision.order_id == order_id)
            )
            is None
        )
        assert db.scalars(
            select(StockMovement.physical_delta).where(
                StockMovement.order_id == order_id,
                StockMovement.operation == "cash:expired",
            )
        ).all() == [1]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    "failed_actions", [(), ("refuse",), ("absent", "absent"), ("absent", "collect")]
)
def test_cash_delivery_policy_and_failed_receipt(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    failed_actions: tuple[str, ...],
) -> None:
    guest, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(guest)
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=1))
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=100_000)
        )
    set_price(sku, 900_000)
    card = pay_request(
        guest, sku, 1, delivery_locality=sku, delivery_address="Test address"
    )
    selection: dict[str, object] = {
        "checkout_id": card["checkout_id"],
        "revision": card["revision"],
        "locale": "vi",
        "delivery_locality": sku,
        "delivery_address": "Test address",
        "payment_method": "cash_delivery",
    }
    cap = guest.post("/api/quotes", headers=headers, json=selection)
    assert cap.status_code == 409 and cap.json()["detail"]["code"] == "cash_ineligible"
    assert cap.json()["detail"]["reason"] == "delivery_total"
    code = add_code(sku, kind="fixed", value=2)
    selection["discount_codes"] = [code]
    quoted = guest.post("/api/quotes", headers=headers, json=selection)
    assert quoted.status_code == 201, quoted.text
    assert quoted.json()["total_minor"] == 999_998
    body = {
        **card,
        "payment_method": "cash_delivery",
        "quote_id": quoted.json()["quote_id"],
    }
    with Session(database_engine()) as db, db.begin():
        discount = db.get(DiscountCode, code)
        assert discount is not None
        discount.value = 1
        discount.revision += 1
    stale = guest.post("/api/orders", headers=cash_headers("stale"), json=body)
    assert (
        stale.status_code == 409 and stale.json()["detail"]["code"] == "quote_changed"
    )
    fresh = guest.post("/api/quotes", headers=headers, json=selection)
    assert fresh.status_code == 201, fresh.text
    accepted = guest.post(
        "/api/orders",
        headers=cash_headers("cod"),
        json={**body, "quote_id": fresh.json()["quote_id"]},
    )
    assert accepted.status_code == 201, accepted.text
    order_id = UUID(accepted.json()["order_id"])
    detail = guest.get(f"/api/orders/{order_id}").json()
    shipment = detail["shipments"][0]["id"]
    if not failed_actions:
        cancelled = guest.post(
            f"/api/orders/{order_id}/shipments/{shipment}/cancel",
            headers=cash_headers("cancel"),
            json={"revision": detail["revision"]},
        )
        assert cancelled.status_code == 200, cancelled.text
        assert (
            cancelled.json()["refund_minor"] == 0
            and not cancelled.json()["refund_pending"]
        )
        cancelled_detail = guest.get(f"/api/orders/{order_id}").json()
        assert (
            cancelled_detail["cash"]["state"] == "void"
            and not cancelled_detail["refunds"]
        )
        assert cancelled_detail["units"][0]["disposition"] == "restored"
        return
    path = f"/api/admin/orders/{order_id}/shipments/{shipment}"
    with TestClient(
        app, base_url=origin, client=(f"cash-delivery-{sku}", 5000)
    ) as staff:
        staff_login(staff, stores[0])
        assert (
            staff.post(
                f"{path}/dispatch", headers=headers, json={"tracking": "demo"}
            ).status_code
            == 200
        )
        assert staff.post(f"{path}/deliver", headers=headers).status_code == 409
        for index, action in enumerate(failed_actions, start=1):
            if action == "collect":
                receipt = staff.post(
                    f"{path}/cash",
                    headers=cash_headers("retry-collect"),
                    json={"action": action, "amount_minor": detail["total_minor"]},
                )
                assert receipt.status_code == 200, receipt.text
                assert receipt.json()["shipment_status"] == "delivered"
                assert purposes(order_id) == ["confirm_order", "notify_delivered"]
                assert receipt.json()["cash"]["state"] == "cash_received"
                return
            result = staff.post(
                f"{path}/cash",
                headers=cash_headers(f"attempt-{index}"),
                json={
                    "action": action,
                    "reason": "No handover",
                    **({"failed_attempts": index - 1} if action == "absent" else {}),
                },
            )
            assert result.status_code == 200, result.text
            assert result.json()["failed_attempts"] == index
            last = index == len(failed_actions)
            assert result.json()["shipment_status"] == (
                "returning" if last else "shipped"
            )
            assert guest.get(f"/api/orders/{order_id}").json()["cancelled"] is last
        assert (
            staff.post(
                f"{path}/cash",
                headers=cash_headers("late"),
                json={"action": "collect", "amount_minor": 999_999},
            ).status_code
            == 409
        )
        with Session(database_engine()) as db:
            assert (
                db.scalar(
                    select(StockMovement).where(
                        StockMovement.order_id == order_id,
                        StockMovement.physical_delta > 0,
                    )
                )
                is None
            )
        inspection = {"action": "return", "condition": "saleable", "reason": "Unopened"}
        returned = staff.post(
            f"{path}/cash", headers=cash_headers("intake"), json=inspection
        )
        assert returned.status_code == 200, returned.text
        assert (
            returned.json()["shipment_status"] == "returned"
            and returned.json()["cash"]["state"] == "void"
        )
        assert guest.get(f"/api/orders/{order_id}").json()["cancelled"] is True
        assert (
            staff.post(
                f"{path}/cash", headers=cash_headers("intake"), json=inspection
            ).json()
            == returned.json()
        )
    with Session(database_engine()) as db:
        assert db.scalars(
            select(StockMovement.physical_delta).where(
                StockMovement.order_id == order_id, StockMovement.physical_delta > 0
            )
        ).all() == [1]
        assert (
            db.scalar(
                select(CaptureDecision).where(CaptureDecision.order_id == order_id)
            )
            is None
        )


def test_cash_refund_cap_counter_payout_and_revenue(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guest, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(guest)
    code = add_code(sku, kind="fixed", value=125)
    body = pay_request(
        guest,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        payment_method="cash_pickup",
        discount_codes=[code],
    )
    accepted = guest.post(
        "/api/orders",
        headers=cash_headers("refund-order"),
        json={**body, "payment_method": "cash_pickup"},
    )
    assert accepted.status_code == 201, accepted.text
    order_id = UUID(accepted.json()["order_id"])
    buyer_path = f"/api/orders/{order_id}"
    desk = f"/api/admin/orders/{order_id}"
    amount = accepted.json()["cash"]["amount_minor"]
    assert amount == 6_500_000
    with TestClient(app, base_url=origin, client=(f"cash-admin-{sku}", 5000)) as admin:
        staff_login(admin, None)

        def revenue() -> tuple[int, int]:
            return next(
                (
                    (row["captured_sales_minor"], row["settled_sale_refunds_minor"])
                    for row in admin.get("/api/admin/revenue").json()
                    if row["currency"] == "VND"
                ),
                (0, 0),
            )

        sales_before, refunds_before = revenue()
        collect = admin.post(
            f"{desk}/cash/pickup",
            headers=cash_headers("tender"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert collect.status_code == 200, collect.text
        assert revenue() == (sales_before + amount, refunds_before)
        with Session(database_engine()) as db, db.begin():
            discount = db.get(DiscountCode, code)
            assert discount is not None
            discount.value = 1000
            discount.revision += 1
        detail = guest.get(buyer_path).json()
        returned = guest.post(
            f"{buyer_path}/returns",
            headers=cash_headers("return"),
            json={
                "unit_ids": [detail["units"][0]["id"]],
                "reason": "Unused",
                "revision": detail["revision"],
            },
        )
        assert returned.status_code == 201, returned.text
        claim = returned.json()["claim_ids"][0]
        for action in ("approve", "receive", "settle"):
            result = admin.post(
                f"{desk}/returns/{claim}",
                headers=cash_headers(action),
                json={
                    "action": action,
                    "condition": "saleable",
                    "verified_issue": "unused",
                    "reason": "Unused",
                },
            )
            assert result.status_code == 200, result.text
        assert result.json()["refund_minor"] == amount
        assert revenue() == (sales_before + amount, refunds_before)
        refund = admin.get(desk).json()["cash_refunds"][0]
        assert refund["status"] == "cash_due"
        with Session(database_engine()) as db, db.begin():
            order = db.get(Order, order_id, with_for_update=True)
            capture = db.get(CaptureDecision, f"cash:{order_id}", with_for_update=True)
            assert order is not None and capture is not None
            with pytest.raises(HTTPException) as cap:
                reserve_refund(
                    db, order, capture, "overflow-cash-refund", [], service_amount=1
                )
            assert "refund_balance_unavailable" in str(cap.value.detail)

        class NoProviderCalls:
            def check_charge(self, intent_id: str) -> ChargeSnapshot:
                pytest.fail("cash refund must not check a Stripe charge")

            def submit(
                self, intent_id: str, amount_minor: int, key: str
            ) -> ProviderRefund:
                pytest.fail("cash refund must not submit to Stripe")

        submit_refund(database_engine(), NoProviderCalls(), UUID(refund["id"]))
        payout = f"{desk}/cash/refunds/{refund['id']}/pay"
        assert (
            admin.post(
                payout, headers=cash_headers("pay"), json={"amount_minor": amount + 1}
            ).status_code
            == 409
        )
        paid = admin.post(
            payout, headers=cash_headers("pay"), json={"amount_minor": amount}
        )
        assert paid.status_code == 200 and paid.json()["status"] == "succeeded", (
            paid.text
        )
        assert (
            admin.post(
                payout, headers=cash_headers("pay"), json={"amount_minor": amount}
            ).json()
            == paid.json()
        )
        already_paid = admin.post(
            payout, headers=cash_headers("new-key"), json={"amount_minor": amount}
        )
        assert already_paid.status_code == 409
        assert already_paid.json()["detail"] == {"code": "cash_refund_not_due"}
        assert revenue() == (sales_before + amount, refunds_before + amount)


def pickup_order(
    buyer: TestClient, sku: str, store: int, key: str = "order", quantity: int = 1
) -> tuple[UUID, int]:
    body = pay_request(
        buyer,
        sku,
        quantity,
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
        payment_method="cash_pickup",
    )
    accepted = buyer.post(
        "/api/orders",
        headers=cash_headers(key),
        json={**body, "payment_method": "cash_pickup"},
    )
    assert accepted.status_code == 201, accepted.text
    return UUID(accepted.json()["order_id"]), accepted.json()["cash"]["amount_minor"]


def delivery_zone(sku: str, store: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(DeliveryCoverage(locality=sku, store_id=store, lead_days=1))
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=50_000, fee_vnd=100_000)
        )


def delivery_order(
    buyer: TestClient, sku: str, staff: TestClient | None = None
) -> tuple[UUID, str, int]:
    body = pay_request(
        buyer,
        sku,
        1,
        delivery_locality=sku,
        delivery_address="Test address",
        payment_method="cash_delivery",
    )
    accepted = buyer.post(
        "/api/orders",
        headers=cash_headers("delivery-order"),
        json={**body, "payment_method": "cash_delivery"},
    )
    assert accepted.status_code == 201, accepted.text
    order_id = UUID(accepted.json()["order_id"])
    shipment = buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]["id"]
    path = f"/api/admin/orders/{order_id}/shipments/{shipment}"
    if staff is not None:
        sent = staff.post(
            f"{path}/dispatch", headers=headers, json={"tracking": "demo"}
        )
        assert sent.status_code == 200, sent.text
    return order_id, path, accepted.json()["cash"]["amount_minor"]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    ("locale", "comma", "code", "pay"),
    [
        (
            "vi",
            ".",
            "Mã đơn hàng",
            "Hãy trả số tiền này bằng tiền mặt cho người giao khi nhận hàng.",
        ),
        (
            "en",
            ",",
            "Order code",
            "Pay this amount in cash to the courier when your order arrives.",
        ),
    ],
)
def test_the_mail_of_an_order_paid_at_the_door_says_what_to_pay(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    locale: str,
    comma: str,
    code: str,
    pay: str,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    order_id, _, amount = delivery_order(buyer, sku)
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        words = {**order.snapshot["request"], "locale": locale}
        order.snapshot = {**order.snapshot, "request": words}
        name = db.scalars(
            select(OrderLine.name).where(OrderLine.order_id == order_id)
        ).one()
    [mail] = order_mails(order_id)
    assert amount >= 200_000
    lines = mail.body.splitlines()
    assert f"{amount:,} ₫".replace(",", comma) in [
        line.partition("\t")[2] for line in lines
    ]
    for part in (
        f"{code}\t{order_id.hex[:8].upper()}",
        f"1 × {name}",
        pay,
    ):
        assert part in lines
    assert "Test address" not in mail.body


def on_hand(sku: str) -> list[tuple[int, int]]:
    with Session(database_engine()) as db:
        return [
            (row.on_hand, row.held)
            for row in db.scalars(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Variant.sku == sku)
                .order_by(Inventory.store_id)
            )
        ]


def history(order_id: UUID, operation: str) -> list[tuple[UUID, dict[str, object]]]:
    with Session(database_engine()) as db:
        return [
            (row.actor_id, row.details or {})
            for row in db.scalars(
                select(OrderHistory).where(
                    OrderHistory.order_id == order_id,
                    OrderHistory.operation.startswith(operation),
                )
            )
        ]


def together(*calls: tuple[TestClient, str, str, dict[str, object]]) -> list[int]:
    barrier = Barrier(len(calls))

    def send(call: tuple[TestClient, str, str, dict[str, object]]) -> int:
        client, path, key, body = call
        barrier.wait(timeout=10)
        result: HTTPResponse = client.post(path, headers=cash_headers(key), json=body)
        return result.status_code

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return sorted(pool.map(send, calls))


def test_cash_pickup_has_no_cap_but_needs_stock_at_the_store(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    # Cash must keep working when card payment is not configured.
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    set_price(sku, 250_000_000)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    assert amount == 250_000_000
    assert on_hand(sku) == [(0, 0), (1, 0)]
    with TestClient(app, base_url=origin) as late:
        sign_in(late)
        cart = late.get("/api/cart").json()
        cart = late.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": 1,
            },
        ).json()
        refused = late.post(
            "/api/quotes",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                "pickup_store_id": stores[0],
                "payment_method": "cash_pickup",
            },
        )
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "cash_ineligible"
    with (
        Session(database_engine()) as db,
        db.begin(),
        pytest.raises(ValueError, match="Cash order"),
    ):
        decide_capture(db, order_id, f"intent-{sku}", amount, "VND")


@pytest.mark.parametrize(
    "checkout_data",
    ["bike", "part", "helmet", "tool", "wear", "electronics"],
    indirect=True,
)
def test_cash_delivery_refuses_every_other_kind(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    card = pay_request(
        buyer, sku, 1, delivery_locality=sku, delivery_address="Test address"
    )
    refused = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": card["checkout_id"],
            "revision": card["revision"],
            "locale": "vi",
            "delivery_locality": sku,
            "delivery_address": "Test address",
            "payment_method": "cash_delivery",
        },
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "cash_ineligible"
    assert refused.json()["detail"]["reason"] == "delivery_goods"


def test_cash_refuses_an_order_with_a_workshop_service(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, _, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    # The same cart can be paid by card, so only the way of paying is refused.
    cart, card, _ = quote_mixed_workshop(checkout_data)
    assert card.status_code == 201, card.text
    order = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quote_id": card.json()["quote_id"],
        "email": "service@example.test",
        "name": "Buyer",
        "phone": "0900000000",
    }
    destination = {
        "pickup_store_id": stores[0],
        "pickup_slot_id": card.json()["pickup_slot_id"],
    }
    selection = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "locale": "vi",
        "payment_method": "cash_pickup",
    }
    for path in ("/api/quotes/preview", "/api/quotes"):
        refused = buyer.post(path, headers=headers, json={**selection, **destination})
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["code"] == "cash_ineligible"
        assert refused.json()["detail"]["reason"] == "services"
    # Nor does the quote for the card place a cash order.
    placed = buyer.post(
        "/api/orders",
        headers=cash_headers("services"),
        json={**order, "payment_method": "cash_pickup"},
    )
    assert placed.status_code == 409, placed.text
    with Session(database_engine()) as db:
        assert (
            db.scalar(
                select(Order.id).where(Order.checkout_id == UUID(cart["checkout_id"]))
            )
            is None
        )


def test_cash_pickup_refusal_restores_once_and_records_who(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    path = f"/api/admin/orders/{order_id}/cash/pickup"
    refusal: dict[str, object] = {"action": "refuse", "reason": "Changed mind"}
    with (
        TestClient(app, base_url=origin, client=(f"refuse-a-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"refuse-b-{sku}", 5000)) as peer,
        TestClient(app, base_url=origin, client=(f"refuse-c-{sku}", 5000)) as other,
    ):
        actors = {staff_login(staff, stores[0]), staff_login(peer, stores[0])}
        staff_login(other, stores[1])
        assert (
            buyer.post(path, headers=cash_headers("no"), json=refusal).status_code
            == 403
        )
        assert (
            other.post(path, headers=cash_headers("no"), json=refusal).status_code
            == 404
        )
        assert (
            staff.post(
                path, headers=cash_headers("no"), json={"action": "refuse"}
            ).status_code
            == 422
        )
        assert on_hand(sku) == [(0, 0), (1, 0)]
        assert together(
            (staff, path, "one", refusal), (peer, path, "two", refusal)
        ) in ([200, 409],)
        assert (
            staff.post(
                path,
                headers=cash_headers("late"),
                json={"action": "collect", "amount_minor": amount},
            ).status_code
            == 409
        )
    assert on_hand(sku) == [(1, 0), (1, 0)]
    ((actor, details),) = history(order_id, "cash:pickup_refused")
    assert actor in actors
    assert details == {"store_id": stores[0], "reason": "Changed mind"}
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["state"] == "closed" and detail["cash"]["state"] == "void"


def test_two_staff_collect_the_same_cash_once(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    path = f"/api/admin/orders/{order_id}/cash/pickup"
    receipt: dict[str, object] = {"action": "collect", "amount_minor": amount}
    with (
        TestClient(app, base_url=origin, client=(f"collect-a-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"collect-b-{sku}", 5000)) as peer,
    ):
        actors = {staff_login(staff, stores[0]), staff_login(peer, stores[0])}
        for wrong in (amount + 1, amount - 1, 0, -amount, str(amount)):
            assert staff.post(
                path,
                headers=cash_headers("wrong"),
                json={"action": "collect", "amount_minor": wrong},
            ).status_code in (409, 422)
        assert together(
            (staff, path, "same", receipt), (peer, path, "same", receipt)
        ) == [200, 409]
    with Session(database_engine()) as db:
        (capture,) = db.scalars(
            select(CaptureDecision).where(CaptureDecision.order_id == order_id)
        )
        assert capture.amount_minor == amount
    ((actor, details),) = history(order_id, "collect")
    assert actor in actors
    assert details == {"store_id": stores[0], "amount_minor": amount}


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_two_staff_report_one_absence_once_and_damage_is_quarantined(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    with (
        TestClient(app, base_url=origin, client=(f"absent-a-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"absent-b-{sku}", 5000)) as peer,
        TestClient(app, base_url=origin, client=(f"absent-c-{sku}", 5000)) as other,
    ):
        staff_login(staff, stores[0])
        staff_login(peer, stores[0])
        staff_login(other, stores[1])
        order_id, shipment_path, amount = delivery_order(buyer, sku, staff)
        path = f"{shipment_path}/cash"
        absence: dict[str, object] = {
            "action": "absent",
            "failed_attempts": 0,
            "reason": "Nobody home",
        }
        damaged = {"action": "return", "condition": "quarantine", "reason": "Wet box"}
        assert (
            buyer.post(path, headers=cash_headers("no"), json=absence).status_code
            == 403
        )
        assert (
            other.post(path, headers=cash_headers("no"), json=absence).status_code
            == 404
        )
        assert (
            staff.post(path, headers=cash_headers("no"), json=damaged).status_code
            == 409
        )
        assert (
            staff.post(
                path,
                headers=cash_headers("no"),
                json={"action": "collect", "amount_minor": amount - 1},
            ).json()["detail"]["code"]
            == "cash_amount_mismatch"
        )
        assert together(
            (staff, path, "visit-a", absence), (peer, path, "visit-b", absence)
        ) == [200, 409]
        # A dispatched parcel is outside the store, so the deadline cannot restock it.
        make_overdue(order_id)
        assert expire_due(database_engine(), cash_only=True) == 0
        refused = staff.post(
            path,
            headers=cash_headers("refuse"),
            json={"action": "refuse", "reason": "Did not want it"},
        )
        assert refused.status_code == 200, refused.text
        assert refused.json()["shipment_status"] == "returning"
        assert refused.json()["failed_attempts"] == 2
        assert (
            staff.post(path, headers=cash_headers("damaged"), json=damaged).status_code
            == 200
        )
        assert (
            peer.post(path, headers=cash_headers("again"), json=damaged).status_code
            == 409
        )
    assert on_hand(sku) == [(0, 0), (1, 0)]
    unit = buyer.get(f"/api/orders/{order_id}").json()["units"][0]
    assert unit["disposition"] == "quarantined"
    assert len(history(order_id, "cash:absent")) == 1


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_same_day_cash_delivery_gets_a_full_day(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 500_000)
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        route = db.get(DeliveryCoverage, (sku, stores[0]))
        assert route is not None
        route.lead_days = 0
        now = (database_time(db).astimezone(local_time) + timedelta(days=1)).replace(
            hour=23, minute=59, second=0, microsecond=0
        )
    monkeypatch.setattr("tori.checkout.database_time", lambda db: now)
    order_id, _, _ = delivery_order(buyer, sku)
    with Session(database_engine()) as db:
        order = db.get(Order, order_id)
        assert order is not None and order.deadline == now + timedelta(hours=24)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_cash_delivery_not_dispatched_in_time_expires(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    order_id, path, _ = delivery_order(buyer, sku)
    make_overdue(order_id)
    with TestClient(app, base_url=origin, client=(f"late-{sku}", 5000)) as staff:
        staff_login(staff, stores[0])
        late = staff.post(
            f"{path}/dispatch", headers=headers, json={"tracking": "demo"}
        )
        assert late.json()["detail"]["code"] == "cash_deadline_passed"
    assert expire_due(database_engine(), cash_only=True) == 1
    assert on_hand(sku) == [(1, 0), (1, 0)]
    detail = buyer.get(f"/api/orders/{order_id}").json()
    assert detail["shipments"][0]["status"] == "cancelled"
    assert detail["cash"]["state"] == "void"


@pytest.mark.parametrize("remaining_ms", [0, 5, 10, 20, 40, 5_000])
def test_expiry_racing_collection_has_one_outcome(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    remaining_ms: int,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    engine = database_engine()
    order_id, amount = pickup_order(buyer, sku, stores[0])
    assert expire_due(engine, cash_only=True) == 0
    with (
        TestClient(app, base_url=origin, client=(f"expiry-{sku}", 5000)) as staff,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        staff_login(staff, stores[0])
        with Session(engine) as db, db.begin():
            order = db.get(Order, order_id, with_for_update=True)
            assert order is not None
            order.deadline = database_time(db) + timedelta(milliseconds=remaining_ms)
        barrier = Barrier(2)

        def sweep() -> int:
            barrier.wait(timeout=10)
            return sum(expire_due(engine, cash_only=True) for _ in range(20))

        expired = pool.submit(sweep)
        barrier.wait(timeout=10)
        paid = staff.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers("race"),
            json={"action": "collect", "amount_minor": amount},
        ).status_code
        expired.result(timeout=30)
        make_overdue(order_id)
        expire_due(engine, cash_only=True)
    with Session(engine) as db:
        payment = db.get(Payment, order_id)
        captures = db.scalars(
            select(CaptureDecision).where(CaptureDecision.order_id == order_id)
        ).all()
        assert payment is not None
        if paid == 200:
            assert payment.state == "cash_received" and len(captures) == 1
            assert on_hand(sku) == [(0, 0), (1, 0)]
        else:
            assert paid == 409 and payment.state == "void" and not captures
            assert on_hand(sku) == [(1, 0), (1, 0)]
    assert paid == 200 if remaining_ms == 5_000 else paid in (200, 409)
    assert len(history(order_id, "cash:expired")) == int(paid == 409)


def test_same_checkout_can_order_again_after_cash_cancel(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        payment_method="cash_pickup",
    )
    body["payment_method"] = "cash_pickup"
    first = buyer.post("/api/orders", headers=cash_headers("first"), json=body).json()
    revision = buyer.get(f"/api/orders/{first['order_id']}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{first['order_id']}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200 and cancelled.json()["refund_minor"] == 0
    assert on_hand(sku) == [(1, 0), (1, 0)]
    again = buyer.post("/api/orders", headers=cash_headers("second"), json=body)
    assert again.status_code == 201, again.text
    assert again.json()["order_id"] != first["order_id"]
    with Session(database_engine()) as db:
        assert (
            len(
                db.scalars(
                    select(OutboxJob.operation_key).where(
                        OutboxJob.kind == "confirm_order",
                        OutboxJob.order_id.in_(
                            [UUID(first["order_id"]), UUID(again.json()["order_id"])]
                        ),
                    )
                ).all()
            )
            == 2
        )


def test_cash_refund_is_admin_only_partial_and_paid_once(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    with Session(database_engine()) as db, db.begin():
        stock = db.scalar(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        )
        assert stock is not None
        stock.on_hand = 2
    order_id, amount = pickup_order(buyer, sku, stores[0], quantity=2)
    desk = f"/api/admin/orders/{order_id}"
    with (
        TestClient(app, base_url=origin, client=(f"refund-a-{sku}", 5000)) as admin,
        TestClient(app, base_url=origin, client=(f"refund-b-{sku}", 5000)) as peer,
        TestClient(app, base_url=origin, client=(f"refund-c-{sku}", 5000)) as staff,
    ):
        actors = {staff_login(admin, None), staff_login(peer, None)}
        staff_login(staff, stores[0])
        unpaid = f"{desk}/cash/refunds/{order_id}/pay"
        missing_refund = admin.post(
            unpaid, headers=cash_headers("early"), json={"amount_minor": 1}
        )
        assert missing_refund.status_code == 404
        assert missing_refund.json()["detail"] == {"code": "cash_refund_not_found"}
        assert (
            staff.post(
                f"{desk}/cash/pickup",
                headers=cash_headers("collect"),
                json={"action": "collect", "amount_minor": amount},
            ).status_code
            == 200
        )
        detail = buyer.get(f"/api/orders/{order_id}").json()
        claim = buyer.post(
            f"/api/orders/{order_id}/returns",
            headers=cash_headers("return"),
            json={
                "unit_ids": [detail["units"][0]["id"]],
                "reason": "Unused",
                "revision": detail["revision"],
            },
        ).json()["claim_ids"][0]
        for action in ("approve", "receive", "settle"):
            step = admin.post(
                f"{desk}/returns/{claim}",
                headers=cash_headers(action),
                json={
                    "action": action,
                    "condition": "saleable",
                    "verified_issue": "unused",
                    "reason": "Unused",
                },
            )
            assert step.status_code == 200, step.text
        assert staff.get(desk).json()["cash_refunds"] == []
        (refund,) = admin.get(desk).json()["cash_refunds"]
        half = amount // 2
        assert refund["amount_minor"] == half and refund["status"] == "cash_due"
        payout = f"{desk}/cash/refunds/{refund['id']}/pay"
        pay: dict[str, object] = {"amount_minor": half}
        assert (
            staff.post(payout, headers=cash_headers("no"), json=pay).status_code == 403
        )
        assert (
            buyer.post(payout, headers=cash_headers("no"), json=pay).status_code == 403
        )
        assert together((admin, payout, "a", pay), (peer, payout, "b", pay)) == [
            200,
            409,
        ]
    ((actor, details),) = history(order_id, "cash:refund")
    assert actor in actors
    assert details == {"store_id": stores[0], "amount_minor": half}
    assert on_hand(sku) == [(1, 0), (1, 0)]


def test_one_key_pays_one_cash_refund_of_an_order(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    restock(sku, 2)
    order_id, amount = pickup_order(buyer, sku, stores[0], quantity=2)
    desk = f"/api/admin/orders/{order_id}"
    with TestClient(app, base_url=origin, client=(f"keys-{sku}", 5000)) as admin:
        staff_login(admin, None)
        receipt = {"action": "collect", "amount_minor": amount}
        path = f"{desk}/cash/pickup"
        collected = admin.post(path, headers=cash_headers("cash"), json=receipt)
        assert collected.status_code == 200, collected.text
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, order_id)
            capture = db.get_one(CaptureDecision, f"cash:{order_id}")
            units = db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
            ).all()
            refunds = [
                reserve_refund(db, order, capture, f"{order_id}:{unit.id}", [unit])
                for unit in units
            ]
            first, second = [refund.id for refund in refunds if refund is not None]

        def pay(refund: UUID, key: str) -> HTTPResponse:
            return admin.post(
                f"{desk}/cash/refunds/{refund}/pay",
                headers=cash_headers(key),
                json={"amount_minor": amount // 2},
            )

        assert pay(first, "mine").json()["status"] == "succeeded"
        # Else the desk reads "paid" for a refund that nobody recorded.
        taken = pay(second, "mine")
        assert taken.json()["detail"]["code"] == "idempotency_conflict"
        with Session(database_engine()) as db:
            assert db.get_one(Refund, second).status == "cash_due"
        assert pay(second, "other").json()["status"] == "succeeded"


both_methods = pytest.mark.parametrize(
    ("checkout_data", "method"),
    [("bike", "cash_pickup"), ("accessory", "cash_delivery")],
    indirect=["checkout_data"],
)


def cash_destination(method: str, sku: str, store: int) -> dict[str, int | str]:
    if method == "cash_pickup":
        return {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
    set_price(sku, 200_000)
    delivery_zone(sku, store)
    return {"delivery_locality": sku, "delivery_address": "Test address"}


@both_methods
def test_cash_needs_a_signed_in_customer_with_a_verified_email(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    store = stores[0]
    destination = cash_destination(method, sku, store)
    card = pay_request(buyer, sku, 1, **destination)
    selection = {
        "checkout_id": card["checkout_id"],
        "revision": card["revision"],
        "locale": "vi",
        "payment_method": method,
        **destination,
    }
    order: dict[str, object] = {**card, "payment_method": method}
    steps = (
        ("/api/quotes/preview", selection),
        ("/api/quotes", selection),
        ("/api/orders", order),
    )

    def refused(client: TestClient, status: int, code: str) -> None:
        for path, body in steps:
            result = client.post(path, headers=cash_headers("refused"), json=body)
            assert (result.status_code, result.json()["detail"]["code"]) == (
                status,
                code,
            )
        assert on_hand(sku) == [(1, 0), (1, 0)]

    methods = "/api/checkout/payment-methods"
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    assert buyer.get(methods).json()["card"] is False
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    assert buyer.get(methods).json() == {
        "card": True,
        "cash_methods": ["cash_pickup", "cash_delivery"],
        "cash_sign_in_required": True,
        "bank_transfer": False,
    }
    refused(buyer, 401, "cash_sign_in_required")

    with TestClient(app, base_url=origin, client=(f"unverified-{sku}", 5000)) as new:
        sign_in(new, verified=False)
        assert new.get(methods).json()["cash_sign_in_required"] is False
        refused(new, 403, "cash_email_unverified")
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as staff:
        staff_login(staff, store)
        assert staff.get(methods).json()["cash_sign_in_required"] is True
        refused(staff, 401, "cash_sign_in_required")

    # The guest signs in: the old quote no longer counts, a new one does.
    sign_in(buyer)
    assert buyer.get(methods).json()["cash_sign_in_required"] is False
    stale = buyer.post("/api/orders", headers=cash_headers("stale"), json=order)
    assert stale.status_code == 409
    assert buyer.post("/api/quotes/preview", headers=headers, json=selection).is_success
    quoted = buyer.post("/api/quotes", headers=headers, json=selection)
    assert quoted.status_code == 201, quoted.text
    order["quote_id"] = quoted.json()["quote_id"]

    with TestClient(app, base_url=origin, client=(f"stranger-{sku}", 5000)) as other:
        sign_in(other)
        for path, body in (steps[1], ("/api/orders", order)):
            foreign = other.post(path, headers=cash_headers("foreign"), json=body)
            assert foreign.status_code == 404
            assert foreign.json()["detail"]["code"] == "checkout_not_found"

    # Signing out between the quote and the order must not leave a way through.
    cookies = dict(buyer.cookies)
    assert buyer.post("/api/logout", headers=headers).is_success
    signed_out = buyer.post("/api/orders", headers=cash_headers("out"), json=order)
    assert signed_out.status_code == 401
    assert signed_out.json()["detail"]["code"] == "cash_sign_in_required"
    with TestClient(app, base_url=origin, cookies=cookies) as revoked:
        reused = revoked.post("/api/orders", headers=cash_headers("out"), json=order)
        assert reused.status_code == 401
        assert reused.json()["detail"]["code"] == "session_required"
        assert revoked.get(methods).json()["cash_sign_in_required"] is True
    assert on_hand(sku) == [(1, 0), (1, 0)]


@both_methods
def test_verification_is_checked_again_when_ordering(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    email = sign_in(buyer)
    destination = cash_destination(method, sku, stores[0])
    body = pay_request(buyer, sku, 1, **destination, payment_method=method)
    body["payment_method"] = method
    for verified, status in ((False, 403), (True, 201)):
        with Session(database_engine()) as db, db.begin():
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            user.email_verified_at = database_time(db) if verified else None
        ordered = buyer.post("/api/orders", headers=cash_headers("again"), json=body)
        assert ordered.status_code == status, ordered.text


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    "model", [DeliveryLocality, DeliveryCoverage, ShippingWeightBand]
)
@pytest.mark.parametrize("method", [None, "cash_delivery"])
def test_switched_off_delivery_stops_cash_like_card(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    model: type[DeliveryLocality | DeliveryCoverage | ShippingWeightBand],
    method: str | None,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    destination = cash_destination("cash_delivery", sku, stores[0])
    choice = {"payment_method": method} if method else {}
    body = {**pay_request(buyer, sku, 1, **destination, **choice), **choice}
    key = (
        DeliveryLocality.code
        if model is DeliveryLocality
        else DeliveryCoverage.locality
        if model is DeliveryCoverage
        else ShippingWeightBand.locality
    )
    with Session(database_engine()) as db, db.begin():
        db.execute(update(model).where(key == sku).values(active=False))
    ordered = buyer.post("/api/orders", headers=cash_headers("off"), json=body)
    assert ordered.status_code == 409, ordered.text
    quoted = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": body["checkout_id"],
            "revision": body["revision"],
            "locale": "vi",
            **destination,
            **choice,
        },
    )
    assert quoted.status_code == 409, quoted.text
    assert quoted.json()["detail"]["code"] == (
        "delivery_weight_unserved"
        if model is ShippingWeightBand
        else "delivery_unserved"
    )
    assert on_hand(sku) == [(1, 0), (1, 0)]


def test_one_failing_expiry_does_not_block_later_orders(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    broken, _ = pickup_order(buyer, sku, stores[0])
    with TestClient(app, base_url=origin) as second:
        sign_in(second)
        good, _ = pickup_order(second, sku, stores[1])

    def fill_store(quantity: int) -> None:
        with Session(database_engine()) as db, db.begin():
            stock = db.scalar(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Variant.sku == sku, Inventory.store_id == stores[0])
            )
            assert stock is not None
            stock.on_hand = quantity

    # Restoring one unit to a full counter overflows the column in the database.
    fill_store(2_147_483_647)
    make_overdue(broken)
    make_overdue(good)
    assert expire_due(database_engine(), cash_only=True) == 1
    with Session(database_engine()) as db:
        states = [db.get_one(Order, row).state for row in (broken, good)]
        assert states == ["kept", "closed"]
    (record,) = caplog.records
    assert record.getMessage() == (
        f"Order expiry failed: order={broken} error=DataError"
    )
    assert record.exc_info is None

    fill_store(0)
    assert expire_due(database_engine(), cash_only=True) == 1
    assert on_hand(sku) == [(1, 0), (1, 0)]
    assert expire_due(database_engine(), cash_only=True) == 0


@pytest.mark.parametrize("way", ["desk", "file"])
def test_a_count_leaves_room_for_goods_that_come_back(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    way: str,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, _ = pickup_order(buyer, sku, stores[0])
    with Session(database_engine()) as db:
        lot, revision, store = db.execute(
            select(Inventory.lot, Inventory.revision, Store.code)
            .join(Variant, Variant.id == Inventory.variant_id)
            .join(Store, Store.id == Inventory.store_id)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        ).one()
    with TestClient(app, base_url=origin, client=(f"desk-{sku}", 5000)) as admin:
        staff_login(admin, None)
        if way == "desk":
            counted = admin.post(
                f"/api/admin/stock/{stores[0]}",
                headers=headers,
                json={
                    "sku": sku,
                    "lot": lot,
                    "action": "adjust",
                    "delta": 2_147_483_647,
                    "revision": revision,
                    "reason": "Typing mistake",
                },
            )
            assert counted.json()["detail"]["code"] == "stock_outside_bounds"
        else:
            row = f"{store},{sku},{lot},2147483647,{revision}"
            counted = admin.post(
                "/api/admin/csv/import/stock/preview",
                headers={**headers, "Content-Type": "text/csv"},
                content=f"store,sku,lot,on_hand,revision\n{row}\n",
            )
            assert [error["code"] for error in counted.json()["errors"]] == [
                "invalid_number"
            ]
    revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert on_hand(sku) == [(1, 0), (1, 0)]


def test_pickup_queue_shows_cash_as_unpaid_until_paid_or_expired(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    engine = database_engine()
    with Session(engine) as db, db.begin():
        stock = db.scalar(
            select(Inventory)
            .join(Variant)
            .where(Inventory.store_id == stores[0], Variant.sku == sku)
        )
        assert stock is not None
        stock.on_hand = 2
    paid_id, amount = pickup_order(buyer, sku, stores[0], "paid")
    with TestClient(app, base_url=origin) as other:
        sign_in(other)
        expired_id, _ = pickup_order(other, sku, stores[0], "expired")
    with Session(engine) as db, db.begin():
        for order_id in (paid_id, expired_id):
            appointment = db.get(Appointment, order_id)
            assert appointment is not None
            slot = db.get(PickupSlot, appointment.slot_id)
            assert slot is not None
            slot.starts_at = database_time(db) - timedelta(hours=1)

    with monkeypatch.context() as patch:
        patch.setattr(
            staff_pickup_queue, "expire_due", lambda *_, **__: pytest.fail("swept")
        )
        stranger = TestClient(app, base_url=origin)
        response = stranger.get(f"/api/admin/pickup-queue/{stores[0]}")
        assert response.status_code == 403

    with TestClient(app, base_url=origin) as staff:
        staff_login(staff, stores[0])

        def rows() -> dict[str, tuple[int | None, str | None]]:
            response = staff.get(f"/api/admin/pickup-queue/{stores[0]}")
            assert response.status_code == 200, response.text
            return {
                row["order_id"]: (row["unpaid_vnd"], row["pay_by"])
                for row in response.json()["items"]
                if row["sku"] == sku
            }

        unpaid = rows()
        assert set(unpaid) == {str(paid_id), str(expired_id)}
        assert unpaid[str(paid_id)][0] == amount
        with Session(engine) as db:
            order = db.get(Order, paid_id)
            assert order is not None
            pay_by = unpaid[str(paid_id)][1]
            assert pay_by is not None
            assert datetime.fromisoformat(pay_by) == order.deadline

        paid = staff.post(
            f"/api/admin/orders/{paid_id}/cash/pickup",
            headers=cash_headers("queue"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert paid.status_code == 200, paid.text
        assert set(rows()) == {str(expired_id)}

        make_overdue(expired_id)
        assert rows() == {}
    with Session(engine) as db:
        payment = db.get(Payment, expired_id)
        assert payment is not None and payment.state == "void"


def test_return_claim_enforces_role_and_store(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    desk = f"/api/admin/orders/{order_id}"
    with (
        TestClient(app, base_url=origin, client=(f"ret-admin-{sku}", 5000)) as admin,
        TestClient(app, base_url=origin, client=(f"ret-staff-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"ret-other-{sku}", 5000)) as other,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])
        staff_login(other, stores[1])
        assert (
            staff.post(
                f"{desk}/cash/pickup",
                headers=cash_headers("collect"),
                json={"action": "collect", "amount_minor": amount},
            ).status_code
            == 200
        )
        detail = buyer.get(f"/api/orders/{order_id}").json()
        claim = buyer.post(
            f"/api/orders/{order_id}/returns",
            headers=cash_headers("return"),
            json={
                "unit_ids": [detail["units"][0]["id"]],
                "reason": "Unused",
                "revision": detail["revision"],
            },
        ).json()["claim_ids"][0]
        claim_path = f"{desk}/returns/{claim}"

        def snapshot() -> tuple[str, int, int, int, int]:
            with Session(database_engine()) as db:
                row = db.get_one(ReturnClaim, UUID(claim))
                order = db.get_one(Order, order_id)
                refunds = len(
                    db.scalars(
                        select(Refund.id).where(Refund.order_id == order_id)
                    ).all()
                )
                actions = len(
                    db.scalars(
                        select(OrderAction.key).where(OrderAction.order_id == order_id)
                    ).all()
                )
                audits = len(
                    db.scalars(
                        select(AdminAuditEvent.id).where(
                            AdminAuditEvent.subject_id == claim
                        )
                    ).all()
                )
                return row.status, order.revision, refunds, actions, audits

        before = snapshot()
        for action in ("approve", "reject"):
            denied = staff.post(
                claim_path,
                headers=cash_headers(f"staff-{action}"),
                json={"action": action, "reason": "No permission"},
            )
            assert denied.status_code == 403
            assert denied.json()["detail"] == {"code": "staff_access_required"}
            assert snapshot() == before

        approved = admin.post(
            claim_path,
            headers=cash_headers("admin-approve"),
            json={"action": "approve", "reason": "Approved"},
        )
        assert approved.status_code == 200, approved.text
        after_approve = snapshot()
        assert after_approve[0] == "approved"

        wrong_store = other.post(
            claim_path,
            headers=cash_headers("other-receive"),
            json={
                "action": "receive",
                "condition": "saleable",
                "verified_issue": "unused",
                "reason": "Wrong store",
            },
        )
        assert wrong_store.status_code == 404
        assert wrong_store.json()["detail"] == {"code": "fulfilment_not_found"}
        assert snapshot() == after_approve

        received = staff.post(
            claim_path,
            headers=cash_headers("staff-receive"),
            json={
                "action": "receive",
                "condition": "saleable",
                "verified_issue": "unused",
                "reason": "Inspected",
            },
        )
        assert received.status_code == 200, received.text
        after_receive = snapshot()
        assert after_receive[0] == "received"

        denied_settle = staff.post(
            claim_path,
            headers=cash_headers("staff-settle"),
            json={"action": "settle", "reason": "No permission"},
        )
        assert denied_settle.status_code == 403
        assert denied_settle.json()["detail"] == {"code": "staff_access_required"}
        assert snapshot() == after_receive
        assert on_hand(sku) == [(0, 0), (1, 0)]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_deliver_and_collect_refuse_unconfirmed_cash(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    with Session(database_engine()) as db, db.begin():
        stock = db.scalar(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        )
        assert stock is not None
        stock.on_hand = 2
    with TestClient(app, base_url=origin, client=(f"unconf-{sku}", 5000)) as staff:
        staff_login(staff, stores[0])
        delivery_id, shipment_path, _ = delivery_order(buyer, sku, staff)
        shipment_id = UUID(shipment_path.rsplit("/", 1)[1])
        pickup_id, _ = pickup_order(buyer, sku, stores[0], key="pickup-unconf")

        with Session(database_engine()) as db:
            delivery_rev = db.get_one(Order, delivery_id).revision
            pickup_rev = db.get_one(Order, pickup_id).revision

        deliver_res = staff.post(f"{shipment_path}/deliver", headers=headers)
        assert deliver_res.status_code == 409
        assert deliver_res.json()["detail"] == {"code": "cash_confirmation_required"}

        collect_res = staff.post(
            f"/api/admin/orders/{pickup_id}/collect", headers=headers
        )
        assert collect_res.status_code == 409
        assert collect_res.json()["detail"] == {"code": "cash_confirmation_required"}

        with Session(database_engine()) as db:
            assert db.get_one(Payment, delivery_id).state == "cash_due"
            assert db.get_one(Payment, pickup_id).state == "cash_due"
            assert (
                db.scalars(
                    select(CaptureDecision).where(
                        CaptureDecision.order_id.in_([delivery_id, pickup_id])
                    )
                ).all()
                == []
            )
            shipment = db.get_one(Shipment, shipment_id)
            assert shipment.status == "shipped" and shipment.delivered_at is None
            assert db.get_one(Appointment, pickup_id).state == "booked"
            assert db.get_one(Order, delivery_id).revision == delivery_rev
            assert db.get_one(Order, pickup_id).revision == pickup_rev


def test_cash_method_mismatch_and_void_order_refund_payout(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    with Session(database_engine()) as db, db.begin():
        stock = db.scalar(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        )
        assert stock is not None
        stock.on_hand = 2
    card_body = pay_request(
        buyer, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    card_order = buyer.post(
        "/api/orders", headers=cash_headers("card-pickup"), json=card_body
    )
    assert card_order.status_code == 201, card_order.text
    card_id = UUID(card_order.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, card_id)
        assert (
            decide_capture(db, card_id, f"pi-{sku}", order.total_minor, "VND") == "sale"
        )

    cash_id, amount = pickup_order(buyer, sku, stores[0], key="void-order")
    with (
        TestClient(app, base_url=origin, client=(f"mismatch-{sku}", 5000)) as staff,
        TestClient(app, base_url=origin, client=(f"void-adm-{sku}", 5000)) as admin,
    ):
        staff_login(staff, stores[0])
        staff_login(admin, None)
        wrong_method = staff.post(
            f"/api/admin/orders/{card_id}/cash/pickup",
            headers=cash_headers("wrong-method"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert wrong_method.status_code == 409
        assert wrong_method.json()["detail"] == {"code": "cash_method_mismatch"}
        with Session(database_engine()) as db:
            assert db.get_one(Payment, card_id).method == "card"
            assert (
                db.scalars(
                    select(OrderAction.key).where(OrderAction.order_id == card_id)
                ).all()
                == []
            )

        refused = staff.post(
            f"/api/admin/orders/{cash_id}/cash/pickup",
            headers=cash_headers("void-it"),
            json={"action": "refuse", "reason": "Declined"},
        )
        assert refused.status_code == 200, refused.text
        with Session(database_engine()) as db:
            assert db.get_one(Payment, cash_id).state == "void"
        void_refund = admin.post(
            f"/api/admin/orders/{cash_id}/cash/refunds/{uuid4()}/pay",
            headers=cash_headers("void-refund"),
            json={"amount_minor": 1},
        )
        assert void_refund.status_code == 404
        assert void_refund.json()["detail"] == {"code": "cash_refund_not_found"}
        with Session(database_engine()) as db:
            assert (
                db.scalars(select(Refund.id).where(Refund.order_id == cash_id)).all()
                == []
            )


def restock(sku: str, quantity: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id.in_(select(Variant.id).where(Variant.sku == sku))
            )
            .values(on_hand=quantity)
        )


def test_an_account_has_at_most_three_open_unpaid_cash_orders(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    restock(sku, 10)
    # One of each: an account may hold only two units of one item this way.
    skus = [sku, *twins(sku, stores[0], 2)]
    orders = [pickup_order(buyer, item, stores[0], item)[0] for item in skus]
    destination = {
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
    }
    card = pay_request(buyer, sku, 1, **destination)
    asked = {
        "checkout_id": card["checkout_id"],
        "revision": card["revision"],
        "locale": "vi",
        "payment_method": "cash_pickup",
        **destination,
    }
    for path in ("/api/quotes/preview", "/api/quotes"):
        refused = buyer.post(path, headers=headers, json=asked)
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["code"] == "cash_order_limit"
    revision = buyer.get(f"/api/orders/{orders[0]}").json()["revision"]
    cancelled = buyer.post(
        f"/api/orders/{orders[0]}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200, cancelled.text
    pickup_order(buyer, sku, stores[0], "again")
    # Only cash is limited.
    card = pay_request(buyer, sku, 1, **destination)
    paid = buyer.post("/api/orders", headers=cash_headers("card"), json=card)
    assert paid.status_code == 201, paid.text


def twins(sku: str, store: int, count: int) -> list[str]:
    """More variants of the same bike, one of each in stock."""
    names = [f"{sku}-{n}" for n in range(count)]
    with Session(database_engine()) as db, db.begin():
        bike = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        for n, name in enumerate(names):
            twin = Variant(
                product_id=bike.product_id,
                bike_id=bike.bike_id,
                options={"size": f"M{n}", "finish": "black"},
                size=f"M{n}",
                finish="black",
                sku=name,
                price_vnd=bike.price_vnd,
                weight_grams=bike.weight_grams,
            )
            db.add(twin)
            db.flush()
            db.add(Inventory(store_id=store, variant_id=twin.id, on_hand=1))
    return names


def cash_offer(buyer: TestClient, sku: str, quantity: int, store: int) -> str | None:
    """Why cash is refused at checkout for this many, in the preview and the quote."""
    destination = {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
    card = pay_request(buyer, sku, quantity, **destination)
    codes = set()
    for path in ("/api/quotes/preview", "/api/quotes"):
        answer = buyer.post(
            path,
            headers=headers,
            json={
                "checkout_id": card["checkout_id"],
                "revision": card["revision"],
                "locale": "vi",
                "payment_method": "cash_pickup",
                **destination,
            },
        )
        assert answer.status_code in (200, 201, 409), answer.text
        codes.add(answer.json()["detail"]["code"] if answer.is_error else None)
    [code] = codes
    return code


def test_racing_accounts_share_the_three_cash_orders_of_one_phone(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    # One product each: another order's stock change would refuse the frozen quote.
    skus = [sku, *twins(sku, stores[0], 4)]
    number = f"84{uuid4().int % 10**7:07d}"
    spellings = [f"0{number}", f"+84 {number}", f"0084-{number}", f"84 0{number}"]
    buyers = [
        buyer,
        *(TestClient(app, base_url=origin, client=(f"{n}-{sku}", 1)) for n in range(4)),
    ]
    bodies: list[dict[str, object]] = []
    phones = [*spellings, f"09{uuid4().int % 10**8:08d}"]
    for client, phone, item in zip(buyers, phones, skus, strict=True):
        sign_in(client)
        body = pay_request(
            client,
            item,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
            payment_method="cash_pickup",
        )
        bodies.append({**body, "payment_method": "cash_pickup", "phone": phone})
    assert together(
        *(
            (client, "/api/orders", "race", body)
            for client, body in zip(buyers[:4], bodies[:4], strict=True)
        )
    ) == [201, 201, 201, 409]
    # Orders already placed answer their own retry; the refused one names the phone.
    answers = [
        client.post("/api/orders", headers=cash_headers("race"), json=body)
        for client, body in zip(buyers, bodies, strict=True)
    ]
    assert sorted(answer.status_code for answer in answers) == [201, 201, 201, 201, 409]
    assert [
        answer.json()["detail"]["code"]
        for answer in answers
        if answer.status_code == 409
    ] == ["cash_phone_limit"]
    assert sum(on_hand(item)[0][0] for item in skus) == 1


def test_three_units_of_one_item_are_too_many_for_cash(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    restock(sku, 10)
    assert cash_offer(buyer, sku, 3, stores[0]) == "cash_item_limit"
    assert cash_offer(buyer, sku, 2, stores[0]) is None
    # Only cash is limited.
    card = pay_request(
        buyer, sku, 3, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    paid = buyer.post("/api/orders", headers=cash_headers("card"), json=card)
    assert paid.status_code == 201, paid.text


@pytest.mark.parametrize("ending", ["collect", "refuse", "expire"])
def test_open_cash_orders_share_the_two_units_of_an_item(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    restock(sku, 10)
    [other] = twins(sku, stores[0], 1)
    order_id, amount = pickup_order(buyer, sku, stores[0], quantity=2)
    assert cash_offer(buyer, sku, 1, stores[0]) == "cash_item_limit"
    cart = buyer.get("/api/cart").json()
    emptied = buyer.delete(
        f"/api/cart/lines/{sku}",
        headers=headers,
        params={"checkout_id": cart["checkout_id"], "revision": cart["revision"]},
    )
    assert emptied.status_code == 200, emptied.text
    assert cash_offer(buyer, other, 1, stores[0]) is None
    if ending == "expire":
        make_overdue(order_id)
        assert expire_due(database_engine(), cash_only=True) == 1
    else:
        action = (
            {"action": "collect", "amount_minor": amount}
            if ending == "collect"
            else {"action": "refuse", "reason": "Changed mind"}
        )
        with TestClient(app, base_url=origin, client=(f"end-{sku}", 5000)) as staff:
            staff_login(staff, stores[0])
            ended = staff.post(
                f"/api/admin/orders/{order_id}/cash/pickup",
                headers=cash_headers("end"),
                json=action,
            )
        assert ended.status_code == 200, ended.text
    assert cash_offer(buyer, sku, 2, stores[0]) is None


def test_two_devices_of_one_account_cannot_pass_the_item_limit_together(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    email = sign_in(buyer)
    restock(sku, 10)
    terms: dict[str, int | str] = {
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
        "payment_method": "cash_pickup",
    }
    first = pay_request(buyer, sku, 1, **terms)
    with TestClient(app, base_url=origin, client=(f"second-{sku}", 5000)) as phone:
        # A cart filled as a guest replaces the account's own cart after sign-in.
        cart = phone.get("/api/cart").json()
        filled = phone.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": 2,
            },
        )
        assert filled.status_code == 200, filled.text
        login = phone.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        )
        assert login.status_code == 200, login.text
        second = pay_request(phone, sku, 2, **terms)
        assert first["checkout_id"] != second["checkout_id"]
        statuses = together(
            (buyer, "/api/orders", "a", {**first, "payment_method": "cash_pickup"}),
            (phone, "/api/orders", "b", {**second, "payment_method": "cash_pickup"}),
        )
    # Only one cart of an account can be paid for at a time.
    assert statuses == [201, 404]
    assert on_hand(sku)[0][0] == 8
    assert cash_offer(buyer, sku, 1, stores[0]) == "cash_item_limit"


@pytest.mark.parametrize(
    ("typed", "form"),
    [
        ("0901 234 567", "901234567"),
        ("+84 (0)901-234-567", "901234567"),
        ("0084901234567", "901234567"),
        ("0841 234 567", "841234567"),
        ("+84841234567", "841234567"),
        ("٠٩٠١٢٣٤٥٦٧", "901234567"),
        ("\u202d0901\u00a0234\u2011567\u202c", "901234567"),
        ("024 3825 1234", "2438251234"),
        ("+1 (415) 555-2671", "14155552671"),
        ("+901234567", "901234567"),
        ("0901234567 #2", None),
        ("0901234567 2", None),
        ("0901234567 / 0907654321", None),
        ("0901234567 0907654321", None),
        ("0901234567 ext 5", None),
        ("+84 0901234567 +", None),
        ("+84 12", None),
        ("0901", None),
        ("4155552671", None),
        ("none", None),
        ("²³", None),
    ],
)
def test_one_phone_has_one_form(typed: str, form: str | None) -> None:
    assert cash_phone(typed) == form


def test_a_cash_order_needs_one_phone_number(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    destination = {
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
    }
    body = pay_request(buyer, sku, 1, **destination, payment_method="cash_pickup")
    body["payment_method"] = "cash_pickup"
    for phone in ("0901234567 #2", "call my brother"):
        refused = buyer.post(
            "/api/orders", headers=cash_headers("cash"), json={**body, "phone": phone}
        )
        assert refused.status_code == 422, refused.text
        assert [row["loc"] for row in refused.json()["detail"]] == [["body", "phone"]]
    # A card order still takes the text as it is.
    card = {
        **pay_request(buyer, sku, 1, **destination),
        "phone": "0901234567 #2",
    }
    paid = buyer.post("/api/orders", headers=cash_headers("card"), json=card)
    assert paid.status_code == 201, paid.text


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_an_expired_cash_delivery_leaves_the_parcels_of_others_alone(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    late, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    delivery_zone(sku, stores[0])
    set_price(sku, 200_000)
    restock(sku, 5)
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        orders = []
        for buyer in (other, late):
            sign_in(buyer)
            orders.append((buyer, delivery_order(buyer, sku)[0]))
        make_overdue(orders[1][1])
        expire_due(database_engine(), cash_only=True)
        assert [
            buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]["status"]
            for buyer, order_id in orders
        ] == ["preparing", "cancelled"]


def test_store_cash_is_refused_after_its_deadline(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    make_overdue(order_id)
    with TestClient(app, base_url=origin) as staff:
        staff_login(staff, stores[0])
        late = staff.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers("late"),
            json={"action": "collect", "amount_minor": amount},
        )
    assert late.json()["detail"]["code"] == "cash_deadline_passed", late.text
    expire_due(database_engine(), cash_only=True)
    after = buyer.get(f"/api/orders/{order_id}").json()
    assert after["cash"]["state"] == "void"
