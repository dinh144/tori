from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import ColumnElement, Engine, delete, func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.account_export import linked_orders
from tori.account_security import require_recent_sign_in
from tori.aftercare import lock_fulfilments, received_units
from tori.auth import count_attempt
from tori.checkout import conflict, lock_login_user
from tori.db import Database, LongDatabase
from tori.fulfilment import mutation, owner_order, staff_user
from tori.models import (
    Order,
    OrderClaim,
    OrderUnit,
    ReturnClaim,
    ReturnPhoto,
    WarrantyRequest,
)
from tori.order_access import lock_photo_limit
from tori.orders import lock_units
from tori.product_photos import read_body, reencode
from tori.rates import database_time
from tori.staff_desk import claim_scope, warranty_scope

router = APIRouter()
# Per person in `kept_for`, files that could not be read included.
max_uploads = 20
# There is one decoder: nobody may keep it busy with a loop. A request takes 3 photos.
uploads_per_minute = 6
# A photo that no request uses is removed after this time.
kept_for = timedelta(hours=24)


class PhotoReference(BaseModel):
    id: UUID


def start_upload(db: Session, order_id: UUID, request: Request) -> UUID:
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        shipments, _ = lock_fulfilments(db, order)
        units = [
            unit for unit, _ in lock_units(db, order) if unit.disposition == "active"
        ]
        if order.state != "kept" or not received_units(db, order, shipments, units):
            raise conflict("units_not_returnable")
        claim = db.get(OrderClaim, order.id)
        owner_id = claim.user_id if claim is not None else order.principal
        photo = ReturnPhoto(
            order_id=order.id, owner_id=owner_id, created_at=count_upload(db, owner_id)
        )
        db.add(photo)
        db.flush()
        return photo.id


def count_upload(db: Session, owner_id: UUID) -> datetime:
    """Every photo of a person counts, for returns, warranty and trade-ins alike."""
    # The caller may hold one order, but the limit covers all of the person.
    lock_photo_limit(db, owner_id)
    now = database_time(db)
    recent = db.scalar(
        select(func.count())
        .select_from(ReturnPhoto)
        .where(
            ReturnPhoto.owner_id == owner_id,
            ReturnPhoto.created_at > now - kept_for,
        )
    )
    if (recent or 0) >= max_uploads:
        raise HTTPException(
            429, {"code": "photo_limit"}, {"Retry-After": str(24 * 60 * 60)}
        )
    minute = now.replace(second=0, microsecond=0)
    if count_attempt(db, f"photo:{owner_id}", minute) > uploads_per_minute:
        raise HTTPException(429, {"code": "photo_rate"}, {"Retry-After": "60"})
    return now


def new_upload(db: Session, owner_id: UUID) -> UUID:
    """A photo of no order yet: of a trade-in, a review or a chat message."""
    photo = ReturnPhoto(
        order_id=None, owner_id=owner_id, created_at=count_upload(db, owner_id)
    )
    db.add(photo)
    db.flush()
    return photo.id


def attach(db: Session, owner_id: UUID, ids: set[UUID], **subject: Any) -> None:
    """Give photos that nothing uses yet to a review or a chat message."""
    if not ids:
        return
    photos = db.scalars(
        select(ReturnPhoto)
        .where(
            ReturnPhoto.id.in_(ids),
            ReturnPhoto.owner_id == owner_id,
            ReturnPhoto.order_id.is_(None),
            ReturnPhoto.trade_in_id.is_(None),
            ReturnPhoto.review_id.is_(None),
            ReturnPhoto.thread_id.is_(None),
            ReturnPhoto.content.is_not(None),
        )
        .order_by(ReturnPhoto.id)
        .with_for_update()
    ).all()
    if len(photos) != len(ids):
        raise conflict("photos_unavailable")
    for photo in photos:
        for field, value in subject.items():
            setattr(photo, field, value)


def photo_ids(
    db: Session, column: Any, *filters: ColumnElement[bool]
) -> dict[Any, list[UUID]]:
    """The photos of several reviews or messages, in the order they were chosen."""
    found: dict[Any, list[UUID]] = defaultdict(list)
    for subject, photo in db.execute(
        select(column, ReturnPhoto.id)
        .where(*filters)
        .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
    ):
        found[subject].append(photo)
    return found


def finish_upload(db: Session, photo_id: UUID, content: bytes) -> None:
    try:
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "photo.jpg"
            reencode(content, output)
            stored = output.read_bytes()
    except (HTTPException, OSError) as error:
        if isinstance(error, HTTPException) and error.status_code != 503:
            raise
        # The shop's own trouble does not use up the customer's limit.
        with db.begin():
            db.execute(delete(ReturnPhoto).where(ReturnPhoto.id == photo_id))
        raise HTTPException(503, detail={"code": "photo_busy"}) from error
    with db.begin():
        db.get_one(ReturnPhoto, photo_id, with_for_update=True).content = stored


@router.post("/orders/{order_id}/return-photos", status_code=201, dependencies=mutation)
async def upload(order_id: UUID, request: Request, db: LongDatabase) -> PhotoReference:
    # The row comes first, so that every attempt counts towards the limit.
    photo_id = await run_in_threadpool(start_upload, db, order_id, request)
    content = await read_body(request)
    await run_in_threadpool(finish_upload, db, photo_id, content)
    return PhotoReference(id=photo_id)


def photo_response(content: bytes | None) -> Response:
    if content is None:
        raise HTTPException(404, detail={"code": "photo_not_found"})
    return Response(
        content,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/orders/{order_id}/return-photos/{photo_id}")
def customer_photo(
    order_id: UUID, photo_id: UUID, request: Request, db: Database
) -> Response:
    with db.begin():
        user = lock_login_user(request, db)
        try:
            owner_order(db, order_id, request, allow_grant=True)
        except HTTPException:
            # A guest order under the proven address: as in the export, only right
            # after a sign-in, not from any session left open.
            if not (
                user is not None
                and user.role == "customer"
                and db.scalar(linked_orders(user).where(Order.id == order_id))
            ):
                raise
            require_recent_sign_in(request, db)
        return photo_response(
            db.scalar(
                select(ReturnPhoto.content).where(
                    ReturnPhoto.id == photo_id, ReturnPhoto.order_id == order_id
                )
            )
        )


@router.get("/admin/orders/{order_id}/return-photos/{photo_id}")
def staff_photo(
    order_id: UUID, photo_id: UUID, request: Request, db: Database
) -> Response:
    with db.begin():
        actor = staff_user(request, db)
        claims = select(ReturnClaim.id).join(OrderUnit)
        warranties = select(WarrantyRequest.id).join(OrderUnit)
        if actor.store_id is not None:
            claims = claims.where(claim_scope(actor.store_id))
            warranties = warranties.where(warranty_scope(actor.store_id))
        return photo_response(
            db.scalar(
                select(ReturnPhoto.content).where(
                    ReturnPhoto.id == photo_id,
                    ReturnPhoto.order_id == order_id,
                    or_(
                        ReturnPhoto.claim_id.in_(claims),
                        ReturnPhoto.warranty_id.in_(warranties),
                    ),
                )
            )
        )


def drop_left_photos(engine: Engine) -> None:
    with Session(engine) as db, db.begin():
        db.execute(
            delete(ReturnPhoto).where(
                ReturnPhoto.claim_id.is_(None),
                ReturnPhoto.trade_in_id.is_(None),
                ReturnPhoto.warranty_id.is_(None),
                ReturnPhoto.review_id.is_(None),
                ReturnPhoto.thread_id.is_(None),
                ReturnPhoto.created_at < func.clock_timestamp() - kept_for,
            )
        )
