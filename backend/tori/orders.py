import hashlib
import logging
import os
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from typing import cast as typing_cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator
from sqlalchemy import Connection, Engine, String, and_, cast, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account import Mailbox
from tori.account_mail import queue_visit_reminder, recipient_allowed
from tori.address import with_dots
from tori.auth import rate_limit, require_origin
from tori.catalogue import photo_url, variant_media_id
from tori.checkout import (
    CartRevision,
    CartView,
    CashMethod,
    CheckoutOffer,
    ChosenMethod,
    QuoteRequest,
    QuoteView,
    active_checkout,
    bind_fit,
    cart_view,
    cash_phone,
    check_revision,
    checkout_rate,
    conflict,
    delivery_routes,
    deposit_hold,
    fit_snapshot,
    limit_open_orders,
    locked_cart,
    pays_cash,
    quote_view,
    require_cash_customer,
    service_offers,
    shipping_bands,
    validate_targets,
)
from tori.db import Database
from tori.discounts import load_discounts
from tori.hardware_fit import fit_pairs
from tori.models import (
    Appointment,
    Booking,
    BookingUnit,
    CaptureDecision,
    CartLine,
    CartService,
    Checkout,
    HardwareFitEvidence,
    Hold,
    HoldLine,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    PickupSlot,
    PreOwnedBike,
    Product,
    ProductPhoto,
    ProductTranslation,
    Quote,
    Refund,
    RewardRule,
    Shipment,
    StockMovement,
    Transfer,
    Variant,
    WorkshopDay,
)
from tori.notices import note_order
from tori.point_offers import reserve_offer
from tori.rates import database_time, local_time
from tori.rewards import reserve_rewards, sync_rewards
from tori.stripe_request import session_request, stripe_ready
from tori.trade_in_credit import sync_trade_in, usable_trade_in
from tori.warranty_terms import variant_terms
from tori.workshop import (
    day_key,
    earliest_pickup,
    fits,
    goods_ready,
    lock_days,
    pinned_fit_valid,
    reserve,
    slot_available,
)

router = APIRouter()
hold_duration = timedelta(minutes=30)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
]


class PayRequest(CartRevision):
    checkout_id: UUID
    quote_id: UUID
    payment_method: ChosenMethod | None = None
    email: str = Field(
        min_length=3,
        max_length=254,
        pattern=r"^[^\s@]+@[^\s@]+[.\u3002\uff0e\uff61][^\s@]+$",
    )
    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=40)
    fitted_return_terms_revision: int | None = Field(default=None, gt=0)

    @field_validator("email")
    @classmethod
    def recoverable(cls, value: str) -> str:
        # A guest can only reach the order again through an address Mailbox takes.
        Mailbox.normalize(value)
        return with_dots(value)

    @field_validator("phone")
    @classmethod
    def reachable(cls, value: str, info: ValidationInfo) -> str:
        # Open cash orders are counted per number, and the store calls it.
        if pays_cash(info.data.get("payment_method")) and cash_phone(value) is None:
            raise ValueError("Enter one phone number")
        return value


class CashPaymentView(BaseModel):
    method: CashMethod
    state: Literal["cash_due", "cash_received", "void"]
    amount_minor: int
    currency: Literal["VND"] = "VND"
    # Paid online before; amount_minor is then the rest.
    deposit_minor: int = 0


def cash_view(order: Order, payment: Payment | None) -> CashPaymentView | None:
    """What the store takes in cash: a cash order, or the rest after a deposit."""
    if payment is not None and payment.method == "card":
        if payment.state not in ("deposit_paid", "cash_received", "void"):
            return None
        return CashPaymentView(
            method="cash_pickup",
            state="cash_due"
            if payment.state == "deposit_paid"
            else typing_cast(Literal["cash_received", "void"], payment.state),
            amount_minor=order.total_minor - payment.expected_minor,
            deposit_minor=payment.expected_minor,
        )
    if payment is None or payment.method not in ("cash_pickup", "cash_delivery"):
        return None
    return CashPaymentView(
        method=typing_cast(CashMethod, payment.method),
        state=typing_cast(Literal["cash_due", "cash_received", "void"], payment.state),
        amount_minor=payment.expected_minor,
    )


class PayView(BaseModel):
    order_id: UUID
    state: str
    deadline: datetime
    server_time: datetime
    cash: CashPaymentView | None = None


def view(order: Order, now: datetime, payment: Payment | None = None) -> PayView:
    state = order.state
    if state == "pending" and now >= order.deadline:
        state = "checking"
    return PayView(
        order_id=order.id,
        state=state,
        deadline=order.deadline,
        server_time=now,
        cash=cash_view(order, payment),
    )


def lock_inventory(
    db: Session, variant_ids: set[int]
) -> dict[tuple[int, int, str], Inventory]:
    return {
        (stock.store_id, stock.variant_id, stock.lot): stock
        for stock in db.scalars(
            select(Inventory)
            .where(Inventory.variant_id.in_(variant_ids))
            .order_by(Inventory.store_id, Inventory.variant_id, Inventory.lot)
            .with_for_update()
        )
    }


def lock_variants(db: Session, variant_ids: set[int]) -> None:
    list(
        db.scalars(
            select(Variant.id)
            .where(Variant.id.in_(variant_ids))
            .order_by(Variant.id)
            .with_for_update(read=True)
        )
    )
    list(
        db.scalars(
            select(Product.id)
            .where(
                Product.id.in_(
                    select(Variant.product_id).where(Variant.id.in_(variant_ids))
                )
            )
            .order_by(Product.id)
            .with_for_update(read=True)
        )
    )


