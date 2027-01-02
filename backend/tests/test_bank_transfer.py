import hashlib
import hmac
import json
import logging
import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_account_data import signed_in_ago
from test_card_parcel_back import speak
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import (
    audit_actions,
    audit_mark,
    headers,
    make_overdue,
    order_mails,
    pay_request,
    pickup_slot,
    staff_login,
)

from tori import sepay
from tori.bank_transfer import transfer_text
from tori.db import database_engine
from tori.main import app
from tori.models import (
    BankTransfer,
    CaptureDecision,
    Inventory,
    Order,
    OutboxJob,
    Payment,
    Refund,
    Variant,
)
from tori.orders import close_without_capture, decide_capture, expire_due
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]
secret = "test-only-webhook-secret"
account = "SBSEPAYTEST00000001"
price = 6_500_125
hook = "/api/webhooks/sepay"


@pytest.fixture(autouse=True)
def bank(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TORI_BANK_BIN", "970422")
    monkeypatch.setenv("TORI_BANK_NAME", "Test Bank")
    monkeypatch.setenv("TORI_BANK_ACCOUNT", account)
    monkeypatch.setenv("TORI_BANK_HOLDER", "TORI TEST")
    monkeypatch.setenv("SEPAY_WEBHOOK_SECRET", secret)
    monkeypatch.delenv("SEPAY_API_TOKEN", raising=False)
    yield
    if "TORI_TEST_DATABASE_URL" in os.environ:
        monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(BankTransfer).where(BankTransfer.order_id.is_(None)))


def terms(client: TestClient, sku: str, store: int, locale: str = "vi") -> Any:
    return pay_request(
        client,
        sku,
        1,
        locale=locale,
        pickup_store_id=store,
        pickup_slot_id=pickup_slot(store),
        payment_method="bank_transfer",
    ) | {"payment_method": "bank_transfer"}


def place(data: Data, locale: str = "vi") -> UUID:
    client, sku, stores = data
    placed = client.post(
        "/api/orders",
        headers=cash_headers(uuid4().hex),
        json=terms(client, sku, stores[0], locale),
    )
    assert placed.status_code == 201, placed.text
    assert placed.json()["state"] == "pending"
    return UUID(placed.json()["order_id"])


def payload(content: str, amount: int = price, **changes: Any) -> dict[str, Any]:
    """The example of SePay's webhook page, with our own text and amount."""
    return {
        "id": uuid4().int % 10**15 + 1,
        "gateway": "MBBank",
        "transactionDate": "2026-01-15 10:30:00",
        "accountNumber": account,
        "subAccount": None,
        "code": None,
        "content": content,
        "transferType": "in",
        "description": "NGUYEN VAN A chuyen tien",
        "transferAmount": amount,
        "referenceCode": f"SB{uuid4().hex[:10].upper()}",
        "accumulated": 5_000_000,
    } | changes


def signed(body: bytes, at: int | None = None, key: str = secret) -> dict[str, str]:
    stamp = str(int(time.time()) if at is None else at)
    digest = hmac.new(key.encode(), stamp.encode() + b"." + body, hashlib.sha256)
    return {
        "X-SePay-Timestamp": stamp,
        "X-SePay-Signature": f"sha256={digest.hexdigest()}",
        "Content-Type": "application/json",
    }


def report(client: TestClient, data: dict[str, Any]) -> None:
    body = json.dumps(data).encode()
    answer = client.post(hook, content=body, headers=signed(body))
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"success": True}


def state(order_id: UUID) -> tuple[str, str]:
    with Session(database_engine()) as db:
        return (
            db.get_one(Order, order_id).state,
            db.get_one(Payment, order_id).state,
        )


def outcomes(order_id: UUID) -> list[str]:
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(BankTransfer.outcome)
                .where(BankTransfer.order_id == order_id)
                .order_by(BankTransfer.received_at)
            )
        )


def refunds(order_id: UUID) -> list[tuple[int, str, str | None]]:
    with Session(database_engine()) as db:
        return [
            (row.amount_minor, row.status, row.review_reason)
            for row in db.scalars(select(Refund).where(Refund.order_id == order_id))
        ]


