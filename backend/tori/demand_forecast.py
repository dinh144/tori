"""Expected sales per product group for the next four weeks, from past orders only.

The method is an average: the weekly mean of the last eight whole weeks, times four. The
same rule is run on every past period that has eight weeks before it and four after it,
so its error stands next to that of "the same as last month".
"""

from collections import Counter
from datetime import date, datetime, timedelta
from math import ceil, floor, sqrt
from statistics import mean, variance
from typing import cast as typing_cast

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import DateTime, String, cast, exists, func, or_, select

from tori.account_mail import is_demo_activity
from tori.catalogue import Kind
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Product,
    ReturnClaim,
    Variant,
)
from tori.rates import database_time, local_time

router = APIRouter()
ahead = 4
recent = 8
# Fewer than one sale a week is no basis for a number.
fewest_units = 8
longest = 52
# About 80 percent of a normal spread; `inside` in the check shows how it really did.
spread = 1.28


class Estimate(BaseModel):
    expected: int
    low: int
    high: int
    last_month: int


class Period(Estimate):
    sold: int
    inside: bool


class PastCheck(BaseModel):
    """How the rule did on weeks it had not seen; errors are units, on average."""

    periods: int
    sold: float
    forecast_error: float
    last_month_error: float
    inside: int


class GroupForecast(BaseModel):
    kind: Kind
    # The weeks from its first sale on.
    weeks: int
    recent_units: int
    last_month: int
    # None: too few weeks or too few sales to say.
    estimate: Estimate | None
    check: PastCheck


class DemandForecast(BaseModel):
    first_day: date
    last_day: date
    # The whole weeks of orders this rests on.
    weeks: int
    # Any of these orders are simulated.
    demo: bool
    groups: list[GroupForecast]
    check: PastCheck


def predict(weeks: list[int]) -> Estimate | None:
    """The next four weeks after these weekly sales, oldest first."""
    basis = weeks[-recent:]
    if len(basis) < recent or sum(basis) < fewest_units:
        return None
    weekly = mean(basis)
    # Counts scatter at least as much as their mean, however even the last weeks were.
    scatter = max(variance(basis), weekly)
    # Four coming weeks vary, and so does the mean of the eight they are taken from.
    margin = spread * sqrt(scatter * (ahead + ahead**2 / recent))
    expected = weekly * ahead
    return Estimate(
        expected=round(expected),
        low=max(0, floor(expected - margin)),
        high=ceil(expected + margin),
        last_month=sum(weeks[-ahead:]),
    )


def check_past(weeks: list[int]) -> list[Period]:
    """Forecasts made from the weeks before each past period, and what was sold in it."""
    periods = []
    for end in range(recent, len(weeks) - ahead + 1):
        estimate = predict(weeks[:end])
        if estimate is None:
            continue
        sold = sum(weeks[end : end + ahead])
        periods.append(
            Period(
                **estimate.model_dump(),
                sold=sold,
                inside=estimate.low <= sold <= estimate.high,
            )
        )
    return periods


def summary(periods: list[Period]) -> PastCheck:
    def average(values: list[int]) -> float:
        return round(mean(values), 1) if values else 0

    return PastCheck(
        periods=len(periods),
        sold=average([row.sold for row in periods]),
        forecast_error=average([abs(row.expected - row.sold) for row in periods]),
        last_month_error=average([abs(row.last_month - row.sold) for row in periods]),
        inside=sum(row.inside for row in periods),
    )


@router.get("/admin/demand-forecast")
def demand_forecast(
    request: Request, response: Response, db: Database
) -> DemandForecast:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        today = database_time(db).astimezone(local_time).date()
        placed_at = cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
        midnight = datetime.combine(today, datetime.min.time(), local_time)
        swapped_in = exists().where(
            OrderHistory.order_id == Order.id,
            OrderHistory.operation.startswith("return:exchange:"),
            OrderHistory.details["unit"].astext == cast(OrderUnit.id, String),
        )
        rows = db.execute(
            select(
                placed_at,
                func.coalesce(Order.snapshot["contact"]["email"].astext, ""),
                Product.kind,
                func.count(OrderUnit.id),
            )
            .join(OrderLine, OrderLine.order_id == Order.id)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(
                Order.state == "kept",
                Product.provenance["showcase_sample"].astext.is_distinct_from("true"),
                placed_at < midnight,
                placed_at >= midnight - timedelta(weeks=longest),
                # Cancelled goods have left the order without a claim; goods that came
                # back were sold, and an exchange is not a second sale.
                or_(
                    OrderUnit.disposition == "active",
                    exists().where(ReturnClaim.unit_id == OrderUnit.id),
                ),
                ~swapped_in,
            )
            .group_by(Order.id, Product.kind)
        ).all()
    sales = [
        ((today - at.astimezone(local_time).date()).days, email, kind, units)
        for at, email, kind, units in rows
    ]
    # Whole weeks back from yesterday; an older part of a week is left out.
    count = max((days for days, *_ in sales), default=0) // 7
    sold: dict[str, Counter[int]] = {}
    for days, _, kind, units in sales:
        sold.setdefault(kind, Counter())[count - 1 - (days - 1) // 7] += units
    groups = []
    periods = []
    for kind, by_week in sorted(sold.items()):
        # Before its first sale a group was not on offer, which is not a weak week.
        first = min((week for week in by_week if week >= 0), default=count)
        weeks = [by_week[week] for week in range(first, count)]
        past = check_past(weeks)
        periods += past
        groups.append(
            GroupForecast(
                kind=typing_cast(Kind, kind),
                weeks=len(weeks),
                recent_units=sum(weeks[-recent:]),
                last_month=sum(weeks[-ahead:]),
                estimate=predict(weeks),
                check=summary(past),
            )
        )
    return DemandForecast(
        first_day=today,
        last_day=today + timedelta(weeks=ahead, days=-1),
        weeks=count,
        demo=any(is_demo_activity(email) for _, email, *_ in sales),
        groups=groups,
        check=summary(periods),
    )
