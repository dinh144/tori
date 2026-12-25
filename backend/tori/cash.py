from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from tori.admin_audit import audit_change
from tori.aftercare import action_digest, refund_deposit, replay
from tori.checkout import CashMethod, conflict
from tori.db import Database
from tori.fulfilment import (
    CashRefundView,
    complete_pickup,
    locked_shipment,
    mutation,
    pickup_store,
    record,
    require_accepted,
    require_store,
    staff_order,
    staff_user,
)
from tori.models import (
    Appointment,
    CaptureDecision,
    Order,
    OrderAction,
    Payment,
    PickupSlot,
    Refund,
    Shipment,
    TillShift,
)
from tori.orders import (
    CashPaymentView,
    IdempotencyKey,
    cash_view,
    lock_units,
    queue,
    restore_stock,
)
from tori.rates import database_time
from tori.trade_in_credit import require_old_bike

router = APIRouter(prefix="/admin/orders")


class CashAmount(BaseModel):
    amount_minor: int = Field(gt=0, strict=True)
    reference: str | None = Field(default=None, min_length=1, max_length=180)


class CashCollection(CashAmount):
    action: Literal["collect"]


class CashAbsence(BaseModel):
    action: Literal["absent"]
    # The count the staff screen showed: two people reporting one missed visit count once.
    failed_attempts: int = Field(ge=0, le=1, strict=True)
    reason: str = Field(min_length=1, max_length=500)


class CashRefusal(BaseModel):
    action: Literal["refuse"]
    reason: str = Field(min_length=1, max_length=500)


class CashReturn(BaseModel):
    action: Literal["return"]
    condition: Literal["saleable", "quarantine"]
    reason: str = Field(min_length=1, max_length=500)


class CashPickup(CashCollection):
    # The old bike is here and matches its quote.
    trade_in_confirmed: bool = False


PickupAction = Annotated[CashPickup | CashRefusal, Field(discriminator="action")]
DeliveryAction = Annotated[
    CashCollection | CashAbsence | CashRefusal | CashReturn,
    Field(discriminator="action"),
]


class CashActionView(BaseModel):
    cash: CashPaymentView
    revision: int
    recorded_at: datetime
    appointment_state: Literal["collected", "released"] | None = None
    shipment_status: Literal["shipped", "delivered", "returning", "returned"] | None = (
        None
    )
    failed_attempts: int | None = None


def hold_till(db: Database, store_id: int) -> TillShift | None:
    """The store's open shift, which nobody can count until this transaction ends.

    Taken before the time of the cash is read, so the cash belongs to this shift.
    """
    return db.scalar(
        select(TillShift)
        .where(TillShift.store_id == store_id, TillShift.closed_at.is_(None))
        .with_for_update(read=True)
    )


def cash_payment(db: Database, order: Order, method: CashMethod) -> Payment:
    payment = db.get(Payment, order.id, with_for_update=True)
    cash = cash_view(order, payment)
    if payment is None or cash is None or cash.method != method:
        raise conflict("cash_method_mismatch")
    return payment


def confirm_cash(db: Database, order: Order, payment: Payment, amount: int) -> None:
    cash = cash_view(order, payment)
    if cash is None or cash.amount_minor != amount:
        raise conflict("cash_amount_mismatch")
    payment.state = "cash_received"
    db.add(
        CaptureDecision(
            settlement_key=f"cash:{order.id}",
            source="cash",
            order_id=order.id,
            outcome="sale",
            amount_minor=amount,
        )
    )


def save_action(
    db: Database, order: Order, key: str, digest: str, result: BaseModel
) -> None:
    db.add(
        OrderAction(
            order_id=order.id,
            key=key,
            digest=digest,
            response=result.model_dump(mode="json"),
        )
    )


