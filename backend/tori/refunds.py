from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy import Engine, func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm import Session, object_session

from tori.models import CaptureDecision, Payment, Refund, RefundAttempt
from tori.orders import locked_order
from tori.rates import database_time

check_interval = timedelta(seconds=30)
review_interval = timedelta(minutes=10)
# Stripe asks for another way to pay a refused refund, so try few times, then stop.
retry_waits = (timedelta(minutes=10), timedelta(hours=1))

RefundStatus = Literal[
    "pending", "requires_action", "succeeded", "failed", "canceled", "unknown"
]


@dataclass(frozen=True)
class ProviderRefund:
    id: str
    key: str | None
    amount_minor: int
    status: RefundStatus
    created: datetime | None = None


@dataclass(frozen=True)
class ChargeSnapshot:
    intent_id: str
    currency: str
    captured_minor: int
    dispute_open: bool
    refunds: tuple[ProviderRefund, ...]
    complete: bool = True


class RefundAdapter(Protocol):
    def check_charge(self, intent_id: str) -> ChargeSnapshot: ...
    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund: ...


class RefundEventAdapter(RefundAdapter, Protocol):
    def refund_event_intent(self, kind: str, object_id: str) -> str: ...


def observe_charge(db: Session, snapshot: ChargeSnapshot) -> None:
    capture = db.get(CaptureDecision, snapshot.intent_id)
    if capture is None or capture.source != "stripe":
        raise ValueError("Unknown refund capture")
    payment = lock_payment(db, capture.order_id)
    if (
        payment is None
        or not snapshot.complete
        or snapshot.currency != payment.currency
        or snapshot.captured_minor != capture.amount_minor
    ):
        raise ValueError("Refund event capture mismatch")
    refunds = {
        row.id: row
        for row in db.scalars(
            select(Refund)
            .where(Refund.intent_id == capture.intent_id)
            .order_by(Refund.id)
            .with_for_update()
        )
    }
    attempts = list(
        db.scalars(
            select(RefundAttempt)
            .where(RefundAttempt.refund_id.in_(refunds))
            .order_by(RefundAttempt.refund_id, RefundAttempt.generation)
            .with_for_update()
        )
    )
    by_key = {row.key: row for row in attempts}
    by_id = {row.provider_refund_id: row for row in attempts if row.provider_refund_id}
    newest = {row.refund_id: row for row in attempts}
    blocked = "dispute_open" if snapshot.dispute_open else None
    for remote in snapshot.refunds:
        attempt = by_id.get(remote.id) or by_key.get(remote.key or "")
        if attempt is not None:
            apply_remote(
                attempt,
                refunds[attempt.refund_id],
                remote,
                newest=attempt is newest[attempt.refund_id],
            )
        elif remote.status not in negative:
            blocked = "unknown_refund"
    if blocked:
        for refund in refunds.values():
            if refund.status != "succeeded":
                hold_refund(refund, "blocked", blocked)


@dataclass(frozen=True)
class RefundLease:
    order_id: UUID
    refund_id: UUID
    generation: int
    intent_id: str
    amount_minor: int
    captured_minor: int
    currency: str


# "bounced" is Tori's own mark: it succeeded, then failed or was canceled.
negative = {"failed", "canceled", "bounced"}
# Tori never sends these again by itself: staff retry them or pay another way.
settled_by_staff = ("refund_refused", "refund_bounced")
# Staff allow one more send; the older release ignores this and holds the refund.
retry_requested = "retry_requested"


def final_refusal(attempt: RefundAttempt) -> str | None:
    """Why staff must repay the customer another way, if no new send may follow."""
    if attempt.status == "bounced":
        return "refund_bounced"
    if attempt.status not in negative:
        return None
    db = object_session(attempt)
    assert db is not None
    # After a bounce only staff ask for a new send, so its refusal is theirs to answer.
    if attempt.generation > len(retry_waits) or db.scalar(
        select(RefundAttempt.key)
        .where(
            RefundAttempt.refund_id == attempt.refund_id,
            RefundAttempt.status == "bounced",
        )
        .limit(1)
    ):
        return "refund_refused"
    return None


def hold_refund(
    refund: Refund, status: Literal["blocked", "needs_review"], reason: str
) -> None:
    refund.status = status
    refund.review_reason = reason


def lock_payment(db: Session, order_id: UUID) -> Payment | None:
    if locked_order(db, order_id) is None:
        return None
    return db.get(Payment, order_id, with_for_update=True)


