from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from tori.admin_audit import audit_change, changed, product_names
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, record, staff_user
from tori.models import (
    Appointment,
    Booking,
    FitNotice,
    HardwareFitEvidence,
    HoldLine,
    Order,
    OutboxJob,
    PickupSlot,
    Variant,
)
from tori.orders import (
    close_without_capture,
    lock_inventory,
    lock_variants,
    locked_order,
    queue,
)
from tori.rates import database_time
from tori.workshop import lock_days

router = APIRouter()
legacy_reason = "Fit evidence was withdrawn before the original reason was recorded"


class Withdrawal(BaseModel):
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class WithdrawalView(BaseModel):
    withdrawn_at: datetime


def affected_orders(db: Database, evidence_id: int) -> list[UUID]:
    return list(
        db.scalars(
            select(Order.id)
            .where(
                Order.state.in_(("pending", "checking", "kept")),
                select(Booking.id)
                .where(
                    Booking.order_id == Order.id, Booking.fit_pin == str(evidence_id)
                )
                .exists(),
            )
            .order_by(Order.checkout_id, Order.id)
        )
    )


def reconcile_withdrawal(
    db: Database,
    evidence_id: int,
    *,
    actor_id: UUID | None = None,
    reason: str = legacy_reason,
) -> datetime | None:
    candidates = affected_orders(db, evidence_id)
    orders = [
        order
        for order_id in candidates
        if (order := locked_order(db, order_id)) is not None
    ]
    evidence = db.get(
        HardwareFitEvidence,
        evidence_id,
        with_for_update=True,
        populate_existing=True,
    )
    if evidence is None:
        raise HTTPException(404, detail={"code": "fit_evidence_not_found"})
    if not set(affected_orders(db, evidence_id)) <= set(candidates):
        return None

    pending = [
        order.id
        for order in orders
        if order.state in ("pending", "checking") and not order.abandoned
    ]
    variants = set(
        db.scalars(select(HoldLine.variant_id).where(HoldLine.order_id.in_(pending)))
    )
    lock_variants(db, variants)
    lock_inventory(db, variants)
    list(
        db.scalars(
            select(PickupSlot.id)
            .where(
                PickupSlot.id.in_(
                    select(Appointment.slot_id).where(Appointment.order_id.in_(pending))
                )
            )
            .order_by(PickupSlot.id)
            .with_for_update()
        )
    )
    lock_days(
        db,
        set(
            db.execute(
                select(Booking.store_id, Booking.day).where(
                    Booking.order_id.in_(pending)
                )
            ).tuples()
        ),
    )

    if evidence.withdrawn_at is None:
        evidence.withdrawn_at = database_time(db)
    else:
        actor_id, reason = None, legacy_reason
    withdrawn_at = evidence.withdrawn_at
    for order in orders:
        changed = False
        if order.id in pending:
            close_without_capture(db, order.id, abandon=True)
            changed = True
        elif order.state == "kept":
            for booking in db.scalars(
                select(Booking)
                .where(
                    Booking.order_id == order.id, Booking.fit_pin == str(evidence_id)
                )
                .where(
                    ~select(FitNotice.booking_id)
                    .where(FitNotice.booking_id == Booking.id)
                    .exists()
                )
            ):
                db.add(
                    FitNotice(
                        booking_id=booking.id,
                        evidence_id=evidence_id,
                        withdrawn_at=withdrawn_at,
                        withdrawn_by=actor_id,
                        reason=reason,
                    )
                )
                booking.revision += 1
                changed = True
        if not changed:
            continue
        if actor_id is not None:
            record(db, order, f"fit_withdrawn:{evidence_id}", actor_id, withdrawn_at)
        if db.get(OutboxJob, f"notify_fit_withdrawal:{order.id}:{evidence_id}") is None:
            queue(
                db,
                order,
                "notify_fit_withdrawal",
                suffix=f":{evidence_id}",
                evidence_id=evidence_id,
                reason=reason,
            )
    return withdrawn_at


@router.post("/admin/fit-rules/{evidence_id}/withdraw", dependencies=mutation)
def withdraw_fit(
    evidence_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    data: Withdrawal,
    request: Request,
    db: Database,
) -> WithdrawalView:
    for _ in range(3):
        with db.begin():
            actor = staff_user(request, db, admin_only=True)
            withdrawn_at = reconcile_withdrawal(
                db, evidence_id, actor_id=actor.id, reason=data.reason
            )
            if withdrawn_at is not None:
                rule = db.get_one(HardwareFitEvidence, evidence_id)
                part = db.get_one(Variant, rule.attachment_variant_id)
                host = db.get_one(Variant, rule.host_variant_id)
                audit_change(
                    db,
                    actor.id,
                    "fit.withdraw",
                    subject_id=evidence_id,
                    target=product_names(db, part.product_id, part.sku),
                    # The words go to every customer concerned, so they name nobody.
                    changes=changed(
                        None,
                        {
                            "item": product_names(db, host.product_id, host.sku),
                            "reason": data.reason,
                        },
                    ),
                )
                return WithdrawalView(withdrawn_at=withdrawn_at)
    raise conflict("fit_withdrawal_retry")
