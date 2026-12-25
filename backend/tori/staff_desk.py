import re
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import Subquery, Text, cast, func, or_, select, union_all
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from tori.accents import fold, folded
from tori.account_mail import is_demo_activity
from tori.aftercare import aftercare_view, claim_photos
from tori.db import Database
from tori.fulfilment import (
    BookingView,
    CashRefundView,
    ExchangeView,
    RefundView,
    ReturnUnitView,
    ShipmentView,
    TransferView,
    cancelled_orders,
    counter_sale,
    pickup_announced,
    require_announceable,
    require_store,
    staff_user,
)
from tori.handover import (
    DeskBike,
    available,
    desk_bike,
    handover_store,
    last_event_id,
)
from tori.models import (
    Appointment,
    Booking,
    Order,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    Refund,
    RefundUnit,
    ReturnClaim,
    Shipment,
    TillShift,
    TradeIn,
    Transfer,
    WorkshopDay,
)
from tori.orders import CashPaymentView, cash_view
from tori.rates import Day, database_time, local_time
from tori.size_exchange import exchange_views
from tori.staff_pickup_queue import router as pickup_queue_router
from tori.trade_in_credit import old_bike_order, trade_in_photos
from tori.workshop import capacity_states, service_names

router = APIRouter(prefix="/admin")
router.include_router(pickup_queue_router)


def payment_reviews(store_id: int | None) -> Subquery:
    """Every reason, or for a store those of the payment and of the refunds it sees."""
    refunds = select(
        Refund.order_id, func.coalesce(Refund.review_reason, Refund.status)
    ).where(Refund.status.in_(("blocked", "needs_review")))
    if store_id is not None:
        refunds = (
            refunds.outerjoin(RefundUnit, RefundUnit.refund_id == Refund.id)
            .outerjoin(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
            .where(refund_scope(store_id))
        )
    return union_all(
        select(
            Payment.order_id.label("order_id"), Payment.review_reason.label("reason")
        ).where(Payment.review_reason.is_not(None)),
        refunds,
    ).subquery()


def review_reasons(
    db: Session, order_ids: list[UUID], store_id: int | None
) -> dict[UUID, list[str]]:
    reasons: dict[UUID, list[str]] = {order_id: [] for order_id in order_ids}
    reviews = payment_reviews(store_id)
    for order_id, reason in db.execute(
        select(reviews)
        .where(reviews.c.order_id.in_(order_ids))
        .distinct()
        .order_by(reviews.c.reason)
    ):
        reasons[order_id].append(reason)
    return reasons


class DeskOrderSummary(BaseModel):
    id: UUID
    state: str
    cancelled: bool
    payment_reviews: list[str]
    # Made by `python -m tori.demo --activity`, not by a customer.
    demo: bool


class DeskOrderRow(DeskOrderSummary):
    customer_name: str | None
    placed_at: datetime | None
    currency: str
    # Order values add up to revenue, which only administrators can see.
    total_minor: int | None


class DeskUnit(BaseModel):
    last_event_id: int
    owned_bike: DeskBike | None
    can_hand_over: bool
    id: UUID
    name: str
    sku: str
    size: str | None
    finish: str | None
    disposition: str
    shipment_id: UUID | None
    transfer_id: UUID | None
    pickup_store_id: int | None


class HandoverVisit(BaseModel):
    """A visit of the order: refusing the handover ends it, or it stays unrefunded."""

    id: UUID
    name: str
    starts_at: datetime
    ends: bool


class DeskPickup(BookingView):
    store_id: int
    day: date
    starts_at: datetime
    ready: bool
    can_mark_ready: bool
    # What goes back if the old bike that pays for a part is not as quoted.
    trade_in_refund_minor: int | None
    trade_in_visits: list[HandoverVisit]


class DeskReturn(BaseModel):
    id: UUID
    unit_id: UUID
    status: str
    reason: str
    condition: str | None
    verified_issue: str | None
    inspection_reason: str | None
    photos: list[UUID]
    exchange: ExchangeView | None
    exchange_lot: str | None


class DeskTradeIn(BaseModel):
    """The credit this order holds, so staff know which old bike to ask for."""

    id: UUID
    bike: str
    condition: str
    photo_ids: list[UUID]
    amount_minor: int
    currency: str
    # The store that quoted it from the photos.
    store_id: int
    # An earlier order brought the old bike: staff do not ask for it again.
    received_order_id: UUID | None


class DeskCounterSale(BaseModel):
    """Sold to a person at the desk: staff may ask for a return in their place."""

    sold_at: datetime
    received_minor: int
    return_units: list[ReturnUnitView]


class DeskOrder(DeskOrderSummary):
    customer_name: str | None
    counter: DeskCounterSale | None
    operator_store_id: int | None
    cash: CashPaymentView | None
    cash_deadline: datetime | None
    cash_refunds: list[CashRefundView]
    currency: str
    refunds: list[RefundView]
    shipments: list[ShipmentView]
    transfers: list[TransferView]
    units: list[DeskUnit]
    pickup: DeskPickup | None
    trade_in: DeskTradeIn | None
    returns: list[DeskReturn]


def desk_counter_sale(
    db: Session, order: Order, now: datetime
) -> DeskCounterSale | None:
    sale = counter_sale(db, order.id)
    if sale is None or sale.details is None:
        return None
    units = list(
        db.scalars(
            select(OrderUnit)
            .join(OrderLine)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderUnit.id)
        )
    )
    care = aftercare_view(db, order, [], units, db.get(Appointment, order.id), now)
    return DeskCounterSale(
        sold_at=sale.recorded_at,
        received_minor=sale.details["received_minor"],
        return_units=care.return_units,
    )


