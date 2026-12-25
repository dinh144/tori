from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest

from tori.fulfilment import customer_payment_status
from tori.models import Payment, Refund


def payment(
    *, state: str, method: str = "card", review_reason: str | None = None
) -> Payment:
    return Payment(
        order_id=uuid4(),
        currency="VND",
        expected_minor=100,
        state=state,
        method=method,
        review_reason=review_reason,
    )


@pytest.mark.parametrize(
    ("order_state", "payment_row", "expected"),
    [
        ("pending", payment(state="pending"), "unpaid"),
        ("checking", payment(state="pending"), "checking"),
        ("kept", payment(state="captured"), "paid"),
        ("kept", payment(state="no_charge", method="no_charge"), "no_charge"),
        ("kept", payment(state="cash_due", method="cash_pickup"), "unpaid"),
        (
            "kept",
            payment(state="cash_received", method="cash_pickup"),
            "paid",
        ),
        ("kept", payment(state="deposit_paid"), "deposit_paid"),
        ("kept", payment(state="cash_received"), "paid"),
    ],
)
def test_customer_payment_statuses(
    order_state: str, payment_row: Payment, expected: str
) -> None:
    assert customer_payment_status(order_state, 100, payment_row, []) == expected


def test_customer_payment_status_checks_when_payment_is_missing() -> None:
    assert customer_payment_status("pending", 100, None, []) == "checking"


def test_customer_payment_status_checks_payment_marked_for_review() -> None:
    assert (
        customer_payment_status(
            "kept", 100, payment(state="pending", review_reason="manual_review"), []
        )
        == "checking"
    )


def test_customer_payment_status_keeps_paid_until_refund_is_confirmed() -> None:
    refund = SimpleNamespace(
        status="checking", amount_minor=100, operation="refund:original"
    )
    assert (
        customer_payment_status(
            "kept", 100, payment(state="captured"), cast(list[Refund], [refund])
        )
        == "paid"
    )


def test_customer_payment_status_reports_confirmed_full_refund() -> None:
    refund = SimpleNamespace(
        status="succeeded", amount_minor=100, operation="refund:original"
    )
    assert (
        customer_payment_status(
            "kept", 100, payment(state="captured"), cast(list[Refund], [refund])
        )
        == "refunded"
    )


def test_customer_payment_status_ignores_reversal_refund_for_captured_payment() -> None:
    refund = SimpleNamespace(
        status="succeeded", amount_minor=100, operation="reversal:duplicate-capture"
    )
    assert (
        customer_payment_status(
            "kept", 100, payment(state="captured"), cast(list[Refund], [refund])
        )
        == "paid"
    )


def test_customer_payment_status_reports_reversal_refund_when_reversal_is_due() -> None:
    refund = SimpleNamespace(
        status="succeeded", amount_minor=100, operation="reversal:duplicate-capture"
    )
    assert (
        customer_payment_status(
            "checking", 100, payment(state="reversal_due"), cast(list[Refund], [refund])
        )
        == "refunded"
    )


def test_customer_payment_status_reports_reversal_refund_after_payment_closed() -> None:
    refund = SimpleNamespace(
        status="succeeded", amount_minor=100, operation="reversal:duplicate-capture"
    )
    assert (
        customer_payment_status(
            "closed", 100, payment(state="closed"), cast(list[Refund], [refund])
        )
        == "refunded"
    )


@pytest.mark.parametrize("payment_state", ["closed", "void"])
def test_customer_payment_status_keeps_closed_or_void_payment_unpaid(
    payment_state: str,
) -> None:
    assert (
        customer_payment_status("closed", 100, payment(state=payment_state), [])
        == "unpaid"
    )


def refund_row(
    amount: int, status: str = "succeeded", operation: str = "refund:original"
) -> Refund:
    return Refund(
        order_id=uuid4(), amount_minor=amount, status=status, operation=operation
    )


@pytest.mark.parametrize(
    ("order_state", "payment_state", "expected"),
    [
        ("kept", "deposit_paid", "deposit_paid"),
        ("kept", "cash_received", "paid"),
        ("closed", "void", "checking"),
    ],
)
def test_customer_payment_status_ignores_a_second_deposit_sent_back(
    order_state: str, payment_state: str, expected: str
) -> None:
    refunds = [refund_row(100, operation="reversal:second-payment")]
    if payment_state == "void":
        refunds.append(refund_row(100, "due"))
    row = payment(state=payment_state)
    assert customer_payment_status(order_state, 1000, row, refunds) == expected


def test_customer_payment_status_reports_a_returned_deposit() -> None:
    row = payment(state="void")
    assert customer_payment_status("closed", 1000, row, [refund_row(100)]) == "refunded"


@pytest.mark.parametrize(
    ("cash_status", "expected"), [("cash_due", "paid"), ("succeeded", "refunded")]
)
def test_customer_payment_status_waits_for_the_card_and_the_cash_refund(
    cash_status: str, expected: str
) -> None:
    refunds = [refund_row(100), refund_row(900, cash_status, "refund:original:rest")]
    row = payment(state="cash_received")
    assert customer_payment_status("kept", 1000, row, refunds) == expected


@pytest.mark.parametrize("payment_state", ["reversal_due", "void"])
def test_customer_payment_status_checks_a_closed_order_until_its_refund_is_paid(
    payment_state: str,
) -> None:
    row = payment(state=payment_state)
    refunds = [refund_row(100, "due")]
    assert customer_payment_status("closed", 100, row, refunds) == "checking"


@pytest.mark.parametrize("payment_state", ["captured", "cash_received"])
def test_customer_payment_status_tells_a_part_refund_from_a_paid_order(
    payment_state: str,
) -> None:
    row = payment(state=payment_state)

    def status(*refunds: Refund) -> str:
        return customer_payment_status("kept", 100, row, list(refunds))

    # The goods went back and the delivery fee stayed.
    goods = refund_row(70)
    assert status(goods) == "partly_refunded"
    assert status(goods, refund_row(10, "due")) == "partly_refunded"
    # Nothing arrived yet, or the rest is on its way.
    assert status(refund_row(70, "due")) == "paid"
    assert status(goods, refund_row(30, "due")) == "paid"
    assert status(goods, refund_row(30)) == "refunded"
    # A second payment sent back is no refund of the goods.
    assert status(refund_row(70, operation="reversal:second-payment")) == "paid"
