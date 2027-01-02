import secrets
from collections import defaultdict
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import DateTime, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session

from tori.account import Mailbox, TokenBody, invalid_proof, lock_proof, proof_query
from tori.account_mail import queue_proof, recipient_allowed
from tori.address import normalize_email
from tori.auth import (
    end_guest_access,
    end_guest_conversation,
    rate_limit,
    require_origin,
    session_cookie,
    session_end,
    token_hash,
)
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import (
    AccountDeletion,
    Booking,
    GuestSession,
    MailProof,
    Order,
    OrderAccessGrant,
    OrderClaim,
    OrderLine,
    Payment,
    Refund,
    ReturnPhoto,
    User,
)
from tori.orders import card_hold_until, locked_order
from tori.rates import database_time
from tori.workshop import service_names, services_by_code

router = APIRouter()
mutation = [Depends(require_origin)]
grant_cookie = "__Host-tori-order"
grant_lifetime = timedelta(hours=2)


class OrderMailbox(Mailbox):
    order_id: UUID


class OrderReference(BaseModel):
    order_id: UUID


class AccountOrder(OrderReference):
    state: str
    cancelled: bool
    payment_status: str
    has_bike: bool
    placed_at: datetime | None
    # The first item, or the services of an order that has only visits.
    name_en: str | None
    name_vi: str | None
    item_count: int
    currency: str
    total_minor: int
    deadline: datetime
    card_hold_until: datetime | None
    revision: int


def customer(request: Request, db: Database) -> User:
    user = lock_login_user(request, db)
    if user is None or user.role != "customer":
        raise HTTPException(401, detail={"code": "customer_session_required"})
    return user


def account_deleted(db: Session, user_id: UUID) -> bool:
    """Its words are gone for good: new ones about it would stay for ever."""
    return (
        db.scalar(
            select(AccountDeletion.id).where(
                AccountDeletion.user_id == user_id,
                AccountDeletion.confirmed_at.is_not(None),
            )
        )
        is not None
    )


def lock_photo_limit(db: Session, owner_id: UUID) -> None:
    """Taken after the order, wherever the photos counted for a person change."""
    db.execute(select(func.pg_advisory_xact_lock(15024, func.hashtext(str(owner_id)))))


def guest_order(db: Database, order: Order | None, email: str) -> Order | None:
    if order is None or db.get(OrderClaim, order.id) is not None:
        return None
    if db.get(GuestSession, order.principal) is None:
        return None
    contact = order.snapshot.get("contact")
    stored_email = contact.get("email") if isinstance(contact, dict) else None
    if not isinstance(stored_email, str) or normalize_email(
        stored_email
    ) != normalize_email(email):
        return None
    return order


@router.post(
    "/order-access", status_code=202, response_class=Response, dependencies=mutation
)
def request_access(data: OrderMailbox, request: Request, db: Database) -> Response:
    rate_limit(db, request, account=data.email)
    with db.begin():
        order = guest_order(db, db.get(Order, data.order_id), data.email)
        if order is not None and recipient_allowed(db, data.email, "access"):
            queue_proof(db, "access", data.email, order_id=order.id)
    return Response(status_code=202)


def clear_grant(db: Database, request: Request) -> None:
    token = request.cookies.get(grant_cookie)
    if token:
        db.execute(
            delete(OrderAccessGrant).where(
                OrderAccessGrant.token_hash == token_hash(token)
            )
        )


def has_grant(
    db: Database, request: Request, order_id: UUID, *, lock: bool = True
) -> bool:
    token = request.cookies.get(grant_cookie)
    if not token:
        return False
    found = select(OrderAccessGrant.token_hash).where(
        OrderAccessGrant.token_hash == token_hash(token),
        OrderAccessGrant.order_id == order_id,
        OrderAccessGrant.expires_at > func.clock_timestamp(),
    )
    return db.scalar(found.with_for_update() if lock else found) is not None


