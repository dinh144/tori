"""VNPay against a local fake that signs as the public documentation describes.

Nothing here reaches the real sandbox: an approved payment there is still to be proved.
"""

import hashlib
import hmac
import json
import logging
import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Event
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
import test_checkout
import test_payment_recovery
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from test_cash import cash_headers
from test_checkout import (
    add_code,
    headers,
    make_overdue,
    origin,
    pickup_slot,
    set_price,
    staff_login,
)
from test_payment_recovery import (
    held,
    order_and_payment,
    place,
    refund_state,
)
from test_rewards import collect, grant, ledger, points, return_unit

from tori import checkout, worker
from tori.db import database_engine
from tori.discounts import charge_refusal
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    CaptureDecision,
    ExchangeRate,
    Inventory,
    Order,
    OutboxJob,
    Payment,
    PaymentDebit,
    Refund,
    RefundAttempt,
    Variant,
)
from tori.orders import expire_due
from tori.rates import database_time, local_time
from tori.refunds import refund_tick, submit_refund
from tori.staff_desk import review_reasons
from tori.vnpay import (
    Vnpay,
    VnpayClient,
    client_ip,
    dong,
    encode,
    outcome,
    signed_params,
    vnpay_settings,
)
from tori.vnpay_payments import VnpayRefunds, vnpay_tick

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
checkout_data = test_checkout.checkout_data
full_cap = test_checkout.full_cap
only_this_tests_work = test_payment_recovery.only_this_tests_work
shop = test_rewards.shop
Data = tuple[TestClient, str, list[int]]
Shop = tuple[TestClient, TestClient, str, list[int]]
code, secret, price = "TORITEST", "local-fake-secret", 6_500_125

# Printed on pay.html (30 October 2026). Their secrets are not published, so these prove
# the order and the encoding of the signed text, not the hash.
published_link = (
    "vnp_Amount=1806000&vnp_Command=pay&vnp_CreateDate=20210801153333&vnp_CurrCode=VND"
    "&vnp_IpAddr=127.0.0.1&vnp_Locale=vn&vnp_OrderInfo=Thanh+toan+don+hang+%3A5"
    "&vnp_OrderType=other&vnp_ReturnUrl=https%3A%2F%2Fdomainmerchant.vn%2FReturnUrl"
    "&vnp_TmnCode=DEMOV210&vnp_TxnRef=5&vnp_Version=2.1.0"
)
published_ipn = (
    "vnp_Amount=1000000&vnp_BankCode=NCB&vnp_BankTranNo=VNP14226112&vnp_CardType=ATM"
    "&vnp_OrderInfo=Thanh+toan+don+hang+thoi+gian%3A+2023-12-07+17%3A00%3A44"
    "&vnp_PayDate=20231207170112&vnp_ResponseCode=00&vnp_TmnCode=CTTVNP01"
    "&vnp_TransactionNo=14226112&vnp_TransactionStatus=00&vnp_TxnRef=166117"
)


def php_urlencode(value: str) -> str:
    """Written from PHP's manual, so the fake does not share Tori's encoder."""
    return "".join(
        chr(byte)
        if chr(byte).isascii() and (chr(byte).isalnum() or chr(byte) in "-_.")
        else "+"
        if byte == 32
        else f"%{byte:02X}"
        for byte in value.encode()
    )


def sha512(data: str, key: str = secret) -> str:
    return hmac.new(key.encode(), data.encode(), hashlib.sha512).hexdigest()


def signed_query(params: dict[str, str], key: str = secret) -> str:
    query = "&".join(
        f"{php_urlencode(name)}={php_urlencode(params[name])}"
        for name in sorted(params)
    )
    return f"{query}&vnp_SecureHash={sha512(query, key)}"


class FakeVnpay:
    """The gateway: remembers payments and refunds, signs every answer."""

    query_fields = (
        "RequestId Version Command TmnCode TxnRef TransactionDate CreateDate IpAddr "
        "OrderInfo"
    )
    refund_fields = (
        "RequestId Version Command TmnCode TransactionType TxnRef Amount TransactionNo "
        "TransactionDate CreateBy CreateDate IpAddr OrderInfo"
    )
    answer_fields = (
        "ResponseId Command ResponseCode Message TmnCode TxnRef Amount BankCode PayDate "
        "TransactionNo TransactionType TransactionStatus OrderInfo"
    )

    def __init__(self) -> None:
        self.payments: dict[str, dict[str, str]] = {}
        self.refunds: dict[str, dict[str, str]] = {}
        self.seen: list[dict[str, str]] = []
        self.refund_code, self.refund_state = "00", "05"
        self.query_code = ""
        self.answer: dict[str, str] = {}
        self.answers_about_refunds = True
        self.fail: Callable[[dict[str, str]], None] = lambda body: None
        self.after: Callable[[dict[str, str]], None] = lambda body: None
        self.key = secret
        self.client = VnpayClient(
            Vnpay(code, secret), httpx.MockTransport(self.respond)
        )

    def pay(
        self, order_id: UUID, *, status: str = "00", amount: int | None = None
    ) -> str:
        if amount is None:
            amount = order_and_payment(order_id)[1].expected_minor
        number = str(14_000_000 + uuid4().int % 10_000_000)
        self.payments[order_id.hex] = {
            "TransactionNo": number,
            "TransactionType": "01",
            "TransactionStatus": status,
            "Amount": str(amount * 100),
        }
        return number

    def ipn(self, order_id: UUID, response: str = "00", **changes: str) -> str:
        paid = self.payments[order_id.hex]
        params = {
            "vnp_Amount": paid["Amount"],
            "vnp_BankCode": "NCB",
            "vnp_BankTranNo": f"VNP{paid['TransactionNo']}",
            "vnp_CardType": "ATM",
            "vnp_OrderInfo": f"Thanh toan don hang Tori {order_id.hex}",
            "vnp_PayDate": "20261222170112",
            "vnp_ResponseCode": response,
            "vnp_TmnCode": code,
            "vnp_TransactionNo": paid["TransactionNo"],
            "vnp_TransactionStatus": paid["TransactionStatus"],
            "vnp_TxnRef": order_id.hex,
            **changes,
        }
        return signed_query(params)

    def respond(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == (
            "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
        )
        assert request.method == "POST"
        assert request.headers["content-type"] == "application/json"
        body: dict[str, str] = json.loads(request.content)
        self.seen.append(body)
        self.fail(body)
        refund = body["vnp_Command"] == "refund"
        fields = self.refund_fields if refund else self.query_fields
        signed = "|".join(body[f"vnp_{name}"] for name in fields.split())
        assert body["vnp_SecureHash"] == sha512(signed)
        assert len(body["vnp_RequestId"]) <= 32
        order, _ = order_and_payment(UUID(hex=body["vnp_TxnRef"]))
        reserved = datetime.fromisoformat(order.snapshot["reserved_at"])
        assert body["vnp_TransactionDate"] == (
            f"{reserved.astimezone(local_time):%Y%m%d%H%M%S}"
        )
        found = self.payments.get(body["vnp_TxnRef"])
        answer_code = self.refund_code if refund else self.query_code
        if found is None:
            answer_code = answer_code or "91"
        elif refund and answer_code == "00":
            assert body["vnp_TransactionNo"] == found["TransactionNo"]
            whole = body["vnp_Amount"] == found["Amount"]
            assert body["vnp_TransactionType"] == ("02" if whole else "03")
            # Wide enough that the unique refund number never collides by chance.
            number = str(24 * 10**14 + uuid4().int % 10**14)
            found = self.refunds[number] = {
                "TransactionNo": number,
                "TransactionType": body["vnp_TransactionType"],
                "TransactionStatus": self.refund_state,
                "Amount": body["vnp_Amount"],
            }
        elif not refund and self.answers_about_refunds:
            found = self.refunds.get(body.get("vnp_TransactionNo", ""), found)
        self.after(body)
        answer: dict[str, Any] = {
            "ResponseId": uuid4().hex,
            "Command": body["vnp_Command"],
            "ResponseCode": answer_code or "00",
            "Message": "Giao dịch thành công",
            "TmnCode": code,
            "TxnRef": body["vnp_TxnRef"],
            "BankCode": "NCB",
            "PayDate": "20261222170112",
            "OrderInfo": "Truy vấn",
            **(found or {}),
            **self.answer,
        }
        names = self.answer_fields + (
            "" if refund else " PromotionCode PromotionAmount"
        )
        hashed = "|".join(answer.get(name, "") for name in names.split())
        answer["SecureHash"] = self.answer.get("SecureHash", sha512(hashed, self.key))
        return httpx.Response(
            200, json={f"vnp_{name}": value for name, value in answer.items()}
        )


@pytest.fixture
def vnpay(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeVnpay]:
    monkeypatch.setenv("VNPAY_TMN_CODE", code)
    monkeypatch.setenv("VNPAY_HASH_SECRET", secret)
    monkeypatch.delenv("VNPAY_BASE_URL", raising=False)
    yield FakeVnpay()


def vnpay_body(data: Data, quantity: int = 1, **terms: Any) -> dict[str, Any]:
    client, sku, stores = data
    body = test_checkout.pay_request(
        client,
        sku,
        quantity,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        payment_method="vnpay",
        **terms,
    )
    return {**body, "payment_method": "vnpay"}


def order_with_vnpay(data: Data, quantity: int = 1, **terms: Any) -> UUID:
    placed = data[0].post(
        "/api/orders",
        headers=cash_headers(uuid4().hex),
        json=vnpay_body(data, quantity, **terms),
    )
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


def open_link(client: TestClient, order_id: UUID) -> dict[str, str]:
    opened = client.post(f"/api/orders/{order_id}/vnpay", headers=headers)
    assert opened.status_code == 200, opened.text
    assert opened.headers["cache-control"] == "no-store"
    assert opened.json()["state"] == "open", opened.text
    return dict(parse_qsl(urlsplit(opened.json()["redirect_url"]).query))


def opened_order(data: Data, quantity: int = 1, **terms: Any) -> UUID:
    order_id = order_with_vnpay(data, quantity, **terms)
    open_link(data[0], order_id)
    return order_id


def call(client: TestClient, query: str) -> str:
    answer = client.get(f"/api/webhooks/vnpay?{query}")
    assert answer.status_code == 200
    assert set(answer.json()) == {"RspCode", "Message"}
    return str(answer.json()["RspCode"])


def states(order_id: UUID) -> tuple[str, str, str | None]:
    order, payment = order_and_payment(order_id)
    with Session(database_engine()) as db:
        [*reasons] = review_reasons(db, [order_id])[order_id]
    return order.state, payment.state, ", ".join(reasons) or None


def debits(order_id: UUID, *, open_only: bool = True) -> list[tuple[str, str, int]]:
    """What VNPay took without settling the order: number, reason, VND times 100."""
    with Session(database_engine()) as db:
        return [
            (row.number, row.reason, row.provider_amount or 0)
            for row in db.scalars(
                select(PaymentDebit)
                .where(PaymentDebit.order_id == order_id)
                .order_by(PaymentDebit.recorded_at)
            )
            if row.resolved_at is None or not open_only
        ]


def staff_view(order_id: UUID) -> dict[str, Any]:
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        shown = admin.get(f"/api/admin/orders/{order_id}")
        assert shown.status_code == 200, shown.text
        return dict(shown.json())


def decide(order_id: UUID, **body: Any) -> str:
    """An administrator's decision on the order page: "ok" or the error code."""
    store = body.pop("store", None)
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, store)
        answer = admin.post(
            f"/api/admin/orders/{order_id}/payment-review",
            json={"note": "Seen in the portal", **body},
            headers={"Origin": origin},
        )
    if answer.status_code == 204:
        return "ok"
    detail = answer.json()["detail"]
    return str(detail["code"]) if isinstance(detail, dict) else "invalid"


