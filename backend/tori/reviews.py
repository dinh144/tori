from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, Select, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.admin_audit import audit_change, product_names
from tori.auth import count_attempt, half_hour, require_origin
from tori.checkout import lock_login_user
from tori.db import Database, LongDatabase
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
    ReturnPhoto,
    Review,
    ReviewChange,
    Shipment,
    Variant,
    removed,
)
from tori.order_access import account_deleted, customer
from tori.product_photos import read_body
from tori.rates import database_time
from tori.return_photos import (
    PhotoReference,
    attach,
    finish_upload,
    new_upload,
    photo_ids,
    photo_response,
)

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
    # Every photo the review is to show; left out, an edit keeps them.
    photo_ids: list[UUID] | None = Field(default=None, max_length=3)


class Submission(ReviewInput):
    line_id: UUID


class OwnReview(ReviewText):
    id: UUID
    display_name: str | None
    hidden: bool
    photo_ids: list[UUID] = []
    reason: str | None = None


class PublicReview(ReviewText):
    id: UUID
    display_name: str | None
    sample: bool
    created_at: datetime
    photo_ids: list[UUID] = []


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


def photos_of(db: Database, rows: list[Review]) -> dict[UUID, list[UUID]]:
    ids = [row.id for row in rows]
    return photo_ids(db, ReturnPhoto.review_id, ReturnPhoto.review_id.in_(ids))


def set_photos(db: Database, review: Review, ids: list[UUID]) -> None:
    mine = ReturnPhoto.review_id == review.id
    had = set(db.scalars(select(ReturnPhoto.id).where(mine)))
    db.execute(delete(ReturnPhoto).where(mine, ReturnPhoto.id.not_in(ids)))
    attach(db, review.author_id, set(ids) - had, review_id=review.id)


def view[Shape: (PublicReview, OwnReview)](
    db: Database, shape: type[Shape], rows: list[Review]
) -> list[Shape]:
    photos = photos_of(db, rows)
    return [
        shape.model_validate(row, from_attributes=True).model_copy(
            update={"photo_ids": photos.get(row.id, [])}
        )
        for row in rows
    ]


@router.post("/review-photos", status_code=201, dependencies=[Depends(require_origin)])
async def upload(request: Request, db: LongDatabase) -> PhotoReference:
    def start() -> UUID:
        with db.begin():
            return new_upload(db, customer(request, db).id)

    # The row comes first, so that every attempt counts towards the limit.
    photo_id = await run_in_threadpool(start)
    content = await read_body(request)
    await run_in_threadpool(finish_upload, db, photo_id, content)
    return PhotoReference(id=photo_id)


def review_photo(db: Database, photo_id: UUID, *filters: Any) -> Response:
    return photo_response(
        db.scalar(
            select(ReturnPhoto.content)
            .join(Review, Review.id == ReturnPhoto.review_id)
            .where(ReturnPhoto.id == photo_id, *filters)
        )
    )


# Never cached: a hidden or deleted review takes its photos along at once.
@router.get("/review-photos/{photo_id}")
def public_photo(photo_id: UUID, db: Database) -> Response:
    return review_photo(db, photo_id, Review.shown, Review.deleted_at.is_(None))


@router.get("/me/review-photos/{photo_id}")
def own_photo(photo_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        author = customer(request, db).id
        return review_photo(db, photo_id, *written_by(author))


@router.get("/admin/review-photos/{photo_id}")
def moderated_photo(photo_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        staff_user(request, db, admin_only=True)
        return review_photo(db, photo_id)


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
        items=view(db, PublicReview, list(rows)),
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
            .values(author_id=author, **data.model_dump(exclude={"photo_ids"}))
            .on_conflict_do_nothing(index_elements=[Review.line_id, Review.author_id])
            .returning(Review)
        )
        if saved is None:
            raise HTTPException(409, detail={"code": "already_reviewed"})
        set_photos(db, saved, data.photo_ids or [])
        return view(db, PublicReview, [saved])[0]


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
    result = view(db, OwnReview, list(rows))
    for review in result:
        if review.hidden:
            last = last_change(db, review.id)
            review.reason = last.reason if last and last.for_author else None
    return result


def last_change(db: Session, review_id: UUID) -> ReviewChange | None:
    return db.scalars(
        select(ReviewChange)
        .where(ReviewChange.review_id == review_id)
        .order_by(ReviewChange.id.desc())
        .limit(1)
    ).first()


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
        for field, value in data.model_dump(exclude={"photo_ids"}).items():
            setattr(review, field, value)
        if data.photo_ids is not None:
            set_photos(db, review, data.photo_ids)
        return view(db, OwnReview, [review])[0]


@router.delete(
    "/me/reviews/{review_id}",
    dependencies=[Depends(require_origin)],
    status_code=204,
)
def take_back(review_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        review = own_review(db, customer(request, db).id, review_id)
        set_photos(db, review, [])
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
    found = db.execute(query).all()
    shown = view(db, PublicReview, [row for row, *_ in found])
    return [
        ManagedReview(
            **public.model_dump(), hidden=not row.shown, slug=slug, product=product
        )
        for public, (row, slug, product) in zip(shown, found, strict=True)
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
        set_visibility(db, staff_user(request, db, admin_only=True).id, review_id, data)
    return Response(status_code=204)


def set_visibility(
    db: Session, actor_id: UUID, review_id: UUID, data: Visibility
) -> None:
    """Also used by the queue of reports. The caller holds the transaction."""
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
            actor_id=actor_id,
            hidden=data.hidden,
            for_author=True,
            reason=removed if account_deleted(db, review.author_id) else data.reason,
        )
        db.add(change)
        db.flush()
        line = db.get_one(OrderLine, review.line_id)
        audit_change(
            db,
            actor_id,
            "review.moderate",
            subject_id=review_id,
            target=product_names(db, db.get_one(Variant, line.variant_id).product_id),
            changes={"hidden": [not data.hidden, data.hidden]},
            reason_ref=f"review:{change.id}",
        )
