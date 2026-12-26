from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    FiniteFloat,
    StringConstraints,
    ValidationError,
)
from sqlalchemy import Exists, Select, func, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from tori.accents import fold
from tori.admin_audit import audit_change
from tori.catalogue import (
    catalogue_poster,
    media_view,
    photo_query,
    photo_url,
    variant_media_id,
)
from tori.checkout import (
    CartItem,
    CartVersion,
    CartView,
    QuoteRequest,
    StoreStock,
    cart_full,
    cart_view,
    conflict,
    locked_edit_cart,
    quote_rate,
    quote_view,
)
from tori.db import Database as SessionDep
from tori.discounts import load_discounts
from tori.fulfilment import require_accepted, require_store, staff_order, staff_user
from tori.hardware_fit import (
    Check,
    Decision,
    Interface,
    active_variants,
    check_hardware,
)
from tori.models import (
    Booking,
    BookingUnit,
    CartLine,
    Checkout,
    FitNotice,
    FrameSerial,
    HandoverEvent,
    Inventory,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    PartHotspot,
    Product,
    ProductMedia,
    ReturnClaim,
    Service,
    Shipment,
    Store,
    Variant,
    removed,
)
from tori.order_access import customer, mutation
from tori.rates import database_time, local_time
from tori.spec_fit import specification_fit
from tori.workshop import service_names

router = APIRouter()
TextValue = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bike_unit_id: UUID
    unit_id: UUID
    previous: int
    kind: Literal["inspection", "installed", "loose", "service", "replacement"]
    position: TextValue | None = None
    booking_id: UUID | None = None
    substitute_sku: TextValue | None = None
    substitute_lot: TextValue | None = None
    consent_reference: TextValue | None = None


def missing() -> HTTPException:
    return HTTPException(404, detail={"code": "bike_not_found"})


def received(db: Session, order: Order, unit: OrderUnit) -> datetime | None:
    if unit.shipment_id:
        return db.scalar(
            select(Shipment.delivered_at).where(
                Shipment.id == unit.shipment_id,
                Shipment.order_id == order.id,
                Shipment.status == "delivered",
            )
        )
    return db.scalar(
        select(OrderHistory.recorded_at).where(
            OrderHistory.order_id == order.id, OrderHistory.operation == "collect"
        )
    )


def swap(db: Session, order: Order, unit: OrderUnit) -> OrderHistory | None:
    """The exchange that put this item in place of a returned one."""
    return db.scalar(
        select(OrderHistory).where(
            OrderHistory.order_id == order.id,
            OrderHistory.operation.startswith("return:exchange:"),
            OrderHistory.details["unit"].astext == str(unit.id),
        )
    )


def handed(db: Session, order: Order, unit: OrderUnit) -> datetime | None:
    """When the customer got this very item: by the exchange, or with the order."""
    exchange = swap(db, order, unit)
    return exchange.recorded_at if exchange else received(db, order, unit)


def revision(db: Session, order: Order, unit: OrderUnit, line: OrderLine) -> int | None:
    swapped_in = swap(db, order, unit)
    if swapped_in is not None and swapped_in.details:
        return int(swapped_in.details["revision"])
    return next(
        (
            item.get("variant_revision")
            for item in order.snapshot.get("cart", {}).get("lines", [])
            if item["sku"] == line.sku
        ),
        None,
    )


def events(db: Session, bike: UUID) -> list[HandoverEvent]:
    return list(
        db.scalars(
            select(HandoverEvent)
            .where(HandoverEvent.bike_unit_id == bike)
            .order_by(HandoverEvent.id)
        )
    )


def last_serial(db: Session, unit_id: UUID) -> FrameSerial | None:
    return db.scalar(
        select(FrameSerial)
        .where(FrameSerial.unit_id == unit_id, FrameSerial.holds)
        .order_by(FrameSerial.id.desc())
        .limit(1)
    )


def returning(unit_id: UUID | InstrumentedAttribute[UUID]) -> Exists:
    return (
        select(ReturnClaim.id)
        .where(
            ReturnClaim.unit_id == unit_id,
            ReturnClaim.status.in_(["requested", "approved", "received", "completed"]),
        )
        .exists()
    )


def pending(db: Session, unit_id: UUID) -> bool:
    return bool(db.scalar(select(returning(unit_id))))


def available(db: Session, order: Order, unit: OrderUnit) -> bool:
    return (
        unit.disposition == "active"
        and received(db, order, unit) is not None
        and not pending(db, unit.id)
    )


