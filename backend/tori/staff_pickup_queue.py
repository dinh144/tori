from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Request, Response
from pydantic import BaseModel
from sqlalchemy import and_, case, func, or_, select

from tori.db import Database
from tori.fulfilment import pickup_open, require_store, staff_user
from tori.models import (
    Appointment,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    Store,
    Transfer,
)
from tori.orders import expire_due
from tori.rates import database_time, local_time

router = APIRouter()
QueueStep = Literal["pick", "dispatch", "receive", "waiting_transfer", "collect"]


class PickupQueueItem(BaseModel):
    order_id: UUID
    customer_name: str | None
    step: QueueStep
    state: str
    due_at: datetime | None
    sku: str
    name: str
    quantity: int
    # Cash still to be taken at the counter, and when the order lapses.
    unpaid_vnd: int | None
    pay_by: datetime | None


class PickupQueue(BaseModel):
    day: date
    items: list[PickupQueueItem]


@router.get("/pickup-queue/{store_id}")
def pickup_queue(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    request: Request,
    response: Response,
    db: Database,
) -> PickupQueue:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
    expire_due(db.get_bind(), cash_only=True)
    with db.begin():
        require_store(staff_user(request, db), store_id)
        if db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        now = database_time(db)
        day = now.astimezone(local_time).date()
        tomorrow = datetime.combine(day + timedelta(days=1), time.min, local_time)
        handover = and_(
            PickupSlot.starts_at < tomorrow, OrderUnit.pickup_store_id == store_id
        )
        dispatch = and_(
            Transfer.source_store_id == store_id, Transfer.status == "allocated"
        )
        inbound = and_(
            Transfer.destination_store_id == store_id,
            Transfer.status.in_(("allocated", "in_transit")),
        )
        deferred_receipt = and_(
            inbound,
            Transfer.status == "in_transit",
            OrderUnit.disposition == "awaiting_receipt",
        )
        pick = and_(
            OrderUnit.pickup_store_id == store_id,
            or_(OrderUnit.transfer_id.is_(None), Transfer.status == "arrived"),
            Appointment.order_id.is_(None),
        )
        step = case(
            (handover, "collect"),
            (dispatch, "dispatch"),
            (and_(inbound, Transfer.status == "in_transit"), "receive"),
            (inbound, "waiting_transfer"),
            else_="pick",
        )
        announced = (
            select(OrderHistory.id)
            .where(OrderHistory.order_id == Order.id, OrderHistory.operation == "ready")
            .exists()
        )
        state = case(
            (and_(handover, announced), "ready_to_collect"),
            (handover, Appointment.state),
            (deferred_receipt, OrderUnit.disposition),
            (or_(dispatch, inbound), Transfer.status),
            else_=OrderUnit.disposition,
        )
        due = case((handover, PickupSlot.starts_at))
        unpaid = Payment.state.in_(("cash_due", "deposit_paid"))
        unpaid_vnd = case(
            (
                Payment.state == "deposit_paid",
                Order.total_minor - Payment.expected_minor,
            ),
            (unpaid, Payment.expected_minor),
        )
        pay_by = case((unpaid, Order.deadline))
        customer = Order.snapshot["contact"]["name"].astext
        rows = db.execute(
            select(
                Order.id,
                customer,
                step,
                state,
                due,
                OrderLine.sku,
                OrderLine.name,
                func.count(OrderUnit.id),
                unpaid_vnd,
                pay_by,
            )
            .join(Payment, Payment.order_id == Order.id)
            .join(OrderLine, OrderLine.order_id == Order.id)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .outerjoin(Transfer, Transfer.id == OrderUnit.transfer_id)
            .outerjoin(
                Appointment,
                and_(Appointment.order_id == Order.id, Appointment.state != "released"),
            )
            .outerjoin(
                PickupSlot,
                and_(
                    PickupSlot.id == Appointment.slot_id,
                    PickupSlot.store_id == store_id,
                    Appointment.state == "booked",
                ),
            )
            .where(
                Order.state == "kept",
                or_(
                    deferred_receipt,
                    and_(
                        OrderUnit.disposition == "active",
                        or_(handover, dispatch, inbound, pick),
                    ),
                ),
            )
            .group_by(
                Order.id,
                step,
                state,
                due,
                OrderLine.sku,
                OrderLine.name,
                unpaid_vnd,
                pay_by,
            )
            .order_by(due.asc().nulls_last(), Order.id, step, OrderLine.sku)
        )
        items = []
        open_pickups: dict[UUID, bool] = {}
        for (
            order_id,
            name,
            stage,
            status,
            due_at,
            sku,
            goods,
            quantity,
            amount,
            deadline,
        ) in rows:
            if status == "ready_to_collect":
                if order_id not in open_pickups:
                    open_pickups[order_id] = pickup_open(
                        db, db.get_one(Order, order_id), now
                    )
                if not open_pickups[order_id]:
                    status = "booked"
            items.append(
                PickupQueueItem(
                    order_id=order_id,
                    customer_name=name,
                    step=stage,
                    state=status,
                    due_at=due_at,
                    sku=sku,
                    name=goods,
                    quantity=quantity,
                    unpaid_vnd=amount,
                    pay_by=deadline,
                )
            )
        return PickupQueue(day=day, items=items)
