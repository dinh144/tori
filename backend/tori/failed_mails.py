"""Mails that finally failed or wait unusually long, and sending a failed one again.

Never the text, a link or a full address: many mails carry a link that signs in."""

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Uuid, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from tori.account_mail import (
    MailMessage,
    mail_kind,
    mail_kinds,
    order_mail_kinds,
    order_mail_lifetime,
    prepare_message,
    recipient_allowed,
    reminder_mail_kind,
)
from tori.admin import Administrator
from tori.admin_audit import Names, audit_change
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, staff_user
from tori.models import Assessment, MailProof, Order, OutboxJob, RepairQuote, User
from tori.rates import database_time

router = APIRouter(prefix="/admin/mails")
# The ordinary tries of one mail take less than ten minutes.
unusual_wait = timedelta(minutes=15)
# By job kind, or by purpose for the mails of an account.
mail_names: dict[str, Names] = {
    "confirm_order": {"vi": "Xác nhận đơn hàng", "en": "Order confirmation"},
    "invite_pickup": {"vi": "Báo hàng đã có để nhận", "en": "Ready for pickup"},
    "notify_shipped": {"vi": "Báo đã gửi hàng", "en": "Parcel sent"},
    "notify_shipped_simulated": {
        "vi": "Báo bắt đầu giao mô phỏng",
        "en": "Simulated delivery started",
    },
    "notify_delivered": {"vi": "Báo đã giao hàng", "en": "Parcel delivered"},
    "notify_returned": {
        "vi": "Báo hàng đã về cửa hàng",
        "en": "Parcel back at the store",
    },
    "notify_missed": {"vi": "Báo chưa giao được", "en": "Delivery missed"},
    "notify_not_delivered": {"vi": "Báo không giao được", "en": "Parcel not delivered"},
    "notify_fit_withdrawal": {
        "vi": "Báo thu hồi xác nhận độ vừa",
        "en": "Fit confirmation withdrawn",
    },
    "notify_warranty": {"vi": "Trả lời bảo hành", "en": "Warranty answer"},
    reminder_mail_kind: {"vi": "Nhắc lịch thử xe", "en": "Test ride reminder"},
    "verify": {"vi": "Xác nhận tài khoản mới", "en": "New account confirmation"},
    "reset": {"vi": "Đặt lại mật khẩu", "en": "Password reset"},
    "access": {"vi": "Liên kết mở đơn hàng", "en": "Link to open an order"},
    "claim": {"vi": "Thêm đơn vào tài khoản", "en": "Add an order to an account"},
    "social_signup": {
        "vi": "Xác nhận đăng ký bằng Google hoặc Facebook",
        "en": "Google or Facebook sign-up confirmation",
    },
    "social_existing": {"vi": "Báo đã có tài khoản", "en": "Account already exists"},
    "staff_invite": {"vi": "Lời mời làm nhân viên", "en": "Staff invitation"},
    "password_changed": {"vi": "Báo đã đổi mật khẩu", "en": "Password changed"},
    "deletion_requested": {
        "vi": "Báo yêu cầu xóa tài khoản",
        "en": "Account deletion requested",
    },
    "trade_in_answer": {"vi": "Trả lời thu cũ đổi mới", "en": "Trade-in answer"},
    "repair_quote": {"vi": "Báo có báo giá sửa chữa", "en": "Repair quote ready"},
    "support_reply": {"vi": "Báo có trả lời hỗ trợ", "en": "Support reply"},
    # The proof is gone, for example with its account.
    mail_kind: {"vi": "Mail tài khoản", "en": "Account mail"},
}
# A failed try may still have arrived, and a second copy of these reads as a second event.
never_repeated = {"notify_missed", "password_changed", "deletion_requested"}

# How the request that asked for a mail counted it for its inbox. The others have no cap.
inbox_caps = {
    **dict.fromkeys(
        ("verify", "access", "claim", "social_signup", "social_existing"), "mail"
    ),
    "reset": "reset",
    "staff_invite": "invite",
    reminder_mail_kind: "test_ride",
}


class FailedMail(BaseModel):
    key: str
    name_vi: str
    name_en: str
    state: Literal["failed", "waiting"]
    # Of the last failed try, else when it was due.
    at: datetime
    tries: int
    reason: str | None
    recipient: str | None
    order_id: UUID | None
    booking_id: UUID | None
    trade_in_id: UUID | None
    can_retry: bool


class MailRetry(BaseModel):
    # What the page showed: an older page cannot start another round.
    tries: int = Field(ge=0, le=2_147_483_647, strict=True)


def masked(email: str | None) -> str | None:
    local, at, domain = (email or "").rpartition("@")
    return f"{local[:1]}•••@{domain}" if at else None


def mail_name(job: OutboxJob, proof: MailProof | None) -> str:
    return proof.purpose if proof is not None else job.kind


def visit_of(payload: dict[str, Any]) -> UUID | None:
    """The visit of a reminder, or the one that a repair quote's page shows."""
    _, found, booking = payload.get("path", "").partition("/workshop/bookings/")
    visit = booking if found else payload.get("booking_id")
    return UUID(visit) if visit else None


