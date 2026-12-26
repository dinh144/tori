from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, JsonValue, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from tori.admin_audit import audit_change, changed, product_names
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, record, staff_user
from tori.hardware_fit import Interface, Result, evaluate
from tori.models import (
    Appointment,
    Booking,
    FitNotice,
    HardwareFitEvidence,
    HoldLine,
    Order,
    OutboxJob,
    PickupSlot,
    Product,
    ProductTranslation,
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


class FitEvidenceView(BaseModel):
    id: int
    interface: str
    host_variant_id: int
    host_sku: str
    host_product_slug: str
    host_name: str
    host_revision: int
    host_current_revision: int
    host_lot: str | None
    attachment_variant_id: int
    attachment_sku: str
    attachment_product_slug: str
    attachment_name: str
    attachment_revision: int
    attachment_current_revision: int
    attachment_lot: str | None
    verdict: Result
    verdict_reason: str
    evidence: dict[str, JsonValue]
    withdrawn_at: datetime | None
    withdrawal_reason: str | None
    affected_order_count: int


@router.get("/admin/fit-rules")
def list_fit_rules(
    request: Request,
    response: Response,
    db: Database,
    locale: Literal["vi", "en"] = "vi",
    status: Literal["all", "active", "withdrawn"] = "all",
    interface: Interface | None = None,
    search: Annotated[str | None, Query(max_length=180)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[FitEvidenceView]:
    response.headers["Cache-Control"] = "no-store"
    staff_user(request, db, admin_only=True)
    host_variant = aliased(Variant)
    attachment_variant = aliased(Variant)
    host_product = aliased(Product)
    attachment_product = aliased(Product)
    host_name = aliased(ProductTranslation)
    attachment_name = aliased(ProductTranslation)
    query = (
        select(
            HardwareFitEvidence,
            host_variant,
            host_product,
            host_name.name,
            attachment_variant,
            attachment_product,
            attachment_name.name,
        )
        .join(host_variant, host_variant.id == HardwareFitEvidence.host_variant_id)
        .join(host_product, host_product.id == host_variant.product_id)
        .outerjoin(
            host_name,
            (host_name.product_id == host_product.id) & (host_name.locale == locale),
        )
        .join(
            attachment_variant,
            attachment_variant.id == HardwareFitEvidence.attachment_variant_id,
        )
        .join(
            attachment_product, attachment_product.id == attachment_variant.product_id
        )
        .outerjoin(
            attachment_name,
            (attachment_name.product_id == attachment_product.id)
            & (attachment_name.locale == locale),
        )
    )
    if status == "active":
        query = query.where(HardwareFitEvidence.withdrawn_at.is_(None))
    elif status == "withdrawn":
        query = query.where(HardwareFitEvidence.withdrawn_at.is_not(None))
    if interface is not None:
        query = query.where(HardwareFitEvidence.interface == interface)
    if search is not None and (term := search.strip()):
        query = query.where(
            or_(
                host_variant.sku.icontains(term, autoescape=True),
                attachment_variant.sku.icontains(term, autoescape=True),
                host_product.slug.icontains(term, autoescape=True),
                attachment_product.slug.icontains(term, autoescape=True),
                HardwareFitEvidence.host_lot.icontains(term, autoescape=True),
                HardwareFitEvidence.attachment_lot.icontains(term, autoescape=True),
            )
        )
    rows = list(
        db.execute(
            query.order_by(
                HardwareFitEvidence.withdrawn_at.is_not(None),
                HardwareFitEvidence.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    )
    ids = [evidence.id for evidence, *_ in rows]
    pins = [str(evidence_id) for evidence_id in ids]
    counts: dict[str, int] = {}
    reasons: dict[int, str] = {}
    if ids:
        for pin, count in db.execute(
            select(Booking.fit_pin, func.count(func.distinct(Order.id)))
            .join(Order, Order.id == Booking.order_id)
            .where(
                Booking.fit_pin.in_(pins),
                Order.state.in_(("pending", "checking", "kept")),
            )
            .group_by(Booking.fit_pin)
        ):
            if pin is not None:
                counts[pin] = int(count)
        for evidence_id, reason in db.execute(
            select(FitNotice.evidence_id, FitNotice.reason)
            .where(FitNotice.evidence_id.in_(ids))
            .order_by(FitNotice.withdrawn_at.asc(), FitNotice.booking_id.asc())
        ):
            reasons[evidence_id] = reason
    result: list[FitEvidenceView] = []
    for (
        evidence,
        h_var,
        h_prod,
        h_label,
        a_var,
        a_prod,
        a_label,
    ) in rows:
        decision = evaluate(evidence)
        result.append(
            FitEvidenceView(
                id=evidence.id,
                interface=evidence.interface,
                host_variant_id=evidence.host_variant_id,
                host_sku=h_var.sku,
                host_product_slug=h_prod.slug,
                host_name=h_label or h_prod.slug,
                host_revision=evidence.host_revision,
                host_current_revision=h_var.revision,
                host_lot=evidence.host_lot,
                attachment_variant_id=evidence.attachment_variant_id,
                attachment_sku=a_var.sku,
                attachment_product_slug=a_prod.slug,
                attachment_name=a_label or a_prod.slug,
                attachment_revision=evidence.attachment_revision,
                attachment_current_revision=a_var.revision,
                attachment_lot=evidence.attachment_lot,
                verdict=decision.result,
                verdict_reason=decision.reason,
                evidence=evidence.evidence,
                withdrawn_at=evidence.withdrawn_at,
                withdrawal_reason=reasons.get(evidence.id),
                affected_order_count=counts.get(str(evidence.id), 0),
            )
        )
    return result


@router.post("/admin/fit-rules/{evidence_id}/withdraw", dependencies=mutation)
def withdraw_fit(
    evidence_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    data: Withdrawal,
    request: Request,
    response: Response,
    db: Database,
) -> WithdrawalView:
    response.headers["Cache-Control"] = "no-store"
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
