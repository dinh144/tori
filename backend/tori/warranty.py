from calendar import monthrange
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tori.admin_audit import audit_change
from tori.aftercare import action_digest, free_photos, replay
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import (
    asked_at_desk,
    mutation,
    owner_order,
    record,
    require_accepted,
    require_store,
    staff_order,
    staff_user,
)
from tori.handover import (
    available,
    handover_store,
    last_serial,
    missing,
    received,
    swap,
)
from tori.models import (
    FrameSerial,
    HandoverEvent,
    Order,
    OrderAction,
    OrderLine,
    OrderUnit,
    Payment,
    Product,
    ReturnPhoto,
    Shipment,
    Variant,
    WarrantyRequest,
    removed,
)
from tori.orders import IdempotencyKey, queue
from tori.rates import database_time, local_time
from tori.staff_desk import order_scope, warranty_scope
from tori.warranty_terms import Term, maker, product_terms

router = APIRouter()


class DatedTerm(Term):
    ends_on: date | None


# Refused and closed end a request.
steps: dict[str, list[str]] = {
    "requested": ["accepted", "refused"],
    "accepted": ["sent_to_brand", "repaired", "refused", "closed"],
    "sent_to_brand": ["repaired", "refused", "closed"],
    "repaired": ["closed"],
}
Note = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]


class RequestView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    fault: str
    note: str | None
    requested_at: datetime
    updated_at: datetime
    photos: list[UUID] = []


class UnitWarranty(BaseModel):
    unit_id: UUID
    line_id: UUID
    ordinal: int
    name: str
    size: str | None
    received_at: datetime | None
    serial: str | None
    # False when the order never saved these terms: they are today's, not the order's.
    saved_with_order: bool
    terms: list[DatedTerm]
    requests: list[RequestView]
    can_request: bool


class StaffUnitWarranty(UnitWarranty):
    can_record_serial: bool
    next_steps: list[str]


class WarrantyAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_id: UUID
    fault: Note
    photo_ids: list[UUID] | None = Field(default=None, max_length=3)


class WarrantyStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    previous: str
    status: Literal["accepted", "refused", "sent_to_brand", "repaired", "closed"]
    note: Note | None = None


class QueuedRequest(BaseModel):
    id: UUID
    order_id: UUID
    name: str
    status: str
    requested_at: datetime


def tidy_serial(value: str) -> str:
    serial = "".join(value.split()).upper()
    if (
        not 3 <= len(serial) <= 40
        or not serial.isascii()
        or not serial[0].isalnum()
        or any(not (char.isalnum() or char in "-./_") for char in serial)
    ):
        raise ValueError("invalid serial")
    return serial


Serial = Annotated[str, AfterValidator(tidy_serial)]


class SerialEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serial: Serial
    previous: str | None
    reason: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
        ]
        | None
    ) = None


class SerialView(BaseModel):
    serial: str


def ends_on(start: datetime | None, term: int | Literal["lifetime"]) -> date | None:
    if start is None or term in ("lifetime", 0):
        return None
    first = start.astimezone(local_time).date()
    years, month = divmod(first.month - 1 + term, 12)
    year = first.year + years
    return date(year, month + 1, min(first.day, monthrange(year, month + 1)[1]))


@router.get("/products/{slug}/warranty")
def product_warranty(slug: str, db: Database) -> list[Term]:
    product = db.scalar(
        select(Product).where(Product.slug == slug, Product.lifecycle == "active")
    )
    if product is None:
        raise HTTPException(404, "Product not found")
    return product_terms(db, product)


def purchased(db: Session, order: Order, unit: OrderUnit) -> datetime | None:
    """When the order was paid in full: at the hand-over, or by card when it was placed."""
    payment = db.get(Payment, order.id)
    if payment is not None and (
        payment.method.startswith("cash_")
        or payment.state in ("deposit_paid", "cash_received", "void")
    ):
        return received(db, order, unit)
    # shortcut: no capture time is stored, so a card counts from the order (charged
    # within the 30-minute hold); store the capture time if a day's gap ever matters.
    placed = order.snapshot.get("reserved_at")
    return datetime.fromisoformat(placed) if placed else None


