from datetime import datetime, timedelta
from typing import Annotated, Any, NamedTuple
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Text, case, cast, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.admin import Operator
from tori.admin_audit import AuditField, audit_change, changed, fields
from tori.auth import current_user, require_origin
from tori.db import Database
from tori.models import (
    Appointment,
    Booking,
    BookingUnit,
    ExchangeRate,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    PointClaim,
    ReturnClaim,
    RewardAccount,
    RewardEntry,
    RewardRule,
    Shipment,
    User,
)
from tori.point_offers import release_claim
from tori.rates import database_time, return_cutoff

router = APIRouter()
max_integer = 2_147_483_647
open_visits = ("held", "booked", "checked_in")


class RuleTerms(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    revision: int = Field(ge=0, lt=max_integer)
    earn_vnd: int | None = Field(default=None, gt=0, le=max_integer)
    redeem_vnd: int | None = Field(default=None, gt=0, le=max_integer)
    min_points: int | None = Field(default=None, gt=0, le=max_integer)
    max_percent: int | None = Field(default=None, gt=0, le=50)
    max_vnd: int | None = Field(default=None, gt=0, le=max_integer)
    expires_days: int | None = Field(default=None, gt=0, le=3650)

    @model_validator(mode="after")
    def all_terms(self) -> "RuleTerms":
        given = self.model_dump(exclude={"revision"}, exclude_none=True)
        if given and len(given) != 6:
            raise ValueError("Provide all terms to enable rewards, or none to disable")
        if self.earn_vnd and self.redeem_vnd and self.redeem_vnd * 10 > self.earn_vnd:
            raise ValueError("Points may give back at most 10 percent")
        return self


class WalletEntry(BaseModel):
    kind: str
    points: int
    order_id: UUID | None
    created_at: datetime
    offer: bool


class WaitingPoints(BaseModel):
    points: int
    # Empty while an open return request decides whether the points stay.
    usable_at: datetime | None


class ExpiringPoints(BaseModel):
    points: int
    expires_at: datetime


class Wallet(BaseModel):
    balance: int
    terms: RuleTerms | None
    waiting: list[WaitingPoints] = Field(default_factory=list)
    next_expiry: ExpiringPoints | None = None
    entries: list[WalletEntry] = Field(default_factory=list)


def reward_conflict(code: str, **detail: int) -> HTTPException:
    return HTTPException(409, detail={"code": code, **detail})


def active_rule(db: Session) -> RewardRule | None:
    return db.scalar(select(RewardRule).order_by(RewardRule.version.desc()).limit(1))


def rule_view(rule: RewardRule | None) -> RuleTerms:
    if rule is None:
        return RuleTerms(revision=0)
    return RuleTerms(
        revision=rule.version,
        earn_vnd=rule.earn_vnd,
        redeem_vnd=rule.redeem_vnd,
        min_points=rule.min_points,
        max_percent=rule.max_percent,
        max_vnd=rule.max_vnd,
        expires_days=rule.expires_days,
    )


def reward_value(rule: RewardRule | None, points: int, goods_vnd: int) -> int:
    """The VND reduction for these points, or a conflict when the rule forbids it."""
    if rule is None or rule.redeem_vnd is None:
        raise reward_conflict("rewards_disabled")
    assert (
        rule.min_points is not None
        and rule.max_percent is not None
        and rule.max_vnd is not None
    )
    if points < rule.min_points:
        raise reward_conflict("reward_below_minimum", minimum=rule.min_points)
    cap_vnd = min(goods_vnd * rule.max_percent // 100, rule.max_vnd)
    if points * rule.redeem_vnd > cap_vnd:
        raise reward_conflict(
            "reward_above_maximum", maximum=cap_vnd // rule.redeem_vnd
        )
    return points * rule.redeem_vnd


def earned_points(earn_vnd: int, net_minor: int, rate: ExchangeRate | None) -> int:
    paid_vnd = net_minor if rate is None else int(net_minor * rate.vnd_per_usd / 100)
    return paid_vnd // earn_vnd


@router.get("/admin/reward-rules")
def get_rules(db: Database, user: Operator, response: Response) -> list[RuleTerms]:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    response.headers["Cache-Control"] = "no-store"
    return [
        rule_view(rule)
        for rule in db.scalars(select(RewardRule).order_by(RewardRule.version.desc()))
    ]


def rule_facts(rule: RewardRule) -> dict[AuditField, Any]:
    return fields(
        rule,
        "earn_vnd",
        "redeem_vnd",
        "min_points",
        "max_percent",
        "max_vnd",
        "expires_days",
    )


@router.post(
    "/admin/reward-rules", dependencies=[Depends(require_origin)], status_code=201
)
def publish_rule(data: RuleTerms, db: Database, user: Operator) -> RuleTerms:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    db.execute(text("LOCK TABLE reward_rules IN SHARE ROW EXCLUSIVE MODE"))
    current = active_rule(db)
    if rule_view(current).revision != data.revision:
        raise reward_conflict("reward_rule_changed")
    rule = RewardRule(
        version=data.revision + 1,
        actor_id=user.id,
        **data.model_dump(exclude={"revision"}),
    )
    db.add(rule)
    audit_change(
        db,
        user.id,
        "reward.rule",
        subject_id=rule.version,
        changes=changed(rule_facts(current) if current else None, rule_facts(rule)),
    )
    result = rule_view(rule)
    db.commit()
    return result


def entry(
    db: Session, source: RewardEntry, order_id: UUID, kind: str, points: int, total: int
) -> None:
    """`total` is the running sum of this kind, so a repeated event cannot add twice."""
    db.add(
        RewardEntry(
            key=f"{kind}:{order_id}:{source.key}:{total}",
            order_id=order_id,
            user_id=source.user_id,
            source=source.key,
            kind=kind,
            points=points,
        )
    )


class Lot(NamedTuple):
    earn: RewardEntry
    points: int
    # None while a return asked for before the deadline is still open.
    usable_at: datetime | None
    expires_at: datetime

    def spendable(self, now: datetime) -> bool:
        # Points taken back after they were spent leave a debt, which does not expire.
        return self.points < 0 or (
            self.usable_at is not None and self.usable_at <= now < self.expires_at
        )


def lots(db: Session, user_id: UUID) -> list[Lot]:
    changes = (
        select(RewardEntry.source, func.sum(RewardEntry.points).label("delta"))
        .where(RewardEntry.user_id == user_id, RewardEntry.source.is_not(None))
        .group_by(RewardEntry.source)
        .subquery()
    )
    in_time = (
        ReturnClaim.order_id == RewardEntry.order_id,
        ReturnClaim.requested_at < RewardEntry.usable_at,
    )
    open_claim = (
        select(ReturnClaim.id)
        .where(
            *in_time,
            ReturnClaim.status.not_in(
                ("completed", "rejected", "withdrawn", "exchanged")
            ),
        )
        .exists()
    )
    claim_id = cast(ReturnClaim.id, Text)
    # A withdrawn claim is left out: the dates are then the ones from before it.
    last_closed = (
        select(func.max(OrderHistory.recorded_at))
        .join(
            ReturnClaim,
            (ReturnClaim.order_id == OrderHistory.order_id)
            & OrderHistory.operation.in_(
                (
                    "return:reject:" + claim_id,
                    "return:settle:" + claim_id,
                    "return:settle_ineligible:" + claim_id,
                    "return:exchange:" + claim_id,
                )
            ),
        )
        .where(*in_time)
        .correlate(RewardEntry)
        .scalar_subquery()
    )
    result = []
    for earn, points, waits, closed in db.execute(
        select(
            RewardEntry,
            RewardEntry.points + func.coalesce(changes.c.delta, 0),
            open_claim,
            last_closed,
        )
        .outerjoin(changes, RewardEntry.key == changes.c.source)
        .where(RewardEntry.user_id == user_id, RewardEntry.kind == "earn")
    ):
        assert earn.usable_at is not None and earn.expires_at is not None
        usable_at = max(earn.usable_at, closed or earn.usable_at)
        result.append(
            Lot(
                earn,
                int(points),
                None if waits else usable_at,
                # The lifetime starts when the points can be used.
                earn.expires_at + (usable_at - earn.usable_at),
            )
        )
    return sorted(result, key=lambda lot: (lot.expires_at, lot.earn.key))


def balance(db: Session, user_id: UUID, now: datetime) -> int:
    return sum(lot.points for lot in lots(db, user_id) if lot.spendable(now))


def expire(db: Session, user_id: UUID, now: datetime) -> None:
    for earn, points, usable_at, expires_at in lots(db, user_id):
        if points > 0 and usable_at is not None and expires_at <= now:
            expired = db.scalar(
                select(func.count())
                .select_from(RewardEntry)
                .where(RewardEntry.source == earn.key, RewardEntry.kind == "expire")
            )
            db.add(
                RewardEntry(
                    key=f"expire:{earn.key}:{expired}",
                    user_id=earn.user_id,
                    source=earn.key,
                    kind="expire",
                    points=-points,
                )
            )


@router.get("/me/rewards")
def wallet(
    db: Database, user: Annotated[User, Depends(current_user)], response: Response
) -> Wallet:
    response.headers["Cache-Control"] = "no-store"
    rule = active_rule(db)
    terms = rule_view(rule) if rule is not None and rule.earn_vnd is not None else None
    account = db.get(RewardAccount, user.id, with_for_update=True)
    if account is None:
        return Wallet(balance=0, terms=terms)
    now = database_time(db)
    expire(db, user.id, now)
    owned = lots(db, user.id)
    available = [lot for lot in owned if lot.spendable(now)]
    result = Wallet(
        balance=sum(lot.points for lot in available),
        terms=terms,
        waiting=[
            WaitingPoints(points=lot.points, usable_at=lot.usable_at)
            for lot in owned
            if lot.points > 0 and not lot.spendable(now)
        ],
        next_expiry=next(
            (
                ExpiringPoints(points=lot.points, expires_at=lot.expires_at)
                for lot in available
                if lot.points > 0
            ),
            None,
        ),
        entries=[
            WalletEntry.model_validate(row, from_attributes=True)
            for row in db.scalars(
                select(RewardEntry)
                .where(RewardEntry.user_id == user.id)
                .order_by(RewardEntry.created_at.desc(), RewardEntry.key)
                .limit(100)
            )
        ],
    )
    db.commit()
    return result


def reserve_rewards(db: Session, user_id: UUID, order: Order, points: int) -> None:
    db.execute(insert(RewardAccount).values(user_id=user_id).on_conflict_do_nothing())
    if not points:
        return
    db.get(RewardAccount, user_id, with_for_update=True)
    now = database_time(db)
    expire(db, user_id, now)
    available = [lot for lot in lots(db, user_id) if lot.spendable(now)]
    if points > sum(lot.points for lot in available):
        raise reward_conflict("reward_balance_changed")
    for lot in available:
        spent = min(points, max(0, lot.points))
        if spent:
            entry(db, lot.earn, order.id, "redeem", -spent, spent)
            points -= spent


def sync_rewards(db: Session, order: Order) -> None:
    """Match the order's points to what was paid, received and returned.

    Repeating it changes nothing. The caller holds the order lock.
    """
    quote = order.snapshot.get("quote", {})
    version = quote.get("reward_rule_version")
    if version is None or order.state not in ("kept", "closed"):
        return
    db.flush()
    claims = select(ReturnClaim.id).where(ReturnClaim.unit_id == OrderUnit.id)
    kept: list[OrderUnit] = []
    returned: list[OrderUnit] = []
    appointment = db.get(Appointment, order.id)
    collected_at = (
        db.scalar(
            select(OrderHistory.recorded_at).where(
                OrderHistory.order_id == order.id, OrderHistory.operation == "collect"
            )
        )
        if appointment is not None and appointment.state == "collected"
        else None
    )
    receipts: list[datetime | None] = []
    for unit, refunded, refused, delivered_at in db.execute(
        select(
            OrderUnit,
            claims.where(ReturnClaim.status == "completed").exists(),
            claims.where(ReturnClaim.status == "rejected").exists(),
            case((Shipment.status == "delivered", Shipment.delivered_at)),
        )
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .outerjoin(Shipment, Shipment.id == OrderUnit.shipment_id)
        .where(
            OrderLine.order_id == order.id,
            # The item given in exchange carries the price from here on.
            ~claims.where(ReturnClaim.status == "exchanged").exists(),
        )
    ):
        # A refused return is quarantined too, but the buyer still paid for it.
        if (
            order.state == "closed"
            or refunded
            or (unit.disposition != "active" and not refused)
        ):
            returned.append(unit)
            continue
        kept.append(unit)
        receipts.append(collected_at if unit.shipment_id is None else delivered_at)

    entries = list(
        db.scalars(select(RewardEntry).where(RewardEntry.order_id == order.id))
    )
    spends = [row for row in entries if row.kind == "redeem"]
    # Codes and points never combine, so a unit's whole discount came from points.
    discount = sum(unit.discount_minor for unit in (*kept, *returned))
    due = sum(-row.points for row in spends)
    if kept:
        due = due * sum(unit.discount_minor for unit in returned) // max(discount, 1)
    due -= sum(row.points for row in entries if row.kind == "restore")

    rule = db.get(RewardRule, version)
    assert rule is not None and rule.earn_vnd is not None
    assert rule.expires_days is not None
    rate_id = quote.get("rate_id")
    target = earned_points(
        rule.earn_vnd,
        sum(unit.net_minor for unit in kept),
        db.get(ExchangeRate, rate_id) if rate_id is not None else None,
    )
    earn = next((row for row in entries if row.kind == "earn" and not row.offer), None)
    taken = sum(
        -row.points for row in entries if row.kind == "reverse" and not row.offer
    )
    excess = earn.points - taken - target if earn is not None else 0
    received = [receipt for receipt in receipts if receipt is not None]
    done = len(received) == len(receipts) and finished(db, order)
    # The last item received decides; a workshop job can finish even later.
    usable_from = return_cutoff(max(received)) if received else None
    sync_offer(db, order, rule, kept, returned, entries, done, usable_from)
    fresh = target if earn is None and done else 0
    if due <= 0 and excess <= 0 and fresh <= 0:
        return

    user_id = order.principal
    db.get(RewardAccount, user_id, with_for_update=True)
    now = database_time(db)
    expire(db, user_id, now)
    if fresh > 0:
        assert usable_from is not None
        usable_at = max(usable_from, now)
        db.add(
            RewardEntry(
                key=f"earn:{order.id}",
                order_id=order.id,
                user_id=user_id,
                kind="earn",
                points=fresh,
                usable_at=usable_at,
                expires_at=usable_at + timedelta(days=rule.expires_days),
            )
        )
    if excess > 0:
        assert earn is not None
        take_back(db, earn, order.id, taken, excess)
    if due > 0:
        for source in db.scalars(
            select(RewardEntry)
            .where(RewardEntry.key.in_([row.source for row in spends]))
            .order_by(RewardEntry.expires_at.desc(), RewardEntry.key)
        ).all():
            spent = sum(-row.points for row in spends if row.source == source.key)
            back = sum(
                row.points
                for row in entries
                if row.kind == "restore" and row.source == source.key
            )
            restored = min(due, spent - back)
            if restored > 0:
                entry(db, source, order.id, "restore", restored, back + restored)
                due -= restored
        # Points restored to a lapsed lot do not become spendable again.
        expire(db, user_id, now)


def take_back(
    db: Session, earn: RewardEntry, order_id: UUID, taken: int, excess: int
) -> None:
    # Points that already expired cannot be taken a second time.
    excess += int(
        db.scalar(
            select(func.coalesce(func.sum(RewardEntry.points), 0)).where(
                RewardEntry.source == earn.key, RewardEntry.kind == "expire"
            )
        )
        or 0
    )
    if excess > 0:
        entry(db, earn, order_id, "reverse", -excess, taken + excess)


def sync_offer(
    db: Session,
    order: Order,
    rule: RewardRule,
    kept: list[OrderUnit],
    returned: list[OrderUnit],
    entries: list[RewardEntry],
    done: bool,
    usable_from: datetime | None,
) -> None:
    """Book the points of the offer this order took, or take them back."""
    shown = order.snapshot["quote"].get("point_offer")
    claim = (
        db.scalar(select(PointClaim).where(PointClaim.order_id == order.id))
        if shown
        else None
    )
    if claim is None:
        return
    if shown["min_vnd"] is not None:
        rate_id = order.snapshot["quote"].get("rate_id")
        paid = earned_points(
            1,
            sum(unit.net_minor for unit in kept),
            db.get(ExchangeRate, rate_id) if rate_id is not None else None,
        )
        earned = paid >= shown["min_vnd"]
        # What was cancelled or returned never comes back into an order.
        lost = not earned
    else:
        # The service was done, and what it fitted stayed with the customer.
        earned = (
            db.scalar(
                select(Booking.id)
                .where(
                    Booking.order_id == order.id,
                    Booking.service_code == shown["service_code"],
                    Booking.state == "completed",
                    ~select(BookingUnit)
                    .where(
                        BookingUnit.booking_id == Booking.id,
                        BookingUnit.fitted,
                        BookingUnit.unit_id.in_([unit.id for unit in returned]),
                    )
                    .exists(),
                )
                .limit(1)
            )
            is not None
        )
        lost = not earned and not db.scalar(
            select(Booking.id)
            .where(
                Booking.order_id == order.id,
                Booking.service_code == shown["service_code"],
                Booking.state.in_(open_visits),
            )
            .limit(1)
        )
    earned = earned and order.state == "kept"
    bonus = next((row for row in entries if row.kind == "earn" and row.offer), None)
    if bonus is None and earned and done:
        assert rule.expires_days is not None
        db.get(RewardAccount, claim.user_id, with_for_update=True)
        now = database_time(db)
        usable_at = max(usable_from or now, now)
        db.add(
            RewardEntry(
                key=f"offer:{claim.offer_id}:{order.id}",
                order_id=order.id,
                user_id=claim.user_id,
                kind="earn",
                points=claim.points,
                usable_at=usable_at,
                expires_at=usable_at + timedelta(days=rule.expires_days),
            )
        )
    elif bonus is None and (lost or order.state == "closed"):
        release_claim(db, claim)
    elif (
        bonus is not None
        and not earned
        and not any(row.kind == "reverse" and row.offer for row in entries)
    ):
        db.get(RewardAccount, claim.user_id, with_for_update=True)
        expire(db, claim.user_id, database_time(db))
        take_back(db, bonus, order.id, 0, bonus.points)


def finished(db: Session, order: Order) -> bool:
    payment = db.get(Payment, order.id)
    return (
        order.state == "kept"
        and payment is not None
        and payment.state in ("captured", "cash_received", "no_charge")
        and db.scalar(
            select(Booking.id)
            .where(
                Booking.order_id == order.id,
                Booking.state.in_(open_visits),
            )
            .limit(1)
        )
        is None
    )
