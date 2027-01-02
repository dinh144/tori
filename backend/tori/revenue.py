"""Revenue over time for administrators.

Revenue is what `/api/admin/revenue` counts: money taken for sales, less refunds that
went through. Money counts on the shop's day it was received, a refund on the day it was
paid back, so the figures of all days add up to the all-time total.
"""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import (
    CTE,
    BigInteger,
    ColumnElement,
    Date,
    DateTime,
    Text,
    case,
    cast,
    column,
    func,
    literal,
    null,
    or_,
    select,
    true,
    tuple_,
    union,
    union_all,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from tori.account_mail import by_demo_customer
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    BankTransfer,
    Booking,
    CaptureDecision,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    Product,
    Refund,
    RefundAttempt,
    RefundUnit,
    ReturnClaim,
    Shipment,
    Store,
    Variant,
)
from tori.rates import database_time, local_time

router = APIRouter(prefix="/admin")
Period = Literal["30d", "12w", "6m"]
# Days in one step and steps in the period. Whole blocks that end today, so the last
# bar and the period before are as long as the others.
ReportPeriod = Literal[Period, "7d"]
steps: dict[ReportPeriod, tuple[int, int]] = {
    "7d": (1, 7),
    "30d": (1, 30),
    "12w": (7, 12),
    "6m": (7, 26),
}


class Takings(BaseModel):
    captured_sales_minor: int
    settled_sale_refunds_minor: int
    net_minor: int
    # Orders paid, not placed.
    orders: int


class Totals(Takings):
    average_order_minor: int | None


class Point(Takings):
    first_day: date
    last_day: date


class StorePart(Takings):
    # None: money of no single store, and `kind` says which: "delivery" or "unexplained".
    store_id: int | None
    kind: str | None
    name_vi: str | None
    name_en: str | None


class KindPart(Takings):
    # A product kind, "service", "delivery" or "unexplained".
    kind: str


class CurrencyReport(BaseModel):
    currency: str
    current: Totals
    previous: Totals
    points: list[Point]
    stores: list[StorePart]
    kinds: list[KindPart]


class Seller(BaseModel):
    sku: str
    name: str
    units: int


class RevenueReport(BaseModel):
    best_sellers: list[Seller]
    first_day: date
    last_day: date
    previous_first_day: date
    previous_last_day: date
    step_days: int
    # The shop holds paid demo orders, also when they are left out here.
    has_demo: bool
    currencies: list[CurrencyReport]


def is_demo_sale() -> ColumnElement[bool]:
    return CaptureDecision.order_id.in_(select(Order.id).where(by_demo_customer()))


def cash_handover() -> ColumnElement[bool]:
    return or_(
        OrderHistory.operation == "collect",
        OrderHistory.operation.startswith("deliver:"),
    )


def refund_handover() -> ColumnElement[bool]:
    return OrderHistory.operation.in_(
        (
            "cash:refund:" + cast(Refund.id, Text),
            "cash:by_hand:" + cast(Refund.id, Text),
        )
    )


def order_money_date() -> ColumnElement[datetime]:
    return func.coalesce(func.order_placed_at(Order.snapshot), Order.deadline)