def handover_store(unit: OrderUnit) -> int:
    return unit.pickup_store_id or unit.source_store_id


def purchase_target(order: Order, line: OrderLine) -> UUID | None:
    if line.size is not None:
        return None
    for item in order.snapshot.get("cart", {}).get("lines", []):
        if item["sku"] == line.sku and item.get("bike_unit_id"):
            return UUID(item["bike_unit_id"])
    return None


def linked_bike(
    db: Session, order: Order, target: UUID, *, lock: bool
) -> tuple[Order, OrderUnit, OrderLine]:
    claim = db.get(OrderClaim, order.id)
    owner = claim.user_id if claim else order.principal
    return owned_bike(db, owner, target, lock=lock)


class DeskBike(BaseModel):
    id: UUID
    sku: str
    last_event_id: int


def lock_handover_orders(db: Session, order_ids: set[UUID]) -> None:
    db.scalars(
        select(Order)
        .where(Order.id.in_(order_ids))
        .order_by(Order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()


def last_event_id(db: Session, target: UUID) -> int:
    return (
        db.scalar(
            select(func.max(HandoverEvent.id)).where(
                HandoverEvent.bike_unit_id == target
            )
        )
        or 0
    )


def desk_bike(
    db: Session, order: Order, unit: OrderUnit, line: OrderLine, store: int | None
) -> DeskBike | None:
    target = purchase_target(order, line)
    if (
        target is None
        or order.state != "kept"
        or (store is not None and store != handover_store(unit))
        or not available(db, order, unit)
    ):
        return None
    try:
        _, bike, host = linked_bike(db, order, target, lock=False)
    except HTTPException as error:
        if error.status_code == 404:
            return None
        raise
    if handover_store(bike) != handover_store(unit):
        return None
    return DeskBike(id=bike.id, sku=host.sku, last_event_id=last_event_id(db, bike.id))


@router.post(
    "/admin/orders/{order_id}/handover", dependencies=mutation, status_code=201
)
def append(
    order_id: UUID, data: Entry, request: Request, db: SessionDep
) -> dict[str, int]:
    with db.begin():
        actor = staff_user(request, db)
        checkout_id = db.scalar(select(Order.checkout_id).where(Order.id == order_id))
        if checkout_id is None:
            raise HTTPException(404, detail={"code": "order_not_found"})
        db.get(Checkout, checkout_id, with_for_update=True)
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, detail={"code": "order_not_found"})
        rows = {
            u.id: (u, l)
            for u, l in db.execute(
                select(OrderUnit, OrderLine)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == order_id,
                    OrderUnit.id.in_([data.bike_unit_id, data.unit_id]),
                )
            )
        }
        if data.unit_id not in rows:
            raise missing()
        unit, line = rows[data.unit_id]
        store = handover_store(unit)
        require_store(actor, store)
        require_accepted(order)
        target = purchase_target(order, line)
        if target is not None:
            if data.kind != "installed" or target != data.bike_unit_id:
                raise missing()
            bike_order, _, _ = linked_bike(db, order, target, lock=False)
            lock_handover_orders(db, {order_id, bike_order.id})
            bike_order, bike, host = linked_bike(db, order, target, lock=True)
        elif data.bike_unit_id in rows:
            order = staff_order(db, order_id)
            bike, host = rows[data.bike_unit_id]
            bike_order = order
            db.refresh(bike)
        else:
            raise missing()
        db.refresh(unit)
        require_accepted(order)
        if host.size is None or handover_store(bike) != store:
            raise missing()
        if not available(db, order, unit) or not available(db, bike_order, bike):
            raise conflict("unit_unavailable")
        if unit.id != bike.id and (
            line.size is not None
            or db.scalar(
                select(HandoverEvent.id).where(
                    HandoverEvent.unit_id == unit.id,
                    HandoverEvent.bike_unit_id != bike.id,
                )
            )
        ):
            raise conflict("unit_already_assigned")
        if data.previous != last_event_id(db, bike.id):
            raise conflict("handover_changed")
        if (data.kind == "installed") != (data.position is not None) or (
            data.kind == "service"
        ) != (data.booking_id is not None):
            raise conflict("invalid_evidence")
        if data.kind in ("loose", "installed") and line.size is not None:
            raise conflict("item_required")
        if data.kind == "inspection" and unit.id != bike.id:
            raise conflict("bike_required")
        facts = data.model_dump(
            mode="json",
            exclude={"previous", "unit_id", "bike_unit_id", "consent_reference"},
        )
        facts.update(
            sku=line.sku, revision=revision(db, order, unit, line), lot=unit.lot
        )
        if data.booking_id:
            booking = db.scalar(
                select(Booking)
                .join(BookingUnit)
                .where(
                    Booking.id == data.booking_id,
                    BookingUnit.unit_id == unit.id,
                    Booking.order_id == order.id,
                    Booking.store_id == store,
                    Booking.completed_at.is_not(None),
                )
            )
            if not booking:
                raise missing()
            facts.update(
                service=booking.name, service_revision=booking.service_revision
            )
        substitution = (
            data.substitute_sku,
            data.substitute_lot,
            data.consent_reference,
        )
        if any(substitution) or data.kind == "replacement":
            if not all(substitution) or data.kind not in (
                "replacement",
                "installed",
                "loose",
            ):
                raise conflict("consent_required")
            actual = db.scalar(
                select(Variant).where(Variant.sku == data.substitute_sku)
            )
            if not actual or (actual.size is None) != (line.size is None):
                raise missing()
            facts.update(
                revision=actual.revision,
                lot=data.substitute_lot,
                sku=actual.sku,
                # A deletion has already cleared this order: nothing would remove the
                # words later.
                consent_reference=removed
                if order.request_digest == removed
                else data.consent_reference,
            )
        latest = db.get(HandoverEvent, data.previous)
        if (
            latest is not None
            and (latest.unit_id, latest.facts) == (unit.id, facts)
            and latest.recorded_at.astimezone(local_time).date()
            == database_time(db).astimezone(local_time).date()
        ):
            return {"id": latest.id}  # A second press on the same day adds nothing.
        if any(substitution):
            # The frame that went back is no longer this customer's.
            db.execute(
                update(FrameSerial)
                .where(FrameSerial.unit_id == unit.id, FrameSerial.holds)
                .values(holds=False)
            )
        event = HandoverEvent(
            bike_unit_id=bike.id,
            unit_id=unit.id,
            actor_id=actor.id,
            store_id=store,
            facts=facts,
        )
        db.add(event)
        db.flush()
        audit_change(
            db,
            actor.id,
            "order.handover",
            subject_id=order.id,
            store_id=store,
            order_id=order.id,
            target=line.name,
            changes={"handover": [data.kind]},
        )
        return {"id": event.id}


