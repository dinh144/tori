"""When the next service of a customer's bike is due: an estimate from dates alone.

The time starts at the handover, or at the last workshop visit since. Its length is the
shop's rule of thumb for the kind of bike, shorter for a bike that came in more often.
Nobody looked at the bike for this, so it never says that a bike is safe to ride.
"""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from tori.account_mail import is_demo_activity
from tori.after_sale import first_service
from tori.db import Database
from tori.handover import available, owned_orders, received, swap
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    RepairQuote,
    Variant,
)
from tori.order_access import customer
from tori.rates import database_time, local_time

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


@router.get("/me/bikes/next-service")
def next_service(
    request: Request, response: Response, db: Database
) -> list[NextService]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = customer(request, db)
        now = database_time(db)
        bikes = []
        for order in db.scalars(owned_orders(user.id)):
            for unit, line, category in db.execute(
                select(OrderUnit, OrderLine, Product.category)
                .join(OrderLine, OrderLine.id == OrderUnit.line_id)
                .join(Variant, Variant.id == OrderLine.variant_id)
                .join(Product, Product.id == Variant.product_id)
                .where(OrderLine.order_id == order.id, OrderLine.size.is_not(None))
                .order_by(OrderLine.id, OrderUnit.ordinal)
            ):
                exchange = swap(db, order, unit)
                handed = exchange.recorded_at if exchange else received(db, order, unit)
                if handed is not None:
                    bikes.append((order, unit, line, category, handed))
        account = account_visits(db, user.id)
        result = []
        for order, unit, line, category, handed in bikes:
            if not available(db, order, unit):
                continue
            visits = bike_visits(db, unit.id)
            # A bike that went back counts too: the repair may have been on that one.
            if len(bikes) == 1:
                visits += account
            due = service_due(category, handed, visits)
            result.append(
                NextService(
                    bike_unit_id=unit.id,
                    order_id=order.id,
                    category=category,
                    received_on=local_day(handed),
                    due_on=due.due_on if due else None,
                    last_visit_on=due.last_visit_on if due else None,
                    visits=due.visits if due else 0,
                    usual_days=due.usual_days if due else None,
                    interval_days=due.interval_days if due else None,
                    overdue=due is not None and due.due_on < local_day(now),
                    unmatched_visits=len([at for at in account if at > handed])
                    if len(bikes) > 1
                    else 0,
                    free_service=first_service(db, order, unit, line, now).can_book,
                    demo=is_demo_activity(user.email),
                )
            )
        return result
