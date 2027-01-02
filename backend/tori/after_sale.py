"""After a purchase: test rides, the free first-year service and trade-in credit."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.account_mail import notify_account
from tori.admin_audit import audit_change
from tori.aftercare import action_digest, cancel_goods, replay
from tori.auth import client_address
from tori.availability import sellable_quantity, sellable_variant
from tori.booking_api import (
    AssessmentRequest,
    BookingDetail,
    booking_detail,
    create_visit,
)
from tori.checkout import conflict, lock_login_user
from tori.db import Database, LongDatabase
from tori.fulfilment import (
    mutation,
    owned_by_account,
    owner_order,
    pickup_store,
    require_accepted,
    require_store,
    staff_order,
    staff_user,
)
from tori.handover import pending, received, swap
from tori.models import (
    Appointment,
    Assessment,
    Booking,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    PreOwnedBike,
    Product,
    ProductTranslation,
    ReturnClaim,
    ReturnPhoto,
    Service,
    Store,
    TradeIn,
    User,
    Variant,
)
from tori.order_access import account_deleted
from tori.orders import IdempotencyKey
from tori.product_photos import read_body
from tori.rates import database_time
from tori.return_photos import finish_upload, new_upload, photo_response
from tori.staff_desk import order_scope, trade_in_scope
from tori.trade_in_credit import (
    first_old_bike_receipts,
    old_bike_order,
    old_bike_receipts,
    photos_by_trade_in,
    quote_ends,
    quote_validity,
    resales_by_trade_in,
)
from tori.trade_in_photo_review import inspect_trade_in
from tori.workshop import booking_names

router = APIRouter()


def names(db: Session, products: list[Product]) -> dict[int, dict[str, str]]:
    found = {
        (product_id, locale): name
        for product_id, locale, name in db.execute(
            select(
                ProductTranslation.product_id,
                ProductTranslation.locale,
                ProductTranslation.name,
            ).where(
                ProductTranslation.product_id.in_({product.id for product in products})
            )
        )
    }
    return {
        product.id: {
            f"name_{locale}": found.get((product.id, locale), product.slug)
            for locale in ("en", "vi")
        }
        for product in products
    }


# Test rides


class TestRideBike(BaseModel):
    variant_id: int
    sku: str
    product: str
    name_en: str
    name_vi: str
    size: str | None
    finish: str | None
    store_id: int
    available: int


# Every bike of a large shop is megabytes; the page then sends the visitor to the bikes.
# shortcut: the first in the alphabet, let the visitor search here once that is too few.
most_rides = 500


def bike_stock() -> Select[Variant, Product, int, int]:
    available = func.sum(sellable_quantity())
    return (
        select(Variant, Product, Inventory.store_id, available)
        .join(Product, Product.id == Variant.product_id)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .where(Product.kind == "bike", sellable_variant())
        .group_by(Variant.id, Product.id, Inventory.store_id)
        .having(available > 0)
    )


@router.get("/test-rides/bikes")
def test_ride_bikes(
    db: Database,
    response: Response,
    store_id: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
    product: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
) -> list[TestRideBike]:
    """Bikes a store has on the floor today, so there is one to ride."""
    response.headers["Cache-Control"] = "no-store"
    offered = select(Service.active).where(Service.code == "test-ride")
    query = (
        bike_stock()
        .where(offered.scalar_subquery())
        .order_by(Product.slug, Variant.size, Inventory.store_id, Variant.id)
    )
    if store_id is not None:
        query = query.where(Inventory.store_id == store_id)
    if product is not None:
        query = query.where(Product.slug == product)
    else:
        query = query.limit(most_rides)
    rows = db.execute(query).all()
    if not rows and not db.scalar(offered):
        raise HTTPException(404, detail={"code": "service_unavailable"})
    named = names(db, [row for _, row, _, _ in rows])
    return [
        TestRideBike(
            variant_id=variant.id,
            sku=variant.sku,
            product=row.slug,
            size=variant.size,
            finish=variant.finish,
            store_id=store,
            available=count,
            **named[row.id],
        )
        for variant, row, store, count in rows
    ]


class TestRideRequest(AssessmentRequest):
    variant_id: int = Field(gt=0, le=2_147_483_647)


@router.post("/bookings/test-rides", dependencies=mutation, status_code=201)
def book_test_ride(
    data: TestRideRequest,
    key: IdempotencyKey,
    request: Request,
    response: Response,
    db: Database,
) -> BookingDetail:
    def check(db: Database, _: Request) -> dict[str, str]:
        found = db.execute(
            bike_stock().where(
                Variant.id == data.variant_id, Inventory.store_id == data.store_id
            )
        ).first()
        if found is None:
            raise conflict("test_ride_unavailable")
        variant, product, _store, _count = found
        return {
            "variant_id": str(variant.id),
            "sku": variant.sku,
            "product": product.slug,
            "size": variant.size or "",
            "finish": variant.finish or "",
            **names(db, [product])[product.id],
        }

    return create_visit(data, key, request, response, db, "test-ride", check)


@router.get("/me/test-rides")
def list_my_test_rides(
    request: Request, response: Response, db: Database
) -> list[BookingDetail]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = customer(request, db)
        bookings = list(
            db.scalars(
                select(Booking)
                .join(Assessment, Assessment.booking_id == Booking.id)
                .where(
                    Booking.service_code == "test-ride",
                    Assessment.principal == user.id,
                )
                .order_by(Booking.starts_at.desc(), Booking.id)
                .limit(50)
            )
        )
        return [booking_detail(db, row) for row in bookings]


# The free first-year service

first_service_days = 365
# A missed visit uses the free service up until staff correct it.
used_states = ("booked", "checked_in", "completed", "no_show")


class FirstService(BaseModel):
    unit_id: UUID
    name: str
    size: str | None
    received_at: datetime | None
    until: datetime | None
    booking_id: UUID | None
    booking_state: str | None
    can_book: bool
    # The bike still has its visit, but the shop has switched the service off.
    paused: bool
    # Only the signed-in owner of the order books, opens and cancels the visit.
    needs_account: bool = False


def first_visits(db: Session, order: Order, unit: OrderUnit) -> Select[Booking]:
    """One free service per bike bought: a visit for the size given back counts too."""
    owned = [str(unit.id)]
    while (exchange := swap(db, order, unit)) is not None:
        claim = db.get_one(ReturnClaim, UUID(exchange.operation.rsplit(":", 1)[1]))
        unit = db.get_one(OrderUnit, claim.unit_id)
        owned.append(str(unit.id))
    return select(Booking).where(
        Booking.service_code == "first-year-service",
        Booking.policy["visit"]["unit_id"].astext.in_(owned),
    )


def end_first_visit(
    db: Session, order: Order, unit: OrderUnit, actor: UUID, now: datetime
) -> None:
    """The bike went back, so nobody comes. The caller holds the order lock."""
    for booking in db.scalars(
        first_visits(db, order, unit)
        .where(Booking.state == "booked")
        .order_by(Booking.id)
        .with_for_update()
    ).all():
        booking.state = "cancelled_by_shop"
        booking.revision += 1
        visit = db.get_one(Assessment, booking.id)
        visit.events = [
            *visit.events,
            {
                "action": "cancel",
                "revision": booking.revision,
                "actor_id": str(actor),
                "recorded_at": now.isoformat(),
            },
        ]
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


def first_service(
    db: Session, order: Order, unit: OrderUnit, line: OrderLine, now: datetime
) -> FirstService:
    exchange = swap(db, order, unit)
    start = exchange.recorded_at if exchange else received(db, order, unit)
    until = start + timedelta(days=first_service_days) if start else None
    booking = db.scalar(
        first_visits(db, order, unit)
        .where(Booking.state.in_(used_states))
        .order_by(Booking.starts_at.desc())
        .limit(1)
    )
    due = (
        order.state == "kept"
        and unit.disposition == "active"
        # A bike on its way back needs no service here.
        and not pending(db, unit.id)
        and until is not None
        and now < until
        and booking is None
    )
    active = db.get_one(Service, "first-year-service").active
    return FirstService(
        unit_id=unit.id,
        name=line.name,
        size=line.size,
        received_at=start,
        until=until,
        booking_id=booking.id if booking else None,
        booking_state=booking.state if booking else None,
        can_book=due and active,
        paused=due and not active,
    )


def bike_units(db: Session, order: Order) -> list[tuple[OrderUnit, OrderLine]]:
    return list(
        db.execute(
            select(OrderUnit, OrderLine)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(
                OrderLine.order_id == order.id,
                Product.kind == "bike",
                OrderUnit.disposition == "active",
                ~select(PreOwnedBike.id)
                .where(PreOwnedBike.product_id == Product.id)
                .exists(),
            )
            .order_by(OrderLine.id, OrderUnit.ordinal)
        )
    )


@router.get("/orders/{order_id}/first-service")
def order_first_service(
    order_id: UUID, request: Request, response: Response, db: Database
) -> list[FirstService]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        now = database_time(db)
        found = [
            first_service(db, order, unit, line, now)
            for unit, line in bike_units(db, order)
        ]
        if not owned_by_account(db, order, request):
            for service in found:
                service.needs_account = (
                    service.can_book or service.booking_state == "booked"
                )
                service.can_book = False
        return found


class FirstServiceRequest(AssessmentRequest):
    unit_id: UUID


@router.post("/orders/{order_id}/first-service", dependencies=mutation, status_code=201)
def book_first_service(
    order_id: UUID,
    data: FirstServiceRequest,
    key: IdempotencyKey,
    request: Request,
    response: Response,
    db: Database,
) -> BookingDetail:
    def check(db: Database, request: Request) -> dict[str, str]:
        # The order lock keeps a second booking for the same bike out.
        order = owner_order(db, order_id, request)
        now = database_time(db)
        found = next(
            (
                first_service(db, order, unit, line, now)
                for unit, line in bike_units(db, order)
                if unit.id == data.unit_id
            ),
            None,
        )
        if found is None or not found.can_book:
            raise conflict("first_service_unavailable")
        assert found.until is not None
        return {
            "order_id": str(order.id),
            "unit_id": str(found.unit_id),
            "name": found.name,
            "size": found.size or "",
            "until": found.until.isoformat(),
        }

    return create_visit(
        data, key, request, response, db, "first-year-service", check, order_id
    )


# Trade-in

max_open_trade_ins = 3
Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def customer(request: Request, db: Session) -> User:
    user = lock_login_user(request, db)
    if user is None or user.role != "customer":
        raise HTTPException(401, detail={"code": "customer_session_required"})
    return user


def start_trade_in_photo(db: Session, request: Request) -> UUID:
    with db.begin():
        user = customer(request, db)
        return new_upload(db, user.id)


class PhotoReference(BaseModel):
    id: UUID


@router.post("/trade-in-photos", status_code=201, dependencies=mutation)
async def upload_trade_in_photo(request: Request, db: LongDatabase) -> PhotoReference:
    # The row comes first, so that every attempt counts towards the limit.
    photo_id = await run_in_threadpool(start_trade_in_photo, db, request)
    content = await read_body(request)
    await run_in_threadpool(finish_upload, db, photo_id, content)
    return PhotoReference(id=photo_id)


class TradeInAsk(BaseModel):
    store_id: int = Field(gt=0, le=2_147_483_647)
    bike: Annotated[Words, StringConstraints(max_length=200)]
    condition: Annotated[Words, StringConstraints(max_length=1000)]
    photo_ids: list[UUID] = Field(min_length=1, max_length=3)
    photo_review: StrictBool = False


class TradeInView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    store_id: int
    bike: str
    condition: str
    status: str
    credit_vnd: int | None
    note: str | None
    order_id: UUID | None
    requested_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    revision: int
    photo_ids: list[UUID] = Field(default_factory=list)
    usable: bool = False
    # The order the store took the old bike with.
    received_order_id: UUID | None = None
    received_store_id: int | None = None
    resale_slug: str | None = None
    resale_code: str | None = None


class StaffTradeIn(TradeInView):
    customer_email: str
    photo_findings: list[str]
    # Whether this person may open the order that holds the credit.
    order_open: bool
    # A large quote that waits for an administrator, or why one was refused.
    proposed_vnd: int | None
    proposed_note: str | None


def trade_in_views(
    db: Session,
    rows: Sequence[TradeIn],
    *,
    receipts: dict[UUID, tuple[UUID, int]] | None = None,
) -> list[TradeInView]:
    if not rows:
        return []
    ids = [row.id for row in rows]
    photos = photos_by_trade_in(db, ids)
    if receipts is None:
        receipts = old_bike_receipts(db, ids)
    resales = resales_by_trade_in(db, ids)
    now = database_time(db)
    views = []
    for row in rows:
        view = TradeInView.model_validate(row)
        view.photo_ids = photos[row.id]
        view.expires_at = quote_ends(row)
        view.usable = (
            view.expires_at is not None
            and row.order_id is None
            and now < view.expires_at
        )
        received = receipts.get(row.id)
        view.received_order_id = received[0] if received else None
        view.received_store_id = received[1] if received else None
        resale = resales.get(row.id)
        view.resale_slug = resale[0] if resale else None
        view.resale_code = resale[1] if resale else None
        views.append(view)
    return views


def trade_in_view(db: Session, row: TradeIn) -> TradeInView:
    return trade_in_views(db, [row])[0]


def staff_views(
    db: Session,
    actor: User,
    rows: Sequence[tuple[TradeIn, str]],
    *,
    receipts: dict[UUID, tuple[UUID, int]] | None = None,
) -> list[StaffTradeIn]:
    order_ids = [row.order_id for row, _ in rows if row.order_id is not None]
    open_orders: set[UUID] = set()
    if order_ids:
        seen = select(Order.id).where(Order.id.in_(order_ids))
        if actor.store_id is not None:
            seen = seen.where(order_scope(actor.store_id))
        open_orders = set(db.scalars(seen))
    return [
        StaffTradeIn(
            **view.model_dump(),
            customer_email=email,
            photo_findings=row.photo_findings or [],
            order_open=row.order_id in open_orders,
            proposed_vnd=row.proposed_vnd,
            proposed_note=row.proposed_note,
        )
        for view, (row, email) in zip(
            trade_in_views(db, [row for row, _ in rows], receipts=receipts),
            rows,
            strict=True,
        )
    ]


@router.post("/trade-ins", status_code=201, dependencies=mutation)
def request_trade_in(
    data: TradeInAsk,
    key: IdempotencyKey,
    request: Request,
    db: Database,
    tasks: BackgroundTasks,
) -> TradeInView:
    with db.begin():
        user = customer(request, db)
        previous = db.scalar(
            select(TradeIn).where(
                TradeIn.user_id == user.id, TradeIn.request_key == key
            )
        )
        if previous is not None:
            view = trade_in_view(db, previous)
            if (
                previous.store_id,
                previous.bike,
                previous.condition,
                sorted(view.photo_ids),
                previous.photo_findings is not None,
            ) != (
                data.store_id,
                data.bike,
                data.condition,
                sorted(data.photo_ids),
                data.photo_review,
            ):
                raise conflict("idempotency_conflict")
            return view
        if db.get(Store, data.store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        # The user row is locked, so two requests cannot both pass.
        if (
            db.scalar(
                select(func.count())
                .select_from(TradeIn)
                .where(TradeIn.user_id == user.id, TradeIn.status == "requested")
            )
            or 0
        ) >= max_open_trade_ins:
            raise conflict("trade_in_open_limit")
        photos = list(
            db.scalars(
                select(ReturnPhoto)
                .where(
                    ReturnPhoto.id.in_(set(data.photo_ids)),
                    ReturnPhoto.owner_id == user.id,
                    ReturnPhoto.order_id.is_(None),
                    ReturnPhoto.trade_in_id.is_(None),
                    ReturnPhoto.review_id.is_(None),
                    ReturnPhoto.thread_id.is_(None),
                    ReturnPhoto.content.is_not(None),
                )
                .with_for_update()
            )
        )
        if len(photos) != len(set(data.photo_ids)):
            raise conflict("photo_unavailable")
        now = database_time(db)
        row = TradeIn(
            user_id=user.id,
            store_id=data.store_id,
            request_key=key,
            bike=data.bike,
            condition=data.condition,
            photo_findings=[] if data.photo_review else None,
            status="requested",
            requested_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        for photo in photos:
            photo.trade_in_id = row.id
        db.flush()
        if data.photo_review:
            tasks.add_task(inspect_trade_in, row.id, user.id, client_address(request))
        return trade_in_view(db, row)


@router.get("/me/trade-ins")
def my_trade_ins(
    request: Request, response: Response, db: Database
) -> list[TradeInView]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = customer(request, db)
        return trade_in_views(
            db,
            db.scalars(
                select(TradeIn)
                .where(TradeIn.user_id == user.id)
                .order_by(TradeIn.requested_at.desc(), TradeIn.id)
            ).all(),
        )


@router.get("/trade-ins/{trade_in_id}/photos/{photo_id}")
def customer_trade_in_photo(
    trade_in_id: UUID, photo_id: UUID, request: Request, db: Database
) -> Response:
    with db.begin():
        user = customer(request, db)
        return photo_response(
            db.scalar(
                select(ReturnPhoto.content)
                .join(TradeIn, TradeIn.id == ReturnPhoto.trade_in_id)
                .where(
                    ReturnPhoto.id == photo_id,
                    TradeIn.id == trade_in_id,
                    TradeIn.user_id == user.id,
                )
            )
        )


TradeInGroup = Literal["requested", "waiting", "quoted", "declined", "received"]


@router.get("/admin/trade-ins")
def staff_trade_ins(
    request: Request,
    response: Response,
    db: Database,
    view: TradeInGroup = "requested",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[StaffTradeIn]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = (
            select(TradeIn, User.email)
            .join(User, User.id == TradeIn.user_id)
            # Oldest request first: it has waited longest for an answer.
            .order_by(
                TradeIn.requested_at
                if view in ("requested", "waiting")
                else TradeIn.updated_at.desc(),
                TradeIn.id,
            )
            .offset(offset)
            .limit(50)
        )
        if view == "received":
            receipt = first_old_bike_receipts().subquery()
            query = query.join(receipt, receipt.c.trade_in_id == TradeIn.id)
            if actor.role != "admin":
                query = query.where(receipt.c.store_id == actor.store_id)
            received = list(
                db.execute(query.add_columns(receipt.c.order_id, receipt.c.store_id))
            )
            return staff_views(
                db,
                actor,
                [(row, mail) for row, mail, _, _ in received],
                receipts={
                    row.id: (order_id, store_id)
                    for row, _, order_id, store_id in received
                },
            )
        if view == "waiting":
            # Nobody can decide while an order holds the credit.
            query = query.where(
                TradeIn.proposed_vnd.is_not(None), TradeIn.order_id.is_(None)
            )
        else:
            query = query.where(TradeIn.status == view)
        if actor.role != "admin":
            query = query.where(TradeIn.store_id == actor.store_id)
        return staff_views(db, actor, [(row, mail) for row, mail in db.execute(query)])


def staff_trade_in(
    db: Session, request: Request, trade_in_id: UUID, *, admin_only: bool = False
) -> tuple[User, TradeIn]:
    actor = staff_user(request, db, admin_only=admin_only)
    row = db.get(TradeIn, trade_in_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, detail={"code": "trade_in_not_found"})
    require_store(actor, row.store_id)
    return actor, row


@router.get("/admin/trade-ins/{trade_in_id}/photos/{photo_id}")
def staff_trade_in_photo(
    trade_in_id: UUID, photo_id: UUID, request: Request, db: Database
) -> Response:
    with db.begin():
        actor = staff_user(request, db)
        photo = (
            select(ReturnPhoto.content)
            .join(TradeIn, TradeIn.id == ReturnPhoto.trade_in_id)
            .where(ReturnPhoto.id == photo_id, TradeIn.id == trade_in_id)
        )
        if actor.role != "admin":
            # A staff account always has a store.
            photo = photo.where(trade_in_scope(actor.store_id or 0))
        return photo_response(db.scalar(photo))


# From this amount on, staff submit a quote and an administrator decides on it.
approval_from_vnd = 20_000_000


class TradeInDecision(BaseModel):
    revision: int = Field(gt=0)
    credit_vnd: int | None = Field(default=None, ge=1, le=99_999_999)
    note: Annotated[Words, StringConstraints(max_length=1000)] | None = None


@router.post("/admin/trade-ins/{trade_in_id}/{action}", dependencies=mutation)
def decide_trade_in(
    trade_in_id: UUID,
    action: Literal["quote", "decline", "approve", "reject"],
    data: TradeInDecision,
    request: Request,
    response: Response,
    db: Database,
) -> StaffTradeIn:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        judging = action in ("approve", "reject")
        actor, row = staff_trade_in(db, request, trade_in_id, admin_only=judging)
        if row.revision != data.revision:
            raise conflict("trade_in_changed", revision=row.revision)
        # A credit an order holds is spent: it can no longer change.
        # Nobody is left to use the credit of a deleted account.
        if (
            row.status == "declined"
            or row.order_id is not None
            or account_deleted(db, row.user_id)
        ):
            raise conflict("trade_in_closed", revision=row.revision)
        # Declining would cost the customer the credit for a bike the store holds.
        if action == "decline" and old_bike_order(db, row) is not None:
            raise conflict("trade_in_received")
        # Read first: a query between the changes would split them into two updates,
        # and the second one locks the customer, who may wait for this row.
        now = database_time(db)
        old = row.credit_vnd
        flags: dict[str, int | None] = {}
        if judging and row.proposed_vnd is None:
            raise conflict("trade_in_changed", revision=row.revision)
        if action in ("decline", "reject") and data.note is None:
            raise HTTPException(422, detail={"code": "trade_in_reason_required"})
        credit, note = data.credit_vnd, data.note
        if action == "approve":
            credit, note = row.proposed_vnd, row.proposed_note
            flags = {"approved": 1}
        if action == "quote" and credit is None:
            raise HTTPException(422, detail={"code": "trade_in_credit_required"})
        # Nor may a new quote take part of that credit away.
        if (
            action in ("quote", "approve")
            and credit is not None
            and old is not None
            and credit < old
            and old_bike_order(db, row) is not None
        ):
            raise conflict("trade_in_received_lower")
        # updated_at stays while the customer's side stays: it dates the quote.
        if action == "reject":
            old, new = row.proposed_vnd, row.credit_vnd
            flags = {"rejected": 1}
            row.proposed_vnd = row.proposed_by = None
            row.proposed_note = note
        elif (
            action == "quote"
            and actor.role != "admin"
            and credit is not None
            and credit >= approval_from_vnd
        ):
            new = credit
            flags = {"submitted": 1}
            row.proposed_vnd, row.proposed_note = credit, note
            row.proposed_by = actor.id
        else:
            new = None if action == "decline" else credit
            row.status = "declined" if action == "decline" else "quoted"
            row.credit_vnd, row.note = new, note
            row.proposed_vnd = row.proposed_note = row.proposed_by = None
            row.updated_at = now
            row.expires_at = now + quote_validity if row.status == "quoted" else None
        row.revision += 1
        audit_change(
            db,
            actor.id,
            # The release before knows these two actions only.
            "trade_in.decline" if action in ("decline", "reject") else "trade_in.quote",
            subject_id=row.id,
            store_id=row.store_id,
            details={"old_vnd": old, "new_vnd": new, **flags},
            # The words to the customer, or those that only staff read.
            reason_ref=f"trade-proposal:{row.revision}"
            if row.proposed_vnd is not None or action == "reject"
            else f"trade:{row.revision}",
        )
        customer = db.get_one(User, row.user_id)
        # Not while a large quote waits for an administrator, nor when one refuses it.
        if not {"submitted", "rejected"} & flags.keys():
            notify_account(db, "trade_in_answer", customer, trade_in_id=row.id)
        return staff_views(db, actor, [(row, customer.email)])[0]


class HandoverRefusal(BaseModel):
    problem: Literal["not_brought", "does_not_match"]
    reason: Annotated[Words, StringConstraints(max_length=500)]
    # Without the old bike the quote is worth nothing on another order.
    customer_has_bike: bool


class HandoverRefusalView(BaseModel):
    refund_minor: int
    refund_pending: bool


@router.post("/admin/orders/{order_id}/trade-in-refusal", dependencies=mutation)
def refuse_handover(
    order_id: UUID,
    data: HandoverRefusal,
    key: IdempotencyKey,
    request: Request,
    response: Response,
    db: Database,
) -> HandoverRefusalView:
    """The old bike is missing or not as quoted: no handover, everything goes back."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        store = pickup_store(order)
        if store is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        require_store(actor, store)
        key = f"desk:{key}"
        digest = action_digest(f"trade-in-refusal:{actor.id}", data)
        prior = replay(db, order, key, digest)
        if prior is not None:
            return HandoverRefusalView.model_validate(prior)
        require_accepted(order)
        appointment = db.get(Appointment, order.id, with_for_update=True)
        if appointment is None or appointment.state != "booked":
            raise conflict("pickup_not_ready")
        credit = db.scalar(select(TradeIn).where(TradeIn.order_id == order.id))
        if credit is None:
            raise conflict("trade_in_unavailable")
        if old_bike_order(db, credit) is not None:
            raise conflict("trade_in_received")
        old = credit.credit_vnd
        result = cancel_goods(
            db,
            order,
            [],
            actor.id,
            key,
            digest,
            details={
                "store_id": store,
                "trade_in_problem": data.problem,
                "reason": data.reason,
                "credit_kept": int(data.customer_has_bike),
            },
            ended_credit=None if data.customer_has_bike else credit,
            end_visits=True,
        )
        audit_change(
            db,
            actor.id,
            "trade_in.decline",
            subject_id=credit.id,
            store_id=store,
            details={
                "old_vnd": old,
                "new_vnd": old if data.customer_has_bike else None,
                "handover": 1,
            },
            order_id=order.id,
            # `record` has raised the revision that names the operation.
            reason_ref=f"order:cancel:{order.revision - 1}",
        )
        return HandoverRefusalView.model_validate(result)
