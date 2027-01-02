"""Money reported by SePay (test mode): its webhook, its API for lost reports, and the
transfers that name no order.

https://developer.sepay.vn/en/sepay-webhooks/xac-thuc (signature)
https://developer.sepay.vn/en/sepay-webhooks/tich-hop-webhook (payload, answer)
https://developer.sepay.vn/en/sepay-api/v2/giao-dich/danh-sach (list of transactions)
"""

import hashlib
import hmac
import logging
import os
import re
from datetime import datetime, timedelta
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine, and_, case, func, or_, select
from sqlalchemy.orm import Session

from tori.admin import Administrator
from tori.admin_audit import audit_change
from tori.bank_transfer import bank_account, named_order, webhook_secret
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, staff_user
from tori.models import BankTransfer, CaptureDecision, Payment
from tori.orders import (
    close_without_capture,
    decide_capture,
    locked_order,
    reverse_capture,
)
from tori.rates import database_time, local_time

router = APIRouter()
log = logging.getLogger(__name__)
max_age = 300
max_body = 64_000
# The host of the test mode only: a live token does not work there.
api_url = "https://userapi-sandbox.sepay.vn/v2/transactions"
transport: httpx.BaseTransport | None = None  # Tests put a double here.
time_format = "%Y-%m-%d %H:%M:%S"


def bank_time(value: str) -> str:
    datetime.strptime(value, time_format)
    return value


BankTime = Annotated[str, AfterValidator(bank_time)]
Amount = Annotated[int, Field(strict=True, gt=0, lt=2**63)]


class Report(BaseModel):
    """The body of the webhook."""

    id: int = Field(strict=True, gt=0)
    transactionDate: BankTime
    accountNumber: str
    subAccount: str | None = None
    content: str
    transferType: Literal["in", "out"]
    transferAmount: Amount
    referenceCode: str | None = None


class Listed(BaseModel):
    """One row of the API: the same transfer has another id here."""

    id: str = Field(min_length=1, max_length=100)
    transaction_date: BankTime
    account_number: str
    va: str | None = None
    transaction_content: str
    transfer_type: Literal["in", "out"]
    amount_in: int = Field(strict=True, ge=0, lt=2**63)
    reference_number: str | None = None


def clean(text: str | None) -> str:
    # PostgreSQL refuses NUL, and a refused report would lose sight of the money.
    return (text or "").replace("\0", "")[:500]


def record_transfer(
    db: Session,
    key: str,
    *,
    amount: int,
    accounts: tuple[str | None, ...],
    content: str,
    reference: str,
    at: str,
) -> None:
    """Count money that came in once, and pay the order it names if it fits exactly."""
    # Reports of one transfer wait for each other, whichever way they came.
    db.execute(select(func.pg_advisory_xact_lock(15051, amount % 2**31)))
    channel = key.partition(":")[0]
    transferred_at = datetime.strptime(at, time_format).replace(tzinfo=local_time)
    account = bank_account()
    ours = account is not None and account.number in accounts
    order_id = named_order(db, content) if ours else None
    # Pair reference-less reports by amount, order and second.
    alike = and_(
        BankTransfer.transferred_at == transferred_at,
        BankTransfer.order_id.is_not_distinct_from(order_id),
    )
    if (
        db.scalar(
            select(BankTransfer.id).where(
                or_(BankTransfer.id == key, BankTransfer.other_report_id == key)
            )
        )
        is not None
    ):
        return
    # A report without a reference can have taken the pair of this one: then this one
    # stands for the other transfer, whose reference is still unknown.
    if reference and db.scalar(
        select(BankTransfer.id)
        .where(
            BankTransfer.amount_minor == amount,
            BankTransfer.reference == reference,
            BankTransfer.other_report_id.is_not(None),
            alike,
        )
        .limit(1)
    ):
        reference = ""
    match = db.scalar(
        select(BankTransfer)
        .where(
            BankTransfer.amount_minor == amount,
            ~BankTransfer.id.startswith(f"{channel}:"),
            BankTransfer.other_report_id.is_(None),
            or_(
                BankTransfer.reference == reference,
                and_(BankTransfer.reference == "", alike),
            )
            if reference
            else alike,
        )
        .order_by(
            case((BankTransfer.reference == reference, 0), else_=1), BankTransfer.id
        )
        .limit(1)
    )
    if match is not None:
        match.other_report_id = key
        match.reference = match.reference or reference
        return
    transfer = BankTransfer(
        id=key,
        reference=reference,
        amount_minor=amount,
        transferred_at=transferred_at,
        order_id=order_id,
        content=content if order_id is None else None,
        outcome="unmatched",
    )
    if order_id is not None:
        order = locked_order(db, order_id)
        payment = db.get(Payment, order_id, with_for_update=True)
        assert order is not None and payment is not None
        if order.state == "pending" and database_time(db) >= order.deadline:
            close_without_capture(db, order_id)
        sold = db.scalar(
            select(CaptureDecision.settlement_key).where(
                CaptureDecision.order_id == order_id, CaptureDecision.outcome == "sale"
            )
        )
        settlement = f"bank:{key}"
        if sold is not None:
            transfer.outcome = "second"
        elif order.state != "pending":
            transfer.outcome = "late"
        elif amount != payment.expected_minor:
            transfer.outcome = "wrong_amount"
        elif (
            decide_capture(
                db, order_id, settlement, amount, payment.currency, source="bank"
            )
            == "sale"
        ):
            transfer.outcome = "paid"
        else:
            transfer.outcome = "not_kept"
        if transfer.outcome not in ("paid", "not_kept"):
            reverse_capture(
                db,
                order,
                settlement,
                amount,
                source="bank",
                reason=f"bank_{transfer.outcome}",
            )
    db.add(transfer)
    # Named here and in the staff pages by its key, never by its words.
    log.info("Bank transfer %s: %s", key, transfer.outcome)