def lease_refund(engine: Engine, refund_id: UUID) -> RefundLease | None:
    with Session(engine) as db, db.begin():
        order_id = db.scalar(select(Refund.order_id).where(Refund.id == refund_id))
        if order_id is None:
            return None
        payment = lock_payment(db, order_id)
        if payment is None:
            return None
        refund = db.get(Refund, refund_id, with_for_update=True)
        if refund is None or refund.status == "succeeded":
            return None
        now = database_time(db)
        # Reschedule before any early return or crash so no refund stays first in line.
        refund.next_attempt_at = now + (
            review_interval
            if refund.status in ("blocked", "needs_review")
            else check_interval
        )
        capture = db.get(CaptureDecision, refund.intent_id)
        if capture is None or capture.source != "stripe":
            return None
        if payment.refund_lease_until is not None and payment.refund_lease_until > now:
            return None
        if refund.status == "due" and refund.review_reason != retry_requested:
            latest = db.scalar(
                select(RefundAttempt)
                .where(RefundAttempt.refund_id == refund.id)
                .order_by(RefundAttempt.generation.desc())
                .limit(1)
            )
            if latest is not None and (reason := final_refusal(latest)):
                hold_refund(refund, "needs_review", reason)
                return None
        payment.refund_generation += 1
        payment.refund_lease_until = now + timedelta(minutes=2)
        return RefundLease(
            order_id,
            refund_id,
            payment.refund_generation,
            refund.intent_id,
            refund.amount_minor,
            capture.amount_minor,
            payment.currency,
        )


def current_lease(db: Session, lease: RefundLease) -> Payment | None:
    payment = lock_payment(db, lease.order_id)
    if (
        payment is None
        or payment.refund_generation != lease.generation
        or payment.refund_lease_until is None
        or payment.refund_lease_until <= database_time(db)
    ):
        return None
    return payment


def apply_remote(
    attempt: RefundAttempt, refund: Refund, remote: ProviderRefund, *, newest: bool
) -> None:
    if remote.amount_minor != refund.amount_minor or attempt.provider_refund_id not in (
        None,
        remote.id,
    ):
        raise ValueError("Refund identity or amount mismatch")
    # Without an id this is a new refund, for example the manual replacement.
    known = attempt.provider_refund_id is not None
    attempt.provider_refund_id = remote.id
    if attempt.status == "succeeded" and remote.status in negative:
        # The money is back at Stripe and a new refund would likely fail as well.
        attempt.status = "bounced"
        if newest:
            hold_refund(refund, "needs_review", "refund_bounced")
        return
    # Stripe can fail a succeeded refund but not the reverse, so that read is stale.
    if attempt.status == "succeeded" or (
        known
        and attempt.status in negative
        and (attempt.status == "bounced" or remote.status not in negative)
    ):
        return
    attempt.status = remote.status
    if remote.status == "succeeded":
        db = object_session(attempt)
        assert db is not None
        # Stripe gives no time of success, only when it made the refund.
        made = None if known else remote.created
        attempt.succeeded_at = made or database_time(db)
        refund.status = "succeeded"
        refund.review_reason = None
    elif refund.review_reason == retry_requested:
        return  # Old news about an earlier refusal: staff already answered it.
    elif newest and refund.status != "succeeded" and (reason := final_refusal(attempt)):
        hold_refund(refund, "needs_review", reason)
    elif newest and refund.status != "succeeded":
        refund.status = "due" if remote.status in negative else "checking"
        refund.review_reason = None