@router.post("/{order_id}/cash/pickup", dependencies=mutation)
def cash_pickup(
    order_id: UUID,
    data: PickupAction,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> CashActionView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        store = pickup_store(order)
        if store is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        require_store(actor, store)
        payment = cash_payment(db, order, "cash_pickup")
        action_key = f"cash:{key}"
        digest = action_digest(f"pickup:{actor.id}", data)
        prior = replay(db, order, action_key, digest)
        if prior is not None:
            return CashActionView.model_validate(prior)
        require_accepted(order)
        appointment = db.get(Appointment, order.id, with_for_update=True)
        if (
            appointment is None
            or appointment.state != "booked"
            or payment.state not in ("cash_due", "deposit_paid")
        ):
            raise conflict("pickup_not_ready")
        if isinstance(data, CashPickup):
            hold_till(db, store)
        now = database_time(db)
        if now >= order.deadline:
            raise conflict("cash_deadline_passed")
        details: dict[str, str | int] = {"store_id": store}
        if isinstance(data, CashPickup):
            require_old_bike(db, order, data.trade_in_confirmed)
            confirm_cash(db, order, payment, data.amount_minor)
            complete_pickup(db, order, appointment)
            operation = "collect"
            details["amount_minor"] = data.amount_minor
            if data.reference is not None:
                details["reference"] = data.reference
            appointment_state: Literal["collected", "released"] = "collected"
        else:
            operation = "cash:pickup_refused"
            details["reason"] = data.reason
            units = lock_units(db, order)
            restore_stock(
                db,
                order,
                operation,
                [(unit, variant, store) for unit, variant in units],
            )
            db.get(PickupSlot, appointment.slot_id, with_for_update=True)
            appointment.state = "released"
            appointment_state = "released"
            order.state = "closed"
            if payment.state == "deposit_paid":
                refund_deposit(
                    db, order, payment, operation, [unit for unit, _ in units]
                )
            payment.state = "void"
        record(db, order, operation, actor.id, now, details=details)
        cash = cash_view(order, payment)
        assert cash is not None
        result = CashActionView(
            cash=cash,
            revision=order.revision,
            recorded_at=now,
            appointment_state=appointment_state,
        )
        save_action(db, order, action_key, digest, result)
        audit_change(db, actor.id, "cash.pickup", subject_id=order.id)
        return result


@router.post("/{order_id}/shipments/{shipment_id}/cash", dependencies=mutation)
def cash_delivery(
    order_id: UUID,
    shipment_id: UUID,
    data: DeliveryAction,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> CashActionView:
    from tori.delivery_trips import last_trip, miss, settle  # it imports this module

    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        payment = cash_payment(db, order, "cash_delivery")
        action_key = f"cash:{key}"
        digest = action_digest(f"delivery:{actor.id}:{shipment_id}", data)
        prior = replay(db, order, action_key, digest)
        if prior is not None:
            return CashActionView.model_validate(prior)
        require_accepted(order)
        if isinstance(data, CashCollection):
            hold_till(db, shipment.store_id)
        now = database_time(db)
        details: dict[str, str | int] = {"store_id": shipment.store_id}
        shipment_status: Literal["shipped", "delivered", "returning", "returned"]
        if isinstance(data, CashReturn):
            if shipment.status != "returning" or payment.state != "void":
                raise conflict("cash_return_unavailable")
            operation = f"cash:return:{shipment.id}"
            details.update(reason=data.reason, condition=data.condition)
            items = [
                (unit, variant, shipment.store_id)
                for unit, variant in lock_units(db, order)
            ]
            if data.condition == "saleable":
                restore_stock(db, order, operation, items, inspected=True)
            else:
                for unit, _, _ in items:
                    unit.disposition = "quarantined"
            shipment_status = "returned"
            order.state = "closed"
        elif shipment.status != "shipped" or payment.state != "cash_due":
            raise conflict("shipment_not_deliverable")
        elif isinstance(data, CashCollection):
            confirm_cash(db, order, payment, data.amount_minor)
            operation = f"deliver:{shipment.id}"
            details["amount_minor"] = data.amount_minor
            if data.reference is not None:
                details["reference"] = data.reference
            shipment_status = "delivered"
            shipment.delivered_at = now
            queue(
                db,
                order,
                "notify_delivered",
                f":{shipment.id}",
                shipment_id=str(shipment.id),
            )
        else:
            if (
                isinstance(data, CashAbsence)
                and data.failed_attempts != shipment.cash_delivery_attempts
            ):
                raise conflict("delivery_attempt_recorded", revision=order.revision)
            trip = last_trip(db, shipment.id)
            if (
                isinstance(data, CashAbsence)
                and trip is not None
                and trip.failed_at is not None
            ):
                # Nobody has gone out again since the last missed visit.
                raise conflict("new_trip_required", revision=order.revision)
            shipment.cash_delivery_attempts += 1
            operation = (
                f"cash:{data.action}:{shipment.id}:{shipment.cash_delivery_attempts}"
            )
            details["reason"] = data.reason
            shipment_status = "shipped"
            # The simulated ride ends too, or the clock would take it to the door.
            if trip is not None and trip.failed_at is None:
                if isinstance(data, CashAbsence):
                    miss(trip, now, data.reason)
                else:
                    settle(trip, now)
                    trip.paused = True
            if data.action == "refuse" or shipment.cash_delivery_attempts == 2:
                shipment_status = "returning"
                payment.state = "void"
                for unit, _ in lock_units(db, order):
                    unit.disposition = "awaiting_receipt"
        shipment.status = shipment_status
        record(db, order, operation, actor.id, now, details=details)
        cash = cash_view(order, payment)
        assert cash is not None
        result = CashActionView(
            cash=cash,
            revision=order.revision,
            recorded_at=now,
            shipment_status=shipment_status,
            failed_attempts=shipment.cash_delivery_attempts,
        )
        save_action(db, order, action_key, digest, result)
        audit_change(db, actor.id, "cash.delivery", subject_id=order.id)
        return result


@router.post("/{order_id}/cash/refunds/{refund_id}/pay", dependencies=mutation)
def cash_refund(
    order_id: UUID,
    refund_id: UUID,
    data: CashAmount,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> CashRefundView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        order = staff_order(db, order_id)
        payment = db.get(Payment, order.id, with_for_update=True)
        refund = db.scalar(
            select(Refund)
            .where(
                Refund.id == refund_id,
                Refund.order_id == order.id,
                Refund.settlement_key == f"cash:{order.id}",
            )
            .with_for_update()
        )
        if payment is None or payment.state != "cash_received" or refund is None:
            raise HTTPException(404, detail={"code": "cash_refund_not_found"})
        action_key = f"cash:{key}"
        digest = action_digest(f"refund:{actor.id}:{refund_id}", data)
        prior = replay(db, order, action_key, digest)
        if prior is not None:
            return CashRefundView.model_validate(prior)
        if refund.status != "cash_due":
            raise conflict("cash_refund_not_due")
        if data.amount_minor != refund.amount_minor:
            raise conflict("cash_amount_mismatch")
        store = pickup_store(order) or db.scalar(
            select(Shipment.store_id).where(Shipment.order_id == order.id)
        )
        assert store is not None
        hold_till(db, store)
        details: dict[str, str | int] = {
            "store_id": store,
            "amount_minor": data.amount_minor,
        }
        if data.reference is not None:
            details["reference"] = data.reference
        refund.status = "succeeded"
        record(
            db,
            order,
            f"cash:refund:{refund.id}",
            actor.id,
            database_time(db),
            details=details,
        )
        result = CashRefundView.model_validate(refund)
        save_action(db, order, action_key, digest, result)
        audit_change(db, actor.id, "cash.refund", subject_id=order.id)
        return result
