"""The list behind the bell; `tori.notices` writes it."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update

from tori.auth import require_origin
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import Notice, PushSubscription
from tori.notices import kept
from tori.push import validate_push_endpoint, vapid_public_key
from tori.rates import database_time

router = APIRouter()


class NoticeView(BaseModel):
    id: UUID
    kind: str
    reference: UUID | None
    created_at: datetime
    read: bool


class Notices(BaseModel):
    unread: int
    items: list[NoticeView]


class Read(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[UUID] = Field(max_length=kept)


@router.get("/me/notices")
def notices(request: Request, response: Response, db: Database) -> Notices | None:
    """None for anybody without a bell: every page asks, so a guest gets no error."""
    response.headers["Cache-Control"] = "no-store"
    try:
        user = lock_login_user(request, db, lock=False)
    except HTTPException:  # The session ended.
        return None
    if user is None or user.role != "customer":
        return None
    items = [
        NoticeView(
            id=row.id,
            kind=row.kind,
            reference=row.reference,
            created_at=row.created_at,
            read=row.read_at is not None,
        )
        for row in db.scalars(
            select(Notice)
            .where(Notice.user_id == user.id)
            .order_by(Notice.created_at.desc(), Notice.id)
            .limit(kept)
        )
    ]
    return Notices(unread=sum(not one.read for one in items), items=items)


@router.post(
    "/me/notices/read", status_code=204, dependencies=[Depends(require_origin)]
)
def mark_read(data: Read, request: Request, db: Database) -> Response:
    """Only the ones the page showed: a newer one stays unread."""
    with db.begin():
        user = lock_login_user(request, db, lock=False)
        if user is None or user.role != "customer":
            raise HTTPException(401, detail={"code": "customer_session_required"})
        db.execute(
            update(Notice)
            .where(
                Notice.user_id == user.id,
                Notice.id.in_(data.ids),
                Notice.read_at.is_(None),
            )
            .values(read_at=database_time(db))
        )
    return Response(status_code=204)


# --- Web Push subscriptions ---


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=50)


class Subscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=600)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def supported_endpoint(cls, endpoint: str) -> str:
        validate_push_endpoint(endpoint)
        return endpoint


class PushStatus(BaseModel):
    supported: bool
    vapid_public_key: str
    subscribed: bool


@router.get("/me/push")
def push_status(request: Request, db: Database) -> PushStatus:
    key = vapid_public_key()
    try:
        user = lock_login_user(request, db, lock=False)
    except HTTPException:
        return PushStatus(supported=bool(key), vapid_public_key=key, subscribed=False)
    if user is None or user.role != "customer":
        return PushStatus(supported=bool(key), vapid_public_key=key, subscribed=False)
    has = db.scalar(
        select(PushSubscription.id).where(PushSubscription.user_id == user.id).limit(1)
    )
    return PushStatus(
        supported=bool(key), vapid_public_key=key, subscribed=has is not None
    )


@router.post(
    "/me/push/subscribe", status_code=204, dependencies=[Depends(require_origin)]
)
def subscribe(data: Subscribe, request: Request, db: Database) -> Response:
    with db.begin():
        user = lock_login_user(request, db, lock=False)
        if user is None or user.role != "customer":
            raise HTTPException(401, detail={"code": "customer_session_required"})
        # Replace an existing subscription at the same endpoint.
        db.execute(
            delete(PushSubscription).where(PushSubscription.endpoint == data.endpoint)
        )
        db.add(
            PushSubscription(
                id=uuid4(),
                user_id=user.id,
                endpoint=data.endpoint,
                p256dh=data.keys.p256dh,
                auth=data.keys.auth,
            )
        )
    return Response(status_code=204)


class Unsubscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=600)


@router.post(
    "/me/push/unsubscribe", status_code=204, dependencies=[Depends(require_origin)]
)
def unsubscribe(data: Unsubscribe, request: Request, db: Database) -> Response:
    with db.begin():
        user = lock_login_user(request, db, lock=False)
        if user is None or user.role != "customer":
            raise HTTPException(401, detail={"code": "customer_session_required"})
        db.execute(
            delete(PushSubscription).where(
                PushSubscription.user_id == user.id,
                PushSubscription.endpoint == data.endpoint,
            )
        )
    return Response(status_code=204)