def owned_orders(user_id: UUID) -> Select[Order]:
    return (
        select(Order)
        .outerjoin(OrderClaim)
        .where(
            func.coalesce(OrderClaim.user_id, Order.principal) == user_id,
            Order.state == "kept",
        )
        .order_by(Order.id)
    )


def shop_photo(db: Session, line: OrderLine) -> dict[str, Any] | None:
    """The photo a bike was sold with, else the one that the shop shows now."""
    product = db.scalars(
        select(Product).join(Variant).where(Variant.id == line.variant_id)
    ).one()
    if line.photos:
        path: str | None = line.photos[0]["url"]
    elif photo := db.scalar(photo_query(product.id).limit(1)):
        path = photo_url(photo.id)
    else:
        path = catalogue_poster(product, line.finish)
    if not path:
        return None
    return {
        "poster_path": path,
        "angle_paths": [],
        "glb_path": None,
        "usdz_path": None,
        "reference_size": None,
    }


def card(
    db: Session, order: Order, bike: OrderUnit, line: OrderLine, when: datetime
) -> dict[str, Any]:
    media = db.get(ProductMedia, line.media_id) if line.media_id else None
    active = bike.disposition == "active"
    # A bike that went back may already be someone else's.
    serial = last_serial(db, bike.id) if active else None
    history = events(db, bike.id)
    ids = {bike.id, *(event.unit_id for event in history)}
    returns = list(
        db.execute(
            select(ReturnClaim.unit_id, ReturnClaim.status, ReturnClaim.requested_at)
            .where(ReturnClaim.unit_id.in_(ids))
            .order_by(ReturnClaim.requested_at)
        ).mappings()
    )
    notices = list(
        db.execute(
            select(FitNotice.reason, FitNotice.withdrawn_at)
            .join(BookingUnit, BookingUnit.booking_id == FitNotice.booking_id)
            .where(BookingUnit.unit_id.in_(ids))
            .distinct()
        ).mappings()
    )
    return {
        "order_id": order.id,
        "bike_unit_id": bike.id,
        "ordinal": bike.ordinal,
        "name": line.name,
        "sku": line.sku,
        "size": line.size,
        "finish": line.finish,
        "lot": bike.lot,
        "serial": serial.serial if serial else None,
        "revision": revision(db, order, bike, line),
        "received_at": when,
        "active": active,
        "media": media_view(media)
        if media and media.photo_reviewed_at
        else shop_photo(db, line),
        "events": [
            dict(
                id=e.id,
                unit_id=e.unit_id,
                recorded_at=e.recorded_at,
                store_id=e.store_id,
                **{k: v for k, v in e.facts.items() if k != "consent_reference"},
            )
            for e in history
        ],
        "returns": [dict(row) for row in returns],
        "notices": [dict(row) for row in notices],
    }


