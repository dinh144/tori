"""Where the money parts of separate branches meet: bank transfers with the payment
status, trade-in credit and point offers, and the till with a deposit."""

from uuid import UUID, uuid4

import pytest
import test_bank_transfer
import test_checkout
import test_ideas_money
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_after_sale import credit_order, credit_purchase, quoted_credit
from test_bank_transfer import payload, place, refunds, report, state
from test_cash import cash_headers
from test_checkout import make_overdue, pay_request, pickup_slot, staff_login
from test_point_offers import comeback, create, old_bike, used
from test_rewards import collect, ledger

from tori.bank_transfer import transfer_text
from tori.db import database_engine
from tori.main import app
from tori.models import Refund
from tori.orders import expire_due

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
rewards_shop = test_ideas_money.rewards_shop
bank = test_bank_transfer.bank
shop = test_ideas_money.shop
agreed = test_ideas_money.agreed
Shop = tuple[TestClient, TestClient, str, list[int]]
price = 6_500_125


def pay_back(order_id: UUID, amount: int | None = None) -> None:
    """An administrator closes the held refunds of this order, or the one of `amount`."""
    page = "/api/admin/refunds"
    with TestClient(app, base_url=test_checkout.origin) as admin:
        staff_login(admin, None)
        for row in admin.get(page).json():
            if row["order_id"] == str(order_id) and amount in (
                None,
                row["amount_minor"],
            ):
                paid = admin.post(
                    f"{page}/{row['id']}/paid-by-hand",
                    headers=cash_headers(row["id"]),
                    json={"amount_minor": row["amount_minor"], "reason": "Sent back"},
                )
                assert paid.status_code == 200, paid.text


def status(client: TestClient, order_id: UUID) -> str:
    return str(client.get(f"/api/orders/{order_id}").json()["payment_status"])


@pytest.mark.parametrize(
    "wrong", [[price - 1], [price + 1], [1_000, 2_000], [price + 1, 1_000]]
)
def test_a_closed_bank_order_is_refunded_once_every_transfer_is_back(
    checkout_data: test_bank_transfer.Data, wrong: list[int]
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    for amount in wrong:
        report(client, payload(transfer_text(order_id), amount))
    make_overdue(order_id)
    expire_due(database_engine(), cash_only=True)
    assert state(order_id) == ("closed", "closed")
    for amount in wrong:
        assert status(client, order_id) == "checking"
        pay_back(order_id, amount)
    assert status(client, order_id) == "refunded"


def test_a_late_transfer_on_an_unpaid_bank_order(
    checkout_data: test_bank_transfer.Data,
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    make_overdue(order_id)
    expire_due(database_engine(), cash_only=True)
    assert status(client, order_id) == "unpaid"
    report(client, payload(transfer_text(order_id)))
    assert status(client, order_id) == "checking"
    pay_back(order_id)
    assert status(client, order_id) == "refunded"


@pytest.mark.parametrize("has_bike", [True, False])
def test_a_bank_order_with_credit_ends_when_the_old_bike_is_wrong(
    agreed: Shop, has_bike: bool
) -> None:
    buyer, admin, sku, stores = agreed
    credit = quoted_credit(sku, stores[0], 2_000_000)
    order_id = credit_purchase(
        buyer, sku, stores[0], credit, payment_method="bank_transfer"
    )
    total = price - 2_000_000
    report(buyer, payload(transfer_text(order_id), total))
    assert state(order_id) == ("kept", "captured")
    refused = admin.post(
        f"/api/admin/orders/{order_id}/trade-in-refusal",
        headers=cash_headers("refuse"),
        json={
            "problem": "not_brought",
            "reason": "No bike",
            "customer_has_bike": has_bike,
        },
    )
    assert refused.status_code == 200, refused.text
    assert refunds(order_id) == [(total, "needs_review", "bank_refund")]
    assert credit_order(credit) is None
    assert status(buyer, order_id) == "paid"
    pay_back(order_id)
    assert status(buyer, order_id) == "refunded"


@pytest.mark.parametrize("ending", ["collect", "late", "cancel"])
def test_a_bank_order_books_or_frees_the_offer_once(agreed: Shop, ending: str) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback(min_vnd=1_500_000))
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        payment_method="bank_transfer",
    ) | {"payment_method": "bank_transfer"}
    placed = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    assert used(offer) == 300
    if ending == "late":
        make_overdue(order_id)
        report(buyer, payload(transfer_text(order_id)))
        assert refunds(order_id) == [(price, "needs_review", "bank_late")]
    else:
        report(buyer, payload(transfer_text(order_id)))
        if ending == "collect":
            collect(admin, order_id)
            assert ("earn", 300) in ledger(order_id)
        else:
            revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
            gone = buyer.post(
                f"/api/orders/{order_id}/cancel",
                headers=cash_headers("cancel"),
                json={"revision": revision, "shipment_ids": []},
            )
            assert gone.status_code == 200, gone.text
            assert refunds(order_id) == [(price, "needs_review", "bank_refund")]
    assert used(offer) == (300 if ending == "collect" else 0)
    with Session(database_engine()) as db:
        back = db.scalars(select(Refund).where(Refund.order_id == order_id)).all()
        assert sum(row.amount_minor for row in back) == (
            0 if ending == "collect" else price
        )
