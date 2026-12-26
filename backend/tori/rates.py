import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from http.client import HTTPException
from typing import Annotated, Protocol
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, AwareDatetime
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from tori.models import ExchangeRate

local_time = ZoneInfo("Asia/Ho_Chi_Minh")


def calendar_date[D: date](value: D) -> D:
    # A time zone or a day more must not leave Python's years 1 to 9999.
    if not 1 < value.year < 9999:
        raise ValueError("Date out of range")
    return value


Day = Annotated[date, AfterValidator(calendar_date)]
Moment = Annotated[AwareDatetime, AfterValidator(calendar_date)]
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RateObservation:
    source: str
    effective_on: date
    vnd_per_usd: Decimal


class RateProvider(Protocol):
    def fetch(self) -> RateObservation: ...


def database_time(db: Session) -> datetime:
    now = db.scalar(select(func.clock_timestamp()))
    assert isinstance(now, datetime)
    return now


def day_end(now: datetime) -> datetime:
    """The window of a daily limit: named by its end, because `rate_limit` deletes
    windows that started half an hour ago."""
    tomorrow = now.astimezone(local_time).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time.min, local_time)


def return_cutoff(received: datetime) -> datetime:
    """When a buyer can no longer return goods because they changed their mind."""
    local_day = received.astimezone(local_time).date()
    return datetime.combine(
        local_day + timedelta(days=8), time.min, local_time
    ).astimezone(UTC)


def latest_rate(db: Session, today: date) -> ExchangeRate | None:
    return db.scalar(
        select(ExchangeRate)
        .where(ExchangeRate.effective_on <= today)
        .order_by(
            ExchangeRate.effective_on.desc(),
            ExchangeRate.fetched_at.desc(),
            ExchangeRate.id.desc(),
        )
        .limit(1)
    )


def charge_rate(db: Session, today: date) -> ExchangeRate | None:
    """The latest rate, or none after 3 missed days of refresh_daily: nobody pays by it."""
    rate = latest_rate(db, today)
    if rate is None or rate.effective_on < today - timedelta(days=3):
        return None
    return rate


def refresh_rate(engine: Engine, adapter: RateProvider) -> bool:
    """Daily worker entry point. A failed refresh keeps the previous rate."""
    try:
        observation = adapter.fetch()
    except (OSError, ValueError, HTTPException):
        return False
    rate = observation.vnd_per_usd
    if not observation.source.strip() or not rate.is_finite() or rate <= 0:
        return False
    with Session(engine) as db, db.begin():
        if observation.effective_on > database_time(db).astimezone(local_time).date():
            return False
        db.execute(
            insert(ExchangeRate)
            .values(
                source=observation.source,
                effective_on=observation.effective_on,
                vnd_per_usd=rate,
            )
            .on_conflict_do_nothing(index_elements=["source", "effective_on"])
        )
    return True


def charge_minor(vnd: int, rate: ExchangeRate | None) -> int:
    if rate is None:
        return vnd
    cents = Decimal(vnd) * 100 / rate.vnd_per_usd
    rounded = int(cents.to_integral_value(rounding=ROUND_HALF_UP))
    return max(1, rounded) if vnd > 0 else rounded


async def refresh_daily(engine: Engine, adapter: RateProvider) -> None:
    """Refresh at startup and at 01:00 UTC after the feed's daily update."""
    while True:
        try:
            refreshed = await asyncio.to_thread(refresh_rate, engine, adapter)
            if not refreshed:
                logger.warning("Could not refresh USD exchange rate")
        except SQLAlchemyError:
            refreshed = False
            logger.warning("Could not store USD exchange rate")
        now = datetime.now(UTC)
        next_run = now.replace(hour=1, minute=0, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)
        delay = (next_run - now).total_seconds()
        await asyncio.sleep(delay if refreshed else min(delay, 300))
