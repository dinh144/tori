"""Suggest lower prices for slow goods. Only an administrator's answer changes one.

Fixed rules, no model: a size is slow when its oldest unit has been here 60 days and
its stock would last more than 180 days at the pace of the last 90. A price belongs to
the SKU, so every customer sees the same one.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from math import ceil, floor, sqrt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, case, cast, func, literal, select, union_all
from sqlalchemy.orm import Session

from tori.account_mail import demo_activity_domain
from tori.admin_audit import Changes, audit_change, changed, product_names
from tori.auth import require_origin
from tori.availability import sellable_quantity, sellable_variant
from tori.catalogue import Language
from tori.checkout import conflict
from tori.db import Database
from tori.discounts import largest_saving, running_codes
from tori.fulfilment import staff_user
from tori.models import (
    Bike,
    DeskStockMovement,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    PriceDecision,
    PriceLimits,
    Product,
    ProductTranslation,
    RepairStockMovement,
    User,
    Variant,
)
from tori.rates import database_time

router = APIRouter(prefix="/admin")
write = [Depends(require_origin)]

window_days = 90
slow_age_days = 60
slow_cover_days = 180
rest_days = 30
few_sales = 5
price_step = 1_000
# An assumption, shown on the page: a discount of 10% sells 0 to 30% more units.
most_extra_per_percent = 0.03

Thin = Literal["few_sales", "undated_stock", "short_history"]
Range = tuple[int, int]


def stock_age(
    stock: int,
    receipts: Iterable[tuple[datetime, int]],
    first_sale: datetime | None,
    now: datetime,
) -> tuple[int, bool] | None:
    """Days since the oldest unit here arrived, first in first out; receipts newest first.

    False: some units have no recorded arrival, so they are at least this old.
    """
    known = [first_sale] if first_sale else []
    for at, units in receipts:
        stock -= units
        if stock <= 0:
            return (now - at).days, True
        known.append(at)
    return ((now - min(known)).days, False) if known else None


def asked_percent(stock: int, sold: int, age: int) -> int | None:
    """The discount before the administrator's limits; None for goods that sell."""
    cover = stock * min(window_days, age) / sold if sold else None
    if age < slow_age_days or cover is not None and cover <= slow_cover_days:
        return None
    percent = 15 if cover is None or cover > 365 else 10
    return percent + (10 if age >= 365 else 5 if age >= 180 else 0)


def units_range(sold: int, days: int, stock: int, percent: float) -> Range:
    """Units the next 90 days may sell: 80% bounds of a Poisson count, by square root."""
    scale = window_days / days
    low = max(0.0, sqrt(sold) - 0.64) ** 2 * scale
    high = (sqrt(sold + 1) + 0.64) ** 2 * scale
    high *= 1 + percent * most_extra_per_percent
    return min(stock, floor(low)), min(stock, ceil(high))


class Limits(BaseModel):
    max_percent: int = Field(ge=1, le=90)
    lowest_vnd: int = Field(ge=1, le=1_000_000_000_000)
    left_out: list[Annotated[str, Field(max_length=200)]] = Field(max_length=1000)
    revision: int = Field(ge=0, le=2_147_483_646)


class Good(BaseModel):
    slug: str
    name: str


class Line(BaseModel):
    sku: str
    options: dict[str, str]
    stock: int
    sold: int
    # None: no arrival of this size is recorded.
    age_days: int | None
    # The price before the suggestions accepted so far.
    regular_vnd: int
    price_vnd: int
    # None: this size keeps its price.
    new_vnd: int | None


class Outlook(BaseModel):
    """What the next 90 days may bring, from the least to the most."""

    units: Range
    revenue_vnd: Range


class Suggestion(Good):
    """`stock`, `sold` and the outlooks count only the sizes that get a new price."""

    percent: int
    age_days: int
    age_exact: bool
    stock: int
    sold: int
    demo: bool
    thin: list[Thin]
    kept: Outlook
    lowered: Outlook
    lines: list[Line]
    # The largest running discount code would take a new price below the lowest one.
    code_below_floor: bool
    fingerprint: str


class AppliedLine(BaseModel):
    sku: str
    options: dict[str, str]
    old_vnd: int
    price_vnd: int


class Applied(Good):
    """An accepted price that still stands, so it can be taken back."""

    id: int
    lines: list[AppliedLine]


class Page(BaseModel):
    limits: Limits | None
    suggestions: list[Suggestion]
    applied: list[Applied]
    # Goods whose stock has no recorded arrival: too little is known to judge them.
    unknown_age: list[Good]
    goods: list[Good]


class Answer(BaseModel):
    action: Literal["accept", "dismiss"]
    fingerprint: str = Field(min_length=64, max_length=64)


