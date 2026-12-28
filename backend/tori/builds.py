"""Bikes that customers put together. Staff read each one before it shows."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from tori.admin_audit import audit_change
from tori.auth import count_attempt, half_hour, require_origin
from tori.catalogue import catalogue_poster, photo_query, photo_url
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    LaunchBuild,
    Product,
    ProductPhoto,
    ProductTranslation,
    Setup,
    SetupItem,
)
from tori.notices import Kind, note
from tori.order_access import customer
from tori.rates import database_time

router = APIRouter()
write = [Depends(require_origin)]
max_builds = 10
sends_per_half_hour = 20
State = Literal["pending", "approved", "rejected"]


def words(most: int) -> StringConstraints:
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=most, pattern=r"^[^\x00]*$"
    )


def visible(text: str) -> str:
    if not any(one.isprintable() and not one.isspace() for one in text):
        raise ValueError("Write something that people can see")
    return text


Visible = AfterValidator(visible)


class Part(BaseModel):
    slug: str
    on_sale: bool
    name_vi: str
    name_en: str
    poster: str | None
    options: dict[str, str] = Field(description="The size and colour that were saved")


class PublicBuild(BaseModel):
    id: UUID
    name: str
    body: str
    author: str | None = Field(description="Only what the customer chose to show")
    parts: list[Part]


class Build(PublicBuild):
    state: State
    reason: str | None
    created_at: datetime


class SetupChoice(BaseModel):
    id: UUID
    created_at: datetime
    parts: list[Part]


class Mine(BaseModel):
    verified: bool
    setups: list[SetupChoice] = Field(description="Saved, and not sent yet")
    builds: list[Build]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    setup_id: UUID
    name: Annotated[str, words(80), Visible]
    body: Annotated[str, words(1000), Visible]
    author: Annotated[str, words(60), Visible] | None = None


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: State = Field(description="What the page showed when staff decided")
    approved: bool = Field(strict=True)
    reason: Annotated[str, words(500), Visible] | None = None

    @model_validator(mode="after")
    def refusal_has_a_reason(self) -> Self:
        if self.approved == (self.reason is not None):
            raise ValueError("Give a reason only when refusing")
        return self


def parts_of(db: Session, setups: Iterable[UUID]) -> dict[UUID, list[Part]]:
    """What stands in each setup, the bike first."""
    photo = (
        photo_query(Product.id)
        .with_only_columns(ProductPhoto.id)
        .limit(1)
        .scalar_subquery()
    )
    rows = db.execute(
        select(SetupItem.setup_id, Product, SetupItem.selection["options"], photo)
        .join(Product, Product.id == SetupItem.selection["product_id"].as_integer())
        .where(SetupItem.setup_id.in_(setups))
        .order_by(SetupItem.setup_id, Product.kind != "bike", SetupItem.position)
    ).all()
    names = {
        (one.product_id, one.locale): one.name
        for one in db.scalars(
            select(ProductTranslation).where(
                ProductTranslation.product_id.in_(
                    {product.id for _, product, _, _ in rows}
                )
            )
        )
    }
    found: dict[UUID, list[Part]] = defaultdict(list)
    for setup_id, product, options, photo_id in rows:
        name = names.get((product.id, "vi"), product.slug)
        found[setup_id].append(
            Part(
                slug=product.slug,
                on_sale=product.lifecycle == "active",
                name_vi=name,
                name_en=names.get((product.id, "en"), name),
                # Visitors may open an added photo only while the product is on sale.
                poster=photo_url(photo_id)
                if photo_id and product.lifecycle == "active"
                else catalogue_poster(product, options.get("finish")),
                options=options,
            )
        )
    return found


def state_of(row: LaunchBuild) -> State:
    if row.approved is None:
        return "pending"
    return "approved" if row.approved else "rejected"


def views(db: Session, rows: list[LaunchBuild]) -> list[Build]:
    parts = parts_of(db, [row.setup_id for row in rows])
    return [
        Build(
            id=row.id,
            name=row.name,
            body=row.body,
            author=row.author,
            parts=parts[row.setup_id],
            state=state_of(row),
            reason=row.reason,
            created_at=row.created_at,
        )
        for row in rows
    ]


# shortcut: the newest 60, add pages when there are more.
newest = select(LaunchBuild).order_by(LaunchBuild.created_at.desc()).limit(60)


@router.get("/launch/builds")
def builds(db: Database) -> list[PublicBuild]:
    rows = list(db.scalars(newest.where(LaunchBuild.approved.is_(True))))
    return [
        PublicBuild(**one.model_dump(include=set(PublicBuild.model_fields)))
        for one in views(db, rows)
    ]


@router.get("/me/launch-builds")
def mine(request: Request, response: Response, db: Database) -> Mine | None:
    response.headers["Cache-Control"] = "no-store"
    user = lock_login_user(request, db, lock=False)
    if user is None or user.role != "customer":
        return None
    rows = list(db.scalars(newest.where(LaunchBuild.author_id == user.id)))
    sent = select(LaunchBuild.setup_id).where(LaunchBuild.author_id == user.id)
    setups = list(
        db.scalars(
            select(Setup)
            .where(Setup.user_id == user.id, Setup.id.not_in(sent))
            .order_by(Setup.created_at.desc())
        )
    )
    parts = parts_of(db, [one.id for one in setups])
    return Mine(
        verified=user.email_verified_at is not None,
        setups=[
            SetupChoice(id=one.id, created_at=one.created_at, parts=parts[one.id])
            for one in setups
        ],
        builds=views(db, rows),
    )


@router.post("/launch/builds", status_code=201, dependencies=write)
def send(data: Submission, request: Request, db: Database) -> Build:
    with db.begin():
        user = customer(request, db)  # Locked, so two requests cannot pass the limit.
        if user.email_verified_at is None:
            raise HTTPException(403, detail={"code": "email_unverified"})
        sends = count_attempt(db, f"build:{user.id}", half_hour())
        if sends > sends_per_half_hour:
            raise HTTPException(429, {"code": "send_limit"}, {"Retry-After": "1800"})
        setup = db.get(Setup, data.setup_id)
        if setup is None or setup.user_id != user.id:
            raise HTTPException(404, detail={"code": "setup_not_found"})
        theirs = db.scalars(
            select(LaunchBuild.setup_id).where(LaunchBuild.author_id == user.id)
        ).all()
        if data.setup_id in theirs:
            raise conflict("already_sent")
        if len(theirs) >= max_builds:
            raise conflict("build_limit")
        row = LaunchBuild(id=uuid4(), author_id=user.id, **data.model_dump())
        db.add(row)
        db.flush()
        return views(db, [row])[0]


@router.delete("/launch/builds/{build_id}", status_code=204, dependencies=write)
def remove(build_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        row = db.get(LaunchBuild, build_id, with_for_update=True)
        if row is None or row.author_id != user.id:
            raise HTTPException(404, detail={"code": "build_not_found"})
        db.delete(row)
    return Response(status_code=204)


@router.get("/staff/launch/builds")
def queue(request: Request, response: Response, db: Database) -> list[Build]:
    """All of them, or staff could not refuse one that the public sees.

    Those that wait come first, the longest wait on top.
    """
    response.headers["Cache-Control"] = "no-store"
    staff_user(request, db)
    waits = LaunchBuild.approved.is_(None)
    since = case((waits, LaunchBuild.created_at))
    return views(
        db,
        list(
            db.scalars(
                select(LaunchBuild).order_by(
                    waits.desc(), since, LaunchBuild.created_at.desc()
                )
            )
        ),
    )


@router.patch("/staff/launch/builds/{build_id}", status_code=204, dependencies=write)
def review(build_id: UUID, data: Review, request: Request, db: Database) -> Response:
    with db.begin():
        decide(db, staff_user(request, db).id, build_id, data)
    return Response(status_code=204)


def decide(db: Session, actor_id: UUID, build_id: UUID, data: Review) -> None:
    """Also used by the queue of reports. The caller holds the transaction."""
    row = db.get(LaunchBuild, build_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, detail={"code": "build_not_found"})
    before = state_of(row)
    if before != data.state:  # Someone else decided after this page was loaded.
        raise conflict("build_changed")
    now = database_time(db)  # Read first: a query would store half the change.
    bike = parts_of(db, [row.setup_id])[row.setup_id][0]
    row.approved, row.reason = data.approved, data.reason
    row.reviewed_by, row.reviewed_at = actor_id, now
    audit_change(
        db,
        actor_id,
        "build.review",
        subject_id=build_id,
        # The bike, not the name of the build: a customer wrote that one.
        target={"vi": bike.name_vi, "en": bike.name_en},
        changes={"state": [before, state_of(row)]},
        reason_ref=f"build:{now.isoformat()}" if data.reason else None,
    )
    kind: Kind = "build_approved" if data.approved else "build_refused"
    note(db, row.author_id, kind, build_id)