def decide_debit(order_id: UUID, shown: dict[str, Any]) -> str:
    seen = {name: shown[name] for name in shown if name != "recorded_at"}
    return decide(order_id, action="debit", **seen)


def close_debits(order_id: UUID) -> None:
    for shown in staff_view(order_id)["payment_debits"]:
        assert decide_debit(order_id, shown) == "ok"


def notes(order_id: UUID) -> list[tuple[str, str | None]]:
    with Session(database_engine()) as db:
        return [
            (row.action, row.note)
            for row in db.scalars(
                select(AdminAuditEvent)
                .where(
                    AdminAuditEvent.subject_id == str(order_id),
                    AdminAuditEvent.action.startswith("payment."),
                )
                .order_by(AdminAuditEvent.id)
            )
        ]


def captures(order_id: UUID) -> list[tuple[str, str, int]]:
    with Session(database_engine()) as db:
        return [
            (row.source, row.outcome, row.amount_minor)
            for row in db.scalars(
                select(CaptureDecision).where(CaptureDecision.order_id == order_id)
            )
        ]


def shift(order_id: UUID, **ages: timedelta) -> None:
    """Move an order's recorded times into the past."""
    with Session(database_engine()) as db, db.begin():
        order, payment = db.get_one(Order, order_id), db.get_one(Payment, order_id)
        now = database_time(db)
        if "deadline" in ages:
            order.deadline = now - ages["deadline"]
        if "sent" in ages:
            payment.first_sent_at = now - ages["sent"]
        if "checked" in ages:
            payment.last_checked_at = now - ages["checked"]
        if "closed" in ages:
            payment.closed_at = now - ages["closed"]


def queries(fake: FakeVnpay, order_id: UUID) -> int:
    return sum(
        body["vnp_Command"] == "querydr" and body["vnp_TxnRef"] == order_id.hex
        for body in fake.seen
    )


def tick(fake: FakeVnpay) -> None:
    vnpay_tick(database_engine(), fake.client)


# Signing


@pytest.mark.parametrize("published", [published_link, published_ipn])
def test_signed_text_equals_the_published_examples(published: str) -> None:
    params = dict(parse_qsl(published))
    shuffled = dict(sorted(params.items(), key=lambda item: item[1]))
    assert encode(shuffled) == published
    query = f"{published}&vnp_SecureHash={sha512(published)}"
    assert signed_params(Vnpay(code, secret), query) == params


@pytest.mark.parametrize(
    ("value", "encoded"),
    [
        ("hai mot", "hai+mot"),
        (" hai  mot ", "+hai++mot+"),
        ("a+b", "a%2Bb"),
        ("Đơn hàng", "%C4%90%C6%A1n+h%C3%A0ng"),
        ("Xe đạp ở Huế", "Xe+%C4%91%E1%BA%A1p+%E1%BB%9F+Hu%E1%BA%BF"),
        # Composed and combining accents are different bytes and stay different.
        ("e\u0302", "e%CC%82"),
        ("ê", "%C3%AA"),
        ("a&b=c?d#e", "a%26b%3Dc%3Fd%23e"),
        ("https://tori.vn/a", "https%3A%2F%2Ftori.vn%2Fa"),
        ("100%", "100%25"),
        ("-_.", "-_."),
        ("~*", "%7E%2A"),
        ("'\"(),!", "%27%22%28%29%2C%21"),
        ("2026-12-22 17:00:44", "2026-12-22+17%3A00%3A44"),
        ("🚲", "%F0%9F%9A%B2"),
    ],
)
def test_encoding_of_spaces_vietnamese_and_reserved_characters(
    value: str, encoded: str
) -> None:
    assert (
        encode({"vnp_X": value})
        == f"vnp_X={encoded}"
        == f"vnp_X={php_urlencode(value)}"
    )
    params = {"vnp_OrderInfo": value, "vnp_Amount": "1000000"}
    config = Vnpay(code, secret)
    assert signed_params(config, signed_query(params)) == params
    # A proxy may write a space as %20; the signed text is still the same.
    assert signed_params(config, signed_query(params).replace("+", "%20")) == params


def test_every_single_character_is_encoded_as_php_does() -> None:
    letters = [chr(point) for point in range(1, 0x250)]
    letters += [chr(point) for point in range(0x1EA0, 0x1F00)]
    for letter in letters:
        assert encode({"v": letter}) == f"v={php_urlencode(letter)}", hex(ord(letter))


def test_altered_or_ambiguous_calls_are_refused() -> None:
    config = Vnpay(code, secret)
    query = signed_query({"vnp_Amount": "1000000", "vnp_TxnRef": "5"})
    assert signed_params(config, query)
    assert signed_params(config, query.replace("1000000", "9000000")) is None
    assert signed_params(config, query + "&vnp_Extra=1") is None
    assert signed_params(config, query + "&vnp_Amount=1000000") is None
    assert signed_params(config, query.split("&vnp_SecureHash")[0]) is None
    assert signed_params(config, "vnp_Amount=1&vnp_SecureHash=%C4%90") is None
    fields = {f"vnp_{n}": "1" for n in range(50)}
    assert signed_params(config, signed_query({"vnp_0": "1"}))
    assert signed_params(config, signed_query(fields)) is None, "Too many fields"
    assert signed_params(Vnpay(code, "other"), query) is None
    # VNPay's samples disagree about empty values: PHP signs them, Java and C# do not.
    empty = {"vnp_Amount": "1000000", "vnp_BankTranNo": ""}
    assert signed_params(config, signed_query(empty)) == empty
    without = signed_query({"vnp_Amount": "1000000"})
    assert signed_params(config, without + "&vnp_BankTranNo=") == empty
    # Names without the prefix are not part of the signature and are dropped.
    assert signed_params(config, query + "&utm=1") == signed_params(config, query)


@pytest.mark.parametrize(
    ("status", "response", "expected"),
    [
        ("00", "00", "paid"),
        ("00", None, "paid"),
        ("02", "24", "failed"),
        ("02", "11", "failed"),
        ("02", None, "failed"),
        ("01", "99", "open"),
        ("01", None, "open"),
        ("00", "24", "review"),
        ("02", "00", "review"),
        ("", "00", "review"),
        ("04", "99", "review"),
        ("07", "07", "review"),
        ("02", "07", "review"),
        ("", "", "review"),
    ],
)
def test_both_codes_must_say_paid(
    status: str, response: str | None, expected: str
) -> None:
    assert outcome(status, response) == expected


def test_amounts_and_addresses() -> None:
    assert dong("650012500") == price
    for wrong in ("", "650012550", "-100", "1e4", "٣٠٠", "1" * 13, "100.0"):
        assert dong(wrong) is None
    assert client_ip("::1") == "::1" and client_ip("testclient") == "127.0.0.1"


# Settings


@pytest.mark.parametrize(
    "host",
    [
        "https://pay.vnpay.vn",
        "https://vnpayment.vn",
        "http://sandbox.vnpayment.vn",
        "https://sandbox.vnpayment.vn.example.test",
        "https://sandbox.vnpayment.vn@example.test",
    ],
)
def test_any_other_host_stops_the_api_and_the_worker(
    host: str, monkeypatch: pytest.MonkeyPatch, vnpay: FakeVnpay
) -> None:
    monkeypatch.setenv("VNPAY_BASE_URL", host)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    with pytest.raises(RuntimeError, match="VNPAY_BASE_URL"), TestClient(app):
        pass
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    assert worker.main() == 1


def test_settings_switch_and_never_show_the_secret(
    monkeypatch: pytest.MonkeyPatch, vnpay: FakeVnpay
) -> None:
    monkeypatch.setenv("VNPAY_BASE_URL", "https://sandbox.vnpayment.vn/")
    config = vnpay_settings()
    assert config == Vnpay(code, secret) and secret not in repr(config)
    # A code that VNPay cannot have sent would only fail after the customer ordered.
    for wrong in ("TORITES", "TORITEST1", "TORI-EST", "TORITÉST"):
        monkeypatch.setenv("VNPAY_TMN_CODE", wrong)
        assert vnpay_settings() is None
    monkeypatch.setenv("VNPAY_TMN_CODE", code)
    monkeypatch.setenv("VNPAY_HASH_SECRET", " ")
    assert vnpay_settings() is None


def test_signed_addresses_stay_out_of_the_access_log() -> None:
    dockerfile = Path(__file__).parents[1] / "Dockerfile"
    assert '"--no-access-log"' in dockerfile.read_text()


