import asyncio
import logging
import os
import secrets
import signal
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Event
from typing import Protocol
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Engine, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from tori.address import ascii_domain, normalize_email
from tori.auth import count_attempt, half_hour, token_hash
from tori.models import (
    Appointment,
    Booking,
    FitNotice,
    MailProof,
    MailProofToken,
    Order,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Shipment,
    User,
)

proof_lifetime = timedelta(minutes=30)
# A notice opens nothing, so it may wait out a slow queue.
notice_lifetime = timedelta(hours=24)
mail_kind = "send_mail_proof"
max_mail_attempts = 5
mail_send_deadline = 15.0
first_backoff = timedelta(seconds=15)
longest_backoff = timedelta(minutes=5)
longest_retry_after = timedelta(hours=1)
# Mail without a proof has no expiry of its own: stop this long after the first 429.
throttled_mail_lifetime = timedelta(hours=24)
logger = logging.getLogger(__name__)
# Order mail older than this is old news, for example jobs that waited for this code.
order_mail_lifetime = timedelta(hours=24)
# The shipment status each mail reports; a later status makes the mail stale.
shipment_mail_status = {"notify_shipped": "shipped", "notify_delivered": "delivered"}
order_mail_kinds = (*shipment_mail_status, "invite_pickup", "notify_fit_withdrawal")
# Accounts made by `python -m tori.demo --activity`: their mail closes unsent.
demo_activity_domain = "demo-activity.test"
order_mail_text = {
    "invite_pickup": {
        "vi": (
            "Hàng trong đơn Tori của bạn đã có tại cửa hàng nhận",
            (
                "Hàng của bạn đã có tại cửa hàng nhận. "
                "Mở đơn hàng để chọn hoặc xem giờ nhận."
            ),
        ),
        "en": (
            "The goods of your Tori order are at the pickup store",
            (
                "Your goods are at the pickup store. "
                "Open your order to choose or check your pickup time."
            ),
        ),
    },
    "notify_shipped": {
        "vi": (
            "Đơn hàng Tori của bạn đã được gửi",
            (
                "Một kiện hàng trong đơn đã được gửi đi. "
                "Mở đơn hàng để xem mã vận đơn và ngày dự kiến."
            ),
        ),
        "en": (
            "A shipment of your Tori order has been sent",
            (
                "One shipment of your order is on its way. "
                "Open your order to see the tracking number and estimated date."
            ),
        ),
    },
    "notify_delivered": {
        "vi": (
            "Đơn hàng Tori của bạn đã được giao",
            "Một kiện hàng trong đơn đã được giao. Mở đơn hàng để xem chi tiết.",
        ),
        "en": (
            "A shipment of your Tori order was delivered",
            "One shipment of your order was delivered. Open your order for details.",
        ),
    },
    "notify_fit_withdrawal": {
        "vi": (
            "Tori thu hồi xác nhận độ vừa trong đơn hàng của bạn",
            (
                "Chúng tôi đã thu hồi xác nhận độ vừa dùng cho: {names}.\n"
                "Lý do: {reason}\n"
                "Đừng tự lắp hoặc dùng tiếp phụ tùng theo xác nhận cũ. Cửa hàng cần kiểm tra "
                "trước: mở đơn hàng, rồi nhắn cửa hàng ở trang Hỗ trợ."
            ),
        ),
        "en": (
            "We withdrew a fit confirmation for your Tori order",
            (
                "We withdrew the fit confirmation used for: {names}.\n"
                "Reason: {reason}\n"
                "Do not fit or ride with the part on the strength of it. The shop needs to "
                "check first: open your order, then message the shop on the Support page."
            ),
        ),
    },
    # The withdrawal stopped an order that was still waiting for payment.
    "fit_not_accepted": {
        "vi": (
            "Đơn hàng Tori của bạn đã dừng vì thu hồi xác nhận độ vừa",
            (
                "Chúng tôi đã thu hồi xác nhận độ vừa dùng cho: {names}.\n"
                "Lý do: {reason}\n"
                "Đơn hàng chưa được xác nhận nên đã dừng lại. Đừng thanh toán lại cho đơn "
                "này. Mở đơn hàng để xem trạng thái, hoặc nhắn cửa hàng ở trang Hỗ trợ."
            ),
        ),
        "en": (
            "Your Tori order stopped: a fit confirmation was withdrawn",
            (
                "We withdrew the fit confirmation used for: {names}.\n"
                "Reason: {reason}\n"
                "The order was not confirmed, so it did not go ahead. Do not pay for it "
                "again. Open the order to see its status, or message the shop on the "
                "Support page."
            ),
        ),
    },
}
paths = {
    "verify": "/account/verify",
    "reset": "/account/reset",
    "access": "/account/order-access",
    "claim": "/account/claim",
    "social_signup": "/account/social-confirm",
}
# What happened to an account, for an owner who did not do it.
account_notices = ("password_changed", "deletion_requested")
# These mails carry a plain link and no token.
notices = {
    "social_existing": "/account/login",
    "password_changed": "/account/forgot",
    "deletion_requested": "/account/security",
}
mail_placeholders = {
    "verify": "Email verification",
    "reset": "Password reset",
    "access": "Order access",
    "claim": "Order claim",
    "confirm_order": "Order confirmation",
    "social_signup": "Confirm your email to create your account",
    "social_existing": "Use your usual sign-in",
    "password_changed": (
        "Your Tori password was changed. If this was not you, set a new one"
    ),
    "deletion_requested": (
        "You asked us to delete your Tori account. If this was not you, withdraw it"
    ),
}


