"""Buyers vote for what the shop should stock next."""

import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import delete, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.admin_audit import audit_change, changed, fields, named
from tori.auth import current_user, require_origin
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.journal import administrator
from tori.models import LaunchItem, LaunchVote, User
from tori.order_access import customer
from tori.product_photos import read_body, reencode, storage_root
from tori.rates import database_time

router = APIRouter()
admin = APIRouter(prefix="/admin/launch/items", dependencies=[Depends(administrator)])
write = [Depends(require_origin)]
Admin = Annotated[User, Depends(current_user)]
goal = 10
open_for = timedelta(days=7)
State = Literal["draft", "open", "ended", "stocked", "declined"]


def line(most: int) -> StringConstraints:
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=most, pattern=r"^[^\x00]*$"
    )


class Words(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_vi: Annotated[str, line(120)]
    name_en: Annotated[str, line(120)]
    intro_vi: Annotated[str, line(500)]
    intro_en: Annotated[str, line(500)]


class Closing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["stocked", "declined"]
    reason_vi: Annotated[str, line(500)] | None = None
    reason_en: Annotated[str, line(500)] | None = None

    @model_validator(mode="after")
    def reasons(self) -> Self:
        given = [self.reason_vi is not None, self.reason_en is not None]
        if given != [self.outcome == "declined"] * 2:
            raise ValueError("Give a reason in both languages only when declining")
        return self


class Item(Words):
    id: UUID
    state: State
    votes: int
    goal: int = goal
    photo_url: str | None
    closes_at: datetime | None
    reason_vi: str | None
    reason_en: str | None


class MyVotes(BaseModel):
    verified: bool
    items: list[UUID]


class Count(BaseModel):
    votes: int


def state_of(item: LaunchItem, now: datetime) -> State:
    if item.outcome is not None:
        return "stocked" if item.outcome == "stocked" else "declined"
    if item.closes_at is None:
        return "draft"
    return "open" if now < item.closes_at else "ended"


def count(db: Session, item_id: UUID) -> int:
    votes = select(func.count()).where(LaunchVote.item_id == item_id)
    return db.scalar(votes) or 0


def view(item: LaunchItem, votes: int, now: datetime) -> Item:
    return Item(
        **{name: getattr(item, name) for name in Words.model_fields},
        id=item.id,
        state=state_of(item, now),
        votes=votes,
        photo_url=f"/api/launch/photos/{item.photo_id}" if item.photo_id else None,
        closes_at=item.closes_at,
        reason_vi=item.reason_vi,
        reason_en=item.reason_en,
    )


def listed(db: Session, *, drafts: bool) -> list[Item]:
    now = database_time(db)
    rows = db.execute(
        select(LaunchItem, func.count(LaunchVote.user_id))
        .outerjoin(LaunchVote)
        .where(or_(literal(drafts), LaunchItem.closes_at.is_not(None)))
        .group_by(LaunchItem.id)
        .order_by(LaunchItem.created_at.desc(), LaunchItem.id)
    )
    found = [view(item, votes, now) for item, votes in rows]
    # What can still be voted for comes first.
    return found if drafts else sorted(found, key=lambda one: one.state != "open")


@router.get("/launch/items")
def items(db: Database) -> list[Item]:
    return listed(db, drafts=False)


@router.get("/me/launch-votes")
def my_votes(request: Request, db: Database) -> MyVotes | None:
    user = lock_login_user(request, db)
    if user is None or user.role != "customer":
        return None
    voted = select(LaunchVote.item_id).where(LaunchVote.user_id == user.id)
    return MyVotes(
        verified=user.email_verified_at is not None, items=list(db.scalars(voted))
    )


def ballot(db: Session, item_id: UUID, request: Request) -> User:
    """The buyer, once it is sure that the item stays open until their vote is stored."""
    user = customer(request, db)
    if user.email_verified_at is None:
        raise HTTPException(403, detail={"code": "email_unverified"})
    item = db.get(LaunchItem, item_id, with_for_update={"read": True})
    # The time after the wait for the lock, not that at the start.
    state = state_of(item, database_time(db)) if item else "draft"
    if state == "draft":
        raise HTTPException(404, detail={"code": "launch_item_not_found"})
    if state != "open":
        raise conflict("voting_closed")
    return user


@router.put("/launch/items/{item_id}/vote", dependencies=write)
def vote(item_id: UUID, request: Request, db: Database) -> Count:
    with db.begin():
        user = ballot(db, item_id, request)
        db.execute(
            insert(LaunchVote)
            .values(item_id=item_id, user_id=user.id)
            .on_conflict_do_nothing()
        )
        return Count(votes=count(db, item_id))


@router.delete("/launch/items/{item_id}/vote", dependencies=write)
def withdraw(item_id: UUID, request: Request, db: Database) -> Count:
    with db.begin():
        user = ballot(db, item_id, request)
        db.execute(
            delete(LaunchVote).where(
                LaunchVote.item_id == item_id, LaunchVote.user_id == user.id
            )
        )
        return Count(votes=count(db, item_id))


@router.get("/launch/photos/{photo_id}", response_model=None)
def photo(photo_id: UUID, request: Request, db: Database) -> FileResponse:
    item = db.scalar(select(LaunchItem).where(LaunchItem.photo_id == photo_id))
    public = item is not None and item.closes_at is not None
    visible = public
    if item is not None and not public:  # A draft: only an administrator may see it.
        user = lock_login_user(request, db)
        visible = user is not None and user.role == "admin"
    path = storage_root() / f"{photo_id}.jpg"
    if not visible or not path.is_file():
        raise HTTPException(404, "Photo not found")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=300" if public else "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def locked(db: Session, item_id: UUID) -> LaunchItem:
    item = db.get(LaunchItem, item_id, with_for_update=True)
    if item is None:
        raise HTTPException(404, detail={"code": "launch_item_not_found"})
    return item


@admin.get("")
def manage(db: Database) -> list[Item]:
    return listed(db, drafts=True)


@admin.post("", status_code=201, dependencies=write)
def create(data: Words, db: Database, user: Admin) -> Item:
    item = LaunchItem(id=uuid4(), **data.model_dump())
    db.add(item)
    audit_change(
        db,
        user.id,
        "launch.create",
        subject_id=item.id,
        target=named(item),
        changes=changed(
            None, fields(item, "name_vi", "name_en", "intro_vi", "intro_en")
        ),
    )
    db.commit()
    return view(item, 0, database_time(db))


@admin.post("/{item_id}/open", dependencies=write)
def open_voting(item_id: UUID, db: Database, user: Admin) -> Item:
    item = locked(db, item_id)
    if item.closes_at is not None:
        raise conflict("launch_item_changed")
    now = database_time(db)
    item.opened_at, item.closes_at = now, now + open_for
    audit_change(
        db,
        user.id,
        "launch.open",
        subject_id=item.id,
        target=named(item),
        changes=changed(None, fields(item, "closes_at")),
    )
    db.commit()
    return view(item, count(db, item_id), now)


@admin.post("/{item_id}/close", dependencies=write)
def close_voting(item_id: UUID, data: Closing, db: Database, user: Admin) -> Item:
    item = locked(db, item_id)
    if item.closes_at is None or item.outcome is not None:
        raise conflict("launch_item_changed")
    for name, value in data.model_dump().items():
        setattr(item, name, value)
    audit_change(
        db,
        user.id,
        "launch.close",
        subject_id=item.id,
        target=named(item),
        changes=changed(
            None,
            {
                "outcome": item.outcome,
                # Shown to everyone on the voting page.
                "reason": {"vi": data.reason_vi, "en": data.reason_en}
                if data.reason_vi
                else None,
            },
        ),
    )
    db.commit()
    return view(item, count(db, item_id), database_time(db))


def store_photo(db: Session, item_id: UUID, user_id: UUID, content: bytes) -> Item:
    root, photo_id = storage_root(), uuid4()
    try:
        with TemporaryDirectory(dir=root) as temporary:
            made = Path(temporary) / f"{photo_id}.jpg"
            reencode(content, made)
            item = locked(db, item_id)
            if item.outcome is not None:
                raise conflict("launch_item_changed")
            earlier, item.photo_id = item.photo_id, photo_id
            audit_change(
                db, user_id, "launch.photo", subject_id=item_id, target=named(item)
            )
            db.flush()
            # The file comes first: a photo without a row harms nobody.
            os.link(made, root / made.name)
            db.commit()
        if earlier is not None:
            (root / f"{earlier}.jpg").unlink(missing_ok=True)
    except OSError as error:
        raise HTTPException(503, "Product photo storage unavailable") from error
    return view(item, count(db, item_id), database_time(db))


@admin.put("/{item_id}/photo", dependencies=write)
async def upload(item_id: UUID, request: Request, db: Database, user: Admin) -> Item:
    content = await read_body(request)
    return await run_in_threadpool(store_photo, db, item_id, user.id, content)


router.include_router(admin)
