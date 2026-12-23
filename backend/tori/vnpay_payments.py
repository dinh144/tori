"""VNPay orders: payment link, IPN, querydr reconciliation and refunds."""

import hashlib
import logging
import os
import re
from collections.abc import Set as AbstractSet
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine, and_, case, func, literal, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from tori.auth import require_origin
from tori.db import Database
from tori.fulfilment import owner_order
from tori.models import (
    CaptureDecision,
    Order,
    Payment,
    PaymentDebit,
    Refund,
    RefundAttempt,
)
from tori.orders import close_without_capture, expire_due, locked_order, open_debits
from tori.payments import (
    SessionObservation,
    apply_observation,
    record_check,
    reject_record,
    still_held,
)
from tori.rates import database_time
from tori.refunds import ChargeSnapshot, ProviderRefund, RefundStatus, refund_tick
from tori.vnpay import (
    Outcome,
    UnprovenNotFound,
    Vnpay,
    VnpayClient,
    client_ip,
    dong,
    outcome,
    payment_url,
    signed_params,
    transaction_number,
    vnpay_settings,
)

router = APIRouter()
log = logging.getLogger(__name__)
reference = re.compile(r"[0-9a-f]{32}")
# A customer can still be on the bank's page when the link expires.
closing_grace = timedelta(minutes=15)
# One question a minute while the order is fresh, then one an hour. An unpaid order that
# is already closed is asked about for a day, so a late payment is found and refunded.
fresh, fresh_wait, later_wait = (
    timedelta(hours=1),
    timedelta(minutes=1),
    timedelta(hours=1),
)
closed_watch = timedelta(days=1)
# "Not found" without a valid signature is weaker, so the order waits longer. Closing it
# frees the customer's cart, and money that still arrives is refunded in full.
unproven_grace = timedelta(hours=1)


def created_at(order: Order) -> datetime:
    """vnp_CreateDate, which every later call about the order must repeat."""
    return datetime.fromisoformat(order.snapshot["reserved_at"])


class VnpayLink(BaseModel):
    state: str
    redirect_url: str | None = None


@router.post("/orders/{order_id}/vnpay", dependencies=[Depends(require_origin)])
def open_vnpay(
    order_id: UUID, request: Request, response: Response, db: Database
) -> VnpayLink:
    response.headers["Cache-Control"] = "no-store"
    config = vnpay_settings()
    if config is None:
        raise HTTPException(503, detail={"code": "payment_adapter_unavailable"})
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        payment = db.get(Payment, order.id, with_for_update=True)
        if payment is None or payment.method != "vnpay":
            raise HTTPException(404, detail={"code": "order_not_found"})
        in_review = payment.review_reason is not None or db.scalar(
            open_debits().where(PaymentDebit.order_id == order.id)
        )
        if in_review or not still_held(db, order):
            return VnpayLink(
                state="checking" if order.state == "pending" else order.state
            )
        payment.provider_session_id = order.id.hex
        if payment.first_sent_at is None:
            payment.first_sent_at = database_time(db)
        # The same order always gives the same reference, amount and times, so opening the
        # link twice cannot start a second payment.
        return VnpayLink(
            state="open",
            redirect_url=payment_url(
                config,
                order_id=order.id,
                amount_minor=payment.expected_minor,
                created=created_at(order),
                expires=order.deadline,
                locale=order.snapshot["request"]["locale"],
                ip=client_ip(request.client.host if request.client else None),
                return_url=os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip(
                    "/"
                )
                + f"/orders/{order.id}/result",
            ),
        )


