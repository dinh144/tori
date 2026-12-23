import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import delete, exists, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tori.admin_audit import audit_change
from tori.assistant import Input
from tori.auth import current_user, require_origin
from tori.db import Database, database_engine
from tori.models import (
    Assessment,
    AssistantDailySpend,
    AssistantDailyTurn,
    AssistantSetting,
    AssistantTurn,
    Cart,
    CartLine,
    CartService,
    Checkout,
    GuestSession,
    Order,
    Quote,
)
from tori.rates import database_time, local_time

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/assistant")
DAILY_TURNS = 30
KEEP_TURNS = timedelta(days=90)


@dataclass(frozen=True)
class Reservation:
    day: date
    maximum: int


def month_spend(db: Session, day: date) -> int:
    """Everything reserved or charged from the first of this shop month to today."""
    return int(
        db.scalar(
            select(func.coalesce(func.sum(AssistantDailySpend.nanodollars), 0)).where(
                AssistantDailySpend.day.between(day.replace(day=1), day)
            )
        )
        or 0
    )


def prune(db: Session, day: date) -> None:
    """Once a day: drop the counts of past days, old turns and ended guest sessions."""
    now = func.clock_timestamp()
    db.execute(delete(AssistantDailyTurn).where(AssistantDailyTurn.day < day))
    db.execute(delete(AssistantTurn).where(AssistantTurn.at < now - KEEP_TURNS))
    # A batch a day: old empty carts must not use up the two seconds a visitor waits.
    ended = select(GuestSession.id).where(GuestSession.expires_at <= now)
    empty = list(
        db.scalars(
            select(Checkout.id)
            .where(
                Checkout.guest_id.in_(ended),
                *(
                    ~exists().where(table.checkout_id == Checkout.id)
                    for table in (CartLine, CartService, Quote, Order)
                ),
            )
            .limit(5000)
            .with_for_update(skip_locked=True)
        )
    )
    db.execute(delete(Cart).where(Cart.checkout_id.in_(empty)))
    db.execute(delete(Checkout).where(Checkout.id.in_(empty)))
    # A guest's cart, order link and booking still need their session after it ends.
    db.execute(
        delete(GuestSession).where(
            GuestSession.expires_at <= now,
            ~exists().where(Checkout.guest_id == GuestSession.id),
            ~exists().where(Order.principal == GuestSession.id),
            ~exists().where(Assessment.principal == GuestSession.id),
        )
    )


def reserve(principal: UUID, maximum: int) -> Reservation | str:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        # One admission at a time, before the clock is read: two admissions on both
        # sides of midnight lock different days and would not see each other's money.
        settings = db.get(AssistantSetting, 1, with_for_update=True)
        if settings is None or not settings.enabled:
            return "disabled"
        day = database_time(db).astimezone(local_time).date()
        first_of_day = db.scalar(
            insert(AssistantDailySpend)
            .values(day=day)
            .on_conflict_do_nothing()
            .returning(AssistantDailySpend.day)
        )
        if first_of_day:
            try:
                with db.begin_nested():
                    prune(db, day)
            except DBAPIError:  # Old rows can wait a day, the visitor cannot.
                logger.warning("assistant_prune_failed", exc_info=True)
        spend = db.get(AssistantDailySpend, day, with_for_update=True)
        assert spend is not None
        daily, monthly = settings.daily_nanodollars, settings.monthly_nanodollars
        if (daily is not None and spend.nanodollars + maximum > daily) or (
            monthly is not None and month_spend(db, day) + maximum > monthly
        ):
            return "budget"
        usage = db.get(AssistantDailyTurn, (day, principal))
        if usage is None:
            db.add(AssistantDailyTurn(day=day, principal=principal, turns=1))
        elif usage.turns >= DAILY_TURNS:
            return "turn_limit"
        else:
            usage.turns += 1
        spend.nanodollars += maximum
    return Reservation(day, maximum)


