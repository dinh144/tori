"""When a delivery will probably arrive: an estimate from past deliveries, not a promise."""

from datetime import date, datetime, timedelta
from math import ceil, floor
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.account_mail import demo_activity_domain
from tori.models import DeliveryCoverage, Order, Shipment, User
from tori.rates import local_time

# Fewer deliveries than this from a store to an area say too little.
enough = 10
recent = timedelta(days=180)
thin_margin = 5


class DeliveryEstimate(BaseModel):
    earliest: date
    latest: date
    # thin: too few deliveries to learn from, so the range is wide.
    basis: Literal["history", "thin"]
    # Some of the deliveries behind it are demonstration data.
    demo: bool
    overdue: bool


class StoreEstimate(DeliveryEstimate):
    store_id: int


def working_days_between(start: date, end: date, service_days: list[int]) -> int:
    """The days of delivery from start up to end, negative when end is earlier."""
    if end < start:
        return -working_days_between(end, start, service_days)
    return sum(
        (start + timedelta(days=ahead)).weekday() in service_days
        for ahead in range((end - start).days)
    )


def move(day: date, count: int, service_days: list[int]) -> date:
    step = timedelta(days=1 if count > 0 else -1)
    while count:
        day += step
        if day.weekday() in service_days:
            count -= 1 if count > 0 else -1
    return day


def working_day(day: date, service_days: list[int]) -> date:
    """This day, or the next one with deliveries."""
    while day.weekday() not in service_days:
        day += timedelta(days=1)
    return day


def span(late: list[int]) -> tuple[int, int, Literal["history", "thin"]]:
    """The first and last working day after the planned one, and how sure that is."""
    if len(late) < enough:
        return min([0, *late]), max([thin_margin, *late]), "thin"
    ranked = sorted(late)
    low = ranked[floor((len(ranked) - 1) * 0.1)]
    high = ranked[ceil((len(ranked) - 1) * 0.9)]
    return low, max(high, low + 1), "history"


def estimate(
    db: Session,
    route: DeliveryCoverage,
    planned: date,
    placed: date,
    now: datetime,
    *,
    ready: date | None = None,
) -> DeliveryEstimate:
    """The range for an order placed on a day and planned to arrive on another."""
    past = db.execute(
        select(Shipment.promised_on, Shipment.delivered_at, User.email)
        .join(Order, Order.id == Shipment.order_id)
        .outerjoin(User, User.id == Order.principal)
        .where(
            Shipment.store_id == route.store_id,
            Shipment.status == "delivered",
            Shipment.delivered_at.between(now - recent, now),
            Order.snapshot["request"]["delivery_locality"].astext == route.locality,
        )
        .order_by(Shipment.delivered_at.desc())
        .limit(200)
    ).all()
    days = route.service_days
    low, high, basis = span(
        [
            working_days_between(
                promised, delivered.astimezone(local_time).date(), days
            )
            for promised, delivered, _ in past
            if delivered is not None
        ]
    )
    earliest = working_day(max(placed, ready or placed, move(planned, low, days)), days)
    latest = max(move(planned, high, days), move(earliest, 1, days))
    today = now.astimezone(local_time).date()
    overdue = latest < today
    return DeliveryEstimate(
        earliest=earliest if overdue else working_day(max(earliest, today), days),
        latest=latest,
        basis=basis,
        demo=any(
            (email or "").lower().endswith(f"@{demo_activity_domain}")
            for *_, email in past
        ),
        overdue=overdue,
    )


def shipment_estimate(
    db: Session, order: Order, shipment: Shipment, now: datetime
) -> DeliveryEstimate | None:
    if shipment.status not in ("preparing", "shipped"):
        return None
    locality = order.snapshot.get("request", {}).get("delivery_locality")
    route = db.get(DeliveryCoverage, (locality, shipment.store_id))
    if route is None:
        return None
    placed = datetime.fromisoformat(
        order.snapshot.get("reserved_at")
        or order.snapshot["quote"]["server_time"]  # an order from before reserved_at
    )
    return estimate(
        db, route, shipment.promised_on, placed.astimezone(local_time).date(), now
    )
