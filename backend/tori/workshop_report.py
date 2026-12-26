"""What the workshop did in a period: visits, bench time, services and quotes.

A visit counts on its day, which is the shop's day, and a quote on the shop's day of the
customer's answer. All sums come from the database."""

from datetime import date, datetime, time, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import BigInteger, ColumnElement, Integer, case, cast, func, select
from sqlalchemy.orm import Session, aliased

from tori.db import Database
from tori.fulfilment import require_store, staff_user
from tori.models import (
    Booking,
    RepairLine,
    RepairQuote,
    Service,
    Store,
    User,
    WorkshopDay,
)
from tori.rates import Day, database_time, local_time
from tori.workshop import capacity_states

router = APIRouter(prefix="/admin/workshop")
StoreId = Annotated[int | None, Query(gt=0, le=2_147_483_647)]
cancelled_states = ("cancelled_by_customer", "cancelled_by_shop")
# The bench time was kept for these. A held visit still waits for its payment.
kept_states = tuple(state for state in capacity_states if state != "held")
usual_days = 30


class StateCount(BaseModel):
    state: str
    visits: int


class ServiceCount(BaseModel):
    code: str
    name_vi: str
    name_en: str
    visits: int
    minutes: int


class QuoteSum(BaseModel):
    quotes: int
    total_vnd: int


class WorkshopReport(BaseModel):
    first_day: date
    last_day: date
    visits: int
    cancelled: int
    missed: int
    minutes_booked: int
    minutes_open: int
    states: list[StateCount]
    # Without the cancelled visits, the most frequent first.
    services: list[ServiceCount]
    accepted: QuoteSum
    refused: QuoteSum


def report_store(db: Session, actor: User, store_id: int | None) -> int | None:
    """The store to report on; None, for an administrator only, is every store."""
    if store_id is None:
        return actor.store_id
    require_store(actor, store_id)
    if db.get(Store, store_id) is None:
        raise HTTPException(404, detail={"code": "unknown_store"})
    return store_id


