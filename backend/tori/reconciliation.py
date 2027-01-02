from collections import defaultdict
from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import (
    BigInteger,
    ColumnElement,
    CompoundSelect,
    case,
    cast,
    func,
    or_,
    select,
    text,
    union,
)
from sqlalchemy.orm import Session

from tori.account_mail import by_demo_customer
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    BankTransfer,
    Booking,
    Order,
    OrderHistory,
    OrderUnit,
    Payment,
    Refund,
    RefundUnit,
)
from tori.rates import database_time, local_time
from tori.revenue import (
    Period,
    cash_handover,
    has_demo_sales,
    midnight,
    order_money_date,
    settlements,
    steps,
)
from tori.staff_desk import order_scope
from tori.workshop import no_show_fee

router = APIRouter(prefix="/admin")


class Difference(BaseModel):
    order_id: UUID | None
    amount_minor: int
    reason: str


class Balance(BaseModel):
    currency: str
    card_minor: int = 0
    cash_minor: int = 0
    bank_minor: int = 0
    refunded_minor: int = 0
    net_minor: int = 0
    differences: list[Difference] = Field(default_factory=list)

    def flag(self, order_id: UUID | None, amount: int, reason: str) -> None:
        self.differences.append(
            Difference(order_id=order_id, amount_minor=amount, reason=reason)
        )


class Reconciliation(BaseModel):
    first_day: date
    last_day: date
    has_demo: bool
    currencies: list[Balance]


