"""When the next service of a customer's bike is due: an estimate from dates alone.

The time starts at the handover, or at the last workshop visit since. Its length is the
shop's rule of thumb for the kind of bike, shorter for a bike that came in more often.
Nobody looked at the bike for this, so it never says that a bike is safe to ride.
"""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session, aliased

from tori.account_mail import is_demo_activity
from tori.after_sale import first_service
from tori.db import Database
from tori.handover import available, handed, owned_orders
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    HandoverEvent,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Product,
    RepairQuote,
    ReturnClaim,
    Service,
)
from tori.order_access import customer
from tori.rates import database_time, local_time
from tori.warranty import handed_variant

router = APIRouter()
# Rules of thumb of this shop, not a manufacturer's schedule: rough ground, a motor and
# long rides wear a bike sooner. A kind that is not here gets no date.
service_days = {
    "city": 180,
    "folding": 180,
    "kids": 180,
    "road": 120,
    "gravel": 120,
    "e-bike": 120,
    "mtb": 90,
}
# The paid services that look after a whole bike.
upkeep = ("quick-check", "ride-ready")


class Due(BaseModel):
    due_on: date
    last_visit_on: date | None
    visits: int
    usual_days: int
    interval_days: int


class NextService(BaseModel):
    bike_unit_id: UUID
    order_id: UUID
    category: str
    received_on: date
    # None: no rule for this kind of bike.
    due_on: date | None
    last_visit_on: date | None
    visits: int
    usual_days: int | None
    interval_days: int | None
    overdue: bool
    # Visits on the account that name no bike, while there are several it could be.
    unmatched_visits: int
    free_service: bool
    # The last day to book it.
    free_until: date | None
    # Whether the workshop takes bookings for a free assessment now.
    can_assess: bool
    # The free visit that is already planned.
    booked_visit: UUID | None
    demo: bool


def local_day(at: datetime) -> date:
    return at.astimezone(local_time).date()


def service_due(category: str, handed: datetime, visits: list[datetime]) -> Due | None:
    usual = service_days.get(category)
    if usual is None:
        return None
    start = local_day(handed)
    since = sorted({local_day(at) for at in visits if at > handed})
    last = since[-1] if since else None
    interval = usual
    if last is not None and len(since) >= 2:
        # Half the usual time at least: early repairs are often one fault, not wear.
        interval = min(usual, max(usual // 2, (last - start).days // len(since)))
    return Due(
        due_on=date.fromordinal((last or start).toordinal() + interval),
        last_visit_on=last,
        visits=len(since),
        usual_days=usual,
        interval_days=interval,
    )


def bike_visits(db: Session, unit_id: UUID) -> list[datetime]:
    """The finished services that name this bike."""
    done = select(Booking.completed_at).where(
        Booking.state == "completed", Booking.completed_at.is_not(None)
    )
    linked = done.join(BookingUnit).where(
        BookingUnit.unit_id == unit_id, Booking.service_code.in_(upkeep)
    )
    free = done.where(
        Booking.service_code == "first-year-service",
        Booking.policy["visit"]["unit_id"].astext == str(unit_id),
    )
    return [at for query in (linked, free) for at in db.scalars(query) if at]


def account_visits(db: Session, user_id: UUID) -> list[datetime]:
    """The finished repairs and services of a customer that name no bike."""
    work = aliased(Booking)
    repairs = (
        select(work.completed_at)
        .join(RepairQuote, RepairQuote.work_booking_id == work.id)
        .join(Assessment, Assessment.booking_id == RepairQuote.assessment_id)
        .where(
            Assessment.principal == user_id,
            work.state == "completed",
            work.reason == "finished",
        )
    )
    orders = owned_orders(user_id).with_only_columns(Order.id).order_by(None)
    loose = select(Booking.completed_at).where(
        Booking.order_id.in_(orders),
        Booking.service_code.in_(upkeep),
        Booking.state == "completed",
        ~select(BookingUnit.unit_id)
        .where(BookingUnit.booking_id == Booking.id)
        .exists(),
    )
    return [at for query in (repairs, loose) for at in db.scalars(query) if at]


def new_frame(db: Session, unit_id: UUID) -> datetime | None:
    """When the shop last handed over another frame for this bike."""
    return db.scalar(
        select(func.max(HandoverEvent.recorded_at)).where(
            HandoverEvent.unit_id == unit_id,
            HandoverEvent.facts["kind"].astext == "replacement",
        )
    )


def given_back(db: Session, order: Order, unit: OrderUnit) -> datetime | None:
    """When the shop took this bike back for good."""
    if unit.disposition == "active":
        return None
    return db.scalar(
        select(func.max(OrderHistory.recorded_at))
        .join(
            ReturnClaim,
            OrderHistory.operation == "return:receive:" + cast(ReturnClaim.id, String),
        )
        .where(OrderHistory.order_id == order.id, ReturnClaim.unit_id == unit.id)
    )


@router.get("/me/bikes/next-service")
def next_service(
    request: Request, response: Response, db: Database
) -> list[NextService]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = customer(request, db)
        # A guess from the customer's own dates, so it waits for the switch.
        if not user.personal_home:
            return []
        now = database_time(db)
        orders = owned_orders(user.id).with_only_columns(Order.id).order_by(None)
        bikes = []
        for order, unit, line in db.execute(
            select(Order, OrderUnit, OrderLine)
            .join(OrderLine, OrderLine.order_id == Order.id)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .where(Order.id.in_(orders), OrderLine.size.is_not(None))
            .order_by(Order.id, OrderLine.id, OrderUnit.ordinal)
        ):
            got = handed(db, order, unit)
            back = given_back(db, order, unit)
            # Goods that left the order before the handover were never the customer's.
            if got is not None and (back or unit.disposition == "active"):
                bikes.append((order, unit, line, got, back))
        # A visit that names no bike is of the only one the customer had that day.
        of_bike: dict[UUID, list[datetime]] = {unit.id: [] for _, unit, *_ in bikes}
        unclear: dict[UUID, list[datetime]] = {unit_id: [] for unit_id in of_bike}
        for at in account_visits(db, user.id):
            had = [
                unit.id
                for _, unit, _, got, back in bikes
                if got < at and (back is None or at < back)
            ]
            for unit_id in had:
                (of_bike if len(had) == 1 else unclear)[unit_id].append(at)
        can_assess = db.get_one(Service, "repair-assessment").active
        result = []
        for order, unit, line, first_handed, _ in bikes:
            if not available(db, order, unit):
                continue
            start = new_frame(db, unit.id) or first_handed
            product = db.get_one(Product, handed_variant(db, unit, line).product_id)
            category = product.category
            visits = bike_visits(db, unit.id) + of_bike[unit.id]
            free = first_service(db, order, unit, line, now)
            due = service_due(category, start, visits)
            result.append(
                NextService(
                    bike_unit_id=unit.id,
                    order_id=order.id,
                    category=category,
                    received_on=local_day(start),
                    due_on=due.due_on if due else None,
                    last_visit_on=due.last_visit_on if due else None,
                    visits=due.visits if due else 0,
                    usual_days=due.usual_days if due else None,
                    interval_days=due.interval_days if due else None,
                    overdue=due is not None and due.due_on < local_day(now),
                    unmatched_visits=sum(at > start for at in unclear[unit.id]),
                    free_service=free.can_book,
                    free_until=local_day(free.until)
                    if free.can_book and free.until
                    else None,
                    can_assess=can_assess,
                    booked_visit=free.booking_id
                    if free.booking_state in ("booked", "checked_in")
                    else None,
                    demo=is_demo_activity(user.email),
                )
            )
        return result
