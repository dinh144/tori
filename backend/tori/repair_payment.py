"""Cash for a finished repair: a small order that is paid and closed at once.

The parts left the stock when the work was saved, so the order holds no goods: neither
the payment nor a refund moves stock.
"""

import hashlib
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import select

from tori.admin_audit import audit_change
from tori.booking_api import visit_erased
from tori.cash import hold_till
from tori.checkout import CartView, CheckoutOffer, QuoteRequest, conflict
from tori.counter import Cash, CounterSold, desk_order, sold_view
from tori.db import Database
from tori.fulfilment import counter_sale, mutation, require_store, staff_user
from tori.models import (
    Assessment,
    Booking,
    GuestSession,
    Order,
    RepairPayment,
    RepairQuote,
    User,
)
from tori.orders import IdempotencyKey
from tori.rates import database_time
from tori.repair import assessment_access, history, lines_for, visit_payment

router = APIRouter(prefix="/admin/bookings")


class RepairCash(BaseModel):
    received_minor: Cash


def work_again(db: Database, quote: RepairQuote, work: Booking) -> Booking:
    """The refunded order keeps its work and price; a copy of the work takes the new one."""
    values = {row.key: getattr(work, row.key) for row in Booking.__table__.columns}
    copy = Booking(**{**values, "id": uuid4(), "order_id": None})
    # The bench was busy once: a released booking takes no time in the calendar.
    work.state = "released"
    db.add(copy)
    db.flush()
    quote.work_booking_id = copy.id
    return copy


@router.post("/{booking_id}/payment", status_code=201, dependencies=mutation)
def pay_repair(
    booking_id: UUID,
    data: RepairCash,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> CounterSold:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        # The account or guest session before the visit, as a deletion and the customer's
        # own requests lock them: one waits, and a later deletion finds the new order.
        for owner in (User, GuestSession):
            db.scalar(
                select(owner.id)
                .join(Assessment, Assessment.principal == owner.id)
                .where(Assessment.booking_id == booking_id)
                .with_for_update(read=True, key_share=True, of=owner)
            )
        # Locks the visit: a second payment waits here and finds the first one.
        booking = assessment_access(db, booking_id, request, staff=True)
        require_store(actor, booking.store_id)
        digest = hashlib.sha256(
            f"{booking_id}{data.model_dump_json()}".encode()
        ).hexdigest()
        paid = db.scalar(
            select(RepairPayment).where(
                RepairPayment.assessment_id == booking.id, ~RepairPayment.replaced
            )
        )
        if paid:
            prior = db.get_one(Order, paid.order_id)
            if (prior.request_key, prior.request_digest) == (key, digest) and (
                counter_sale(db, prior.id)
            ):
                return sold_view(prior, data.received_minor)
            if visit_payment(db, booking) != "refunded":
                raise conflict("repair_paid", order_id=str(prior.id))
        quotes = history(db, booking)
        if not quotes or quotes[0].decision != "accepted":
            raise conflict("repair_not_approved")
        work = db.get(Booking, quotes[0].work_booking_id, with_for_update=True)
        if work is None or (work.state, work.reason) != ("completed", "finished"):
            raise conflict("repair_not_finished")
        total = sum(line.amount_vnd for line in lines_for(db, quotes[0]))
        if not total:
            raise conflict("repair_nothing_due")
        if quotes[0].payment_untracked:
            raise conflict("repair_payment_untracked")
        if data.received_minor < total:
            raise conflict("cash_short", total_minor=total)
        shift = hold_till(db, booking.store_id)
        if shift is None:
            raise conflict("till_closed")
        # Read again: a deletion may have cleared it while the visit was locked.
        visit = db.get_one(Assessment, booking.id, populate_existing=True)
        principal = uuid4() if visit_erased(db, booking.id) else visit.principal
        used = select(Order.id).where(
            Order.principal == principal, Order.request_key == key
        )
        if db.scalar(used) is not None:
            raise conflict("idempotency_conflict")
        contact = visit.request_data.get("contact")
        checkout_id, now = uuid4(), database_time(db)
        order = desk_order(
            db,
            actor,
            shift,
            principal,
            (key, digest),
            (
                QuoteRequest(
                    checkout_id=checkout_id,
                    revision=1,
                    locale="vi",
                    payment_method="cash_pickup",
                    pickup_store_id=booking.store_id,
                ),
                CartView(
                    checkout_id=checkout_id, revision=1, server_time=now, lines=[]
                ),
                CheckoutOffer(
                    checkout_id=checkout_id,
                    cart_revision=1,
                    server_time=now,
                    currency="VND",
                    rate_id=None,
                    rate_stale=False,
                    pickup_store_id=booking.store_id,
                    transfer_days=None,
                    allocations=[],
                    total_minor=total,
                    payment_method="cash_pickup",
                ),
            ),
            {"email" if "@" in contact else "phone": contact} if contact else {},
            data.received_minor,
        )
        if paid:
            work = work_again(db, quotes[0], work)
            paid.replaced = True
            db.flush()
        db.add(RepairPayment(assessment_id=booking.id, order_id=order.id))
        # The work carries the price, so revenue and refunds read it like a paid visit.
        work.order_id, work.gross_minor, work.net_minor = order.id, total, total
        audit_change(
            db,
            actor.id,
            "repair.payment",
            subject_id=order.id,
            store_id=booking.store_id,
            order_id=order.id,
            changes={"total_vnd": [total]},
        )
        return sold_view(order, data.received_minor)