@dataclass(frozen=True)
class MailMessage:
    recipient: str
    purpose: str
    link: str = field(repr=False)
    subject: str = ""
    body: str = field(default="", repr=False)


class MailAdapter(Protocol):
    def send(self, message: MailMessage) -> None: ...


class MailRejected(Exception):
    pass


class MailAccessDenied(Exception):
    """Our key is wrong, so every mail would be refused."""


class MailThrottled(Exception):
    def __init__(self, retry_after: timedelta | None = None) -> None:
        self.retry_after = retry_after
        super().__init__("Mailtrap is limiting requests")


def parse_retry_after(value: str | None) -> timedelta | None:
    if value is None:
        return None
    try:
        delay = (
            timedelta(seconds=int(value))
            if value.isdecimal()
            else parsedate_to_datetime(value) - datetime.now(UTC)
        )
    except (ValueError, TypeError, OverflowError):
        return None
    return delay if timedelta(seconds=1) <= delay <= longest_retry_after else None


def backoff(failures: int) -> timedelta:
    return min(first_backoff * (1 << min(failures, 10)), longest_backoff)


@dataclass(frozen=True)
class MailtrapSandbox:
    api_token: str = field(repr=False)
    sandbox_id: str
    base_url: str = "https://sandbox.api.mailtrap.io"

    @classmethod
    def from_env(cls) -> "MailtrapSandbox":
        api_token = os.environ.get("MAILTRAP_API_TOKEN", "").strip()
        sandbox_id = os.environ.get("MAILTRAP_SANDBOX_ID", "").strip()
        if not api_token or not sandbox_id:
            raise ValueError("Set MAILTRAP_API_TOKEN and MAILTRAP_SANDBOX_ID")
        if not sandbox_id.isascii() or not sandbox_id.isdecimal():
            raise ValueError("MAILTRAP_SANDBOX_ID must be numeric")
        return cls(api_token, sandbox_id)

    def send(self, message: MailMessage) -> None:
        loop = asyncio.new_event_loop()
        try:
            status, retry_after = loop.run_until_complete(self._send(message))
        except (httpx.RequestError, TimeoutError):
            raise OSError("Mailtrap request failed") from None
        finally:
            loop.close()
        if status in (401, 403):
            raise MailAccessDenied(
                f"Mailtrap refused access ({status}). "
                "Check MAILTRAP_API_TOKEN and MAILTRAP_SANDBOX_ID"
            )
        if status == 429:
            raise MailThrottled(parse_retry_after(retry_after))
        if status >= 500:
            raise OSError("Mailtrap is temporarily unavailable")
        if not 200 <= status < 300:
            raise MailRejected("Mailtrap rejected the email")

    async def _send(self, message: MailMessage) -> tuple[int, str | None]:
        title = message.subject or mail_placeholders[message.purpose]
        text = (
            f"{message.body}\n\n{message.link}"
            if message.body
            else f"{title}: {message.link}"
        )
        async with (
            asyncio.timeout(mail_send_deadline),
            httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client,
            client.stream(
                "POST",
                f"{self.base_url}/api/send/{self.sandbox_id}",
                headers={"Authorization": f"Bearer {self.api_token}"},
                json={
                    "from": {"email": "tori@example.com"},
                    "to": [{"email": message.recipient}],
                    "subject": title,
                    "text": text,
                },
            ) as response,
        ):
            return response.status_code, response.headers.get("Retry-After")


@dataclass
class FakeMailtrap:
    messages: list[MailMessage] = field(default_factory=list)

    def send(self, message: MailMessage) -> None:
        self.messages.append(message)


