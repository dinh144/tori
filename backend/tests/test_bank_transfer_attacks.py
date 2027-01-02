"""Attacks on bank transfers, written by a reviewer who did not write the feature."""

import re
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import test_bank_transfer as bank_tests
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from test_bank_transfer import (
    Data,
    listed,
    outcomes,
    payload,
    place,
    price,
    refunds,
    report,
    state,
    stock,
)
from test_cash import cash_headers
from test_checkout import (
    make_overdue,
    pay_request,
    pickup_slot,
    staff_login,
)

from tori import sepay
from tori.bank_transfer import transfer_text
from tori.db import database_engine
from tori.main import app, expire_cash_orders
from tori.models import (
    BankTransfer,
    DeliveryCoverage,
    DeliveryLocality,
    Order,
    Payment,
    Refund,
    ShippingWeightBand,
)
from tori.orders import expire_due
from tori.vietqr import transfer_qr

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
bank = bank_tests.bank


def api_lists(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]]) -> None:
    monkeypatch.setenv("SEPAY_API_TOKEN", "test-only-api-token")
    body = {"data": rows, "meta": {"pagination": {"has_more": False}}}
    monkeypatch.setattr(
        sepay,
        "transport",
        httpx.MockTransport(lambda _: httpx.Response(200, json=body)),
    )


@pytest.mark.parametrize("webhook_first", [True, False])
def test_a_report_without_a_reference_is_the_transfer_that_the_api_lists(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch, webhook_first: bool
) -> None:
    """SePay: the webhook's `referenceCode` can be empty. Counted twice, staff would
    send back money that never came."""
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id), referenceCode="")
    api_lists(monkeypatch, [listed(data, reference_number="FT26069ABC")])
    if webhook_first:
        report(client, data)
    sepay.fetch_missed(database_engine())
    report(client, data)
    assert outcomes(order_id) == ["paid"]
    assert refunds(order_id) == []


@pytest.mark.parametrize("webhook_count", [0, 1, 2])
def test_two_transfers_without_a_reference_are_two(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch, webhook_count: int
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    rows = [payload(transfer_text(order_id), referenceCode="") for _ in range(2)]
    api_lists(
        monkeypatch,
        [listed(row, reference_number=f"FT26069ABC{i}") for i, row in enumerate(rows)],
    )
    for row in rows[:webhook_count]:
        report(client, row)
    sepay.fetch_missed(database_engine())
    assert outcomes(order_id) == ["paid", "second"]
    for row in rows:
        report(client, row)
    sepay.fetch_missed(database_engine())
    assert outcomes(order_id) == ["paid", "second"]
    assert refunds(order_id) == [(price, "needs_review", "bank_second")]


@pytest.mark.parametrize("references", [("", ""), ("A", ""), ("", "B"), ("A", "B")])
def test_two_equal_transfers_are_two_in_every_order_of_their_reports(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch, references: tuple[str, str]
) -> None:
    client, _, _ = checkout_data
    for number, order in enumerate(permutations(range(4))):
        amount = 1_000 + number
        # The first two are the webhooks of A and B, the others the API's rows of them.
        reports = [
            payload("no order", amount, referenceCode=reference)
            for reference in references
        ]
        reports += [
            listed(row, reference_number=name)
            for row, name in zip(reports, "AB", strict=True)
        ]
        for count in range(1, 5):
            arrived = order[:count]
            # The new one first, then every earlier one again.
            for index in reversed(arrived):
                if index < 2:
                    report(client, reports[index])
                else:
                    api_lists(monkeypatch, [reports[index]])
                    sepay.fetch_missed(database_engine())
            with Session(database_engine()) as db:
                rows = db.scalars(
                    select(BankTransfer).where(BankTransfer.amount_minor == amount)
                ).all()
            webhooks = sum(index < 2 for index in arrived)
            assert max(webhooks, count - webhooks) <= len(rows) <= 2, arrived
        assert all(row.other_report_id for row in rows), order


def test_equal_transfers_reported_crosswise_make_one_refund(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    named = payload(transfer_text(order_id))
    bare = payload(transfer_text(order_id), referenceCode="")
    report(client, bare)
    api_lists(monkeypatch, [listed(named)])
    sepay.fetch_missed(database_engine())
    report(client, named)
    api_lists(monkeypatch, [listed(bare, reference_number="FT26069ABC")])
    sepay.fetch_missed(database_engine())
    assert outcomes(order_id) == ["paid", "second"]
    assert refunds(order_id) == [(price, "needs_review", "bank_second")]


def test_one_unreadable_row_does_not_hide_the_money_after_it(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id))
    api_lists(
        monkeypatch,
        [
            listed(payload("x"), transaction_content=None),
            # Before the first year once it is written in UTC.
            listed(payload("x"), transaction_date="0001-01-01 00:00:00"),
            listed(data),
        ],
    )
    sepay.fetch_missed(database_engine())
    assert outcomes(order_id) == ["paid"]


def test_an_order_that_an_older_release_left_checking_closes(
    checkout_data: Data,
) -> None:
    """Its worker expires a bank order as a card order and then never settles it."""
    _, sku, stores = checkout_data
    order_id = place(checkout_data)
    make_overdue(order_id)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Order, order_id).state = "checking"
    expire_cash_orders(database_engine())
    assert state(order_id) == ("closed", "closed")
    assert stock(sku, stores[0]) == (1, 0)