def handed_variant(db: Session, unit: OrderUnit, line: OrderLine) -> Variant:
    """What the customer really holds: staff may have handed over a substitute."""
    substitute = db.scalar(
        select(Variant)
        .join(HandoverEvent, HandoverEvent.facts["sku"].astext == Variant.sku)
        .where(
            HandoverEvent.unit_id == unit.id,
            HandoverEvent.facts.has_key("consent_reference"),
        )
        .order_by(HandoverEvent.id.desc())
        .limit(1)
    )
    return substitute or db.get_one(Variant, line.variant_id)


def saved_terms(db: Session, order: Order, product_id: int) -> list[Term] | None:
    """Terms belong to the product, so another size bought or swapped keeps them."""
    saved = order.snapshot.get("warranties", {})
    for sku in db.scalars(
        select(OrderLine.sku)
        .join(Variant, Variant.id == OrderLine.variant_id)
        .where(OrderLine.order_id == order.id, Variant.product_id == product_id)
    ):
        if sku in saved:
            return [Term.model_validate(term) for term in saved[sku]]
    return None


def next_steps(db: Session, order: Order, unit: OrderUnit, status: str) -> list[str]:
    allowed = steps.get(status, [])
    if available(db, order, unit):
        return allowed
    # The item is coming back or is gone: all that is left is to end the request.
    return [step for step in allowed if step not in steps]


def request_view(db: Session, row: WarrantyRequest) -> RequestView:
    view = RequestView.model_validate(row)
    view.photos = list(
        db.scalars(
            select(ReturnPhoto.id)
            .where(ReturnPhoto.warranty_id == row.id)
            .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
        )
    )
    return view


def unit_warranty(
    db: Session, order: Order, unit: OrderUnit, line: OrderLine
) -> UnitWarranty:
    product = db.get_one(Product, handed_variant(db, unit, line).product_id)
    saved = saved_terms(db, order, product.id)
    terms = product_terms(db, product) if saved is None else saved
    exchange = swap(db, order, unit)
    start = exchange.recorded_at if exchange else received(db, order, unit)
    bought = purchased(db, order, unit)
    serial = last_serial(db, unit.id)
    requests = db.scalars(
        select(WarrantyRequest)
        .where(WarrantyRequest.unit_id == unit.id)
        .order_by(WarrantyRequest.requested_at, WarrantyRequest.id)
    ).all()
    return UnitWarranty(
        unit_id=unit.id,
        line_id=line.id,
        ordinal=unit.ordinal,
        name=line.name,
        size=line.size,
        received_at=start,
        serial=serial.serial if serial else None,
        saved_with_order=saved is not None,
        terms=[
            DatedTerm(
                **term.model_dump(),
                # No end date until the customer has the item, whichever day it counts from.
                ends_on=ends_on(
                    bought if term.starts == "purchase" and start else start, term.term
                )
                if saved is not None and term.vietnam
                else None,
            )
            for term in terms
        ],
        requests=[request_view(db, row) for row in requests],
        can_request=order.state == "kept"
        and available(db, order, unit)
        and all(row.status not in steps for row in requests),
    )


def order_pairs(db: Session, order: Order) -> list[tuple[OrderUnit, OrderLine]]:
    return [
        (unit, line)
        for unit, line in db.execute(
            select(OrderUnit, OrderLine)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderLine.id, OrderUnit.ordinal)
        )
    ]


@router.get("/orders/{order_id}/warranty")
def order_warranty(
    order_id: UUID, request: Request, db: Database
) -> list[UnitWarranty]:
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        views = [
            unit_warranty(db, order, unit, line)
            for unit, line in order_pairs(db, order)
            # A returned or exchanged item has no warranty left with this customer.
            if unit.disposition == "active"
        ]
        for view in views:
            if view.received_at is None:
                view.serial = None
        return views