def record_debit(
    db: Session,
    order_id: UUID,
    number: str,
    amount: str,
    reason: str,
    bank_reference: str,
    *,
    final: bool,
) -> None:
    """Keep money that does not settle the order until a person closes the row."""
    log.warning("VNPay money needs review on order %s: %s", order_id, reason)
    provider_amount = (
        int(amount)
        if amount.isascii() and amount.isdigit() and len(amount) <= 18
        else 0
    )
    if transaction_number(number):
        bank_reference = ""
    elif not bank_reference and db.scalar(
        select(PaymentDebit.order_id)
        .where(
            PaymentDebit.order_id == order_id,
            PaymentDebit.number == number,
            PaymentDebit.provider_amount == provider_amount,
            or_(PaymentDebit.final, literal(not final)),
            PaymentDebit.resolved_at.is_(None),
        )
        .limit(1)
    ):
        return  # querydr names no bank reference, and staff already see this amount.
    row = insert(PaymentDebit).values(
        order_id=order_id,
        number=number,
        reason=reason,
        provider_amount=provider_amount,
        bank_reference=bank_reference,
        final=final,
    )
    new = row.excluded
    db.execute(
        row.on_conflict_do_update(
            index_elements=[
                "order_id",
                "number",
                "provider_amount",
                "bank_reference",
            ],
            set_={
                "reason": new.reason,
                "final": new.final,
                "resolved_at": None,
            },
            # A repeated or older call never opens a row again that a person closed.
            where=or_(
                and_(new.final, not_(PaymentDebit.final)),
                and_(
                    PaymentDebit.reason == "payment_suspected",
                    new.reason != "payment_suspected",
                ),
            ),
        )
    )


def suspected(db: Session, order_id: UUID) -> set[str]:
    """Without a usable number no later answer can be about the same transaction."""
    return {
        number
        for number in db.scalars(
            select(PaymentDebit.number).where(
                PaymentDebit.order_id == order_id,
                PaymentDebit.reason == "payment_suspected",
                PaymentDebit.resolved_at.is_(None),
            )
        )
        if transaction_number(number)
    }


def settle(
    db: Session,
    order: Order,
    payment: Payment,
    result: Outcome,
    raw_amount: str,
    number: str,
    asked_about: AbstractSet[str] = frozenset(),
    grace: timedelta = closing_grace,
    bank_reference: str = "",
) -> tuple[str, str]:
    """Apply an authenticated answer and return VNPay's RspCode and Message.

    `asked_about` holds the suspicions that a querydr question was sent for. Only its
    answer can end them as unpaid: a failed IPN may be older than the suspicion."""
    now = database_time(db)
    # "review" also covers money that the bank took and VNPay has not decided about.
    taken = result in ("paid", "review")
    if dong(raw_amount) != payment.expected_minor:
        if taken:
            record_debit(
                db,
                order.id,
                number,
                raw_amount,
                "settlement_mismatch",
                bank_reference,
                final=result == "paid",
            )
        return "04", "Invalid amount"
    if payment.provider_intent_id is not None:
        if taken and payment.provider_intent_id != f"vnpay:{number}":
            record_debit(
                db,
                order.id,
                number,
                raw_amount,
                "second_payment",
                bank_reference,
                final=result == "paid",
            )
        return "02", "Order already confirmed"
    usable = transaction_number(number)
    if result == "review" or result == "paid" and not usable:
        payment.last_checked_at = now
        record_debit(
            db,
            order.id,
            number,
            raw_amount,
            "payment_suspected",
            bank_reference,
            final=result == "paid",
        )
        if result == "paid":
            return "99", "Invalid transaction number"
        return "00", "Confirm Success"
    if result == "paid" or result == "failed" and number in asked_about:
        db.execute(
            update(PaymentDebit)
            .where(
                PaymentDebit.order_id == order.id,
                PaymentDebit.number == number,
                PaymentDebit.reason == "payment_suspected",
            )
            .values(resolved_at=func.coalesce(PaymentDebit.resolved_at, now))
        )
    if result != "paid":
        if order.state == "closed":
            return "02", "Order already confirmed"
        if db.scalar(open_debits().where(PaymentDebit.order_id == order.id)):
            # The bank took money, so this answer must not release the stock.
            payment.last_checked_at = now
            return "00", "Confirm Success"
        if now >= order.deadline + grace:
            # Unpaid after the link ended. Money that still arrives is refunded in full.
            result = "failed"
    kept = payment.review_reason
    apply_observation(
        db,
        SessionObservation(
            session_id=order.id.hex,
            order_id=order.id,
            checkout_id=order.checkout_id,
            attempt_id=order.id,
            currency="VND",
            amount_minor=payment.expected_minor,
            status="paid"
            if result == "paid"
            else "expired"
            if result == "failed"
            else "open",
            intent_id=f"vnpay:{number}" if result == "paid" else None,
            definitive_no_capture=result == "failed",
        ),
        order.id,
    )
    if kept == "invalid_provider_record":
        # Something answered for VNPay with a wrong record: only a person ends that.
        payment.review_reason = kept
    return "00", "Confirm Success"