def verified(body: bytes, signature: str, timestamp: str, now: datetime) -> bool:
    if not re.fullmatch(r"[0-9]{1,12}", timestamp):
        return False
    digest = hmac.new(
        webhook_secret().encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return (
        hmac.compare_digest(f"sha256={digest}".encode(), signature.encode())
        and abs(now.timestamp() - int(timestamp)) <= max_age
    )


async def raw_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_body:
            raise HTTPException(413, detail={"code": "webhook_too_large"})
        body.extend(chunk)
    return bytes(body)


# Not async: waiting for an order's lock must not stop the other requests.
@router.post("/webhooks/sepay")
def sepay_webhook(
    request: Request, body: Annotated[bytes, Depends(raw_body)], db: Database
) -> dict[str, bool]:
    if bank_account() is None:
        raise HTTPException(503, detail={"code": "bank_transfer_disabled"})
    with db.begin():
        if not verified(
            body,
            request.headers.get("x-sepay-signature", ""),
            request.headers.get("x-sepay-timestamp", ""),
            database_time(db),
        ):
            raise HTTPException(401, detail={"code": "invalid_webhook"})
        try:
            report = Report.model_validate_json(body)
        except ValidationError:
            log.error("A signed SePay report could not be read")
            raise HTTPException(400, detail={"code": "invalid_webhook"}) from None
        if report.transferType == "in":
            record_transfer(
                db,
                f"webhook:{report.id}",
                amount=report.transferAmount,
                accounts=(report.accountNumber, report.subAccount),
                content=clean(report.content),
                reference=clean(report.referenceCode),
                at=report.transactionDate,
            )
    # SePay sends it again unless it reads exactly this.
    return {"success": True}


def record_listed(engine: Engine, row: Listed) -> None:
    reference = clean(row.reference_number)
    # Without a reference nobody can tell it from one the webhook reported.
    if row.transfer_type != "in" or not row.amount_in or not reference:
        return
    with Session(engine) as db, db.begin():
        record_transfer(
            db,
            f"api:{row.id}",
            amount=row.amount_in,
            accounts=(row.account_number, row.va),
            content=clean(row.transaction_content),
            reference=reference,
            at=row.transaction_date,
        )


def fetch_missed(engine: Engine) -> None:
    """Ask SePay for the transfers of the last day, in case a webhook got lost."""
    token = os.environ.get("SEPAY_API_TOKEN", "")
    if not token or bank_account() is None:
        return
    since = datetime.now(local_time) - timedelta(days=1)
    with httpx.Client(transport=transport, timeout=10) as client:
        # shortcut: 1,000 transfers a day; keep the last id (since_id) if there are more.
        for page in range(1, 11):
            answer = client.get(
                api_url,
                headers={"Authorization": f"Bearer {token}"},
                params={
                    "transaction_date_from": since.strftime(time_format),
                    "transfer_type": "in",
                    "per_page": 100,
                    "page": page,
                },
            )
            if answer.status_code != 200:
                raise OSError(f"SePay answered {answer.status_code}")
            try:
                found = answer.json()
                rows = found["data"]
                if not isinstance(rows, list):
                    raise TypeError
                more = found["meta"]["pagination"]["has_more"] is True
            except (KeyError, TypeError, ValueError):
                # Without the cause: it repeats the rows.
                raise ValueError("SePay's list could not be read") from None
            for row in rows:
                try:
                    record_listed(engine, Listed.model_validate(row))
                except Exception as error:  # noqa: BLE001 - keep reading the other rows
                    # An error can quote the row, so log only the class.
                    log.error("A listed transfer failed: %s", type(error).__name__)
            if not more:
                break


class UnmatchedView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    amount_minor: int
    reference: str
    content: str
    transferred_at: datetime


class Closing(BaseModel):
    # Sent back to the payer, or money that was never for an order.
    outcome: Literal["returned", "not_an_order"]


@router.get("/admin/bank-transfers")
def unmatched_transfers(
    db: Database, user: Administrator, response: Response
) -> list[UnmatchedView]:
    """Money that names no order, oldest first."""
    response.headers["Cache-Control"] = "no-store"
    return [
        UnmatchedView.model_validate(row)
        for row in db.scalars(
            select(BankTransfer)
            .where(BankTransfer.outcome == "unmatched")
            .order_by(BankTransfer.received_at, BankTransfer.id)
            .limit(50)
        )
    ]


@router.post(
    "/admin/bank-transfers/{transfer_id}/close", status_code=204, dependencies=mutation
)
def close_transfer(
    transfer_id: str, data: Closing, request: Request, db: Database
) -> None:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        row = db.get(BankTransfer, transfer_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "bank_transfer_not_found"})
        if row.outcome == data.outcome:
            return
        if row.outcome != "unmatched":
            raise conflict("bank_transfer_closed")
        row.outcome, row.content = data.outcome, None
        audit_change(
            db,
            actor.id,
            "bank_transfer.close",
            subject_id=row.id,
            # "returned" alone is what a parcel does in the log.
            changes={
                "amount_vnd": [row.amount_minor],
                "state": [
                    "unmatched",
                    "returned_to_payer" if row.outcome == "returned" else row.outcome,
                ],
            },
        )