def move(
    db: Session,
    order: Order,
    stock: Inventory,
    operation: str,
    physical: int,
    held: int,
) -> None:
    stock.on_hand += physical
    stock.held += held
    stock.revision += 1
    db.add(
        StockMovement(
            order_id=order.id,
            operation=operation,
            store_id=stock.store_id,
            variant_id=stock.variant_id,
            lot=stock.lot,
            physical_delta=physical,
            held_delta=held,
        )
    )


def lock_units(db: Session, order: Order) -> list[tuple[OrderUnit, int]]:
    return list(
        db.execute(
            select(OrderUnit, OrderLine.variant_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderUnit.id)
            .with_for_update(of=OrderUnit)
        )
        .tuples()
        .all()
    )


def restore_stock(
    db: Session,
    order: Order,
    operation: str,
    items: list[tuple[OrderUnit, int, int]],
    *,
    inspected: bool = False,
) -> None:
    if not items:
        return
    mounted = set(
        db.scalars(
            select(BookingUnit.unit_id)
            .join(Booking, Booking.id == BookingUnit.booking_id)
            .join(
                HardwareFitEvidence,
                cast(HardwareFitEvidence.id, String) == Booking.fit_pin,
            )
            .join(OrderUnit, OrderUnit.id == BookingUnit.unit_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(
                Booking.order_id == order.id,
                BookingUnit.unit_id.in_({unit.id for unit, _, _ in items}),
                # A stock inspection only permits restock before withdrawal.
                HardwareFitEvidence.withdrawn_at.is_not(None) if inspected else true(),
                Booking.id.in_(
                    select(BookingUnit.booking_id).where(BookingUnit.fitted)
                ),
                or_(
                    and_(
                        OrderLine.variant_id == HardwareFitEvidence.host_variant_id,
                        OrderUnit.lot == HardwareFitEvidence.host_lot,
                    ),
                    and_(
                        OrderLine.variant_id
                        == HardwareFitEvidence.attachment_variant_id,
                        OrderUnit.lot == HardwareFitEvidence.attachment_lot,
                    ),
                ),
            )
        )
    )
    quantities: Counter[tuple[int, int, str]] = Counter()
    destinations: dict[int, int] = {}
    for unit, variant, store in items:
        assert unit.disposition in ("active", "awaiting_receipt")
        if unit.id in mounted:
            unit.disposition = "quarantined"
            continue
        unit.disposition = "restored"
        quantities[store, variant, unit.lot] += 1
        if store != unit.source_store_id:
            destinations[variant] = store
    if not quantities:
        return
    variants = {variant for _, variant, _ in quantities}
    if destinations:
        for listing in db.scalars(
            select(PreOwnedBike)
            .where(PreOwnedBike.variant_id.in_(destinations))
            .order_by(PreOwnedBike.variant_id)
            .with_for_update()
        ):
            store = destinations[listing.variant_id]
            if listing.store_id != store:
                listing.store_id = store
                listing.revision += 1
    lock_variants(db, variants)
    inventory = lock_inventory(db, variants)
    for key, amount in sorted(quantities.items()):
        stock = inventory.get(key)
        if stock is None:
            store_id, variant_id, lot = key
            db.execute(
                insert(Inventory)
                .values(store_id=store_id, variant_id=variant_id, lot=lot)
                .on_conflict_do_nothing(
                    index_elements=["store_id", "variant_id", "lot"]
                )
            )
            stock = db.get(Inventory, key, with_for_update=True)
            assert stock is not None
        move(db, order, stock, operation, amount, 0)


def queue(
    db: Session, order: Order, kind: str, suffix: str = "", **payload: str | int
) -> None:
    db.add(
        OutboxJob(
            operation_key=f"{kind}:{order.id}{suffix}",
            kind=kind,
            order_id=order.id,
            payload=payload,
        )
    )
    note_order(db, order, kind, suffix)


def queue_confirmation(db: Session, order: Order) -> None:
    """A cash or free order's confirmation, under a per-account, per-inbox cap.

    Placing one costs nothing, so without it anyone could flood an inbox.
    """
    contact = order.snapshot.get("contact")
    email = contact.get("email") if isinstance(contact, dict) else None
    # Keyed per account too: one account cannot use up another's mail to that inbox.
    kind = f"order_mail:{order.principal}"
    if not isinstance(email, str) or recipient_allowed(db, email, kind):
        queue(db, order, "confirm_order")
    else:
        note_order(db, order, "confirm_order")  # The cap is about the inbox only.
        logging.getLogger(__name__).warning(
            "Order confirmation dropped by the inbox cap: order=%s", order.id
        )


def slot_window(slot: PickupSlot) -> list[str]:
    return [slot.starts_at.isoformat(), slot.ends_at.isoformat()]


def same_cart(previous: CartView, current: CartView) -> bool:
    # Stock counts move with every other order; the offer compares what they allow.
    omit = {"stock", "unit_usd_minor"}
    for before, after in zip(previous.lines, current.lines, strict=False):
        if before.model_dump(exclude=omit) != after.model_dump(exclude=omit):
            return False
    return (
        len(previous.lines) == len(current.lines)
        and previous.services == current.services
    )


def snapshot_fulfilment(
    db: Session, order: Order, cart: CartView, offer: CheckoutOffer, locale: str
) -> dict[str, str]:
    shipments = {
        route.store_id: Shipment(
            order_id=order.id,
            store_id=route.store_id,
            status="reserved",
            promised_on=route.promised_on,
            fee_vnd=route.fee_vnd,
            coverage_revision=route.coverage_revision,
        )
        for route in offer.delivery_routes
    }
    transfers = {}
    if offer.pickup_store_id is not None:
        transfers = {
            origin: Transfer(
                order_id=order.id,
                source_store_id=origin,
                destination_store_id=offer.pickup_store_id,
                status="reserved",
            )
            for origin in sorted(
                {allocation.store_id for allocation in offer.allocations}
            )
            if origin != offer.pickup_store_id
        }
    variant_ids = [item.variant_id for item in cart.lines]
    labels_and_media = {
        variant_id: (name, media_id)
        for variant_id, name, media_id in db.execute(
            select(Variant.id, ProductTranslation.name, variant_media_id)
            .outerjoin(
                ProductTranslation,
                (Variant.product_id == ProductTranslation.product_id)
                & (ProductTranslation.locale == locale),
            )
            .where(Variant.id.in_(variant_ids))
        )
    }
    photo_rows = db.execute(
        select(Variant.id, ProductPhoto)
        .join(ProductPhoto, ProductPhoto.product_id == Variant.product_id)
        .where(Variant.id.in_(variant_ids), ProductPhoto.retired.is_(False))
        .order_by(ProductPhoto.position, ProductPhoto.id)
    )
    photo_snapshots: dict[int, list[dict[str, str]]] = {}
    for photo_variant, photo in photo_rows:
        photo_snapshots.setdefault(photo_variant, []).append(
            {"url": photo_url(photo.id), "alt_vi": photo.alt_vi, "alt_en": photo.alt_en}
        )
    prices = {
        allocation.variant_id: allocation.unit_minor for allocation in offer.allocations
    }
    lines = {
        item.variant_id: OrderLine(
            order_id=order.id,
            variant_id=item.variant_id,
            sku=item.sku,
            name=labels_and_media[item.variant_id][0] or item.sku,
            media_id=labels_and_media[item.variant_id][1],
            photos=photo_snapshots.get(item.variant_id, []),
            size=item.size,
            finish=item.finish,
            options=item.options,
            quantity=item.quantity,
            unit_minor=prices[item.variant_id],
        )
        for item in cart.lines
    }
    db.add_all([*shipments.values(), *transfers.values(), *lines.values()])
    db.flush()
    ordinals: Counter[int] = Counter()
    for allocation in offer.allocations:
        variant_id = allocation.variant_id
        assert variant_id is not None
        line = lines[variant_id]
        shipment = shipments.get(allocation.store_id)
        transfer = transfers.get(allocation.store_id)
        first = ordinals[variant_id] + 1
        ordinals[variant_id] += allocation.quantity
        ordinal = first
        for lot, quantity in allocation.lot_quantities().items():
            for _ in range(quantity):
                discount = allocation.unit_discount_minor + int(
                    ordinal - first < allocation.extra_discount_units
                )
                db.add(
                    OrderUnit(
                        line_id=line.id,
                        ordinal=ordinal,
                        source_store_id=allocation.store_id,
                        lot=lot,
                        shipment_id=shipment.id if shipment else None,
                        pickup_store_id=offer.pickup_store_id,
                        transfer_id=transfer.id if transfer else None,
                        gross_minor=allocation.unit_minor,
                        discount_minor=discount,
                        net_minor=allocation.unit_minor - discount,
                    )
                )
                ordinal += 1
    return {line.sku: line.name for line in lines.values()}


def accept_fulfilment(
    order: Order, shipments: list[Shipment], transfers: list[Transfer]
) -> None:
    for shipment in shipments:
        shipment.status = "preparing"
    for transfer in transfers:
        transfer.status = "allocated"
    order.revision += 1


def start_order(
    db: Database, checkout: Checkout, data: PayRequest, key: str
) -> PayView:
    principal = checkout.user_id or checkout.guest_id
    assert principal is not None
    digest = hashlib.sha256(
        data.model_dump_json(exclude_none=True).encode()
    ).hexdigest()
    existing = db.scalar(
        select(Order).where(Order.checkout_id == checkout.id, Order.request_key == key)
    )
    if existing is not None:
        if existing.request_digest != digest:
            raise conflict("idempotency_conflict")
        return view(existing, database_time(db), db.get(Payment, existing.id))
    if (
        db.scalar(
            select(Order.id).where(
                Order.principal == principal, Order.request_key == key
            )
        )
        is not None
    ):
        raise conflict("idempotency_conflict")
    blocking = db.scalar(
        select(Order).where(
            Order.checkout_id == checkout.id,
            Order.state.in_(("pending", "checking", "kept")),
        )
    )
    if blocking is not None:
        raise conflict(
            "checkout_kept" if blocking.state == "kept" else "payment_unresolved",
            order_id=str(blocking.id),
            state=view(blocking, database_time(db)).state,
        )

    cart = locked_cart(db, checkout)
    check_revision(cart, data.revision)
    quote = db.get(Quote, data.quote_id)
    if quote is None or quote.checkout_id != checkout.id:
        raise HTTPException(404, detail={"code": "quote_not_found"})
    if (
        quote.cart_revision != cart.revision
        or quote.snapshot["principal"] != str(principal)
        # Taken out when the customer switched the offers off.
        or "point_offer" not in quote.snapshot["quote"]
    ):
        raise conflict("quote_changed", revision=cart.revision)

    terms = QuoteRequest.model_validate(quote.snapshot["request"])
    if terms.payment_method != data.payment_method:
        raise conflict("payment_method_changed", revision=cart.revision)
    offered = QuoteView.model_validate(quote.snapshot["quote"])
    if pays_cash(data.payment_method) or offered.deposit_minor:
        limit_open_orders(
            db,
            principal,
            cart,
            data.phone,
            deposit=offered.deposit_minor > 0,
            guest=checkout.user_id is None,
        )
    if any(item.variant_id is None for item in offered.allocations):
        raise conflict("quote_changed", revision=cart.revision)
    validate_targets(db, checkout, cart)
    routes = delivery_routes(db, terms.delivery_locality)
    bands = shipping_bands(db, terms.delivery_locality)
    discounts = load_discounts(db, terms.discount_codes)
    variant_ids = set(
        db.scalars(
            select(CartLine.variant_id).where(CartLine.checkout_id == cart.checkout_id)
        )
    )
    lock_variants(db, variant_ids)
    pairs = fit_pairs(
        db,
        {
            service.fit_pin
            for service in offered.services
            if service.fit_pin is not None
        },
        variant_ids,
    )
    inventory = lock_inventory(db, variant_ids)
    slot = (
        db.get(PickupSlot, terms.pickup_slot_id, with_for_update=True)
        if terms.pickup_slot_id is not None
        else None
    )
    days = lock_days(
        db,
        {day_key(service.store_id, service.starts_at) for service in offered.services},
    )
    current = cart_view(db, cart, locked_stock=inventory)
    now = current.server_time
    if now >= quote.expires_at:
        raise conflict("quote_expired", revision=cart.revision)
    rate = checkout_rate(db, terms, current, now)
    services = service_offers(db, current, terms, rate)
    bind_fit(current, services, pairs)
    if not fits(db, days, services, now):
        raise conflict("workshop_unavailable", revision=cart.revision)
    version = offered.reward_rule_version
    rule = db.get(RewardRule, version) if version is not None else None
    # Locked until the order holds it, so one credit never pays for two orders.
    credit = (
        usable_trade_in(
            db,
            checkout.user_id,
            terms.trade_in_id,
            cart.revision,
            pickup=terms.pickup_store_id is not None,
            lock=True,
        )
        if terms.trade_in_id is not None
        else None
    )
    latest = quote_view(
        terms,
        current,
        rate,
        routes,
        bands,
        discounts,
        now,
        services,
        rule,
        delivery_day=offered.server_time.astimezone(local_time).date(),
        trade_in_vnd=credit.credit_vnd if credit is not None else None,
    )
    omit = {
        "server_time",
        "rate_stale",
        "fulfilment",
        "quote_id",
        "expires_at",
        "delivery_estimates",
        "point_offer",
    }
    if (
        offered.model_dump(exclude=omit) != latest.model_dump(exclude=omit)
        or any(
            route.promised_on < now.astimezone(local_time).date()
            for route in latest.delivery_routes
        )
        or quote.snapshot.get("fit_pairs", {}) != fit_snapshot(services)
        or not same_cart(CartView.model_validate(quote.snapshot["cart"]), current)
    ):
        raise conflict("quote_changed", revision=cart.revision)

    if any(
        service.fitted_return_terms is not None
        and service.fitted_return_terms.revision != data.fitted_return_terms_revision
        for service in services
    ):
        raise conflict("fitted_return_terms_required", revision=cart.revision)
    earliest = earliest_pickup(
        now,
        now,
        any(item.includes_bike for item in current.lines),
        [service.ends_at for service in services if service.goods_skus],
    )
    if (
        terms.pickup_store_id is not None
        and latest.transfer_days is None
        and (
            slot is None
            or not slot_available(db, slot, now, earliest, terms.pickup_store_id)
            or slot_window(slot) != quote.snapshot.get("slot_window")
        )
    ):
        raise conflict("slot_unavailable", revision=cart.revision)

    if (
        data.payment_method is None
        and latest.total_minor > 0
        and not stripe_ready(os.environ.get("STRIPE_SECRET_KEY", ""))
    ):
        raise HTTPException(503, detail={"code": "payment_unavailable"})
    deadline = min([now + hold_duration, *(service.starts_at for service in services)])
    if data.payment_method == "cash_pickup":
        assert slot is not None
        deadline = slot.ends_at + timedelta(hours=24)
    elif data.payment_method == "cash_delivery":
        deadline = max(
            now + timedelta(hours=24),
            datetime.combine(
                latest.delivery_routes[0].promised_on + timedelta(days=1),
                time.min,
                tzinfo=local_time,
            ),
        )
    order = Order(
        checkout_id=checkout.id,
        quote_id=quote.id,
        principal=principal,
        request_key=key,
        request_digest=digest,
        state="pending",
        deadline=deadline,
        currency=latest.currency,
        total_minor=latest.total_minor,
        snapshot={
            **quote.snapshot,
            "reserved_at": now.isoformat(),
            "contact": data.model_dump(mode="json", include={"email", "name", "phone"}),
            "warranties": {
                sku: [row.model_dump(mode="json") for row in rows]
                for sku, rows in variant_terms(db, variant_ids).items()
            },
        },
    )
    db.add(order)
    db.flush()
    if version is not None:
        assert checkout.user_id is not None
        reserve_rewards(db, checkout.user_id, order, offered.reward_points)
        if offered.point_offer is not None:
            reserve_offer(db, checkout.user_id, order, offered.point_offer)
    if credit is not None:
        credit.order_id = order.id
        credit.revision += 1
        credit.updated_at = now
    counts: Counter[tuple[int, int, str]] = Counter()
    for allocation in latest.allocations:
        assert allocation.variant_id is not None
        for lot, quantity in allocation.lot_quantities().items():
            counts[allocation.store_id, allocation.variant_id, lot] += quantity
    for store in sorted({store for store, _, _ in counts}):
        db.add(Hold(order_id=order.id, store_id=store, state="active"))
    db.flush()
    for (store, variant, lot), quantity in sorted(counts.items()):
        move(db, order, inventory[store, variant, lot], "hold", 0, quantity)
        db.add(
            HoldLine(
                order_id=order.id,
                store_id=store,
                variant_id=variant,
                lot=lot,
                quantity=quantity,
            )
        )
    no_charge = latest.total_minor == 0
    cash = pays_cash(data.payment_method)
    payment = Payment(
        order_id=order.id,
        currency=latest.currency,
        expected_minor=latest.deposit_minor or latest.total_minor,
        method=data.payment_method or ("no_charge" if no_charge else "card"),
        state="cash_due" if cash else "no_charge" if no_charge else "pending",
    )
    db.add(payment)
    appointment = None
    if slot is not None:
        appointment = Appointment(order_id=order.id, slot_id=slot.id, state="held")
        db.add(appointment)
    labels = snapshot_fulfilment(db, order, current, latest, terms.locale)
    bookings = reserve(db, order.id, services, "booked" if no_charge else "held")
    if any(service.goods_skus for service in services):
        db.flush()
        units_by_sku: dict[str, list[OrderUnit]] = {}
        for unit, sku in db.execute(
            select(OrderUnit, OrderLine.sku)
            .join(OrderLine)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderUnit.ordinal)
        ):
            units_by_sku.setdefault(sku, []).append(unit)
        claimed_units: set[UUID] = set()
        variant_by_sku = {item.sku: item.variant_id for item in current.lines}
        for booking, service in zip(bookings, services, strict=True):
            for sku in service.goods_skus:
                units = units_by_sku.get(sku, [])
                if service._fit_pair is not None:
                    lot = service._fit_pair.units[variant_by_sku[sku]]
                    units = [
                        unit
                        for unit in units
                        if unit.lot == lot
                        and unit.id not in claimed_units
                        and goods_ready(unit, booking.store_id)
                    ][:1]
                    claimed_units.update(unit.id for unit in units)
                if not units or any(
                    not goods_ready(unit, booking.store_id) for unit in units
                ):
                    raise conflict("workshop_goods_unavailable", sku=sku)
                db.add_all(
                    BookingUnit(booking_id=booking.id, unit_id=unit.id)
                    for unit in units
                )
    if no_charge or cash:
        for stock_key, quantity in sorted(counts.items()):
            move(db, order, inventory[stock_key], "consume", -quantity, -quantity)
        for store in sorted({store for store, _, _ in counts}):
            hold = db.get(Hold, (order.id, store))
            assert hold is not None
            hold.state = "consumed"
        if appointment is not None:
            appointment.state = "booked"
        order.state = "kept"
        if no_charge and bookings:
            db.flush()
            for booking in bookings:
                queue_visit_reminder(db, booking, now)
        shipments = list(
            db.scalars(select(Shipment).where(Shipment.order_id == order.id))
        )
        transfers = list(
            db.scalars(select(Transfer).where(Transfer.order_id == order.id))
        )
        accept_fulfilment(order, shipments, transfers)
        queue_confirmation(db, order)
    elif data.payment_method is None:
        db.add(
            OutboxJob(
                operation_key=f"create_session:{order.id}",
                kind="create_session",
                order_id=order.id,
                payload={
                    "idempotency_key": f"tori-session:{order.id}",
                    "request": session_request(order.id, offered, labels, data.email),
                },
            )
        )
    return view(order, now, payment)


