import hashlib
from datetime import datetime
from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tori.admin_audit import AuditAction, audit_change, changed
from tori.checkout import QuoteView, conflict
from tori.db import Database
from tori.fulfilment import (
    AftercareView,
    ReturnClaimView,
    ReturnUnitView,
    asked_at_desk,
    mutation,
    owner_order,
    pickup_store,
    record,
    require_store,
    staff_order,
    staff_user,
)
from tori.models import (
    Appointment,
    Booking,
    BookingUnit,
    CaptureDecision,
    Order,
    OrderAction,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    Product,
    Refund,
    RefundUnit,
    ReturnClaim,
    ReturnPhoto,
    Shipment,
    TradeIn,
    Transfer,
    Variant,
)
from tori.orders import (
    IdempotencyKey,
    card_hold_until,
    lock_units,
    locked_order,
    queue,
    restore_stock,
)
from tori.rates import database_time, return_cutoff
from tori.size_exchange import (
    chosen_variant,
    exchange_choices,
    exchange_views,
    hand_over,
    release_exchange,
    reserve_exchange,
)
from tori.workshop import booking_names, has_dependent_work

router = APIRouter()


class CancelRequest(BaseModel):
    revision: int = Field(gt=0)
    shipment_ids: list[UUID] = Field(default_factory=list, max_length=2)
    pending_card: bool = False


ReturnIssue = Literal["change_of_mind", "faulty", "wrong", "wrong_fit"]
active_claim_statuses = ("requested", "approved", "received", "completed")


class ReturnRequest(BaseModel):
    unit_ids: list[UUID] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)
    issue: ReturnIssue | None = None
    revision: int | None = Field(default=None, gt=0)
    photo_ids: list[UUID] | None = Field(default=None, max_length=3)
    exchange_sku: str | None = Field(default=None, min_length=1, max_length=128)


class ClaimUpdate(BaseModel):
    action: Literal[
        "approve",
        "approve_as_return",
        "reject",
        "receive",
        "exchange",
        "settle",
        "settle_ineligible",
    ]
    condition: Literal["saleable", "damaged"] | None = None
    verified_issue: (
        Literal["unused", "faulty", "wrong", "wrong_fit", "ineligible"] | None
    ) = None
    reason: str = Field(min_length=1, max_length=1000)


def action_digest(action: str, data: BaseModel) -> str:
    # A key from before this field was added still finds its answer.
    excluded = (
        {"trade_in_confirmed"}
        if getattr(data, "trade_in_confirmed", None) is False
        else set()
    )
    if isinstance(data, ReturnRequest):
        excluded = {
            field
            for field in ("issue", "revision", "photo_ids", "exchange_sku")
            if getattr(data, field) is None
        }
    elif isinstance(data, CancelRequest) and not data.pending_card:
        excluded.add("pending_card")
    elif getattr(data, "photo_ids", ...) is None:
        excluded.add("photo_ids")
    return hashlib.sha256(
        (action + data.model_dump_json(exclude=excluded)).encode()
    ).hexdigest()


def replay(
    db: Session, order: Order, key: str, digest: str
) -> dict[str, object] | None:
    action = db.get(OrderAction, (order.id, key))
    if action is None:
        return None
    if action.digest != digest:
        raise conflict("idempotency_conflict")
    return action.response


def locked_claim(db: Session, order: Order, claim_id: UUID) -> ReturnClaim:
    claim = db.get(ReturnClaim, claim_id, with_for_update=True)
    if claim is None or claim.order_id != order.id:
        raise HTTPException(404, detail={"code": "return_not_found"})
    return claim


def capture_for_refund(db: Session, order: Order) -> CaptureDecision | None:
    """The payment that refunds use first: of a deposit order the one by card."""
    db.get(Payment, order.id, with_for_update=True)
    return db.scalar(
        select(CaptureDecision)
        .where(CaptureDecision.order_id == order.id, CaptureDecision.outcome == "sale")
        .order_by(CaptureDecision.source.desc())
        .limit(1)
        .with_for_update()
    )


