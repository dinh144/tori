"""Swap a returned item for another size or colour at the same price.

No money moves: the new unit takes over the price, delivery and receipt of the
old one. A claim holds one item of the new variant while `exchange_lot` is set.
"""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, aliased

from tori.availability import sellable_variant
from tori.catalogue import variant_media_id
from tori.checkout import conflict
from tori.fulfilment import ExchangeOption, ExchangeView, record
from tori.handover import handover_store
from tori.models import (
    ExchangeRate,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    ReturnClaim,
    Variant,
)
from tori.orders import (
    lock_inventory,
    lock_variants,
    locked_order,
    move,
    restore_stock,
)
from tori.rates import charge_minor, database_time, return_cutoff


def exchange_choices(
    db: Session, order: Order, unit_ids: set[UUID]
) -> dict[UUID, dict[int, ExchangeOption]]:
    """The other variants of each bought product, by variant id."""
    rate_id = order.snapshot["quote"].get("rate_id")
    rate = db.get(ExchangeRate, rate_id) if rate_id is not None else None
    old = aliased(Variant)
    in_stock = (
        select(Inventory.variant_id)
        .where(
            Inventory.variant_id == Variant.id,
            Inventory.store_id
            == func.coalesce(OrderUnit.pickup_store_id, OrderUnit.source_store_id),
            Inventory.on_hand > Inventory.held,
        )
        .correlate(Variant, OrderUnit)
        .exists()
    )
    choices: dict[UUID, dict[int, ExchangeOption]] = {}
    for (
        unit_id,
        gross,
        variant_id,
        sku,
        size,
        finish,
        options,
        price,
        stocked,
    ) in db.execute(
        select(
            OrderUnit.id,
            OrderUnit.gross_minor,
            Variant.id,
            Variant.sku,
            Variant.size,
            Variant.finish,
            Variant.options,
            Variant.price_vnd,
            in_stock,
        )
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .join(old, old.id == OrderLine.variant_id)
        .join(Variant, (Variant.product_id == old.product_id) & (Variant.id != old.id))
        .join(Product, Product.id == Variant.product_id)
        .where(OrderUnit.id.in_(unit_ids), sellable_variant())
        .order_by(Variant.id)
    ):
        choices.setdefault(unit_id, {})[variant_id] = ExchangeOption(
            sku=sku,
            size=size,
            finish=finish,
            options=options,
            status="price_differs"
            if price is None or charge_minor(price, rate) != gross
            else "available"
            if stocked
            else "out_of_stock",
        )
    return choices


def check_option(option: ExchangeOption | None) -> None:
    if option is None:
        raise conflict("exchange_unavailable")
    if option.status != "available":
        raise conflict(f"exchange_{option.status}")


def chosen_variant(db: Session, order: Order, unit: OrderUnit, sku: str) -> int:
    choices = exchange_choices(db, order, {unit.id}).get(unit.id, {})
    variant_id = next((key for key, row in choices.items() if row.sku == sku), None)
    if variant_id is None:
        raise conflict("exchange_unavailable")
    check_option(choices[variant_id])
    return variant_id


def exchange_views(db: Session, order_id: UUID) -> dict[UUID, ExchangeView]:
    return {
        claim.id: ExchangeView(
            sku=variant.sku,
            size=variant.size,
            finish=variant.finish,
            options=variant.options,
            reserved=claim.exchange_lot is not None,
            expires_at=claim.exchange_expires_at,
        )
        for claim, variant in db.execute(
            select(ReturnClaim, Variant)
            .join(Variant, Variant.id == ReturnClaim.exchange_variant_id)
            .where(ReturnClaim.order_id == order_id)
        )
    }


def reserve_exchange(
    db: Session,
    order: Order,
    claim: ReturnClaim,
    unit: OrderUnit,
    operation: str,
    now: datetime,
) -> None:
    assert claim.exchange_variant_id is not None
    lock_variants(db, {claim.exchange_variant_id})
    inventory = lock_inventory(db, {claim.exchange_variant_id})
    # Price, sale state and stock may have changed since the request.
    check_option(
        exchange_choices(db, order, {unit.id})
        .get(unit.id, {})
        .get(claim.exchange_variant_id)
    )
    stock = next(
        (
            row
            for (store, _, _), row in sorted(inventory.items())
            if store == handover_store(unit) and row.on_hand > row.held
        ),
        None,
    )
    # The option may count a lot that arrived after the stock was locked.
    if stock is None:
        raise conflict("exchange_out_of_stock")
    move(db, order, stock, operation, 0, 1)
    claim.exchange_lot = stock.lot
    # Seven whole days to bring the old item, like the time to change one's mind.
    claim.exchange_expires_at = return_cutoff(now)