@router.get("/checkout/{checkout_id}/order")
def checkout_order(
    checkout_id: UUID, request: Request, response: Response, db: Database
) -> dict[str, str] | None:
    """Find a submitted order for this checkout without resending the purchase."""
    with db.begin():
        checkout = active_checkout(
            request,
            response,
            db,
            create=False,
            start=False,
            pay_checkout_id=checkout_id,
        )
        if checkout.id != checkout_id:
            raise HTTPException(404, detail={"code": "checkout_not_found"})
        order = db.scalar(
            select(Order).where(
                Order.checkout_id == checkout.id,
                Order.state.in_(("pending", "checking", "kept")),
            )
        )
        return {"id": str(order.id), "state": order.state} if order else None


@router.post("/orders", status_code=201, dependencies=[Depends(require_origin)])
def pay(
    data: PayRequest,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> PayView:
    rate_limit(db, request, order=True)
    # Use independent transactions and drop every purchase lock before re-sweeping.
    bind = db.get_bind()
    expire_due(bind, checkout_id=data.checkout_id, quote_id=data.quote_id, limit=None)
    for retry in (True, False):
        try:
            with db.begin():
                if pays_cash(data.payment_method):
                    require_cash_customer(request, db)
                checkout = active_checkout(
                    request, response, db, pay_checkout_id=data.checkout_id
                )
                if checkout.id != data.checkout_id:
                    raise HTTPException(404, detail={"code": "checkout_not_found"})
                return start_order(db, checkout, data, key)
        except HTTPException as error:
            if (
                not retry
                or error.status_code != 409
                or not expire_due(
                    bind,
                    checkout_id=data.checkout_id,
                    quote_id=data.quote_id,
                    limit=None,
                )
            ):
                raise
    raise AssertionError("Pay retry must return or raise")


def locked_order(db: Session, order_id: UUID) -> Order | None:
    checkout_id = db.scalar(select(Order.checkout_id).where(Order.id == order_id))
    if checkout_id is None:
        return None
    db.get(Checkout, checkout_id, with_for_update=True)
    return db.get(Order, order_id, with_for_update=True)


@dataclass
class LockedReservations:
    holds: list[Hold]
    lines: list[HoldLine]
    inventory: dict[tuple[int, int, str], Inventory]
    appointment: Appointment | None
    shipments: list[Shipment]
    transfers: list[Transfer]
    slot: PickupSlot | None
    route_available: bool
    bookings: list[Booking]
    days: dict[tuple[int, date], WorkshopDay]
    workshop_ready: bool


def lock_reservations(
    db: Session, order: Order, *, verify_route: bool = False
) -> LockedReservations:
    holds = list(
        db.scalars(
            select(Hold)
            .where(Hold.order_id == order.id)
            .order_by(Hold.store_id)
            .with_for_update()
        )
    )
    lines = list(
        db.scalars(
            select(HoldLine)
            .where(HoldLine.order_id == order.id)
            .order_by(HoldLine.store_id, HoldLine.variant_id, HoldLine.lot)
            .with_for_update()
        )
    )
    shipments = (
        list(
            db.scalars(
                select(Shipment)
                .where(Shipment.order_id == order.id)
                .order_by(Shipment.id)
                .with_for_update()
            )
        )
        if verify_route
        else []
    )
    transfers = (
        list(
            db.scalars(
                select(Transfer)
                .where(Transfer.order_id == order.id)
                .order_by(Transfer.id)
                .with_for_update()
            )
        )
        if verify_route
        else []
    )
    appointment = db.get(Appointment, order.id, with_for_update=True)
    bookings = list(
        db.scalars(
            select(Booking)
            .where(Booking.order_id == order.id)
            .order_by(Booking.id)
            .with_for_update()
        )
    )
    linked: list[tuple[BookingUnit, OrderUnit, int]] = []
    if verify_route and bookings:
        linked = list(
            db.execute(
                select(BookingUnit, OrderUnit, OrderLine.variant_id)
                .join_from(BookingUnit, OrderUnit, BookingUnit.unit_id == OrderUnit.id)
                .join_from(OrderUnit, OrderLine, OrderUnit.line_id == OrderLine.id)
                .where(BookingUnit.booking_id.in_([booking.id for booking in bookings]))
                .order_by(OrderUnit.id, BookingUnit.booking_id)
                .with_for_update(of=(BookingUnit, OrderUnit))
            ).tuples()
        )
    available = True
    if verify_route:
        terms = QuoteRequest.model_validate(order.snapshot["request"])
        offer = QuoteView.model_validate(order.snapshot["quote"])
        routes = {
            row.store_id: row for row in delivery_routes(db, terms.delivery_locality)
        }
        available = all(
            (row := routes.get(route.store_id)) is not None
            and row.revision == route.coverage_revision
            for route in offer.delivery_routes
        )
    book_by_id = {booking.id: booking for booking in bookings}
    workshop_ready = all(
        goods_ready(unit, book_by_id[link.booking_id].store_id)
        for link, unit, _ in linked
    )
    variant_ids = {line.variant_id for line in lines}
    lock_variants(db, variant_ids)
    if verify_route:
        pairs = fit_pairs(
            db,
            {booking.fit_pin for booking in bookings if booking.fit_pin is not None},
            variant_ids,
        )
        workshop_ready = workshop_ready and all(
            booking.fit_pin is None
            or pinned_fit_valid(
                booking,
                pairs.get(booking.fit_pin),
                [
                    (variant, unit)
                    for link, unit, variant in linked
                    if link.booking_id == booking.id
                ],
            )
            for booking in bookings
        )
    inventory = lock_inventory(db, variant_ids)
    slot = (
        db.get(PickupSlot, appointment.slot_id, with_for_update=True)
        if appointment
        else None
    )
    days = lock_days(db, {(booking.store_id, booking.day) for booking in bookings})
    return LockedReservations(
        holds,
        lines,
        inventory,
        appointment,
        shipments,
        transfers,
        slot,
        available,
        bookings,
        days,
        workshop_ready,
    )


def release(db: Session, order: Order, locked: LockedReservations) -> None:
    active = {hold.store_id for hold in locked.holds if hold.state == "active"}
    for line in locked.lines:
        if line.store_id in active:
            stock = locked.inventory[line.store_id, line.variant_id, line.lot]
            move(db, order, stock, "release", 0, -line.quantity)
    for hold in locked.holds:
        if hold.store_id in active:
            hold.state = "released"
    if locked.appointment is not None and locked.appointment.state == "held":
        locked.appointment.state = "released"
    for booking in locked.bookings:
        if booking.state == "held":
            booking.state = "expired"
            booking.revision += 1


def card_hold_until(order: Order, payment: Payment | None) -> datetime | None:
    if (
        order.state == "pending"
        and payment is not None
        and payment.method == "card"
        and payment.state == "pending"
        and payment.review_reason is None
    ):
        return order.deadline
    return None


def expire_due(
    bind: Engine | Connection,
    *,
    checkout_id: UUID | None = None,
    quote_id: UUID | None = None,
    limit: int | None = 100,
    cash_only: bool = False,
) -> int:
    """`cash_only` leaves card orders to the payment worker."""
    engine = bind.engine
    with Session(engine) as db:
        cash_due = (
            select(Payment.order_id)
            .where(
                Payment.order_id == Order.id,
                Payment.state.in_(("cash_due", "deposit_paid")),
                or_(
                    Payment.method.in_(("cash_pickup", "card")),
                    select(Shipment.id)
                    .where(
                        Shipment.order_id == Payment.order_id,
                        Shipment.status == "preparing",
                    )
                    .exists(),
                ),
            )
            .exists()
        )
        by_bank = select(Payment.order_id).where(
            Payment.order_id == Order.id, Payment.method == "bank_transfer"
        )
        cash_candidate = and_(Order.state == "kept", cash_due)
        # Only a release from before bank transfers leaves one "checking".
        bank_candidate = and_(
            Order.state.in_(("pending", "checking")), by_bank.exists()
        )
        query = select(Order.id).where(
            or_(cash_candidate, bank_candidate)
            if cash_only
            else or_(Order.state == "pending", cash_candidate, bank_candidate),
            Order.deadline <= func.clock_timestamp(),
            # The provider outcome is unknown under review, so keep the stock held.
            Order.id.not_in(
                select(Payment.order_id).where(Payment.review_reason.is_not(None))
            ),
        )
        if checkout_id is not None:
            cart_variants = select(CartLine.variant_id).where(
                CartLine.checkout_id == checkout_id
            )
            blockers = [
                Order.checkout_id == checkout_id,
                select(HoldLine.order_id)
                .where(
                    HoldLine.order_id == Order.id,
                    HoldLine.variant_id.in_(cart_variants),
                )
                .exists(),
            ]
            if quote_id is not None:
                slot_id = db.scalar(
                    select(
                        Quote.snapshot["request"]["pickup_slot_id"].as_integer()
                    ).where(Quote.id == quote_id, Quote.checkout_id == checkout_id)
                )
                if slot_id is not None:
                    blockers.append(
                        select(Appointment.order_id)
                        .where(
                            Appointment.order_id == Order.id,
                            Appointment.slot_id == slot_id,
                        )
                        .exists()
                    )
            cart_workshop_stores = select(CartService.store_id).where(
                CartService.checkout_id == checkout_id
            )
            blockers.append(
                select(Booking.id)
                .where(
                    Booking.order_id == Order.id,
                    Booking.store_id.in_(cart_workshop_stores),
                )
                .exists()
            )
            query = query.where(or_(*blockers))
        candidates = list(
            db.scalars(query.order_by(Order.deadline, Order.id).limit(limit))
        )
    expired = 0
    for order_id in candidates:
        try:
            with Session(engine) as db, db.begin():
                changed = expire_order(db, order_id)
        except Exception as error:  # noqa: BLE001 - keep expiring the other orders
            # Database errors can quote customer data, so log only the class.
            logging.getLogger(__name__).error(
                "Order expiry failed: order=%s error=%s",
                order_id,
                type(error).__name__,
            )
            continue
        expired += changed
    return expired


def expire_order(db: Session, order_id: UUID) -> bool:
    order = locked_order(db, order_id)
    if order is not None and order.state in ("pending", "checking"):
        payment = db.get(Payment, order.id)
        if payment is not None and payment.review_reason is not None:
            return False
        if payment is not None and payment.method == "bank_transfer":
            if database_time(db) < order.deadline:
                return False
            # No session is left open anywhere: money that still comes goes back.
            close_without_capture(db, order.id)
            return True
        if order.state == "checking":
            return False
        locked = lock_reservations(db, order)
        if database_time(db) >= order.deadline:
            release(db, order, locked)
            order.state = "checking"
            queue(db, order, "expire_session")
            return True
    elif order is not None and order.state == "kept":
        return expire_cash_order(db, order)
    return False


def expire_cash_order(db: Session, order: Order) -> bool:
    from tori.aftercare import refund_deposit  # it imports this module

    payment = db.get(Payment, order.id, with_for_update=True)
    now = database_time(db)
    if (
        payment is None
        or payment.state not in ("cash_due", "deposit_paid")
        or now < order.deadline
    ):
        return False
    appointment = None
    if payment.method != "cash_delivery":
        appointment = db.get(Appointment, order.id, with_for_update=True)
        if appointment is None or appointment.state != "booked":
            return False
    else:
        shipment = db.scalar(
            select(Shipment).where(Shipment.order_id == order.id).with_for_update()
        )
        if shipment is None or shipment.status != "preparing":
            return False
        shipment.status = "cancelled"
    operation = "cash:expired"
    units = lock_units(db, order)
    restore_stock(
        db,
        order,
        operation,
        [(unit, variant, unit.source_store_id) for unit, variant in units],
    )
    if payment.state == "deposit_paid":
        refund_deposit(db, order, payment, operation, [unit for unit, _ in units])
    if appointment is not None:
        db.get(PickupSlot, appointment.slot_id, with_for_update=True)
        appointment.state = "released"
    order.state = "closed"
    order.revision += 1
    payment.state = "void"
    db.add(
        OrderHistory(
            order_id=order.id,
            operation=operation,
            actor_id=order.principal,
            recorded_at=now,
            details={"by": "system", "deadline": order.deadline.isoformat()},
        )
    )
    sync_rewards(db, order)
    sync_trade_in(db, order)
    return True


def observe_expired_session(db: Session, order_id: UUID) -> None:
    order = locked_order(db, order_id)
    if order is None or order.state != "pending":
        return
    locked = lock_reservations(db, order)
    release(db, order, locked)
    order.state = "checking"


def close_without_capture(
    db: Session, order_id: UUID, *, abandon: bool = False
) -> None:
    """Call with verified no-capture evidence, or preserve the fence on abandonment."""
    order = locked_order(db, order_id)
    if order is None or order.state not in ("pending", "checking"):
        return
    payment = db.get(Payment, order.id, with_for_update=True)
    locked = lock_reservations(db, order)
    release(db, order, locked)
    order.abandoned = order.abandoned or abandon
    if abandon and (payment is None or payment.method != "bank_transfer"):
        if order.state == "pending":
            queue(db, order, "expire_session")
        order.state = "checking"
    else:
        order.state = "closed"
        if payment is not None:
            payment.state = "closed"
            payment.review_reason = None
        sync_rewards(db, order)
        sync_trade_in(db, order, unpaid=True)


def decide_capture(
    db: Session,
    order_id: UUID,
    intent_id: str,
    amount_minor: int,
    currency: str,
    *,
    source: Literal["stripe", "bank"] = "stripe",
) -> str:
    """Apply a trusted capture observation in the caller's transaction."""
    order = locked_order(db, order_id)
    payment = db.get(Payment, order_id, with_for_update=True)
    if (
        order is None
        or currency != order.currency
        or amount_minor
        != (order.total_minor if payment is None else payment.expected_minor)
        or amount_minor <= 0
    ):
        raise ValueError("Capture does not match order")
    if payment is not None and payment.method.startswith("cash_"):
        raise ValueError("Cash order cannot receive a Stripe capture")
    if payment is not None and (payment.method == "bank_transfer") != (
        source == "bank"
    ):
        raise ValueError("The money came another way than the order asks for")
    previous = db.get(CaptureDecision, intent_id)
    if previous is not None:
        if previous.order_id != order.id:
            raise ValueError("Capture belongs to another order")
        return previous.outcome
    keep = False
    if order.state in ("pending", "checking"):
        locked = lock_reservations(db, order, verify_route=True)
        now = database_time(db)
        priority = (
            order.state == "pending"
            and now < order.deadline
            and all(hold.state == "active" for hold in locked.holds)
            and all(booking.state == "held" for booking in locked.bookings)
        )
        if not priority:
            release(db, order, locked)
        offer = QuoteView.model_validate(order.snapshot["quote"])
        keep = (
            not order.abandoned
            and bool(locked.lines or locked.bookings)
            and locked.workshop_ready
            and len(locked.bookings) == len(offer.services)
            and fits(
                db,
                locked.days,
                locked.bookings,
                now,
                exclude={booking.id for booking in locked.bookings},
            )
        )
        if locked.appointment is not None:
            slot = locked.slot
            keep = (
                keep
                and slot is not None
                and slot_window(slot) == order.snapshot.get("slot_window")
            )
            if keep and slot is not None:
                cart = CartView.model_validate(order.snapshot["cart"])
                dependent = {
                    service.id for service in offer.services if service.goods_skus
                }
                earliest = earliest_pickup(
                    now,
                    datetime.fromisoformat(order.snapshot["reserved_at"])
                    if priority and "reserved_at" in order.snapshot
                    else cart.server_time
                    if priority
                    else now,
                    any(item.includes_bike for item in cart.lines),
                    [
                        booking.ends_at
                        for booking in locked.bookings
                        if booking.cart_service_id in dependent
                    ],
                )
                keep = slot_available(
                    db, slot, now, earliest, offer.pickup_store_id, exclude=order.id
                )
        if not priority:
            today = now.astimezone(local_time).date()
            keep = (
                keep
                and locked.route_available
                and all(route.promised_on >= today for route in offer.delivery_routes)
            )
            keep = keep and all(
                (
                    stock := locked.inventory[line.store_id, line.variant_id, line.lot]
                ).on_hand
                - stock.held
                >= line.quantity
                for line in locked.lines
            )
        if keep:
            for line in locked.lines:
                stock = locked.inventory[line.store_id, line.variant_id, line.lot]
                move(
                    db,
                    order,
                    stock,
                    "consume",
                    -line.quantity,
                    -line.quantity if priority else 0,
                )
            if priority:
                for hold in locked.holds:
                    hold.state = "consumed"
            if locked.appointment is not None:
                locked.appointment.state = "booked"
            for booking in locked.bookings:
                booking.state = "booked"
                booking.revision += 1
            order.state = "kept"
            for booking in locked.bookings:
                queue_visit_reminder(db, booking, now)
            if payment is not None:
                payment.state = "deposit_paid" if offer.deposit_minor else "captured"
            if offer.deposit_minor:
                order.deadline = now + deposit_hold
            accept_fulfilment(order, locked.shipments, locked.transfers)
            queue(db, order, "confirm_order")
        else:
            release(db, order, locked)
            order.state = "closed"
            if payment is not None:
                payment.state = "reversal_due"
            sync_rewards(db, order)
            sync_trade_in(db, order, unpaid=True)
    if not keep:
        reverse_capture(
            db,
            order,
            intent_id,
            amount_minor,
            source=source,
            reason="bank_not_kept" if source == "bank" else None,
        )
        return "reversal"
    db.add(
        CaptureDecision(
            intent_id=intent_id,
            source=source,
            order_id=order.id,
            outcome="sale",
            amount_minor=amount_minor,
        )
    )
    return "sale"


def reverse_capture(
    db: Session,
    order: Order,
    intent_id: str,
    amount_minor: int,
    *,
    source: Literal["stripe", "bank"] = "stripe",
    reason: str | None = None,
) -> None:
    """Record money that pays for nothing. With a reason staff give it back by hand."""
    db.add(
        CaptureDecision(
            intent_id=intent_id,
            source=source,
            order_id=order.id,
            outcome="reversal",
            amount_minor=amount_minor,
        )
    )
    db.flush()
    fee = QuoteView.model_validate(order.snapshot["quote"]).fee_minor
    db.add(
        Refund(
            order_id=order.id,
            intent_id=intent_id,
            operation=f"reversal:{intent_id}",
            amount_minor=amount_minor,
            includes_delivery_fee=fee > 0 and amount_minor == order.total_minor,
            status="due" if reason is None else "needs_review",
            review_reason=reason,
        )
    )
    if source == "stripe":
        queue(
            db,
            order,
            "reverse_capture",
            f":{intent_id}",
            intent_id=intent_id,
            amount_minor=amount_minor,
        )
