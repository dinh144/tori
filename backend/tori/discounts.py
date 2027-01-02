import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from tori.models import DiscountCode, DiscountPolicy, ExchangeRate
from tori.rates import charge_minor

code_pattern = re.compile(r"[A-Z0-9_-]{1,40}")


def normalize_code(value: str) -> str:
    code = unicodedata.normalize("NFKC", value.strip()).upper()
    if code_pattern.fullmatch(code) is None:
        raise ValueError("Invalid discount code")
    return code


def discount_error(code: str, **detail: int | str | list[str]) -> HTTPException:
    return HTTPException(409, detail={"code": code, **detail})


class AppliedCode(BaseModel):
    code: str
    kind: Literal["percent", "fixed"]
    value: int
    revision: int


@dataclass
class DiscountTerms:
    policy: DiscountPolicy
    codes: list[DiscountCode]


def load_discounts(db: Session, codes: list[str]) -> DiscountTerms:
    policy = db.get(DiscountPolicy, 1, with_for_update={"read": True})
    assert policy is not None
    rows = (
        list(
            db.scalars(
                select(DiscountCode)
                .where(DiscountCode.code.in_(codes))
                .order_by(DiscountCode.code)
                .with_for_update(read=True)
            )
        )
        if codes
        else []
    )
    missing = sorted(set(codes) - {row.code for row in rows})
    if missing:
        raise discount_error("discount_unavailable", discount_codes=missing)
    return DiscountTerms(policy, rows)


def discount_total(
    terms: DiscountTerms,
    now: datetime,
    gross_vnd: int,
    gross_minor: int,
    rate: ExchangeRate | None,
) -> tuple[int, list[AppliedCode]]:
    codes = terms.codes
    unavailable = [
        code.code
        for code in codes
        if not code.active
        or code.starts_at > now
        or code.ends_at is not None
        and now >= code.ends_at
    ]
    if unavailable:
        raise discount_error("discount_unavailable", discount_codes=unavailable)
    if len(codes) > 1 and any(not code.stackable for code in codes):
        raise discount_error("discount_not_stackable")

    ordered = sorted(codes, key=lambda code: (code.kind != "percent", code.code))
    with localcontext() as ctx:
        ctx.prec = 64
        remaining = Decimal(gross_vnd)
        for code in ordered:
            if code.kind == "percent":
                remaining *= Decimal(10_000 - code.value) / 10_000
            else:
                remaining = max(Decimal(0), remaining - code.value)
        saving = int((gross_vnd - remaining).to_integral_value(rounding=ROUND_HALF_UP))
        saving_vnd = min(saving, gross_vnd * terms.policy.cap_bps // 10_000)
        saving_minor = (
            gross_minor
            if saving_vnd == gross_vnd
            else min(
                charge_minor(saving_vnd, rate),
                gross_minor * terms.policy.cap_bps // 10_000,
            )
        )

    return saving_minor, [
        AppliedCode.model_validate(
            {
                "code": row.code,
                "kind": row.kind,
                "value": row.value,
                "revision": row.revision,
            }
        )
        for row in ordered
    ]


def running_codes(db: Session, now: datetime) -> DiscountTerms:
    codes = db.scalars(
        select(DiscountCode).where(
            DiscountCode.active,
            DiscountCode.starts_at <= now,
            or_(DiscountCode.ends_at.is_(None), DiscountCode.ends_at > now),
        )
    )
    return DiscountTerms(db.get_one(DiscountPolicy, 1), list(codes))


def largest_saving(running: DiscountTerms, now: datetime, price_vnd: int) -> int:
    """The most that one of these codes takes off a single item at this price."""
    return max(
        (
            discount_total(
                DiscountTerms(running.policy, [code]), now, price_vnd, price_vnd, None
            )[0]
            for code in running.codes
        ),
        default=0,
    )


def allocate_discount(
    groups: list[tuple[int, int]], saving: int
) -> list[tuple[int, int]]:
    """Return (base discount per unit, extra one-cent discounts) ordered as the input."""
    if not saving:
        return [(0, 0) for _ in groups]
    gross = sum(price * quantity for price, quantity in groups)
    bases = [divmod(saving * price, gross) for price, _ in groups]
    left = saving - sum(
        base * quantity for (base, _), (_, quantity) in zip(bases, groups, strict=True)
    )
    extra = [0] * len(groups)
    for i in sorted(range(len(groups)), key=lambda j: (-bases[j][1], j)):
        extra[i] = min(left, groups[i][1])
        left -= extra[i]
        if left == 0:
            break
    return [(base, quantity) for (base, _), quantity in zip(bases, extra, strict=True)]


# Stripe's API reference: "The amount value supports up to eight digits". Its currency
# page allows cards more, so this is the safe reading, not a measured limit.
charge_maximum = 99_999_999


def deposit_for(total: int) -> int:
    """A tenth of the order, rounded up to 1,000 VND."""
    return -(-total // 10_000) * 1_000


def check_charge(total: int, currency: str, positive_line_count: int) -> None:
    if total == 0:
        return
    # Local fixture bounds, to be verified for the merchant's settlement account.
    minimum = {"USD": 50, "VND": 10_000}[currency]
    if total < minimum:
        raise discount_error("charge_below_minimum", limit=minimum, currency=currency)
    if total > charge_maximum:
        raise discount_error(
            "charge_above_maximum", limit=charge_maximum, currency=currency
        )
    max_lines = 100
    if positive_line_count > max_lines:
        raise discount_error("charge_too_many_lines", limit=max_lines)
