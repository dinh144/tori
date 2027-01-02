from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import (
    ColumnElement,
    String,
    and_,
    cast,
    exists,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.routing import NoMatchFound

from tori.admin_audit import (
    AuditField,
    audit_change,
    changed,
    fields,
    named,
    store_names,
)
from tori.auth import require_origin
from tori.availability import sellable_quantity
from tori.bank_transfer import BankPaymentView, bank_view
from tori.checkout import (
    CartView,
    QuoteView,
    band_for,
    conflict,
    first_pickup_slot,
    lock_guest,
    lock_login_user,
    promised_date,
    shipping_bands,
)
from tori.db import Database
from tori.delivery_estimate import DeliveryEstimate, estimate, shipment_estimate
from tori.models import (
    Appointment,
    Assessment,
    Booking,
    BookingUnit,
    DeliveryCoverage,
    DeliveryLocality,
    FitNotice,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    PointClaim,
    Product,
    Refund,
    RepairLine,
    RepairPayment,
    RewardEntry,
    Shipment,
    ShippingWeightBand,
    Store,
    TillShift,
    TradeIn,
    Transfer,
    User,
    Variant,
    WorkshopDay,
)
from tori.order_access import grant_cookie, has_grant
from tori.orders import (
    CashPaymentView,
    card_hold_until,
    cash_view,
    expire_due,
    lock_units,
    locked_order,
    queue,
    restore_stock,
    view,
)
from tori.rates import (
    calendar_date,
    charge_minor,
    charge_rate,
    database_time,
    local_time,
)
from tori.rewards import sync_rewards
from tori.trade_in_credit import awaits_old_bike, require_old_bike, sync_trade_in
from tori.workshop import (
    earliest_pickup,
    has_dependent_work,
    occupied,
    service_names,
    slot_available,
)

router = APIRouter()
mutation = [Depends(require_origin)]


class ShipmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    store_id: int
    status: str
    promised_on: date
    tracking: str | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    cash_delivery_attempts: int


class OrderShipmentView(ShipmentView):
    estimate: DeliveryEstimate | None


class DeliveryContact(BaseModel):
    name: str
    address: str
    phone: str


def delivery_contact(order: Order) -> DeliveryContact | None:
    """Only for the buyer's order page and who may send the parcel."""
    contact = order.snapshot.get("contact")
    address = (order.snapshot.get("request") or {}).get("delivery_address")
    # An erased order keeps a placeholder as its address, but no contact.
    if not contact or not address:
        return None
    return DeliveryContact(
        name=contact["name"], address=address, phone=contact["phone"]
    )


class TransferView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    source_store_id: int
    destination_store_id: int
    status: str
    sent_at: datetime | None
    received_at: datetime | None


class UnitView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    line_id: UUID
    shipment_id: UUID | None
    pickup_store_id: int | None
    transfer_id: UUID | None
    gross_minor: int
    discount_minor: int
    net_minor: int
    disposition: str


class LineView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sku: str
    name: str
    size: str | None
    finish: str | None
    options: dict[str, str]
    quantity: int
    unit_minor: int
    photos: list[dict[str, str]]


class BookingView(BaseModel):
    slot_id: int
    state: str


class PickupView(BookingView):
    starts_at: datetime | None
    ready: bool


class WorkshopView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    name_en: str = ""
    name_vi: str = ""
    starts_at: datetime
    state: str
    net_minor: int


class RefundView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    amount_minor: int
    status: str
    includes_delivery_fee: bool


PaymentStatus = Literal[
    "unpaid",
    "checking",
    "deposit_paid",
    "paid",
    "no_charge",
    "partly_refunded",
    "refunded",
]


def customer_payment_status(
    order_state: str,
    total_minor: int,
    payment: Payment | None,
    refunds: list[Refund],
) -> PaymentStatus:
    """Return a customer-safe payment state without trusting the order state alone."""
    if payment is None:
        return "checking"
    if payment.method == "no_charge" or payment.state == "no_charge":
        return "no_charge"
    # The order kept its first payment, so a reversal only sends a second one back.
    # A bank order that still waits only sends a wrong transfer back.
    kept = payment.state in (
        "captured",
        "deposit_paid",
        "cash_received",
        "void",
    ) or (payment.method == "bank_transfer" and payment.state == "pending")
    effective_refunds = [
        refund
        for refund in refunds
        if not (kept and refund.operation.startswith("reversal:"))
    ]
    # After a deposit the rest was paid in cash: both parts have to be back.
    paid_minor = (
        total_minor if payment.state == "cash_received" else payment.expected_minor
    )
    if payment.method == "bank_transfer" and payment.state != "captured":
        # Nothing was sold, so every transfer goes back, whatever its amount was.
        paid_minor = sum(refund.amount_minor for refund in effective_refunds)
    succeeded_refunds = [
        refund for refund in effective_refunds if refund.status == "succeeded"
    ]
    if (
        succeeded_refunds
        and sum(refund.amount_minor for refund in succeeded_refunds) >= paid_minor
    ):
        return "refunded"
    if payment.state in ("captured", "cash_received"):
        # The shop keeps the rest, for example the delivery fee; none of it is on its way.
        if (
            succeeded_refunds
            and sum(refund.amount_minor for refund in effective_refunds) < paid_minor
        ):
            return "partly_refunded"
        return "paid"
    if payment.method in ("cash_pickup", "cash_delivery"):
        return "unpaid"
    if payment.state == "deposit_paid":
        return "deposit_paid"
    if (
        order_state == "checking"
        or payment.review_reason is not None
        or payment.state == "reversal_due"
        or effective_refunds
    ):
        return "checking"
    return "unpaid"


class CashRefundView(RefundView):
    id: UUID


class ExchangeItem(BaseModel):
    sku: str
    size: str | None
    finish: str | None
    options: dict[str, str]


class ExchangeOption(ExchangeItem):
    status: Literal["available", "out_of_stock", "price_differs"]


class ExchangeView(ExchangeItem):
    reserved: bool
    expires_at: datetime | None


class ReturnUnitView(BaseModel):
    unit_id: UUID
    cutoff_at: datetime
    change_of_mind: bool
    exchange: list[ExchangeOption] = Field(default_factory=list)


class ReturnClaimView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    unit_id: UUID
    status: str
    requested_at: datetime
    photos: list[UUID] = Field(default_factory=list)
    exchange: ExchangeView | None = None


class AftercareView(BaseModel):
    cancel_pickup: bool = False
    cancel_shipment_ids: list[UUID] = Field(default_factory=list)
    return_units: list[ReturnUnitView] = Field(default_factory=list)
    return_claims: list[ReturnClaimView] = Field(default_factory=list)


class TradeInRefusal(BaseModel):
    """Why the store did not hand over the new bike, in staff's words."""

    problem: str
    reason: str
    credit_kept: bool


class RepairWork(BaseModel):
    kind: Literal["part", "labour"]
    description: str
    amount_vnd: int


class OrderRepair(BaseModel):
    """What a payment for a finished repair paid for, instead of goods."""

    # None for a reader who cannot open the visit.
    visit_id: UUID | None
    lines: list[RepairWork]


class OrderDetail(BaseModel):
    id: UUID
    state: str
    cancelled: bool
    revision: int
    server_time: datetime
    # Unknown for an order from before the time was stored.
    placed_at: datetime | None
    deadline: datetime
    card_hold_until: datetime | None
    currency: str
    total_minor: int
    payment_status: PaymentStatus
    cash: CashPaymentView | None
    # Agreed at checkout; until the deposit is paid `cash` is still empty.
    deposit_minor: int
    bank: BankPaymentView | None
    collect_by: datetime | None = None
    fee_minor: int
    discount_minor: int
    reward_points: int
    reward_minor: int
    offer_points: int
    trade_in_minor: int
    trade_in_refusal: TradeInRefusal | None
    bring_old_bike: bool
    refunds: list["RefundView"]
    delivery: DeliveryContact | None
    shipments: list[OrderShipmentView]
    transfers: list[TransferView]
    lines: list[LineView]
    units: list[UnitView]
    appointment: PickupView | None
    pickup_store_id: int | None
    pickup_earliest_at: datetime | None
    workshop: list[WorkshopView]
    can_book: bool
    aftercare: AftercareView
    workshop_management: bool
    repair: OrderRepair | None


class SlotRequest(BaseModel):
    slot_id: int = Field(gt=0, le=2_147_483_647)
    revision: int = Field(gt=0)


class SlotEdit(BaseModel):
    store_id: int = Field(gt=0, le=2_147_483_647)
    starts_at: Annotated[datetime, AfterValidator(calendar_date)]
    ends_at: Annotated[datetime, AfterValidator(calendar_date)]
    capacity: int = Field(ge=0, le=2_147_483_647)
    closed: bool = False


class SlotUpdate(SlotEdit):
    revision: int = Field(gt=0)


class SlotView(SlotUpdate):
    id: int
    available: int


class ZoneEdit(BaseModel):
    lead_days: int = Field(ge=0, le=365)
    service_days: set[Literal[0, 1, 2, 3, 4, 5, 6]] = Field(min_length=1)
    revision: int = Field(ge=0)
    active: bool


class CoverageTerms(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    locality: str
    store_id: int
    lead_days: int
    service_days: list[int]
    revision: int


class CoverageView(CoverageTerms):
    active: bool


class ZoneView(CoverageTerms):
    name_vi: str | None
    name_en: str | None


class LocalityEdit(BaseModel):
    name_vi: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ]
    name_en: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ]
    revision: int = Field(ge=0)
    active: bool


