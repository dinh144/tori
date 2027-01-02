from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, and_, cast, func, or_, select, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement
from starlette.concurrency import run_in_threadpool

from tori.account_export import linked_orders
from tori.account_mail import notify_account, order_locale, queue_proof
from tori.account_security import require_recent_sign_in
from tori.admin_audit import AuditField, audit_change, changed
from tori.auth import count_attempt, require_origin, token_hash
from tori.checkout import lock_login_user
from tori.db import Database, LongDatabase
from tori.fulfilment import order_cancelled
from tori.models import (
    Order,
    OrderAccessGrant,
    OrderClaim,
    ReturnPhoto,
    SupportHours,
    SupportMessage,
    SupportThread,
    User,
)
from tori.order_access import grant_cookie
from tori.product_photos import read_body
from tori.rates import database_time, local_time
from tori.return_photos import (
    PhotoReference,
    attach,
    finish_upload,
    new_upload,
    photo_ids,
    photo_response,
)
from tori.staff_desk import StoreId, order_scope

router = APIRouter(prefix="/support")
mutation = [Depends(require_origin)]
max_open_threads = 3
# In ten minutes: a line every twenty seconds is still a person.
max_messages = 30
inbox_size = 50


class Send(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    body: str = Field(max_length=2000, pattern=r"^[^\x00]*$")
    photo_ids: list[UUID] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def something(self) -> "Send":
        if not self.body and not self.photo_ids:
            raise ValueError("Write a message or add a photo")
        return self


class Start(Send):
    order_id: UUID | None = None


class Thread(BaseModel):
    position: int | None = None
    id: UUID
    created_at: datetime
    assigned: bool
    closed: bool
    # Only for the desk, and only when its store may open the order.
    customer_name: str | None = None
    order_id: UUID | None = None
    # An account's chat names no order: this one is the newest its desk may open.
    newest_order: bool = False
    preview: str | None = None


class Inbox(BaseModel):
    open: bool
    next_open: datetime | None
    role: str
    order_id: UUID | None
    threads: list[Thread]


class Message(BaseModel):
    seq: int
    staff: bool
    body: str
    sent_at: datetime
    photo_ids: list[UUID] = []


class History(BaseModel):
    thread: Thread
    messages: list[Message]


@dataclass
class Actor:
    id: UUID
    role: str
    store_id: int | None = None

    @property
    def operator(self) -> bool:
        return self.role in ("staff", "admin")

    def owns(self, db: Session, thread: SupportThread) -> bool:
        if self.role == "guest":
            return self.id == thread.order_id
        if thread.order_id is None:
            return self.id == thread.customer_id
        claim = db.get(OrderClaim, thread.order_id)
        return claim is not None and claim.user_id == self.id


def actor(request: Request, db: Database) -> Actor:
    user = lock_login_user(request, db)
    if user:
        return Actor(user.id, user.role, user.store_id)
    token = request.cookies.get(grant_cookie)
    if token:
        grant = db.scalar(
            select(OrderAccessGrant)
            .where(OrderAccessGrant.token_hash == token_hash(token))
            .with_for_update()
        )
        if grant and grant.expires_at > database_time(db):
            return Actor(grant.order_id, "guest")
    raise HTTPException(401, "session_required")


Principal = Annotated[Actor, Depends(actor)]


def in_store(store_id: StoreId) -> ColumnElement[bool]:
    """A guest's chat is about an order, so only the stores of that order read it."""
    return or_(
        SupportThread.order_id.is_(None),
        SupportThread.order_id.in_(select(Order.id).where(order_scope(store_id))),
    )


# Staff who moved to another store leave the chats they can no longer read.
helping = and_(
    User.id == SupportThread.claimant_id,
    User.active,
    or_(User.role == "admin", (User.role == "staff") & in_store(User.store_id)),
)


def assigned(db: Session, thread: SupportThread) -> UUID | None:
    return db.scalar(
        select(User.id)
        .join(SupportThread, helping)
        .where(SupportThread.id == thread.id)
    )


def view(db: Session, thread: SupportThread) -> Thread:
    return Thread(
        id=thread.id,
        created_at=thread.created_at,
        assigned=assigned(db, thread) is not None,
        closed=thread.closed,
    )


def locked(db: Session, thread_id: UUID) -> SupportThread:
    thread = db.get(
        SupportThread, thread_id, with_for_update=True, populate_existing=True
    )
    if not thread:
        raise HTTPException(404, "thread_missing")
    return thread


def participant(db: Session, thread_id: UUID, person: Actor) -> SupportThread:
    thread = locked(db, thread_id)
    if not (
        person.operator
        and assigned(db, thread) == person.id
        or not person.operator
        and person.owns(db, thread)
    ):
        raise HTTPException(404, "thread_missing")
    return thread


def require_bot_allowed(db: Session, customer_id: UUID, thread_id: UUID) -> None:
    """Check before generating a linked reply in the same transaction."""
    thread = participant(db, thread_id, Actor(customer_id, "customer"))
    if thread.closed or assigned(db, thread):
        raise HTTPException(409, "bot_paused")


def desk_contacts(
    db: Session, person: Actor, threads: list[SupportThread]
) -> dict[UUID, tuple[str | None, UUID | None]]:
    """Per thread the name and number of its order, else of the customer's newest one.

    An order that was never paid or was cancelled counts only when no other is left.
    """
    if not person.operator:
        return {}
    unpaid = or_(
        Order.state == "closed",
        (Order.state == "pending") & (Order.deadline <= func.clock_timestamp()),
    )
    placed_at = cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
    query = (
        select(
            SupportThread.id,
            Order.snapshot["contact"]["name"].astext,
            Order.id,
        )
        .select_from(Order)
        .outerjoin(OrderClaim)
        .join(
            SupportThread,
            or_(
                SupportThread.order_id == Order.id,
                SupportThread.customer_id
                == func.coalesce(OrderClaim.user_id, Order.principal),
            ),
        )
        .where(SupportThread.id.in_([thread.id for thread in threads]))
        .distinct(SupportThread.id)
        .order_by(
            SupportThread.id,
            or_(unpaid, order_cancelled()),
            placed_at.desc().nulls_last(),
            Order.id,
        )
    )
    if person.store_id is not None:
        query = query.where(order_scope(person.store_id))
    return {thread: (name, order) for thread, name, order in db.execute(query)}


@router.get("/threads")
def inbox(person: Principal, db: Database) -> Inbox:
    readable = true() if person.store_id is None else in_store(person.store_id)
    waiting = (
        select(
            SupportThread.id,
            func.row_number()
            .over(order_by=(SupportThread.created_at, SupportThread.id))
            .label("position"),
        )
        .outerjoin(User, helping)
        .where(~SupportThread.closed, User.id.is_(None), readable)
        .subquery()
    )
    query = (
        select(SupportThread, waiting.c.position, User.id)
        .outerjoin(waiting, waiting.c.id == SupportThread.id)
        .outerjoin(User, helping)
    )
    if person.operator:
        # The queue moves up as chats are claimed, so the first ones are enough.
        query = query.where(
            ~SupportThread.closed,
            or_(waiting.c.position <= inbox_size, User.id == person.id),
        )
    else:
        if person.role == "guest":
            query = query.where(SupportThread.order_id == person.id)
        else:
            claimed = select(OrderClaim.order_id).where(OrderClaim.user_id == person.id)
            query = query.where(
                (SupportThread.customer_id == person.id)
                | SupportThread.order_id.in_(claimed)
            )
        query = query.order_by(
            SupportThread.closed, SupportThread.created_at.desc()
        ).limit(inbox_size)
    rows = db.execute(query).all()
    contacts = desk_contacts(db, person, [row for row, *_ in rows])
    waiting_ids = [
        row.id
        for row, position, _ in rows
        if person.operator
        and position is not None
        and (row.order_id is None or row.id in contacts or person.role == "admin")
    ]
    previews = (
        {
            thread_id: preview
            for thread_id, preview in db.execute(
                select(
                    SupportMessage.thread_id, func.left(SupportMessage.body, 160)
                ).where(
                    SupportMessage.thread_id.in_(waiting_ids), SupportMessage.seq == 1
                )
            )
        }
        if waiting_ids
        else {}
    )
    items = [
        Thread(
            id=row.id,
            created_at=row.created_at,
            assigned=helper is not None,
            closed=row.closed,
            position=position,
            customer_name=contacts.get(row.id, (None, None))[0],
            order_id=contacts.get(row.id, (None, None))[1],
            newest_order=row.id in contacts and row.order_id is None,
            preview=previews.get(row.id),
        )
        for row, position, helper in rows
    ]
    items.sort(key=lambda item: (item.created_at, item.id))
    opened, upcoming = availability(
        schedule(db), database_time(db).astimezone(local_time)
    )
    return Inbox(
        role=person.role,
        order_id=person.id if person.role == "guest" else None,
        threads=items,
        open=opened,
        next_open=upcoming,
    )


def mail_reply(db: Session, thread: SupportThread) -> None:
    claim = db.get(OrderClaim, thread.order_id) if thread.order_id else None
    owner = claim.user_id if claim else thread.customer_id
    if owner is not None:
        return notify_account(db, "support_reply", db.get_one(User, owner))
    order = db.get_one(Order, thread.order_id)
    contact = order.snapshot.get("contact")
    email = contact.get("email") if isinstance(contact, dict) else None
    if isinstance(email, str) and email:
        # A guest opens the chat through the order. No order_id: see notify_account.
        queue_proof(
            db,
            "support_reply",
            email,
            locale=order_locale(order),
            path=f"/orders/{order.id}",
        )


def append(db: Session, thread: SupportThread, person: Actor, data: Send) -> Thread:
    prior = db.scalar(
        select(SupportMessage).where(
            SupportMessage.thread_id == thread.id,
            SupportMessage.sender_id == person.id,
            SupportMessage.client_id == data.client_id,
        )
    )
    if prior:
        sent = db.scalars(
            select(ReturnPhoto.id).where(
                ReturnPhoto.thread_id == thread.id,
                ReturnPhoto.message_seq == prior.seq,
            )
        )
        if prior.body != data.body or set(sent) != set(data.photo_ids):
            raise HTTPException(409, "message_changed")
    else:
        if thread.closed:
            raise HTTPException(409, "thread_closed")
        if not person.operator:
            now = database_time(db)
            window = now.replace(minute=now.minute // 10 * 10, second=0, microsecond=0)
            if count_attempt(db, f"support:{person.id}", window) > max_messages:
                raise HTTPException(429, "too_many_messages", {"Retry-After": "600"})
        last = db.scalar(
            select(SupportMessage)
            .where(SupportMessage.thread_id == thread.id)
            .order_by(SupportMessage.seq.desc())
            .limit(1)
        )
        seq = (last.seq if last else 0) + 1
        db.add(
            SupportMessage(
                thread_id=thread.id,
                seq=seq,
                sender_id=person.id,
                staff=person.operator,
                client_id=data.client_id,
                body=data.body,
            )
        )
        if data.photo_ids:
            db.flush()
            attach(
                db,
                photo_owner(db, person),
                set(data.photo_ids),
                thread_id=thread.id,
                message_seq=seq,
            )
        if person.operator:
            audit_change(db, person.id, "support.reply", subject_id=thread.id)
            # One mail per answer: the next waits until the customer has written again.
            if last is not None and not last.staff:
                mail_reply(db, thread)
    result = view(db, thread)
    db.commit()
    return result


@router.post("/threads", dependencies=mutation)
def start(person: Principal, data: Start, db: Database) -> Thread:
    order = person.id if person.role == "guest" else None
    if person.operator or data.order_id != order:
        raise HTTPException(403, "customer_required")
    customer = None if order else person.id
    # The owner or grant is locked. Different grants for one order can race.
    if order:
        db.execute(select(func.pg_advisory_xact_lock(15022, func.hashtext(str(order)))))
    thread = db.scalar(
        select(SupportThread)
        .filter_by(customer_id=customer, order_id=order, first_id=data.client_id)
        .with_for_update()
    )
    if not thread:
        held = db.scalar(
            select(func.count())
            .select_from(SupportThread)
            .filter_by(customer_id=customer, order_id=order, closed=False)
        )
        if (held or 0) >= max_open_threads:
            raise HTTPException(409, "too_many_threads")
        thread = SupportThread(
            customer_id=customer, order_id=order, first_id=data.client_id
        )
        db.add(thread)
        db.flush()
    return append(db, thread, person, data)


@router.get("/threads/{thread_id}/messages")
def messages(
    thread_id: UUID,
    person: Principal,
    db: Database,
    after: int = Query(0, ge=0, le=2147483647),
) -> History:
    thread = participant(db, thread_id, person)
    rows = db.scalars(
        select(SupportMessage)
        .where(SupportMessage.thread_id == thread_id, SupportMessage.seq > after)
        .order_by(SupportMessage.seq)
        .limit(100)
    )
    found = [Message.model_validate(row, from_attributes=True) for row in rows]
    photos = photo_ids(
        db,
        ReturnPhoto.message_seq,
        ReturnPhoto.thread_id == thread_id,
        ReturnPhoto.message_seq.in_([message.seq for message in found]),
    )
    for message in found:
        message.photo_ids = photos.get(message.seq, [])
    return History(thread=view(db, thread), messages=found)


def photo_owner(db: Session, person: Actor) -> UUID:
    """A guest is known by their order; photos count and are kept per person."""
    if person.role != "guest":
        return person.id
    claim = db.get(OrderClaim, person.id)
    return claim.user_id if claim else db.get_one(Order, person.id).principal


@router.post("/photos", status_code=201, dependencies=mutation)
async def upload(request: Request, db: LongDatabase) -> PhotoReference:
    def start() -> UUID:
        with db.begin():
            person = actor(request, db)
            if person.role not in ("guest", "customer", "staff", "admin"):
                raise HTTPException(403, "customer_required")
            return new_upload(db, photo_owner(db, person))

    # The row comes first, so that every attempt counts towards the limit.
    photo_id = await run_in_threadpool(start)
    content = await read_body(request)
    await run_in_threadpool(finish_upload, db, photo_id, content)
    return PhotoReference(id=photo_id)


@router.get("/threads/{thread_id}/photos/{photo_id}")
def photo(thread_id: UUID, photo_id: UUID, request: Request, db: Database) -> Response:
    person = actor(request, db)
    try:
        participant(db, thread_id, person)
    except HTTPException:
        # A guest order's chat under the proven address: as in the export, only right
        # after a sign-in.
        user = db.get(User, person.id) if person.role == "customer" else None
        order_id = db.scalar(
            select(SupportThread.order_id).where(SupportThread.id == thread_id)
        )
        if not (user and db.scalar(linked_orders(user).where(Order.id == order_id))):
            raise
        require_recent_sign_in(request, db)
    return photo_response(
        db.scalar(
            select(ReturnPhoto.content).where(
                ReturnPhoto.id == photo_id, ReturnPhoto.thread_id == thread_id
            )
        )
    )


@router.post("/threads/{thread_id}/messages", dependencies=mutation)
def send(thread_id: UUID, person: Principal, data: Send, db: Database) -> Thread:
    return append(db, participant(db, thread_id, person), person, data)


@router.post("/threads/{thread_id}/close", dependencies=mutation)
def close(thread_id: UUID, person: Principal, db: Database) -> Thread:
    thread = participant(db, thread_id, person)
    if person.operator and not thread.closed:
        audit_change(
            db,
            person.id,
            "support.close",
            subject_id=thread.id,
            changes={"closed": [False, True]},
        )
    thread.closed = True
    result = view(db, thread)
    db.commit()
    return result


@router.post("/threads/{thread_id}/claim", dependencies=mutation)
def claim(thread_id: UUID, person: Principal, db: Database) -> Thread:
    if not person.operator:
        raise HTTPException(403, "staff_required")
    thread = locked(db, thread_id)
    if person.store_id is not None and not db.scalar(
        select(SupportThread.id).where(
            SupportThread.id == thread_id, in_store(person.store_id)
        )
    ):
        raise HTTPException(404, "thread_missing")
    if thread.closed or assigned(db, thread) not in (None, person.id):
        raise HTTPException(409, "unavailable")
    if thread.claimant_id != person.id:
        audit_change(db, person.id, "support.claim", subject_id=thread.id)
    thread.claimant_id = person.id
    result = view(db, thread)
    db.commit()
    return result


@router.post("/threads/{thread_id}/release", dependencies=mutation)
def release(thread_id: UUID, person: Principal, db: Database) -> Thread:
    if not person.operator:
        raise HTTPException(403, "staff_required")
    thread = participant(db, thread_id, person)
    if thread.closed:
        raise HTTPException(409, "unavailable")
    thread.claimant_id = None
    audit_change(db, person.id, "support.release", subject_id=thread.id)
    result = view(db, thread)
    db.commit()
    return result


Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class Shift(BaseModel, extra="forbid"):
    start: Clock
    end: Clock

    @model_validator(mode="after")
    def ordered(self) -> "Shift":
        if self.start >= self.end:
            raise ValueError("Invalid interval")
        return self


weekdays: tuple[AuditField, ...] = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


class Hours(BaseModel, extra="forbid"):
    revision: int = Field(ge=0)
    week: list[Shift | None] = Field(min_length=7, max_length=7)
    holidays: dict[date, Shift | None]


def schedule(db: Session) -> Hours:
    row = db.get(SupportHours, 1)
    if not row:
        return Hours(revision=0, week=[None] * 7, holidays={})
    return Hours.model_validate({"revision": row.revision, **row.schedule})


def availability(hours: Hours, now: datetime) -> tuple[bool, datetime | None]:
    today = now.date()
    days: Iterator[date]
    if any(hours.week):
        # Each override can displace at most one weekly opening.
        days = (today + timedelta(days=i) for i in range(8 + 7 * len(hours.holidays)))
    else:
        days = iter(sorted(d for d in hours.holidays if d >= today))
    for day in days:
        shift = hours.holidays.get(day, hours.week[day.weekday()])
        if shift:
            start = datetime.combine(day, time.fromisoformat(shift.start), local_time)
            if start > now:
                return False, start
            if now < datetime.combine(day, time.fromisoformat(shift.end), local_time):
                return True, None
    return False, None


def open_times(hours: Hours) -> dict[AuditField, Any]:
    """Each weekday, and the days with hours of their own."""

    def span(shift: Shift | None) -> str | None:
        return f"{shift.start}–{shift.end}" if shift else None

    return {
        **{day: span(shift) for day, shift in zip(weekdays, hours.week, strict=True)},
        "holidays": {
            day.isoformat(): span(shift)
            for day, shift in sorted(hours.holidays.items())
        },
    }


@router.get("/hours")
def read_hours(person: Principal, db: Database) -> Hours:
    if person.role != "admin":
        raise HTTPException(403, "admin_required")
    return schedule(db)


@router.put("/hours", dependencies=mutation)
def edit_hours(data: Hours, person: Principal, db: Database) -> Hours:
    if person.role != "admin":
        raise HTTPException(403, "admin_required")
    db.execute(select(func.pg_advisory_xact_lock(15022, 0)))
    before = schedule(db)
    if before.revision != data.revision:
        raise HTTPException(409, "hours_changed")
    data.revision += 1
    db.merge(
        SupportHours(
            id=1,
            revision=data.revision,
            schedule=data.model_dump(mode="json", exclude={"revision"}),
        )
    )
    audit_change(
        db,
        person.id,
        "support.hours",
        changes=changed(open_times(before), open_times(data)),
    )
    db.commit()
    return data