# Per half hour and recipient, over every address: one inbox cannot be flooded.
mails_per_recipient = 3


def recipient_allowed(db: Session, email: str, kind: str = "mail") -> bool:
    """Counts one mail to email; callers still answer as if it was sent.

    Reset links pass kind="reset": other mails then cannot use up the owner's
    way back into an account that guesses have locked.
    """
    local, _, domain = normalize_email(email).rpartition("@")
    # One inbox for every +tag and domain spelling: the mail still goes to the
    # address as given.
    local, domain = local.partition("+")[0], ascii_domain(domain)
    if domain in ("gmail.com", "googlemail.com"):
        # Gmail ignores dots and has two names; only the key changes.
        local, domain = local.replace(".", ""), "gmail.com"
    inbox = f"{local}@{domain}"
    key = f"{kind}:{token_hash(inbox).hex()}"
    return count_attempt(db, key, half_hour()) <= mails_per_recipient


def queue_proof(
    db: Session,
    purpose: str,
    email: str,
    *,
    user_id: UUID | None = None,
    order_id: UUID | None = None,
) -> UUID:
    proof_id = uuid4()
    db.add(
        MailProof(
            id=proof_id,
            purpose=purpose,
            email=email,
            user_id=user_id,
            order_id=order_id,
            expires_at=func.clock_timestamp()
            + (notice_lifetime if purpose in account_notices else proof_lifetime),
        )
    )
    db.add(
        OutboxJob(
            operation_key=f"{mail_kind}:{proof_id}",
            kind=mail_kind,
            order_id=order_id,
            payload={"proof_id": str(proof_id)},
        )
    )
    return proof_id