class LocalityView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name_vi: str | None
    name_en: str | None
    active: bool
    revision: int
    coverage: list[CoverageView]


class LocalityPage(BaseModel):
    items: list[LocalityView]
    has_next: bool


class WeightBandEdit(BaseModel):
    fee_vnd: int = Field(ge=0, le=9_223_372_036_854_775_807)
    revision: int = Field(ge=0)


class PublicWeightBand(WeightBandEdit):
    model_config = ConfigDict(from_attributes=True)
    max_weight_grams: int


class WeightBandUpdate(WeightBandEdit):
    new_max_weight_grams: int | None = Field(
        default=None, gt=0, le=9_223_372_036_854_775_807
    )


class DispatchRequest(BaseModel):
    tracking: str = Field(min_length=1, max_length=180)


def owner_order(
    db: Database,
    order_id: UUID,
    request: Request,
    *,
    allow_grant: bool = False,
    lock: bool = True,
) -> Order:
    user = lock_login_user(request, db, lock=lock)
    guest = lock_guest(request, db, lock=lock)
    principals = {guest.id} if guest else set()
    if user is not None and user.role == "customer":
        principals.add(user.id)
    if not principals and not (allow_grant and request.cookies.get(grant_cookie)):
        raise HTTPException(401, detail={"code": "customer_session_required"})
    order = locked_order(db, order_id) if lock else db.get(Order, order_id)
    if order is not None:
        claim = db.get(OrderClaim, order.id)
        if claim is not None:
            if (
                user is not None
                and user.role == "customer"
                and user.id == claim.user_id
            ):
                return order
        elif order.principal in principals or (
            allow_grant and has_grant(db, request, order.id, lock=lock)
        ):
            return order
    raise HTTPException(404, detail={"code": "order_not_found"})


def account_order(db: Database, order_id: UUID, request: Request) -> Order:
    """The order, for the signed-in account that owns it; a guest link is not enough."""
    order = owner_order(db, order_id, request, allow_grant=True)
    if not owned_by_account(db, order, request):
        raise HTTPException(401, detail={"code": "order_owner_sign_in_required"})
    return order


def owned_by_account(db: Database, order: Order, request: Request) -> bool:
    user = lock_login_user(request, db)
    claim = db.get(OrderClaim, order.id)
    return (
        user is not None
        and user.role == "customer"
        and user.id == (claim.user_id if claim is not None else order.principal)
    )


def staff_user(
    request: Request, db: Database, *, admin_only: bool = False, lock: bool = True
) -> User:
    user = lock_login_user(request, db, lock=lock)
    if user is None or not (
        user.role == "admin" or user.role == "staff" and not admin_only
    ):
        raise HTTPException(403, detail={"code": "staff_access_required"})
    return user


def require_store(actor: User, store_id: int) -> None:
    if actor.role != "admin" and actor.store_id != store_id:
        raise HTTPException(404, detail={"code": "fulfilment_not_found"})


def staff_order(db: Database, order_id: UUID, *, lock: bool = True) -> Order:
    order = locked_order(db, order_id) if lock else db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, detail={"code": "order_not_found"})
    return order


def require_accepted(order: Order) -> None:
    if order.state != "kept":
        raise conflict("order_not_accepted")


def require_fit_cleared(db: Database, unit_ids: set[UUID]) -> None:
    if (
        db.scalar(
            select(Booking.id)
            .join(BookingUnit, BookingUnit.booking_id == Booking.id)
            .join(OrderUnit, OrderUnit.id == BookingUnit.unit_id)
            .outerjoin(FitNotice, FitNotice.booking_id == Booking.id)
            .where(
                OrderUnit.id.in_(unit_ids),
                OrderUnit.disposition == "active",
                FitNotice.resolution.is_(None),
                or_(
                    FitNotice.booking_id.is_not(None),
                    select(HardwareFitEvidence.id)
                    .where(
                        cast(HardwareFitEvidence.id, String) == Booking.fit_pin,
                        HardwareFitEvidence.withdrawn_at.is_not(None),
                    )
                    .exists(),
                ),
            )
            .limit(1)
        )
        is not None
    ):
        raise conflict("fit_withdrawal_unresolved")


