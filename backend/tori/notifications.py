"""The list behind the bell; `tori.notices` writes it."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from tori.auth import require_origin, session_cookie, token_hash
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import Notice, PushSubscription
from tori.models import Session as LoginSession
from tori.notices import kept, push_kinds
from tori.push import (
    max_subscriptions,
    push_order,
    validate_push_endpoint,
    vapid_public_key,
)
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
        user = None
    if user is None or user.role == "customer":
        response.headers["X-Tori-Shop-Sound"] = "on"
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
        return str(validate_push_endpoint(endpoint))


class PushStatus(BaseModel):
    supported: bool
    vapid_public_key: str
    subscribed: bool


@router.get("/me/push")
def push_status(request: Request, response: Response, db: Database) -> PushStatus:
    response.headers["Cache-Control"] = "no-store"
    key = vapid_public_key()
    try:
        _, session_id = push_session(request, db, lock=False)
    except HTTPException:
        return PushStatus(supported=bool(key), vapid_public_key=key, subscribed=False)
    has = db.scalar(
        select(PushSubscription.id).where(PushSubscription.session_id == session_id)
    )
    return PushStatus(
        supported=bool(key),
        vapid_public_key=key,
        subscribed=bool(key) and has is not None,
    )


def push_session(request: Request, db: Database, *, lock: bool) -> tuple[UUID, UUID]:
    user = lock_login_user(request, db, lock=lock)
    token = request.cookies.get(session_cookie)
    if user is not None and user.role == "customer" and token:
        found = select(LoginSession.id).where(
            LoginSession.token_hash == token_hash(token),
            LoginSession.expires_at > func.clock_timestamp(),
        )
        session_id = db.scalar(
            found.with_for_update(read=True, key_share=True) if lock else found
        )
        if session_id is not None:
            return user.id, session_id
    raise HTTPException(401, detail={"code": "customer_session_required"})


@router.post(
    "/me/push/subscribe", status_code=204, dependencies=[Depends(require_origin)]
)
def subscribe(data: Subscribe, request: Request, db: Database) -> Response:
    with db.begin():
        user_id, session_id = push_session(request, db, lock=True)
        if not vapid_public_key():
            raise HTTPException(409, detail={"code": "push_unavailable"})
        db.execute(
            delete(PushSubscription).where(
                or_(
                    PushSubscription.user_id == user_id,
                    PushSubscription.endpoint == data.endpoint,
                ),
                PushSubscription.session_id.in_(
                    select(LoginSession.id).where(
                        LoginSession.expires_at <= func.clock_timestamp(),
                    )
                ),
            )
        )
        others = db.scalar(
            select(func.count())
            .select_from(PushSubscription)
            .where(
                PushSubscription.user_id == user_id,
                PushSubscription.session_id != session_id,
            )
        )
        if others is not None and others >= max_subscriptions:
            raise HTTPException(409, detail={"code": "push_device_limit"})
        subscription_id = uuid4()
        written = db.scalar(
            insert(PushSubscription)
            .values(
                id=subscription_id,
                user_id=user_id,
                session_id=session_id,
                endpoint=data.endpoint,
                p256dh=data.keys.p256dh,
                auth=data.keys.auth,
            )
            .on_conflict_do_update(
                index_elements=[PushSubscription.endpoint],
                set_={
                    "id": case(
                        (
                            (PushSubscription.p256dh == data.keys.p256dh)
                            & (PushSubscription.auth == data.keys.auth),
                            PushSubscription.id,
                        ),
                        else_=subscription_id,
                    ),
                    "p256dh": data.keys.p256dh,
                    "auth": data.keys.auth,
                },
                where=PushSubscription.session_id == session_id,
            )
            .returning(PushSubscription.id)
        )
        if written is None:
            raise HTTPException(409, detail={"code": "push_endpoint_in_use"})
        db.execute(
            delete(PushSubscription).where(
                PushSubscription.session_id == session_id,
                PushSubscription.id != written,
            )
        )
    return Response(status_code=204)


@router.post(
    "/me/push/unsubscribe", status_code=204, dependencies=[Depends(require_origin)]
)
def unsubscribe(request: Request, db: Database) -> Response:
    with db.begin():
        _, session_id = push_session(request, db, lock=True)
        db.execute(
            delete(PushSubscription).where(PushSubscription.session_id == session_id)
        )
    return Response(status_code=204)


class PushMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subscription_id: UUID
    notice_id: UUID


@router.post("/me/push/message", dependencies=[Depends(require_origin)])
def push_message(
    data: PushMessage, request: Request, response: Response, db: Database
) -> dict[str, str]:
    from tori.account_mail import order_locale

    user_id, session_id = push_session(request, db, lock=False)
    subscription = db.get(PushSubscription, data.subscription_id)
    notice = db.get(Notice, data.notice_id)
    if (
        not vapid_public_key()
        or subscription is None
        or subscription.session_id != session_id
        or subscription.user_id != user_id
        or notice is None
        or notice.kind not in push_kinds
        or notice.user_id != user_id
        or (order := push_order(db, notice.reference, user_id)) is None
    ):
        raise HTTPException(404, detail={"code": "push_message_not_found"})
    response.headers["Cache-Control"] = "no-store"
    return {
        "kind": notice.kind,
        "order_id": str(order.id),
        "order_code": str(order.id)[:8].upper(),
        "locale": order_locale(order),
    }