def shipment_scope(store_id: int) -> ColumnElement[bool]:
    return Shipment.store_id == store_id


def transfer_scope(store_id: int) -> ColumnElement[bool]:
    return or_(
        Transfer.source_store_id == store_id, Transfer.destination_store_id == store_id
    )


def unit_scope(store_id: int) -> ColumnElement[bool]:
    return or_(
        OrderUnit.shipment_id.in_(select(Shipment.id).where(shipment_scope(store_id))),
        OrderUnit.pickup_store_id == store_id,
        OrderUnit.transfer_id.in_(select(Transfer.id).where(transfer_scope(store_id))),
    )


def claim_scope(store_id: int) -> ColumnElement[bool]:
    return or_(
        OrderUnit.pickup_store_id == store_id,
        OrderUnit.shipment_id.in_(select(Shipment.id).where(shipment_scope(store_id))),
    )


def trade_in_scope(store_id: int) -> ColumnElement[bool]:
    """The store that quoted the old bike, or one that hands over the new one."""
    return or_(
        TradeIn.store_id == store_id,
        select(OrderUnit.id)
        .join(OrderLine)
        .where(
            OrderLine.order_id == TradeIn.order_id,
            OrderUnit.discount_minor > 0,
            claim_scope(store_id),
        )
        .exists(),
    )


def order_scope(store_id: int) -> ColumnElement[bool]:
    return or_(
        Order.id.in_(
            select(OrderLine.order_id)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .where(unit_scope(store_id))
        ),
        Order.id.in_(select(Booking.order_id).where(Booking.store_id == store_id)),
    )


def can_mark_ready(db: Session, order: Order, appointment: Appointment) -> bool:
    now = database_time(db)
    if pickup_announced(db, order, appointment, now):
        return False
    try:
        require_announceable(db, order, appointment, now)
    except HTTPException:
        return False
    return True


def refund_scope(store_id: int) -> ColumnElement[bool]:
    """For a query that joins each refund to its units."""
    # A payment that was not kept goes back whole; a delivery fee alone is no store's.
    whole = Refund.operation.startswith("reversal:")
    visits = select(Booking.id).where(Booking.store_id == store_id)
    return or_(whole, unit_scope(store_id), Refund.booking_id.in_(visits))