def stock(sku: str, store: int) -> tuple[int, int]:
    with Session(database_engine()) as db:
        row = db.scalars(
            select(Inventory)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.store_id == store)
        ).one()
        return row.on_hand, row.held


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TORI_BANK_BIN", ""),
        ("TORI_BANK_BIN", "97042"),
        ("TORI_BANK_NAME", ""),
        ("TORI_BANK_ACCOUNT", ""),
        ("TORI_BANK_ACCOUNT", "01234 5678"),
        # Accounts that can hold real money.
        ("TORI_BANK_ACCOUNT", "0123456789"),
        ("TORI_BANK_ACCOUNT", "96247SEPAYVA0123456"),
        ("TORI_BANK_HOLDER", ""),
        ("SEPAY_WEBHOOK_SECRET", ""),
        ("SEPAY_WEBHOOK_SECRET", "short"),
    ],
)
def test_the_way_is_off_unless_every_setting_is_present(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    client, _, stores = checkout_data
    order_id = place(checkout_data)
    assert client.get("/api/checkout/payment-methods").json()["bank_transfer"] is True
    monkeypatch.setenv(name, value)
    assert client.get("/api/checkout/payment-methods").json()["bank_transfer"] is False
    cart = client.get("/api/cart").json()
    refused = client.post(
        "/api/quotes/preview",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "payment_method": "bank_transfer",
        },
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "bank_transfer_disabled"
    # An older order shows no account, so nobody pays to an unwatched one.
    assert client.get(f"/api/orders/{order_id}").json()["bank"]["account"] is None
    body = json.dumps(payload(transfer_text(order_id))).encode()
    assert client.post(hook, content=body, headers=signed(body)).status_code == 503
    assert state(order_id) == ("pending", "pending")


@pytest.mark.parametrize("locale", ["vi", "en"])
def test_a_guest_sees_the_code_and_the_transfer_pays_the_order(
    checkout_data: Data, locale: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_ORDER_PUSH_ENABLED", "1")
    client, sku, stores = checkout_data
    order_id = place(checkout_data, locale)
    assert stock(sku, stores[0]) == (1, 1)
    order = client.get(f"/api/orders/{order_id}").json()
    text = transfer_text(order_id)
    assert (order["currency"], order["total_minor"]) == ("VND", price)
    assert order["bank"]["content"] == text and len(text) == 16
    assert order["bank"]["amount_minor"] == price
    shown = order["bank"]["account"]
    assert (shown["bank"], shown["number"], shown["holder"]) == (
        "Test Bank",
        account,
        "TORI TEST",
    )
    assert f"5407{price}" in shown["qr"] and text in shown["qr"]

    # Banks add their own words, spaces and lower case around the customer's text.
    report(client, payload(f"MBVCB.123.{text[:9]} {text[9:].lower()}-CT TU 0123"))
    assert state(order_id) == ("kept", "captured")
    assert outcomes(order_id) == ["paid"]
    assert refunds(order_id) == []
    assert stock(sku, stores[0]) == (0, 0)
    order = client.get(f"/api/orders/{order_id}").json()
    assert order["bank"]["account"] is None
    assert [
        (row["amount_minor"], row["outcome"]) for row in order["bank"]["received"]
    ] == [(price, "paid")]
    with Session(database_engine()) as db:
        [capture] = db.scalars(
            select(CaptureDecision).where(CaptureDecision.order_id == order_id)
        )
        assert (capture.source, capture.outcome) == ("bank", "sale")
        # The memo and the payer's name are not kept once the order is known.
        [row] = db.scalars(
            select(BankTransfer).where(BankTransfer.order_id == order_id)
        )
        assert row.content is None
        assert row.transferred_at.astimezone(local_time).isoformat() == (
            "2026-01-15T10:30:00+07:00"
        )
        assert db.scalars(
            select(OutboxJob.kind).where(OutboxJob.order_id == order_id)
        ).all() == ["confirm_order"]


def test_review_hides_bank_payment_instructions(checkout_data: Data) -> None:
    client = checkout_data[0]
    order_id = place(checkout_data)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Payment, order_id).review_reason = "invalid_provider_record"

    order = client.get(f"/api/orders/{order_id}").json()
    assert order["payment_status"] == "checking"
    assert order["bank"]["account"] is None


def test_only_a_fresh_and_correct_signature_is_accepted(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    body = json.dumps(payload(transfer_text(order_id))).encode()
    now = int(time.time())
    good = signed(body)
    for wrong in (
        {},
        {**good, "X-SePay-Signature": ""},
        {**good, "X-SePay-Signature": good["X-SePay-Signature"][:-1]},
        {**good, "X-SePay-Timestamp": ""},
        {**good, "X-SePay-Timestamp": "now"},
        {**good, "X-SePay-Timestamp": str(now - 1)},
        signed(body, key="another-secret-of-ours"),
        signed(body, at=now - 301),
        signed(body, at=now + 310),
        signed(body + b" "),
    ):
        answer = client.post(hook, content=body, headers=wrong)
        assert answer.status_code == 401, wrong
    assert client.post(hook, content=b"x" * 70_000).status_code == 413
    assert state(order_id) == ("pending", "pending")
    assert outcomes(order_id) == []


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        b"[]",
        json.dumps(payload("x", id=0)).encode(),
        json.dumps(payload("x", id=True)).encode(),
        json.dumps(payload("x", amount=0)).encode(),
        json.dumps(payload("x", transferAmount=1.5)).encode(),
        json.dumps(payload("x", transferType="both")).encode(),
        json.dumps(payload("x", transactionDate="yesterday")).encode(),
    ],
)
def test_a_signed_report_that_makes_no_sense_is_refused(
    checkout_data: Data, body: bytes
) -> None:
    client, _, _ = checkout_data
    assert client.post(hook, content=body, headers=signed(body)).status_code == 400