def refund_deposit(
    db: Session, order: Order, payment: Payment, operation: str, units: list[OrderUnit]
) -> Refund | None:
    """Close the payment of an order nobody collected: the whole deposit goes back."""
    payment.state = "void"
    return reserve_refund(
        db,
        order,
        capture_for_refund(db, order),
        f"{order.id}:{operation}",
        units,
        at_most=payment.expected_minor,
    )


def reserve_refund(
    db: Session,
    order: Order,
    capture: CaptureDecision | None,
    operation: str,
    units: list[OrderUnit],
    delivery_fee: int = 0,
    *,
    service_amount: int = 0,
    booking_id: UUID | None = None,
    at_most: int | None = None,
) -> Refund | None:
    """Reserve what goes back, from the given payment first, then from the other one.

    Returns the first refund; what the given payment cannot cover is a second one.
    """
    amount = sum(unit.net_minor for unit in units) + delivery_fee + service_amount
    if at_most is not None:
        amount = min(amount, at_most)
    if amount == 0:
        return None
    if capture is None:
        raise conflict("payment_not_captured")
    parts: list[tuple[CaptureDecision, int]] = []
    left = amount
    others = db.scalars(
        select(CaptureDecision)
        .where(
            CaptureDecision.order_id == order.id,
            CaptureDecision.outcome == "sale",
            CaptureDecision.settlement_key != capture.settlement_key,
        )
        .with_for_update()
    ).all()
    for source in (capture, *others):
        reserved = (
            db.scalar(
                select(func.sum(Refund.amount_minor)).where(
                    Refund.settlement_key == source.settlement_key
                )
            )
            or 0
        )
        part = min(left, source.amount_minor - reserved)
        if part > 0:
            parts.append((source, part))
            left -= part
    if left:
        raise conflict("refund_balance_unavailable")
    refunds = []
    owed = {unit.id: unit.net_minor for unit in units}
    for index, (source, part) in enumerate(parts):
        refund = Refund(
            order_id=order.id,
            settlement_key=source.settlement_key,
            amount_minor=part,
            operation=f"{operation}:rest" if index else operation,
            includes_delivery_fee=delivery_fee > 0 and not index,
            booking_id=booking_id,
            status={"cash": "cash_due", "bank": "needs_review"}.get(
                source.source, "due"
            ),
            # Nothing sends money back to a bank account: staff do it by hand.
            review_reason="bank_refund" if source.source == "bank" else None,
        )
        refunds.append(refund)
        db.add(refund)
        db.flush()
        for unit in units:
            share = min(owed[unit.id], part)
            if share:
                owed[unit.id] -= share
                part -= share
                db.add(
                    RefundUnit(
                        unit_id=unit.id,
                        refund_id=refund.id,
                        amount_minor=None if share == unit.net_minor else share,
                    )
                )
    return refunds[0]


def lock_fulfilments(
    db: Session, order: Order
) -> tuple[list[Shipment], list[Transfer]]:
    shipments = list(
        db.scalars(
            select(Shipment)
            .where(Shipment.order_id == order.id)
            .order_by(Shipment.id)
            .with_for_update()
        )
    )
    transfers = list(
        db.scalars(
            select(Transfer)
            .where(Transfer.order_id == order.id)
            .order_by(Transfer.id)
            .with_for_update()
        )
    )
    return shipments, transfers


def shipment_cancellable(shipment: Shipment) -> bool:
    return shipment.shipped_at is None and shipment.status == "preparing"


def pickup_cancellable(units: list[OrderUnit], appointment: Appointment | None) -> bool:
    return (
        bool(units)
        and (appointment is None or appointment.state != "collected")
        and all(unit.disposition == "active" for unit in units)
    )


def cancel_visits(
    db: Session,
    order: Order,
    capture: CaptureDecision | None,
    actor: UUID,
    now: datetime,
) -> int:
    """Cancel the visits never checked in, also late ones, and reserve their refund."""
    amount = 0
    for booking in db.scalars(
        select(Booking)
        .where(Booking.order_id == order.id)
        .order_by(Booking.id)
        .with_for_update()
    ).all():
        if booking.state != "booked":
            continue
        booking.state = "cancelled_by_shop"
        booking.revision += 1
        reserve_refund(
            db,
            order,
            capture,
            f"booking:{booking.id}:cancel",
            [],
            service_amount=booking.net_minor,
            booking_id=booking.id,
        )
        amount += booking.net_minor
        operation = f"booking:{booking.id}:cancel:{booking.revision}"
        record(db, order, operation, actor, now)
        audit_change(
            db,
            actor,
            "booking.action",
            subject_id=booking.id,
            store_id=booking.store_id,
            order_id=order.id,
            target=booking_names(db, booking),
            changes={"state": ["booked", booking.state]},
        )
    return amount