def prepare_submission(
    engine: Engine, lease: RefundLease, observed: ChargeSnapshot
) -> str | None:
    with Session(engine) as db, db.begin():
        payment = current_lease(db, lease)
        if payment is None:
            return None
        refunds = {
            refund.id: refund
            for refund in db.scalars(
                select(Refund)
                .where(Refund.intent_id == lease.intent_id)
                .order_by(Refund.id)
                .with_for_update()
            )
        }
        refund = refunds[lease.refund_id]
        if (
            not observed.complete
            or observed.intent_id != lease.intent_id
            or observed.currency != lease.currency
            or observed.captured_minor != lease.captured_minor
            or sum(row.amount_minor for row in refunds.values()) > lease.captured_minor
        ):
            # Staff can close the refund while the provider is still being asked.
            if refund.status != "succeeded":
                hold_refund(refund, "blocked", "capture_mismatch")
            return None
        attempts = list(
            db.scalars(
                select(RefundAttempt)
                .where(RefundAttempt.refund_id.in_(refunds))
                .order_by(RefundAttempt.refund_id, RefundAttempt.generation)
                .with_for_update()
            )
        )
        by_remote_id = {
            attempt.provider_refund_id: attempt
            for attempt in attempts
            if attempt.provider_refund_id
        }
        by_key = {attempt.key: attempt for attempt in attempts}
        newest = {attempt.refund_id: attempt for attempt in attempts}
        seen: set[str] = set()
        blocked = "dispute_open" if observed.dispute_open else None
        external = 0
        for remote in observed.refunds:
            if remote.id in seen:
                blocked = "unknown_refund"
                continue
            seen.add(remote.id)
            attempt = by_remote_id.get(remote.id) or by_key.get(remote.key or "")
            if attempt is None:
                if remote.status not in negative:
                    blocked = "unknown_refund"
            else:
                apply_remote(
                    attempt,
                    refunds[attempt.refund_id],
                    remote,
                    newest=attempt is newest[attempt.refund_id],
                )
            if remote.status not in negative:
                external += remote.amount_minor

        if refund.status == "succeeded":
            return None
        if blocked:
            hold_refund(refund, "blocked", blocked)
            return None
        # Provider evidence above may have cleared the review; without it, never resend.
        if refund.status == "needs_review":
            return None
        latest = next(
            (
                attempt
                for attempt in reversed(attempts)
                if attempt.refund_id == refund.id
            ),
            None,
        )
        if (
            latest is not None
            and latest.status not in negative
            and latest.provider_refund_id is not None
        ):
            # Already part of `external`; counting it again would exceed the capture.
            if latest.provider_refund_id not in seen:
                hold_refund(refund, "needs_review", "provider_refund_missing")
            return None
        if external + refund.amount_minor > observed.captured_minor:
            hold_refund(refund, "blocked", "exceeds_capture")
            return None
        # Do not overlap an unresolved send against the same captured funds.
        unresolved = {
            attempt.refund_id
            for attempt in attempts
            if attempt.refund_id != refund.id
            and attempt.status not in (*negative, "succeeded")
        }
        if unresolved:
            if any(refunds[row].status == "needs_review" for row in unresolved):
                hold_refund(refund, "blocked", "other_refund_in_review")
            return None
        now = database_time(db)
        if latest is not None and latest.status not in negative:
            if now - latest.first_sent_at >= timedelta(hours=23):
                hold_refund(refund, "needs_review", "refund_outcome_unknown")
                return None
            return latest.key
        if latest is not None and latest.provider_refund_id not in seen:
            hold_refund(refund, "needs_review", "provider_refund_missing")
            return None
        if latest is not None and refund.review_reason != retry_requested:
            if reason := final_refusal(latest):
                hold_refund(refund, "needs_review", reason)
                return None
            retry_at = latest.first_sent_at + retry_waits[latest.generation - 1]
            if now < retry_at:
                refund.next_attempt_at = retry_at
                return None
        generation = latest.generation + 1 if latest else 1
        key = f"tori-refund:{refund.id}:{generation}"
        db.add(
            RefundAttempt(
                key=key,
                refund_id=refund.id,
                generation=generation,
                first_sent_at=now,
                status="sending",
            )
        )
        refund.status = "checking"
        refund.review_reason = None
        return key


def submit_refund(engine: Engine, adapter: RefundAdapter, refund_id: UUID) -> None:
    lease = lease_refund(engine, refund_id)
    if lease is None:
        return
    try:
        # An authoritative charge, refund and dispute check is required for every send.
        observed = adapter.check_charge(lease.intent_id)
        key = prepare_submission(engine, lease, observed)
        if key is None:
            return
        result = adapter.submit(lease.intent_id, lease.amount_minor, key)
        with Session(engine) as db, db.begin():
            if current_lease(db, lease) is not None:
                refund = db.get(Refund, refund_id, with_for_update=True)
                attempt = db.get(RefundAttempt, key, with_for_update=True)
                assert refund is not None and attempt is not None
                apply_remote(attempt, refund, result, newest=True)
    except (OSError, LookupError):
        # A subsequent attempt must reconcile before deciding whether to resend.
        pass
    except (OperationalError, InterfaceError):
        raise
    except Exception:  # noqa: BLE001 - one bad record must not stop the rest
        with Session(engine) as db, db.begin():
            if current_lease(db, lease) is not None:
                refund = db.get(Refund, refund_id, with_for_update=True)
                if refund is not None and refund.status != "succeeded":
                    hold_refund(refund, "blocked", "invalid_provider_record")
    finally:
        with Session(engine) as db, db.begin():
            payment = lock_payment(db, lease.order_id)
            if payment is not None and payment.refund_generation == lease.generation:
                payment.refund_lease_until = None


def refund_tick(engine: Engine, adapter: RefundAdapter, *, limit: int = 100) -> None:
    with Session(engine) as db:
        refunds = list(
            db.scalars(
                select(Refund.id)
                .join(
                    CaptureDecision,
                    CaptureDecision.settlement_key == Refund.settlement_key,
                )
                .where(
                    CaptureDecision.source == "stripe",
                    Refund.status != "succeeded",
                    Refund.next_attempt_at <= func.clock_timestamp(),
                )
                .order_by(Refund.next_attempt_at, Refund.id)
                .limit(limit)
            )
        )
    for refund_id in refunds:
        submit_refund(engine, adapter, refund_id)