def test_worker_runs_with_vnpay_alone(
    monkeypatch: pytest.MonkeyPatch, vnpay: FakeVnpay
) -> None:
    ran: list[str] = []

    class Once(Event):
        def wait(self, timeout: float | None = None) -> bool:
            self.set()
            return True

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setattr(worker, "Event", Once)
    monkeypatch.setattr(worker, "payment_tick", lambda *a, **k: ran.append("card"))
    monkeypatch.setattr(worker, "vnpay_tick", lambda *a, **k: ran.append("vnpay"))
    assert worker.main() == 0 and ran == ["vnpay"]
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.delenv("STRIPE_LOG", raising=False)
    assert worker.main() == 0 and ran == ["vnpay", "card", "vnpay"]
    # A wrong setting of one provider leaves the other one running.
    ran.clear()
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_wrong")
    assert worker.main() == 0 and ran == ["vnpay"]
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.setenv("VNPAY_BASE_URL", "https://pay.vnpay.vn")
    assert worker.main() == 0 and ran == ["vnpay", "card"]
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_wrong")
    assert worker.main() == 1 and ran == ["vnpay", "card"]


# Checkout and payment link


def test_off_without_settings_and_shown_with_them(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    methods = "/api/checkout/payment-methods"
    assert client.get(methods).json()["vnpay"] is True
    body = vnpay_body(checkout_data)
    monkeypatch.delenv("VNPAY_TMN_CODE")
    assert client.get(methods).json()["vnpay"] is False
    refused = client.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "vnpay_disabled"


@pytest.mark.parametrize("by_worker", [False, True])
def test_pause_stops_new_orders_and_still_settles_open_ones(
    checkout_data: Data,
    monkeypatch: pytest.MonkeyPatch,
    vnpay: FakeVnpay,
    by_worker: bool,
) -> None:
    client = checkout_data[0]
    body = vnpay_body(checkout_data)
    with monkeypatch.context() as paused:
        paused.setenv("VNPAY_PAUSED", "1")
        assert client.get("/api/checkout/payment-methods").json()["vnpay"] is False
        refused = client.post("/api/orders", headers=cash_headers("p"), json=body)
        assert refused.json()["detail"]["code"] == "vnpay_disabled"
    order_id = order_with_vnpay(checkout_data)
    monkeypatch.setenv("VNPAY_PAUSED", "1")
    # An order that was already placed can still be paid, by either way to hear of it.
    open_link(client, order_id)
    vnpay.pay(order_id)
    if by_worker:
        shift(order_id, sent=timedelta(minutes=5))
        tick(vnpay)
    else:
        assert call(client, vnpay.ipn(order_id)) == "00"
    assert states(order_id) == ("kept", "captured", None)


def test_link_carries_the_frozen_order_and_the_hold(
    checkout_data: Data,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    vnpay: FakeVnpay,
) -> None:
    caplog.set_level(logging.DEBUG)
    # Neither a Stripe key nor the Stripe worker is needed.
    monkeypatch.delenv("STRIPE_SECRET_KEY")
    client = checkout_data[0]
    # The page is in English, the order is still in VND.
    order_id = order_with_vnpay(checkout_data, locale="en")
    order, payment = order_and_payment(order_id)
    assert (payment.method, payment.currency, order.currency) == ("vnpay", "VND", "VND")
    assert payment.first_sent_at is None
    path = f"/api/orders/{order_id}/vnpay"
    assert client.post(path).status_code == 403
    with TestClient(app, base_url=origin) as stranger:
        assert stranger.post(path, headers=headers).status_code == 401
    url = client.post(path, headers=headers).json()["redirect_url"]
    assert url.startswith("https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?")
    query, signature = urlsplit(url).query.split("&vnp_SecureHash=")
    assert signature == sha512(query)
    link = dict(parse_qsl(query))
    assert list(link) == sorted(link)
    created = datetime.fromisoformat(order.snapshot["reserved_at"])
    assert link == {
        "vnp_Amount": str(price * 100),
        "vnp_Command": "pay",
        "vnp_CreateDate": f"{created.astimezone(local_time):%Y%m%d%H%M%S}",
        "vnp_CurrCode": "VND",
        "vnp_ExpireDate": f"{order.deadline.astimezone(local_time):%Y%m%d%H%M%S}",
        "vnp_IpAddr": "127.0.0.1",
        "vnp_Locale": "en",
        "vnp_OrderInfo": f"Thanh toan don hang Tori {order_id.hex}",
        "vnp_OrderType": "other",
        "vnp_ReturnUrl": f"{origin}/orders/{order_id}/result",
        "vnp_TmnCode": code,
        "vnp_TxnRef": order_id.hex,
        "vnp_Version": "2.1.0",
    }
    assert client.post(path, headers=headers).json()["redirect_url"] == url
    vnpay.pay(order_id)
    ipn = vnpay.ipn(order_id)
    assert call(client, ipn) == "00"
    logged = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("tori") or record.name == "httpx"
    )
    assert secret not in caplog.text and signature not in caplog.text
    assert ipn.rsplit("=", 1)[1] not in logged


def test_order_must_use_the_quoted_method(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    body = vnpay_body(checkout_data)
    del body["payment_method"]
    refused = client.post("/api/orders", headers=cash_headers("card"), json=body)
    assert refused.json()["detail"]["code"] == "payment_method_changed"


def test_nothing_to_pay_needs_no_vnpay(
    checkout_data: Data,
    full_cap: None,
    monkeypatch: pytest.MonkeyPatch,
    vnpay: FakeVnpay,
) -> None:
    monkeypatch.delenv("VNPAY_TMN_CODE")
    monkeypatch.delenv("VNPAY_HASH_SECRET")
    order_id = order_with_vnpay(
        checkout_data, discount_codes=[add_code(checkout_data[1])]
    )
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.method, payment.state) == (
        "kept",
        "no_charge",
        "no_charge",
    )


# Amount limits


@pytest.mark.parametrize(
    ("method", "currency", "smallest", "largest"),
    [
        ("card", "VND", 10_000, 99_999_999),
        ("card", "USD", 50, 99_999_999),
        ("vnpay", "VND", 5_000, 499_999_999),
    ],
)
def test_exact_amount_limits(
    method: str, currency: str, smallest: int, largest: int
) -> None:
    def refusal(total: int) -> tuple[str, int] | None:
        return charge_refusal(total, currency, 1, method)

    assert refusal(0) is refusal(smallest) is refusal(largest) is None
    assert refusal(smallest - 1) == ("charge_below_minimum", smallest)
    assert refusal(largest + 1) == ("charge_above_maximum", largest)


def ask_quote(
    data: Data, method: str | None, quantity: int = 1, locale: str = "vi"
) -> httpx.Response:
    client, sku, stores = data
    cart = client.get("/api/cart").json()
    if not cart["lines"]:
        cart = client.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": quantity,
            },
        ).json()
    answer: Any = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": locale,
            "pickup_store_id": stores[0],
            "pickup_slot_id": pickup_slot(stores[0]),
            "payment_method": method,
        },
    )
    return answer  # type: ignore[no-any-return]


expensive = 285_122_040


def test_card_refuses_an_expensive_bike_and_names_the_methods_that_work(
    shop: Shop, monkeypatch: pytest.MonkeyPatch, vnpay: FakeVnpay
) -> None:
    buyer, _, sku, stores = shop
    set_price(sku, expensive)

    def refused() -> dict[str, Any]:
        answer = ask_quote((buyer, sku, stores), None)
        assert answer.status_code == 409
        detail: dict[str, Any] = answer.json()["detail"]
        assert detail.pop("revision")
        return detail

    reason = {
        "code": "charge_above_maximum",
        "payment_method": "card",
        "limit_minor": 99_999_999,
        "currency": "VND",
    }
    assert refused() == {**reason, "other_methods": ["vnpay", "cash_pickup"]}
    monkeypatch.delenv("VNPAY_TMN_CODE")
    assert refused() == {**reason, "other_methods": ["cash_pickup"]}
    monkeypatch.delenv("TORI_CASH_ENABLED")
    assert refused() == {**reason, "other_methods": []}


@pytest.mark.parametrize(
    ("amount", "code", "others"),
    [
        (6_000, "charge_below_minimum", ["vnpay"]),
        (3_000, "charge_below_minimum", []),
    ],
)
def test_card_in_dollars_names_vnpay_when_the_dong_amount_fits(
    shop: Shop,
    monkeypatch: pytest.MonkeyPatch,
    vnpay: FakeVnpay,
    amount: int,
    code: str,
    others: list[str],
) -> None:
    buyer, _, sku, stores = shop
    set_price(sku, amount)
    monkeypatch.delenv("TORI_CASH_ENABLED", raising=False)
    # Not in the database, where other tests would find this rate.
    rate = ExchangeRate(vnd_per_usd=Decimal(25_000))
    monkeypatch.setattr(checkout, "quote_rate", lambda *_: rate)
    refused = ask_quote((buyer, sku, stores), None, locale="en").json()["detail"]
    assert (refused["code"], refused["currency"]) == (code, "USD")
    assert refused["other_methods"] == others


def test_vnpay_takes_an_expensive_bike(shop: Shop, vnpay: FakeVnpay) -> None:
    buyer, _, sku, stores = shop
    set_price(sku, expensive)
    order_id = order_with_vnpay((buyer, sku, stores))
    assert open_link(buyer, order_id)["vnp_Amount"] == "28512204000"
    vnpay.pay(order_id)
    assert call(buyer, vnpay.ipn(order_id)) == "00"
    assert states(order_id) == ("kept", "captured", None)
    assert captures(order_id) == [("vnpay", "sale", expensive)]


def test_cash_at_the_counter_takes_any_amount(shop: Shop, vnpay: FakeVnpay) -> None:
    buyer, _, sku, stores = shop
    set_price(sku, expensive)
    # Two of them are too much for VNPay as well.
    refused = ask_quote((buyer, sku, stores), "vnpay", 2)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert (detail["code"], detail["limit_minor"], detail["other_methods"]) == (
        "charge_above_maximum",
        499_999_999,
        ["cash_pickup"],
    )
    quoted = ask_quote((buyer, sku, stores), "cash_pickup")
    assert quoted.status_code == 201, quoted.text
    assert quoted.json()["total_minor"] == 2 * expensive
    placed = buyer.post(
        "/api/orders",
        headers=cash_headers(uuid4().hex),
        json={
            "checkout_id": quoted.json()["checkout_id"],
            "revision": quoted.json()["cart_revision"],
            "quote_id": quoted.json()["quote_id"],
            "name": "Buyer",
            "email": f"{sku}@example.test",
            "phone": "0900000000",
            "payment_method": "cash_pickup",
        },
    )
    assert placed.status_code == 201, placed.text
    _, payment = order_and_payment(UUID(placed.json()["order_id"]))
    assert (payment.state, payment.expected_minor) == ("cash_due", 2 * expensive)