def settlements(
    demo: bool,
    *,
    sales_only: bool = True,
    capture_scope: ColumnElement[bool] | None = None,
) -> tuple[CTE, CTE]:
    """The capture and settled refund ledger, before choosing a period."""
    collected = (
        select(func.min(OrderHistory.recorded_at))
        .where(
            OrderHistory.order_id == CaptureDecision.order_id,
            cash_handover(),
        )
        .scalar_subquery()
    )
    # In one go: each look into the snapshot unpacks the whole of it again.
    placed = (
        func.jsonb_to_record(Order.snapshot)
        .table_valued(
            column("quote", JSONB), column("reserved_at", DateTime(timezone=True))
        )
        .render_derived(with_types=True)
        .lateral("placed")
    )
    sales_query = (
        select(
            CaptureDecision.settlement_key,
            CaptureDecision.order_id,
            CaptureDecision.source,
            CaptureDecision.outcome,
            func.coalesce(Payment.currency, Order.currency).label("currency"),
            CaptureDecision.amount_minor.label("amount"),
            (
                func.coalesce(
                    cast(placed.c.quote["deposit_minor"].astext, BigInteger),
                    0,
                )
                > 0
            ).label("split"),
            # Of a deposit order the rest at the store pays from here on.
            case(
                (CaptureDecision.source == "cash", Payment.expected_minor), else_=0
            ).label("start"),
            func.coalesce(
                cast(placed.c.quote["fee_minor"].astext, BigInteger), 0
            ).label("fee"),
            # shortcut: no capture time is stored, so a card counts from the order
            # (charged within the 30-minute hold), as in `warranty.purchased`.
            func.coalesce(
                case((CaptureDecision.source == "cash", collected)),
                BankTransfer.transferred_at,
                placed.c.reserved_at,
                Order.deadline,
            ).label("at"),
            BankTransfer.id.label("transfer_id"),
        )
        .join(Order, Order.id == CaptureDecision.order_id)
        .join(placed, true())
        .outerjoin(
            BankTransfer, ("bank:" + BankTransfer.id) == CaptureDecision.settlement_key
        )
    )
    if sales_only:
        sales_query = sales_query.join(
            Payment, Payment.order_id == CaptureDecision.order_id
        ).where(CaptureDecision.outcome == "sale")
    else:
        sales_query = sales_query.outerjoin(
            Payment, Payment.order_id == CaptureDecision.order_id
        )
    if not demo:
        sales_query = sales_query.where(~by_demo_customer())
    if capture_scope is not None:
        sales_query = sales_query.where(capture_scope)
    all_sales = sales_query.cte("all_sales")
    manual_refund = (
        select(
            OrderHistory.recorded_at,
            cast(OrderHistory.details["amount_minor"].astext, BigInteger).label(
                "amount"
            ),
        )
        .where(
            OrderHistory.order_id == Refund.order_id,
            refund_handover(),
        )
        .order_by(OrderHistory.recorded_at, OrderHistory.id)
        .limit(1)
        .lateral()
    )
    sent = (
        select(
            func.max(
                func.coalesce(RefundAttempt.succeeded_at, RefundAttempt.first_sent_at)
            )
        )
        .where(
            RefundAttempt.refund_id == Refund.id, RefundAttempt.status == "succeeded"
        )
        .scalar_subquery()
    )
    all_refunds = (
        select(
            Refund.id,
            Refund.order_id,
            Refund.booking_id,
            all_sales.c.currency,
            Refund.amount_minor.label("amount"),
            case((Refund.includes_delivery_fee, all_sales.c.fee), else_=0).label("fee"),
            manual_refund.c.amount.label("manual_amount"),
            func.coalesce(manual_refund.c.recorded_at, sent).label("evidence_at"),
            func.coalesce(
                manual_refund.c.recorded_at, sent, Refund.next_attempt_at
            ).label("at"),
        )
        .join(all_sales, all_sales.c.settlement_key == Refund.settlement_key)
        .outerjoin(manual_refund, true())
        .where(Refund.status == "succeeded")
        .cte("all_refunds")
    )
    return all_sales, all_refunds


def has_demo_sales(db: Session) -> bool:
    return bool(
        db.scalar(
            select(
                select(CaptureDecision.settlement_key)
                .where(CaptureDecision.outcome == "sale", is_demo_sale())
                .exists()
            )
        )
    )


