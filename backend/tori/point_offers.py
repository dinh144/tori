"""Extra points for a customer with a reason: at most one offer, within its budget.

An order that fits the shown offer sets its points aside. They reach the ledger when the
order is finished, and go back to the budget when it does not happen.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import ColumnElement, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.admin import Administrator
from tori.admin_audit import AuditField, audit_change, changed, fields, named
from tori.auth import current_user, require_origin
from tori.db import Database
from tori.models import (
    Assessment,
    Booking,
    Checkout,
    Order,
    OrderClaim,
    PointClaim,
    PointOffer,
    Quote,
    RepairQuote,
    RewardAccount,
    RewardRule,
    Service,
    User,
)
from tori.rates import Moment, database_time

router = APIRouter()
max_integer = 2_147_483_647
Rule = Literal["service_due", "comeback"]


class OfferTerms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=0, lt=max_integer)
    rule: Rule
    # service_due: this service, when the last visit is after_days ago.
    service_code: str | None = Field(default=None, min_length=1, max_length=80)
    # comeback: goods for at least min_vnd, when the last order is after_days ago.
    min_vnd: int | None = Field(default=None, gt=0, le=max_integer)
    after_days: int = Field(gt=0, le=3650)
    points: int = Field(gt=0, le=max_integer)
    budget_points: int = Field(gt=0, le=max_integer)
    starts_at: Moment
    ends_at: Moment
    active: bool

    @model_validator(mode="after")
    def consistent(self) -> "OfferTerms":
        wants_service = self.rule == "service_due"
        if (self.service_code is not None) != wants_service or (
            self.min_vnd is None
        ) != wants_service:
            raise ValueError("A service offer names a service, a comeback an amount")
        if self.points > self.budget_points:
            raise ValueError("The budget must cover at least one customer")
        if self.starts_at >= self.ends_at:
            raise ValueError("The offer must end after it starts")
        return self


class OfferView(OfferTerms):
    model_config = ConfigDict(from_attributes=True)

    id: int
    used_points: int


class CustomerOffer(BaseModel):
    """What the customer is shown; an order keeps this copy as its terms."""

    id: int
    points: int
    rule: Rule
    reason: Literal["bike", "service", "order"]
    since: datetime
    service_code: str | None
    service_vi: str | None
    service_en: str | None
    min_vnd: int | None
    ends_at: datetime


class CustomerOffers(BaseModel):
    # The customer asked for them; off until then.
    enabled: bool
    # The shop runs an offer now. It tells of the shop, not of this customer.
    available: bool
    offer: CustomerOffer | None
    # Beside an offer for a paid service: the order of another bike with a free one.
    free_visit_order: UUID | None


class OffersSwitch(BaseModel):
    enabled: bool


def offer_conflict(code: str, **detail: int) -> HTTPException:
    return HTTPException(409, detail={"code": code, **detail})


def offer_values(
    db: Session, offer: PointOffer, *terms: AuditField
) -> dict[AuditField, Any]:
    service = db.get(Service, offer.service_code) if offer.service_code else None
    return {**fields(offer, *terms), "services": named(service) if service else None}


def save_offer(
    db: Session, offer: PointOffer, data: OfferTerms, actor: User
) -> OfferView:
    if data.service_code is not None:
        service = db.get(Service, data.service_code)
        if service is None or service.assessment:
            raise HTTPException(422, detail={"code": "invalid_service"})
        minimum = service.price_vnd
    else:
        assert data.min_vnd is not None
        minimum = data.min_vnd
    # The last worth of a point, also while the points are off.
    worth = db.scalar(
        select(RewardRule.redeem_vnd)
        .where(RewardRule.redeem_vnd.is_not(None))
        .order_by(RewardRule.version.desc())
        .limit(1)
    )
    # Inactive terms may stay, so that an old offer can always be switched off.
    if data.active and worth is not None and data.points * worth > minimum:
        raise offer_conflict("point_offer_above_minimum", limit=minimum // worth)
    if (offer.used_points or 0) > data.budget_points:
        raise offer_conflict("point_offer_budget_used", used=offer.used_points)
    terms: tuple[AuditField, ...] = (
        "after_days",
        "min_vnd",
        "points",
        "budget_points",
        "starts_at",
        "ends_at",
        "active",
    )
    before = offer_values(db, offer, *terms) if offer.id is not None else None
    for field, value in data.model_dump(exclude={"revision"}).items():
        setattr(offer, field, value)
    offer.revision = data.revision + 1
    db.add(offer)
    db.flush()
    db.refresh(offer)
    audit_change(
        db,
        actor.id,
        "reward.offer",
        subject_id=offer.id,
        target=named(db.get_one(Service, offer.service_code))
        if offer.service_code
        else None,
        changes=changed(before, offer_values(db, offer, *terms)),
    )
    result = OfferView.model_validate(offer)
    db.commit()
    return result


@router.get("/admin/point-offers")
def list_offers(db: Database, _: Administrator, response: Response) -> list[OfferView]:
    response.headers["Cache-Control"] = "no-store"
    return [
        OfferView.model_validate(row)
        for row in db.scalars(select(PointOffer).order_by(PointOffer.id.desc()))
    ]


@router.post(
    "/admin/point-offers", dependencies=[Depends(require_origin)], status_code=201
)
def add_offer(data: OfferTerms, db: Database, user: Administrator) -> OfferView:
    if data.revision:
        raise offer_conflict("point_offer_changed")
    return save_offer(db, PointOffer(), data, user)


@router.put("/admin/point-offers/{offer_id}", dependencies=[Depends(require_origin)])
def update_offer(
    offer_id: int, data: OfferTerms, db: Database, user: Administrator
) -> OfferView:
    offer = (
        db.get(PointOffer, offer_id, with_for_update=True)
        if 0 < offer_id <= max_integer
        else None
    )
    if offer is None:
        raise HTTPException(404, detail={"code": "point_offer_not_found"})
    if offer.revision != data.revision:
        raise offer_conflict("point_offer_changed", revision=offer.revision)
    return save_offer(db, offer, data, user)


def due_service(
    db: Session, user_id: UUID, now: datetime
) -> tuple[datetime, str] | None:
    """When the workshop last saw a bike of this customer, or else sold them the first."""
    from tori.after_sale import bike_units, first_service
    from tori.handover import owned_orders

    visits = (
        select(Booking)
        .outerjoin(Order, Order.id == Booking.order_id)
        .outerjoin(OrderClaim, OrderClaim.order_id == Order.id)
        .outerjoin(Assessment, Assessment.booking_id == Booking.id)
        .where(
            Booking.service_code != "test-ride",
            or_(
                func.coalesce(OrderClaim.user_id, Order.principal) == user_id,
                Assessment.principal == user_id,
                # The repair after an assessment has no order either.
                Booking.id.in_(
                    select(RepairQuote.work_booking_id)
                    .join(
                        Assessment, Assessment.booking_id == RepairQuote.assessment_id
                    )
                    .where(Assessment.principal == user_id)
                ),
            ),
        )
        .subquery()
    )
    if db.scalar(
        select(visits.c.id)
        .where(visits.c.state.in_(("held", "booked", "checked_in")))
        .limit(1)
    ):
        return None
    bikes = [
        bike
        for order in db.scalars(owned_orders(user_id))
        for unit, line in bike_units(db, order)
        if (bike := first_service(db, order, unit, line, now)).received_at
    ]
    # A bike that still has its free service gets no offer to pay for one, also not
    # while the shop has stopped the free ones for a time.
    paying = [bike for bike in bikes if not (bike.can_book or bike.paused)]
    if bikes and not paying:
        return None
    last = db.scalar(
        select(func.max(func.coalesce(visits.c.completed_at, visits.c.ends_at))).where(
            visits.c.state == "completed"
        )
    )
    if last is not None:
        return last, "service"
    got = [bike.received_at for bike in paying if bike.received_at]
    return (min(got), "bike") if got else None


def last_order(
    db: Session, user_id: UUID, _now: datetime
) -> tuple[datetime, str] | None:
    from tori.fulfilment import cancelled_orders
    from tori.handover import owned_orders

    orders = db.scalars(owned_orders(user_id)).all()
    cancelled = cancelled_orders(db, [order.id for order in orders])
    placed = [
        datetime.fromisoformat(order.snapshot["reserved_at"])
        for order in orders
        if "reserved_at" in order.snapshot and order.id not in cancelled
    ]
    return (max(placed), "order") if placed else None


def running(db: Session, now: datetime) -> list[ColumnElement[bool]] | None:
    """What an offer needs to be given now; nothing while the points are off."""
    if not db.scalar(
        select(RewardRule.earn_vnd).order_by(RewardRule.version.desc()).limit(1)
    ):
        return None
    return [
        PointOffer.active.is_(True),
        PointOffer.starts_at <= now,
        PointOffer.ends_at > now,
        PointOffer.points <= PointOffer.budget_points - PointOffer.used_points,
    ]


def current_offer(db: Session, user_id: UUID, now: datetime) -> CustomerOffer | None:
    """The one offer this customer is shown: the most points, then the first to end.

    Nothing is worked out for a customer who did not ask for offers.
    """
    account = db.get(RewardAccount, user_id)
    if account is None or not account.offers:
        return None
    if db.get_one(User, user_id).role != "customer":
        return None
    terms = running(db, now)
    if terms is None:
        return None
    reasons: dict[str, tuple[datetime, str] | None] = {}
    for offer in db.scalars(
        select(PointOffer)
        .where(
            *terms,
            ~select(PointClaim)
            .where(PointClaim.offer_id == PointOffer.id, PointClaim.user_id == user_id)
            .exists(),
        )
        .order_by(PointOffer.points.desc(), PointOffer.ends_at, PointOffer.id)
    ):
        service = db.get(Service, offer.service_code) if offer.service_code else None
        if service is not None and not service.active:
            continue
        if offer.rule not in reasons:
            find = due_service if offer.rule == "service_due" else last_order
            reasons[offer.rule] = find(db, user_id, now)
        reason = reasons[offer.rule]
        if reason is None or reason[0] > now - timedelta(days=offer.after_days):
            continue
        return CustomerOffer.model_validate(
            {
                "id": offer.id,
                "points": offer.points,
                "rule": offer.rule,
                "reason": reason[1],
                "since": reason[0],
                "service_code": offer.service_code,
                "service_vi": service.name_vi if service else None,
                "service_en": service.name_en if service else None,
                "min_vnd": offer.min_vnd,
                "ends_at": offer.ends_at,
            }
        )
    return None


def free_visit(db: Session, user_id: UUID, now: datetime) -> UUID | None:
    from tori.after_sale import bike_units, first_service
    from tori.handover import owned_orders

    return next(
        (
            order.id
            for order in db.scalars(owned_orders(user_id))
            for unit, line in bike_units(db, order)
            if first_service(db, order, unit, line, now).can_book
        ),
        None,
    )


def customer_offers(db: Session, user: User) -> CustomerOffers:
    account = db.get(RewardAccount, user.id)
    now = database_time(db)
    offer = current_offer(db, user.id, now)
    terms = running(db, now)
    return CustomerOffers(
        enabled=account is not None and account.offers,
        available=terms is not None
        and db.scalar(select(PointOffer.id).where(*terms).limit(1)) is not None,
        offer=offer,
        free_visit_order=free_visit(db, user.id, now)
        if offer and offer.rule == "service_due"
        else None,
    )


@router.get("/me/offers")
def my_offers(
    db: Database, user: Annotated[User, Depends(current_user)]
) -> CustomerOffers:
    return customer_offers(db, user)


@router.put("/me/offers", dependencies=[Depends(require_origin)])
def switch_offers(
    data: OffersSwitch, db: Database, user: Annotated[User, Depends(current_user)]
) -> CustomerOffers:
    # The user before the points account, as an order locks them.
    db.get(User, user.id, with_for_update=True)
    db.execute(
        insert(RewardAccount)
        .values(user_id=user.id, offers=data.enabled)
        .on_conflict_do_update(
            index_elements=[RewardAccount.user_id], set_={"offers": data.enabled}
        )
    )
    if not data.enabled:
        # The reason dates a visit or a purchase. An order with such a quote is refused.
        db.execute(
            update(Quote)
            .where(
                Quote.checkout_id.in_(
                    select(Checkout.id).where(Checkout.user_id == user.id)
                ),
                Quote.snapshot["quote", "point_offer", "since"].astext.is_not(None),
            )
            .values(snapshot=Quote.snapshot.op("#-")(text("'{quote,point_offer}'")))
            .execution_options(synchronize_session=False)
        )
    result = customer_offers(db, user)
    db.commit()
    return result


def fitting_offer(
    db: Session, user_id: UUID, services: set[str], goods_vnd: int, now: datetime
) -> CustomerOffer | None:
    """The shown offer, when this order is what it asks for."""
    offer = current_offer(db, user_id, now)
    if offer is None:
        return None
    if offer.min_vnd is None:
        return offer if offer.service_code in services else None
    return offer if goods_vnd >= offer.min_vnd else None


def reserve_offer(
    db: Session, user_id: UUID, order: Order, shown: CustomerOffer
) -> None:
    """Set the points aside. The account comes before the offer in every lock."""
    db.execute(insert(RewardAccount).values(user_id=user_id).on_conflict_do_nothing())
    db.get(RewardAccount, user_id, with_for_update=True)
    offer = db.get(PointOffer, shown.id, with_for_update=True)
    current = current_offer(db, user_id, database_time(db))
    # An offer that changed, ended or ran out since the quote needs a new look.
    if offer is None or current != shown:
        raise offer_conflict("quote_changed")
    offer.used_points += shown.points
    db.add(
        PointClaim(
            offer_id=offer.id, user_id=user_id, order_id=order.id, points=shown.points
        )
    )
    db.flush()


def release_claim(db: Session, claim: PointClaim) -> None:
    db.get(RewardAccount, claim.user_id, with_for_update=True)
    offer = db.get_one(PointOffer, claim.offer_id, with_for_update=True)
    offer.used_points -= claim.points
    db.delete(claim)
    db.flush()
