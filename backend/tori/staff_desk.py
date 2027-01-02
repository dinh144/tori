import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import (
    Select,
    Text,
    and_,
    cast,
    false,
    func,
    or_,
    select,
    true,
)
from sqlalchemy.orm import InstrumentedAttribute, Session
from sqlalchemy.sql.elements import ColumnElement

from tori.accents import fold, folded
from tori.account_mail import is_demo_activity
from tori.aftercare import aftercare_view, claim_photos, unused_return_ineligible
from tori.db import Database
from tori.fulfilment import (
    BookingView,
    CashRefundView,
    DeliveryContact,
    ExchangeView,
    OrderRepair,
    PaymentStatus,
    RefundView,
    ReturnUnitView,
    ShipmentView,
    TransferView,
    cancelled_orders,
    counter_sale,
    customer_payment_status,
    delivery_contact,
    order_cancelled,
    order_repair,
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
    Assessment,
    Booking,
    HandoverEvent,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    ProductTranslation,
    Refund,
    RefundUnit,
    RepairQuote,
    ReturnClaim,
    Service,
    Shipment,
    Store,
    TillShift,
    TradeIn,
    Transfer,
    User,
    Variant,
    WorkshopDay,
)
from tori.orders import CashPaymentView, cash_view
from tori.rates import Day, database_time, local_time
from tori.size_exchange import exchange_views
from tori.staff_pickup_queue import router as pickup_queue_router
from tori.trade_in_credit import old_bike_order, trade_in_photos
from tori.workshop import capacity_states, service_names

# What the order list and the order page say; any refund not yet back comes first.
DeskPaymentStatus = PaymentStatus | Literal["refund_due"]

router = APIRouter(prefix="/admin")
router.include_router(pickup_queue_router)