def test_a_repeated_report_counts_once(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id))
    # Delivered twice at the same moment, and again later.
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: report(client, data), range(2)))
    report(client, data)
    assert outcomes(order_id) == ["paid"]
    assert refunds(order_id) == []
    assert state(order_id) == ("kept", "captured")


@pytest.mark.parametrize("difference", [-1, 1])
def test_a_wrong_amount_does_not_pay_and_goes_back_by_hand(
    checkout_data: Data, difference: int
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    text = transfer_text(order_id)
    report(client, payload(text, price + difference))
    assert state(order_id) == ("pending", "pending")
    assert outcomes(order_id) == ["wrong_amount"]
    assert refunds(order_id) == [
        (price + difference, "needs_review", "bank_wrong_amount")
    ]
    [seen] = client.get(f"/api/orders/{order_id}").json()["bank"]["received"]
    assert (seen["amount_minor"], seen["outcome"]) == (
        price + difference,
        "wrong_amount",
    )
    # The order still waits for the right amount.
    report(client, payload(text))
    assert state(order_id) == ("kept", "captured")
    assert outcomes(order_id) == ["wrong_amount", "paid"]


def test_a_second_transfer_for_a_paid_order_goes_back(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    text = transfer_text(order_id)
    report(client, payload(text))
    report(client, payload(text))
    assert state(order_id) == ("kept", "captured")
    assert outcomes(order_id) == ["paid", "second"]
    assert refunds(order_id) == [(price, "needs_review", "bank_second")]


def test_two_transfers_at_once_pay_the_order_once(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    text = transfer_text(order_id)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: report(client, payload(text)), range(2)))
    assert sorted(outcomes(order_id)) == ["paid", "second"]
    assert len(refunds(order_id)) == 1


@pytest.mark.parametrize("swept", [True, False])
def test_a_transfer_after_the_deadline_goes_back(
    checkout_data: Data, swept: bool
) -> None:
    client, sku, stores = checkout_data
    order_id = place(checkout_data)
    make_overdue(order_id)
    if swept:
        # The API's own sweep, so this way needs no Stripe worker.
        expire_due(database_engine(), limit=None, cash_only=True)
        assert state(order_id) == ("closed", "closed")
        assert stock(sku, stores[0]) == (1, 0)
    assert client.get(f"/api/orders/{order_id}").json()["bank"]["account"] is None
    report(client, payload(transfer_text(order_id)))
    assert state(order_id) == ("closed", "closed")
    assert stock(sku, stores[0]) == (1, 0)
    assert outcomes(order_id) == ["late"]
    assert refunds(order_id) == [(price, "needs_review", "bank_late")]


def test_an_abandoned_order_closes_at_once(checkout_data: Data) -> None:
    order_id = place(checkout_data)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id, abandon=True)
    assert state(order_id) == ("closed", "closed")