def workshop_report(
    db: Session, store_id: int | None, start: date | None, end: date | None
) -> WorkshopReport:
    last = end or database_time(db).astimezone(local_time).date()
    first = start or last - timedelta(days=usual_days - 1)
    if first > last:
        raise HTTPException(422, detail={"code": "invalid_date_range"})

    def of_store(column: Any) -> list[ColumnElement[bool]]:
        return [column == store_id] if store_id is not None else []

    visits = [
        Booking.day.between(first, last),
        Booking.state.in_((*kept_states, *cancelled_states)),
        *of_store(Booking.store_id),
    ]
    kept = Booking.state.in_(kept_states)
    length = cast(
        func.extract("epoch", Booking.ends_at - Booking.starts_at) / 60, BigInteger
    )
    number = func.count()
    total = db.execute(
        select(
            number.label("visits"),
            number.filter(Booking.state.in_(cancelled_states)).label("cancelled"),
            number.filter(Booking.state == "no_show").label("missed"),
            cast(func.coalesce(func.sum(length).filter(kept), 0), BigInteger).label(
                "minutes"
            ),
        ).where(*visits)
    ).one()
    states = db.execute(
        select(Booking.state, number)
        .where(*visits)
        .group_by(Booking.state)
        .order_by(number.desc(), Booking.state)
    )
    # The work after an accepted quote carries the code of its assessment (service_names).
    repair = Booking.name == "Repair"
    code = case((repair, "repair"), else_=Booking.service_code).label("code")
    services = db.execute(
        select(
            code,
            func.min(case((repair, "Sửa xe"), else_=Service.name_vi)),
            func.min(case((repair, "Repair"), else_=Service.name_en)),
            number,
            cast(func.sum(length), BigInteger),
        )
        .join(Service, Service.code == Booking.service_code)
        .where(*visits, kept)
        .group_by(code)
        .order_by(number.desc(), code)
    )
    hours = func.jsonb_array_elements(WorkshopDay.intervals).table_valued("value")
    minutes_open = db.scalar(
        select(
            func.coalesce(
                func.sum(
                    cast(hours.c.value.op("->>")(1), Integer)
                    - cast(hours.c.value.op("->>")(0), Integer)
                ),
                0,
            )
        )
        .select_from(WorkshopDay)
        .join(hours, WorkshopDay.day.between(first, last))
        .where(*of_store(WorkshopDay.store_id))
    )
    newer = aliased(RepairQuote)
    replaced = (
        select(newer.version)
        .where(
            newer.assessment_id == RepairQuote.assessment_id,
            newer.version > RepairQuote.version,
            newer.decision == "accepted",
        )
        .exists()
    )
    amount = (
        select(
            func.coalesce(
                func.sum(cast(RepairLine.scope["amount_vnd"].astext, BigInteger)), 0
            )
        )
        .where(
            RepairLine.assessment_id == RepairQuote.assessment_id,
            RepairLine.version == RepairQuote.version,
        )
        .scalar_subquery()
    )
    answered = (
        select(RepairQuote.decision, amount.label("amount"))
        .join(Booking, Booking.id == RepairQuote.assessment_id)
        .where(
            RepairQuote.decided_at >= datetime.combine(first, time.min, local_time),
            RepairQuote.decided_at
            < datetime.combine(last + timedelta(days=1), time.min, local_time),
            # A newer agreement contains the older one.
            (RepairQuote.decision == "refused") | ~replaced,
            *of_store(Booking.store_id),
        )
        .subquery()
    )
    quotes = {
        decision: QuoteSum(quotes=count, total_vnd=amount)
        for decision, count, amount in db.execute(
            select(
                answered.c.decision,
                number,
                cast(func.sum(answered.c.amount), BigInteger),
            ).group_by(answered.c.decision)
        )
    }
    none = QuoteSum(quotes=0, total_vnd=0)
    return WorkshopReport(
        first_day=first,
        last_day=last,
        visits=total.visits,
        cancelled=total.cancelled,
        missed=total.missed,
        minutes_booked=total.minutes,
        minutes_open=minutes_open or 0,
        states=[StateCount(state=state, visits=count) for state, count in states],
        services=[
            ServiceCount(
                code=code, name_vi=name_vi, name_en=name_en, visits=count, minutes=used
            )
            for code, name_vi, name_en, count, used in services
        ],
        accepted=quotes.get("accepted", none),
        refused=quotes.get("refused", none),
    )


@router.get("/report")
def report(
    request: Request,
    response: Response,
    db: Database,
    store_id: StoreId = None,
    start: Day | None = None,
    end: Day | None = None,
) -> WorkshopReport:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        return workshop_report(db, report_store(db, actor, store_id), start, end)


report_columns = (
    "store",
    "first_day",
    "last_day",
    "section",
    "item",
    "name_vi",
    "name_en",
    "count",
    "minutes",
    "amount_vnd",
)


def report_rows(store: str, found: WorkshopReport) -> list[tuple[object, ...]]:
    """The same sums, one in each row of the file."""
    rows: list[tuple[object, ...]] = [
        ("visits", "all", "", "", found.visits, "", ""),
        ("visits", "cancelled", "", "", found.cancelled, "", ""),
        ("visits", "missed", "", "", found.missed, "", ""),
        ("minutes", "booked", "", "", "", found.minutes_booked, ""),
        ("minutes", "open", "", "", "", found.minutes_open, ""),
        *(("state", row.state, "", "", row.visits, "", "") for row in found.states),
        *(
            ("service", row.code, row.name_vi, row.name_en, row.visits, row.minutes, "")
            for row in found.services
        ),
        *(
            ("quotes", answer, "", "", row.quotes, "", row.total_vnd)
            for answer, row in (
                ("accepted", found.accepted),
                ("refused", found.refused),
            )
        ),
    ]
    return [(store, found.first_day, found.last_day, *row) for row in rows]