def test_a_refund_that_an_older_release_reserved_reaches_staff(
    checkout_data: Data,
) -> None:
    """It writes "due", which no worker sends for money that came by bank."""
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    for _ in range(2):
        report(client, payload(transfer_text(order_id)))
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund)
            .where(Refund.order_id == order_id)
            .values(status="due", review_reason=None)
        )
    staff_login(client, None)
    page = "/api/admin/refunds"
    rows = [r for r in client.get(page).json() if r["order_id"] == str(order_id)]
    assert [(r["can_settle"], r["can_retry"]) for r in rows] == [(True, False)]
    paid = client.post(
        f"{page}/{rows[0]['id']}/paid-by-hand",
        headers=cash_headers("old"),
        json={"amount_minor": price, "reason": "Transferred back"},
    )
    assert paid.status_code == 200, paid.text
    assert refunds(order_id) == [(price, "succeeded", None)]


def test_the_customer_reads_when_the_money_went_back(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    report(client, payload(transfer_text(order_id), price - 1))

    def seen() -> list[bool]:
        rows = client.get(f"/api/orders/{order_id}").json()["bank"]["received"]
        return [row["returned"] for row in rows]

    assert seen() == [False]
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund)
            .where(Refund.order_id == order_id)
            .values(status="succeeded", review_reason=None)
        )
    assert seen() == [True]


def guard(name: str) -> str:
    """The question that rollback.sh asks before it brings an older release back."""
    script = (Path(__file__).parents[2] / "deploy.sh").read_text()
    found = re.search(
        rf"^ +{name} '[^']+' \\\n +\"(SELECT .+)\"$", script, re.MULTILINE
    )
    assert found is not None
    return found[1]


def test_a_rollback_stops_while_a_bank_order_or_transfer_is_open(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data

    def refused() -> bool:
        with Session(database_engine()) as db:
            # What other tests left is settled for this question only: no commit.
            db.execute(
                update(Order)
                .where(Order.id != order_id, Order.state.in_(("pending", "checking")))
                .values(state="closed")
            )
            db.execute(
                update(Refund)
                .where(Refund.order_id != order_id)
                .values(status="succeeded")
            )
            return bool(db.scalar(text(guard("f_bank_transfer"))))

    order_id = place(checkout_data)
    assert refused()
    make_overdue(order_id)
    expire_cash_orders(database_engine())
    assert not refused()
    report(client, payload(transfer_text(order_id)))
    assert refused()
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund).where(Refund.order_id == order_id).values(status="succeeded")
        )
    assert not refused()
    report(client, payload("no order"))
    assert refused()