@pytest.mark.parametrize(
    "change",
    [
        lambda text: {"content": "tien hang"},
        lambda text: {"content": text[:-1]},
        lambda text: {"content": "TORI" + "0" * 12},
        lambda text: {"content": f"{text} TORI{'1' * 12}"},
        lambda text: {"content": text, "accountNumber": "999999"},
    ],
)
def test_a_transfer_that_names_no_order_waits_for_staff(
    checkout_data: Data, change: Any
) -> None:
    client, _, stores = checkout_data
    order_id = place(checkout_data)
    data = payload("") | change(transfer_text(order_id))
    report(client, data)
    assert state(order_id) == ("pending", "pending")
    assert outcomes(order_id) == []
    path = "/api/admin/bank-transfers"
    assert client.get(path).status_code == 401
    staff_login(client, stores[0])
    assert client.get(path).status_code == 403
    staff_login(client, None)
    [row] = client.get(path).json()
    assert row["id"] == f"webhook:{data['id']}"
    assert (row["amount_minor"], row["reference"], row["content"]) == (
        price,
        data["referenceCode"],
        data["content"],
    )
    mark = audit_mark()
    close = f"{path}/{row['id']}/close"
    assert client.post(close, json={"outcome": "returned"}).status_code == 403
    assert (
        client.post(close, headers=headers, json={"outcome": "paid"}).status_code == 422
    )
    for _ in range(2):
        done = client.post(close, headers=headers, json={"outcome": "returned"})
        assert done.status_code == 204, done.text
    other = client.post(close, headers=headers, json={"outcome": "not_an_order"})
    assert other.json()["detail"]["code"] == "bank_transfer_closed"
    assert client.get(path).json() == []
    assert "bank_transfer.close" in audit_actions(mark)
    with Session(database_engine()) as db:
        stored = db.get_one(BankTransfer, row["id"])
        # The words can name the payer: they go once nobody needs them.
        assert (stored.outcome, stored.content) == ("returned", None)
    missing = client.post(
        f"{path}/webhook:0/close", headers=headers, json={"outcome": "returned"}
    )
    assert missing.status_code == 404


def test_a_transfer_for_a_card_order_waits_for_staff(checkout_data: Data) -> None:
    client, sku, stores = checkout_data
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    placed = client.post("/api/orders", headers=cash_headers(sku), json=body)
    order_id = UUID(placed.json()["order_id"])
    report(client, payload(transfer_text(order_id)))
    assert state(order_id) == ("pending", "pending")
    assert refunds(order_id) == []
    assert client.get(f"/api/orders/{order_id}").json()["bank"] is None


