"""Group rides that the shop leads. Customers sign up until the start."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account_mail import queue_ride_mails
from tori.admin_audit import (
    AuditField,
    audit_change,
    changed,
    store_names,
)
from tori.auth import require_origin
from tori.builds import Visible, words
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.fulfilment import require_store, staff_user
from tori.models import GroupRide, RideSignup, Store, User
from tori.order_access import customer
from tori.rates import Moment, database_time

router = APIRouter()
write = [Depends(require_origin)]
Level = Literal["easy", "medium", "hard"]
Name = Annotated[str, words(80), Visible]
About = Annotated[str, words(500), Visible]


class RideInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: int = Field(gt=0, le=2_147_483_647)
    name_vi: Name
    name_en: Name
    about_vi: About
    about_en: About
    starts_at: Moment
    minutes: int = Field(ge=15, le=1440)
    km: int = Field(ge=1, le=1000)
    level: Level
    places: int = Field(ge=1, le=200)


class RideChange(RideInput):
    revision: int = Field(description="What the page showed when staff changed it")


class RideCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int
    reason: Annotated[str, words(500), Visible]


class PublicRide(BaseModel):
    id: UUID
    store_id: int
    store_vi: str
    store_en: str
    name_vi: str
    name_en: str
    about_vi: str
    about_en: str
    starts_at: Moment
    minutes: int
    km: int
    level: Level
    places: int
    left: int


class MyRide(PublicRide):
    cancelled: bool
    reason: str | None


class Mine(BaseModel):
    verified: bool
    rides: list[MyRide]


class StaffRide(PublicRide):
    revision: int
    started: bool
    reason: str | None
    people: list[str] = Field(description="Email addresses, all the accounts hold")


def public_views(db: Session, rides: list[GroupRide]) -> list[PublicRide]:
    stores = {store.id: store for store in db.scalars(select(Store))}
    counts = dict(
        db.execute(
            select(RideSignup.ride_id, func.count())
            .where(RideSignup.ride_id.in_([ride.id for ride in rides]))
            .group_by(RideSignup.ride_id)
        ).all()
    )
    return [
        PublicRide.model_validate(
            {
                **{
                    name: getattr(ride, name)
                    for name in PublicRide.model_fields
                    if name not in ("store_vi", "store_en", "left")
                },
                "store_vi": stores[ride.store_id].name_vi,
                "store_en": stores[ride.store_id].name_en,
                "left": ride.places - counts.get(ride.id, 0),
            }
        )
        for ride in rides
    ]


@router.get("/rides")
def rides(db: Database) -> list[PublicRide]:
    # shortcut: the next 60, add pages when the shop plans more.
    query = (
        select(GroupRide)
        .where(
            GroupRide.starts_at > func.clock_timestamp(),
            GroupRide.cancel_reason.is_(None),
        )
        .order_by(GroupRide.starts_at, GroupRide.id)
        .limit(60)
    )
    return public_views(db, list(db.scalars(query)))


@router.get("/me/rides")
def mine(request: Request, response: Response, db: Database) -> Mine | None:
    response.headers["Cache-Control"] = "no-store"
    try:
        user = lock_login_user(request, db, lock=False)
    except HTTPException:  # The session ended: the page asks to sign in.
        return None
    if user is None or user.role != "customer":
        return None
    found = list(
        db.scalars(
            select(GroupRide)
            .join(RideSignup)
            .where(
                RideSignup.user_id == user.id,
                GroupRide.starts_at > func.clock_timestamp(),
            )
            .order_by(GroupRide.starts_at, GroupRide.id)
        )
    )
    return Mine(
        verified=user.email_verified_at is not None,
        rides=[
            MyRide(
                **view.model_dump(),
                cancelled=ride.cancel_reason is not None,
                reason=ride.cancel_reason,
            )
            for ride, view in zip(found, public_views(db, found), strict=True)
        ],
    )


def open_ride(db: Session, ride_id: UUID) -> GroupRide:
    """Locked until the request ends, so places are counted by one at a time."""
    ride = db.get(GroupRide, ride_id, with_for_update=True)
    if ride is None:
        raise HTTPException(404, detail={"code": "ride_not_found"})
    if ride.cancel_reason is not None:
        raise conflict("ride_cancelled")
    # The time after the wait for the lock.
    if ride.starts_at <= database_time(db):
        raise conflict("ride_started")
    return ride


def signed_up(db: Session, ride_id: UUID) -> int:
    query = select(func.count()).where(RideSignup.ride_id == ride_id)
    return db.scalar(query) or 0


@router.put("/rides/{ride_id}/signup", status_code=204, dependencies=write)
def sign_up(ride_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        if user.email_verified_at is None:
            raise HTTPException(403, detail={"code": "email_unverified"})
        ride = open_ride(db, ride_id)
        if db.get(RideSignup, (ride_id, user.id)) is None:
            if signed_up(db, ride_id) >= ride.places:
                raise conflict("ride_full")
            db.execute(insert(RideSignup).values(ride_id=ride_id, user_id=user.id))
    return Response(status_code=204)


@router.delete("/rides/{ride_id}/signup", status_code=204, dependencies=write)
def leave(ride_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        open_ride(db, ride_id)
        db.execute(
            delete(RideSignup).where(
                RideSignup.ride_id == ride_id, RideSignup.user_id == user.id
            )
        )
    return Response(status_code=204)


@router.get("/staff/rides")
def staff_rides(request: Request, response: Response, db: Database) -> list[StaffRide]:
    """Those to come first, the next on top; then those that started."""
    response.headers["Cache-Control"] = "no-store"
    actor = staff_user(request, db)
    started = GroupRide.starts_at <= func.clock_timestamp()
    query = select(GroupRide, started).order_by(
        started, case((~started, GroupRide.starts_at)), GroupRide.starts_at.desc()
    )
    if actor.role != "admin":
        query = query.where(GroupRide.store_id == actor.store_id)
    # shortcut: 100 rides, add pages when old ones are still needed.
    rows = db.execute(query.limit(100)).all()
    people: dict[UUID, list[str]] = {ride.id: [] for ride, _ in rows}
    for ride_id, email in db.execute(
        select(RideSignup.ride_id, User.email)
        .join(User)
        .where(RideSignup.ride_id.in_(people))
        .order_by(RideSignup.created_at, User.id)
    ):
        people[ride_id].append(email)
    return [
        StaffRide(
            **view.model_dump(),
            revision=ride.revision,
            started=past,
            reason=ride.cancel_reason,
            people=people[ride.id],
        )
        for (ride, past), view in zip(
            rows, public_views(db, [ride for ride, _ in rows]), strict=True
        )
    ]


def logged(db: Session, ride: GroupRide) -> dict[AuditField, object]:
    return {
        "name_vi": ride.name_vi,
        "name_en": ride.name_en,
        "description_vi": ride.about_vi,
        "description_en": ride.about_en,
        "store": store_names(db, ride.store_id),
        "starts_at": ride.starts_at,
        "minutes": ride.minutes,
        "km": ride.km,
        "level": ride.level,
        "capacity": ride.places,
    }


def log(
    db: Session,
    actor: User,
    action: Literal["ride.create", "ride.change", "ride.cancel"],
    ride: GroupRide,
    before: dict[AuditField, object] | None,
) -> None:
    audit_change(
        db,
        actor.id,
        action,
        subject_id=ride.id,
        store_id=ride.store_id,
        target={"vi": ride.name_vi, "en": ride.name_en},
        changes={} if action == "ride.cancel" else changed(before, logged(db, ride)),
        reason_ref=f"ride:{ride.id}" if action == "ride.cancel" else None,
    )


def check_place_and_time(db: Session, actor: User, data: RideInput) -> None:
    require_store(actor, data.store_id)
    if db.get(Store, data.store_id) is None:
        raise HTTPException(404, detail={"code": "store_not_found"})
    if data.starts_at <= database_time(db):
        raise conflict("ride_in_past")


@router.post("/staff/rides", status_code=201, dependencies=write)
def create(data: RideInput, request: Request, db: Database) -> PublicRide:
    with db.begin():
        actor = staff_user(request, db)
        check_place_and_time(db, actor, data)
        ride = GroupRide(id=uuid4(), **data.model_dump())
        db.add(ride)
        db.flush()
        log(db, actor, "ride.create", ride, None)
        return public_views(db, [ride])[0]


def staff_ride(db: Session, actor: User, ride_id: UUID, revision: int) -> GroupRide:
    # The store first: another store learns nothing, not even that the ride is over.
    store_id = db.scalar(select(GroupRide.store_id).where(GroupRide.id == ride_id))
    if store_id is not None:
        require_store(actor, store_id)
    ride = open_ride(db, ride_id)
    require_store(actor, ride.store_id)
    if ride.revision != revision:
        raise conflict("ride_changed")
    return ride


@router.patch("/staff/rides/{ride_id}", status_code=204, dependencies=write)
def change(ride_id: UUID, data: RideChange, request: Request, db: Database) -> Response:
    with db.begin():
        actor = staff_user(request, db)
        ride = staff_ride(db, actor, ride_id, data.revision)
        check_place_and_time(db, actor, data)
        if data.places < signed_up(db, ride_id):
            raise conflict("places_below_signups")
        before = logged(db, ride)
        moved = (ride.starts_at, ride.store_id) != (data.starts_at, data.store_id)
        for name, value in data.model_dump(exclude={"revision"}).items():
            setattr(ride, name, value)
        if logged(db, ride) == before:
            return Response(status_code=204)
        ride.revision += 1
        log(db, actor, "ride.change", ride, before)
        if moved:
            queue_ride_mails(db, ride)
    return Response(status_code=204)


@router.post("/staff/rides/{ride_id}/cancel", status_code=204, dependencies=write)
def cancel(ride_id: UUID, data: RideCancel, request: Request, db: Database) -> Response:
    with db.begin():
        actor = staff_user(request, db)
        ride = staff_ride(db, actor, ride_id, data.revision)
        ride.cancel_reason = data.reason
        ride.revision += 1
        log(db, actor, "ride.cancel", ride, None)
        queue_ride_mails(db, ride)
    return Response(status_code=204)