def cards(db: Session, order: Order, active: bool) -> list[dict[str, Any]]:
    result = []
    for bike, line in db.execute(
        select(OrderUnit, OrderLine)
        .join(OrderLine)
        .where(OrderLine.order_id == order.id, OrderLine.size.is_not(None))
        .order_by(OrderLine.id, OrderUnit.ordinal)
    ):
        when = handed(db, order, bike)
        if when and (not active or bike.disposition == "active"):
            result.append(card(db, order, bike, line, when))
    return result


class CompletedVisit(BaseModel):
    id: UUID
    name_en: str
    name_vi: str
    starts_at: datetime
    customer_name: str | None


@router.get("/admin/units/{unit_id}/completed-visits")
def completed_visits(
    unit_id: UUID,
    request: Request,
    response: Response,
    db: SessionDep,
    q: Annotated[str, Query(max_length=320)] = "",
) -> list[CompletedVisit]:
    """The visits that `append` takes as evidence for this unit."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        unit = db.get(OrderUnit, unit_id)
        if unit is None:
            raise missing()
        store = handover_store(unit)
        require_store(actor, store)
        name = Order.snapshot["contact"]["name"].astext
        rows = db.execute(
            select(Booking, name)
            .join(BookingUnit, BookingUnit.booking_id == Booking.id)
            .join(Order, Order.id == Booking.order_id)
            .where(
                BookingUnit.unit_id == unit_id,
                Booking.store_id == store,
                Booking.completed_at.is_not(None),
            )
            .order_by(Booking.starts_at.desc(), Booking.id)
        )
        visits = [
            CompletedVisit(
                id=booking.id,
                **service_names(db, booking),
                starts_at=booking.starts_at,
                customer_name=customer,
            )
            for booking, customer in rows
        ]
        # One unit has a handful of visits, so they are searched here.
        return [
            visit
            for visit in visits
            if fold(q.strip())
            in fold(
                f"{visit.id} {visit.name_vi} {visit.name_en} {visit.customer_name or ''}"
            )
        ]


@router.get("/orders/{order_id}/handover")
def handover(order_id: UUID, request: Request, db: SessionDep) -> list[dict[str, Any]]:
    order = db.scalar(
        owned_orders(customer(request, db).id).where(Order.id == order_id)
    )
    if not order:
        raise missing()
    return cards(db, order, False)


@router.get("/me/bikes")
def bikes(request: Request, db: SessionDep) -> list[dict[str, Any]]:
    return [
        bike | {"visits": bike_visits(db, bike)}
        for order in db.scalars(owned_orders(customer(request, db).id))
        for bike in cards(db, order, True)
    ]


def bike_visits(db: Session, bike: dict[str, Any]) -> list[Any]:
    """Visits that name the bike itself or a part recorded on it."""
    from tori.repair import service_visits  # its imports lead back to this module

    units = {bike["bike_unit_id"], *(event["unit_id"] for event in bike["events"])}
    return service_visits(
        db,
        Booking.id.in_(
            select(BookingUnit.booking_id).where(BookingUnit.unit_id.in_(units))
        )
        # The free first-year service names its bike here.
        | (Booking.policy["visit"]["unit_id"].astext == str(bike["bike_unit_id"])),
    )


def owned_bike(
    db: Session, user_id: UUID, target: UUID, *, lock: bool = True
) -> tuple[Order, OrderUnit, OrderLine]:
    pair = db.execute(
        select(OrderUnit, OrderLine)
        .join(OrderLine)
        .where(OrderUnit.id == target, OrderLine.size.is_not(None))
    ).one_or_none()
    if not pair:
        raise missing()
    bike, line = pair
    query = owned_orders(user_id).where(Order.id == line.order_id)
    order = db.scalar(query.with_for_update(of=Order) if lock else query)
    if not order:
        raise missing()
    if lock:
        db.refresh(bike)
    if not available(db, order, bike):
        raise missing()
    return order, bike, line


class Point(BaseModel):
    en: TextValue
    vi: TextValue
    interface: Interface
    position: tuple[FiniteFloat, FiniteFloat, FiniteFloat] | None = None
    dimension: TextValue | None = None
    skus: list[TextValue]
    services: list[TextValue]


def parts(
    db: Session,
    host: Variant,
    version: int | None,
    media_id: int | None,
    lot: str | None,
    history: list[HandoverEvent] | None,
    locale: Literal["vi", "en"],
) -> list[dict[str, Any]]:
    if not media_id or not version:
        return []
    media = db.get(ProductMedia, media_id)
    if not media or not media.photo_reviewed_at or media.product_id != host.product_id:
        return []
    result = []
    for row in db.scalars(
        select(PartHotspot)
        .where(
            PartHotspot.variant_id == host.id,
            PartHotspot.revision == version,
            PartHotspot.media_id == media_id,
            PartHotspot.reviewed_at.is_not(None),
        )
        .order_by(PartHotspot.id)
    ):
        try:
            point = Point.model_validate(row.details)
        except ValidationError:
            continue
        options = []
        for item in db.scalars(
            active_variants()
            .where(Variant.sku.in_(point.skus), Variant.bike_id.is_(None))
            .order_by(Variant.sku)
        ):
            lots = set(
                db.scalars(
                    select(Inventory.lot).where(
                        Inventory.variant_id == item.id,
                        Inventory.on_hand > Inventory.held,
                    )
                )
            )
            hosts = (
                {lot}
                if lot
                else set(
                    db.scalars(
                        select(Inventory.lot).where(
                            Inventory.variant_id == host.id,
                            Inventory.on_hand > Inventory.held,
                        )
                    )
                )
            )
            status = "unknown"
            reason = "inspection_required"
            evidence_id = None
            if history is not None and any(
                e.facts["kind"] == "installed"
                and e.facts["position"] == point.interface
                for e in history
            ):
                status, reason = "does_not_fit", "occupied"
            elif (
                point.dimension
                and host.revision == version
                and len(lots) == len(hosts) == 1
                and (
                    history is None
                    or (
                        any(e.facts["kind"] == "inspection" for e in history)
                        and all(
                            e.facts["kind"] in ("inspection", "loose") for e in history
                        )
                    )
                )
            ):
                decision = check_hardware(
                    db,
                    Check(
                        host_sku=host.sku,
                        attachment_sku=item.sku,
                        interface=point.interface,
                        host_lot=next(iter(hosts)),
                        attachment_lot=next(iter(lots)),
                    ),
                )
                status, reason = decision.result, decision.reason
                evidence_id = decision.evidence_id
            bike, part = (
                db.get(Product, host.product_id),
                db.get(Product, item.product_id),
            )
            specified = (
                specification_fit(point.interface, bike, part)
                if bike and part
                else Decision(result="unknown", reason="host_specification_missing")
            )
            if (
                history is None
                and evidence_id is None
                and specified.result != "unknown"
            ):
                # Without staff evidence the published specs may still decide.
                status, reason = specified.result, specified.reason
            options.append(
                {
                    "sku": item.sku,
                    "result": status,
                    "reason": reason,
                    "available": bool(lots and item.price_vnd),
                    "previews": preview_item(db, item, locale)
                    if lots and item.price_vnd
                    else [],
                }
                # A handover verdict needs an inspection; the specs are shown apart.
                | ({} if history is None else {"specification": specified.result})
            )
        services = [
            {"code": s.code, "en": s.name_en, "vi": s.name_vi}
            for s in db.scalars(
                select(Service).where(
                    Service.code.in_(point.services), Service.active.is_(True)
                )
            )
        ]
        result.append(
            {
                "id": row.id,
                "en": point.en,
                "vi": point.vi,
                "dimension": point.dimension,
                "interface": point.interface,
                "position": point.position if media.reviewed_at else None,
                "options": options,
                "services": services,
            }
        )
    return result


@router.get("/products/{slug}/parts")
def product_parts(
    slug: str, sku: str, db: SessionDep, locale: Literal["vi", "en"] = "vi"
) -> list[dict[str, Any]]:
    host = db.scalar(
        active_variants().where(
            Product.slug == slug, Variant.sku == sku, Variant.bike_id.is_not(None)
        )
    )
    if not host:
        raise missing()
    media_id = db.scalar(
        select(variant_media_id).select_from(Variant).where(Variant.id == host.id)
    )
    return parts(db, host, host.revision, media_id, None, None, locale)


@router.get("/me/bikes/{target}/parts")
def bike_parts(
    target: UUID, request: Request, db: SessionDep, locale: Literal["vi", "en"] = "vi"
) -> list[dict[str, Any]]:
    order, bike, line = owned_bike(db, customer(request, db).id, target, lock=False)
    host = db.get(Variant, line.variant_id)
    if not host:
        raise missing()
    return parts(
        db,
        host,
        revision(db, order, bike, line),
        line.media_id,
        bike.lot,
        events(db, bike.id),
        locale,
    )


class Addition(CartVersion):
    model_config = ConfigDict(extra="forbid")
    sku: TextValue
    loose: Literal[True]


@router.post("/me/bikes/{target}/items", dependencies=mutation, status_code=201)
def add_item(
    target: UUID, data: Addition, request: Request, response: Response, db: SessionDep
) -> CartView:
    with db.begin():
        user = customer(request, db)
        cart = locked_edit_cart(db, request, response, data)
        owned_bike(db, user.id, target)
        prior = db.scalar(
            select(Order.state).where(
                Order.checkout_id == cart.checkout_id,
                Order.state.in_(["pending", "checking"]),
            )
        )
        if prior:
            raise conflict("payment_unresolved")
        item = db.scalar(
            active_variants()
            .where(Variant.sku == data.sku, Variant.bike_id.is_(None))
            .with_for_update(read=True)
        )
        if (
            not item
            or not item.price_vnd
            or not db.scalar(
                select(Inventory.store_id).where(
                    Inventory.variant_id == item.id, Inventory.on_hand > Inventory.held
                )
            )
        ):
            raise conflict("stock_unavailable")
        if db.get(CartLine, (cart.checkout_id, item.id)):
            raise conflict("item_already_in_cart")
        if cart_full(db, cart.checkout_id):
            raise conflict("cart_full")
        db.add(
            CartLine(
                checkout_id=cart.checkout_id,
                variant_id=item.id,
                quantity=1,
                bike_unit_id=target,
            )
        )
        cart.revision += 1
        db.flush()
        return cart_view(db, cart)


def preview_item(
    db: Session, item: Variant, locale: Literal["vi", "en"]
) -> list[dict[str, Any]]:
    """Project one loose replacement without creating a checkout or reserving stock."""
    now = database_time(db)
    try:
        rate = quote_rate(db, locale, now)
    except HTTPException as error:
        if error.status_code == 503:
            return []
        raise
    stocks: dict[int, StoreStock] = {}
    for row in db.scalars(
        select(Inventory)
        .where(Inventory.variant_id == item.id)
        .order_by(Inventory.store_id, Inventory.lot)
    ):
        stock = stocks.setdefault(
            row.store_id, StoreStock(store_id=row.store_id, available=0, revision=0)
        )
        stock._lots[row.lot] = row.on_hand - row.held
        stock.available += row.on_hand - row.held
        stock.revision += row.revision
    line = CartItem(
        sku=item.sku,
        quantity=1,
        size=item.size,
        finish=item.finish,
        options=item.options,
        unit_vnd=item.price_vnd,
        variant_id=item.id,
        variant_revision=item.revision,
        weight_grams=item.weight_grams,
        includes_bike=False,
        stock=list(stocks.values()),
    )
    cart = CartView(checkout_id=UUID(int=0), revision=1, server_time=now, lines=[line])
    result = []
    for store in db.scalars(select(Store).order_by(Store.id)):
        request = QuoteRequest(
            checkout_id=cart.checkout_id,
            revision=1,
            locale=locale,
            pickup_store_id=store.id,
        )
        offer = quote_view(request, cart, rate, [], [], load_discounts(db, []), now, [])
        result.append(
            {
                "store": store.name_vi if locale == "vi" else store.name_en,
                "total_minor": offer.total_minor,
                "currency": offer.currency,
                "transfer": offer.transfer_days,
            }
        )
    return result
