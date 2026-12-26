from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, func, or_, select

from tori.admin import Administrator
from tori.admin_audit import audit_change
from tori.aftercare import action_digest, replay
from tori.cash import save_action
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, record, staff_order, staff_user
from tori.models import Order, Payment, Refund, User, removed
from tori.orders import IdempotencyKey
from tori.payments import payment_adapter
from tori.rates import database_time
from tori.refunds import (
    RefundAdapter,
    lock_payment,
    observe_charge,
    retry_requested,
    settled_by_staff,
)

router = APIRouter(prefix="/admin/refunds")


def by_bank(refund: Refund) -> bool:
    """Its money came by bank transfer and goes back by hand: nothing here can send it."""
    return refund.settlement_key.startswith("bank:")


def refund_provider() -> RefundAdapter | None:
    """None without Stripe: a refund of a bank transfer does not need it."""
    try:
        return cast(RefundAdapter, payment_adapter())
    except HTTPException:
        return None


class HeldRefund(BaseModel):
    id: UUID
    order_id: UUID
    amount_minor: int
    currency: str
    reason: str
    # False while the shop may still send it itself: then nobody else may pay.
    can_settle: bool
    can_retry: bool


class Repayment(BaseModel):
    # What the page showed: staff must hand over exactly this.
    amount_minor: int = Field(gt=0, strict=True)
    reason: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=500,
            pattern=r"^[^\x00]+$",
        ),
    ]


class Settled(BaseModel):
    amount_minor: int
    currency: str


class Retry(BaseModel):
    pass


def can_retry(refund: Refund) -> bool:
    return refund.status == "needs_review" and refund.review_reason in settled_by_staff


def can_settle(refund: Refund) -> bool:
    # A release from before bank transfers leaves theirs "due".
    return can_retry(refund) or (by_bank(refund) and refund.status != "succeeded")


@router.get("")
def held_refunds(
    db: Database,
    user: Administrator,
    response: Response,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[HeldRefund]:
    response.headers["Cache-Control"] = "no-store"
    from_bank = Refund.settlement_key.startswith("bank:")
    return [
        HeldRefund(
            id=refund.id,
            order_id=refund.order_id,
            amount_minor=refund.amount_minor,
            currency=currency,
            reason=refund.review_reason
            or ("bank_refund" if by_bank(refund) else refund.status),
            can_settle=can_settle(refund),
            can_retry=can_retry(refund),
        )
        for refund, currency in db.execute(
            select(Refund, Payment.currency)
            .join(Payment, Payment.order_id == Refund.order_id)
            .where(
                or_(
                    Refund.status.in_(("blocked", "needs_review")),
                    and_(from_bank, Refund.status != "succeeded"),
                )
            )
            # Those that wait for a person come first.
            .order_by(
                func.coalesce(
                    or_(from_bank, Refund.review_reason.in_(settled_by_staff)), False
                ).desc(),
                Refund.id,
            )
            .offset(offset)
            .limit(50)
        )
    ]


def refund_order(db: Database, refund_id: UUID) -> Order:
    order_id = db.scalar(select(Refund.order_id).where(Refund.id == refund_id))
    if order_id is None:
        raise HTTPException(404, detail={"code": "refund_not_found"})
    return staff_order(db, order_id)


def settle(
    db: Database,
    actor: User,
    order: Order,
    refund_id: UUID,
    action: Literal["paid_by_hand", "retry"],
    key: str,
    data: Repayment | Retry,
    *,
    dry_run: bool = False,
) -> Settled:
    """Under the locks that every sender takes, so only one of them can pay."""
    payment = lock_payment(db, order.id)
    refund = db.get(Refund, refund_id, with_for_update=True, populate_existing=True)
    assert payment is not None and refund is not None
    action_key = f"refund:{key}"
    digest = action_digest(f"{action}:{actor.id}:{refund_id}", data)
    prior = replay(db, order, action_key, digest)
    if prior is not None:
        return Settled.model_validate(prior)
    if not (can_settle(refund) if action == "paid_by_hand" else can_retry(refund)):
        raise conflict("refund_not_held")
    result = Settled(amount_minor=refund.amount_minor, currency=payment.currency)
    if isinstance(data, Repayment) and data.amount_minor != refund.amount_minor:
        raise conflict("refund_amount_mismatch")
    if dry_run:
        return result
    now = database_time(db)
    before = refund.status
    if isinstance(data, Repayment):
        refund.status, refund.review_reason = "succeeded", None
        # The prefix "cash:" lets account deletion remove the reason. On an order that a
        # deletion has already cleared (it marks the digest) nothing would remove it.
        reason = removed if order.request_digest == removed else data.reason
        record(
            db,
            order,
            f"cash:by_hand:{refund.id}",
            actor.id,
            now,
            details={"amount_minor": refund.amount_minor, "reason": reason},
        )
    else:
        refund.status, refund.review_reason = "due", retry_requested
        refund.next_attempt_at = now
    save_action(db, order, action_key, digest, result)
    audit_change(
        db,
        actor.id,
        "refund.retry" if action == "retry" else "refund.paid_by_hand",
        subject_id=refund.id,
        order_id=order.id,
        changes={"state": [before, refund.status]},
    )
    return result


@router.post("/{refund_id}/retry", status_code=204, dependencies=mutation)
def retry_refund(
    refund_id: UUID, request: Request, db: Database, key: IdempotencyKey
) -> None:
    """Let the payment worker send it once more, after its usual checks."""
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        order = refund_order(db, refund_id)
        settle(db, actor, order, refund_id, "retry", key, Retry())


@router.post("/{refund_id}/paid-by-hand", dependencies=mutation)
def paid_by_hand(
    refund_id: UUID,
    data: Repayment,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
    provider: Annotated[RefundAdapter | None, Depends(refund_provider)],
) -> Settled:
    """Close the refund for good; only the caller that hears yes may pay."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        order = refund_order(db, refund_id)
        result = settle(
            db, actor, order, refund_id, "paid_by_hand", key, data, dry_run=True
        )
        refund = db.get_one(Refund, refund_id)
        if refund.status == "succeeded":
            return result
        if by_bank(refund):
            return settle(db, actor, order, refund_id, "paid_by_hand", key, data)
        if provider is None:
            raise HTTPException(503, detail={"code": "payment_adapter_unavailable"})
        intent_id = refund.intent_id
    # A dispute or a refund made in the dashboard also pays, and its event can be late.
    try:
        snapshot = provider.check_charge(intent_id)
        with db.begin():
            observe_charge(db, snapshot)
    except (OSError, LookupError, ValueError):
        raise HTTPException(503, detail={"code": "refund_check_failed"}) from None
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        order = refund_order(db, refund_id)
        return settle(db, actor, order, refund_id, "paid_by_hand", key, data)
