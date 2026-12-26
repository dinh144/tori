from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, Select, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from tori.admin_audit import audit_change, product_names
from tori.auth import count_attempt, half_hour, require_origin
from tori.checkout import lock_login_user
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    Appointment,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    PickupSlot,
    Product,
    Review,
    ReviewChange,
    Shipment,
    Variant,
    removed,
)
from tori.order_access import account_deleted, customer
from tori.rates import database_time

router = APIRouter()
writes_per_half_hour = 20
PageSize = Annotated[int, Query(ge=1, le=50)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


def public_name(name: str | None) -> str | None:
    """A short name for everyone to read: no email address, no phone number."""
    if not name:
        return None
    if "@" in name or not name.isprintable() or sum(map(str.isdigit, name)) > 5:
        raise ValueError("Use a short name without an email address or phone number")
    return name


class ReviewText(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rating: int = Field(strict=True, ge=1, le=5)
    body: str = Field(min_length=1, max_length=2000, pattern=r"^[^\x00]*$")


class ReviewInput(ReviewText):
    display_name: Annotated[
        str | None, Field(max_length=40), AfterValidator(public_name)
    ] = None


class Submission(ReviewInput):
    line_id: UUID


class OwnReview(ReviewText):
    id: UUID
    display_name: str | None
    hidden: bool


class PublicReview(ReviewText):
    id: UUID
    display_name: str | None
    sample: bool
    created_at: datetime


class Rating(BaseModel):
    count: int
    average: float | None


class ReviewPage(BaseModel):
    # What buyers wrote. Samples are only counted, so nothing can average them in.
    real: Rating
    samples: int
    items: list[PublicReview]


class Purchase(BaseModel):
    line_id: UUID
    sku: str


def received_lines(slug: str, author: UUID) -> Select[OrderLine]:
    # Split shipments can deliver one unit before the rest of the same line.
    delivered = (
        exists()
        .where(
            Shipment.id == OrderUnit.shipment_id,
            Shipment.order_id == OrderLine.order_id,
            Shipment.store_id == OrderUnit.source_store_id,
            Shipment.status == "delivered",
            Shipment.delivered_at.is_not(None),
        )
        .correlate(OrderUnit, OrderLine)
    )
    collected = (
        exists()
        .where(
            Appointment.order_id == OrderLine.order_id,
            Appointment.state == "collected",
            PickupSlot.id == Appointment.slot_id,
            PickupSlot.store_id == OrderUnit.pickup_store_id,
            OrderHistory.order_id == Appointment.order_id,
            OrderHistory.operation == "collect",
        )
        .correlate(OrderUnit, OrderLine)
    )
    return (
        select(OrderLine)
        .join(Order)
        .outerjoin(OrderClaim, OrderClaim.order_id == Order.id)
        .join(Variant, Variant.id == OrderLine.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(
            Product.slug == slug,
            Product.lifecycle == "active",
            Order.state == "kept",
            func.coalesce(OrderClaim.user_id, Order.principal) == author,
            exists().where(
                OrderUnit.line_id == OrderLine.id, or_(delivered, collected)
            ),
        )
    )


@router.get("/me/products/{slug}/review-lines")
def purchases(slug: str, request: Request, db: Database) -> list[Purchase] | None:
    user = lock_login_user(request, db)
    if user is None:
        return None
    if user.role != "customer":
        return []
    author = user.id
    lines = (
        received_lines(slug, author)
        .where(
            ~exists().where(Review.line_id == OrderLine.id, Review.author_id == author)
        )
        .order_by(Order.deadline.desc(), OrderLine.id)
    )
    return [Purchase(line_id=line.id, sku=line.sku) for line in db.scalars(lines)]


@router.get("/products/{slug}/reviews")
def reviews(
    slug: str, db: Database, limit: PageSize = 10, offset: Offset = 0
) -> ReviewPage:
    product = db.scalar(
        select(Product.id).where(Product.slug == slug, Product.lifecycle == "active")
    )
    if product is None:
        raise HTTPException(404, "Product not found")
    shown = (Variant.product_id == product, Review.shown)
    count, average, samples = db.execute(
        select(
            func.count().filter(~Review.sample),
            func.avg(Review.rating).filter(~Review.sample),
            func.count().filter(Review.sample),
        )
        .select_from(Review)
        .join(OrderLine)
        .join(Variant)
        .where(*shown)
    ).one()
    rows = db.scalars(
        select(Review)
        .join(OrderLine)
        .join(Variant)
        .where(*shown)
        .order_by(Review.sample, Review.created_at.desc(), Review.id)
        .limit(limit)
        .offset(offset)
    )
    return ReviewPage(
        real=Rating(count=count, average=average),
        samples=samples,
        items=[PublicReview.model_validate(row, from_attributes=True) for row in rows],
    )


def count_write(db: Database, author: UUID) -> None:
    attempts = count_attempt(db, f"review:{author}", half_hour())
    if attempts > writes_per_half_hour:
        raise HTTPException(429, {"code": "review_limit"}, {"Retry-After": "1800"})


@router.post(
    "/products/{slug}/reviews", dependencies=[Depends(require_origin)], status_code=201
)
def publish(
    slug: str, data: Submission, request: Request, db: Database
) -> PublicReview:
    with db.begin():
        author = customer(request, db).id
        count_write(db, author)
        line = db.scalar(
            received_lines(slug, author)
            .where(OrderLine.id == data.line_id)
            .with_for_update(of=Order)
        )
        if line is None:
            raise HTTPException(404, detail={"code": "purchase_not_found"})
        saved = db.scalar(
            insert(Review)
            .values(author_id=author, **data.model_dump())
            .on_conflict_do_nothing(index_elements=[Review.line_id, Review.author_id])
            .returning(Review)
        )
        if saved is None:
            raise HTTPException(409, detail={"code": "already_reviewed"})
        return PublicReview.model_validate(saved, from_attributes=True)


def written_by(author: UUID) -> tuple[ColumnElement[bool], ...]:
    # A sample is the shop's, whoever's account it hangs on.
    return Review.author_id == author, ~Review.sample, Review.deleted_at.is_(None)


@router.get("/me/products/{slug}/reviews")
def own_reviews(slug: str, request: Request, db: Database) -> list[OwnReview]:
    user = lock_login_user(request, db)
    if user is None:
        return []
    rows = db.scalars(
        select(Review)
        .join(OrderLine)
        .join(Variant)
        .join(Product)
        .where(Product.slug == slug, *written_by(user.id))
        .order_by(Review.created_at.desc(), Review.id)
    )
    return [OwnReview.model_validate(row, from_attributes=True) for row in rows]


def own_review(db: Database, author: UUID, review_id: UUID) -> Review:
    review = db.scalar(
        select(Review)
        .where(Review.id == review_id, *written_by(author))
        .with_for_update()
    )
    if review is None:
        raise HTTPException(404, detail={"code": "review_not_found"})
    return review


@router.patch("/me/reviews/{review_id}", dependencies=[Depends(require_origin)])
def edit(
    review_id: UUID, data: ReviewInput, request: Request, db: Database
) -> OwnReview:
    with db.begin():
        author = customer(request, db).id
        count_write(db, author)
        review = own_review(db, author, review_id)
        # Else an administrator could restore words nobody has checked.
        if review.hidden:
            raise HTTPException(409, detail={"code": "review_hidden"})
        for field, value in data.model_dump().items():
            setattr(review, field, value)
        return OwnReview.model_validate(review, from_attributes=True)


@router.delete(
    "/me/reviews/{review_id}",
    dependencies=[Depends(require_origin)],
    status_code=204,
)
def take_back(review_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        review = own_review(db, customer(request, db).id, review_id)
        if db.scalar(select(exists().where(ReviewChange.review_id == review_id))):
            # The empty row keeps the log, and keeps the same purchase from posting
            # again what an administrator took down.
            review.body = "-"
            review.display_name = None
            review.hidden = True
            review.deleted_at = database_time(db)
        else:
            db.delete(review)
    return Response(status_code=204)


class ManagedReview(PublicReview):
    hidden: bool
    slug: str
    product: str


class ManagedPage(BaseModel):
    items: list[ManagedReview]
    more: bool


def managed(*filters: ColumnElement[bool]) -> Select[Review, str, str]:
    return (
        select(Review, Product.slug, OrderLine.name)
        .join(OrderLine, OrderLine.id == Review.line_id)
        .join(Variant, Variant.id == OrderLine.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(Review.deleted_at.is_(None), *filters)
        .order_by(Review.created_at.desc(), Review.id)
    )


def managed_reviews(
    db: Database, query: Select[Review, str, str]
) -> list[ManagedReview]:
    return [
        ManagedReview(
            **PublicReview.model_validate(row, from_attributes=True).model_dump(),
            hidden=not row.shown,
            slug=slug,
            product=product,
        )
        for row, slug, product in db.execute(query)
    ]


@router.get("/admin/reviews")
def manage_all(
    request: Request,
    db: Database,
    sample: bool | None = None,
    hidden: bool | None = None,
    limit: PageSize = 20,
    offset: Offset = 0,
) -> ManagedPage:
    staff_user(request, db, admin_only=True)
    filters = []
    if sample is not None:
        filters.append(Review.sample == sample)
    if hidden is not None:
        filters.append(Review.shown != hidden)
    rows = managed_reviews(db, managed(*filters).limit(limit + 1).offset(offset))
    return ManagedPage(items=rows[:limit], more=len(rows) > limit)


@router.get("/admin/products/{slug}/reviews")
def manage(slug: str, request: Request, db: Database) -> list[ManagedReview]:
    staff_user(request, db, admin_only=True)
    return managed_reviews(db, managed(Product.slug == slug))


class Visibility(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    hidden: bool = Field(strict=True)
    reason: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]*$")


@router.patch(
    "/admin/reviews/{review_id}",
    dependencies=[Depends(require_origin)],
    status_code=204,
)
def moderate(
    review_id: UUID, data: Visibility, request: Request, db: Database
) -> Response:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        review = db.get(Review, review_id, with_for_update=True)
        if review is None or review.deleted_at is not None:
            raise HTTPException(404, "Review not found")
        if review.shown == data.hidden:
            if review.sample:
                review.sample_shown = not data.hidden
            else:
                review.hidden = data.hidden
            change = ReviewChange(
                review_id=review_id,
                actor_id=actor.id,
                hidden=data.hidden,
                reason=removed
                if account_deleted(db, review.author_id)
                else data.reason,
            )
            db.add(change)
            db.flush()
            line = db.get_one(OrderLine, review.line_id)
            audit_change(
                db,
                actor.id,
                "review.moderate",
                subject_id=review_id,
                target=product_names(
                    db, db.get_one(Variant, line.variant_id).product_id
                ),
                changes={"hidden": [not data.hidden, data.hidden]},
                reason_ref=f"review:{change.id}",
            )
    return Response(status_code=204)