def pickup_store(order: Order) -> int | None:
    return QuoteView.model_validate(order.snapshot["quote"]).pickup_store_id


def order_transfers(db: Database, order: Order) -> list[Transfer]:
    return list(
        db.scalars(
            select(Transfer)
            .where(Transfer.order_id == order.id)
            .order_by(Transfer.id)
            .with_for_update()
        )
    )


def pickup_units_active(db: Database, order: Order) -> bool:
    return (
        db.scalar(
            select(OrderUnit.id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(OrderLine.order_id == order.id, OrderUnit.disposition != "active")
            .limit(1)
        )
        is None
    )


def order_unit_ids(db: Database, order: Order) -> set[UUID]:
    return set(
        db.scalars(
            select(OrderUnit.id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(OrderLine.order_id == order.id)
        )
    )


def require_open_pickup(db: Database, order: Order, now: datetime) -> None:
    """Refuse what can stop a pickup after the goods were announced."""
    cash = cash_view(order, db.get(Payment, order.id))
    if cash is not None and cash.state == "cash_due" and now >= order.deadline:
        raise conflict("cash_deadline_passed")
    require_fit_cleared(db, order_unit_ids(db, order))


def pickup_open(db: Database, order: Order, now: datetime) -> bool:
    try:
        require_open_pickup(db, order, now)
    except HTTPException:
        return False
    return True


def pickup_announced(
    db: Database, order: Order, appointment: Appointment, now: datetime
) -> bool:
    return (
        appointment.state == "booked"
        and db.scalar(
            select(OrderHistory.id).where(
                OrderHistory.order_id == order.id, OrderHistory.operation == "ready"
            )
        )
        is not None
        and pickup_open(db, order, now)
    )


def require_announceable(
    db: Database, order: Order, appointment: Appointment | None, now: datetime
) -> None:
    """Goods wait at the store and nothing would stop their collection now."""
    require_accepted(order)
    if (
        appointment is None
        or appointment.state != "booked"
        or not pickup_units_active(db, order)
        # The arrival of transferred goods already mails the customer.
        or order_transfers(db, order)
    ):
        raise conflict("pickup_not_ready")
    # The goods still wait after a refund with a booking (a cancelled workshop service)
    # and after a reversal (a second capture, never the one that paid the order).
    if db.scalar(
        select(Refund.id)
        .where(
            Refund.order_id == order.id,
            Refund.booking_id.is_(None),
            ~Refund.operation.startswith("reversal:"),
        )
        .limit(1)
    ):
        raise conflict("order_refunded")
    require_open_pickup(db, order, now)
    if has_dependent_work(db, order_unit_ids(db, order)):
        raise conflict("goods_needed_by_booking")


def ready_to_book(transfers: list[Transfer], appointment: Appointment | None) -> bool:
    return (
        bool(transfers)
        and all(transfer.status == "arrived" for transfer in transfers)
        and (appointment is None or appointment.state == "released")
    )


def order_pickup_earliest(db: Database, order: Order, now: datetime) -> datetime:
    cart = CartView.model_validate(order.snapshot["cart"])
    work = db.execute(
        select(Booking.ends_at, Booking.completed_at)
        .where(
            Booking.order_id == order.id,
            Booking.state.in_(("booked", "checked_in", "completed")),
        )
        .where(
            select(BookingUnit.booking_id)
            .where(BookingUnit.booking_id == Booking.id)
            .exists()
        )
    )
    return earliest_pickup(
        now,
        datetime.fromisoformat(order.snapshot["reserved_at"])
        if "reserved_at" in order.snapshot
        else cart.server_time,
        any(item.includes_bike for item in cart.lines),
        [completed or ends for ends, completed in work],
    )


def record(
    db: Database,
    order: Order,
    operation: str,
    actor: UUID,
    now: datetime,
    *,
    details: dict[str, str | int] | None = None,
) -> None:
    order.revision += 1
    db.add(
        OrderHistory(
            order_id=order.id,
            operation=operation,
            actor_id=actor,
            recorded_at=now,
            details=details,
        )
    )
    sync_rewards(db, order)
    sync_trade_in(db, order)


def offer_points(db: Session, order_id: UUID) -> int:
    """What a personal offer gives for this order, less what a return took back."""
    given = db.scalar(select(PointClaim.points).where(PointClaim.order_id == order_id))
    taken = db.scalar(
        select(func.sum(RewardEntry.points)).where(
            RewardEntry.order_id == order_id,
            RewardEntry.kind == "reverse",
            RewardEntry.source.startswith("offer:"),
        )
    )
    return (given or 0) + int(taken or 0)


def counter_sale(db: Session, order_id: UUID) -> OrderHistory | None:
    """The hand-over of goods sold to a person at the desk; none for any other order."""
    return db.scalar(
        select(OrderHistory)
        .join(Appointment, Appointment.order_id == OrderHistory.order_id)
        .join(TillShift, TillShift.slot_id == Appointment.slot_id)
        .where(OrderHistory.order_id == order_id, OrderHistory.operation == "collect")
    )


def order_repair(db: Session, order_id: UUID) -> OrderRepair | None:
    paid = db.get(RepairPayment, order_id)
    if paid is None:
        return None
    # Finished work takes no newer quote, so the newest one is what was paid.
    newest = (
        select(func.max(RepairLine.version))
        .where(RepairLine.assessment_id == paid.assessment_id)
        .scalar_subquery()
    )
    return OrderRepair(
        visit_id=paid.assessment_id,
        lines=[
            RepairWork.model_validate(scope)
            for scope in db.scalars(
                select(RepairLine.scope)
                .where(
                    RepairLine.assessment_id == paid.assessment_id,
                    RepairLine.version == newest,
                )
                .order_by(RepairLine.ordinal)
            )
        ],
    )


def asked_at_desk(db: Session, actor: User, order: Order) -> None:
    """Staff ask for the buyer only where the buyer may have no way to ask."""
    store = pickup_store(order)
    if store is None:
        raise HTTPException(404, detail={"code": "fulfilment_not_found"})
    require_store(actor, store)
    if counter_sale(db, order.id) is None:
        raise conflict("customer_asks_online")


def order_cancelled() -> ColumnElement[bool]:
    """An order of which every item and visit was cancelled, none handed over.

    Goods that could not be delivered are coming back, so their order is cancelled too.
    A refused handover cancels the order, also when a visit was checked in and stays.
    """
    items = select(OrderUnit.id).join(OrderLine).where(OrderLine.order_id == Order.id)
    goods_cancelled = and_(
        items.exists(),
        ~items.where(OrderUnit.disposition == "active").exists(),
        ~exists().where(
            Shipment.order_id == Order.id,
            Shipment.status.not_in(("cancelled", "returning", "returned")),
        ),
        ~exists().where(
            Appointment.order_id == Order.id, Appointment.state == "collected"
        ),
        or_(
            ~exists().where(
                Booking.order_id == Order.id,
                Booking.state.not_in(("cancelled_by_customer", "cancelled_by_shop")),
            ),
            exists().where(
                OrderHistory.order_id == Order.id,
                OrderHistory.details.has_key("trade_in_problem"),
            ),
        ),
    )
    return or_(
        goods_cancelled,
        and_(
            Order.state == "closed",
            exists().where(
                OrderHistory.order_id == Order.id,
                OrderHistory.operation == "cancel_card_hold",
            ),
        ),
    )


def cancelled_orders(db: Session, order_ids: list[UUID]) -> set[UUID]:
    return set(
        db.scalars(select(Order.id).where(Order.id.in_(order_ids), order_cancelled()))
    )


def trade_in_refusal(db: Session, order: Order) -> TradeInRefusal | None:
    found = db.scalar(
        select(OrderHistory.details).where(
            OrderHistory.order_id == order.id,
            OrderHistory.details.has_key("trade_in_problem"),
        )
    )
    return found and TradeInRefusal(
        problem=found["trade_in_problem"],
        reason=found["reason"],
        credit_kept=bool(found["credit_kept"]),
    )


def last_opening(
    db: Session, store_id: int, deadline: datetime, now: datetime
) -> datetime | None:
    """When the store last closes before a deadline that falls outside its hours."""
    end = deadline.astimezone(local_time)
    days = db.scalars(
        select(WorkshopDay)
        .where(
            WorkshopDay.store_id == store_id,
            WorkshopDay.day.between(now.astimezone(local_time).date(), end.date()),
        )
        .order_by(WorkshopDay.day.desc())
    ).all()
    # Nobody planned the last day yet, so the store may be open then.
    if not days or days[0].day != end.date():
        return None
    for row in days:
        midnight = datetime.combine(row.day, time(), local_time)
        for opens, closes in sorted(row.intervals, reverse=True):
            closing = midnight + timedelta(minutes=closes)
            if midnight + timedelta(minutes=opens) < end:
                return closing if now < closing < end else None
    return None


@router.get("/orders/{order_id}")
def get_order(
    order_id: UUID, request: Request, response: Response, db: Database
) -> OrderDetail:
    from tori.aftercare import aftercare_view

    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        transfers = order_transfers(db, order)
        shipments = list(
            db.scalars(
                select(Shipment)
                .where(Shipment.order_id == order.id)
                .order_by(Shipment.id)
            )
        )
        lines = db.scalars(
            select(OrderLine)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderLine.id)
        ).all()
        units = list(
            db.scalars(
                select(OrderUnit)
                .where(OrderUnit.line_id.in_([line.id for line in lines]))
                .order_by(OrderUnit.line_id, OrderUnit.ordinal)
            )
        )
        appointment = db.get(Appointment, order.id)
        slot = db.get(PickupSlot, appointment.slot_id) if appointment else None
        now = database_time(db)
        quote = QuoteView.model_validate(order.snapshot["quote"])
        repair = order_repair(db, order.id)
        if repair is not None:
            visit = db.get_one(Assessment, repair.visit_id)
            readers = (lock_login_user(request, db), lock_guest(request, db))
            # The email link opens the order, but not the visit.
            if visit.principal not in [row.id for row in readers if row]:
                repair.visit_id = None
        try:
            request.app.url_path_for("get_booking", booking_id=order.id)
            workshop_management = True
        except NoMatchFound:
            workshop_management = False
        can_book = (
            order.state == "kept"
            and ready_to_book(transfers, appointment)
            and pickup_units_active(db, order)
        )
        refunds = list(
            db.scalars(
                select(Refund).where(Refund.order_id == order.id).order_by(Refund.id)
            )
        )
        payment = db.get(Payment, order.id)
        order_state = view(order, now).state
        cash = cash_view(order, payment)
        store_id = pickup_store(order)
        return OrderDetail(
            id=order.id,
            state=order_state,
            cancelled=order.id in cancelled_orders(db, [order.id]),
            revision=order.revision,
            server_time=now,
            placed_at=order.snapshot.get("reserved_at"),
            deadline=order.deadline,
            card_hold_until=card_hold_until(order, payment)
            if now < order.deadline
            else None,
            currency=order.currency,
            total_minor=order.total_minor,
            payment_status=customer_payment_status(
                order_state, order.total_minor, payment, refunds
            ),
            cash=cash,
            deposit_minor=quote.deposit_minor,
            bank=bank_view(db, order, now),
            collect_by=last_opening(db, store_id, order.deadline, now)
            if store_id and cash and cash.state == "cash_due"
            else None,
            fee_minor=quote.fee_minor,
            discount_minor=quote.discount_minor,
            reward_points=quote.reward_points,
            reward_minor=quote.reward_minor,
            offer_points=offer_points(db, order.id),
            refunds=[RefundView.model_validate(refund) for refund in refunds],
            trade_in_minor=quote.trade_in_minor,
            trade_in_refusal=trade_in_refusal(db, order)
            if quote.trade_in_minor
            else None,
            delivery=delivery_contact(order),
            bring_old_bike=order_state != "closed" and awaits_old_bike(db, order),
            shipments=[
                OrderShipmentView(
                    **ShipmentView.model_validate(shipment).model_dump(),
                    estimate=shipment_estimate(db, order, shipment, now),
                )
                for shipment in shipments
            ],
            transfers=[TransferView.model_validate(transfer) for transfer in transfers],
            appointment=PickupView(
                slot_id=appointment.slot_id,
                state=appointment.state,
                starts_at=slot.starts_at if slot else None,
                ready=pickup_announced(db, order, appointment, now),
            )
            if appointment
            else None,
            pickup_store_id=store_id,
            workshop=[
                WorkshopView.model_validate(booking).model_copy(
                    update=service_names(db, booking)
                )
                for booking in db.scalars(
                    select(Booking)
                    .where(Booking.order_id == order.id)
                    .order_by(Booking.starts_at, Booking.id)
                )
            ],
            lines=[LineView.model_validate(line) for line in lines],
            units=[UnitView.model_validate(unit) for unit in units],
            aftercare=aftercare_view(db, order, shipments, units, appointment, now),
            workshop_management=workshop_management,
            repair=repair,
            can_book=can_book,
            pickup_earliest_at=order_pickup_earliest(db, order, now)
            if can_book
            else None,
        )


@router.post("/orders/{order_id}/appointments", dependencies=mutation)
def book_appointment(
    order_id: UUID,
    data: SlotRequest,
    request: Request,
    response: Response,
    db: Database,
) -> BookingView:
    response.headers["Cache-Control"] = "no-store"
    expire_due(db.get_bind())
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        if order.state != "kept":
            raise conflict("order_not_accepted")
        transfers = order_transfers(db, order)
        appointment = db.get(Appointment, order.id, with_for_update=True)
        if (
            appointment is not None
            and appointment.state == "booked"
            and appointment.slot_id == data.slot_id
        ):
            return BookingView(slot_id=appointment.slot_id, state=appointment.state)
        if order.revision != data.revision:
            raise conflict("order_changed", revision=order.revision)
        if not ready_to_book(transfers, appointment) or not pickup_units_active(
            db, order
        ):
            raise conflict("pickup_not_ready")
        slot = db.get(PickupSlot, data.slot_id, with_for_update=True)
        now = database_time(db)
        earliest = order_pickup_earliest(db, order, now)
        if slot is None or not slot_available(
            db, slot, now, earliest, pickup_store(order)
        ):
            raise conflict("slot_unavailable", revision=order.revision)
        if appointment is None:
            db.add(Appointment(order_id=order.id, slot_id=slot.id, state="booked"))
        else:
            appointment.slot_id = slot.id
            appointment.state = "booked"
        record(db, order, f"book:{order.revision}", order.principal, now)
        return BookingView(slot_id=slot.id, state="booked")


@router.get("/zones")
def zones(db: Database) -> list[ZoneView]:
    rows = db.execute(
        select(DeliveryCoverage, DeliveryLocality.name_vi, DeliveryLocality.name_en)
        .join(DeliveryLocality)
        .where(DeliveryCoverage.active, DeliveryLocality.active)
        .order_by(DeliveryCoverage.locality, DeliveryCoverage.store_id)
    )
    return [
        ZoneView(
            **CoverageTerms.model_validate(route).model_dump(),
            name_vi=name_vi,
            name_en=name_en,
        )
        for route, name_vi, name_en in rows
    ]


class ProductDelivery(BaseModel):
    """One piece sent to one area; without a way to send it, the checkout's reason."""

    estimate: DeliveryEstimate | None = None
    fee_vnd: int | None = None
    fee_usd_minor: int | None = None
    refusal: (
        Literal[
            "delivery_unserved",
            "stock_unavailable",
            "delivery_weight_missing",
            "delivery_weight_unserved",
        ]
        | None
    ) = None


@router.get("/delivery-estimate")
def product_estimate(sku: str, locality: str, db: Database) -> ProductDelivery | None:
    """For one item ordered now; nothing for an unknown item."""
    item = db.execute(
        select(Variant, Product.kind)
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.sku == sku)
    ).one_or_none()
    if item is None:
        return None
    variant, kind = item
    served = db.scalars(
        select(DeliveryCoverage)
        .join(DeliveryLocality)
        .where(
            DeliveryCoverage.locality == locality,
            DeliveryCoverage.active,
            DeliveryLocality.active,
        )
    ).all()
    if not served:
        return ProductDelivery(refusal="delivery_unserved")
    stocked = set(
        db.scalars(
            select(Inventory.store_id)
            .join(Variant, Variant.id == Inventory.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(Inventory.variant_id == variant.id)
            .group_by(Inventory.store_id)
            .having(func.sum(sellable_quantity()) > 0)
        )
    )
    routes = [route for route in served if route.store_id in stocked]
    if not routes:
        return ProductDelivery(refusal="stock_unavailable")
    if variant.weight_grams is None:
        return ProductDelivery(refusal="delivery_weight_missing")
    band = band_for(variant.weight_grams, shipping_bands(db, locality, lock=False))
    if band is None:
        return ProductDelivery(refusal="delivery_weight_unserved")
    now = database_time(db)
    today = now.astimezone(local_time).date()
    # Checkout sends the item from the same store: the soonest one that has it.
    route = min(routes, key=lambda row: (promised_date(today, row), row.store_id))
    ready = None
    if kind == "bike":
        preparation = earliest_pickup(now, now, True, [])
        slot = first_pickup_slot(db, route.store_id, now, preparation, 0)
        ready = (slot.starts_at if slot else preparation).astimezone(local_time).date()
    rate = charge_rate(db, today)
    return ProductDelivery(
        estimate=estimate(
            db, route, promised_date(today, route), today, now, ready=ready
        ),
        fee_vnd=band.fee_vnd,
        fee_usd_minor=charge_minor(band.fee_vnd, rate) if rate else None,
    )


def locality_views(db: Database, rows: list[DeliveryLocality]) -> list[LocalityView]:
    coverage: dict[str, list[CoverageView]] = {row.code: [] for row in rows}
    if coverage:
        for route in db.scalars(
            select(DeliveryCoverage)
            .where(DeliveryCoverage.locality.in_(coverage))
            .order_by(DeliveryCoverage.store_id)
        ):
            coverage[route.locality].append(CoverageView.model_validate(route))
    return [
        LocalityView(
            code=row.code,
            name_vi=row.name_vi,
            name_en=row.name_en,
            active=row.active,
            revision=row.revision,
            coverage=coverage[row.code],
        )
        for row in rows
    ]


@router.get("/admin/zones")
def admin_zones(
    request: Request,
    db: Database,
    search: Annotated[str, Query(alias="q", max_length=128)] = "",
    status: Literal["all", "active", "inactive"] = "all",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> LocalityPage:
    with db.begin():
        staff_user(request, db)
        query = select(DeliveryLocality)
        if term := search.strip():
            query = query.where(
                or_(
                    *(
                        column.icontains(term, autoescape=True)
                        for column in (
                            DeliveryLocality.code,
                            DeliveryLocality.name_vi,
                            DeliveryLocality.name_en,
                        )
                    )
                )
            )
        if status != "all":
            query = query.where(DeliveryLocality.active == (status == "active"))
        rows = list(
            db.scalars(
                query.order_by(DeliveryLocality.code).offset(offset).limit(limit + 1)
            )
        )
        return LocalityPage(
            items=locality_views(db, rows[:limit]), has_next=len(rows) > limit
        )


@router.put("/admin/zones/{locality}", dependencies=mutation)
def update_locality(
    locality: str, data: LocalityEdit, request: Request, db: Database
) -> LocalityView:
    if not locality.strip() or len(locality) > 128:
        raise HTTPException(422, detail={"code": "invalid_zone"})
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if data.revision == 0:
            if not locality.isascii() or not all(
                part.isalnum() for part in locality.split("-")
            ):
                raise HTTPException(422, detail={"code": "invalid_zone"})
            created = db.scalar(
                insert(DeliveryLocality)
                .values(
                    code=locality,
                    name_vi=data.name_vi,
                    name_en=data.name_en,
                    active=data.active,
                )
                .on_conflict_do_nothing()
                .returning(DeliveryLocality)
            )
            if created is not None:
                audit_change(
                    db,
                    actor.id,
                    "delivery.coverage",
                    subject_id=locality,
                    target=named(created) or locality,
                    changes=changed(
                        None, fields(created, "name_vi", "name_en", "active")
                    ),
                )
                return locality_views(db, [created])[0]
        row = db.get(DeliveryLocality, locality, with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "zone_not_found"})
        if row.revision != data.revision:
            raise conflict("zone_changed", revision=row.revision)
        target = named(row) or locality
        before = fields(row, "name_vi", "name_en", "active")
        row.name_vi = data.name_vi
        row.name_en = data.name_en
        row.active = data.active
        row.revision += 1
        audit_change(
            db,
            actor.id,
            "delivery.coverage",
            subject_id=locality,
            target=target,
            changes=changed(before, fields(row, "name_vi", "name_en", "active")),
        )
        return locality_views(db, [row])[0]


class StoreView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name_vi: str
    name_en: str


@router.get("/stores")
def stores(db: Database) -> list[StoreView]:
    return [
        StoreView.model_validate(store)
        for store in db.scalars(select(Store).order_by(Store.id))
    ]


@router.get("/pickup-slots")
def pickup_slots(store_id: int, db: Database) -> list[SlotView]:
    if store_id < 1 or store_id > 2_147_483_647:
        raise HTTPException(422, detail={"code": "unknown_store"})
    taken = (
        select(func.count())
        .select_from(Appointment)
        .where(
            Appointment.slot_id == PickupSlot.id,
            Appointment.state.in_(("held", "booked")),
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(PickupSlot, taken)
        .where(
            PickupSlot.store_id == store_id,
            PickupSlot.starts_at > func.clock_timestamp(),
            ~PickupSlot.closed,
        )
        .order_by(PickupSlot.starts_at, PickupSlot.id)
    )
    return [
        SlotView(
            id=slot.id,
            revision=slot.revision,
            store_id=slot.store_id,
            starts_at=slot.starts_at,
            ends_at=slot.ends_at,
            closed=slot.closed,
            capacity=slot.capacity,
            available=max(0, slot.capacity - count),
        )
        for slot, count in rows
    ]


def validate_slot(db: Database, data: SlotEdit) -> None:
    if (
        data.starts_at.utcoffset() is None
        or data.ends_at.utcoffset() is None
        or data.starts_at >= data.ends_at
    ):
        raise HTTPException(422, detail={"code": "invalid_slot_window"})
    if db.get(Store, data.store_id) is None:
        raise HTTPException(422, detail={"code": "unknown_store"})


@router.post(
    "/admin/pickup-slots",
    status_code=201,
    dependencies=mutation,
)
def add_slot(data: SlotEdit, request: Request, db: Database) -> SlotView:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        validate_slot(db, data)
        slot = PickupSlot(**data.model_dump())
        db.add(slot)
        db.flush()
        db.flush()
        audit_change(
            db,
            actor.id,
            "pickup.slot",
            subject_id=slot.id,
            store_id=slot.store_id,
            changes=changed(None, fields(slot, "starts_at", "ends_at", "capacity")),
        )
        return SlotView(
            id=slot.id,
            revision=slot.revision,
            **data.model_dump(),
            available=data.capacity,
        )


@router.put("/admin/zones/{locality}/{store_id}", dependencies=mutation)
def update_coverage(
    locality: str, store_id: int, data: ZoneEdit, request: Request, db: Database
) -> CoverageView:
    if (
        not locality.strip()
        or len(locality) > 128
        or not 1 <= store_id <= 2_147_483_647
    ):
        raise HTTPException(422, detail={"code": "invalid_zone"})
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if db.get(Store, store_id) is None:
            raise HTTPException(422, detail={"code": "unknown_store"})
        parent = db.get(DeliveryLocality, locality, with_for_update=True)
        if parent is None:
            raise HTTPException(404, detail={"code": "zone_not_found"})
        route = db.get(DeliveryCoverage, (locality, store_id), with_for_update=True)
        revision = route.revision if route is not None else 0
        if data.revision != revision:
            raise conflict("zone_changed", revision=revision)
        before = fields(route, "lead_days", "service_days", "active") if route else None
        if route is None:
            route = DeliveryCoverage(locality=locality, store_id=store_id)
            db.add(route)
        route.revision = revision + 1
        route.lead_days = data.lead_days
        route.service_days = sorted(data.service_days)
        route.active = data.active
        audit_change(
            db,
            actor.id,
            "delivery.coverage",
            subject_id=locality,
            store_id=store_id,
            target=named(parent) or locality,
            changes=changed(
                before, fields(route, "lead_days", "service_days", "active")
            ),
        )
        return CoverageView.model_validate(route)


@router.get("/zones/{locality}/weight-bands")
def get_weight_bands(locality: str, db: Database) -> list[PublicWeightBand]:
    rows = db.scalars(
        select(ShippingWeightBand)
        .where(ShippingWeightBand.locality == locality, ShippingWeightBand.active)
        .order_by(ShippingWeightBand.max_weight_grams)
    )
    return [PublicWeightBand.model_validate(row) for row in rows]


@router.put(
    "/admin/zones/{locality}/weight-bands/{max_weight_grams}",
    dependencies=mutation,
)
def update_weight_band(
    locality: str,
    max_weight_grams: int,
    data: WeightBandUpdate,
    request: Request,
    db: Database,
) -> PublicWeightBand:
    if not 1 <= max_weight_grams <= 9_223_372_036_854_775_807:
        raise HTTPException(422, detail={"code": "invalid_weight_band"})
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        parent = db.get(DeliveryLocality, locality, with_for_update=True)
        if parent is None:
            raise HTTPException(404, detail={"code": "zone_not_found"})
        band = db.get(
            ShippingWeightBand, (locality, max_weight_grams), with_for_update=True
        )
        revision = band.revision if band is not None and band.active else 0
        if revision != data.revision:
            raise conflict("weight_band_changed", revision=revision)
        fee = band.fee_vnd if band is not None and band.active else None
        new_max = data.new_max_weight_grams or max_weight_grams
        next_revision = (band.revision if band is not None else 0) + 1
        if new_max != max_weight_grams:
            if band is None or not band.active:
                raise HTTPException(404, detail={"code": "weight_band_not_found"})
            lower, upper = sorted((max_weight_grams, new_max))
            if (
                db.scalar(
                    select(ShippingWeightBand.max_weight_grams)
                    .where(
                        ShippingWeightBand.locality == locality,
                        ShippingWeightBand.active,
                        ShippingWeightBand.max_weight_grams != max_weight_grams,
                        ShippingWeightBand.max_weight_grams.between(lower, upper),
                    )
                    .limit(1)
                )
                is not None
            ):
                raise conflict("weight_band_overlap", revision=band.revision)
            band.active = False
            band.revision = next_revision
            band = db.get(ShippingWeightBand, (locality, new_max), with_for_update=True)
        if band is None:
            band = ShippingWeightBand(
                locality=locality,
                max_weight_grams=new_max,
                revision=0,
            )
            db.add(band)
        band.fee_vnd = data.fee_vnd
        band.revision = max(next_revision, band.revision + 1)
        band.active = True
        audit_change(
            db,
            actor.id,
            "delivery.fee",
            subject_id=locality,
            target=named(parent) or locality,
            changes={
                **changed(
                    {"fee_vnd": fee} if fee is not None else None,
                    {"fee_vnd": band.fee_vnd},
                ),
                "max_weight_grams": [max_weight_grams, new_max]
                if new_max != max_weight_grams
                else [new_max],
            },
        )
        return PublicWeightBand.model_validate(band)


@router.delete(
    "/admin/zones/{locality}/weight-bands/{max_weight_grams}",
    status_code=204,
    dependencies=mutation,
)
def remove_weight_band(
    locality: str, max_weight_grams: int, revision: int, request: Request, db: Database
) -> Response:
    if not 1 <= max_weight_grams <= 9_223_372_036_854_775_807:
        raise HTTPException(422, detail={"code": "invalid_weight_band"})
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        parent = db.get(DeliveryLocality, locality, with_for_update=True)
        if parent is None:
            raise HTTPException(404, detail={"code": "zone_not_found"})
        band = db.get(
            ShippingWeightBand, (locality, max_weight_grams), with_for_update=True
        )
        if band is None or not band.active:
            raise HTTPException(404, detail={"code": "weight_band_not_found"})
        if band.revision != revision:
            raise conflict("weight_band_changed", revision=band.revision)
        band.active = False
        band.revision += 1
        audit_change(
            db,
            actor.id,
            "delivery.fee_remove",
            subject_id=locality,
            target=named(parent) or locality,
            changes={
                "fee_vnd": [band.fee_vnd, None],
                "max_weight_grams": [max_weight_grams],
            },
        )
    return Response(status_code=204)


@router.put("/admin/pickup-slots/{slot_id}", dependencies=mutation)
def update_slot(
    slot_id: int, data: SlotUpdate, request: Request, db: Database
) -> SlotView:
    expire_due(db.get_bind())
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        validate_slot(db, data)
        if not 1 <= slot_id <= 2_147_483_647:
            raise HTTPException(422, detail={"code": "invalid_slot_id"})
        slot = db.get(PickupSlot, slot_id, with_for_update=True)
        if slot is None:
            raise HTTPException(404, detail={"code": "slot_not_found"})
        if slot.revision != data.revision:
            raise conflict("slot_changed", revision=slot.revision)
        count = occupied(db, slot.id)
        if (
            count > data.capacity
            or count
            and (
                data.closed
                or data.store_id != slot.store_id
                or data.starts_at != slot.starts_at
                or data.ends_at != slot.ends_at
            )
        ):
            raise conflict("slot_in_use")
        terms = data.model_dump(exclude={"revision"})
        before: dict[AuditField, Any] = {
            **fields(slot, "starts_at", "ends_at", "capacity", "closed"),
            "store": store_names(db, slot.store_id),
        }
        for field, value in terms.items():
            setattr(slot, field, value)
        slot.revision += 1
        after: dict[AuditField, Any] = {
            **fields(slot, "starts_at", "ends_at", "capacity", "closed"),
            "store": store_names(db, slot.store_id),
        }
        audit_change(
            db,
            actor.id,
            "pickup.slot",
            subject_id=slot_id,
            store_id=slot.store_id,
            # Its time is the name of a slot, also when that stays.
            changes={
                "starts_at": [slot.starts_at.isoformat()],
                **changed(before, after),
            },
        )
        return SlotView(
            id=slot.id, revision=slot.revision, **terms, available=data.capacity - count
        )


def locked_shipment(
    db: Database, order_id: UUID, shipment_id: UUID, actor: User
) -> Shipment:
    shipment = db.get(Shipment, shipment_id, with_for_update=True)
    if shipment is None or shipment.order_id != order_id:
        raise HTTPException(404, detail={"code": "fulfilment_not_found"})
    require_store(actor, shipment.store_id)
    return shipment


@router.post(
    "/admin/orders/{order_id}/shipments/{shipment_id}/dispatch", dependencies=mutation
)
def dispatch(
    order_id: UUID,
    shipment_id: UUID,
    data: DispatchRequest,
    request: Request,
    response: Response,
    db: Database,
) -> ShipmentView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        require_accepted(order)
        if shipment.shipped_at is not None and shipment.tracking == data.tracking:
            return ShipmentView.model_validate(shipment)
        send_parcel(db, actor, order, shipment, data.tracking)
        return ShipmentView.model_validate(shipment)


def send_parcel(
    db: Database, actor: User, order: Order, shipment: Shipment, tracking: str | None
) -> None:
    """The parcel leaves the store; a simulated ride has no tracking number."""
    payment = cash_view(order, db.get(Payment, order.id))
    if payment is not None and database_time(db) >= order.deadline:
        raise conflict("cash_deadline_passed")
    if shipment.status != "preparing":
        raise conflict("shipment_not_dispatchable", revision=order.revision)
    unit_ids = set(
        db.scalars(select(OrderUnit.id).where(OrderUnit.shipment_id == shipment.id))
    )
    require_fit_cleared(db, unit_ids)
    if has_dependent_work(db, unit_ids):
        raise conflict("goods_needed_by_booking")
    now = database_time(db)
    shipment.status = "shipped"
    shipment.tracking = tracking
    shipment.shipped_at = now
    record(db, order, f"dispatch:{shipment.id}", actor.id, now)
    audit_change(
        db,
        actor.id,
        "shipment.dispatch",
        subject_id=shipment.id,
        store_id=shipment.store_id,
        order_id=order.id,
        changes={"state": ["preparing", "shipped"]},
    )
    queue(
        db,
        order,
        # Its own kind: the mail worker of an older release would speak of a number.
        "notify_shipped" if tracking is not None else "notify_shipped_simulated",
        f":{shipment.id}",
        shipment_id=str(shipment.id),
    )


@router.post(
    "/admin/orders/{order_id}/shipments/{shipment_id}/deliver", dependencies=mutation
)
def deliver(
    order_id: UUID,
    shipment_id: UUID,
    request: Request,
    response: Response,
    db: Database,
) -> ShipmentView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        require_accepted(order)
        if cash_view(order, db.get(Payment, order.id)) is not None:
            raise conflict("cash_confirmation_required")
        if shipment.status == "delivered":
            return ShipmentView.model_validate(shipment)
        if shipment.status != "shipped":
            raise conflict("shipment_not_deliverable", revision=order.revision)
        now = database_time(db)
        shipment.status = "delivered"
        shipment.delivered_at = now
        record(db, order, f"deliver:{shipment.id}", actor.id, now)
        audit_change(
            db,
            actor.id,
            "shipment.deliver",
            subject_id=shipment.id,
            store_id=shipment.store_id,
            order_id=order.id,
            changes={"state": ["shipped", "delivered"]},
        )
        queue(
            db,
            order,
            "notify_delivered",
            f":{shipment.id}",
            shipment_id=str(shipment.id),
        )
        return ShipmentView.model_validate(shipment)


@router.post(
    "/admin/orders/{order_id}/transfers/{transfer_id}/{action}", dependencies=mutation
)
def transfer_action(
    order_id: UUID,
    transfer_id: UUID,
    action: Literal["dispatch", "receive"],
    request: Request,
    response: Response,
    db: Database,
) -> TransferView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        transfers = order_transfers(db, order)
        transfer = next((row for row in transfers if row.id == transfer_id), None)
        if transfer is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        now = database_time(db)
        if action == "dispatch":
            require_store(actor, transfer.source_store_id)
            require_accepted(order)
            if transfer.sent_at is None:
                if transfer.status != "allocated":
                    raise conflict("transfer_not_dispatchable")
                transfer.sent_at = now
                transfer.status = "in_transit"
                audit_change(
                    db,
                    actor.id,
                    "transfer.update",
                    subject_id=transfer.id,
                    store_id=transfer.source_store_id,
                    order_id=order.id,
                    target=store_names(db, transfer.destination_store_id),
                    changes={"state": ["allocated", "in_transit"]},
                )
                record(db, order, f"transfer_dispatch:{transfer.id}", actor.id, now)
        else:
            require_store(actor, transfer.destination_store_id)
            require_accepted(order)
            if transfer.received_at is None:
                if transfer.status != "in_transit":
                    raise conflict("transfer_not_receivable")
                transfer.received_at = now
                transfer.received_by = actor.id
                transfer.status = "arrived"
                audit_change(
                    db,
                    actor.id,
                    "transfer.update",
                    subject_id=transfer.id,
                    store_id=transfer.source_store_id,
                    order_id=order.id,
                    target=store_names(db, transfer.destination_store_id),
                    changes={"state": ["in_transit", "arrived"]},
                )
                record(db, order, f"transfer_receive:{transfer.id}", actor.id, now)
                deferred = [
                    (unit, variant, transfer.destination_store_id)
                    for unit, variant in lock_units(db, order)
                    if unit.transfer_id == transfer.id
                    and unit.disposition == "awaiting_receipt"
                ]
                restore_stock(db, order, f"cancelled_arrival:{transfer.id}", deferred)
                if all(
                    row.status == "arrived" for row in transfers
                ) and pickup_units_active(db, order):
                    queue(db, order, "invite_pickup")
        return TransferView.model_validate(transfer)


class CollectRequest(BaseModel):
    # The old bike is here and matches its quote.
    trade_in_confirmed: bool = False


@router.post("/admin/orders/{order_id}/collect", dependencies=mutation)
def collect(
    order_id: UUID,
    request: Request,
    response: Response,
    db: Database,
    data: CollectRequest | None = None,
) -> BookingView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        store_id = pickup_store(order)
        if store_id is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        require_store(actor, store_id)
        require_accepted(order)
        if cash_view(order, db.get(Payment, order.id)) is not None:
            raise conflict("cash_confirmation_required")
        appointment = db.get(Appointment, order.id, with_for_update=True)
        if appointment is None or appointment.state not in ("booked", "collected"):
            raise conflict("pickup_not_ready")
        if appointment.state == "booked":
            require_old_bike(db, order, data is not None and data.trade_in_confirmed)
            complete_pickup(db, order, appointment)
            audit_change(
                db,
                actor.id,
                "order.collect",
                subject_id=order.id,
                store_id=store_id,
                order_id=order.id,
                changes={"state": ["booked", "collected"]},
            )
            record(db, order, "collect", actor.id, database_time(db))
        return BookingView(slot_id=appointment.slot_id, state=appointment.state)


@router.post("/admin/orders/{order_id}/ready", dependencies=mutation)
def announce_ready(
    order_id: UUID, request: Request, response: Response, db: Database
) -> BookingView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        # This row lock makes the second of two presses see the first one's record.
        order = staff_order(db, order_id)
        store_id = pickup_store(order)
        if store_id is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        require_store(actor, store_id)
        appointment = db.get(Appointment, order.id, with_for_update=True)
        now = database_time(db)
        require_announceable(db, order, appointment, now)
        assert appointment is not None
        if not pickup_announced(db, order, appointment, now):
            audit_change(
                db,
                actor.id,
                "order.ready",
                subject_id=order.id,
                store_id=store_id,
                order_id=order.id,
                changes={"state": ["booked", "ready_to_collect"]},
            )
            record(db, order, "ready", actor.id, now)
            queue(db, order, "invite_pickup")
        return BookingView(slot_id=appointment.slot_id, state=appointment.state)


def complete_pickup(db: Database, order: Order, appointment: Appointment) -> None:
    unit_ids = {unit.id for unit, _ in lock_units(db, order)}
    require_fit_cleared(db, unit_ids)
    if has_dependent_work(db, unit_ids):
        raise conflict("goods_needed_by_booking")
    db.get(PickupSlot, appointment.slot_id, with_for_update=True)
    appointment.state = "collected"
    # The old quote paid for the bike: a higher price still waiting has no use.
    db.execute(
        update(TradeIn)
        .where(TradeIn.order_id == order.id)
        .values(proposed_vnd=None, proposed_note=None, proposed_by=None)
    )
