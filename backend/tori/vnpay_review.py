"""What an administrator can decide about VNPay money, instead of editing the database.

Every action names what the person saw. If that changed meanwhile, nothing happens."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tori.admin_audit import AuditAction, audit_change
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, staff_user
from tori.models import CaptureDecision, Payment, PaymentDebit, Refund, RefundAttempt
from tori.orders import close_without_capture, locked_order, open_debits
from tori.rates import database_time
from tori.vnpay_payments import unproven_grace

router = APIRouter(prefix="/admin")
Note = Annotated[str, Field(min_length=3, max_length=500, pattern=r"\S")]


class DebitView(BaseModel):
    number: str
    # Text, because VNPay's value can be larger than a browser's exact numbers.
    provider_amount: str
    bank_reference: str
    reason: str
    final: bool
    recorded_at: datetime


class RefundView(BaseModel):
    id: UUID
    amount_minor: int
    status: str
    review_reason: str | None
    generation: int
    attempt_status: str | None


class DebitHandled(BaseModel):
    action: Literal["debit"]
    note: Note
    number: str
    provider_amount: int
    bank_reference: str
    reason: str
    final: bool


class RefundSeen(BaseModel):
    note: Note
    refund_id: UUID
    status: Literal["needs_review", "due"]
    generation: int
    # The worker can change what VNPay said about the same send meanwhile.
    attempt_status: str | None


class RefundDone(RefundSeen):
    action: Literal["refund_done"]
    transaction: str = Field(pattern=r"^[1-9][0-9]{0,19}$")


class RefundRetry(RefundSeen):
    action: Literal["refund_retry"]


class PaymentSeen(BaseModel):
    action: Literal["close", "checked"]
    note: Note
    reason: Literal["payment_unresolved", "invalid_provider_record"]


Decision = Annotated[
    DebitHandled | RefundDone | RefundRetry | PaymentSeen, Field(discriminator="action")
]


def debit_views(db: Session, order_id: UUID) -> list[DebitView]:
    return [
        DebitView(
            number=row.number,
            provider_amount=str(row.provider_amount),
            bank_reference=row.bank_reference,
            reason=row.reason,
            final=row.final,
            recorded_at=row.recorded_at,
        )
        for row in db.scalars(
            select(PaymentDebit)
            .where(
                PaymentDebit.order_id == order_id, PaymentDebit.resolved_at.is_(None)
            )
            .order_by(PaymentDebit.recorded_at)
        )
    ]


def last_attempt(db: Session, refund_id: UUID) -> RefundAttempt | None:
    return db.scalar(
        select(RefundAttempt)
        .where(RefundAttempt.refund_id == refund_id)
        .order_by(RefundAttempt.generation.desc())
        .limit(1)
    )


def refund_views(db: Session, order_id: UUID) -> list[RefundView]:
    views = []
    for refund in db.scalars(
        select(Refund)
        .where(Refund.order_id == order_id, Refund.status.in_(("needs_review", "due")))
        .order_by(Refund.id)
    ):
        attempt = last_attempt(db, refund.id)
        views.append(
            RefundView(
                id=refund.id,
                amount_minor=refund.amount_minor,
                status=refund.status,
                review_reason=refund.review_reason,
                generation=attempt.generation if attempt else 0,
                attempt_status=attempt.status if attempt else None,
            )
        )
    return views


def decide_debit(db: Session, payment: Payment, seen: DebitHandled) -> str:
    row = db.get(
        PaymentDebit,
        (payment.order_id, seen.number, seen.provider_amount, seen.bank_reference),
        with_for_update=True,
    )
    if row is None or (row.reason, row.final, row.resolved_at) != (
        seen.reason,
        seen.final,
        None,
    ):
        raise conflict("review_changed")
    row.resolved_at = database_time(db)
    return f"{seen.number or '?'}/{seen.provider_amount}/{seen.bank_reference or '?'}"


def decide_refund(db: Session, payment: Payment, seen: RefundDone | RefundRetry) -> str:
    lease = payment.refund_lease_until
    if lease is not None and lease > database_time(db):
        # The worker is talking to VNPay about this order. Its answer must not be lost.
        raise conflict("refund_busy")
    refund = db.get(Refund, seen.refund_id, with_for_update=True)
    attempt = last_attempt(db, seen.refund_id)
    if (
        refund is None
        or refund.order_id != payment.order_id
        or refund.status != seen.status
        or (attempt.generation if attempt else 0) != seen.generation
        or (attempt.status if attempt else None) != seen.attempt_status
        # A refund that waits for the worker can only be recorded before it was sent.
        or (
            seen.status == "due"
            and (attempt is not None or seen.action != "refund_done")
        )
    ):
        raise conflict("review_changed")
    if isinstance(seen, RefundRetry) and refund.review_reason == "refund_number_taken":
        # VNPay took this send; a new one would refund the customer twice.
        raise conflict("resend_not_allowed")
    refund.review_reason = None
    if isinstance(seen, RefundRetry):
        refund.status = "due"
        if attempt is not None:
            attempt.status, attempt.provider_refund_id = "failed", None
        return str(refund.id)
    provider_id = f"vnpay:{seen.transaction}:manual"
    # A payment's number is never a refund's (the worker refuses it too). A number
    # closes one refund, whether the worker or a person recorded it; only
    # this attempt's own record (the send staff checked in the portal) may hold it.
    # shortcut: two people racing on one number get a 500 from the unique index;
    # map IntegrityError to transaction_used if that ever happens in practice.
    if db.get(CaptureDecision, f"vnpay:{seen.transaction}") is not None or db.scalar(
        select(RefundAttempt.key).where(
            RefundAttempt.provider_refund_id.like("vnpay:%"),
            func.split_part(RefundAttempt.provider_refund_id, ":", 2)
            == seen.transaction,
            RefundAttempt.key != (attempt.key if attempt else None),
        )
    ):
        raise conflict("transaction_used")
    if attempt is None:
        attempt = RefundAttempt(
            key=f"tori-refund:{refund.id}:1",
            refund_id=refund.id,
            generation=1,
            first_sent_at=database_time(db),
        )
        db.add(attempt)
    refund.status = attempt.status = "succeeded"
    attempt.provider_refund_id = provider_id
    return f"{refund.id}/{seen.transaction}"


def decide_payment(db: Session, payment: Payment, seen: PaymentSeen) -> str:
    order = locked_order(db, payment.order_id)
    if order is None or payment.review_reason != seen.reason:
        raise conflict("review_changed")
    if seen.action == "checked":
        if seen.reason != "invalid_provider_record":
            raise conflict("review_changed")
        payment.review_reason = None
        return seen.reason
    if (
        order.state != "checking"
        or payment.provider_intent_id is not None
        or database_time(db) < order.deadline + unproven_grace
        or db.scalar(open_debits().where(PaymentDebit.order_id == order.id))
    ):
        raise conflict("order_not_closable")
    # Money that still arrives is refunded in full, as after any other closing.
    close_without_capture(db, order.id)
    return seen.reason


@router.post(
    "/orders/{order_id}/payment-review", status_code=204, dependencies=mutation
)
def decide(order_id: UUID, data: Decision, request: Request, db: Database) -> None:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        order = locked_order(db, order_id)
        payment = db.get(Payment, order_id, with_for_update=True) if order else None
        if payment is None or payment.method != "vnpay":
            raise conflict("review_changed")
        action: AuditAction
        if isinstance(data, DebitHandled):
            action, subject = "payment.debit", decide_debit(db, payment, data)
        elif isinstance(data, PaymentSeen):
            action = "payment.close" if data.action == "close" else "payment.checked"
            subject = decide_payment(db, payment, data)
        else:
            action = (
                "payment.refund_done"
                if isinstance(data, RefundDone)
                else "payment.refund_retry"
            )
            subject = decide_refund(db, payment, data)
        audit_change(
            db, actor.id, action, subject_id=order_id, note=f"{subject}: {data.note}"
        )