def reconciliation_report(
    db: Session, today: date, period: Period, demo: bool, store_id: int | None
) -> Reconciliation:
    step, count = steps[period]
    first = today - timedelta(days=step * count - 1)
    start, end = midnight(first), midnight(today + timedelta(days=1))
    captures, settled = settlements(demo, sales_only=False)
    capture_at = func.coalesce(BankTransfer.transferred_at, captures.c.at)
    ledger = (
        select(
            captures, capture_at.label("money_at"), BankTransfer.id.label("transfer_id")
        )
        .outerjoin(
            BankTransfer, ("bank:" + BankTransfer.id) == captures.c.settlement_key
        )
        .cte("reconciliation_ledger")
    )
    placed = order_money_date()
    cash_amount = cast(OrderHistory.details["amount_minor"].astext, BigInteger)
    cash = (
        select(
            OrderHistory.order_id,
            OrderHistory.recorded_at.label("at"),
            cash_amount.label("amount"),
        )
        .where(cash_handover(), cash_amount.is_not(None))
        .cte("cash_taken")
    )
    candidates: CompoundSelect[tuple[UUID]] = union(
        select(Order.id).where(placed >= start, placed < end),
        select(ledger.c.order_id).where(
            ledger.c.money_at >= start, ledger.c.money_at < end
        ),
        select(settled.c.order_id).where(settled.c.at >= start, settled.c.at < end),
        select(cash.c.order_id).where(cash.c.at >= start, cash.c.at < end),
        select(BankTransfer.order_id).where(
            BankTransfer.transferred_at >= start, BankTransfer.transferred_at < end
        ),
    )
    scope = select(Order.id).where(Order.id.in_(candidates))
    if not demo:
        scope = scope.where(~by_demo_customer())
    if store_id is not None:
        scope = scope.where(order_scope(store_id))
    scope = select(scope.cte("reconciliation_orders").c.id)
    balances = {currency: Balance(currency=currency) for currency in ("VND", "USD")}
    vnd = balances["VND"]
    cash_by_order: dict[UUID, int] = defaultdict(int)
    cash_in_period: set[UUID] = set()
    for row in db.execute(select(cash).where(cash.c.order_id.in_(scope))):
        cash_by_order[row.order_id] += row.amount
        if start <= row.at < end:
            vnd.cash_minor += row.amount
            cash_in_period.add(row.order_id)

    sales: dict[UUID, dict[str, int]] = defaultdict(dict)
    sales_in_period: set[tuple[UUID, str]] = set()
    bank_captures: dict[str, tuple[UUID, int, str]] = {}
    reversals: dict[str, tuple[str, UUID, int]] = {}
    for row in db.execute(select(ledger).where(ledger.c.order_id.in_(scope))):
        if row.outcome == "sale":
            amounts = sales[row.order_id]
            amounts[row.source] = amounts.get(row.source, 0) + row.amount
        if row.transfer_id is not None:
            bank_captures[row.transfer_id] = (row.order_id, row.amount, row.outcome)
        if not start <= row.money_at < end:
            continue
        if row.outcome == "sale":
            sales_in_period.add((row.order_id, row.source))
        else:
            reversals[row.settlement_key] = (row.currency, row.order_id, row.amount)
        if row.source == "stripe":
            balances[row.currency].card_minor += row.amount
            if row.outcome == "reversal":
                balances[row.currency].flag(row.order_id, row.amount, "card_reversal")
        elif row.source == "cash" and row.order_id not in cash_by_order:
            vnd.cash_minor += row.amount
            vnd.flag(row.order_id, row.amount, "cash_record_missing")
        elif row.source == "bank" and row.transfer_id is None:
            vnd.flag(row.order_id, -row.amount, "bank_record_missing")

    bank_scope: ColumnElement[bool] = BankTransfer.order_id.in_(scope)
    if store_id is None:
        bank_scope = or_(bank_scope, BankTransfer.outcome == "unmatched")
    for transfer in db.scalars(
        select(BankTransfer).where(
            bank_scope,
            BankTransfer.transferred_at >= start,
            BankTransfer.transferred_at < end,
        )
    ):
        order_id, amount = transfer.order_id, transfer.amount_minor
        vnd.bank_minor += amount
        if transfer.outcome != "paid":
            vnd.flag(order_id, amount, f"bank_{transfer.outcome}")
        if order_id is None:
            continue
        capture = bank_captures.get(transfer.id)
        if capture is None or capture[0] != order_id:
            vnd.flag(order_id, amount, "bank_capture_missing")
        else:
            if capture[1] != amount:
                vnd.flag(order_id, amount - capture[1], "bank_amount")
            if (capture[2] == "sale") != (transfer.outcome == "paid"):
                vnd.flag(order_id, amount, "bank_status")

    for order, payment, order_at in db.execute(
        select(Order, Payment, placed)
        .outerjoin(Payment, Payment.order_id == Order.id)
        .where(Order.id.in_(scope))
    ):
        order_id, total = order.id, order.total_minor
        balance = balances[order.currency]
        actual = sales.get(order_id, {})
        placed_here = start <= order_at < end
        took_cash_here = order_id in cash_in_period
        if (
            order_id in cash_by_order
            and (took_cash_here or (order_id, "cash") in sales_in_period)
            and (delta := cash_by_order[order_id] - actual.get("cash", 0))
        ):
            vnd.flag(order_id, delta, "cash_amount")
        if not (
            placed_here
            or took_cash_here
            or any((order_id, source) in sales_in_period for source in actual)
        ):
            continue
        if payment is None:
            if total and (order.state == "kept" or actual):
                balance.flag(order_id, total, "payment_missing")
            continue
        if payment.currency != order.currency:
            balance.flag(order_id, total, "payment_currency")
        deposit = (order.snapshot.get("quote") or {}).get("deposit_minor") or 0
        scheduled = deposit or total
        if payment.expected_minor != scheduled:
            balance.flag(order_id, payment.expected_minor - scheduled, "payment_amount")
        if payment.review_reason == "settlement_mismatch":
            balance.flag(order_id, payment.expected_minor, "card_review")
        expected: dict[str, int] = {}
        if payment.method == "card":
            if payment.state in ("captured", "deposit_paid", "cash_received") or (
                deposit and payment.state == "void" and "stripe" in actual
            ):
                expected["stripe"] = scheduled
            if deposit and payment.state == "cash_received":
                expected["cash"] = total - deposit
        elif payment.method == "bank_transfer" and payment.state == "captured":
            expected["bank"] = total
        elif (
            payment.method in ("cash_pickup", "cash_delivery")
            and payment.state == "cash_received"
        ):
            expected["cash"] = total
        for source in sorted(actual.keys() | expected.keys()):
            if (order_id, source) in sales_in_period or (
                source not in actual
                and (placed_here or source == "cash" and took_cash_here)
            ):
                received, wanted = actual.get(source, 0), expected.get(source, 0)
                if received != wanted:
                    balance.flag(order_id, received - wanted, f"order_{source}")

    refund_units = (
        select(
            RefundUnit.refund_id,
            func.sum(func.coalesce(RefundUnit.amount_minor, OrderUnit.net_minor)).label(
                "amount"
            ),
        )
        .join(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
        .group_by(RefundUnit.refund_id)
        .subquery()
    )
    refund_rows = (
        select(
            Refund.order_id,
            Refund.operation,
            Refund.booking_id,
            Refund.status,
            Refund.amount_minor,
            ledger.c.settlement_key,
            ledger.c.currency,
            ledger.c.outcome,
            ledger.c.money_at,
            ledger.c.amount.label("captured"),
            ledger.c.order_id.label("capture_order_id"),
            settled.c.at,
            settled.c.evidence_at,
            settled.c.manual_amount,
            Booking.net_minor.label("booking_amount"),
            (
                func.coalesce(refund_units.c.amount, 0)
                + case((Refund.includes_delivery_fee, ledger.c.fee), else_=0)
            ).label("allocated"),
        )
        .select_from(Refund)
        .join(ledger, ledger.c.settlement_key == Refund.settlement_key)
        .outerjoin(settled, settled.c.id == Refund.id)
        .outerjoin(refund_units, refund_units.c.refund_id == Refund.id)
        .outerjoin(Booking, Booking.id == Refund.booking_id)
        .where(Refund.order_id.in_(scope))
    )
    refunded: dict[str, int] = defaultdict(int)
    in_period_refunds: dict[str, tuple[str, UUID, int]] = {}
    reversed_amounts: dict[str, int] = defaultdict(int)
    reserved_by_operation: dict[tuple[UUID, str], int] = defaultdict(int)
    allocation_by_operation: dict[tuple[UUID, str], int] = defaultdict(int)
    allocations_in_period: dict[tuple[UUID, str], str] = {}
    rows = db.execute(refund_rows).all()
    no_shows = {
        row.booking_id
        for row in rows
        if row.booking_id is not None and row.operation.endswith(":no-show")
    }
    for row in rows:
        balance = balances[row.currency]
        here = row.at is not None and start <= row.at < end
        if row.outcome == "reversal":
            reversed_amounts[row.settlement_key] += row.amount_minor
        else:
            operation = row.operation.removesuffix(":rest")
            operation_key = (row.order_id, operation)
            reserved_by_operation[operation_key] += row.amount_minor
            allocation_by_operation[operation_key] += row.allocated
            if row.booking_amount is not None and row.operation == operation:
                booking_amount = row.booking_amount
                if operation.endswith(":no-show"):
                    booking_amount -= no_show_fee(booking_amount)
                elif operation.endswith(":correct") and row.booking_id in no_shows:
                    booking_amount = no_show_fee(booking_amount)
                allocation_by_operation[operation_key] += booking_amount
            if here:
                allocations_in_period[operation_key] = row.currency
        if row.status != "succeeded":
            if start <= row.money_at < end:
                balance.flag(row.order_id, -row.amount_minor, "refund_outstanding")
            continue
        amount = (
            row.manual_amount if row.manual_amount is not None else row.amount_minor
        )
        refunded[row.settlement_key] += amount
        if not here:
            continue
        in_period_refunds[row.settlement_key] = (
            row.currency,
            row.capture_order_id,
            row.captured,
        )
        balance.refunded_minor += amount
        if row.evidence_at is None:
            balance.flag(row.order_id, row.amount_minor, "refund_evidence_missing")
        if amount != row.amount_minor:
            balance.flag(row.order_id, amount - row.amount_minor, "refund_amount")
        if row.order_id != row.capture_order_id:
            balance.flag(row.order_id, amount, "refund_wrong_order")
    for (order_id, operation), currency in allocations_in_period.items():
        operation_key = (order_id, operation)
        if (
            delta := reserved_by_operation[operation_key]
            - allocation_by_operation[operation_key]
        ):
            balances[currency].flag(order_id, delta, "refund_allocation")
    for key, (currency, order_id, captured) in in_period_refunds.items():
        if refunded[key] > captured:
            balances[currency].flag(
                order_id, refunded[key] - captured, "refund_over_capture"
            )
    for key, (currency, order_id, captured) in reversals.items():
        if reversed_amounts[key] < captured:
            balances[currency].flag(
                order_id, reversed_amounts[key] - captured, "refund_missing"
            )

    currencies = []
    for balance in balances.values():
        balance.net_minor = (
            balance.card_minor
            + balance.cash_minor
            + balance.bank_minor
            - balance.refunded_minor
        )
        balance.differences.sort(
            key=lambda item: (
                item.order_id is None,
                item.order_id,
                item.reason,
                item.amount_minor,
            )
        )
        if any(
            (
                balance.card_minor,
                balance.cash_minor,
                balance.bank_minor,
                balance.refunded_minor,
                balance.differences,
            )
        ):
            currencies.append(balance)
    return Reconciliation(
        first_day=first,
        last_day=today,
        has_demo=has_demo_sales(db),
        currencies=currencies,
    )


@router.get("/reconciliation")
def report(
    request: Request,
    response: Response,
    db: Database,
    period: Period = "30d",
    demo: bool = True,
    store_id: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
) -> Reconciliation:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        staff_user(request, db, admin_only=True, lock=False)
        today = database_time(db).astimezone(local_time).date()
        return reconciliation_report(db, today, period, demo, store_id)
