"""Paying by bank transfer: the shop's account and what an order asks the customer for.

Off unless every setting is present and the account is one of SePay's test mode. `tori.sepay` hears of the money.
"""

import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tori.models import BankTransfer, Order, Payment, Refund
from tori.vietqr import transfer_qr

# SePay gives virtual accounts of this form in its test mode only, never a live one:
# https://developer.sepay.vn/en/tien-ich-khac/test-mode/tao-va
test_account = re.compile(r"SBSEPAY[0-9A-Z]{12}")


@dataclass(frozen=True)
class BankAccount:
    bin: str
    bank: str
    number: str
    holder: str


def webhook_secret() -> str:
    return os.environ.get("SEPAY_WEBHOOK_SECRET", "")


def bank_account() -> BankAccount | None:
    """The account that customers pay to, or none while the way is off."""
    found = BankAccount(
        *(
            os.environ.get(f"TORI_BANK_{name}", "").strip()
            for name in ("BIN", "NAME", "ACCOUNT", "HOLDER")
        )
    )
    if (
        re.fullmatch(r"[0-9]{6}", found.bin)
        and test_account.fullmatch(found.number)
        and found.bank
        and found.holder
        and len(webhook_secret()) >= 16
    ):
        return found
    return None


def transfer_text(order_id: UUID) -> str:
    """Letters and digits only: banks drop or replace anything else."""
    return f"TORI{order_id.hex[:12].upper()}"


def named_order(db: Session, content: str) -> UUID | None:
    """The one order that the text of a transfer names, whatever a bank put around it."""
    text = re.sub(r"[^0-9A-Z]", "", content.upper())
    codes = set(re.findall(r"TORI([0-9A-F]{12})", text))
    if len(codes) != 1:
        return None
    [code] = codes
    found = db.scalars(
        select(Order.id)
        .join(Payment, Payment.order_id == Order.id)
        .where(
            Order.id.between(UUID(code + "0" * 20), UUID(code + "f" * 20)),
            Payment.method == "bank_transfer",
        )
        .limit(2)
    ).all()
    return found[0] if len(found) == 1 else None


class AccountView(BaseModel):
    bank: str
    number: str
    holder: str
    qr: str


class ReceivedView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    amount_minor: int
    outcome: str
    received_at: datetime
    # True once staff have sent it back.
    returned: bool


class BankPaymentView(BaseModel):
    state: Literal["pending", "captured", "closed", "reversal_due"]
    amount_minor: int
    content: str
    # None once nobody should transfer any more.
    account: AccountView | None
    received: list[ReceivedView]


def bank_view(db: Session, order: Order, now: datetime) -> BankPaymentView | None:
    payment = db.get(Payment, order.id)
    if payment is None or payment.method != "bank_transfer":
        return None
    content = transfer_text(order.id)
    account = bank_account()
    payable = (
        order.state == "pending"
        and payment.review_reason is None
        and now < order.deadline
    )
    return BankPaymentView.model_validate(
        {
            "state": payment.state,
            "amount_minor": payment.expected_minor,
            "content": content,
            "account": AccountView(
                bank=account.bank,
                number=account.number,
                holder=account.holder,
                qr=transfer_qr(
                    account.bin, account.number, payment.expected_minor, content
                ),
            )
            if account is not None and payable
            else None,
            "received": [
                ReceivedView.model_validate(row)
                for row in db.execute(
                    select(
                        BankTransfer.amount_minor,
                        BankTransfer.outcome,
                        BankTransfer.received_at,
                        select(Refund.id)
                        .where(
                            Refund.operation
                            == func.concat("reversal:bank:", BankTransfer.id),
                            Refund.status == "succeeded",
                        )
                        .exists()
                        .label("returned"),
                    )
                    .where(BankTransfer.order_id == order.id)
                    .order_by(BankTransfer.received_at, BankTransfer.id)
                )
            ],
        }
    )