def confirm(db: Session, config: Vnpay, params: dict[str, str]) -> tuple[str, str]:
    """Apply one signed IPN call and return VNPay's documented RspCode and Message."""
    # Tori's own payment link is signed with the same key; only VNPay's answer
    # carries these. Empty values sign too, so they count as missing.
    if (
        not params.get("vnp_ResponseCode")
        or not params.get("vnp_TransactionStatus")
        or "vnp_TransactionNo" not in params
        # Orders are in VND only; an answer may leave the currency out.
        or params.get("vnp_CurrCode", "") not in ("", "VND")
    ):
        return "99", "Invalid request"
    if params.get("vnp_TmnCode") != config.tmn_code:
        return "99", "Invalid merchant"
    ref = params.get("vnp_TxnRef", "")
    order = locked_order(db, UUID(hex=ref)) if reference.fullmatch(ref) else None
    payment = db.get(Payment, order.id, with_for_update=True) if order else None
    if order is None or payment is None or payment.method != "vnpay":
        return "01", "Order not found"
    return settle(
        db,
        order,
        payment,
        outcome(
            params.get("vnp_TransactionStatus", ""), params.get("vnp_ResponseCode", "")
        ),
        params.get("vnp_Amount", ""),
        params.get("vnp_TransactionNo", ""),
        bank_reference=params.get("vnp_BankTranNo", ""),
    )


@router.get("/webhooks/vnpay")
def vnpay_ipn(request: Request, response: Response, db: Database) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    config = vnpay_settings()
    query = request.url.query
    if config is None or not query or len(query) > 4096:
        return {"RspCode": "99", "Message": "Invalid request"}
    params = signed_params(config, query)
    if params is None:
        return {"RspCode": "97", "Message": "Invalid signature"}
    try:
        with db.begin():
            code, message = confirm(db, config, params)
    except (SQLAlchemyError, ValueError) as error:
        # The type only: a database error can quote customer data. VNPay calls again.
        log.error("VNPay IPN failed: %s", type(error).__name__)
        code, message = "99", "Unknown error"
    return {"RspCode": code, "Message": message}


def claim_checks(engine: Engine, limit: int) -> list[UUID]:
    """Take the orders whose next question is due; the stamp also limits retries."""
    now = func.clock_timestamp()
    with Session(engine) as db, db.begin():
        payments = db.scalars(
            select(Payment)
            .join(Order, Order.id == Payment.order_id)
            .where(
                Payment.method == "vnpay",
                Payment.provider_intent_id.is_(None),
                or_(
                    Order.state.in_(("pending", "checking")),
                    and_(
                        Order.state == "closed",
                        or_(
                            Payment.closed_at > now - closed_watch,
                            Order.id.in_(open_debits()),
                        ),
                    ),
                ),
                func.coalesce(Payment.last_checked_at, Payment.first_sent_at)
                <= now
                - case(
                    (Payment.first_sent_at > now - fresh, fresh_wait), else_=later_wait
                ),
            )
            .order_by(func.coalesce(Payment.last_checked_at, Payment.first_sent_at))
            .limit(limit)
            .with_for_update(of=Payment, skip_locked=True)
        ).all()
        checked = database_time(db)
        for payment in payments:
            payment.last_checked_at = checked
        return [payment.order_id for payment in payments]


def check_order(engine: Engine, client: VnpayClient, order_id: UUID) -> None:
    with Session(engine) as db:
        created = created_at(db.get_one(Order, order_id))
        asked_about = suspected(db, order_id)
    grace = closing_grace
    try:
        found = client.query(order_id, created)
    except UnprovenNotFound:
        found, grace = None, unproven_grace
    if found is not None and found.kind != "01":
        raise ValueError("Expected the payment itself")
    with Session(engine) as db, db.begin():
        order = locked_order(db, order_id)
        payment = db.get(Payment, order_id, with_for_update=True)
        assert order is not None and payment is not None
        unpaid = str(payment.expected_minor * 100)
        if found is None:
            settle(db, order, payment, "open", unpaid, "", grace=grace)
            return
        result = outcome(found.status)
        if (
            result in ("open", "failed")
            and found.amount_minor != payment.expected_minor
        ):
            raise ValueError("VNPay amount does not match the order")
        settle(db, order, payment, result, found.amount, found.number, asked_about)
        if result == "review" or payment.provider_intent_id is None:
            # Once a person dealt with that money, it no longer holds the order.
            settle(db, order, payment, "open", unpaid, "")