def test_money_that_leaves_the_account_is_ignored(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    report(client, payload(transfer_text(order_id), transferType="out"))
    assert state(order_id) == ("pending", "pending")
    assert outcomes(order_id) == []


def test_a_stripe_capture_cannot_pay_a_bank_order(checkout_data: Data) -> None:
    order_id = place(checkout_data)
    with Session(database_engine()) as db, db.begin(), pytest.raises(ValueError):
        decide_capture(db, order_id, f"pi_{uuid4().hex}", price, "VND")


def test_staff_pay_a_bank_refund_by_hand_without_stripe(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    text = transfer_text(order_id)
    report(client, payload(text))
    report(client, payload(text))
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    staff_login(client, None)
    page = "/api/admin/refunds"
    [held] = [
        row for row in client.get(page).json() if row["order_id"] == str(order_id)
    ]
    assert (held["reason"], held["can_settle"], held["can_retry"]) == (
        "bank_second",
        True,
        False,
    )
    retry = client.post(f"{page}/{held['id']}/retry", headers=cash_headers("again"))
    assert retry.json()["detail"]["code"] == "refund_not_held"
    paid = client.post(
        f"{page}/{held['id']}/paid-by-hand",
        headers=cash_headers("hand"),
        json={"amount_minor": price, "reason": "Transferred back"},
    )
    assert paid.status_code == 200, paid.text
    assert refunds(order_id) == [(price, "succeeded", None)]


def test_a_bank_refund_counts_when_staff_paid_it_back(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    with Session(database_engine()) as db:
        sold_on = database_time(db).astimezone(local_time) - timedelta(days=35)
    transfer_date = sold_on.strftime(sepay.time_format)

    def sales() -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
        with TestClient(app, base_url=test_checkout.origin) as admin:
            staff_login(admin, None)
            all_time = admin.get("/api/admin/revenue")
            chart = admin.get("/api/admin/revenue/report?period=30d")
            assert all_time.status_code == chart.status_code == 200
            [vnd] = [
                row for row in chart.json()["currencies"] if row["currency"] == "VND"
            ] or [None]
            [total] = [row for row in all_time.json() if row["currency"] == "VND"] or [
                None
            ]

            def amounts(row: dict[str, int] | None) -> tuple[int, int]:
                if row is None:
                    return (0, 0)
                return (row["captured_sales_minor"], row["settled_sale_refunds_minor"])

            return (
                amounts(total),
                amounts(vnd["current"] if vnd else None),
                amounts(vnd["previous"] if vnd else None),
            )

    before = sales()
    text = transfer_text(order_id)
    # Money that is not a sale never counts as one.
    report(client, payload(text, price - 5, transactionDate=transfer_date))
    assert sales() == before
    report(client, payload(text, transactionDate=transfer_date))
    captured = (
        (before[0][0] + price, before[0][1]),
        before[1],
        (before[2][0] + price, before[2][1]),
    )
    assert sales() == captured
    order = client.get(f"/api/orders/{order_id}").json()
    cancelled = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": order["revision"], "shipment_ids": []},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert (price, "needs_review", "bank_refund") in refunds(order_id)
    assert sales() == captured
    with TestClient(app, base_url=test_checkout.origin) as admin:
        staff_login(admin, None)
        [sale_refund, other_refund] = sorted(
            (
                row
                for row in admin.get("/api/admin/refunds").json()
                if row["order_id"] == str(order_id)
            ),
            key=lambda row: row["amount_minor"],
            reverse=True,
        )
        path = f"/api/admin/refunds/{sale_refund['id']}/paid-by-hand"
        refused = admin.post(
            path,
            headers=cash_headers("wrong-amount"),
            json={"amount_minor": price - 5, "reason": "Sent back"},
        )
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"] == {"code": "refund_amount_mismatch"}
        assert sales() == captured
        for row in (sale_refund, other_refund):
            paid = admin.post(
                f"/api/admin/refunds/{row['id']}/paid-by-hand",
                headers=cash_headers(row["id"]),
                json={"amount_minor": row["amount_minor"], "reason": "Sent back"},
            )
            assert paid.status_code == 200, paid.text
    assert sales() == (
        (captured[0][0], captured[0][1] + price),
        (captured[1][0], captured[1][1] + price),
        captured[2],
    )


def test_the_export_lists_the_transfers_and_deletion_waits_for_the_refund(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data
    email = sign_in(client)
    signed_in_ago(email, 0)
    order_id = place(checkout_data)
    first = payload(transfer_text(order_id), price - 1)
    report(client, first)
    make_overdue(order_id)
    expire_due(database_engine(), limit=None, cash_only=True)
    export = client.post("/api/me/export", headers=headers)
    assert export.status_code == 200, export.text
    [order] = export.json()["orders"]
    assert order["payment"] == {
        "method": "bank_transfer",
        "state": "closed",
        "expected_minor": price,
    }
    [row] = order["bank_transfers"]
    assert (row["amount_minor"], row["reference"], row["outcome"]) == (
        price - 1,
        first["referenceCode"],
        "wrong_amount",
    )
    from tori.account_deletion import blockers
    from tori.models import User

    with Session(database_engine()) as db:
        user = db.scalars(select(User).where(User.email == email)).one()
        assert "pending_refund" in blockers(db, user)


def test_no_secret_and_no_customer_words_reach_the_log(
    checkout_data: Data,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = checkout_data
    monkeypatch.setenv("SEPAY_API_TOKEN", "test-only-api-token")
    caplog.set_level(logging.DEBUG)
    order_id = place(checkout_data)
    good = payload(f"{transfer_text(order_id)} NGUYEN VAN HIDDEN")
    report(client, good)
    report(client, payload("NGUYEN VAN HIDDEN"))
    for body in (b"{", json.dumps({**good, "id": "NGUYEN VAN HIDDEN"}).encode()):
        client.post(hook, content=body, headers=signed(body))
    client.post(hook, content=b"{}", headers=signed(b"{}", key="wrong-secret-entirely"))
    answers = [httpx.Response(401), httpx.Response(200, json={"data": "HIDDEN"})]
    for answer in answers:
        monkeypatch.setattr(
            sepay, "transport", httpx.MockTransport(lambda _, answer=answer: answer)
        )
        with pytest.raises((OSError, ValueError)) as caught:
            sepay.fetch_missed(database_engine())
        assert "test-only-api-token" not in str(caught.value)
    for hidden in (secret, "test-only-api-token", "HIDDEN", account):
        assert hidden not in caplog.text


def listed(data: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """The same transfer as SePay's API v2 lists it: another id, other names."""
    return {
        "id": str(uuid4()),
        "transaction_date": data["transactionDate"],
        "account_number": data["accountNumber"],
        "va": None,
        "transfer_type": data["transferType"],
        "amount_in": data["transferAmount"],
        "amount_out": 0,
        "transaction_content": data["content"],
        "reference_number": data["referenceCode"],
        "webhook_success": 0,
    } | changes


def test_a_lost_report_is_fetched_from_the_test_api_once(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id))
    other = payload("unknown")
    pages = [
        [listed(data), listed(data, transfer_type="out", amount_in=0)],
        [listed(other)],
    ]
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        page = int(request.url.params["page"])
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": pages[page - 1],
                "meta": {"pagination": {"has_more": page < len(pages)}},
            },
        )

    monkeypatch.setattr(sepay, "transport", httpx.MockTransport(answer))
    sepay.fetch_missed(database_engine())
    assert asked == []  # No token, no call.
    monkeypatch.setenv("SEPAY_API_TOKEN", "test-only-api-token")
    sepay.fetch_missed(database_engine())
    assert {request.url.host for request in asked} == {"userapi-sandbox.sepay.vn"}
    assert asked[0].headers["authorization"] == "Bearer test-only-api-token"
    since = datetime.strptime(
        asked[0].url.params["transaction_date_from"], "%Y-%m-%d %H:%M:%S"
    ).replace(tzinfo=local_time)
    age = datetime.now(local_time) - since
    assert timedelta(hours=23) < age < timedelta(hours=25)
    assert state(order_id) == ("kept", "captured")
    # The webhook may still come: its id differs, the bank's reference does not.
    report(client, data)
    report(client, other)
    sepay.fetch_missed(database_engine())
    assert outcomes(order_id) == ["paid"]
    with Session(database_engine()) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(BankTransfer)
                .where(BankTransfer.reference == other["referenceCode"])
            )
            == 1
        )


def test_the_webhook_first_and_the_api_later_count_once(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id))
    report(client, data)
    nameless = payload(transfer_text(order_id), referenceCode="")
    rows = [listed(data), listed(nameless)]
    monkeypatch.setenv("SEPAY_API_TOKEN", "test-only-api-token")
    monkeypatch.setattr(
        sepay,
        "transport",
        httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"data": rows, "meta": {"pagination": {"has_more": False}}},
            )
        ),
    )
    sepay.fetch_missed(database_engine())
    # Without a reference nobody can tell it from one already counted.
    assert outcomes(order_id) == ["paid"]