def held_stock(
    db: Session, claim: ReturnClaim, unit: OrderUnit, line: OrderLine
) -> Inventory:
    assert claim.exchange_variant_id is not None and claim.exchange_lot is not None
    # Both variants at once, in the order checkout takes them.
    variants = {claim.exchange_variant_id, line.variant_id}
    lock_variants(db, variants)
    return lock_inventory(db, variants)[
        handover_store(unit), claim.exchange_variant_id, claim.exchange_lot
    ]


def release_exchange(
    db: Session, order: Order, claim: ReturnClaim, operation: str
) -> None:
    unit = db.get_one(OrderUnit, claim.unit_id)
    stock = held_stock(db, claim, unit, db.get_one(OrderLine, unit.line_id))
    move(db, order, stock, operation, 0, -1)
    claim.exchange_lot = claim.exchange_expires_at = None


def hand_over(
    db: Session, order: Order, claim: ReturnClaim, unit: OrderUnit, operation: str
) -> dict[str, str | int]:
    old = db.get_one(OrderLine, unit.line_id)
    stock = held_stock(db, claim, unit, old)
    store = stock.store_id
    move(db, order, stock, operation, -1, -1)
    restore_stock(db, order, operation, [(unit, old.variant_id, store)], inspected=True)
    line = db.scalar(
        select(OrderLine).where(
            OrderLine.order_id == order.id, OrderLine.variant_id == stock.variant_id
        )
    )
    variant, media_id = db.execute(
        select(Variant, variant_media_id).where(Variant.id == stock.variant_id)
    ).one()
    if line is None:
        line = OrderLine(
            order_id=order.id,
            variant_id=variant.id,
            sku=variant.sku,
            name=old.name,
            size=variant.size,
            finish=variant.finish,
            options=variant.options,
            media_id=media_id,
            photos=old.photos,
            quantity=1,
            unit_minor=unit.gross_minor,
        )
        db.add(line)
        db.flush()
    else:
        line.quantity += 1
    new = OrderUnit(
        line_id=line.id,
        # Units of a line are numbered 1 to its quantity.
        ordinal=line.quantity,
        source_store_id=store,
        lot=stock.lot,
        shipment_id=unit.shipment_id,
        pickup_store_id=unit.pickup_store_id,
        gross_minor=unit.gross_minor,
        discount_minor=unit.discount_minor,
        net_minor=unit.net_minor,
    )
    db.add(new)
    db.flush()
    claim.exchange_lot = None
    # The order snapshot knows only what was bought: `handover.revision` reads this.
    return {
        "from": old.sku,
        "to": line.sku,
        "unit": str(new.id),
        "revision": variant.revision,
    }


def expire_exchanges(engine: Engine) -> None:
    """Free items whose buyer did not bring the old one; the claim stays open."""
    with Session(engine) as db:
        overdue = db.execute(
            select(ReturnClaim.order_id, ReturnClaim.id)
            .where(ReturnClaim.exchange_expires_at <= func.clock_timestamp())
            .order_by(ReturnClaim.exchange_expires_at)
        ).all()
    for order_id, claim_id in overdue:
        try:
            with Session(engine) as db, db.begin():
                expire_exchange(db, order_id, claim_id)
        except Exception as error:  # noqa: BLE001 - keep freeing the other items
            logging.getLogger(__name__).error(
                "Exchange expiry failed: claim=%s error=%s",
                claim_id,
                type(error).__name__,
            )


def expire_exchange(db: Session, order_id: UUID, claim_id: UUID) -> None:
    order = locked_order(db, order_id)
    claim = db.get(ReturnClaim, claim_id, with_for_update=True)
    now = database_time(db)
    # Receipt or withdrawal can win the race for the order.
    if (
        order is None
        or claim is None
        or claim.exchange_expires_at is None
        or claim.exchange_expires_at > now
    ):
        return
    operation = f"return:expire:{claim.id}"
    release_exchange(db, order, claim, operation)
    record(db, order, operation, order.principal, now, details={"by": "system"})