def open_warranty(
    db: Session, order: Order, data: WarrantyAsk, key: str, digest: str, actor: UUID
) -> dict[str, object]:
    """The caller holds the order and knows that `actor` may ask for it."""
    prior = replay(db, order, key, digest)
    if prior is not None:
        return prior
    unit = next(
        (unit for unit, _ in order_pairs(db, order) if unit.id == data.unit_id),
        None,
    )
    if unit is None or order.state != "kept" or not available(db, order, unit):
        raise conflict("warranty_unavailable")
    # The order is locked, so no second request can slip in.
    if db.scalar(
        select(WarrantyRequest.id).where(
            WarrantyRequest.unit_id == unit.id, WarrantyRequest.status.in_(steps)
        )
    ):
        raise conflict("warranty_already_requested")
    photos = free_photos(db, order, data.photo_ids) if data.photo_ids else []
    now = database_time(db)
    row = WarrantyRequest(
        order_id=order.id,
        unit_id=unit.id,
        status="requested",
        fault=data.fault,
        requested_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    for photo in photos:
        photo.warranty_id = row.id
    result: dict[str, object] = {"request_id": str(row.id)}
    db.add(OrderAction(order_id=order.id, key=key, digest=digest, response=result))
    record(db, order, f"warranty:{row.id}:requested", actor, now)
    return result


@router.post(
    "/orders/{order_id}/warranty-requests", status_code=201, dependencies=mutation
)
def request_warranty(
    order_id: UUID,
    data: WarrantyAsk,
    request: Request,
    db: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        digest = action_digest("warranty", data)
        return open_warranty(
            db, order, data, f"customer:{key}", digest, order.principal
        )


@router.post(
    "/admin/orders/{order_id}/warranty-requests", status_code=201, dependencies=mutation
)
def request_warranty_at_desk(
    order_id: UUID,
    data: WarrantyAsk,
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
        digest = action_digest(f"warranty:{actor.id}", data)
        prior = replay(db, order, f"desk:{key}", digest)
        if prior is not None:
            return prior
        result = open_warranty(db, order, data, f"desk:{key}", digest, actor.id)
        unit = db.get_one(OrderUnit, data.unit_id)
        audit_change(
            db,
            actor.id,
            "warranty.request",
            subject_id=str(result["request_id"]),
            store_id=unit.pickup_store_id,
            order_id=order.id,
            target=db.get_one(OrderLine, unit.line_id).name,
            changes={"state": ["requested"]},
        )
        return result


@router.get("/admin/warranty-requests")
def open_requests(
    request: Request, response: Response, db: Database
) -> list[QueuedRequest]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = (
            select(WarrantyRequest, OrderLine.name)
            .join(OrderUnit, OrderUnit.id == WarrantyRequest.unit_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(WarrantyRequest.status.in_(steps))
        )
        if actor.store_id is not None:
            query = query.where(warranty_scope(actor.store_id))
        return [
            QueuedRequest(
                id=row.id,
                order_id=row.order_id,
                name=name,
                status=row.status,
                requested_at=row.requested_at,
            )
            # shortcut: the oldest 100 only, add pages when a store has more open.
            for row, name in db.execute(
                query.order_by(WarrantyRequest.requested_at, WarrantyRequest.id).limit(
                    100
                )
            )
        ]


@router.post(
    "/admin/orders/{order_id}/warranty-requests/{request_id}", dependencies=mutation
)
def update_request(
    order_id: UUID,
    request_id: UUID,
    data: WarrantyStep,
    request: Request,
    response: Response,
    db: Database,
) -> RequestView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        row = db.get(WarrantyRequest, request_id)
        unit = db.get(OrderUnit, row.unit_id) if row else None
        if row is None or unit is None or row.order_id != order.id:
            raise HTTPException(404, detail={"code": "warranty_request_not_found"})
        store = handover_store(unit)
        require_store(actor, store)
        if row.status != data.previous:
            raise conflict("warranty_changed")
        if data.status not in next_steps(db, order, unit, row.status):
            raise conflict("warranty_step_unavailable")
        if data.status == "refused" and data.note is None:
            raise conflict("reason_required")
        now = database_time(db)
        row.status = data.status
        # Without a new message the customer keeps the last one; each stays in the history.
        row.note = data.note or row.note
        row.updated_at = now
        record(
            db,
            order,
            f"warranty:{row.id}:{data.status}",
            actor.id,
            now,
            details={"note": data.note} if data.note else None,
        )
        if data.status in ("accepted", "refused"):
            queue(db, order, "notify_warranty", f":{row.id}:{data.status}")
        audit_change(
            db,
            actor.id,
            "warranty.update",
            subject_id=row.id,
            store_id=store,
            order_id=order.id,
            target=db.get_one(OrderLine, unit.line_id).name,
            changes={"state": [data.previous, data.status]},
            reason_ref=f"order:warranty:{row.id}:{data.status}",
        )
        return request_view(db, row)


def handed_over(db: Session, order: Order, unit: OrderUnit, line: OrderLine) -> bool:
    """The store can read the frame: the bike left by courier or the customer took it."""
    if line.size is None or order.state != "kept" or unit.disposition != "active":
        return False
    if received(db, order, unit):
        return True
    shipment = db.get(Shipment, unit.shipment_id) if unit.shipment_id else None
    return shipment is not None and shipment.status == "shipped"


@router.get("/admin/orders/{order_id}/warranty")
def staff_warranty(
    order_id: UUID, request: Request, response: Response, db: Database
) -> list[StaffUnitWarranty]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = select(Order).where(Order.id == order_id)
        if actor.store_id is not None:
            query = query.where(order_scope(actor.store_id))
        order = db.scalar(query)
        if order is None:
            raise HTTPException(404, detail={"code": "order_not_found"})
        views = []
        for unit, line in order_pairs(db, order):
            if actor.role != "admin" and actor.store_id != handover_store(unit):
                continue
            view = unit_warranty(db, order, unit, line)
            views.append(
                StaffUnitWarranty(
                    **dict(view),
                    can_record_serial=handed_over(db, order, unit, line),
                    next_steps=next_steps(db, order, unit, view.requests[-1].status)
                    if view.requests
                    else [],
                )
            )
        return views


@router.put("/admin/orders/{order_id}/units/{unit_id}/serial", dependencies=mutation)
def record_serial(
    order_id: UUID,
    unit_id: UUID,
    data: SerialEntry,
    request: Request,
    response: Response,
    db: Database,
) -> SerialView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        unit, line = next(
            (pair for pair in order_pairs(db, order) if pair[0].id == unit_id),
            (None, None),
        )
        if unit is None or line is None:
            raise missing()
        store = handover_store(unit)
        require_store(actor, store)
        require_accepted(order)
        if line.size is None:
            raise missing()
        if not handed_over(db, order, unit, line):
            raise conflict("bike_not_handed_over")
        product = db.get_one(Product, handed_variant(db, unit, line).product_id)
        # Products without a brand share one empty brand.
        brand = maker(product)
        current = last_serial(db, unit.id)
        if current and (current.serial, current.brand) == (data.serial, brand):
            return SerialView(serial=current.serial)
        if data.previous != (current.serial if current else None):
            raise conflict("serial_changed")
        if current and data.reason is None:
            raise conflict("reason_required")
        holder = db.execute(
            select(FrameSerial.id, OrderUnit.disposition)
            .join(OrderUnit, OrderUnit.id == FrameSerial.unit_id)
            .where(
                func.lower(FrameSerial.brand) == brand.lower(),
                FrameSerial.serial == data.serial,
                FrameSerial.holds,
            )
        ).one_or_none()
        # Only a bike back on the shelf can be sold again, and only once.
        if holder and (
            holder.disposition != "restored"
            or not db.scalar(
                update(FrameSerial)
                .where(FrameSerial.id == holder.id, FrameSerial.holds)
                .values(holds=False)
                .returning(FrameSerial.id)
            )
        ):
            raise conflict("serial_taken")
        if current:
            current.holds = False
        # A deletion has already cleared this order: nothing would remove the words later.
        reason = data.reason
        if reason is not None and order.request_digest == removed:
            reason = removed
        db.flush()
        frame = FrameSerial(
            unit_id=unit.id,
            brand=brand,
            serial=data.serial,
            reason=reason,
            actor_id=actor.id,
            store_id=store,
        )
        db.add(frame)
        try:
            db.flush()
        except IntegrityError:
            raise conflict("serial_taken") from None
        audit_change(
            db,
            actor.id,
            "order.serial",
            subject_id=unit.id,
            store_id=store,
            order_id=order.id,
            target=line.name,
            # The number itself names the bike of one customer: only the order shows it.
            changes={"serial": ["corrected" if current else "recorded"]},
            reason_ref=f"serial:{frame.id}",
        )
        return SerialView(serial=data.serial)
