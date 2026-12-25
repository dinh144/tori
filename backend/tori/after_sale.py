"""After a purchase: test rides, the free first-year service and trade-in credit."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.admin_audit import audit_change
from tori.availability import sellable_quantity, sellable_variant
from tori.booking_api import AssessmentRequest, BookingDetail, create_visit
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.fulfilment import mutation, owner_order, require_store, staff_user
from tori.handover import received, swap
from tori.models import (
    Booking,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    ProductTranslation,
    ReturnClaim,
    ReturnPhoto,
    Store,
    TradeIn,
    User,
    Variant,
)
from tori.orders import IdempotencyKey
from tori.product_photos import read_body
from tori.rates import database_time
from tori.return_photos import count_upload, finish_upload, photo_response
from tori.staff_desk import order_scope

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
    query = bike_stock().order_by(Product.slug, Variant.size, Inventory.store_id)
    if store_id is not None:
        query = query.where(Inventory.store_id == store_id)
    if product is not None:
        query = query.where(Product.slug == product)
    rows = db.execute(query.limit(200)).all()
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


def first_service(
    db: Session, order: Order, unit: OrderUnit, line: OrderLine, now: datetime
) -> FirstService:
    exchange = swap(db, order, unit)
    start = exchange.recorded_at if exchange else received(db, order, unit)
    # One free service per bike bought: a visit for the size given back counts too.
    owned = [str(unit.id)]
    while exchange is not None:
        claim = db.get_one(ReturnClaim, UUID(exchange.operation.rsplit(":", 1)[1]))
        owned.append(str(claim.unit_id))
        exchange = swap(db, order, db.get_one(OrderUnit, claim.unit_id))
    until = start + timedelta(days=first_service_days) if start else None
    booking = db.scalar(
        select(Booking)
        .where(
            Booking.service_code == "first-year-service",
            Booking.policy["visit"]["unit_id"].astext.in_(owned),
            Booking.state.in_(used_states),
        )
        .order_by(Booking.starts_at.desc())
        .limit(1)
    )
    return FirstService(
        unit_id=unit.id,
        name=line.name,
        size=line.size,
        received_at=start,
        until=until,
        booking_id=booking.id if booking else None,
        booking_state=booking.state if booking else None,
        can_book=order.state == "kept"
        and unit.disposition == "active"
        and until is not None
        and now < until
        and booking is None,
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
        return [
            first_service(db, order, unit, line, now)
            for unit, line in bike_units(db, order)
        ]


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
        order = owner_order(db, order_id, request, allow_grant=True)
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
        photo = ReturnPhoto(
            order_id=None, owner_id=user.id, created_at=count_upload(db, user.id)
        )
        db.add(photo)
        db.flush()
        return photo.id


class PhotoReference(BaseModel):
    id: UUID


@router.post("/trade-in-photos", status_code=201, dependencies=mutation)
async def upload_trade_in_photo(request: Request, db: Database) -> PhotoReference:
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
    revision: int
    photo_ids: list[UUID] = Field(default_factory=list)
    usable: bool = False


class StaffTradeIn(TradeInView):
    customer_email: str
    # Whether this person may open the order that holds the credit.
    order_open: bool


def trade_in_view(db: Session, row: TradeIn) -> TradeInView:
    view = TradeInView.model_validate(row)
    view.photo_ids = list(
        db.scalars(
            select(ReturnPhoto.id)
            .where(ReturnPhoto.trade_in_id == row.id)
            .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
        )
    )
    view.usable = row.status == "quoted" and row.order_id is None
    return view


def staff_view(db: Session, actor: User, row: TradeIn, email: str) -> StaffTradeIn:
    seen = select(Order.id).where(Order.id == row.order_id)
    if actor.store_id is not None:
        seen = seen.where(order_scope(actor.store_id))
    return StaffTradeIn(
        **trade_in_view(db, row).model_dump(),
        customer_email=email,
        order_open=db.scalar(seen) is not None,
    )


@router.post("/trade-ins", status_code=201, dependencies=mutation)
def request_trade_in(
    data: TradeInAsk, key: IdempotencyKey, request: Request, db: Database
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
            ) != (data.store_id, data.bike, data.condition, sorted(data.photo_ids)):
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
            status="requested",
            requested_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        for photo in photos:
            photo.trade_in_id = row.id
        db.flush()
        return trade_in_view(db, row)


@router.get("/me/trade-ins")
def my_trade_ins(
    request: Request, response: Response, db: Database
) -> list[TradeInView]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = customer(request, db)
        return [
            trade_in_view(db, row)
            for row in db.scalars(
                select(TradeIn)
                .where(TradeIn.user_id == user.id)
                .order_by(TradeIn.requested_at.desc(), TradeIn.id)
            )
        ]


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


TradeInGroup = Literal["requested", "quoted", "declined"]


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
            .where(TradeIn.status == view)
            # Oldest request first: it has waited longest for an answer.
            .order_by(
                TradeIn.requested_at
                if view == "requested"
                else TradeIn.updated_at.desc(),
                TradeIn.id,
            )
            .offset(offset)
            .limit(50)
        )
        if actor.role != "admin":
            query = query.where(TradeIn.store_id == actor.store_id)
        return [staff_view(db, actor, row, email) for row, email in db.execute(query)]


def staff_trade_in(
    db: Session, request: Request, trade_in_id: UUID
) -> tuple[User, TradeIn]:
    actor = staff_user(request, db)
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
        staff_trade_in(db, request, trade_in_id)
        return photo_response(
            db.scalar(
                select(ReturnPhoto.content).where(
                    ReturnPhoto.id == photo_id, ReturnPhoto.trade_in_id == trade_in_id
                )
            )
        )


class TradeInDecision(BaseModel):
    revision: int = Field(gt=0)
    credit_vnd: int | None = Field(default=None, ge=1, le=99_999_999)
    note: Annotated[Words, StringConstraints(max_length=1000)] | None = None


@router.post("/admin/trade-ins/{trade_in_id}/{action}", dependencies=mutation)
def decide_trade_in(
    trade_in_id: UUID,
    action: Literal["quote", "decline"],
    data: TradeInDecision,
    request: Request,
    response: Response,
    db: Database,
) -> StaffTradeIn:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor, row = staff_trade_in(db, request, trade_in_id)
        if row.revision != data.revision:
            raise conflict("trade_in_changed", revision=row.revision)
        # A credit an order holds is spent: it can no longer change.
        if row.status == "declined" or row.order_id is not None:
            raise conflict("trade_in_closed", revision=row.revision)
        old = row.credit_vnd
        if action == "quote":
            if data.credit_vnd is None:
                raise HTTPException(422, detail={"code": "trade_in_credit_required"})
            row.status = "quoted"
            row.credit_vnd = data.credit_vnd
            row.note = data.note
        else:
            if data.note is None:
                raise HTTPException(422, detail={"code": "trade_in_reason_required"})
            row.status = "declined"
            row.credit_vnd = None
            row.note = data.note
        row.updated_at = database_time(db)
        row.revision += 1
        audit_change(
            db,
            actor.id,
            "trade_in.quote" if action == "quote" else "trade_in.decline",
            subject_id=row.id,
            store_id=row.store_id,
            details={"old_vnd": old, "new_vnd": row.credit_vnd},
        )
        return staff_view(db, actor, row, db.get_one(User, row.user_id).email)
