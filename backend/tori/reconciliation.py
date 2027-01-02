from collections import defaultdict
from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import (
    BigInteger,
    ColumnElement,
    CompoundSelect,
    Uuid,
    and_,
    any_,
    bindparam,
    case,
    cast,
    func,
    or_,
    select,
    text,
    true,
    union,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from tori.account_mail import by_demo_customer
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    AdminAuditEvent,
    BankTransfer,
    Booking,
    CaptureDecision,
    Order,
    OrderHistory,
    OrderUnit,
    Payment,
    Refund,
    RefundAttempt,
    RefundUnit,
    Store,
)
from tori.rates import database_time, local_time
from tori.revenue import (
    Period,
    cash_handover,
    has_demo_sales,
    midnight,
    order_money_date,
    refund_handover,
    settlements,
    steps,
)
from tori.staff_desk import order_scope
from tori.workshop import no_show_fee

router = APIRouter(prefix="/admin")


class Amount(BaseModel):
    currency: str
    amount_minor: int


class Difference(BaseModel):
    order_id: UUID | None
    amount_minor: int | None
    reason: str
    actual: Amount | None = None
    expected: Amount | None = None


class Balance(BaseModel):
    currency: str
    card_minor: int = 0
    cash_minor: int = 0
    bank_minor: int = 0
    refunded_minor: int = 0
    net_minor: int = 0
    differences: list[Difference] = Field(default_factory=list)

    def flag(self, order_id: UUID | None, amount: int | None, reason: str) -> None:
        self.differences.append(
            Difference(order_id=order_id, amount_minor=amount, reason=reason)
        )

    def compare(
        self, order_id: UUID, reason: str, actual: Amount, expected: int
    ) -> None:
        if actual.currency != self.currency:
            self.differences.append(
                Difference(
                    order_id=order_id,
                    reason=reason,
                    amount_minor=None,
                    actual=actual,
                    expected=Amount(currency=self.currency, amount_minor=expected),
                )
            )
        elif actual.amount_minor != expected:
            self.flag(order_id, actual.amount_minor - expected, reason)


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
    placed = order_money_date()
    cash_amount = cast(OrderHistory.details["amount_minor"].astext, BigInteger)
    # Find active orders from event dates before unpacking captures or refund allocations.
    candidates: CompoundSelect[tuple[UUID | None]] = union(
        select(Order.id).where(placed >= start, placed < end),
        select(OrderHistory.order_id).where(
            cash_handover(),
            OrderHistory.recorded_at >= start,
            OrderHistory.recorded_at < end,
        ),
        select(Refund.order_id).where(
            Refund.next_attempt_at >= start, Refund.next_attempt_at < end
        ),
        select(Refund.order_id)
        .join(RefundAttempt, RefundAttempt.refund_id == Refund.id)
        .where(RefundAttempt.first_sent_at >= start, RefundAttempt.first_sent_at < end),
        select(Refund.order_id)
        .join(OrderHistory, OrderHistory.order_id == Refund.order_id)
        .where(
            refund_handover(),
            OrderHistory.recorded_at >= start,
            OrderHistory.recorded_at < end,
        ),
        select(BankTransfer.order_id).where(
            BankTransfer.transferred_at >= start, BankTransfer.transferred_at < end
        ),
        select(CaptureDecision.order_id)
        .join(
            BankTransfer, ("bank:" + BankTransfer.id) == CaptureDecision.settlement_key
        )
        .where(BankTransfer.transferred_at >= start, BankTransfer.transferred_at < end),
    )
    scope = select(Order.id).where(Order.id.in_(candidates))
    if not demo:
        scope = scope.where(~by_demo_customer())
    if store_id is not None:
        scope = scope.where(order_scope(store_id))
    scoped_orders = any_(
        bindparam("reconciliation_orders", list(db.scalars(scope)), type_=ARRAY(Uuid))
    )
    scoped_refunds = select(Refund.id, Refund.settlement_key).where(
        Refund.order_id == scoped_orders
    )
    linked_capture: ColumnElement[bool] = CaptureDecision.settlement_key.in_(
        scoped_refunds.with_only_columns(Refund.settlement_key)
    )
    store_orders = None
    if store_id is not None:
        store_orders = select(Order.id).where(order_scope(store_id))
        if not demo:
            # An out-of-store link still needs a warning when demo sales are hidden.
            linked_capture = and_(
                linked_capture,
                or_(~by_demo_customer(), CaptureDecision.order_id.not_in(store_orders)),
            )
    captures, settled = settlements(
        demo or store_id is not None,
        sales_only=False,
        capture_scope=or_(
            CaptureDecision.order_id == scoped_orders,
            linked_capture,
        ),
    )
    ledger = (
        select(
            captures,
            func.coalesce(BankTransfer.transferred_at, captures.c.at).label("money_at"),
            BankTransfer.id.label("transfer_id"),
        )
        .outerjoin(
            BankTransfer, ("bank:" + BankTransfer.id) == captures.c.settlement_key
        )
        .cte("reconciliation_ledger")
    )
    balances = {currency: Balance(currency=currency) for currency in ("VND", "USD")}
    vnd = balances["VND"]
    cash_by_order: dict[UUID, int] = defaultdict(int)
    cash_in_period: set[UUID] = set()
    cash = select(
        OrderHistory.order_id,
        OrderHistory.recorded_at.label("at"),
        cash_amount.label("amount"),
    ).where(
        OrderHistory.order_id == scoped_orders,
        cash_handover(),
        cash_amount.is_not(None),
    )
    for handover in db.execute(cash):
        cash_by_order[handover.order_id] += handover.amount
        if start <= handover.at < end:
            vnd.cash_minor += handover.amount
            cash_in_period.add(handover.order_id)

    sales: dict[UUID, dict[str, Amount]] = defaultdict(dict)
    sales_in_period: set[tuple[UUID, str]] = set()
    bank_captures: dict[str, tuple[UUID, Amount, str]] = {}
    reversals: dict[str, tuple[str, UUID, int]] = {}
    for row in db.execute(select(ledger).where(ledger.c.order_id == scoped_orders)):
        if row.outcome == "sale":
            amounts = sales[row.order_id]
            if row.source not in amounts:
                amounts[row.source] = Amount(currency=row.currency, amount_minor=0)
            amounts[row.source].amount_minor += row.amount
        if row.transfer_id is not None:
            bank_captures[row.transfer_id] = (
                row.order_id,
                Amount(currency=row.currency, amount_minor=row.amount),
                row.outcome,
            )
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

    bank_scope: ColumnElement[bool] = BankTransfer.order_id == scoped_orders
    if store_id is None:
        bank_scope = or_(
            bank_scope, BankTransfer.outcome.in_(("unmatched", "returned"))
        )
        # Unmatched returns have no Refund row. The close event is their repayment evidence.
        vnd.refunded_minor += (
            db.scalar(
                select(func.coalesce(func.sum(BankTransfer.amount_minor), 0)).where(
                    BankTransfer.outcome == "returned",
                    select(AdminAuditEvent.id)
                    .where(
                        AdminAuditEvent.action == "bank_transfer.close",
                        AdminAuditEvent.subject_id == BankTransfer.id,
                        AdminAuditEvent.occurred_at >= start,
                        AdminAuditEvent.occurred_at < end,
                    )
                    .exists(),
                )
            )
            or 0
        )
    for transfer_id, order_id, amount, outcome, returned_at in db.execute(
        select(
            BankTransfer.id,
            BankTransfer.order_id,
            BankTransfer.amount_minor,
            BankTransfer.outcome,
            select(func.min(AdminAuditEvent.occurred_at))
            .where(
                BankTransfer.outcome == "returned",
                AdminAuditEvent.action == "bank_transfer.close",
                AdminAuditEvent.subject_id == BankTransfer.id,
            )
            .scalar_subquery(),
        ).where(
            bank_scope,
            BankTransfer.transferred_at >= start,
            BankTransfer.transferred_at < end,
        )
    ):
        vnd.bank_minor += amount
        if outcome == "returned":
            if returned_at is None or returned_at >= end:
                vnd.flag(None, amount, "bank_unmatched")
        elif outcome != "paid":
            vnd.flag(order_id, amount, f"bank_{outcome}")
        if order_id is None:
            continue
        capture = bank_captures.get(transfer_id)
        if capture is None or capture[0] != order_id:
            vnd.flag(order_id, amount, "bank_capture_missing")
        else:
            balances[capture[1].currency].compare(
                order_id,
                "bank_amount",
                Amount(currency="VND", amount_minor=amount),
                capture[1].amount_minor,
            )
            if (capture[2] == "sale") != (outcome == "paid"):
                vnd.flag(order_id, amount, "bank_status")

    for order, payment, order_at in db.execute(
        select(Order, Payment, placed)
        .outerjoin(Payment, Payment.order_id == Order.id)
        .where(Order.id == scoped_orders)
    ):
        order_id, total = order.id, order.total_minor
        balance = balances[order.currency]
        actual = sales.get(order_id, {})
        placed_here = start <= order_at < end
        took_cash_here = order_id in cash_in_period
        if order_id in cash_by_order and (
            took_cash_here or (order_id, "cash") in sales_in_period
        ):
            cash_capture = actual.get("cash", Amount(currency="VND", amount_minor=0))
            balances[cash_capture.currency].compare(
                order_id,
                "cash_amount",
                Amount(currency="VND", amount_minor=cash_by_order[order_id]),
                cash_capture.amount_minor,
            )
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
        deposit = (order.snapshot.get("quote") or {}).get("deposit_minor") or 0
        scheduled = deposit or total
        balance.compare(
            order_id,
            "payment_currency"
            if payment.currency != order.currency
            else "payment_amount",
            Amount(currency=payment.currency, amount_minor=payment.expected_minor),
            scheduled,
        )
        if payment.review_reason == "settlement_mismatch":
            balances[payment.currency].flag(
                order_id, payment.expected_minor, "card_review"
            )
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
                received = actual.get(
                    source, Amount(currency=order.currency, amount_minor=0)
                )
                balance.compare(
                    order_id, f"order_{source}", received, expected.get(source, 0)
                )

    refund_units = (
        select(
            RefundUnit.refund_id,
            func.sum(func.coalesce(RefundUnit.amount_minor, OrderUnit.net_minor)).label(
                "amount"
            ),
        )
        .join(OrderUnit, OrderUnit.id == RefundUnit.unit_id)
        .where(RefundUnit.refund_id.in_(scoped_refunds.with_only_columns(Refund.id)))
        .group_by(RefundUnit.refund_id)
        .subquery()
    )
    refund_attempt_dates = (
        select(
            func.min(RefundAttempt.first_sent_at).label("first_sent_at"),
            func.bool_or(
                and_(
                    RefundAttempt.first_sent_at >= start,
                    RefundAttempt.first_sent_at < end,
                )
            ).label("sent_in_period"),
        )
        .where(RefundAttempt.refund_id == Refund.id)
        .correlate(Refund)
        .lateral()
    )
    capture_in_store = (
        ledger.c.order_id.in_(store_orders) if store_orders is not None else true()
    )
    refund_rows = (
        select(
            Refund.order_id,
            Refund.operation,
            Refund.booking_id,
            Refund.status,
            Refund.amount_minor,
            Order.currency.label("order_currency"),
            func.coalesce(Payment.currency, Order.currency).label("refund_currency"),
            # There is no submission event for legacy refunds without a send attempt.
            func.coalesce(
                refund_attempt_dates.c.first_sent_at,
                Refund.next_attempt_at,
            ).label("opened_at"),
            func.coalesce(
                refund_attempt_dates.c.sent_in_period,
                and_(Refund.next_attempt_at >= start, Refund.next_attempt_at < end),
            ).label("sent_in_period"),
            ledger.c.settlement_key,
            ledger.c.currency,
            ledger.c.outcome,
            ledger.c.money_at,
            ledger.c.amount.label("captured"),
            ledger.c.order_id.label("capture_order_id"),
            capture_in_store.label("capture_in_store"),
            settled.c.at,
            settled.c.evidence_at,
            settled.c.manual_amount,
            Booking.net_minor.label("booking_amount"),
            (
                func.coalesce(refund_units.c.amount, 0)
                + case(
                    (
                        Refund.includes_delivery_fee,
                        func.coalesce(
                            cast(
                                Order.snapshot["quote"]["fee_minor"].astext, BigInteger
                            ),
                            0,
                        ),
                    ),
                    else_=0,
                )
            ).label("allocated"),
        )
        .select_from(Refund)
        .join(Order, Order.id == Refund.order_id)
        .outerjoin(Payment, Payment.order_id == Refund.order_id)
        .join(ledger, ledger.c.settlement_key == Refund.settlement_key)
        .join(refund_attempt_dates, true())
        .outerjoin(settled, settled.c.id == Refund.id)
        .outerjoin(refund_units, refund_units.c.refund_id == Refund.id)
        .outerjoin(Booking, Booking.id == Refund.booking_id)
        .where(Refund.order_id == scoped_orders)
    )
    refunded: dict[str, int] = defaultdict(int)
    in_period_refunds: dict[str, tuple[str, UUID, int]] = {}
    reversed_amounts: dict[str, int] = defaultdict(int)
    reserved_by_operation: dict[tuple[UUID, str], dict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    allocation_by_operation: dict[tuple[UUID, str], int] = defaultdict(int)
    allocations_in_period: dict[tuple[UUID, str], str] = {}
    rows = db.execute(refund_rows).all()
    no_shows = {
        row.booking_id
        for row in rows
        if row.booking_id is not None and row.operation.endswith(":no-show")
    }
    for row in rows:
        balance = balances[row.refund_currency]
        here = row.at is not None and start <= row.at < end
        matching_capture = row.capture_in_store and row.refund_currency == row.currency
        if row.capture_in_store and row.outcome == "reversal":
            if matching_capture:
                reversed_amounts[row.settlement_key] += row.amount_minor
        elif row.capture_in_store:
            operation = row.operation.removesuffix(":rest")
            operation_key = (row.order_id, operation)
            reserved_by_operation[operation_key][row.refund_currency] += (
                row.amount_minor
            )
            allocation_by_operation[operation_key] += row.allocated
            if row.booking_amount is not None and row.operation == operation:
                booking_amount = row.booking_amount
                if operation.endswith(":no-show"):
                    booking_amount -= no_show_fee(booking_amount)
                elif operation.endswith(":correct") and row.booking_id in no_shows:
                    booking_amount = no_show_fee(booking_amount)
                allocation_by_operation[operation_key] += booking_amount
            if here:
                allocations_in_period[operation_key] = row.order_currency
        if row.status != "succeeded":
            if row.opened_at < end and (
                row.sent_in_period
                or (row.capture_in_store and start <= row.money_at < end)
            ):
                balance.flag(row.order_id, -row.amount_minor, "refund_outstanding")
                if not row.capture_in_store:
                    balance.flag(row.order_id, None, "refund_other_store")
            continue
        amount = (
            row.manual_amount if row.manual_amount is not None else row.amount_minor
        )
        if matching_capture:
            refunded[row.settlement_key] += amount
        if not here:
            continue
        balance.refunded_minor += amount
        if matching_capture:
            in_period_refunds[row.settlement_key] = (
                row.currency,
                row.capture_order_id,
                row.captured,
            )
        elif row.capture_in_store:
            balances[row.currency].compare(
                row.order_id,
                "refund_capture_currency",
                Amount(currency=row.refund_currency, amount_minor=amount),
                row.captured,
            )
        if row.evidence_at is None:
            balance.flag(row.order_id, row.amount_minor, "refund_evidence_missing")
        if amount != row.amount_minor:
            balance.flag(row.order_id, amount - row.amount_minor, "refund_amount")
        if not row.capture_in_store:
            balance.flag(row.order_id, None, "refund_other_store")
        elif row.order_id != row.capture_order_id:
            balance.flag(row.order_id, amount, "refund_wrong_order")
    for (order_id, operation), currency in allocations_in_period.items():
        operation_key = (order_id, operation)
        reserved = reserved_by_operation[operation_key]
        allocated = allocation_by_operation[operation_key]
        for reserved_currency, amount in reserved.items():
            if reserved_currency != currency or len(reserved) == 1:
                balances[currency].compare(
                    order_id,
                    "refund_allocation",
                    Amount(currency=reserved_currency, amount_minor=amount),
                    allocated,
                )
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
                item.amount_minor is None,
                item.amount_minor or 0,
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
        if store_id is not None and db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        today = database_time(db).astimezone(local_time).date()
        return reconciliation_report(db, today, period, demo, store_id)