def test_the_database_refuses_a_bank_order_in_dollars(checkout_data: Data) -> None:
    order_id = place(checkout_data)
    with Session(database_engine()) as db:
        db.get_one(Payment, order_id).currency = "USD"
        with pytest.raises(IntegrityError):
            db.commit()


def test_a_total_above_one_card_charge_is_refused(checkout_data: Data) -> None:
    client, sku, stores = checkout_data
    test_checkout.set_price(sku, 100_000_000)
    with pytest.raises(AssertionError, match="bank_transfer_ineligible"):
        terms(client, sku, stores[0])
    test_checkout.set_price(sku, 99_999_999)
    terms(client, sku, stores[0])


def test_a_bank_order_holds_stock_half_an_hour_and_leaves_stripe_no_job(
    checkout_data: Data,
) -> None:
    order_id = place(checkout_data)
    with Session(database_engine()) as db:
        order = db.get_one(Order, order_id)
        assert order.deadline - database_time(db) <= timedelta(minutes=30)
        assert (
            db.scalar(
                select(func.count())
                .select_from(OutboxJob)
                .where(OutboxJob.order_id == order_id)
            )
            == 0
        )


def test_a_bank_transfer_does_not_get_around_the_deposit(checkout_data: Data) -> None:
    client, sku, stores = checkout_data
    test_checkout.set_price(sku, 120_158_574)
    with pytest.raises(AssertionError, match="bank_transfer_ineligible"):
        terms(client, sku, stores[0])
    cart = client.get("/api/cart").json()
    offered = client.post(
        "/api/quotes/preview",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
        },
    ).json()
    assert offered["deposit_minor"] == 12_016_000