@router.get("")
def failed_mails(
    db: Database,
    user: Administrator,
    response: Response,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[FailedMail]:
    response.headers["Cache-Control"] = "no-store"
    late = database_time(db) - unusual_wait
    since = cast(OutboxJob.payload["failing_since"].astext, DateTime(timezone=True))
    contact = func.coalesce(Assessment.request_data["contact"].astext, "")
    rows = db.execute(
        select(
            OutboxJob,
            MailProof,
            func.coalesce(
                MailProof.email,
                Order.snapshot["contact"]["email"].astext,
                # A guest may leave a phone number, which is no address.
                func.coalesce(User.email, contact),
            ),
        )
        .outerjoin(
            MailProof,
            and_(
                OutboxJob.kind == mail_kind,
                MailProof.id == cast(OutboxJob.payload["proof_id"].astext, Uuid),
            ),
        )
        .outerjoin(Order, Order.id == OutboxJob.order_id)
        .outerjoin(
            Assessment,
            and_(
                OutboxJob.kind == reminder_mail_kind,
                Assessment.booking_id
                == cast(OutboxJob.payload["booking_id"].astext, Uuid),
            ),
        )
        # As test_ride_recipient: the address left with the visit comes first.
        .outerjoin(User, and_(User.id == Assessment.principal, ~contact.contains("@")))
        .where(
            OutboxJob.kind.in_(mail_kinds),
            or_(
                OutboxJob.status == "failed",
                and_(
                    OutboxJob.status.in_(("pending", "leased")),
                    or_(OutboxJob.next_run_at < late, since < late),
                ),
            ),
        )
        .order_by(OutboxJob.next_run_at.desc(), OutboxJob.operation_key)
        .offset(offset)
        .limit(50)
    ).all()
    return [
        FailedMail(
            key=job.operation_key,
            name_vi=mail_names[mail_name(job, proof)]["vi"],
            name_en=mail_names[mail_name(job, proof)]["en"],
            state="failed" if job.status == "failed" else "waiting",
            at=job.payload.get("failed_at") or job.next_run_at,
            tries=job.lease_generation,
            reason=job.payload.get("failure"),
            recipient=masked(email),
            order_id=job.order_id,
            booking_id=visit_of(job.payload),
            trade_in_id=job.payload.get("trade_in_id"),
            can_retry=job.status == "failed"
            and mail_name(job, proof) not in never_repeated,
        )
        for job, proof, email in rows
    ]


def quote_answered(db: Session, visit: UUID | None) -> bool:
    """The newest quote of the visit no longer waits, so no mail should announce it."""
    decision = db.scalar(
        select(RepairQuote.decision)
        .where(RepairQuote.assessment_id == visit)
        .order_by(RepairQuote.version.desc())
        .limit(1)
    )
    return decision is not None


def message_now(db: Session, job: OutboxJob) -> MailMessage | None:
    """Asks what the worker asks before it sends, and keeps nothing of the answer."""
    # Every try moves next_run_at, by which the worker tells the age.
    since = job.payload.get("failing_since")
    oldest = database_time(db) - order_mail_lifetime
    old = since is not None and datetime.fromisoformat(since) < oldest
    if old and job.kind in order_mail_kinds:
        return None
    with db.begin_nested() as check:
        message = prepare_message(db, job)
        check.rollback()
    return message


@router.post("/{key}/retry", status_code=204, dependencies=mutation)
def retry_mail(
    key: Annotated[str, Path(max_length=200, pattern=r"^[\w:.-]+$")],
    data: MailRetry,
    request: Request,
    db: Database,
) -> None:
    """Hand a failed mail back to the worker, once for each time it failed."""
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        # Two people who press at once wait here for each other.
        job = db.get(OutboxJob, key, with_for_update=True)
        if job is None or job.kind not in mail_kinds:
            raise HTTPException(404, detail={"code": "mail_not_found"})
        if job.status != "failed":
            raise conflict("mail_not_failed")
        if job.lease_generation != data.tries:
            raise conflict("mail_changed")
        proof = (
            db.get(MailProof, UUID(job.payload["proof_id"]))
            if job.kind == mail_kind
            else None
        )
        name = mail_name(job, proof)
        if name in never_repeated:
            raise conflict("mail_not_repeatable")
        message = message_now(db, job)
        if name == "repair_quote" and quote_answered(db, visit_of(job.payload)):
            message = None
        if message is None:
            raise conflict(
                {
                    mail_kind: "mail_expired",
                    reminder_mail_kind: "mail_visit_passed",
                }.get(job.kind, "mail_outdated")
            )
        cap = inbox_caps.get(name)
        if job.kind == "confirm_order":
            cap = f"order_mail:{db.get_one(Order, job.order_id).principal}"
        if cap and not recipient_allowed(db, message.recipient, cap):
            raise conflict("mail_limit")
        job.status = "pending"
        job.next_run_at = min(job.next_run_at, database_time(db))
        # The worker gives up after five tries; those before this moment no longer count.
        job.payload = {**job.payload, "uncounted_sends": job.lease_generation}
        audit_change(
            db,
            actor.id,
            "mail.retry",
            subject_id=job.operation_key,
            order_id=job.order_id,
            target=mail_names[name],
            changes={"state": ["failed", "pending"]},
        )
