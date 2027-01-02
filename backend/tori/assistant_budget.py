import hmac
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import Engine, delete, exists, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tori.admin_audit import AuditField, audit_change, changed, fields
from tori.assistant import Input
from tori.auth import current_user, require_origin
from tori.db import Database, database_engine
from tori.models import (
    Assessment,
    AssistantAddressKey,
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
# One network address may book a quarter of the daily cap, the rest is for the others.
ADDRESS_SHARE = 4
KEEP_TURNS = timedelta(days=90)


@dataclass(frozen=True)
class Reservation:
    day: date
    maximum: int
    network: UUID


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


def forget_old_turns(engine: Engine) -> None:
    """Drop old turns with the questions kept for staff, also where no model answers."""
    with Session(engine) as db, db.begin():
        db.execute(
            delete(AssistantTurn).where(
                AssistantTurn.at < func.clock_timestamp() - KEEP_TURNS
            )
        )


def drop_days_before(db: Session, day: date) -> None:
    for table in (AssistantDailyTurn, AssistantAddressKey):
        db.execute(delete(table).where(table.day < day))


def drop_past_days(engine: Engine) -> None:
    """Counts and the key of a day go soon after it, also when nobody asks again."""
    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        drop_days_before(db, database_time(db).astimezone(local_time).date())


def address_id(db: Session, day: date, address: str) -> UUID:
    """A name for the address that only this day's key can make again."""
    row = db.get(AssistantAddressKey, day)
    if row is None:  # The caller holds the lock on the settings, so one is made.
        row = AssistantAddressKey(day=day, key=secrets.token_bytes(32))
        db.add(row)
    return UUID(bytes=hmac.digest(row.key, address.encode(), "sha256")[:16])


def prune(db: Session, day: date) -> None:
    """Once a day: drop the counts of past days, old turns and ended guest sessions."""
    now = func.clock_timestamp()
    drop_days_before(db, day)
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


def reserve(
    principal: UUID | None,
    address: str,
    maximum: int,
    turns: int | None = None,
    *,
    customer_assistant: bool = True,
) -> Reservation | str:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        # One admission at a time, before the clock is read: two admissions on both
        # sides of midnight lock different days and would not see each other's money.
        settings = db.get(AssistantSetting, 1, with_for_update=True)
        if settings is None or (customer_assistant and not settings.enabled):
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
        network = address_id(db, day, address)
        network_turns = int(os.environ.get("TORI_CHAT_PER_DAY", "200"))
        rows = []
        if principal is not None:
            usage = db.get(AssistantDailyTurn, (day, principal))
            if (usage.turns if usage else 0) >= (
                DAILY_TURNS if turns is None else turns
            ):
                return "turn_limit"
            rows.append((day, principal, 1, 0))
        usage = db.get(AssistantDailyTurn, (day, network))
        if (usage.turns if usage else 0) >= network_turns:
            return "address_limit"
        # An address's first question is always let in: a quarter of a small cap can be
        # less than the most that one question may cost.
        booked = usage.nanodollars if usage else 0
        if daily is not None and booked and booked + maximum > daily // ADDRESS_SHARE:
            return "address_limit"
        db.execute(
            insert(AssistantDailyTurn)
            .values([*rows, (day, network, 1, maximum)])
            .on_conflict_do_update(
                index_elements=[AssistantDailyTurn.day, AssistantDailyTurn.principal],
                set_={
                    "turns": AssistantDailyTurn.turns + 1,
                    "nanodollars": AssistantDailyTurn.nanodollars
                    + insert(AssistantDailyTurn).excluded.nanodollars,
                },
            )
        )
        spend.nanodollars += maximum
    return Reservation(day, maximum, network)


def settle(
    reservation: Reservation, charged: int, *, return_address_turn: bool = False
) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        change = charged - reservation.maximum
        db.execute(
            update(AssistantDailySpend)
            .where(AssistantDailySpend.day == reservation.day)
            .values(nanodollars=AssistantDailySpend.nanodollars + change)
        )
        address = (
            AssistantDailyTurn.day == reservation.day,
            AssistantDailyTurn.principal == reservation.network,
        )
        # A failed scan can return its provisional turn. The last turn's row
        # must be removed because a row with zero turns is invalid.
        if return_address_turn:
            db.execute(
                delete(AssistantDailyTurn).where(
                    *address, AssistantDailyTurn.turns == 1
                )
            )
        db.execute(
            update(AssistantDailyTurn)
            .where(*address)
            .values(
                nanodollars=AssistantDailyTurn.nanodollars + change,
                turns=AssistantDailyTurn.turns - int(return_address_turn),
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


def limits(setting: Setting) -> dict[AuditField, Any]:
    return fields(setting, "enabled", "daily_nanodollars", "monthly_nanodollars")


@router.get("")
def read_setting(request: Request, response: Response, db: Database) -> Setting:
    return setting_view(admin_setting(request, response, db))


@router.patch("", dependencies=[Depends(require_origin)])
def set_setting(
    data: SettingChange, request: Request, response: Response, db: Database
) -> Setting:
    settings = admin_setting(request, response, db, write=True)
    before = setting_view(settings)
    for name, value in data.model_dump(exclude_unset=True).items():
        setattr(settings, name, value)
    view = setting_view(settings)
    audit_change(
        db,
        current_user(request, response, db).id,
        "assistant.setting",
        changes=changed(limits(before), limits(view)),
    )
    db.commit()
    return view


@router.get("/turns")
def read_turns(request: Request, response: Response, db: Database) -> Report:
    """This month's spend and ratings, and the newest 50 turns."""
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
    turns = db.scalars(
        select(AssistantTurn).order_by(AssistantTurn.at.desc()).limit(50)
    )
    return Report(
        today_nanodollars=today.nanodollars if today else 0,
        month_nanodollars=month_spend(db, day),
        helpful=helpful,
        unhelpful=unhelpful,
        corrected=corrected,
        turns=[TurnView.model_validate(turn) for turn in turns],
    )