def store_refunds(
    db: Session, order_id: UUID, store_id: int | None
) -> list[RefundView]:
    """Every refund, or for a store its own part of those with items of more stores."""
    query = (
        select(Refund, func.count(RefundUnit.unit_id), func.sum(OrderUnit.net_minor))
        .outerjoin(RefundUnit, RefundUnit.refund_id == Refund.id)
        .outerjoin(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
        .where(Refund.order_id == order_id)
        .group_by(Refund.id)
        .order_by(Refund.id)
    )
    items = {refund.id: count for refund, count, _ in db.execute(query)}
    if store_id is not None:
        query = query.where(refund_scope(store_id))
    return [
        RefundView.model_validate(refund)
        if count == items[refund.id]
        else RefundView(
            amount_minor=own, status=refund.status, includes_delivery_fee=False
        )
        for refund, count, own in db.execute(query)
    ]


def order_match(term: str) -> ColumnElement[bool]:
    """Order number, or name, phone or email of the contact, holding this text."""
    contact = Order.snapshot["contact"]
    matches = [
        column.icontains(term, autoescape=True)
        for column in (
            cast(Order.id, Text),
            contact["email"].astext,
            contact["phone"].astext,
        )
    ]
    matches.append(folded(contact["name"].astext).contains(fold(term), autoescape=True))
    if re.fullmatch(r"[\d\s+().-]*\d[\d\s+().-]*", term):
        # 0901 234 567 and +84 901-234-567 are one number.
        digits = re.sub(r"^(?:84|0)(?=\d{9}$)", "", re.sub(r"\D", "", term))
        phone = func.regexp_replace(contact["phone"].astext, "[^0-9]", "", "g")
        matches.append(phone.contains(digits))
    return or_(*matches)


@router.get("/orders")
def orders(
    request: Request,
    response: Response,
    db: Database,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    q: Annotated[str, Query(max_length=320)] = "",
    state: Literal["pending", "checking", "kept", "closed"] | None = None,
    store_id: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
) -> list[DeskOrderRow]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        if store_id is not None:
            require_store(actor, store_id)
        contact = Order.snapshot["contact"]
        query = select(
            Order.id,
            Order.state,
            contact["name"].astext,
            contact["email"].astext,
            Order.snapshot["reserved_at"].astext,
            Order.currency,
            Order.total_minor,
        )
        if actor.store_id is not None:
            query = query.where(order_scope(actor.store_id))
        elif store_id is not None:
            query = query.where(order_scope(store_id))
        if state is not None:
            query = query.where(Order.state == state)
        if term := q.strip():
            query = query.where(order_match(term))
        reviews = payment_reviews(actor.store_id)
        rows = db.execute(
            query.order_by(
                Order.id.in_(select(reviews.c.order_id)).desc(),
                Order.deadline.desc(),
                Order.id,
            )
            .offset(offset)
            .limit(limit)
        ).all()
        reasons = review_reasons(db, [row.id for row in rows], actor.store_id)
        cancelled = cancelled_orders(db, list(reasons))
        return [
            DeskOrderRow(
                id=order_id,
                state=state,
                cancelled=order_id in cancelled,
                payment_reviews=reasons[order_id],
                demo=is_demo_activity(email or ""),
                customer_name=name,
                placed_at=placed_at,
                currency=currency,
                total_minor=total if actor.role == "admin" else None,
            )
            for order_id, state, name, email, placed_at, currency, total in rows
        ]


@router.get("/orders/{order_id}")
def order_detail(
    order_id: UUID, request: Request, response: Response, db: Database
) -> DeskOrder:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        store_id = actor.store_id
        query = select(Order).where(Order.id == order_id)
        if store_id is not None:
            query = query.where(order_scope(store_id))
        order = db.scalar(query.with_for_update())
        if order is None:
            raise HTTPException(404, detail={"code": "order_not_found"})
        shipments = select(Shipment).where(Shipment.order_id == order_id)
        transfers = select(Transfer).where(Transfer.order_id == order_id)
        units = (
            select(OrderUnit, OrderLine)
            .join(OrderLine, OrderUnit.line_id == OrderLine.id)
            .where(OrderLine.order_id == order_id)
        )
        pickup = (
            select(Appointment, PickupSlot)
            .join(PickupSlot, Appointment.slot_id == PickupSlot.id)
            .where(Appointment.order_id == order_id)
        )
        claims = (
            select(ReturnClaim)
            .join(OrderUnit, ReturnClaim.unit_id == OrderUnit.id)
            .where(ReturnClaim.order_id == order_id)
        )
        trade_in = select(TradeIn).where(TradeIn.order_id == order_id)
        if store_id is not None:
            shipments = shipments.where(shipment_scope(store_id))
            transfers = transfers.where(transfer_scope(store_id))
            units = units.where(unit_scope(store_id))
            pickup = pickup.where(PickupSlot.store_id == store_id)
            claims = claims.where(claim_scope(store_id))
            trade_in = trade_in.where(trade_in_scope(store_id))
        appointment = db.execute(pickup).one_or_none()
        credit = db.scalar(trade_in)
        received = old_bike_order(db, credit) if credit is not None else None
        cash = cash_view(order, db.get(Payment, order.id))
        now = database_time(db)
        visits = (
            db.scalars(
                select(Booking)
                .where(
                    Booking.order_id == order_id,
                    Booking.state.in_(("booked", "checked_in", "completed")),
                )
                .order_by(Booking.starts_at, Booking.id)
            ).all()
            if credit is not None
            else []
        )
        photos = claim_photos(db, order.id)
        exchanges = exchange_views(db, order.id)
        return DeskOrder(
            id=order.id,
            state=order.state,
            cancelled=order.id in cancelled_orders(db, [order.id]),
            payment_reviews=review_reasons(db, [order.id], store_id)[order.id],
            customer_name=(order.snapshot.get("contact") or {}).get("name"),
            demo=is_demo_activity(
                (order.snapshot.get("contact") or {}).get("email") or ""
            ),
            operator_store_id=store_id,
            counter=desk_counter_sale(db, order, now),
            cash=cash,
            cash_deadline=order.deadline if cash is not None else None,
            cash_refunds=[
                CashRefundView.model_validate(refund)
                for refund in db.scalars(
                    select(Refund)
                    .where(Refund.order_id == order.id)
                    .order_by(Refund.id)
                )
            ]
            if cash is not None and actor.role == "admin"
            else [],
            currency=order.currency,
            refunds=store_refunds(db, order.id, store_id),
            shipments=[
                ShipmentView.model_validate(row)
                for row in db.scalars(shipments.order_by(Shipment.id))
            ],
            transfers=[
                TransferView.model_validate(row)
                for row in db.scalars(transfers.order_by(Transfer.id))
            ],
            units=[
                DeskUnit(
                    last_event_id=last_event_id(db, unit.id),
                    owned_bike=desk_bike(db, order, unit, line, store_id),
                    can_hand_over=(store_id is None or store_id == handover_store(unit))
                    and available(db, order, unit),
                    id=unit.id,
                    name=line.name,
                    sku=line.sku,
                    size=line.size,
                    finish=line.finish,
                    disposition=unit.disposition,
                    shipment_id=unit.shipment_id,
                    transfer_id=unit.transfer_id,
                    pickup_store_id=unit.pickup_store_id,
                )
                for unit, line in db.execute(
                    units.order_by(OrderLine.id, OrderUnit.ordinal)
                )
            ],
            pickup=(
                DeskPickup(
                    store_id=appointment[1].store_id,
                    slot_id=appointment[1].id,
                    day=appointment[1].starts_at.astimezone(local_time).date(),
                    starts_at=appointment[1].starts_at,
                    state=appointment[0].state,
                    ready=pickup_announced(db, order, appointment[0], now),
                    can_mark_ready=can_mark_ready(db, order, appointment[0]),
                    trade_in_refund_minor=(
                        cash.deposit_minor
                        if cash is not None and cash.state == "cash_due"
                        else (
                            db.scalar(
                                select(func.sum(OrderUnit.net_minor))
                                .join(OrderLine)
                                .where(OrderLine.order_id == order_id)
                            )
                            or 0
                        )
                        + sum(
                            visit.net_minor
                            for visit in visits
                            if visit.state == "booked"
                        )
                    )
                    if credit is not None
                    and received is None
                    and appointment[0].state == "booked"
                    else None,
                    trade_in_visits=[
                        HandoverVisit(
                            id=visit.id,
                            name=visit.name,
                            starts_at=visit.starts_at,
                            ends=visit.state == "booked",
                        )
                        for visit in visits
                    ],
                )
                if appointment
                else None
            ),
            trade_in=(
                DeskTradeIn(
                    id=credit.id,
                    bike=credit.bike,
                    condition=credit.condition,
                    photo_ids=trade_in_photos(db, credit.id),
                    amount_minor=order.snapshot["quote"]["trade_in_minor"],
                    currency=order.currency,
                    store_id=credit.store_id,
                    received_order_id=received if received != order_id else None,
                )
                if credit is not None
                else None
            ),
            returns=[
                DeskReturn(
                    id=claim.id,
                    unit_id=claim.unit_id,
                    status=claim.status,
                    reason=claim.reason,
                    condition=claim.condition,
                    verified_issue=claim.verified_issue,
                    inspection_reason=claim.inspection_reason,
                    photos=photos.get(claim.id, []),
                    exchange=exchanges.get(claim.id),
                    exchange_lot=claim.exchange_lot,
                )
                for claim in db.scalars(
                    claims.order_by(ReturnClaim.requested_at, ReturnClaim.id)
                )
            ],
        )


class DeskAppointment(BaseModel):
    order_id: UUID
    customer_name: str | None
    state: str


class DeskSlot(BaseModel):
    id: int
    starts_at: datetime
    ends_at: datetime
    capacity: int
    closed: bool
    revision: int
    appointments: list[DeskAppointment]


class OpenReturn(BaseModel):
    id: UUID
    order_id: UUID
    customer_name: str | None
    name: str
    sku: str
    status: str
    exchange: bool
    requested_at: datetime
    store_id: int


@router.get("/returns")
def open_returns(
    request: Request,
    response: Response,
    db: Database,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[OpenReturn]:
    """Returns and exchanges that still wait for the store or the goods, oldest first."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = (
            select(
                ReturnClaim,
                Order.snapshot["contact"]["name"].astext,
                OrderLine,
                func.coalesce(
                    OrderUnit.pickup_store_id,
                    Shipment.store_id,
                    OrderUnit.source_store_id,
                ),
            )
            .join(OrderUnit, OrderUnit.id == ReturnClaim.unit_id)
            .outerjoin(Shipment, Shipment.id == OrderUnit.shipment_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Order, Order.id == ReturnClaim.order_id)
            .where(ReturnClaim.status.in_(("requested", "approved", "received")))
        )
        if actor.store_id is not None:
            query = query.where(claim_scope(actor.store_id))
        return [
            OpenReturn(
                id=claim.id,
                order_id=claim.order_id,
                customer_name=customer,
                name=line.name,
                sku=line.sku,
                status=claim.status,
                exchange=claim.exchange_variant_id is not None,
                requested_at=claim.requested_at,
                store_id=store,
            )
            for claim, customer, line, store in db.execute(
                query.order_by(ReturnClaim.requested_at, ReturnClaim.id)
                .offset(offset)
                .limit(50)
            )
        ]


@router.get("/pickup-calendar/{store_id}/{day}")
def pickup_calendar(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    day: Day,
    request: Request,
    response: Response,
    db: Database,
) -> list[DeskSlot]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        start = datetime.combine(day, time.min, local_time)
        slots = list(
            db.scalars(
                select(PickupSlot)
                .where(
                    PickupSlot.store_id == store_id,
                    PickupSlot.starts_at >= start,
                    PickupSlot.starts_at < start + timedelta(days=1),
                    PickupSlot.id.not_in(select(TillShift.slot_id)),
                )
                .order_by(PickupSlot.starts_at, PickupSlot.id)
            )
        )
        appointments: dict[int, list[DeskAppointment]] = {slot.id: [] for slot in slots}
        for appointment, name in db.execute(
            select(Appointment, Order.snapshot["contact"]["name"].astext)
            .join(Order, Order.id == Appointment.order_id)
            .where(Appointment.slot_id.in_(appointments))
            .order_by(Appointment.order_id)
        ):
            appointments[appointment.slot_id].append(
                DeskAppointment(
                    order_id=appointment.order_id,
                    customer_name=name,
                    state=appointment.state,
                )
            )
        return [
            DeskSlot(
                id=slot.id,
                starts_at=slot.starts_at,
                ends_at=slot.ends_at,
                capacity=slot.capacity,
                closed=slot.closed,
                revision=slot.revision,
                appointments=appointments[slot.id],
            )
            for slot in slots
        ]


class DeskBooking(BaseModel):
    id: UUID
    order_id: UUID | None
    name: str
    name_en: str
    name_vi: str
    starts_at: datetime
    ends_at: datetime
    state: str
    revision: int


class DeskWorkshop(BaseModel):
    revision: int
    intervals: list[list[int]]
    bookings: list[DeskBooking]


@router.get("/workshop-calendar/{store_id}/{day}")
def workshop_calendar(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    day: date,
    request: Request,
    response: Response,
    db: Database,
) -> DeskWorkshop:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        calendar = db.get(WorkshopDay, (store_id, day))
        bookings = db.scalars(
            select(Booking)
            .where(
                Booking.store_id == store_id,
                Booking.day == day,
                Booking.state.in_(capacity_states),
            )
            .order_by(Booking.starts_at, Booking.id)
        )
        return DeskWorkshop(
            revision=calendar.revision if calendar else 0,
            intervals=calendar.intervals if calendar else [],
            bookings=[
                DeskBooking(
                    id=row.id,
                    order_id=row.order_id,
                    name=row.name,
                    **service_names(db, row),
                    starts_at=row.starts_at,
                    ends_at=row.ends_at,
                    state=row.state,
                    revision=row.revision,
                )
                for row in bookings
            ],
        )