def money(demo: bool, start: datetime, end: datetime) -> CTE:
    """Sales and settled refunds from `start` until `end`, cut into the parts of one
    store and one kind."""
    all_sales, all_refunds = settlements(demo)
    # Cut to the period before the items are looked up. A refund may be of an older sale.
    sales, refunds = (
        select(rows).where(rows.c.at >= start, rows.c.at < end).cte(name)
        for rows, name in ((all_sales, "sales"), (all_refunds, "settled_refunds"))
    )
    units = (
        select(
            OrderUnit.id,
            OrderLine.order_id,
            func.coalesce(OrderUnit.pickup_store_id, Shipment.store_id).label("store"),
            Product.kind,
            OrderUnit.net_minor.label("net"),
            func.coalesce(
                func.sum(OrderUnit.net_minor).over(
                    partition_by=OrderLine.order_id,
                    order_by=OrderUnit.id,
                    rows=(None, -1),
                ),
                0,
            ).label("before"),
        )
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .join(Variant, Variant.id == OrderLine.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .outerjoin(Shipment, Shipment.id == OrderUnit.shipment_id)
        .where(
            OrderLine.order_id.in_(
                union(select(sales.c.order_id), select(refunds.c.order_id))
            ),
            # The item given in exchange carries the price from here on.
            OrderUnit.id.not_in(
                select(ReturnClaim.unit_id).where(ReturnClaim.status == "exchanged")
            ),
        )
        .cte("sold_units")
    )
    nothing = literal(0, BigInteger)
    no_store = cast(null(), OrderUnit.pickup_store_id.type)
    # The deposit pays for the first items and the store for the rest, so that two
    # payments of one order do not count its items twice.
    share = case(
        (
            sales.c.split,
            func.greatest(
                func.least(units.c.before + units.c.net, sales.c.start + sales.c.amount)
                - func.greatest(units.c.before, sales.c.start),
                0,
            ),
        ),
        else_=units.c.net,
    )
    sold = (
        select(sales.c.settlement_key, func.sum(share).label("net"))
        .join(units, units.c.order_id == sales.c.order_id)
        .group_by(sales.c.settlement_key)
        .subquery()
    )
    part = func.coalesce(RefundUnit.amount_minor, units.c.net)
    booked = (
        select(Booking.order_id, func.sum(Booking.net_minor).label("net"))
        .group_by(Booking.order_id)
        .subquery()
    )
    returned = (
        select(RefundUnit.refund_id, func.sum(part).label("net"))
        .join(units, units.c.id == RefundUnit.unit_id)
        .group_by(RefundUnit.refund_id)
        .subquery()
    )
    # Zero, unless the shop's own records disagree: shown, never put under a wrong name.
    sale_rest = (
        sales.c.amount
        - sales.c.fee
        - func.coalesce(sold.c.net, 0)
        - func.coalesce(booked.c.net, 0)
    )
    refund_rest = refunds.c.amount - refunds.c.fee - func.coalesce(returned.c.net, 0)
    no_order = cast(null(), Order.id.type)
    return union_all(
        select(
            sales.c.currency,
            sales.c.at,
            sales.c.order_id,
            units.c.store,
            units.c.kind,
            share.label("sale"),
            nothing.label("refund"),
        ).join(units, units.c.order_id == sales.c.order_id),
        select(
            sales.c.currency,
            sales.c.at,
            sales.c.order_id,
            Booking.store_id,
            literal("service"),
            Booking.net_minor,
            nothing,
        )
        .join(Booking, Booking.order_id == sales.c.order_id)
        .where(Booking.net_minor > 0),
        select(
            sales.c.currency,
            sales.c.at,
            sales.c.order_id,
            no_store,
            literal("delivery"),
            sales.c.fee,
            nothing,
        ).where(sales.c.fee != 0),
        select(
            sales.c.currency,
            sales.c.at,
            sales.c.order_id,
            no_store,
            literal("unexplained"),
            sale_rest,
            nothing,
        )
        .outerjoin(sold, sold.c.settlement_key == sales.c.settlement_key)
        .outerjoin(booked, booked.c.order_id == sales.c.order_id)
        .where(sale_rest != 0),
        select(
            refunds.c.currency,
            refunds.c.at,
            no_order,
            units.c.store,
            units.c.kind,
            nothing,
            part,
        )
        .join(RefundUnit, RefundUnit.refund_id == refunds.c.id)
        .join(units, units.c.id == RefundUnit.unit_id),
        select(
            refunds.c.currency,
            refunds.c.at,
            no_order,
            Booking.store_id,
            literal("service"),
            nothing,
            refunds.c.amount,
        ).join(Booking, Booking.id == refunds.c.booking_id),
        select(
            refunds.c.currency,
            refunds.c.at,
            no_order,
            no_store,
            literal("delivery"),
            nothing,
            refunds.c.fee,
        ).where(refunds.c.fee != 0),
        select(
            refunds.c.currency,
            refunds.c.at,
            no_order,
            no_store,
            literal("unexplained"),
            nothing,
            refund_rest,
        )
        .outerjoin(returned, returned.c.refund_id == refunds.c.id)
        .where(refunds.c.booking_id.is_(None), refund_rest != 0),
    ).cte("money")


def takings(row: Any) -> dict[str, int]:
    sales, refunds = (int(row.sales), int(row.refunds)) if row else (0, 0)
    return {
        "captured_sales_minor": sales,
        "settled_sale_refunds_minor": refunds,
        "net_minor": sales - refunds,
        "orders": row.orders if row else 0,
    }


def totals(row: Any) -> Totals:
    values = takings(row)
    orders = values["orders"]
    average = values["captured_sales_minor"] // orders if orders else None
    return Totals(**values, average_order_minor=average)


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, local_time)