def deliver_mail(engine: Engine, adapter: MailAdapter) -> bool:
    with Session(engine) as db, db.begin():
        now = func.clock_timestamp()
        job = db.scalar(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_((mail_kind, "confirm_order", *order_mail_kinds)),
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
            return False
        if job.lease_generation - uncounted_sends(job) >= max_mail_attempts:
            job.status = "failed"
            job.lease_until = None
            return True
        message = prepare_message(db, job)
        if message is None:
            job.status = "done"
            job.lease_until = None
            return True
        job.status = "leased"
        job.lease_until = now + timedelta(minutes=1)
        job.lease_generation += 1
        key, generation = job.operation_key, job.lease_generation

    error: Exception | None = None
    try:
        adapter.send(message)
    except (MailRejected, MailAccessDenied, MailThrottled, OSError) as failure:
        error = failure
    with Session(engine) as db, db.begin():
        record_send(db, key, generation, error)
    if isinstance(error, MailAccessDenied):
        raise error
    return True


def uncounted_sends(job: OutboxJob) -> int:
    """Leases that ended in a refusal of the account, not of this mail."""
    return int(job.payload.get("uncounted_sends", 0))


def record_send(
    db: Session, key: str, generation: int, error: Exception | None
) -> None:
    job = db.scalar(
        select(OutboxJob)
        .where(
            OutboxJob.operation_key == key,
            OutboxJob.lease_generation == generation,
            OutboxJob.status == "leased",
        )
        .with_for_update()
    )
    if job is None:
        return
    job.lease_until = None
    if error is None or isinstance(error, MailRejected):
        job.status = "done" if error is None else "failed"
        return
    now = db.scalars(select(func.clock_timestamp())).one()
    uncounted = uncounted_sends(job)
    if isinstance(error, MailAccessDenied):
        job.payload = {**job.payload, "uncounted_sends": uncounted + 1}
        job.status = "pending"
    elif isinstance(error, MailThrottled):
        job.next_run_at = now + (error.retry_after or backoff(uncounted))
        payload = {**job.payload, "uncounted_sends": uncounted + 1}
        if job.kind == mail_kind:
            proof = db.get(MailProof, UUID(payload["proof_id"]))
            give_up_at = proof.expires_at if proof is not None else now
        else:
            since = payload.setdefault("throttled_since", now.isoformat())
            give_up_at = datetime.fromisoformat(since) + throttled_mail_lifetime
        job.payload = payload
        job.status = "pending" if job.next_run_at < give_up_at else "failed"
    else:
        attempts = generation - uncounted
        job.next_run_at = now + backoff(attempts - 1)
        job.status = "pending" if attempts < max_mail_attempts else "failed"


def run_mail_worker(engine: Engine, adapter: MailAdapter, stop: Event) -> None:
    while not stop.is_set():
        try:
            delivered = deliver_mail(engine, adapter)
        except SQLAlchemyError as error:
            # The error text can hold mail addresses, so log only its type.
            logger.warning("Mail worker database error: %s", type(error).__name__)
            stop.wait(5)
            continue
        if not delivered:
            stop.wait(1)


def main() -> None:
    from tori.db import database_engine

    try:
        adapter = MailtrapSandbox.from_env()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    stop = Event()

    def request_stop(_signal: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    engine = database_engine()
    try:
        run_mail_worker(engine, adapter, stop)
    except MailAccessDenied as error:
        raise SystemExit(str(error)) from None
    finally:
        engine.dispose()


def is_demo_activity(email: str) -> bool:
    return email.lower().endswith("@" + demo_activity_domain)


def prepare_message(db: Session, job: OutboxJob) -> MailMessage | None:
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    if job.kind == "confirm_order" or job.kind in order_mail_kinds:
        assert job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        contact = order.snapshot.get("contact")
        email = contact.get("email") if isinstance(contact, dict) else None
        if not isinstance(email, str) or not email or is_demo_activity(email):
            return None
        link = f"{origin}/orders/{order.id}"
        if job.kind == "confirm_order":
            return MailMessage(email, "confirm_order", link)
        text = order_mail(db, job, order)
        return None if text is None else MailMessage(email, job.kind, link, *text)
    proof = db.scalar(
        select(MailProof).where(
            MailProof.id == UUID(job.payload["proof_id"]),
            MailProof.used_at.is_(None),
            MailProof.expires_at > func.clock_timestamp(),
        )
    )
    if proof is None or is_demo_activity(proof.email):
        return None
    purpose = proof.purpose
    if (
        purpose == "social_signup"
        and db.scalar(select(User.id).where(func.lower(User.email) == proof.email))
        is not None
    ):
        purpose = "social_existing"
    if purpose in notices:
        return MailMessage(proof.email, purpose, f"{origin}{notices[purpose]}")
    token = secrets.token_urlsafe(32)
    db.add(MailProofToken(token_hash=token_hash(token), proof_id=proof.id))
    return MailMessage(
        proof.email, proof.purpose, f"{origin}{paths[proof.purpose]}#token={token}"
    )


def order_mail(db: Session, job: OutboxJob, order: Order) -> tuple[str, str] | None:
    """Subject and text in the order's language, or None if no longer true."""
    # Imported late: fulfilment reaches this module through order_access.
    from tori.fulfilment import pickup_open, pickup_units_active

    # A job that was never retried still carries the time it was queued.
    now = db.scalars(select(func.clock_timestamp())).one()
    if job.next_run_at < now - order_mail_lifetime:
        return None
    text = job.kind
    names: list[str] = []
    if job.kind == "notify_fit_withdrawal":
        evidence_id = int(job.payload["evidence_id"])
        notices = db.execute(
            select(Booking.name, FitNotice.resolution)
            .join(FitNotice, FitNotice.booking_id == Booking.id)
            .where(Booking.order_id == order.id, FitNotice.evidence_id == evidence_id)
            .order_by(Booking.name)
        ).all()
        if notices:
            units = set(
                db.scalars(
                    select(OrderUnit.disposition)
                    .join(OrderLine)
                    .where(OrderLine.order_id == order.id)
                )
            )
            names = [name for name, resolution in notices if resolution is None]
            cancelled = bool(units) and "active" not in units
            if order.state != "kept" or cancelled or not names:
                return None
        elif order.abandoned:
            text = "fit_not_accepted"
            names = list(
                db.scalars(
                    select(Booking.name)
                    .where(
                        Booking.order_id == order.id,
                        Booking.fit_pin == str(evidence_id),
                    )
                    .order_by(Booking.name)
                )
            )
        else:
            return None
    elif order.state != "kept":
        return None
    elif job.kind == "invite_pickup":
        appointment = db.get(Appointment, order.id)
        if (
            not pickup_units_active(db, order)
            or (appointment is not None and appointment.state == "collected")
            # Without an appointment the mail asks to choose a time, which stays true.
            or (appointment is not None and not pickup_open(db, order, now))
        ):
            return None
    else:
        shipment = db.get(Shipment, UUID(job.payload["shipment_id"]))
        if shipment is None or shipment.status != shipment_mail_status[job.kind]:
            return None
    request = order.snapshot.get("request")
    english = isinstance(request, dict) and request.get("locale") == "en"
    subject, body = order_mail_text[text]["en" if english else "vi"]
    return subject, body.format(
        names=", ".join(dict.fromkeys(names)), reason=job.payload.get("reason", "")
    )


if __name__ == "__main__":
    main()