@pytest.mark.parametrize(
    "noise",
    [
        "MBVCB.7731245.{0}.CT tu 0123 NGUYEN VAN A toi 0123456789",
        "IBFT {0}",
        "{0}-CHUYEN TIEN-OQCH0001abcd-MOMO",
        "CUSTOMER {0} . TU: TORI TEST",
        "{1} {2}",
        "{1}\n{2}",
        "{0} {0}",
        "{0} {1}",
        "\u0000{0}\u0000",
        "ND:{0};tiền hàng Đ",
    ],
)
def test_noise_that_banks_write_does_not_hide_the_order(
    checkout_data: Data, noise: str
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    code = transfer_text(order_id)
    report(client, payload(noise.format(code, code[:9], code[9:])))
    assert outcomes(order_id) == ["paid"]


def test_a_transfer_and_the_deadline_at_once_end_in_one_state(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    order_id = place(checkout_data)
    data = payload(transfer_text(order_id))
    make_overdue(order_id)
    with ThreadPoolExecutor(3) as pool:
        paid = pool.submit(report, client, data)
        worker = pool.submit(expire_due, database_engine(), limit=None)
        sweep = pool.submit(expire_cash_orders, database_engine())
        paid.result()
        worker.result()
        sweep.result()
    assert state(order_id) == ("closed", "closed")
    assert stock(sku, stores[0]) == (1, 0)
    assert refunds(order_id) == [(price, "needs_review", "bank_late")]


def test_late_money_leaves_the_card_order_that_followed_alone(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    old = place(checkout_data)
    cart = client.get("/api/cart").json()
    make_overdue(old)
    expire_cash_orders(database_engine())
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    assert body["checkout_id"] == cart["checkout_id"]
    placed = client.post("/api/orders", headers=cash_headers("card"), json=body)
    assert placed.status_code == 201, placed.text
    new = UUID(placed.json()["order_id"])
    report(client, payload(transfer_text(old)))
    assert outcomes(old) == ["late"]
    assert state(new) == ("pending", "pending")
    assert refunds(new) == []


def test_two_administrators_close_one_refund_once(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    for _ in range(2):
        report(client, payload(transfer_text(order_id)))
    with Session(database_engine()) as db:
        refund_id = db.scalar(select(Refund.id).where(Refund.order_id == order_id))

    def pay(admin: TestClient) -> int:
        return admin.post(
            f"/api/admin/refunds/{refund_id}/paid-by-hand",
            headers=cash_headers(uuid4().hex),
            json={"amount_minor": price, "reason": "Transferred back"},
        ).status_code

    admins = [TestClient(app, base_url=test_checkout.origin) for _ in range(2)]
    for admin in admins:
        staff_login(admin, None)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(pay, admins)) == [200, 409]


def decoded(code: str) -> dict[str, Any]:
    """Read tag, length and value again, sharing nothing with the writer."""
    fields: dict[str, Any] = {}
    while code:
        tag, size = code[:2], int(code[2:4])
        value = code[4 : 4 + size]
        assert len(value) == size and tag not in fields
        fields[tag], code = value, code[4 + size :]
    return fields


@pytest.mark.parametrize("amount", [1, 6_500_125, 499_999_999])
@pytest.mark.parametrize("number", ["1", "0123456789", "96247SEPAYVA0123456"])
def test_an_independent_reader_finds_the_same_transfer(
    number: str, amount: int
) -> None:
    code = transfer_qr("970422", number, amount, "TORI0123456789AB")
    remainder = 0xFFFF
    for byte in code[:-4].encode():
        for bit in range(7, -1, -1):
            top = remainder >> 15 ^ byte >> bit & 1
            remainder = remainder << 1 & 0xFFFF ^ (0x1021 if top else 0)
    assert code[-4:] == f"{remainder:04X}"
    fields = decoded(code)
    assert list(fields) == ["00", "01", "38", "53", "54", "58", "62", "63"]
    assert (fields["00"], fields["01"], fields["53"], fields["58"]) == (
        "01",
        "12",
        "704",
        "VN",
    )
    network = decoded(fields["38"])
    assert (network["00"], network["02"]) == ("A000000727", "QRIBFTTA")
    assert decoded(network["01"]) == {"00": "970422", "01": number}
    assert int(fields["54"]) == amount
    assert decoded(fields["62"]) == {"08": "TORI0123456789AB"}


def test_a_delivery_fee_comes_back_once_beside_a_second_transfer(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=150_000)
        )
        db.add(DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2))
    body = pay_request(
        client,
        sku,
        1,
        locale="vi",
        delivery_locality=sku,
        delivery_address="Example",
        payment_method="bank_transfer",
    ) | {"payment_method": "bank_transfer"}
    placed = client.post("/api/orders", headers=cash_headers("fee"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db:
        total = db.get_one(Payment, order_id).expected_minor
    assert total > price
    for _ in range(3):
        report(client, payload(transfer_text(order_id), total))
    assert outcomes(order_id) == ["paid", "second", "second"]
    order = client.get(f"/api/orders/{order_id}").json()
    cancelled = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers("cancel"),
        json={
            "revision": order["revision"],
            "shipment_ids": [row["id"] for row in order["shipments"]],
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    assert sorted(row[0] for row in refunds(order_id)) == [total] * 3