def test_the_payment_status_follows_the_right_transfer_not_a_wrong_one(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)

    def status() -> str:
        return str(client.get(f"/api/orders/{order_id}").json()["payment_status"])

    assert status() == "unpaid"
    # Too much, and it goes back: the order itself still waits for its money.
    report(client, payload(transfer_text(order_id), price + 1))
    assert status() == "unpaid"
    with Session(database_engine()) as db, db.begin():
        db.scalars(
            select(Refund).where(Refund.order_id == order_id)
        ).one().status = "succeeded"
    assert status() == "unpaid"
    report(client, payload(transfer_text(order_id)))
    assert status() == "paid"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    ("locale", "bank_words", "card_words"),
    [("vi", "vào tài khoản ngân hàng", "thẻ"), ("en", "to your bank account", "card")],
)
def test_a_parcel_that_comes_back_is_refunded_by_hand_and_not_to_a_card(
    checkout_data: Data, locale: str, bank_words: str, card_words: str
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    body = pay_request(
        client,
        sku,
        1,
        delivery_locality=sku,
        delivery_address="Test address",
        payment_method="bank_transfer",
    ) | {"payment_method": "bank_transfer"}
    placed = client.post("/api/orders", headers=cash_headers("parcel"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    detail = client.get(f"/api/orders/{order_id}").json()
    report(client, payload(transfer_text(order_id), detail["total_minor"]))
    assert state(order_id) == ("kept", "captured")
    speak(order_id, locale)
    path = f"/api/admin/orders/{order_id}/shipments/{detail['shipments'][0]['id']}"
    with TestClient(app, base_url=test_checkout.origin) as staff:
        staff_login(staff, None)
        steps: list[tuple[str, dict[str, object], str]] = [
            ("dispatch", {"tracking": "T-1"}, "notify_shipped"),
            ("attempt", {"action": "refuse", "reason": "No"}, "notify_not_delivered"),
            (
                "attempt",
                {"action": "return", "condition": "saleable", "reason": "Whole"},
                "notify_returned",
            ),
        ]
        for step, sent, purpose in steps:
            done = staff.post(
                f"{path}/{step}", headers=cash_headers(uuid4().hex), json=sent
            )
            assert done.status_code == 200, done.text
            [mail] = [m for m in order_mails(order_id) if m.purpose == purpose]
            assert card_words not in mail.body, mail.body
            assert (bank_words in mail.body) == (step == "attempt"), mail.body
    goods = sum(unit["net_minor"] for unit in detail["units"])
    assert detail["fee_minor"] > 0
    assert refunds(order_id) == [(goods, "needs_review", "bank_refund")]