# IPN


def test_paid_once_however_often_vnpay_calls(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    number = vnpay.pay(order_id)
    assert states(order_id) == ("pending", "pending", None)
    assert call(client, vnpay.ipn(order_id)) == "00"
    assert call(client, vnpay.ipn(order_id)) == "02"
    assert states(order_id) == ("kept", "captured", None)
    assert captures(order_id) == [("vnpay", "sale", price)]
    assert order_and_payment(order_id)[1].provider_intent_id == f"vnpay:{number}"
    assert held(order_id) == {"consumed"}
    with Session(database_engine()) as db:
        kinds = db.scalars(select(OutboxJob.kind).where(OutboxJob.order_id == order_id))
        assert kinds.all() == ["confirm_order"]
    detail = client.get(f"/api/orders/{order_id}").json()
    assert (detail["state"], detail["payment_method"]) == ("kept", "vnpay")
    # An older failure that arrives afterwards changes nothing.
    vnpay.payments[order_id.hex]["TransactionStatus"] = "02"
    assert call(client, vnpay.ipn(order_id, "24")) == "02"
    assert states(order_id) == ("kept", "captured", None)


def test_refused_calls_confirm_nothing(checkout_data: Data, vnpay: FakeVnpay) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    good = vnpay.ipn(order_id)
    assert call(client, good[:-1] + ("0" if good[-1] != "0" else "1")) == "97"
    assert call(client, good.replace(f"={price * 100}&", "=1000000&")) == "97"
    assert call(client, vnpay.ipn(order_id, vnp_TmnCode="OTHERTMN")) == "99"
    assert call(client, vnpay.ipn(order_id, vnp_TxnRef=uuid4().hex)) == "01"
    assert call(client, vnpay.ipn(order_id, vnp_TxnRef="1' OR 1=1")) == "01"
    assert call(client, "") == "99"
    assert call(client, "vnp_X=" + "1" * 5000) == "99"
    # Failed for another amount: still unpaid, and not VNPay's final word on this order.
    failed = vnpay.ipn(order_id, "24", vnp_Amount="100", vnp_TransactionStatus="02")
    assert call(client, failed) == "04"
    assert states(order_id) == ("pending", "pending", None)
    assert captures(order_id) == []
    # The browser's address is worth nothing, signed or not.
    assert client.get(f"/api/orders/{order_id}?{good}").json()["state"] == "pending"


def test_signed_payment_link_is_no_answer_from_vnpay(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = order_with_vnpay(checkout_data)
    opened = client.post(f"/api/orders/{order_id}/vnpay", headers=headers)
    link = urlsplit(opened.json()["redirect_url"]).query
    # Empty values are left out of one of the two signed forms, so they sign too.
    empty = "&vnp_ResponseCode=&vnp_TransactionStatus=&vnp_TransactionNo="
    assert call(client, link) == call(client, link + empty) == "99"
    assert states(order_id) == ("pending", "pending", None)
    assert debits(order_id) == [] and captures(order_id) == []
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id)) == "00"
    assert states(order_id) == ("kept", "captured", None)


def test_answer_in_another_currency_is_refused(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id, vnp_CurrCode="USD")) == "99"
    assert states(order_id) == ("pending", "pending", None)
    assert debits(order_id) == [] and captures(order_id) == []
    assert call(client, vnpay.ipn(order_id, vnp_CurrCode="VND")) == "00"
    assert states(order_id) == ("kept", "captured", None)


def test_a_card_order_is_unknown_to_vnpay(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = place(checkout_data)
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id)) == "01"
    opened = client.post(f"/api/orders/{order_id}/vnpay", headers=headers)
    assert opened.status_code == 404
    assert captures(order_id) == []


def test_signed_payment_of_another_amount_goes_to_staff(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, amount=10_000)
    assert call(client, vnpay.ipn(order_id)) == "04"
    assert states(order_id) == ("pending", "pending", "settlement_mismatch")
    # The stock stays held: money was taken, so nothing is decided by a timer.
    shift(order_id, deadline=timedelta(hours=1))
    expire_due(database_engine())
    assert held(order_id) == {"active"} and captures(order_id) == []
    closed = client.post(f"/api/orders/{order_id}/vnpay", headers=headers)
    assert closed.json()["redirect_url"] is None
    shown = client.get(f"/api/orders/{order_id}").json()
    assert shown["payment_check"] == "review"


@pytest.mark.parametrize("status", ["00", "07"])
@pytest.mark.parametrize("by_worker", [False, True])
def test_wrong_amount_is_kept_after_the_right_one_arrives(
    checkout_data: Data, vnpay: FakeVnpay, status: str, by_worker: bool
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    wrong = vnpay.pay(order_id, amount=10_000, status=status)
    row = (wrong, "settlement_mismatch", 1_000_000)
    first = vnpay.ipn(order_id, status)
    assert call(client, first) == call(client, first) == "04"
    assert debits(order_id) == [row]
    # A failed attempt after it does not release the stock either.
    vnpay.pay(order_id, status="02")
    assert call(client, vnpay.ipn(order_id, "24")) == "00"
    assert states(order_id) == ("pending", "pending", "settlement_mismatch")
    vnpay.pay(order_id)
    if by_worker:
        shift(order_id, sent=timedelta(minutes=5), checked=timedelta(minutes=2))
        tick(vnpay)
    else:
        assert call(client, vnpay.ipn(order_id)) == "00"
    assert states(order_id) == ("kept", "captured", "settlement_mismatch")
    assert debits(order_id) == [row]
    close_debits(order_id)
    assert call(client, first) == "04"
    assert states(order_id) == ("kept", "captured", None)


def test_cancelled_payment_frees_the_stock_and_a_retry_never_pays_twice(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    first = opened_order(checkout_data)
    vnpay.pay(first, status="02")
    assert call(client, vnpay.ipn(first, "24")) == "00"
    assert states(first) == ("closed", "closed", None)
    assert held(first) == {"released"}
    assert call(client, vnpay.ipn(first, "24")) == "02"
    closed = client.post(f"/api/orders/{first}/vnpay", headers=headers)
    assert closed.json() == {"state": "closed", "redirect_url": None}

    second = order_with_vnpay(checkout_data)
    assert open_link(client, second)["vnp_TxnRef"] == second.hex != first.hex
    vnpay.pay(second)
    assert call(client, vnpay.ipn(second)) == "00"
    # The first attempt turns out to be paid after all: all of it goes back.
    vnpay.pay(first)
    assert call(client, vnpay.ipn(first)) == "00"
    assert call(client, vnpay.ipn(first)) == "02"
    assert captures(first) == [("vnpay", "reversal", price)]
    assert captures(second) == [("vnpay", "sale", price)]
    refund_id = only_refund(first)
    tick(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    [sent] = [body for body in vnpay.seen if body["vnp_Command"] == "refund"]
    assert (sent["vnp_TxnRef"], sent["vnp_Amount"]) == (first.hex, str(price * 100))


@pytest.mark.parametrize("status", ["00", "07"])
def test_second_transaction_for_a_paid_order_is_shown_to_staff(
    checkout_data: Data, vnpay: FakeVnpay, status: str
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id)) == "00"
    second = vnpay.ipn(
        order_id, status, vnp_TransactionNo="1", vnp_TransactionStatus=status
    )
    assert call(client, second) == call(client, second) == "02"
    assert states(order_id) == ("kept", "captured", "second_payment")
    assert debits(order_id) == [("1", "second_payment", price * 100)]
    assert len(captures(order_id)) == 1
    desk = staff_view(order_id)
    [row] = desk["payment_debits"]
    assert (row["number"], row["reason"]) == ("1", "second_payment")
    assert row["provider_amount"] == str(price * 100)
    close_debits(order_id)
    assert call(client, second) == "02"
    assert states(order_id) == ("kept", "captured", None)
    if status == "07":
        # The suspicion that a person closed became a real payment after all.
        assert call(client, vnpay.ipn(order_id, vnp_TransactionNo="1")) == "02"
        assert states(order_id) == ("kept", "captured", "second_payment")


@pytest.mark.parametrize("stock_left", [True, False])
def test_payment_after_the_hold_ended_is_a_late_capture(
    checkout_data: Data, vnpay: FakeVnpay, stock_left: bool
) -> None:
    client, sku, _ = checkout_data
    order_id = opened_order(checkout_data)
    make_overdue(order_id)
    expire_due(database_engine())
    assert states(order_id)[0] == "checking" and held(order_id) == {"released"}
    with Session(database_engine()) as db, db.begin():
        # VNPay has no session to end, so nothing is queued for the Stripe worker.
        assert not db.scalars(
            select(OutboxJob.kind).where(OutboxJob.order_id == order_id)
        ).all()
        if not stock_left:
            variant = select(Variant.id).where(Variant.sku == sku).scalar_subquery()
            db.execute(
                update(Inventory)
                .where(Inventory.variant_id == variant)
                .values(on_hand=0)
            )
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id)) == "00"
    if stock_left:
        assert states(order_id) == ("kept", "captured", None)
        assert captures(order_id) == [("vnpay", "sale", price)]
    else:
        assert states(order_id) == ("closed", "reversal_due", None)
        assert captures(order_id) == [("vnpay", "reversal", price)]
        assert refund_state(only_refund(order_id)) == ("due", None)


