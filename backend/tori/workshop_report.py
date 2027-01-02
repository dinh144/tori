"""Aggregate workshop activity by the shop's local days."""

from collections import Counter
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import DateTime, case, cast, func, or_, select, union, union_all
from sqlalchemy.orm import Session, aliased

from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    Booking,
    BookingUnit,
    FitNotice,
    OrderLine,
    OrderUnit,
    RepairQuote,
    RepairStockMovement,
    Service,
    Store,
    Variant,
)
from tori.rates import database_time, local_time
from tori.revenue import Period, midnight, steps

router = APIRouter(prefix="/admin/workshop")


class Counts(BaseModel):
    started: int = 0
    finished: int = 0
    no_shows: int = 0


class Point(Counts):
    first_day: date
    last_day: date


class ServiceUse(BaseModel):
    name_vi: str
    name_en: str
    quantity: int


class PartUse(BaseModel):
    sku: str
    quantity: int


class WorkshopReport(Counts):
    first_day: date
    last_day: date
    average_ready_minutes: float | None
    points: list[Point]
    services: list[ServiceUse]
    parts: list[PartUse]


def workshop_report(
    db: Session, today: date, period: Period, store_id: int | None
) -> WorkshopReport:
    step, count = steps[period]
    first = today - timedelta(days=step * count - 1)
    start, end = midnight(first), midnight(today + timedelta(days=1))
    work = aliased(Booking)
    local_visits = select(Booking.id).where(
        or_(
            (Booking.checked_in_at >= start) & (Booking.checked_in_at < end),
            (Booking.completed_at >= start) & (Booking.completed_at < end),
            (Booking.state == "no_show") & Booking.day.between(first, today),
        )
    )
    ready_repairs = (
        select(RepairQuote.assessment_id)
        .join(work, work.id == RepairQuote.work_booking_id)
        .join(Booking, Booking.id == RepairQuote.assessment_id)
        .where(
            work.state == "completed",
            work.reason == "finished",
            work.completed_at >= start,
            work.completed_at < end,
        )
    )
    if store_id is not None:
        local_visits = local_visits.where(Booking.store_id == store_id)
        ready_repairs = ready_repairs.where(Booking.store_id == store_id)
    recent = union(local_visits, ready_repairs).cte("recent_workshop_visits")
    repairs = (
        select(
            RepairQuote.assessment_id,
            func.max(work.completed_at)
            .filter(work.state == "completed", work.reason == "finished")
            .label("ready"),
        )
        .join(work, work.id == RepairQuote.work_booking_id)
        .where(RepairQuote.assessment_id.in_(select(recent.c.id)))
        .group_by(RepairQuote.assessment_id)
        .subquery()
    )
    # A repair spans the intake and all work slots. A paused slot and a released
    # payment copy do not put the bike back into the ready count.
    ready = case(
        (repairs.c.assessment_id.is_not(None), repairs.c.ready),
        (Booking.state == "completed", Booking.completed_at),
    )
    visits = (
        select(
            Booking.checked_in_at.label("started"),
            ready.label("ready"),
            case((Booking.state == "no_show", Booking.day)).label("missed"),
            Booking.service_code,
        )
        .outerjoin(repairs, repairs.c.assessment_id == Booking.id)
        .where(
            Booking.id.in_(select(recent.c.id)),
            ~select(RepairQuote.work_booking_id)
            .where(RepairQuote.work_booking_id == Booking.id)
            .exists(),
            or_(
                (Booking.checked_in_at >= start) & (Booking.checked_in_at < end),
                (ready >= start) & (ready < end),
                (Booking.state == "no_show") & Booking.day.between(first, today),
            ),
        )
    )
    repair_parts = select(
        RepairStockMovement.variant_id,
        (-RepairStockMovement.physical_delta).label("quantity"),
    ).where(
        RepairStockMovement.physical_delta < 0,
        RepairStockMovement.recorded_at >= start,
        RepairStockMovement.recorded_at < end,
    )
    fitted_at = func.coalesce(
        Booking.completed_at,
        cast(
            FitNotice.staff_attestation["recorded_at"].astext, DateTime(timezone=True)
        ),
    )
    fitted_items = (
        select(OrderLine.variant_id, func.count().label("quantity"))
        .select_from(BookingUnit)
        .join(OrderUnit, OrderUnit.id == BookingUnit.unit_id)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .join(Booking, Booking.id == BookingUnit.booking_id)
        .outerjoin(
            FitNotice,
            (FitNotice.booking_id == Booking.id)
            & (FitNotice.staff_attestation["kind"].astext == "fitting_halted"),
        )
        .where(
            BookingUnit.fitted.is_(True),
            fitted_at >= start,
            fitted_at < end,
        )
        .group_by(OrderLine.variant_id)
    )
    if store_id is not None:
        repair_parts = repair_parts.where(RepairStockMovement.store_id == store_id)
        fitted_items = fitted_items.where(Booking.store_id == store_id)

    points = [
        Point(
            first_day=first + timedelta(days=step * index),
            last_day=first + timedelta(days=step * (index + 1) - 1),
        )
        for index in range(count)
    ]

    def point(day: date) -> Point:
        return points[(day - first).days // step]

    services: Counter[str] = Counter()
    elapsed_minutes = 0.0
    timed = 0
    for started, finished, missed, code in db.execute(visits):
        if started is not None and start <= started < end:
            point(started.astimezone(local_time).date()).started += 1
        if finished is not None and start <= finished < end:
            point(finished.astimezone(local_time).date()).finished += 1
            services[code] += 1
            if started is not None and started <= finished:
                elapsed_minutes += (finished - started).total_seconds() / 60
                timed += 1
        if missed is not None and first <= missed <= today:
            point(missed).no_shows += 1

    names = {
        row.code: row
        for row in db.scalars(select(Service).where(Service.code.in_(services)))
    }
    used = union_all(repair_parts, fitted_items).subquery()
    quantity = func.sum(used.c.quantity)
    parts = db.execute(
        select(Variant.sku, quantity)
        .join(used, used.c.variant_id == Variant.id)
        .group_by(Variant.sku)
        .order_by(quantity.desc(), Variant.sku)
    )
    return WorkshopReport(
        first_day=first,
        last_day=today,
        started=sum(row.started for row in points),
        finished=sum(row.finished for row in points),
        no_shows=sum(row.no_shows for row in points),
        average_ready_minutes=elapsed_minutes / timed if timed else None,
        points=points,
        services=[
            ServiceUse(
                name_vi=names[code].name_vi,
                name_en=names[code].name_en,
                quantity=services[code],
            )
            for code in sorted(services, key=lambda code: (-services[code], code))
        ],
        parts=[PartUse(sku=sku, quantity=amount) for sku, amount in parts],
    )


@router.get("/report")
def report(
    request: Request,
    response: Response,
    db: Database,
    period: Period = "30d",
    store_id: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None,
) -> WorkshopReport:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True, lock=False)
        if store_id is not None and db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        today = database_time(db).astimezone(local_time).date()
        return workshop_report(db, today, period, store_id)