def scoped_refunds(
    db: Session, order_ids: list[UUID], store_id: int | None
) -> dict[UUID, list[Refund]]:
    """Every refund of these orders, or for a store those it sees."""
    query = select(Refund).where(Refund.order_id.in_(order_ids)).order_by(Refund.id)
    if store_id is not None:
        query = (
            query.outerjoin(RefundUnit, RefundUnit.refund_id == Refund.id)
            .outerjoin(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
            .where(refund_scope(store_id))
        )
    refunds = defaultdict[UUID, list[Refund]](list)
    for refund in db.scalars(query).unique():
        refunds[refund.order_id].append(refund)
    return refunds


def review_reasons(payment: Payment | None, refunds: list[Refund]) -> list[str]:
    reasons = {
        refund.review_reason or refund.status
        for refund in refunds
        if refund.status in ("blocked", "needs_review")
    }
    if payment is not None and payment.review_reason is not None:
        reasons.add(payment.review_reason)
    return sorted(reasons)


class HandoverCheck(BaseModel):
    id: int
    recorded_at: datetime
    recorded_by: str
    bike_unit_id: UUID
    kind: str
    sku: str
    position: str | None
    service: str | None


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
    # What a store sees here is only its own part of the order.
    name_en: str | None
    name_vi: str | None
    item_count: int
    fulfilment: str | None
    payment_status: DeskPaymentStatus


class PaymentReviews(BaseModel):
    count: int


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


class CashReceipt(BaseModel):
    amount_minor: int
    recorded_at: datetime
    recorded_by: str
    store_id: int
    store_name_vi: str
    store_name_en: str


class DeskPickup(BookingView):
    store_id: int
    day: date
    starts_at: datetime
    collected_at: datetime | None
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
    unused_return_ineligible: bool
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
    customer_phone: str | None
    customer_email: str | None
    counter: DeskCounterSale | None
    repair: OrderRepair | None
    operator_store_id: int | None
    cash: CashPaymentView | None
    cash_receipt: CashReceipt | None
    cash_deadline: datetime | None
    cash_refunds: list[CashRefundView]
    currency: str
    total_minor: int | None
    payment_method: str | None
    payment_status: DeskPaymentStatus
    amount_due_minor: int | None
    refunds: list[RefundView]
    # Only for who may send a parcel of this order: its store or an administrator.
    delivery: DeliveryContact | None
    shipments: list[ShipmentView]
    transfers: list[TransferView]
    checks: list[HandoverCheck]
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


# A store, or the column that holds it.
StoreId = int | InstrumentedAttribute[int | None]


def shipment_scope(store_id: StoreId) -> ColumnElement[bool]:
    return Shipment.store_id == store_id


def transfer_scope(store_id: StoreId) -> ColumnElement[bool]:
    return or_(
        Transfer.source_store_id == store_id, Transfer.destination_store_id == store_id
    )


def unit_scope(store_id: StoreId) -> ColumnElement[bool]:
    return or_(
        OrderUnit.shipment_id.in_(
            select(Shipment.id).where(shipment_scope(store_id)).correlate(User)
        ),
        OrderUnit.pickup_store_id == store_id,
        OrderUnit.transfer_id.in_(
            select(Transfer.id).where(transfer_scope(store_id)).correlate(User)
        ),
    )


def claim_scope(store_id: int) -> ColumnElement[bool]:
    return or_(
        OrderUnit.pickup_store_id == store_id,
        OrderUnit.shipment_id.in_(select(Shipment.id).where(shipment_scope(store_id))),
    )


def warranty_scope(store_id: int) -> ColumnElement[bool]:
    """The one store that handed the item over, as handover_store names it."""
    return (
        func.coalesce(OrderUnit.pickup_store_id, OrderUnit.source_store_id) == store_id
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


def order_scope(store_id: StoreId) -> ColumnElement[bool]:
    # Named, because a join condition does not find the users of its query by itself.
    return or_(
        Order.id.in_(
            select(OrderLine.order_id)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .where(unit_scope(store_id))
            .correlate(User)
        ),
        Order.id.in_(
            select(Booking.order_id).where(Booking.store_id == store_id).correlate(User)
        ),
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


def to_check(store_id: int | None) -> ColumnElement[bool]:
    """Orders with a payment review on their row, for a query that joins the payment."""
    held = select(Refund.order_id).where(Refund.status.in_(("blocked", "needs_review")))
    if store_id is not None:
        held = (
            held.outerjoin(RefundUnit, RefundUnit.refund_id == Refund.id)
            .outerjoin(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
            .where(refund_scope(store_id))
        )
    return or_(Payment.review_reason.is_not(None), Order.id.in_(held))


def store_part_refunded(store_id: int) -> ColumnElement[bool]:
    """Whether all that the customer paid for this store's part of the order is back."""

    def total(query: Select[int]) -> ColumnElement[int]:
        return func.coalesce(query.scalar_subquery(), 0)

    units = and_(
        OrderLine.order_id == Order.id,
        unit_scope(store_id),
        # The item given in exchange carries the price from here on.
        OrderUnit.id.not_in(
            select(ReturnClaim.unit_id).where(ReturnClaim.status == "exchanged")
        ),
    )
    visits = and_(Booking.order_id == Order.id, Booking.store_id == store_id)
    sold = total(
        select(func.sum(OrderUnit.net_minor)).join(OrderLine).where(units)
    ) + total(select(func.sum(Booking.net_minor)).where(visits))
    back = total(
        select(func.sum(func.coalesce(RefundUnit.amount_minor, OrderUnit.net_minor)))
        .select_from(RefundUnit)
        .join(Refund, Refund.id == RefundUnit.refund_id)
        .join(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
        .join(OrderLine)
        .where(units, Refund.status == "succeeded")
    ) + total(
        select(func.sum(Refund.amount_minor))
        .join(Booking, Booking.id == Refund.booking_id)
        .where(visits, Refund.status == "succeeded")
    )
    return back >= sold


def desk_payment_status(
    status: PaymentStatus, refunds: list[Refund], part_refunded: bool
) -> DeskPaymentStatus:
    if any(refund.status != "succeeded" for refund in refunds):
        return "refund_due"
    # The rest of the money is for items of other stores.
    return "refunded" if part_refunded and status == "partly_refunded" else status


def store_refunds(
    db: Session, order_id: UUID, store_id: int | None
) -> list[RefundView]:
    """Every refund, or for a store its own part of those with items of more stores."""
    query = (
        select(
            Refund,
            func.count(RefundUnit.unit_id),
            func.sum(func.coalesce(RefundUnit.amount_minor, OrderUnit.net_minor)),
        )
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


def order_goods(
    db: Session, order_ids: list[UUID], store_id: int | None
) -> dict[UUID, tuple[str | None, str | None, int]]:
    """English and Vietnamese name of the first item, and how many items there are.

    A store counts only its own items. The visits stand in for an order without items.
    """
    lines = (
        select(OrderLine, func.count(OrderUnit.id).label("count"))
        .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
        .where(OrderLine.order_id.in_(order_ids))
        .group_by(OrderLine.id)
    )
    visit = Booking.order_id == Order.id
    if store_id is not None:
        lines = lines.where(unit_scope(store_id))
        visit = and_(visit, Booking.store_id == store_id)
    line = lines.subquery()
    goods: dict[UUID, tuple[str | None, str | None, int]] = {}
    for order_id, name, count, booking, service in db.execute(
        select(Order.id, line.c.name, line.c.count, Booking, Service)
        .outerjoin(line, line.c.order_id == Order.id)
        .outerjoin(Booking, and_(visit, line.c.id.is_(None)))
        .outerjoin(Service, Service.code == Booking.service_code)
        .where(Order.id.in_(order_ids))
        # The same first item as on the customer's list: a bike, then the dearest.
        .order_by(
            line.c.size.is_(None),
            line.c.unit_minor.desc(),
            line.c.id,
            Booking.starts_at,
            Booking.id,
        )
    ):
        names = {"name_en": name, "name_vi": name}
        if booking is not None:
            names = service_names(db, booking, {service.code: service})
            count = 1
        first = goods.get(order_id, (names["name_en"], names["name_vi"], 0))
        goods[order_id] = (first[0], first[1], first[2] + (count or 0))
    return goods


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
    state: Literal["pending", "checking", "kept", "closed", "payment_review"]
    | None = None,
    store_id: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
) -> list[DeskOrderRow]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        if store_id is not None:
            require_store(actor, store_id)
        query = select(Order.id).outerjoin(Payment, Payment.order_id == Order.id)
        if actor.store_id is not None:
            query = query.where(order_scope(actor.store_id))
        elif store_id is not None:
            query = query.where(order_scope(store_id))
        if state == "payment_review":
            query = query.where(to_check(actor.store_id))
        elif state is not None:
            query = query.where(Order.state == state)
        if term := q.strip():
            query = query.where(order_match(term))
        # The expression of ix_orders_placed_at.
        newest = (func.order_placed_at(Order.snapshot).desc().nulls_last(), Order.id)
        # The page first: the columns below cost too much for the rows it skips.
        page = query.order_by(*newest).offset(offset).limit(limit).subquery()
        rows = db.execute(
            select(
                Order.id,
                Order.state,
                Order.snapshot["contact"]["name"].astext,
                Order.snapshot["contact"]["email"].astext,
                Order.snapshot["reserved_at"].astext,
                Order.currency,
                Order.total_minor,
                Order.snapshot["quote", "fulfilment"].astext,
                order_cancelled(),
                Payment,
                false()
                if actor.store_id is None
                else store_part_refunded(actor.store_id),
            )
            .join(page, page.c.id == Order.id)
            .outerjoin(Payment, Payment.order_id == Order.id)
            .order_by(*newest)
        ).all()
        ids = [row[0] for row in rows]
        refunds = scoped_refunds(db, ids, actor.store_id)
        goods = order_goods(db, ids, actor.store_id)
        statuses = {
            order_id: customer_payment_status(state, total, payment, refunds[order_id])
            for order_id, state, _, _, _, _, total, _, _, payment, _ in rows
        }
        return [
            DeskOrderRow(
                id=order_id,
                state=state,
                cancelled=cancelled,
                payment_reviews=review_reasons(payment, refunds[order_id]),
                demo=is_demo_activity(email or ""),
                customer_name=name,
                placed_at=placed_at,
                currency=currency,
                total_minor=total if actor.role == "admin" else None,
                name_en=goods[order_id][0],
                name_vi=goods[order_id][1],
                item_count=goods[order_id][2],
                fulfilment=fulfilment,
                payment_status=desk_payment_status(
                    statuses[order_id], refunds[order_id], part_refunded
                ),
            )
            for (
                order_id,
                state,
                name,
                email,
                placed_at,
                currency,
                total,
                fulfilment,
                cancelled,
                payment,
                part_refunded,
            ) in rows
        ]


@router.get("/payment-reviews")
def payment_reviews(
    request: Request,
    response: Response,
    db: Database,
    store_id: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
) -> PaymentReviews:
    """How many orders the list shows under state=payment_review."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        if store_id is not None:
            require_store(actor, store_id)
        query = (
            select(func.count())
            .select_from(Order)
            .outerjoin(Payment, Payment.order_id == Order.id)
            .where(to_check(actor.store_id))
        )
        scope = actor.store_id if actor.store_id is not None else store_id
        if scope is not None:
            query = query.where(order_scope(scope))
        return PaymentReviews(count=db.scalar(query) or 0)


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
        parcels = db.scalars(shipments.order_by(Shipment.id)).all()
        appointment = db.execute(pickup).one_or_none()
        credit = db.scalar(trade_in)
        received = old_bike_order(db, credit) if credit is not None else None
        payment = db.get(Payment, order.id)
        cash = cash_view(order, payment)
        receipt = None
        if cash is not None and cash.state == "cash_received":
            receipt_row = db.execute(
                select(OrderHistory, User.email, Store)
                .join(User, User.id == OrderHistory.actor_id)
                .join(Store, Store.id == OrderHistory.details["store_id"].as_integer())
                .where(
                    OrderHistory.order_id == order.id,
                    or_(
                        OrderHistory.operation == "collect",
                        OrderHistory.operation.like("deliver:%"),
                    ),
                    OrderHistory.details.has_key("amount_minor"),
                    *([Store.id == store_id] if store_id is not None else []),
                )
                .order_by(OrderHistory.recorded_at.desc(), OrderHistory.id.desc())
            ).first()
            if receipt_row is not None:
                history, email, store = receipt_row
                details = history.details or {}
                receipt = CashReceipt(
                    amount_minor=int(details["amount_minor"]),
                    recorded_at=history.recorded_at,
                    recorded_by=email,
                    store_id=store.id,
                    store_name_vi=store.name_vi,
                    store_name_en=store.name_en,
                )
        refunds = scoped_refunds(db, [order.id], store_id)[order.id]
        payment_status = customer_payment_status(
            order.state, order.total_minor, payment, refunds
        )
        contact = order.snapshot.get("contact") or {}
        # A transfer source may open the detail, but the receiving store owns the sale.
        whole_order = store_id is None or (
            db.scalar(
                select(OrderUnit.id)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == order_id, claim_scope(store_id).is_not(true())
                )
                .limit(1)
            )
            is None
            and db.scalar(
                select(Booking.id)
                .where(Booking.order_id == order_id, Booking.store_id != store_id)
                .limit(1)
            )
            is None
        )
        if (
            store_id is not None
            and cash
            and cash.state == "cash_due"
            and not whole_order
        ):
            # Only the store that hands the order over takes its cash.
            hands_over = db.scalar(
                select(OrderUnit.id)
                .join(OrderLine)
                .where(OrderLine.order_id == order_id, claim_scope(store_id))
                .limit(1)
            )
            if hands_over is None:
                cash = None
        amount_due = None
        if (
            order.state == "closed"
            or (cash is not None and cash.state == "void")
            or payment_status
            in (
                "paid",
                "no_charge",
                "partly_refunded",
                "refunded",
            )
        ):
            amount_due = 0
        elif cash is not None and cash.state == "cash_due":
            amount_due = cash.amount_minor
        elif whole_order and payment is not None and payment_status == "unpaid":
            amount_due = order.total_minor
        collected_at = (
            db.scalar(
                select(OrderHistory.recorded_at).where(
                    OrderHistory.order_id == order_id,
                    OrderHistory.operation == "collect",
                )
            )
            if appointment and appointment[0].state == "collected"
            else None
        )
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
            payment_reviews=review_reasons(payment, refunds),
            customer_name=contact.get("name"),
            customer_phone=contact.get("phone") if actor.role == "admin" else None,
            customer_email=contact.get("email") if actor.role == "admin" else None,
            demo=is_demo_activity(contact.get("email") or ""),
            operator_store_id=store_id,
            counter=desk_counter_sale(db, order, now),
            repair=order_repair(db, order.id),
            cash=cash,
            cash_receipt=receipt,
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
            total_minor=order.total_minor if whole_order else None,
            payment_method=(
                "card_deposit"
                if payment.method == "card"
                and payment.expected_minor < order.total_minor
                else payment.method
            )
            if payment is not None
            else None,
            payment_status=desk_payment_status(
                payment_status,
                refunds,
                store_id is not None
                and bool(
                    db.scalar(
                        select(store_part_refunded(store_id)).where(
                            Order.id == order_id
                        )
                    )
                ),
            ),
            amount_due_minor=amount_due,
            refunds=store_refunds(db, order.id, store_id),
            delivery=delivery_contact(order)
            # Reserved: not paid yet, so there is nothing to send.
            if any(row.status not in ("reserved", "cancelled") for row in parcels)
            else None,
            shipments=[ShipmentView.model_validate(row) for row in parcels],
            transfers=[
                TransferView.model_validate(row)
                for row in db.scalars(transfers.order_by(Transfer.id))
            ],
            checks=[
                HandoverCheck(
                    id=event.id,
                    recorded_at=event.recorded_at,
                    recorded_by=email,
                    bike_unit_id=event.bike_unit_id,
                    kind=event.facts["kind"],
                    sku=event.facts["sku"],
                    position=event.facts.get("position"),
                    service=event.facts.get("service"),
                )
                for event, email in db.execute(
                    select(HandoverEvent, User.email)
                    .join(User, User.id == HandoverEvent.actor_id)
                    .where(
                        HandoverEvent.unit_id.in_(
                            units.with_only_columns(OrderUnit.id).order_by(None)
                        ),
                        true()
                        if store_id is None
                        else HandoverEvent.store_id == store_id,
                    )
                    .order_by(HandoverEvent.id)
                )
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
                    collected_at=collected_at,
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
                    unused_return_ineligible=claim.status == "received"
                    and unused_return_ineligible(db, claim),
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
    locale: Literal["vi", "en"] = "vi",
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
                ProductTranslation.name,
                func.coalesce(
                    OrderUnit.pickup_store_id,
                    Shipment.store_id,
                    OrderUnit.source_store_id,
                ),
            )
            .join(OrderUnit, OrderUnit.id == ReturnClaim.unit_id)
            .outerjoin(Shipment, Shipment.id == OrderUnit.shipment_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .outerjoin(
                ProductTranslation,
                and_(
                    ProductTranslation.product_id == Variant.product_id,
                    ProductTranslation.locale == locale,
                ),
            )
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
                name=name or line.name,
                sku=line.sku,
                status=claim.status,
                exchange=claim.exchange_variant_id is not None,
                requested_at=claim.requested_at,
                store_id=store,
            )
            for claim, customer, line, name, store in db.execute(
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
    visit_id: UUID | None
    contact: str | None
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
        bookings = db.execute(
            select(
                Booking,
                Assessment.booking_id,
                Assessment.request_data["contact"].astext,
                Order.snapshot["contact"]["name"].astext,
            )
            .outerjoin(RepairQuote, RepairQuote.work_booking_id == Booking.id)
            .outerjoin(
                Assessment,
                Assessment.booking_id
                == func.coalesce(RepairQuote.assessment_id, Booking.id),
            )
            .outerjoin(Order, Order.id == Booking.order_id)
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
                    visit_id=visit_id,
                    contact=contact or customer,
                    name=row.name,
                    **service_names(db, row),
                    starts_at=row.starts_at,
                    ends_at=row.ends_at,
                    state=row.state,
                    revision=row.revision,
                )
                for row, visit_id, contact, customer in bookings
            ],
        )