def settle(reservation: Reservation, charged: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        db.execute(
            update(AssistantDailySpend)
            .where(AssistantDailySpend.day == reservation.day)
            .values(
                nanodollars=AssistantDailySpend.nanodollars
                - reservation.maximum
                + charged
            )
        )


def record(turn: AssistantTurn) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        db.add(turn)


Cap = Annotated[int, Field(strict=True, ge=0, le=100_000_000_000)]


class Setting(Input):
    enabled: StrictBool
    daily_nanodollars: Cap | None
    monthly_nanodollars: Cap | None


class SettingChange(Input):
    """Only the fields that are sent change; null removes a cap."""

    enabled: StrictBool = True
    daily_nanodollars: Cap | None = None
    monthly_nanodollars: Cap | None = None


class TurnView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    at: datetime
    mode: str
    reason: str | None
    tools: list[str]
    stops: list[str]
    milliseconds: int
    nanodollars: int
    helpful: bool | None
    corrections: list[str]


class Report(BaseModel):
    today_nanodollars: int
    month_nanodollars: int
    helpful: int
    unhelpful: int
    corrected: int
    turns: list[TurnView]


def admin_setting(
    request: Request, response: Response, db: Database, *, write: bool = False
) -> AssistantSetting:
    if current_user(request, response, db).role != "admin":
        raise HTTPException(403, "Admin access required")
    settings = db.get(AssistantSetting, 1, with_for_update=write)
    if settings is None:
        raise HTTPException(503, "Assistant setting unavailable")
    return settings


def setting_view(settings: AssistantSetting) -> Setting:
    return Setting(
        enabled=settings.enabled,
        daily_nanodollars=settings.daily_nanodollars,
        monthly_nanodollars=settings.monthly_nanodollars,
    )


@router.get("")
def read_setting(request: Request, response: Response, db: Database) -> Setting:
    return setting_view(admin_setting(request, response, db))


@router.patch("", dependencies=[Depends(require_origin)])
def set_setting(
    data: SettingChange, request: Request, response: Response, db: Database
) -> Setting:
    settings = admin_setting(request, response, db, write=True)
    for name, value in data.model_dump(exclude_unset=True).items():
        setattr(settings, name, value)
    view = setting_view(settings)
    audit_change(db, current_user(request, response, db).id, "assistant.setting")
    db.commit()
    return view


@router.get("/turns")
def read_turns(
    request: Request,
    response: Response,
    db: Database,
    only: Literal["fallback", "corrected", "unhelpful"] | None = None,
) -> Report:
    """This month's spend and ratings, and the newest 50 turns, or 50 of one kind."""
    admin_setting(request, response, db)
    day = database_time(db).astimezone(local_time).date()
    today = db.get(AssistantDailySpend, day)
    first = datetime.combine(day.replace(day=1), time(), local_time)
    helpful, unhelpful, corrected = (
        db.execute(
            select(
                func.count().filter(AssistantTurn.helpful.is_(True)),
                func.count().filter(AssistantTurn.helpful.is_(False)),
                func.count().filter(AssistantTurn.corrections != []),
            ).where(AssistantTurn.at >= first)
        )
        .one()
        ._tuple()
    )
    query = select(AssistantTurn).order_by(AssistantTurn.at.desc()).limit(50)
    if only == "fallback":
        query = query.where(AssistantTurn.mode == "fallback")
    elif only == "corrected":
        query = query.where(AssistantTurn.corrections != [])
    elif only == "unhelpful":
        query = query.where(AssistantTurn.helpful.is_(False))
    turns = db.scalars(query)
    return Report(
        today_nanodollars=today.nanodollars if today else 0,
        month_nanodollars=month_spend(db, day),
        helpful=helpful,
        unhelpful=unhelpful,
        corrected=corrected,
        turns=[TurnView.model_validate(turn) for turn in turns],
    )