def revenue_report(
    db: Session, today: date, period: ReportPeriod, demo: bool
) -> RevenueReport:
    step, count = steps[period]
    first = today - timedelta(days=step * count - 1)
    before = first - timedelta(days=step * count)
    entry = money(demo, midnight(before), midnight(today + timedelta(days=1)))
    day = cast(func.timezone(local_time.key, entry.c.at), Date)
    dated = select(
        entry,
        # Steps 0 to count - 1 are the period before.
        ((day - cast(before, Date)) // step).label("step"),
        (day >= first).label("now"),
        case((entry.c.store.is_(None), entry.c.kind)).label("storeless"),
    ).subquery()
    keys = (dated.c.currency, dated.c.now)
    parts = (dated.c.step, dated.c.store, dated.c.kind)
    rows = db.execute(
        select(
            *keys,
            *parts,
            dated.c.storeless,
            func.grouping(*parts).label("cut"),
            func.sum(dated.c.sale).label("sales"),
            func.sum(dated.c.refund).label("refunds"),
            func.count(dated.c.order_id.distinct()).label("orders"),
        ).group_by(
            func.grouping_sets(
                tuple_(*keys),
                tuple_(*keys, dated.c.step),
                tuple_(*keys, dated.c.store, dated.c.storeless),
                tuple_(*keys, dated.c.kind),
            )
        )
    ).all()
    stores = {row.id: row for row in db.scalars(select(Store))}

    def currency_report(currency: str) -> CurrencyReport:
        def cut(number: int, now: bool = True) -> Iterator[Any]:
            """Rows of one grouping set: a bit of `cut` is on for a column left out."""
            return (
                row
                for row in rows
                if (row.currency, row.cut, row.now) == (currency, number, now)
            )

        by_step = {row.step - count: row for row in cut(0b011)}
        return CurrencyReport(
            currency=currency,
            current=totals(next(cut(0b111), None)),
            previous=totals(next(cut(0b111, now=False), None)),
            points=[
                Point(
                    first_day=first + timedelta(days=step * number),
                    last_day=first + timedelta(days=step * (number + 1) - 1),
                    **takings(by_step.get(number)),
                )
                for number in range(count)
            ],
            stores=[
                StorePart(
                    store_id=row.store,
                    kind=row.storeless,
                    name_vi=stores[row.store].name_vi if row.store else None,
                    name_en=stores[row.store].name_en if row.store else None,
                    **takings(row),
                )
                for row in sorted(
                    cut(0b101), key=lambda row: (row.store or 2**31, row.storeless)
                )
            ],
            kinds=[
                KindPart(kind=row.kind, **takings(row))
                for row in sorted(
                    cut(0b110), key=lambda row: (row.refunds - row.sales, row.kind)
                )
            ],
        )

    sales, _ = settlements(demo)
    # A deposit order is paid twice; its units count once, with the first payment.
    paid_at = func.min(sales.c.at)
    paid = (
        select(sales.c.order_id)
        .group_by(sales.c.order_id)
        .having(
            paid_at >= midnight(first), paid_at < midnight(today + timedelta(days=1))
        )
    )
    units = func.count(OrderUnit.id)
    sellers = (
        select(OrderLine.sku, func.max(OrderLine.name), units)
        .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
        .where(OrderLine.order_id.in_(paid), OrderUnit.disposition == "active")
        .group_by(OrderLine.sku)
        .order_by(units.desc(), OrderLine.sku)
        .limit(5)
    )
    return RevenueReport(
        best_sellers=[
            Seller(sku=sku, name=name, units=count_sold)
            for sku, name, count_sold in db.execute(sellers)
        ],
        first_day=first,
        last_day=today,
        previous_first_day=before,
        previous_last_day=first - timedelta(days=1),
        step_days=step,
        has_demo=has_demo_sales(db),
        currencies=[
            currency_report(currency)
            for currency in sorted({row.currency for row in rows}, reverse=True)
        ],
    )


@router.get("/revenue/report")
def report(
    request: Request,
    response: Response,
    db: Database,
    period: ReportPeriod = "30d",
    demo: bool = True,
) -> RevenueReport:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        return current_revenue_report(db, period, demo)


def current_revenue_report(
    db: Session, period: ReportPeriod, demo: bool
) -> RevenueReport:
    today = database_time(db).astimezone(local_time).date()
    return revenue_report(db, today, period, demo)
