"""Trade-in credit at checkout: held by one order, given back if that order fails."""

from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import DateTime, cast, or_, select
from sqlalchemy.orm import Session

from tori.models import (
    Appointment,
    Checkout,
    Order,
    OrderLine,
    OrderUnit,
    ReturnClaim,
    ReturnPhoto,
    TradeIn,
)
from tori.rates import database_time

quote_validity = timedelta(days=30)


def quote_ends(row: TradeIn) -> datetime | None:
    if row.status != "quoted":
        return None
    # The release before this rule writes quotes without a date.
    return row.expires_at or row.updated_at + quote_validity


def trade_in_photos(db: Session, trade_in_id: UUID) -> list[UUID]:
    return list(
        db.scalars(
            select(ReturnPhoto.id)
            .where(ReturnPhoto.trade_in_id == trade_in_id)
            .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
        )
    )


def usable_trade_in(
    db: Session,
    user_id: UUID | None,
    trade_in_id: UUID,
    revision: int,
    *,
    pickup: bool = True,
    lock: bool = False,
) -> TradeIn:
    # Only a store can check the old bike before the new one leaves.
    if not pickup:
        raise HTTPException(
            409, detail={"code": "trade_in_pickup_only", "revision": revision}
        )
    row = db.get(TradeIn, trade_in_id, with_for_update=lock)
    if (
        row is None
        or user_id is None
        or row.user_id != user_id
        or row.status != "quoted"
        or row.order_id is not None
    ):
        raise HTTPException(
            409, detail={"code": "trade_in_unavailable", "revision": revision}
        )
    ends = quote_ends(row)
    if ends is None or database_time(db) >= ends:
        raise HTTPException(
            409, detail={"code": "trade_in_expired", "revision": revision}
        )
    return row


def old_bike_order(db: Session, row: TradeIn) -> UUID | None:
    """The first collected order with this credit: the store took the old bike with it."""
    return db.scalar(
        select(Order.id)
        .join(Checkout, Checkout.id == Order.checkout_id)
        .join(Appointment, Appointment.order_id == Order.id)
        .where(
            Checkout.user_id == row.user_id,
            Order.snapshot["quote"]["trade_in_id"].astext == str(row.id),
            Appointment.state == "collected",
        )
        .order_by(cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True)))
        .limit(1)
    )


def awaits_old_bike(db: Session, order: Order) -> bool:
    """A credit pays for part of the order and no store has the old bike yet."""
    row = db.scalar(select(TradeIn).where(TradeIn.order_id == order.id))
    return row is not None and old_bike_order(db, row) is None


def require_old_bike(db: Session, order: Order, confirmed: bool) -> None:
    """The new bike leaves only after staff checked the old one that pays for it."""
    if not confirmed and awaits_old_bike(db, order):
        raise HTTPException(409, detail={"code": "trade_in_check_required"})


def sync_trade_in(db: Session, order: Order, *, unpaid: bool = False) -> None:
    """Give the credit back once the buyer keeps no bike it paid for.

    A price waiting for approval ends with the order, but not with an unpaid checkout.
    Repeating it changes nothing. The caller holds the order lock.
    """
    row = db.scalar(
        select(TradeIn).where(TradeIn.order_id == order.id).with_for_update()
    )
    if row is None or order.state in ("pending", "checking"):
        return
    if order.state == "kept":
        db.flush()
        claims = select(ReturnClaim.id).where(ReturnClaim.unit_id == OrderUnit.id)
        kept = (
            select(OrderUnit.id)
            .join(OrderLine)
            .where(
                OrderLine.order_id == order.id,
                # Credit and other discounts never combine: a discount is credit.
                OrderUnit.discount_minor > 0,
                # After an exchange the new item carries the credit.
                ~claims.where(
                    ReturnClaim.status.in_(("completed", "exchanged"))
                ).exists(),
                # A refused return is quarantined, but the buyer still paid for it.
                or_(
                    OrderUnit.disposition == "active",
                    claims.where(ReturnClaim.status == "rejected").exists(),
                ),
            )
        )
        if db.scalar(select(kept.exists())):
            return
    # Read before the changes: a query between them would split them into two updates,
    # and the second one locks the customer, who may wait for this order.
    received = old_bike_order(db, row) is not None
    now = database_time(db)
    # A quote without a date counts from updated_at: the change must not extend it.
    row.expires_at = quote_ends(row)
    if received:
        # The store took the old bike, so the customer cannot ask for a new quote.
        row.expires_at = now + quote_validity
    row.order_id = None
    if not unpaid:
        row.proposed_vnd = row.proposed_note = row.proposed_by = None
    row.updated_at = now
    row.revision += 1