@router.post("/order-access/redeem", dependencies=mutation)
def redeem(
    data: TokenBody, request: Request, response: Response, db: Database
) -> OrderReference:
    rate_limit(db, request)
    # What an ended sign-in leaves behind ends here, not at the next sign-in, which
    # would take the new access too. On its own: the order is locked after the guest.
    session = request.cookies.get(session_cookie)
    with db.begin():
        until = session_end(db, session) if session is not None else None
        ended = session is not None and until is None
        if ended:
            end_guest_conversation(db, request)
            end_guest_access(db, request)
    with db.begin():
        candidate = db.scalar(proof_query(data, "access"))
        if candidate is None or candidate.order_id is None:
            raise invalid_proof()
        order = guest_order(db, locked_order(db, candidate.order_id), candidate.email)
        if order is None:
            raise invalid_proof()
        proof = lock_proof(db, data, "access")
        now = database_time(db)
        proof.used_at = now
        clear_grant(db, request)
        # Only the newest link opens the order, so a forwarded or forgotten one ends.
        db.execute(
            update(MailProof)
            .where(
                MailProof.purpose == "access",
                MailProof.order_id == order.id,
                MailProof.used_at.is_(None),
            )
            .values(used_at=now)
        )
        db.execute(
            delete(OrderAccessGrant).where(OrderAccessGrant.order_id == order.id)
        )
        token = secrets.token_urlsafe(32)
        # A browser forgets an expired session's cookie, so the access ends with it.
        expires_at = now + grant_lifetime
        if until is not None:
            expires_at = min(expires_at, until)
        db.add(
            OrderAccessGrant(
                token_hash=token_hash(token),
                order_id=order.id,
                expires_at=expires_at,
            )
        )
        response.set_cookie(
            grant_cookie,
            token,
            max_age=int((expires_at - now).total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
        )
        if ended:
            response.delete_cookie(
                session_cookie, secure=True, httponly=True, samesite="lax"
            )
        return OrderReference(order_id=order.id)


@router.delete("/order-access", status_code=204, dependencies=mutation)
def revoke(request: Request, db: Database) -> Response:
    with db.begin():
        clear_grant(db, request)
    response = Response(status_code=204)
    response.delete_cookie(grant_cookie, secure=True, httponly=True, samesite="lax")
    return response


@router.post(
    "/order-claims/request",
    status_code=202,
    response_class=Response,
    dependencies=mutation,
)
def request_claim(data: OrderMailbox, request: Request, db: Database) -> Response:
    rate_limit(db, request, account=data.email)
    with db.begin():
        user = customer(request, db)
        order = guest_order(db, db.get(Order, data.order_id), data.email)
        if (
            order is not None
            and order.state == "kept"
            and recipient_allowed(db, data.email, "access")
        ):
            queue_proof(db, "claim", data.email, order_id=order.id, user_id=user.id)
    return Response(status_code=202)


@router.post("/order-claims", dependencies=mutation)
def claim(data: TokenBody, request: Request, db: Database) -> OrderReference:
    rate_limit(db, request)
    with db.begin():
        user = customer(request, db)
        candidate = db.scalar(proof_query(data, "claim"))
        if (
            candidate is None
            or candidate.order_id is None
            or candidate.user_id != user.id
        ):
            raise invalid_proof()
        order = guest_order(db, locked_order(db, candidate.order_id), candidate.email)
        if order is None or order.state != "kept":
            raise invalid_proof()
        proof = lock_proof(db, data, "claim")
        proof.used_at = database_time(db)
        db.add(OrderClaim(order_id=order.id, user_id=user.id))
        # The daily photo limit follows the person who now owns the order.
        lock_photo_limit(db, user.id)
        db.execute(
            update(ReturnPhoto)
            .where(ReturnPhoto.order_id == order.id)
            .values(owner_id=user.id)
        )
        db.execute(
            delete(OrderAccessGrant).where(OrderAccessGrant.order_id == order.id)
        )
        return OrderReference(order_id=order.id)


@router.get("/me/orders")
def account_orders(request: Request, db: Database) -> list[AccountOrder]:
    from tori.fulfilment import cancelled_orders, customer_payment_status

    user = customer(request, db)
    now = database_time(db)
    orders = db.scalars(
        select(Order)
        .outerjoin(OrderClaim)
        .where(
            or_(Order.principal == user.id, OrderClaim.user_id == user.id),
        )
        .order_by(
            cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
            .desc()
            .nulls_last(),
            Order.id,
        )
    ).all()
    ids = [order.id for order in orders]
    cancelled = cancelled_orders(db, ids)
    payments = {
        payment.order_id: payment
        for payment in db.scalars(select(Payment).where(Payment.order_id.in_(ids)))
    }
    refunds = defaultdict[UUID, list[Refund]](list)
    for refund in db.scalars(select(Refund).where(Refund.order_id.in_(ids))):
        refunds[refund.order_id].append(refund)
    lines = defaultdict[UUID, list[OrderLine]](list)
    # The first item names the order: a bike, which alone has a size, then the dearest.
    for line in db.scalars(
        select(OrderLine)
        .where(OrderLine.order_id.in_(ids))
        .order_by(OrderLine.size.is_(None), OrderLine.unit_minor.desc(), OrderLine.id)
    ):
        lines[line.order_id].append(line)
    visits = defaultdict[UUID, list[dict[str, str]]](list)
    bookings = db.scalars(
        select(Booking)
        .where(Booking.order_id.in_([key for key in ids if key not in lines]))
        .order_by(Booking.starts_at, Booking.id)
    ).all()
    services = services_by_code(db, {booking.service_code for booking in bookings})
    for booking in bookings:
        if booking.order_id:
            visits[booking.order_id].append(service_names(db, booking, services))

    def name(order_id: UUID, key: str) -> str | None:
        if goods := lines.get(order_id):
            return goods[0].name
        return ", ".join(names[key] for names in visits.get(order_id, [])) or None

    return [
        AccountOrder(
            order_id=order.id,
            state=order.state,
            cancelled=order.id in cancelled,
            # Money of an order that ended is on its way back, a deposit too.
            payment_status="refund_due"
            if (order.state == "closed" or order.id in cancelled)
            and any(refund.status != "succeeded" for refund in refunds[order.id])
            else customer_payment_status(
                order.state,
                order.total_minor,
                payments.get(order.id),
                refunds[order.id],
            ),
            # Only the line of a bike records a frame size.
            has_bike=any(line.size is not None for line in lines.get(order.id, [])),
            placed_at=order.snapshot.get("reserved_at"),
            name_en=name(order.id, "name_en"),
            name_vi=name(order.id, "name_vi"),
            item_count=sum(line.quantity for line in lines.get(order.id, [])),
            currency=order.currency,
            total_minor=order.total_minor,
            deadline=order.deadline,
            card_hold_until=card_hold_until(order, payments.get(order.id))
            if now < order.deadline
            else None,
            revision=order.revision,
        )
        for order in orders
    ]
