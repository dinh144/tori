from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.account_mail import (
    MailSkipped,
    mail_job_kinds,
    prepare_message,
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


class MailFailures(BaseModel):
    rows: list[FailedMail]
    more: bool


class RetryMail(BaseModel):
    key: Annotated[str, Field(max_length=240, pattern=r"^[a-z0-9_:-]+$")]
    attempts: Annotated[int, Field(gt=0, strict=True)]
    may_send_twice: bool = False


def still_true(db: Session, job: OutboxJob) -> bool:
    """Whether the worker would still write this mail; the rollback leaves no link."""
    attempt = db.begin_nested()
    try:
        return prepare_message(db, job) is not None
    except MailSkipped:
        return False
    finally:
        attempt.rollback()


def can_retry(db: Session, job: OutboxJob) -> bool:
    # Stock alerts are closed and their opt-in is deleted after terminal failure.
    return (
        job.kind != stock_mail_kind
        and job.lease_generation > 0
        and (
            job.status == "unknown"
            or job.payload.get("unsent_through") == job.lease_generation
        )
        and still_true(db, job)
    )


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
                can_retry=can_retry(db, job),
                maybe_sent=job.status == "unknown",
            )
            for job in jobs[:page_size]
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
        or not can_retry(db, job)
    ):
        raise HTTPException(409, detail={"code": "mail_not_retryable"})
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