def close_unopened(engine: Engine, limit: int) -> None:
    """No link was ever given out for these, so nobody can have paid."""
    with Session(engine) as db:
        orders = db.scalars(
            select(Order.id)
            .join(Payment, Payment.order_id == Order.id)
            .where(
                Order.state == "checking",
                Payment.method == "vnpay",
                Payment.first_sent_at.is_(None),
            )
            .limit(limit)
        ).all()
    for order_id in orders:
        with Session(engine) as db, db.begin():
            close_without_capture(db, order_id)


def vnpay_tick(engine: Engine, client: VnpayClient, *, limit: int = 100) -> None:
    expire_due(engine, limit=limit)
    refund_tick(engine, VnpayRefunds(engine, client), limit=limit, source="vnpay")
    close_unopened(engine, limit)
    for order_id in claim_checks(engine, limit):
        try:
            check_order(engine, client, order_id)
        except (OperationalError, InterfaceError):
            raise
        except Exception as error:  # noqa: BLE001 - one bad record must not stop the rest
            with Session(engine) as db, db.begin():
                if isinstance(error, OSError):
                    record_check(db, order_id)
                else:
                    reject_record(db, order_id, error)


def request_id(key: str) -> str:
    """vnp_RequestId of a refund: staff can find the send that belongs to an attempt."""
    return hashlib.sha256(key.encode()).hexdigest()[:32]


class VnpayRefunds:
    """VNPay has no list of refunds, so what Tori recorded is compared with querydr."""

    def __init__(self, engine: Engine, client: VnpayClient) -> None:
        self.engine = engine
        self.client = client

    def _payment(self, intent_id: str) -> tuple[UUID, datetime, int]:
        with Session(self.engine) as db:
            capture = db.get_one(CaptureDecision, intent_id)
            order = db.get_one(Order, capture.order_id)
            return order.id, created_at(order), capture.amount_minor

    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        order_id, created, captured = self._payment(intent_id)
        with Session(self.engine) as db:
            attempts = db.execute(
                select(
                    RefundAttempt.provider_refund_id,
                    RefundAttempt.key,
                    RefundAttempt.status,
                    Refund.amount_minor,
                )
                .join(Refund, Refund.id == RefundAttempt.refund_id)
                .where(
                    Refund.settlement_key == intent_id,
                    RefundAttempt.provider_refund_id.is_not(None),
                )
            ).all()
        return ChargeSnapshot(
            intent_id,
            "VND",
            captured,
            False,
            tuple(
                ProviderRefund(
                    provider_id,
                    key,
                    amount,
                    "succeeded"
                    if status == "succeeded"
                    else "failed"
                    if status == "failed"
                    else self._status(order_id, created, provider_id, amount),
                )
                for provider_id, key, status, amount in attempts
                if provider_id is not None
            ),
            idempotent=False,
        )

    def _status(
        self, order_id: UUID, created: datetime, provider_id: str, amount: int
    ) -> RefundStatus:
        number = provider_id.split(":")[1]
        try:
            found = self.client.query(order_id, created, number)
        except (OSError, ValueError):
            # No answer, or one VNPay did not sign about this refund, is an unknown
            # outcome too, so the 23-hour limit still runs.
            return "unknown"
        # The documentation does not promise that querydr answers about a refund. Any other
        # answer proves nothing; after 23 hours a person decides.
        if (
            found is None
            or found.kind not in ("02", "03")
            or found.number != number
            or found.amount_minor != amount
        ):
            return "unknown"
        return refund_status(found.status)

    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
        order_id, created, captured = self._payment(intent_id)
        sent = self.client.refund(
            order_id,
            created,
            request_id=request_id(key),
            number=intent_id.removeprefix("vnpay:"),
            amount_minor=amount_minor,
            full=amount_minor == captured,
        )
        if sent.amount_minor != amount_minor:
            raise ValueError("VNPay refunded a different amount")
        return ProviderRefund(
            f"vnpay:{sent.number}:{request_id(key)}",
            key,
            amount_minor,
            refund_status(sent.status),
        )


def refund_status(status: str) -> RefundStatus:
    if status == "00":
        return "succeeded"
    if status in ("02", "09"):
        return "failed"
    # 05 and 06: with VNPay or the bank, not yet with the customer.
    return "pending" if status in ("01", "05", "06") else "unknown"