def test_ipn_twice_with_the_return_page_and_the_worker_at_once(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    shift(order_id, sent=timedelta(minutes=5))
    query, start = vnpay.ipn(order_id), Barrier(6)
    asked, answered = Event(), Event()

    def overlap(body: dict[str, str]) -> None:
        # The worker holds VNPay's answer until the first IPN has been handled.
        asked.set()
        assert answered.wait(timeout=10)

    vnpay.after = overlap

    def notify() -> str:
        start.wait(timeout=10)
        assert asked.wait(timeout=10), "The worker never asked VNPay"
        code = call(client, query)
        answered.set()
        return code

    def come_back() -> str:
        start.wait(timeout=10)
        return str(client.get(f"/api/orders/{order_id}").json()["state"])

    def ask() -> str:
        start.wait(timeout=10)
        tick(vnpay)
        return "asked"

    with ThreadPoolExecutor(max_workers=6) as pool:
        running = [
            pool.submit(job)
            for job in (notify, notify, notify, come_back, come_back, ask)
        ]
        results = [job.result(timeout=30) for job in running]
    assert sorted(results[:3]) in (["00", "02", "02"], ["02", "02", "02"])
    assert queries(vnpay, order_id) == 1
    assert set(results[3:5]) <= {"pending", "kept"}
    assert captures(order_id) == [("vnpay", "sale", price)]
    assert states(order_id) == ("kept", "captured", None)


def test_money_taken_but_not_final_waits_for_vnpay(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status="07")
    assert call(client, vnpay.ipn(order_id, "07")) == "00"
    waiting = ("pending", "pending", "payment_suspected")
    assert states(order_id) == waiting
    shift(order_id, deadline=timedelta(hours=2), sent=timedelta(hours=3))
    # "Not complete" is no answer: the bank already took the money.
    vnpay.payments[order_id.hex]["TransactionStatus"] = "01"
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    assert states(order_id) == waiting and held(order_id) == {"active"}
    vnpay.payments[order_id.hex]["TransactionStatus"] = "00"
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("kept", "captured", None)


def test_only_a_newer_answer_about_the_same_transaction_ends_a_suspicion(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    waiting = ("pending", "pending", "payment_suspected")
    vnpay.pay(order_id, status="02")
    earlier = vnpay.ipn(order_id, "24")

    def suspicion_arrives(body: dict[str, str]) -> None:
        vnpay.after = lambda body: None
        vnpay.pay(order_id, status="07")
        assert call(client, vnpay.ipn(order_id, "07")) == "00"

    # The worker asked before the suspicion existed, so its "failed" is older.
    vnpay.after = suspicion_arrives
    shift(order_id, sent=timedelta(minutes=5))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1 and states(order_id) == waiting
    # So may be a failed IPN, for this transaction or another one.
    same = vnpay.ipn(order_id, "24", vnp_TransactionStatus="02")
    for older in (earlier, same):
        assert call(client, older) == "00"
        assert states(order_id) == waiting
    # A wrong or unsigned answer does not end it either.
    vnpay.key = "someone-else"
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id)[2] == "invalid_provider_record, payment_suspected"
    vnpay.key = secret
    shift(order_id, deadline=timedelta(hours=1), checked=timedelta(hours=2))
    vnpay.payments[order_id.hex]["TransactionNo"] = "77"
    vnpay.payments[order_id.hex]["TransactionStatus"] = "02"
    tick(vnpay)
    assert held(order_id) == {"active"}, "The answer was about another transaction"
    [(number, _, _)] = debits(order_id)
    vnpay.payments[order_id.hex]["TransactionNo"] = number
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert held(order_id) == {"released"}
    # The wrong answer in between stays visible until a person looked at it.
    assert states(order_id) == ("closed", "closed", "invalid_provider_record")


@pytest.mark.parametrize("number", ["", "0", "٢"])
def test_paid_without_a_usable_number_is_kept_for_staff(
    checkout_data: Data, vnpay: FakeVnpay, number: str
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    query = vnpay.ipn(order_id, vnp_TransactionNo=number)
    assert call(checkout_data[0], query) == "99"
    vnpay.payments[order_id.hex]["TransactionNo"] = number
    shift(order_id, sent=timedelta(minutes=5), checked=timedelta(minutes=2))
    tick(vnpay)
    assert states(order_id) == ("pending", "pending", "payment_suspected")
    assert debits(order_id) == [(number, "payment_suspected", price * 100)]
    assert captures(order_id) == []


@pytest.mark.parametrize("number", ["", "0"])
@pytest.mark.parametrize("status", ["00", "07"])
def test_failed_attempt_without_a_number_never_clears_a_debit(
    checkout_data: Data, vnpay: FakeVnpay, number: str, status: str
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status=status)
    taken = vnpay.ipn(order_id, status, vnp_TransactionNo=number)
    call(checkout_data[0], taken)
    vnpay.pay(order_id, status="02")
    vnpay.payments[order_id.hex]["TransactionNo"] = number
    shift(order_id, deadline=timedelta(hours=1), checked=timedelta(hours=2))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    assert states(order_id) == ("pending", "pending", "payment_suspected")
    assert held(order_id) == {"active"}


@pytest.mark.parametrize("number", ["", "0"])
def test_debits_without_a_number_do_not_replace_each_other(
    checkout_data: Data, vnpay: FakeVnpay, number: str
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)

    def takes(amount: int, status: str = "00", bank: str = "VNP1") -> None:
        vnpay.pay(order_id, amount=amount, status=status)
        same = {"vnp_TransactionNo": number, "vnp_BankTranNo": bank}
        call(client, vnpay.ipn(order_id, status, **same))

    takes(10_000)
    takes(20_000)
    wrong = [(number, "settlement_mismatch", amount) for amount in (1000000, 2000000)]
    assert debits(order_id) == wrong
    takes(price, "07")
    close_debits(order_id)
    # Closed as a suspicion, and then really paid: a person has to see it again.
    takes(price)
    assert debits(order_id) == [(number, "payment_suspected", price * 100)]
    takes(price, "07")
    close_debits(order_id)
    takes(price)
    takes(10_000)
    assert debits(order_id) == [], "A repeated call opened a closed row"
    # The same amount again, but the bank's own reference says that it is other money.
    takes(price, bank="VNP2")
    takes(10_000, bank="VNP2")
    again = [
        (number, "payment_suspected", price * 100),
        (number, "settlement_mismatch", 1_000_000),
    ]
    assert debits(order_id) == again
    takes(price, bank="VNP2")
    assert debits(order_id) == again


def test_debit_without_a_number_or_bank_reference_is_shown_once_while_open(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    vnpay.payments[order_id.hex]["TransactionNo"] = "0"
    call(checkout_data[0], vnpay.ipn(order_id))
    # querydr returns no bank reference, so this cannot be told apart from the IPN.
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    row = ("0", "payment_suspected", price * 100)
    assert debits(order_id) == [row]
    close_debits(order_id)
    for _ in range(2):
        shift(order_id, checked=timedelta(hours=2))
        tick(vnpay)
        # Rather one look too many than money that nobody sees.
        assert debits(order_id) == [row]


def test_closed_order_is_watched_for_a_day_after_closing(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.answer["SecureHash"] = ""
    long_ago = {"deadline": timedelta(hours=25), "sent": timedelta(hours=25)}
    shift(order_id, checked=timedelta(hours=2), **long_ago)
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)
    # Only querydr knows about the late payment; its IPN never came.
    vnpay.answer = {}
    vnpay.pay(order_id)
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert captures(order_id) == [("vnpay", "reversal", price)]
    assert refund_state(only_refund(order_id)) == ("due", None)


@pytest.mark.parametrize("status", ["00", "07"])
@pytest.mark.parametrize("amount", [price, 10_000])
def test_other_payment_in_an_answer_that_an_ipn_overtook_is_kept(
    checkout_data: Data, vnpay: FakeVnpay, status: str, amount: int
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    paid = vnpay.ipn(order_id)
    other = vnpay.pay(order_id, status=status, amount=amount)

    def overtake(body: dict[str, str]) -> None:
        assert call(checkout_data[0], paid) == "00"

    vnpay.after = overtake
    shift(order_id, sent=timedelta(minutes=5))
    tick(vnpay)
    reason = "second_payment" if amount == price else "settlement_mismatch"
    assert debits(order_id) == [(other, reason, amount * 100)]
    assert states(order_id) == ("kept", "captured", reason)


@pytest.mark.parametrize(("status", "amount"), [("00", 10_000), ("07", price)])
def test_order_is_closed_after_a_person_dealt_with_its_debit(
    checkout_data: Data, vnpay: FakeVnpay, status: str, amount: int
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status=status, amount=amount)
    call(checkout_data[0], vnpay.ipn(order_id, status))
    shift(order_id, deadline=timedelta(hours=1), checked=timedelta(hours=2))
    tick(vnpay)
    assert held(order_id) == {"active"}, "Nobody has looked at the money yet"
    close_debits(order_id)
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)
    order_with_vnpay(checkout_data)


# querydr


@pytest.mark.parametrize("signature", ["missing", "wrong"])
@pytest.mark.parametrize("bare", [False, True])
def test_unproven_not_found_frees_the_cart_later_and_late_money_goes_back(
    checkout_data: Data, vnpay: FakeVnpay, signature: str, bare: bool
) -> None:
    client = checkout_data[0]
    order_id = opened_order(checkout_data)
    if signature == "missing":
        vnpay.answer["SecureHash"] = ""
    else:
        vnpay.key = "someone-else"
    if bare:
        vnpay.answer |= {"TmnCode": "", "TxnRef": "", "Command": ""}
    shift(order_id, deadline=timedelta(minutes=50), checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("checking", "pending", None), "Money may still arrive"
    shift(order_id, deadline=timedelta(minutes=61), checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)
    # The cart is free, and money that arrives after all is returned in full.
    second = order_with_vnpay(checkout_data)
    vnpay.answer, vnpay.key = {}, secret
    vnpay.pay(order_id)
    assert call(client, vnpay.ipn(order_id)) == "00"
    assert captures(order_id) == [("vnpay", "reversal", price)]
    assert refund_state(only_refund(order_id)) == ("due", None)
    assert states(second)[0] == "pending"


@pytest.mark.parametrize("signature", ["", "0" * 128])
def test_unproven_not_found_never_marks_an_order_paid(
    checkout_data: Data, vnpay: FakeVnpay, signature: str
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    vnpay.query_code = "91"
    # The rest of the answer describes the full payment, but nothing proves it.
    vnpay.answer["SecureHash"] = signature
    for past in (timedelta(minutes=-5), timedelta(minutes=16), timedelta(minutes=61)):
        shift(order_id, deadline=past, checked=timedelta(hours=2))
        tick(vnpay)
        assert captures(order_id) == []
    assert queries(vnpay, order_id) == 3
    assert states(order_id) == ("closed", "closed", None)


@pytest.mark.parametrize("signature", ["", "0" * 128])
def test_unproven_not_found_never_marks_a_refund_done(
    checkout_data: Data, vnpay: FakeVnpay, signature: str
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    run_refunds(vnpay)
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "00"
    vnpay.query_code = "91"
    vnpay.answer["SecureHash"] = signature
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    vnpay.query_code, vnpay.answer = "", {}
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)


def test_unproven_not_found_never_ends_a_suspicion(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status="07")
    assert call(checkout_data[0], vnpay.ipn(order_id, "07")) == "00"
    vnpay.payments.clear()
    vnpay.answer["SecureHash"] = ""
    shift(order_id, deadline=timedelta(hours=5), checked=timedelta(hours=2))
    tick(vnpay)
    assert held(order_id) == {"active"}
    assert states(order_id) == ("pending", "pending", "payment_suspected")


@pytest.mark.parametrize("wrong", ["TmnCode", "TxnRef", "Command"])
def test_not_found_about_something_else_decides_nothing(
    checkout_data: Data, vnpay: FakeVnpay, wrong: str
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.answer = {wrong: "SOMEELSE", "SecureHash": ""}
    shift(order_id, deadline=timedelta(hours=2), checked=timedelta(hours=2))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    assert states(order_id) == ("checking", "pending", None)
    vnpay.key, vnpay.answer = secret, {}
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)


def test_querydr_finds_a_payment_whose_ipn_never_came(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    tick(vnpay)
    assert queries(vnpay, order_id) == 0, "Asked before the customer could pay"
    shift(order_id, sent=timedelta(seconds=61))
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    assert states(order_id) == ("kept", "captured", None)
    tick(vnpay)
    assert queries(vnpay, order_id) == 1
    assert call(checkout_data[0], vnpay.ipn(order_id)) == "02"


def test_querydr_is_asked_once_a_minute_then_once_an_hour(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)

    def asked(sent: timedelta, checked: timedelta) -> bool:
        before = queries(vnpay, order_id)
        shift(order_id, sent=sent, checked=checked)
        tick(vnpay)
        tick(vnpay)
        return queries(vnpay, order_id) == before + 1

    minute, hour = timedelta(minutes=1), timedelta(hours=1)
    assert asked(5 * minute, 1.1 * minute)
    assert not asked(5 * minute, 0.9 * minute)
    assert not asked(2 * hour, 50 * minute)
    assert asked(2 * hour, 1.1 * hour)
    assert states(order_id) == ("pending", "pending", None)


@pytest.mark.parametrize("known", [True, False])
def test_unpaid_order_closes_after_the_link_ended_and_is_watched_for_a_day(
    checkout_data: Data, vnpay: FakeVnpay, known: bool
) -> None:
    order_id = opened_order(checkout_data)
    if known:
        vnpay.pay(order_id, status="01")
    long = timedelta(hours=2)
    shift(order_id, deadline=timedelta(minutes=10), checked=long)
    tick(vnpay)
    assert states(order_id) == ("checking", "pending", None)
    shift(order_id, deadline=timedelta(minutes=16), checked=long)
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)
    # The customer can order again at once, and a late payment still comes back.
    order_with_vnpay(checkout_data)
    vnpay.pay(order_id)
    shift(order_id, sent=timedelta(hours=5), checked=long)
    tick(vnpay)
    assert captures(order_id) == [("vnpay", "reversal", price)]
    asked = queries(vnpay, order_id)
    shift(order_id, checked=long)
    tick(vnpay)
    assert queries(vnpay, order_id) == asked


def test_closed_unpaid_order_is_forgotten_after_a_day(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status="02")
    assert call(checkout_data[0], vnpay.ipn(order_id, "24")) == "00"
    shift(order_id, closed=timedelta(hours=25), checked=timedelta(hours=2))
    tick(vnpay)
    assert queries(vnpay, order_id) == 0


def test_order_whose_link_was_never_opened_closes_without_a_question(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = order_with_vnpay(checkout_data)
    make_overdue(order_id)
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", None)
    assert vnpay.seen == []


@pytest.mark.parametrize("problem", ["timeout", "refused", "94", "99"])
def test_silent_querydr_decides_nothing(
    checkout_data: Data, vnpay: FakeVnpay, problem: str
) -> None:
    def fail(body: dict[str, str]) -> None:
        if problem == "timeout":
            raise httpx.ReadTimeout("slow")
        if problem == "refused":
            raise httpx.ConnectError("down")

    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    vnpay.fail = fail
    vnpay.query_code = problem if problem.isdigit() else ""
    shift(order_id, deadline=timedelta(hours=1), checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("checking", "pending", None)
    shift(order_id, sent=timedelta(hours=24), checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("checking", "pending", "payment_unresolved")
    vnpay.fail, vnpay.query_code = lambda body: None, ""
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("kept", "captured", None)


@pytest.mark.parametrize("problem", ["signature", "amount"])
def test_wrong_querydr_answer_goes_to_staff(
    checkout_data: Data, vnpay: FakeVnpay, problem: str
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, amount=10_000 if problem == "amount" else None)
    vnpay.key = "someone-else" if problem == "signature" else secret
    shift(order_id, sent=timedelta(minutes=5))
    tick(vnpay)
    reason = "settlement_mismatch" if problem == "amount" else "invalid_provider_record"
    assert states(order_id) == ("pending", "pending", reason)
    assert captures(order_id) == []


def test_late_payment_of_another_amount_is_shown_on_the_closed_order(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id, status="02")
    assert call(checkout_data[0], vnpay.ipn(order_id, "24")) == "00"
    vnpay.pay(order_id, amount=10_000)
    shift(order_id, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("closed", "closed", "settlement_mismatch")
    assert captures(order_id) == []


# Refunds


def only_refund(order_id: UUID) -> UUID:
    with Session(database_engine()) as db:
        return db.scalars(select(Refund.id).where(Refund.order_id == order_id)).one()


def paid_with_refunds(
    data: Data, fake: FakeVnpay, *amounts: int
) -> tuple[UUID, list[UUID]]:
    order_id = opened_order(data)
    number = fake.pay(order_id)
    assert call(data[0], fake.ipn(order_id)) == "00"
    ids = sorted(uuid4() for _ in amounts)
    with Session(database_engine()) as db, db.begin():
        db.add_all(
            Refund(
                id=refund_id,
                order_id=order_id,
                settlement_key=f"vnpay:{number}",
                operation=uuid4().hex,
                amount_minor=amount,
            )
            for refund_id, amount in zip(ids, amounts, strict=True)
        )
    return order_id, ids


def refunds_sent(fake: FakeVnpay) -> list[dict[str, str]]:
    return [body for body in fake.seen if body["vnp_Command"] == "refund"]


def run_refunds(fake: FakeVnpay) -> None:
    """Every refund is due now, whatever wait the worker chose."""
    engine = database_engine()
    with Session(engine) as db, db.begin():
        ours = select(CaptureDecision.settlement_key).where(
            CaptureDecision.order_id.in_([UUID(hex=ref) for ref in fake.payments])
        )
        db.execute(
            update(Refund)
            .where(Refund.settlement_key.in_(ours))
            .values(next_attempt_at=database_time(db))
        )
    refund_tick(engine, VnpayRefunds(engine, fake.client), source="vnpay")


def age_attempts(refund_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(RefundAttempt)
            .where(RefundAttempt.refund_id == refund_id)
            .values(first_sent_at=database_time(db) - timedelta(hours=24))
        )


def test_full_refund_waits_until_vnpay_reports_it_done(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    [sent] = refunds_sent(vnpay)
    assert (sent["vnp_TransactionType"], sent["vnp_Amount"]) == ("02", str(price * 100))
    # The ordinary worker waits ten minutes between questions about a refund.
    asked = len(vnpay.seen)
    tick(vnpay)
    assert len(vnpay.seen) == asked
    [number] = vnpay.refunds
    vnpay.refunds[number]["TransactionStatus"] = "06"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    vnpay.refunds[number]["TransactionStatus"] = "00"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)
    run_refunds(vnpay)
    assert len(refunds_sent(vnpay)) == 1


def test_partial_refunds_go_one_after_the_other(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, ids = paid_with_refunds(checkout_data, vnpay, 1_000_000, 500_125)
    run_refunds(vnpay)
    run_refunds(vnpay)
    assert len(refunds_sent(vnpay)) == 1, "Sent a second refund before the first ended"
    vnpay.refund_state = "00"
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "00"
    run_refunds(vnpay)
    run_refunds(vnpay)
    assert {refund_state(row) for row in ids} == {("succeeded", None)}
    sent = refunds_sent(vnpay)
    assert {body["vnp_TransactionType"] for body in sent} == {"03"}
    assert {body["vnp_Amount"] for body in sent} == {"100000000", "50012500"}
    assert len({body["vnp_RequestId"] for body in sent}) == 2


@pytest.mark.parametrize(
    "problem",
    [
        "lost answer",
        "94",
        "99",
        "wrong signature",
        # A refusal proves nothing unless VNPay signed it.
        "wrong signature 02",
        "wrong signature 03",
        "wrong signature 91",
        "wrong signature 95",
        "wrong signature 97",
        # Signed, but about another order, command or merchant.
        "other TxnRef 95",
        "other Command 95",
        "other TmnCode 95",
    ],
)
def test_refund_with_an_unknown_outcome_is_never_sent_again(
    checkout_data: Data, vnpay: FakeVnpay, problem: str
) -> None:
    def lose(body: dict[str, str]) -> None:
        if problem == "lost answer":
            raise httpx.ReadTimeout("slow")

    _, ids = paid_with_refunds(checkout_data, vnpay, 1_000_000, 500_000)
    vnpay.after = lose
    vnpay.refund_code = problem[-2:] if problem[-2:].isdigit() else "00"
    vnpay.key = "someone-else" if problem.startswith("wrong signature") else secret
    vnpay.answer = {
        "other TxnRef 95": {"TxnRef": uuid4().hex},
        "other Command 95": {"Command": "querydr"},
        "other TmnCode 95": {"TmnCode": "OTHER123"},
    }.get(problem, {})
    run_refunds(vnpay)
    vnpay.after, vnpay.refund_code, vnpay.key = lambda body: None, "00", secret
    vnpay.answer = {}
    for _ in range(3):
        run_refunds(vnpay)
    assert len(refunds_sent(vnpay)) == 1
    assert sorted(refund_state(row) for row in ids) == [
        ("blocked", "other_refund_in_review"),
        ("needs_review", "refund_outcome_unknown"),
    ]


@pytest.mark.parametrize(
    "problem",
    [
        "timeout",
        "99",
        "unsigned 91",
        # "00", but not signed by VNPay or not about this refund.
        "unsigned 00",
        "other TxnRef",
        "other TmnCode",
        "other Command",
    ],
)
def test_refund_whose_lookup_keeps_failing_goes_to_staff_after_a_day(
    checkout_data: Data, vnpay: FakeVnpay, problem: str
) -> None:
    def slow(body: dict[str, str]) -> None:
        if problem == "timeout":
            raise httpx.ReadTimeout("slow")

    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    run_refunds(vnpay)
    vnpay.after = slow
    vnpay.query_code = {"99": "99", "unsigned 91": "91"}.get(problem, "")
    vnpay.key = "someone-else" if problem.startswith("unsigned") else secret
    vnpay.answer = {
        "other TxnRef": {"TxnRef": uuid4().hex},
        "other TmnCode": {"TmnCode": "OTHER123"},
        "other Command": {"Command": "refund"},
    }.get(problem, {})
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    age_attempts(refund_id)
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    assert len(refunds_sent(vnpay)) == 1


@pytest.mark.parametrize(
    "wrong",
    [
        {"Command": "querydr"},
        {"TransactionType": "01"},
        {"TransactionNo": "0"},
        {"TransactionNo": "024999111"},
        {"TransactionNo": ""},
        {"TransactionNo": "the payment"},
    ],
)
def test_signed_answer_about_something_else_is_no_refund(
    checkout_data: Data, vnpay: FakeVnpay, wrong: dict[str, str]
) -> None:
    order_id, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.refund_state = "00"
    vnpay.answer = wrong
    if wrong.get("TransactionNo") == "the payment":
        paid = vnpay.payments[order_id.hex]["TransactionNo"]
        vnpay.answer = {"TransactionNo": paid}
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("blocked", "invalid_provider_record")
    vnpay.answer = {}
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    assert len(refunds_sent(vnpay)) == 1


@pytest.mark.parametrize("status", ["02", "09"])
def test_refund_that_the_bank_refuses_at_once_is_shown_at_once(
    checkout_data: Data, vnpay: FakeVnpay, status: str
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.refund_state = status
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_rejected")


@pytest.mark.parametrize(
    "problem", ["unknown", "waiting", "refused later", "refused at once"]
)
def test_another_refund_does_not_hide_one_that_needs_staff(
    checkout_data: Data, vnpay: FakeVnpay, problem: str
) -> None:
    _, [first, second] = paid_with_refunds(checkout_data, vnpay, 1_000_000, 500_000)

    def accept_the_next(body: dict[str, str]) -> None:
        if body["vnp_Command"] == "refund":
            vnpay.refund_state = "05"

    vnpay.refund_state = "02" if problem == "refused at once" else "05"
    vnpay.after = accept_the_next
    run_refunds(vnpay)
    if problem == "refused later":
        [sent] = vnpay.refunds.values()
        sent["TransactionStatus"] = "09"
    stuck = problem in ("unknown", "waiting")
    if stuck:
        vnpay.answers_about_refunds = problem == "waiting"
        age_attempts(first)
    for _ in range(3):
        run_refunds(vnpay)
        reason = "refund_outcome_unknown" if stuck else "refund_rejected"
        assert refund_state(first) == ("needs_review", reason)
        expected = (
            ("blocked", "other_refund_in_review") if stuck else ("checking", None)
        )
        assert refund_state(second) == expected
    assert len(refunds_sent(vnpay)) == (1 if stuck else 2)


def test_refusal_stays_with_staff_when_another_refund_cannot_be_read(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [first, second] = paid_with_refunds(checkout_data, vnpay, 1_000_000, 500_000)

    def accept_the_next(body: dict[str, str]) -> None:
        if body["vnp_Command"] == "refund":
            vnpay.refund_code = "00"

    vnpay.refund_code, vnpay.after = "95", accept_the_next
    run_refunds(vnpay)
    run_refunds(vnpay)
    assert refund_state(first) == ("needs_review", "refund_rejected")
    assert refund_state(second) == ("checking", None)
    # querydr about the other refund comes back as "00" without a valid signature.
    vnpay.key = "someone-else"
    run_refunds(vnpay)
    assert refund_state(first) == ("needs_review", "refund_rejected")
    vnpay.key = secret
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "00"
    for _ in range(3):
        run_refunds(vnpay)
    assert refund_state(second) == ("succeeded", None)
    assert refund_state(first) == ("needs_review", "refund_rejected")
    assert len(refunds_sent(vnpay)) == 2, "Sent the refused refund again by itself"
    # Tori's reference of the refusal is never asked about as a VNPay transaction.
    numbers = [body.get("vnp_TransactionNo", "") for body in vnpay.seen]
    assert all(number == "" or number.isdigit() for number in numbers)


def test_refusal_stays_in_the_review_table_when_the_order_is_held(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.refund_code = "95"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_rejected")
    # A wrong record: the refunds now exceed what was captured.
    with Session(database_engine()) as db, db.begin():
        db.add(
            Refund(
                id=uuid4(),
                order_id=order_id,
                settlement_key=db.get_one(Refund, refund_id).settlement_key,
                operation=uuid4().hex,
                amount_minor=1,
            )
        )
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_rejected")
    shown = {row["id"]: row for row in staff_view(order_id)["vnpay_refunds"]}
    assert shown[str(refund_id)]["status"] == "needs_review"
    assert len(refunds_sent(vnpay)) == 1


def test_later_refund_finds_a_refusal_and_shows_it_at_once(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [first, second] = paid_with_refunds(checkout_data, vnpay, 1_000_000, 500_000)
    run_refunds(vnpay)
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "09"
    refunds = VnpayRefunds(database_engine(), vnpay.client)
    submit_refund(database_engine(), refunds, second, "vnpay")
    assert refund_state(first) == ("needs_review", "refund_rejected")


def test_decision_about_a_debit_never_covers_newer_money(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)

    def takes(amount: int, bank: str, status: str = "00") -> None:
        vnpay.pay(order_id, amount=amount, status=status)
        same = {"vnp_TransactionNo": "0", "vnp_BankTranNo": bank}
        call(checkout_data[0], vnpay.ipn(order_id, status, **same))

    takes(price, "VNP1", "07")
    [shown] = staff_view(order_id)["payment_debits"]
    takes(10_000, "VNP1")
    takes(price, "VNP2")
    takes(price, "VNP1")
    assert decide_debit(order_id, shown) == "review_changed", "It is final by now"
    assert len(debits(order_id)) == 3
    [shown] = [
        row
        for row in staff_view(order_id)["payment_debits"]
        if (row["provider_amount"], row["bank_reference"]) == ("1000000", "VNP1")
    ]
    assert decide(order_id, store=1, action="debit", **shown) == "staff_access_required"
    assert decide_debit(order_id, shown | {"note": "  "}) == "invalid"
    assert decide_debit(order_id, shown) == "ok"
    assert decide_debit(order_id, shown) == "review_changed"
    assert [row[2] for row in debits(order_id)] == [price * 100] * 2
    assert notes(order_id) == [("payment.debit", "0/1000000/VNP1: Seen in the portal")]


@pytest.mark.parametrize(
    ("decision", "settled"),
    [
        ({"action": "refund_done", "transaction": "24999111"}, ("succeeded", None)),
        ({"action": "refund_retry"}, ("checking", None)),
    ],
)
def test_decision_about_a_refund_waits_for_the_worker(
    checkout_data: Data,
    vnpay: FakeVnpay,
    decision: dict[str, str],
    settled: tuple[str, None],
) -> None:
    order_id, [first, second] = paid_with_refunds(
        checkout_data, vnpay, 1_000_000, 500_000
    )
    seen = {
        "refund_id": str(first),
        "status": "needs_review",
        "generation": 1,
        "attempt_status": "failed",
    }
    during: list[str] = []

    def person_decides(body: dict[str, str]) -> None:
        if body["vnp_Command"] == "refund":
            if vnpay.refund_state == "05":
                during.append(decide(order_id, **decision, **seen))
            vnpay.refund_state = "05"

    vnpay.refund_state, vnpay.after = "02", person_decides
    run_refunds(vnpay)
    assert during == ["refund_busy"]
    assert refund_state(first) == ("needs_review", "refund_rejected")
    assert refund_state(second) == ("checking", None), "VNPay's answer was kept"
    vnpay.after = lambda body: None

    old = seen | {"generation": 0}
    assert decide(order_id, **decision, **old) == "review_changed"
    assert decide(uuid4(), **decision, **seen) == "review_changed"
    assert decide(order_id, **decision, **seen) == "ok"
    assert decide(order_id, **decision, **seen) == "review_changed"
    # The next refund is only sent when no other one is still running.
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "00"
    run_refunds(vnpay)
    run_refunds(vnpay)
    assert refund_state(first) == settled
    assert refund_state(second) == ("succeeded", None)
    sent = 3 if decision["action"] == "refund_retry" else 2
    assert len(refunds_sent(vnpay)) == sent
    [(action, note)] = notes(order_id)
    assert action == f"payment.{decision['action']}"
    assert note is not None and note.startswith(str(first))


def test_refund_made_in_the_portal_is_recorded_and_not_sent_again(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id, [by_hand, left] = paid_with_refunds(
        checkout_data, vnpay, 6_000_000, 500_125
    )
    assert {row["id"] for row in staff_view(order_id)["vnpay_refunds"]} == {
        str(by_hand),
        str(left),
    }
    done = {"action": "refund_done", "transaction": "24999999"}
    waiting: dict[str, object] = {
        "status": "due",
        "generation": 0,
        "attempt_status": None,
    }
    retry = waiting | {"action": "refund_retry", "refund_id": str(by_hand)}
    assert decide(order_id, **retry) == "review_changed"
    assert decide(order_id, **done, refund_id=str(by_hand), **waiting) == "ok"
    again = decide(order_id, **done, refund_id=str(left), **waiting)
    assert again == "transaction_used"
    vnpay.refund_state = "00"
    run_refunds(vnpay)
    assert refund_state(by_hand) == refund_state(left) == ("succeeded", None)
    assert [row["vnp_Amount"] for row in refunds_sent(vnpay)] == ["50012500"]


def test_refund_number_the_worker_recorded_cannot_close_another_refund(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id, [sent] = paid_with_refunds(checkout_data, vnpay, 500_000)
    vnpay.refund_state = "00"
    run_refunds(vnpay)
    assert refund_state(sent) == ("succeeded", None)
    [number] = vnpay.refunds
    later = uuid4()
    with Session(database_engine()) as db, db.begin():
        db.add(
            Refund(
                id=later,
                order_id=order_id,
                settlement_key=f"vnpay:{vnpay.payments[order_id.hex]['TransactionNo']}",
                operation=uuid4().hex,
                amount_minor=100_000,
            )
        )
    waiting: dict[str, object] = {
        "status": "due",
        "generation": 0,
        "attempt_status": None,
    }
    done = {"action": "refund_done", "refund_id": str(later), **waiting}
    assert decide(order_id, **done, transaction=number) == "transaction_used"
    assert decide(order_id, **done, transaction=f"0{number}") == "invalid"
    assert refund_state(later) == ("due", None)
    assert decide(order_id, **done, transaction="24999998") == "ok"


def test_refund_cannot_be_closed_with_the_payment_number(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id, [refund_id] = paid_with_refunds(checkout_data, vnpay, 500_000)
    paid = vnpay.payments[order_id.hex]["TransactionNo"]
    waiting = {"status": "due", "generation": 0, "attempt_status": None}
    done = {"action": "refund_done", "refund_id": str(refund_id), **waiting}
    assert decide(order_id, **done, transaction=paid) == "transaction_used"
    assert refund_state(refund_id) == ("due", None)


def test_refund_number_staff_recorded_by_mistake_holds_the_send(
    checkout_data: Data, vnpay: FakeVnpay, caplog: pytest.LogCaptureFixture
) -> None:
    order_id, [by_hand, sent] = paid_with_refunds(
        checkout_data, vnpay, 1_000_000, 500_000
    )
    waiting = {"status": "due", "generation": 0, "attempt_status": None}
    done = {"action": "refund_done", "refund_id": str(by_hand), **waiting}
    assert decide(order_id, **done, transaction="24999333") == "ok"
    # VNPay refunds the other one under the number staff typed.
    vnpay.refund_state, vnpay.answer = "00", {"TransactionNo": "24999333"}
    run_refunds(vnpay)
    assert refund_state(sent) == ("needs_review", "refund_number_taken")
    assert any("24999333" in record.getMessage() for record in caplog.records)
    vnpay.answer = {}
    run_refunds(vnpay)
    assert refund_state(sent) == ("needs_review", "refund_number_taken")
    [shown] = staff_view(order_id)["vnpay_refunds"]
    seen = {name: shown[name] for name in ("status", "generation", "attempt_status")}
    retry = {"action": "refund_retry", "refund_id": str(sent), **seen}
    assert decide(order_id, **retry) == "resend_not_allowed"
    assert len(refunds_sent(vnpay)) == 1


def test_unpaid_order_without_an_answer_is_closed_by_a_person(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    def silent(body: dict[str, str]) -> None:
        raise httpx.ConnectError("down")

    order_id = opened_order(checkout_data)
    vnpay.fail = silent
    close = {"action": "close", "reason": "payment_unresolved"}
    assert decide(order_id, **close) == "review_changed", "The customer can still pay"
    day = timedelta(hours=24)
    shift(order_id, deadline=day, sent=day, checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("checking", "pending", "payment_unresolved")
    vnpay.pay(order_id, amount=10_000)
    call(checkout_data[0], vnpay.ipn(order_id))
    assert decide(order_id, **close) == "order_not_closable", "Money is waiting"
    close_debits(order_id)
    assert decide(order_id, **close) == "ok"
    assert states(order_id) == ("closed", "closed", None)
    vnpay.pay(order_id)
    assert call(checkout_data[0], vnpay.ipn(order_id)) == "00"
    assert captures(order_id) == [("vnpay", "reversal", price)]


def test_compared_record_is_cleared_and_the_order_goes_on(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id = opened_order(checkout_data)
    vnpay.pay(order_id)
    vnpay.key = "someone-else"
    shift(order_id, sent=timedelta(minutes=5), checked=timedelta(hours=2))
    tick(vnpay)
    assert states(order_id) == ("pending", "pending", "invalid_provider_record")
    seen = {"reason": "invalid_provider_record"}
    assert decide(order_id, action="close", **seen) == "order_not_closable"
    assert decide(order_id, action="checked", **seen) == "ok"
    assert states(order_id) == ("pending", "pending", None)
    vnpay.key = secret
    assert call(checkout_data[0], vnpay.ipn(order_id)) == "00"
    assert states(order_id) == ("kept", "captured", None)


def test_refund_that_never_left_is_sent_later(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    def refuse(body: dict[str, str]) -> None:
        raise httpx.ConnectError("down")

    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.fail, vnpay.refund_state = refuse, "00"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("due", None)
    vnpay.fail = lambda body: None
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(vnpay.refunds) == 1


@pytest.mark.parametrize("refusal", ["02", "03", "91", "95", "97"])
def test_refused_refund_waits_for_a_person_who_can_allow_one_more(
    checkout_data: Data, vnpay: FakeVnpay, refusal: str
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.refund_code = refusal
    for _ in range(3):
        run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_rejected")
    assert len(refunds_sent(vnpay)) == 1

    def allow_again() -> None:
        """The README's SQL for a refund that VNPay did not carry out."""
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(RefundAttempt)
                .where(RefundAttempt.refund_id == refund_id)
                .values(status="failed", provider_refund_id=None)
            )
            db.execute(
                update(Refund)
                .where(Refund.id == refund_id)
                .values(status="due", review_reason=None)
            )

    allow_again()
    vnpay.refund_code = "00"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("checking", None)
    # The bank refuses it later.
    [number] = vnpay.refunds
    vnpay.refunds[number]["TransactionStatus"] = "09"
    for _ in range(3):
        run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_rejected")
    assert len(refunds_sent(vnpay)) == 2
    allow_again()
    vnpay.refund_state = "00"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)


def test_refund_that_querydr_cannot_see_goes_to_staff_after_a_day(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.answers_about_refunds = False
    for _ in range(2):
        run_refunds(vnpay)
    # The answer was about the payment, whose status 00 is not the refund's.
    assert refund_state(refund_id) == ("checking", None)
    age_attempts(refund_id)
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    vnpay.answers_about_refunds = True
    for refund in vnpay.refunds.values():
        refund["TransactionStatus"] = "00"
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(refunds_sent(vnpay)) == 1


def test_decision_about_a_refund_is_refused_once_vnpay_said_more(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_id, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.answers_about_refunds = False
    run_refunds(vnpay)
    age_attempts(refund_id)
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    [shown] = staff_view(order_id)["vnpay_refunds"]
    # The page sends back everything it showed about the refund.
    shown_only = ("id", "amount_minor", "review_reason")
    seen = {name: shown[name] for name in shown if name not in shown_only}
    seen["refund_id"] = shown["id"]
    # Meanwhile VNPay says, signed, that it is processing the refund (05).
    vnpay.answers_about_refunds = True
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    assert decide(order_id, action="refund_retry", **seen) == "review_changed"
    [shown] = staff_view(order_id)["vnpay_refunds"]
    assert shown["attempt_status"] == "pending"
    for _ in range(2):
        run_refunds(vnpay)
    assert len(refunds_sent(vnpay)) == 1


def test_refund_that_staff_found_in_the_portal_is_settled(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    vnpay.refund_code = "99"
    for _ in range(2):
        run_refunds(vnpay)
    assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    number = uuid4().int % 10**15 + 1  # A number belongs to one refund only.
    with Session(database_engine()) as db, db.begin():
        # The README's SQL for a refund that VNPay did carry out.
        db.execute(
            update(RefundAttempt)
            .where(RefundAttempt.refund_id == refund_id)
            .values(
                status="succeeded", provider_refund_id=f"vnpay:{number}:{refund_id}"
            )
        )
        db.execute(
            update(Refund)
            .where(Refund.id == refund_id)
            .values(status="succeeded", review_reason=None)
        )
    run_refunds(vnpay)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(refunds_sent(vnpay)) == 1


def test_stripe_worker_leaves_vnpay_refunds_alone(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    _, [refund_id] = paid_with_refunds(checkout_data, vnpay, price)
    provider = test_payment_recovery.RefundProvider()
    refund_tick(database_engine(), provider)
    assert provider.sent == [] and refund_state(refund_id) == ("due", None)


# Points and permissions


def test_points_and_a_return_on_a_vnpay_order(shop: Shop, vnpay: FakeVnpay) -> None:
    buyer, admin, sku, stores = shop
    set_price(sku, 1_000_000)
    grant(sku, 10_000)
    data = (buyer, sku, stores)
    # Cancelled first: the points come back and pay for the second attempt.
    first = opened_order(data, 2, reward_points=10_000)
    assert points(buyer) == 0
    vnpay.pay(first, status="02")
    assert call(buyer, vnpay.ipn(first, "24")) == "00"
    assert points(buyer) == 10_000
    order_id = opened_order(data, 2, reward_points=10_000)
    assert order_and_payment(order_id)[1].expected_minor == 1_900_000
    vnpay.pay(order_id)
    assert call(buyer, vnpay.ipn(order_id)) == "00"
    collect(admin, order_id)
    assert ("earn", 1_900) in ledger(order_id)
    # The existing return flow, with its permissions and history, creates the refund.
    assert return_unit(buyer, admin, order_id, 0) == 950_000
    vnpay.refund_state = "00"
    run_refunds(vnpay)
    assert refund_state(only_refund(order_id)) == ("succeeded", None)
    [sent] = refunds_sent(vnpay)
    assert (sent["vnp_TransactionType"], sent["vnp_Amount"]) == ("03", "95000000")
    desk = admin.get(f"/api/admin/orders/{order_id}").json()
    assert desk["payment_method"] == "vnpay" and desk["cash_refunds"] == []


# Migration


def test_downgrade_refuses_to_lose_a_vnpay_order(
    checkout_data: Data, vnpay: FakeVnpay
) -> None:
    order_with_vnpay(checkout_data)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_vnpay"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        with pytest.raises(RuntimeError, match="VNPay"):
            revision.module.downgrade()
        assert connection.scalar(
            text("SELECT count(*) FROM payments WHERE method = 'vnpay'")
        )
        transaction.rollback()
