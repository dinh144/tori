"""The list behind the bell; `tori.notices` writes it."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from tori.auth import require_origin
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import Notice
from tori.notices import kept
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
