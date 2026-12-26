from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from tori.admin_audit import AuditField, audit_change, changed, fields
from tori.auth import require_origin
from tori.checkout import conflict
from tori.db import Database
from tori.discounts import normalize_code
from tori.fulfilment import staff_user
from tori.models import DiscountCode, DiscountPolicy

router = APIRouter(prefix="/admin")
write = [Depends(require_origin)]


class PolicyUpdate(BaseModel):
    cap_bps: int = Field(ge=0, le=10_000)
    revision: int = Field(gt=0)


class CodeUpdate(BaseModel):
    kind: Literal["percent", "fixed"]
    value: int = Field(gt=0, le=9_223_372_036_854_775_807)
    revision: int = Field(ge=0)
    stackable: bool
    active: bool
    starts_at: datetime
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def valid_window_and_amount(self) -> "CodeUpdate":
        if self.kind == "percent" and self.value > 10_000:
            raise ValueError("Percentage exceeds 100%")
        if (
            self.starts_at.utcoffset() is None
            or self.ends_at is not None
            and (self.ends_at.utcoffset() is None or self.ends_at <= self.starts_at)
        ):
            raise ValueError("Invalid discount window")
        try:
            for moment in (self.starts_at, self.ends_at):
                if moment is not None:
                    moment.astimezone(UTC)
        except OverflowError as error:
            # PostgreSQL would store it, but psycopg cannot read it back.
            raise ValueError("Discount window is outside years 1 to 9999") from error
        return self


class CodeView(CodeUpdate):
    code: str


@router.get("/discount-policy")
def read_policy(request: Request, response: Response, db: Database) -> PolicyUpdate:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        policy = db.get(DiscountPolicy, 1)
        assert policy is not None
        return PolicyUpdate(cap_bps=policy.cap_bps, revision=policy.revision)


@router.put("/discount-policy", dependencies=write)
def update_policy(
    data: PolicyUpdate, request: Request, response: Response, db: Database
) -> PolicyUpdate:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        policy = db.get(DiscountPolicy, 1, with_for_update=True)
        assert policy is not None
        if policy.revision != data.revision:
            raise conflict("discount_policy_changed", revision=policy.revision)
        before = fields(policy, "cap_bps")
        policy.cap_bps = data.cap_bps
        policy.revision += 1
        audit_change(
            db,
            actor.id,
            "discount.policy",
            changes=changed(before, fields(policy, "cap_bps")),
        )
        return PolicyUpdate(cap_bps=policy.cap_bps, revision=policy.revision)


def code_terms(row: DiscountCode) -> dict[AuditField, Any]:
    return {
        "percent_bps": row.value if row.kind == "percent" else None,
        "fixed_vnd": row.value if row.kind == "fixed" else None,
        **fields(row, "stackable", "active", "starts_at", "ends_at"),
    }


def code_view(row: DiscountCode) -> CodeView:
    return CodeView.model_validate(row, from_attributes=True)


@router.get("/discount-codes")
def list_codes(request: Request, response: Response, db: Database) -> list[CodeView]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        rows = db.scalars(select(DiscountCode).order_by(DiscountCode.code))
        return [code_view(row) for row in rows]


@router.put("/discount-codes/{code}", dependencies=write)
def update_code(
    code: str, data: CodeUpdate, request: Request, response: Response, db: Database
) -> CodeView:
    response.headers["Cache-Control"] = "no-store"
    try:
        code = normalize_code(code)
    except ValueError as error:
        raise HTTPException(422, detail={"code": "invalid_discount_code"}) from error
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        db.get(DiscountPolicy, 1, with_for_update=True)
        row = db.get(DiscountCode, code, with_for_update=True)
        revision = row.revision if row is not None else 0
        before = code_terms(row) if row is not None else None
        if revision != data.revision:
            raise conflict("discount_code_changed", revision=revision)
        if row is None:
            row = DiscountCode(code=code)
            db.add(row)
        for field, value in data.model_dump(exclude={"revision"}).items():
            setattr(row, field, value)
        row.revision = revision + 1
        audit_change(
            db,
            actor.id,
            "discount.code",
            subject_id=code,
            target=code,
            changes=changed(before, code_terms(row)),
        )
        return code_view(row)
