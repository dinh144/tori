import os
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.account_mail import (
    MailSkipped,
    mail_job_kinds,
    prepare_message,
    provider_skips,
    stock_mail_kind,
    uncounted_sends,
)
from tori.admin import Administrator
from tori.admin_audit import audit_change
from tori.auth import require_origin
from tori.db import Database
from tori.models import OutboxJob

router = APIRouter(prefix="/admin/mail-failures")
page_size = 50


class FailedMail(BaseModel):
    key: str
    kind: str
    time: datetime
    attempts: int
    order_id: UUID | None
    can_retry: bool
    maybe_sent: bool
    provider_skips: bool


class MailFailures(BaseModel):
    rows: list[FailedMail]
    more: bool


class RetryMail(BaseModel):
    key: Annotated[str, Field(max_length=240, pattern=r"^[a-z0-9_:-]+$")]
    attempts: Annotated[int, Field(gt=0, strict=True)]
    may_send_twice: bool = False


def retry_refusal(
    db: Session, job: OutboxJob
) -> Literal["mail_not_retryable", "mail_provider_skips"] | None:
    """Why a retry would send nothing, if so."""
    # Stock alerts are closed and their opt-in is deleted after terminal failure.
    if (
        job.kind == stock_mail_kind
        or job.lease_generation == 0
        or (
            job.status != "unknown"
            and job.payload.get("unsent_through") != job.lease_generation
        )
    ):
        return "mail_not_retryable"
    # Written as the worker would; the rollback leaves no link.
    attempt = db.begin_nested()
    try:
        message = prepare_message(db, job)
    except MailSkipped:
        return "mail_provider_skips"
    finally:
        attempt.rollback()
    if message is None:
        return "mail_not_retryable"
    smtp = os.environ.get("TORI_SMTP_CONFIGURED") == "1"
    if provider_skips(message.recipient, message.purpose, smtp=smtp):
        return "mail_provider_skips"
    return None


@router.get("")
def mail_failures(
    db: Database,
    user: Administrator,
    response: Response,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> MailFailures:
    response.headers["Cache-Control"] = "no-store"
    jobs = list(
        db.scalars(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_(mail_job_kinds),
                OutboxJob.status.in_(("failed", "unknown")),
            )
            .order_by(OutboxJob.next_run_at.desc(), OutboxJob.operation_key)
            .offset(offset)
            .limit(page_size + 1)
        )
    )
    return MailFailures(
        rows=[
            FailedMail(
                key=job.operation_key,
                kind=job.kind,
                time=job.next_run_at,
                attempts=job.lease_generation,
                order_id=job.order_id,
                can_retry=refusal is None,
                maybe_sent=job.status == "unknown",
                provider_skips=refusal == "mail_provider_skips",
            )
            for job in jobs[:page_size]
            for refusal in [retry_refusal(db, job)]
        ],
        more=len(jobs) > page_size,
    )


@router.post("/retry", status_code=204)
def retry_mail(
    data: RetryMail, db: Database, user: Administrator, request: Request
) -> None:
    require_origin(request)
    job = db.get(OutboxJob, data.key, with_for_update=True)
    if (
        job is None
        or job.kind not in mail_job_kinds
        or job.status not in ("failed", "unknown")
        or (job.status == "unknown" and not data.may_send_twice)
        or job.lease_generation != data.attempts
    ):
        raise HTTPException(409, detail={"code": "mail_not_retryable"})
    if refusal := retry_refusal(db, job):
        raise HTTPException(409, detail={"code": refusal})
    # Preserve the timestamp for freshness checks and the generation for lease fencing.
    job.payload = {
        **job.payload,
        "retry_offset": job.lease_generation - uncounted_sends(job),
    }
    job.status = "pending"
    audit_change(
        db, user.id, "mail.retry", subject_id=job.operation_key, order_id=job.order_id
    )
    db.commit()
