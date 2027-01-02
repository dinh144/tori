import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Engine, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import (
    IntegrityError,
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.orm import Session

from tori.db import Database, LongDatabase
from tori.fulfilment import owner_order
from tori.models import Booking, EventInbox, Hold, Order, OutboxJob, Payment
from tori.orders import (
    close_without_capture,
    decide_capture,
    expire_due,
    locked_order,
    observe_expired_session,
)
from tori.rates import database_time
from tori.refunds import RefundEventAdapter, observe_charge, refund_tick

router = APIRouter()
log = logging.getLogger(__name__)
lease_time = timedelta(minutes=1)
retry_time = timedelta(seconds=30)
safe_send_age = timedelta(hours=23)
settled_event_retention = timedelta(days=30)


class ProviderEvent(BaseModel):
    id: str = Field(min_length=1, max_length=255)
    object_id: str = Field(min_length=1, max_length=255)
    kind: str = Field(min_length=1, max_length=255)


@dataclass(frozen=True)
class SessionObservation:
    session_id: str
    order_id: UUID
    checkout_id: UUID
    attempt_id: UUID
    currency: str
    amount_minor: int
    status: Literal["open", "processing", "paid", "expired"]
    intent_id: str | None = None
    client_secret: str | None = None
    definitive_no_capture: bool = False
    livemode: bool = False


class PaymentAdapter(Protocol):
    def verify(self, body: bytes, signature: str, now: datetime) -> ProviderEvent: ...
    def create(self, request: dict[str, Any], key: str) -> SessionObservation: ...
    def find(self, order_id: UUID) -> SessionObservation | None: ...
    def retrieve(self, session_id: str) -> SessionObservation: ...
    def expire(self, session_id: str) -> None: ...
    def observe_event(self, event: ProviderEvent) -> SessionObservation: ...


@lru_cache(maxsize=1)
def configured_adapter(key: str, webhook_secret: str) -> PaymentAdapter:
    from tori.stripe_adapter import StripeAdapter

    return StripeAdapter(key, webhook_secret)


def payment_adapter() -> PaymentAdapter:
    try:
        return configured_adapter(
            os.environ.get("STRIPE_SECRET_KEY", ""),
            os.environ.get("STRIPE_WEBHOOK_SECRET", ""),
        )
    except ValueError:
        raise HTTPException(
            503, detail={"code": "payment_adapter_unavailable"}
        ) from None


Adapter = Annotated[PaymentAdapter, Depends(payment_adapter)]


@router.post("/webhooks/stripe", status_code=204)
async def stripe_webhook(
    request: Request, db: LongDatabase, adapter: Adapter
) -> Response:
    signature = request.headers.get("stripe-signature", "")
    if not signature or len(signature) > 4096:
        raise HTTPException(400, detail={"code": "invalid_webhook"})
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 256_000:
            raise HTTPException(413, detail={"code": "webhook_too_large"})
        body.extend(chunk)
    try:
        with db.begin():
            event = adapter.verify(bytes(body), signature, database_time(db))
            db.execute(
                insert(EventInbox)
                .values(
                    event_id=event.id,
                    kind=event.kind,
                    object_id=event.object_id,
                )
                .on_conflict_do_nothing()
            )
    except (ValueError, ValidationError) as error:
        raise HTTPException(400, detail={"code": "invalid_webhook"}) from error
    except LookupError:
        raise HTTPException(
            503, detail={"code": "payment_adapter_unavailable"}
        ) from None
    except SQLAlchemyError as error:
        raise HTTPException(
            503, detail={"code": "webhook_persistence_failed"}
        ) from error
    return Response(status_code=204)


@dataclass(frozen=True)
class Work:
    key: str
    generation: int
    event: ProviderEvent | None = None
    order_id: UUID | None = None
    kind: str = ""


class LostLease(Exception):
    pass


class ObservationMismatch(ValueError):
    pass


class SettlementMismatch(ObservationMismatch):
    """Stripe finally collected a different amount or currency than the order."""


class CreationRejected(Exception):
    """The provider authoritatively ruled out creation for this request key."""


def claim_work(engine: Engine, *, inbox: bool) -> Work | None:
    with Session(engine) as db, db.begin():
        now = database_time(db)
        if inbox:
            event = db.scalar(
                select(EventInbox)
                .where(
                    EventInbox.next_run_at <= now,
                    or_(
                        EventInbox.status == "pending",
                        (EventInbox.status == "leased")
                        & (EventInbox.lease_until <= now),
                    ),
                )
                .order_by(EventInbox.next_run_at, EventInbox.event_id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if event is None:
                return None
            event.status = "leased"
            event.lease_until = now + lease_time
            event.lease_generation += 1
            return Work(
                event.event_id,
                event.lease_generation,
                event=ProviderEvent(
                    id=event.event_id,
                    kind=event.kind,
                    object_id=event.object_id,
                ),
            )
        job = db.scalar(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_(("create_session", "expire_session")),
                OutboxJob.next_run_at <= now,
                or_(
                    OutboxJob.status == "pending",
                    (OutboxJob.status == "leased") & (OutboxJob.lease_until <= now),
                ),
            )
            .order_by(OutboxJob.next_run_at, OutboxJob.operation_key)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        job.status = "leased"
        job.lease_until = now + lease_time
        job.lease_generation += 1
        return Work(
            job.operation_key,
            job.lease_generation,
            order_id=job.order_id,
            kind=job.kind,
        )


def finish_work(db: Session, work: Work, status: str) -> None:
    if work.event is not None:
        query = (
            update(EventInbox)
            .where(
                EventInbox.event_id == work.key,
                EventInbox.lease_generation == work.generation,
                EventInbox.status == "leased",
            )
            .returning(EventInbox.event_id)
        )
    else:
        query = (
            update(OutboxJob)
            .where(
                OutboxJob.operation_key == work.key,
                OutboxJob.lease_generation == work.generation,
                OutboxJob.status == "leased",
            )
            .returning(OutboxJob.operation_key)
        )
    if (
        db.scalar(
            query.values(
                status=status,
                next_run_at=database_time(db) + retry_time,
                lease_until=None,
            )
        )
        is None
    ):
        raise LostLease()


def matching_order(
    db: Session, result: SessionObservation, expected_order: UUID | None = None
) -> tuple[Order, Payment]:
    if result.livemode or (
        expected_order is not None and result.order_id != expected_order
    ):
        raise ObservationMismatch("Unexpected provider context")
    order = locked_order(db, result.order_id)
    if (
        order is None
        or result.checkout_id != order.checkout_id
        or result.attempt_id != order.id
    ):
        raise ObservationMismatch("Unknown checkout references")
    payment = db.get(Payment, order.id, with_for_update=True)
    if (
        payment is not None
        and result.status == "paid"
        and (result.currency, result.amount_minor)
        != (payment.currency, payment.expected_minor)
    ):
        raise SettlementMismatch("Collected payment does not match the order")
    if (
        payment is None
        or payment.method != "card"
        or payment.expected_minor <= 0
        or result.currency != payment.currency
        or result.amount_minor != payment.expected_minor
        or payment.provider_session_id not in (None, result.session_id)
        or result.intent_id is not None
        and payment.provider_intent_id not in (None, result.intent_id)
        or result.status == "paid"
        and (not result.intent_id or result.definitive_no_capture)
        or result.definitive_no_capture
        and result.status != "expired"
    ):
        raise ObservationMismatch("Unexpected provider amount, status or identity")
    return order, payment


def review_overdue(order: Order, payment: Payment, now: datetime) -> None:
    """Surface an order that blocks its cart long after any session can stay open."""
    if (
        order.state == "checking"
        and payment.review_reason is None
        and payment.first_sent_at is not None
        and now - payment.first_sent_at >= safe_send_age
    ):
        payment.review_reason = "payment_unresolved"


def record_check(db: Session, order_id: UUID, review_reason: str | None = None) -> None:
    """Move an unresolved order to the back of the queue; keep any earlier reason."""
    order = locked_order(db, order_id)
    payment = db.get(Payment, order_id, with_for_update=True)
    if payment is None or order is None or order.state not in ("pending", "checking"):
        return
    payment.last_checked_at = database_time(db)
    if review_reason is not None and payment.review_reason != "settlement_mismatch":
        payment.review_reason = review_reason
    review_overdue(order, payment, payment.last_checked_at)


def reject_record(db: Session, order_id: UUID, error: Exception) -> None:
    # The type only: a message can carry provider or customer data.
    log.warning("Order %s needs payment review: %s", order_id, type(error).__name__)
    record_check(
        db,
        order_id,
        "settlement_mismatch"
        if isinstance(error, SettlementMismatch)
        else "invalid_provider_record",
    )


def apply_observation(
    db: Session, result: SessionObservation, expected_order: UUID | None = None
) -> None:
    order, payment = matching_order(db, result, expected_order)
    payment.provider_session_id = result.session_id
    if result.intent_id is not None:
        payment.provider_intent_id = result.intent_id
    payment.last_checked_at = database_time(db)
    if payment.review_reason == "settlement_mismatch" and result.status != "paid":
        # The collected money is final, so this read is older: keep flag and stock.
        return
    payment.review_reason = None
    if result.status == "paid":
        assert result.intent_id is not None
        decide_capture(
            db, order.id, result.intent_id, result.amount_minor, result.currency
        )
    elif result.definitive_no_capture:
        close_without_capture(db, order.id)
    elif result.status == "expired":
        observe_expired_session(db, order.id)
    review_overdue(order, payment, payment.last_checked_at)


@dataclass(frozen=True)
class SessionWork:
    stage: Literal["send", "recover", "reconcile", "done"]
    session_id: str | None = None
    key: str | None = None
    request: dict[str, Any] | None = None
    review_if_missing: bool = False
    close_if_missing: bool = False


def prepare_job(engine: Engine, work: Work) -> SessionWork:
    assert work.order_id is not None
    with Session(engine) as db, db.begin():
        order = locked_order(db, work.order_id)
        if order is None:
            return SessionWork("done")
        payment = db.get(Payment, order.id, with_for_update=True)
        if payment is None or payment.expected_minor == 0:
            return SessionWork("done")
        now = database_time(db)
        job = db.get(OutboxJob, work.key)
        if (
            job is None
            or job.lease_generation != work.generation
            or job.status != "leased"
        ):
            raise LostLease()
        if payment.provider_session_id is not None:
            return SessionWork("reconcile", session_id=payment.provider_session_id)
        if order.state == "closed":
            return SessionWork("done")
        sent = payment.first_sent_at
        creation = db.get(OutboxJob, f"create_session:{order.id}")
        if (
            sent is not None
            and order.abandoned
            and (
                creation is None
                or creation.status != "leased"
                or creation.lease_until is None
                or creation.lease_until <= now
            )
        ):
            # No request is on its way and none follows, nor did a client secret go out.
            return SessionWork("recover", close_if_missing=True)
        if sent is not None and now - sent >= safe_send_age:
            return SessionWork("recover", review_if_missing=True)
        live = order.state == "pending" and now < order.deadline
        if work.kind == "expire_session" or not live:
            if sent is None:
                close_without_capture(db, order.id)
                return SessionWork("done")
            return SessionWork("recover")
        if not job.payload.get("request") or not job.payload.get("idempotency_key"):
            # Older attempts without a frozen request can be closed only if unsent.
            if sent is None:
                close_without_capture(db, order.id)
                return SessionWork("done")
            return SessionWork("recover")
        if sent is None:
            payment.first_sent_at = now
        return SessionWork(
            "send" if sent is None else "recover",
            key=job.payload["idempotency_key"],
            request=job.payload["request"],
        )


def process_job(engine: Engine, adapter: PaymentAdapter, work: Work) -> None:
    assert work.order_id is not None
    prep = prepare_job(engine, work)
    result = None
    if prep.stage == "reconcile":
        assert prep.session_id is not None
        result = adapter.retrieve(prep.session_id)
    elif prep.stage == "recover":
        result = adapter.find(work.order_id)
    if result is None and prep.key is not None and prep.request is not None:
        # A recovery lookup can take enough time for the local hold to expire.
        with Session(engine) as db:
            live = db.scalar(
                select(Order.id)
                .join(Payment, Payment.order_id == Order.id)
                .where(
                    Order.id == work.order_id,
                    Order.state == "pending",
                    Order.deadline > database_time(db),
                    Payment.review_reason.is_(None),
                )
            )
        if live is not None:
            result = adapter.create(prep.request, prep.key)
    if result is not None and work.kind == "expire_session" and result.status == "open":
        with Session(engine) as db, db.begin():
            apply_observation(db, result, work.order_id)
        adapter.expire(result.session_id)
        result = adapter.retrieve(result.session_id)
    with Session(engine) as db, db.begin():
        if result is not None:
            apply_observation(db, result, work.order_id)
        status = "pending" if prep.stage != "done" and result is None else "done"
        if (
            work.kind == "expire_session"
            and result is not None
            and result.status == "open"
        ):
            status = "pending"
        if result is None and prep.close_if_missing:
            close_without_capture(db, work.order_id)
            status = "done"
        if result is None and prep.review_if_missing:
            record_check(db, work.order_id, "session_not_found")
            status = "needs_review"
        finish_work(db, work, status)


def event_observation(
    adapter: PaymentAdapter, event: ProviderEvent
) -> SessionObservation:
    result = adapter.observe_event(event)
    if event.kind.startswith("checkout.session."):
        if result.session_id != event.object_id:
            raise ObservationMismatch("Unexpected Session event object")
    elif event.kind.startswith("payment_intent."):
        if result.intent_id != event.object_id:
            raise ObservationMismatch("Unexpected PaymentIntent event object")
    else:
        raise ObservationMismatch("Unsupported payment event")
    return result


def run_one(
    engine: Engine,
    adapter: PaymentAdapter,
    *,
    inbox: bool = False,
    refunds: RefundEventAdapter | None = None,
) -> bool:
    work = claim_work(engine, inbox=inbox)
    if work is None:
        return False
    try:
        if work.event is None:
            process_job(engine, adapter, work)
        elif work.event.kind.startswith(
            ("refund.", "charge.refund", "charge.dispute.")
        ):
            if refunds is None:
                with Session(engine) as db, db.begin():
                    finish_work(db, work, "pending")
            else:
                intent_id = refunds.refund_event_intent(
                    work.event.kind, work.event.object_id
                )
                snapshot = refunds.check_charge(intent_id)
                if snapshot.intent_id != intent_id:
                    raise ObservationMismatch("Refund event refers to another charge")
                with Session(engine) as db, db.begin():
                    observe_charge(db, snapshot)
                    finish_work(db, work, "done")
        else:
            result = event_observation(adapter, work.event)
            with Session(engine) as db, db.begin():
                apply_observation(db, result)
                finish_work(db, work, "done")
    except LostLease:
        pass
    except CreationRejected:
        assert work.order_id is not None
        try:
            with Session(engine) as db, db.begin():
                close_without_capture(db, work.order_id)
                finish_work(db, work, "done")
        except LostLease:
            pass
    except (OperationalError, InterfaceError):
        raise
    except Exception as error:  # noqa: BLE001 - one bad record must not stop the rest
        temporary = isinstance(error, OSError | LookupError)
        try:
            with Session(engine) as db, db.begin():
                order_id = work.order_id
                if work.event is not None:
                    order_id = db.scalar(
                        select(Payment.order_id).where(
                            or_(
                                Payment.provider_session_id == work.event.object_id,
                                Payment.provider_intent_id == work.event.object_id,
                            )
                        )
                    )
                if not temporary and order_id is not None:
                    reject_record(db, order_id, error)
                # A day of tries every 30 seconds: an event of another app never resolves.
                hopeless = work.event is not None and work.generation > 2880
                finish_work(
                    db, work, "pending" if temporary and not hopeless else "quarantined"
                )
        except LostLease:
            pass
    return True


def payment_tick(
    engine: Engine,
    adapter: PaymentAdapter,
    *,
    limit: int = 100,
    refunds: RefundEventAdapter | None = None,
) -> None:
    expire_due(engine, limit=limit)
    if refunds is not None:
        refund_tick(engine, refunds, limit=limit)
    for inbox in (False, True):
        for _ in range(limit):
            if not run_one(engine, adapter, inbox=inbox, refunds=refunds):
                break
    with Session(engine) as db:
        candidates = (
            db.execute(
                select(Order.id, Payment.provider_session_id)
                .join(Payment, Payment.order_id == Order.id)
                .where(
                    Order.state.in_(("pending", "checking")),
                    Payment.first_sent_at.is_not(None),
                    or_(
                        Payment.last_checked_at.is_(None),
                        Payment.last_checked_at <= func.clock_timestamp() - retry_time,
                    ),
                )
                .order_by(Payment.last_checked_at.nulls_first(), Order.id)
                .limit(limit)
            )
            .tuples()
            .all()
        )
    for order_id, session_id in candidates:
        try:
            result = (
                adapter.retrieve(session_id) if session_id else adapter.find(order_id)
            )
            with Session(engine) as db, db.begin():
                if result is not None:
                    apply_observation(db, result, order_id)
                else:
                    record_check(db, order_id)
        except (OperationalError, InterfaceError):
            raise
        except Exception as error:  # noqa: BLE001 - one bad record must not stop the rest
            with Session(engine) as db, db.begin():
                if isinstance(error, OSError | LookupError):
                    record_check(db, order_id)
                else:
                    reject_record(db, order_id, error)

    with Session(engine) as db, db.begin():
        db.execute(
            delete(EventInbox).where(
                EventInbox.event_id.in_(
                    select(EventInbox.event_id)
                    .where(
                        EventInbox.status == "done",
                        EventInbox.received_at
                        < func.clock_timestamp() - settled_event_retention,
                    )
                    .order_by(EventInbox.received_at)
                    .limit(limit)
                )
            )
        )


class ResumeView(BaseModel):
    state: str
    client_secret: str | None = None


def can_resume(db: Session, order: Order, payment: Payment) -> bool:
    states = list(
        db.scalars(
            select(Hold.state)
            .where(Hold.order_id == order.id)
            .order_by(Hold.store_id)
            .with_for_update()
        )
    )
    bookings = list(
        db.scalars(select(Booking.state).where(Booking.order_id == order.id))
    )
    return (
        payment.provider_session_id is not None
        and order.state == "pending"
        and bool(states or bookings)
        and all(state == "held" for state in bookings)
        and all(state == "active" for state in states)
        and database_time(db) < order.deadline
    )


@router.get("/orders/{order_id}/session")
def resume_session(
    order_id: UUID, request: Request, response: Response, db: Database, adapter: Adapter
) -> ResumeView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        payment = db.get(Payment, order.id, with_for_update=True)
        under_review = payment is not None and payment.review_reason is not None
        if payment is None or not can_resume(db, order, payment):
            return ResumeView(
                state="checking"
                if order.state == "pending"
                and (under_review or database_time(db) >= order.deadline)
                else order.state
            )
        session_id = payment.provider_session_id
    assert session_id is not None
    try:
        result = adapter.retrieve(session_id)
        with db.begin():
            order = owner_order(db, order_id, request, allow_grant=True)
            apply_observation(db, result, order.id)
            payment = db.get(Payment, order.id, with_for_update=True)
            assert payment is not None
            if (
                not under_review
                and payment.review_reason is None
                and result.status == "open"
                and result.client_secret
                and result.session_id == session_id
                and can_resume(db, order, payment)
            ):
                return ResumeView(state="open", client_secret=result.client_secret)
            return ResumeView(
                state="checking" if order.state == "pending" else order.state
            )
    except (OSError, LookupError, ValueError, IntegrityError):
        return ResumeView(state="checking")