def cancel_goods(
    db: Session,
    order: Order,
    shipment_ids: list[UUID],
    actor: UUID,
    key: str,
    digest: str,
    *,
    details: dict[str, str | int] | None = None,
    ended_credit: TradeIn | None = None,
    end_visits: bool = False,
) -> dict[str, object]:
    """Release the goods and reserve the refund. The caller holds the order lock.

    A visit that needs the goods stops this, unless end_visits cancels those not checked in.
    """
    payment = db.get(Payment, order.id, with_for_update=True)
    unpaid_cash = payment is not None and payment.state == "cash_due"
    capture = None if unpaid_cash else capture_for_refund(db, order)
    shipments, transfers = lock_fulfilments(db, order)
    units = lock_units(db, order)
    appointment = db.get(Appointment, order.id, with_for_update=True)
    selected = set(shipment_ids)
    fee = 0
    if shipments:
        chosen = [shipment for shipment in shipments if shipment.id in selected]
        if (
            not chosen
            or len(chosen) != len(shipment_ids)
            or any(not shipment_cancellable(shipment) for shipment in chosen)
        ):
            raise conflict("shipment_not_cancellable", revision=order.revision)
        units = [
            (unit, variant) for unit, variant in units if unit.shipment_id in selected
        ]
        for shipment in chosen:
            shipment.status = "cancelled"
        if all(
            shipment.status == "cancelled" and shipment.shipped_at is None
            for shipment in shipments
        ):
            fee = QuoteView.model_validate(order.snapshot["quote"]).fee_minor
    elif selected or not pickup_cancellable([unit for unit, _ in units], appointment):
        raise conflict("pickup_not_cancellable", revision=order.revision)
    now = database_time(db)
    visit_refund = 0
    if end_visits:
        visit_refund = cancel_visits(db, order, capture, actor, now)
    elif has_dependent_work(db, {unit.id for unit, _ in units}):
        raise conflict("goods_needed_by_booking")
    transfer_by_id = {transfer.id: transfer for transfer in transfers}
    restored: list[tuple[OrderUnit, int, int]] = []
    for unit, variant in units:
        transfer = transfer_by_id.get(unit.transfer_id) if unit.transfer_id else None
        if transfer is not None and transfer.status == "in_transit":
            unit.disposition = "awaiting_receipt"
        else:
            store = (
                transfer.destination_store_id
                if transfer is not None and transfer.status == "arrived"
                else unit.source_store_id
            )
            restored.append((unit, variant, store))
    operation = f"cancel:{order.revision}"
    goods = [unit for unit, _ in units]
    refund = None
    if payment is not None and payment.state == "deposit_paid":
        refund = refund_deposit(db, order, payment, operation, goods)
        order.state = "closed"
    elif not unpaid_cash:
        refund = reserve_refund(
            db, order, capture, f"{order.id}:{operation}", goods, fee
        )
    restore_stock(db, order, operation, restored)
    for transfer in transfers:
        if transfer.status == "allocated":
            transfer.status = "cancelled"
    if appointment is not None and appointment.state == "booked":
        db.get(PickupSlot, appointment.slot_id, with_for_update=True)
        appointment.state = "released"
    if unpaid_cash:
        assert payment is not None
        payment.state = "void"
        order.state = "closed"
    if ended_credit is not None:
        # Before record, which gives a credit back that the order still holds.
        assert details is not None
        ended_credit.status, ended_credit.note = "declined", str(details["reason"])
        ended_credit.credit_vnd = ended_credit.order_id = None
        ended_credit.proposed_vnd = ended_credit.proposed_note = None
        ended_credit.proposed_by = None
        ended_credit.expires_at, ended_credit.updated_at = None, now
        ended_credit.revision += 1
    record(db, order, operation, actor, now, details=details)
    result: dict[str, object] = {
        "revision": order.revision,
        "refund_minor": (refund.amount_minor if refund else 0) + visit_refund,
        "refund_pending": refund is not None or visit_refund > 0,
    }
    db.add(OrderAction(order_id=order.id, key=key, digest=digest, response=result))
    return result