def outlook(units: Range, prices: list[int]) -> Outlook:
    low, high = units
    return Outlook(units=units, revenue_vnd=(low * min(prices), high * max(prices)))


def stands(decision: PriceDecision, prices: dict[str, int | None]) -> bool:
    """No other price was set since; on one that was, an undo would write over it."""
    return all(
        prices.get(sku) == price["new_vnd"] for sku, price in decision.prices.items()
    )


def build_page(db: Session, locale: Language) -> Page:
    now = database_time(db)
    demo_person = f"%@{demo_activity_domain}"
    rows = db.execute(
        select(
            Product.id,
            Product.slug,
            func.coalesce(ProductTranslation.name, Product.slug).label("name"),
            func.coalesce(Bike.demo, False).label("demo"),
            Variant.id.label("variant_id"),
            Variant.sku,
            Variant.options,
            Variant.revision,
            Variant.price_vnd,
            func.coalesce(func.sum(sellable_quantity()), 0).label("stock"),
        )
        .select_from(Product)
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(Bike, Bike.id == Product.bike_id)
        .outerjoin(
            ProductTranslation,
            (ProductTranslation.product_id == Product.id)
            & (ProductTranslation.locale == locale),
        )
        .outerjoin(Inventory, Inventory.variant_id == Variant.id)
        .where(sellable_variant())
        .group_by(Product.id, ProductTranslation.name, Bike.demo, Variant.id)
        .order_by(Product.slug, Variant.id)
    ).all()
    products = defaultdict(list)
    for row in rows:
        products[row.id].append(row)
    goods = [
        Good(slug=sizes[0].slug, name=sizes[0].name) for sizes in products.values()
    ]
    limits = db.get(PriceLimits, 1)
    if limits is None:
        return Page(
            limits=None, suggestions=[], applied=[], unknown_age=[], goods=goods
        )

    receipts: dict[int, list[tuple[datetime, int]]] = defaultdict(list)
    demo = set()
    for variant_id, at, units, is_demo in db.execute(
        select(
            DeskStockMovement.variant_id,
            DeskStockMovement.recorded_at,
            # A positive count correction is no arrival: those units came by then.
            case(
                (DeskStockMovement.action == "receive", DeskStockMovement.delta),
                else_=0,
            ),
            func.lower(User.email).like(demo_person),
        )
        .join(User, User.id == DeskStockMovement.actor_id)
        .where(DeskStockMovement.delta > 0)
        .order_by(DeskStockMovement.recorded_at.desc())
    ):
        receipts[variant_id].append((at, units))
        if is_demo:
            demo.add(variant_id)
    # Goods that left for good: sold and not returned, or fitted in a repair.
    left = union_all(
        select(
            OrderLine.variant_id,
            cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True)).label(
                "at"
            ),
            literal(1, Integer).label("units"),
            func.coalesce(
                func.lower(Order.snapshot["contact", "email"].astext).like(demo_person),
                False,
            ).label("demo"),
        )
        .join(Order, Order.id == OrderLine.order_id)
        .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
        .where(Order.state == "kept", OrderUnit.disposition == "active"),
        select(
            RepairStockMovement.variant_id,
            RepairStockMovement.recorded_at,
            -RepairStockMovement.physical_delta,
            literal(False),
        ).where(RepairStockMovement.physical_delta != 0),
    ).subquery()
    sales = {
        row.variant_id: row
        for row in db.execute(
            select(
                left.c.variant_id,
                func.min(left.c.at).label("first"),
                func.coalesce(
                    func.sum(left.c.units).filter(
                        left.c.at >= now - timedelta(days=window_days)
                    ),
                    0,
                ).label("sold"),
                func.bool_or(left.c.demo).label("demo"),
            ).group_by(left.c.variant_id)
        )
    }
    resting = set()
    regular: dict[str, dict[str, int]] = {}
    accepted: dict[int, PriceDecision] = {}
    for decision in db.scalars(select(PriceDecision).order_by(PriceDecision.id)):
        if decision.decided_at > now - timedelta(days=rest_days):
            resting.add(decision.product_id)
        if decision.action == "accept":
            regular |= decision.prices
            accepted[decision.product_id] = decision
    applied = [
        Applied(
            id=decision.id,
            slug=products[product_id][0].slug,
            name=products[product_id][0].name,
            lines=[
                AppliedLine(
                    sku=size.sku,
                    options=size.options,
                    old_vnd=decision.prices[size.sku]["old_vnd"],
                    price_vnd=size.price_vnd,
                )
                for size in products[product_id]
                if size.sku in decision.prices
            ],
        )
        for product_id, decision in accepted.items()
        if product_id in products
        and stands(decision, {row.sku: row.price_vnd for row in products[product_id]})
    ]

    codes = running_codes(db, now)
    suggestions = []
    unknown = []
    for product_id, sizes in products.items():
        good = Good(slug=sizes[0].slug, name=sizes[0].name)
        if product_id in resting or good.slug in limits.left_out:
            continue
        lines = []
        slow = []
        ages = []
        undated = False
        for size in sizes:
            if size.price_vnd is None or size.stock <= 0:
                continue
            sale = sales.get(size.variant_id)
            last = regular.get(size.sku)
            age = stock_age(
                size.stock,
                receipts[size.variant_id],
                sale.first if sale else None,
                now,
            )
            line = Line(
                sku=size.sku,
                options=size.options,
                stock=size.stock,
                sold=max(0, sale.sold) if sale else 0,
                # Another price since then was somebody's choice: it counts as regular.
                regular_vnd=last["regular_vnd"]
                if last and last["new_vnd"] == size.price_vnd
                else size.price_vnd,
                price_vnd=size.price_vnd,
                new_vnd=None,
                age_days=age[0] if age else None,
            )
            lines.append(line)
            if age is None:
                undated = True
            elif asked_percent(line.stock, line.sold, age[0]) is not None:
                slow.append(line)
                ages.append(age)
        if slow:
            # The oldest; of two equally old, the one that is only a lower bound.
            age_days, age_exact = max(ages, key=lambda age: (age[0], not age[1]))
            asked = asked_percent(
                sum(line.stock for line in slow),
                sum(line.sold for line in slow),
                age_days,
            )
            percent = min(asked or 0, limits.max_percent)
            for line in slow:
                price = -(-line.regular_vnd * (100 - percent) // 100)
                price = max(price, limits.lowest_vnd)
                price = -(-price // price_step) * price_step
                # Under 1% would read as 0% and still use up the rest of 30 days.
                if 100 * price <= 99 * line.price_vnd:
                    line.new_vnd = price
        cheaper = [(line, line.new_vnd) for line in slow if line.new_vnd is not None]
        if not cheaper:
            if undated:
                unknown.append(good)
            continue
        stock = sum(line.stock for line, _ in cheaper)
        sold = sum(line.sold for line, _ in cheaper)
        days = min(window_days, age_days)
        drop = max(100 - 100 * new / line.price_vnd for line, new in cheaper)
        thin: list[Thin] = []
        if sold < few_sales:
            thin.append("few_sales")
        if not all(exact for _, exact in ages):
            thin.append("undated_stock")
        if age_days < window_days:
            thin.append("short_history")
        suggestions.append(
            Suggestion(
                slug=good.slug,
                name=good.name,
                percent=round(
                    max(100 - 100 * new / line.regular_vnd for line, new in cheaper)
                ),
                age_days=age_days,
                age_exact=age_exact,
                stock=stock,
                sold=sold,
                demo=any(
                    size.demo
                    or size.variant_id in demo
                    or size.variant_id in sales
                    and sales[size.variant_id].demo
                    for size in sizes
                ),
                thin=thin,
                kept=outlook(
                    units_range(sold, days, stock, 0),
                    [line.price_vnd for line, _ in cheaper],
                ),
                lowered=outlook(
                    units_range(sold, days, stock, drop), [new for _, new in cheaper]
                ),
                lines=lines,
                code_below_floor=any(
                    new - largest_saving(codes, now, new) < limits.lowest_vnd
                    for _, new in cheaper
                ),
                # What the administrator agrees to: these prices, from these ones.
                fingerprint=hashlib.sha256(
                    json.dumps(
                        [
                            limits.revision,
                            [(size.sku, size.revision) for size in sizes],
                            [(line.sku, new) for line, new in cheaper],
                        ]
                    ).encode()
                ).hexdigest(),
            )
        )
    # The most money standing still comes first.
    suggestions.sort(
        key=lambda row: (
            -sum(line.stock * line.price_vnd for line in row.lines if line.new_vnd)
        )
    )
    return Page(
        limits=Limits.model_validate(limits, from_attributes=True),
        suggestions=suggestions,
        applied=applied,
        unknown_age=unknown,
        goods=goods,
    )


@router.get("/price-suggestions")
def price_suggestions(
    request: Request, response: Response, db: Database, locale: Language = "vi"
) -> Page:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        return build_page(db, locale)


@router.put("/price-limits", dependencies=write)
def set_price_limits(
    data: Limits,
    request: Request,
    response: Response,
    db: Database,
    locale: Language = "vi",
) -> Page:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        # No row to lock before the first save, so wait for one another here.
        db.execute(select(func.pg_advisory_xact_lock(15021, 40)))
        row = db.get(PriceLimits, 1, with_for_update=True)
        revision = row.revision if row is not None else 0
        if revision != data.revision:
            raise conflict("price_limits_changed", revision=revision)
        known = set(db.scalars(select(Product.slug)))
        if not known.issuperset(data.left_out):
            raise HTTPException(422, detail={"code": "unknown_product"})
        changes: Changes = changed(
            {
                "cut_percent": row.max_percent,
                "lowest_vnd": row.lowest_vnd,
                "left_out": row.left_out,
            }
            if row is not None
            else None,
            {
                "cut_percent": data.max_percent,
                "lowest_vnd": data.lowest_vnd,
                "left_out": sorted(set(data.left_out)),
            },
        )
        if row is None:
            row = PriceLimits(id=1)
            db.add(row)
        row.max_percent = data.max_percent
        row.lowest_vnd = data.lowest_vnd
        row.left_out = sorted(set(data.left_out))
        row.revision = revision + 1
        audit_change(db, actor.id, "price.limits", changes=changes)
        db.flush()
        return build_page(db, locale)


@router.post("/price-suggestions/{slug}", dependencies=write)
def answer_suggestion(
    slug: str,
    data: Answer,
    request: Request,
    response: Response,
    db: Database,
    locale: Language = "vi",
) -> Page:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        # One decision at a time, and no other price or limit under it.
        db.get(PriceLimits, 1, with_for_update=True)
        variants = {
            row.sku: row
            for row in db.scalars(
                select(Variant)
                .join(Product, Product.id == Variant.product_id)
                .where(Product.slug == slug)
                .order_by(Variant.id)
                .with_for_update(of=Variant)
            )
        }
        found = next(
            (
                row
                for row in build_page(db, locale).suggestions
                if row.slug == slug and row.fingerprint == data.fingerprint
            ),
            None,
        )
        if found is None:
            raise conflict("suggestion_changed")
        if data.action == "accept" and found.code_below_floor:
            raise conflict("price_below_floor_with_code")
        prices = {}
        for line in found.lines:
            if line.new_vnd is None:
                continue
            prices[line.sku] = {
                "regular_vnd": line.regular_vnd,
                "old_vnd": line.price_vnd,
                "new_vnd": line.new_vnd,
            }
            if data.action == "accept":
                variant = variants[line.sku]
                variant.price_vnd = line.new_vnd
                variant.revision += 1
                audit_change(
                    db,
                    actor.id,
                    "price.accept",
                    subject_id=line.sku,
                    target=product_names(db, variant.product_id, line.sku),
                    details={"old_vnd": line.price_vnd, "new_vnd": line.new_vnd},
                )
        if data.action == "dismiss":
            audit_change(
                db,
                actor.id,
                "price.dismiss",
                subject_id=slug,
                target=product_names(db, variants[found.lines[0].sku].product_id),
            )
        db.add(
            PriceDecision(
                product_id=variants[found.lines[0].sku].product_id,
                action=data.action,
                prices=prices,
            )
        )
        db.flush()
        return build_page(db, locale)


@router.post("/price-decisions/{decision_id}/undo", dependencies=write)
def undo_decision(
    decision_id: Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)],
    request: Request,
    response: Response,
    db: Database,
    locale: Language = "vi",
) -> Page:
    """Gives the sizes of the last accepted price back the one they had before it."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        # As for an answer: one decision at a time, and no other price under it.
        db.get(PriceLimits, 1, with_for_update=True)
        decision = db.get(PriceDecision, decision_id)
        if decision is None:
            raise conflict("price_changed")
        variants = {
            row.sku: row
            for row in db.scalars(
                select(Variant)
                .where(Variant.product_id == decision.product_id)
                .order_by(Variant.id)
                .with_for_update()
            )
        }
        last = db.scalar(
            select(func.max(PriceDecision.id)).where(
                PriceDecision.product_id == decision.product_id,
                PriceDecision.action == "accept",
            )
        )
        if decision.id != last or not stands(
            decision, {sku: row.price_vnd for sku, row in variants.items()}
        ):
            raise conflict("price_changed")
        for sku, price in sorted(decision.prices.items()):
            variants[sku].price_vnd = price["old_vnd"]
            variants[sku].revision += 1
            audit_change(
                db,
                actor.id,
                "price.undo",
                subject_id=sku,
                target=product_names(db, decision.product_id, sku),
                details={"old_vnd": price["new_vnd"], "new_vnd": price["old_vnd"]},
            )
        # Dismissed after all: the goods rest, and their regular price is the old one.
        decision.action = "dismiss"
        db.flush()
        return build_page(db, locale)