def cancel_order(
    order_id: UUID,
    data: CancelRequest,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        digest = action_digest("cancel", data)
        key = f"customer:{key}"
        prior = replay(db, order, key, digest)
        if prior is not None:
            return prior
        if order.revision != data.revision:
            raise conflict("order_changed", revision=order.revision)
        if data.pending_card:
            payment = db.get(Payment, order.id, with_for_update=True)
            now = database_time(db)
            held_until = card_hold_until(order, payment)
            if not data.shipment_ids and held_until is not None and now < held_until:
                # Fence payment resumption. Only the payment worker releases the hold.
                order.state = "checking"
                order.abandoned = True
                order.revision += 1
                queue(db, order, "expire_session")
                db.add(
                    OrderHistory(
                        order_id=order.id,
                        operation="cancel_card_hold",
                        actor_id=order.principal,
                        recorded_at=now,
                    )
                )
                result: dict[str, object] = {"revision": order.revision}
                db.add(
                    OrderAction(
                        order_id=order.id, key=key, digest=digest, response=result
                    )
                )
                return result
            raise conflict("order_changed", revision=order.revision)
        if order.state != "kept":
            raise conflict("order_not_accepted")
        return cancel_goods(db, order, data.shipment_ids, order.principal, key, digest)


router.add_api_route(
    "/orders/{order_id}/cancel", cancel_order, methods=["POST"], dependencies=mutation
)


class RevisionRequest(BaseModel):
    revision: int = Field(gt=0)


@router.post("/orders/{order_id}/shipments/{shipment_id}/cancel", dependencies=mutation)
def cancel_shipment(
    order_id: UUID,
    shipment_id: UUID,
    data: RevisionRequest,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return cancel_order(
        order_id,
        CancelRequest(revision=data.revision, shipment_ids=[shipment_id]),
        request,
        response,
        db,
        key,
    )


def fitted_with_terms(db: Session, ids: set[UUID]) -> set[UUID]:
    return set(
        db.scalars(
            select(BookingUnit.unit_id)
            .join(Booking, Booking.id == BookingUnit.booking_id)
            .join(OrderUnit, OrderUnit.id == BookingUnit.unit_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(
                BookingUnit.unit_id.in_(ids),
                Product.kind == "accessory",
                BookingUnit.fitted,
                Booking.policy.has_key("fitted_return_terms"),
            )
        )
    )


def received_units(
    db: Session, order: Order, shipments: list[Shipment], units: list[OrderUnit]
) -> dict[UUID, datetime]:
    delivered = {shipment.id: shipment.delivered_at for shipment in shipments}
    collected = (
        db.scalar(
            select(OrderHistory.recorded_at).where(
                OrderHistory.order_id == order.id, OrderHistory.operation == "collect"
            )
        )
        if any(unit.shipment_id is None for unit in units)
        else None
    )
    return {
        unit.id: received
        for unit in units
        if (
            received := delivered.get(unit.shipment_id)
            if unit.shipment_id is not None
            else collected
        )
        is not None
    }


def claim_photos(db: Session, order_id: UUID) -> dict[UUID | None, list[UUID]]:
    photos: dict[UUID | None, list[UUID]] = {}
    for claim_id, photo_id in db.execute(
        select(ReturnPhoto.claim_id, ReturnPhoto.id)
        .where(ReturnPhoto.order_id == order_id, ReturnPhoto.claim_id.is_not(None))
        .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
    ):
        photos.setdefault(claim_id, []).append(photo_id)
    return photos


def free_photos(db: Session, order: Order, ids: list[UUID]) -> list[ReturnPhoto]:
    """Photos of this order that no request has used yet, locked against their removal."""
    photos = list(
        db.scalars(
            select(ReturnPhoto)
            .where(
                ReturnPhoto.id.in_(ids),
                ReturnPhoto.order_id == order.id,
                ReturnPhoto.claim_id.is_(None),
                ReturnPhoto.warranty_id.is_(None),
                ReturnPhoto.content.is_not(None),
            )
            .order_by(ReturnPhoto.id)
            .with_for_update()
        )
    )
    if len(photos) != len(ids):
        raise conflict("photos_unavailable")
    return photos


def aftercare_view(
    db: Session,
    order: Order,
    shipments: list[Shipment],
    units: list[OrderUnit],
    appointment: Appointment | None,
    now: datetime,
) -> AftercareView:
    if order.state != "kept":
        return AftercareView()
    claims = list(
        db.scalars(
            select(ReturnClaim)
            .where(ReturnClaim.order_id == order.id)
            .order_by(ReturnClaim.requested_at, ReturnClaim.id)
        )
    )
    claimed = {
        claim.unit_id for claim in claims if claim.status in active_claim_statuses
    }
    received = received_units(db, order, shipments, units)
    cutoffs = {
        unit.id: return_cutoff(received[unit.id])
        for unit in units
        if unit.disposition == "active"
        and unit.id in received
        and unit.id not in claimed
    }
    fitted = fitted_with_terms(db, set(cutoffs)) if cutoffs else set()
    voluntary = {
        unit_id
        for unit_id, cutoff in cutoffs.items()
        if now < cutoff and unit_id not in fitted
    }
    choices = exchange_choices(db, order, voluntary) if voluntary else {}
    photos = claim_photos(db, order.id) if claims else {}
    exchanges = exchange_views(db, order.id) if claims else {}
    return AftercareView(
        cancel_pickup=not shipments
        and pickup_cancellable(units, appointment)
        and not has_dependent_work(db, {unit.id for unit in units}),
        cancel_shipment_ids=[
            shipment.id
            for shipment in shipments
            if shipment_cancellable(shipment)
            and not has_dependent_work(
                db, {unit.id for unit in units if unit.shipment_id == shipment.id}
            )
        ],
        return_units=[
            ReturnUnitView(
                unit_id=unit_id,
                cutoff_at=cutoff,
                change_of_mind=unit_id in voluntary,
                exchange=list(choices.get(unit_id, {}).values()),
            )
            for unit_id, cutoff in cutoffs.items()
        ],
        return_claims=[
            ReturnClaimView(
                id=claim.id,
                unit_id=claim.unit_id,
                status=claim.status,
                requested_at=claim.requested_at,
                photos=photos.get(claim.id, []),
                exchange=exchanges.get(claim.id),
            )
            for claim in claims
        ],
    )


def open_returns(
    db: Session, order: Order, data: ReturnRequest, key: str, digest: str, actor: UUID
) -> dict[str, object]:
    """The caller holds the order and knows that `actor` may ask for it."""
    prior = replay(db, order, key, digest)
    if prior is not None:
        return prior
    if data.revision is not None and order.revision != data.revision:
        raise conflict("order_changed", revision=order.revision)
    shipments, _ = lock_fulfilments(db, order)
    ids = set(data.unit_ids)
    units = [unit for unit, _ in lock_units(db, order) if unit.id in ids]
    if order.state != "kept" or len(units) != len(data.unit_ids):
        raise conflict("units_not_returnable")
    existing = db.scalar(
        select(ReturnClaim.id)
        .where(
            ReturnClaim.unit_id.in_(ids),
            ReturnClaim.status.in_(active_claim_statuses),
        )
        .limit(1)
    )
    if existing is not None:
        raise conflict("return_already_requested")
    photos: list[ReturnPhoto] = []
    if data.photo_ids:
        if data.issue != "faulty" or len(units) != 1:
            raise HTTPException(422, detail={"code": "photos_need_one_faulty_unit"})
        photos = free_photos(db, order, data.photo_ids)
    if data.exchange_sku is not None and (
        data.issue != "change_of_mind" or len(units) != 1
    ):
        raise HTTPException(422, detail={"code": "exchange_needs_one_unit"})
    now = database_time(db)
    claims = []
    voluntary = data.issue in (None, "change_of_mind")
    if data.issue == "change_of_mind" and fitted_with_terms(db, ids):
        raise conflict("fitted_change_of_mind_unavailable")
    receipts = received_units(db, order, shipments, units)
    for unit in units:
        received = receipts.get(unit.id)
        if (
            unit.disposition != "active"
            or received is None
            or (voluntary and now >= return_cutoff(received))
        ):
            raise conflict("return_window_unavailable")
        claims.append(
            ReturnClaim(
                unit_id=unit.id,
                order_id=order.id,
                status="requested",
                reason=data.reason,
                issue=data.issue,
                requested_at=now,
                cutoff_at=return_cutoff(received),
            )
        )
    if data.exchange_sku is not None:
        claims[0].exchange_variant_id = chosen_variant(
            db, order, units[0], data.exchange_sku
        )
    db.add_all(claims)
    db.flush()
    for photo in photos:
        photo.claim_id = claims[0].id
    result: dict[str, object] = {"claim_ids": [str(claim.id) for claim in claims]}
    db.add(OrderAction(order_id=order.id, key=key, digest=digest, response=result))
    record(db, order, f"returns:{claims[0].id}", actor, now)
    return result


@router.post("/orders/{order_id}/returns", status_code=201, dependencies=mutation)
def request_returns(
    order_id: UUID,
    data: ReturnRequest,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        digest = action_digest("return", data)
        return open_returns(db, order, data, f"customer:{key}", digest, order.principal)


@router.post("/admin/orders/{order_id}/returns", status_code=201, dependencies=mutation)
def request_returns_at_desk(
    order_id: UUID,
    data: ReturnRequest,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        asked_at_desk(db, actor, order)
        digest = action_digest(f"return:{actor.id}", data)
        prior = replay(db, order, f"desk:{key}", digest)
        if prior is not None:
            return prior
        result = open_returns(db, order, data, f"desk:{key}", digest, actor.id)
        for claim_id in cast(list[str], result["claim_ids"]):
            claim = db.get_one(ReturnClaim, UUID(claim_id))
            unit = db.get_one(OrderUnit, claim.unit_id)
            audit_change(
                db,
                actor.id,
                "return.requested",
                subject_id=claim_id,
                store_id=unit.pickup_store_id,
                order_id=order.id,
                target=db.get_one(OrderLine, unit.line_id).name,
                changes={"state": ["requested"]},
            )
        return result


@router.post("/orders/{order_id}/returns/{claim_id}/withdraw", dependencies=mutation)
def withdraw_return(
    order_id: UUID,
    claim_id: UUID,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        digest = hashlib.sha256(f"withdraw:{claim_id}".encode()).hexdigest()
        key = f"customer:{key}"
        prior = replay(db, order, key, digest)
        if prior is not None:
            return prior
        claim = locked_claim(db, order, claim_id)
        # Receipt and inspection are one step, so from there on the shop has the goods.
        if claim.status not in ("requested", "approved"):
            raise conflict("return_transition_unavailable")
        operation = f"return:withdraw:{claim.id}"
        if claim.exchange_lot is not None:
            release_exchange(db, order, claim, operation)
        claim.status = "withdrawn"
        record(db, order, operation, order.principal, database_time(db))
        result: dict[str, object] = {"status": claim.status}
        db.add(OrderAction(order_id=order.id, key=key, digest=digest, response=result))
        return result


def unused_return_ineligible(db: Session, claim: ReturnClaim) -> bool:
    return claim.verified_issue == "unused" and (
        claim.requested_at >= claim.cutoff_at
        or bool(fitted_with_terms(db, {claim.unit_id}))
    )


@router.post("/admin/orders/{order_id}/returns/{claim_id}", dependencies=mutation)
def update_claim(
    order_id: UUID,
    claim_id: UUID,
    data: ClaimUpdate,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    from tori.after_sale import end_first_visit  # it imports this module

    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(
            request, db, admin_only=data.action not in ("receive", "exchange")
        )
        order = locked_order(db, order_id)
        if order is None:
            raise HTTPException(404, detail={"code": "order_not_found"})
        capture = capture_for_refund(db, order)
        lock_fulfilments(db, order)
        claim = locked_claim(db, order, claim_id)
        selected = next(
            (
                (unit, variant)
                for unit, variant in lock_units(db, order)
                if unit.id == claim.unit_id
            ),
            None,
        )
        assert selected is not None
        unit, variant = selected
        store = (
            pickup_store(order) if unit.shipment_id is None else unit.source_store_id
        )
        assert store is not None
        require_store(actor, store)
        scoped_key = f"staff:{key}"
        digest = action_digest(f"{actor.id}:{claim_id}", data)
        prior = replay(db, order, scoped_key, digest)
        if prior is not None:
            return prior
        expected, next_status = {
            "approve": ("requested", "approved"),
            "approve_as_return": ("requested", "approved"),
            "reject": ("requested", "rejected"),
            "receive": ("approved", "received"),
            "exchange": ("received", "exchanged"),
            "settle": ("received", "completed"),
            "settle_ineligible": ("received", "rejected"),
        }[data.action]
        if (
            claim.status != expected
            or (data.action == "exchange" and claim.exchange_lot is None)
            or (
                data.action == "approve_as_return" and claim.exchange_variant_id is None
            )
        ):
            raise conflict("return_transition_unavailable")
        operation = f"return:{data.action}:{claim.id}"
        before = claim.status
        amount = 0
        details: dict[str, str | int] | None = None
        now = database_time(db)
        if data.action == "approve" and claim.exchange_variant_id is not None:
            reserve_exchange(db, order, claim, unit, operation, now)
        if data.action == "receive":
            if data.condition is None:
                raise HTTPException(422, detail={"code": "condition_required"})
            if data.verified_issue is None:
                raise HTTPException(422, detail={"code": "verified_issue_required"})
            claim.condition = data.condition
            claim.verified_issue = data.verified_issue
            claim.inspection_reason = data.reason
            if claim.exchange_lot is not None:
                assert claim.exchange_expires_at is not None
                if (
                    claim.exchange_expires_at > now
                    and data.condition == "saleable"
                    and data.verified_issue == "unused"
                    and not fitted_with_terms(db, {unit.id})
                ):
                    # The goods are here, so the new item waits for the hand-over.
                    claim.exchange_expires_at = None
                else:
                    release_exchange(db, order, claim, operation)
        if data.action == "exchange":
            details = hand_over(db, order, claim, unit, operation)
        settling = data.action in ("settle", "settle_ineligible")
        if data.action == "settle_ineligible" and not unused_return_ineligible(
            db, claim
        ):
            raise conflict("return_transition_unavailable")
        if settling and claim.exchange_lot is not None:
            release_exchange(db, order, claim, operation)
        if settling and (
            claim.verified_issue == "ineligible" or data.action == "settle_ineligible"
        ):
            next_status = "rejected"
            unit.disposition = "quarantined"
        elif settling:
            if unused_return_ineligible(db, claim):
                raise conflict("voluntary_return_unavailable")
            if unit.disposition != "active":
                raise conflict("return_transition_unavailable")
            reserve_refund(db, order, capture, f"{order.id}:{operation}", [unit])
            amount = unit.net_minor
            if claim.condition == "saleable":
                restore_stock(
                    db, order, operation, [(unit, variant, store)], inspected=True
                )
            else:
                unit.disposition = "quarantined"
        if settling:
            end_first_visit(db, order, unit, actor.id, now)
        claim.status = next_status
        if data.action in ("reject", "settle_ineligible"):
            claim.inspection_reason = data.reason
        record(
            db,
            order,
            operation,
            actor.id,
            now,
            details={**(details or {}), "reason": data.reason},
        )
        result: dict[str, object] = {"status": next_status}
        if actor.role == "admin":
            result["refund_minor"] = amount
        audit_change(
            db,
            actor.id,
            cast(AuditAction, f"return.{next_status}"),
            subject_id=claim.id,
            store_id=store,
            order_id=order.id,
            target=db.get_one(OrderLine, unit.line_id).name,
            changes=changed({"state": before}, {"state": next_status}),
            reason_ref=f"order:{operation}",
        )
        db.add(
            OrderAction(
                order_id=order.id, key=scoped_key, digest=digest, response=result
            )
        )
        return result
