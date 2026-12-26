from collections import Counter
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import aliased

from tori.accents import fold, folded
from tori.account_mail import notify_account
from tori.admin_audit import audit_change, changed
from tori.booking_api import (
    BookingDetail,
    assessment_principals,
    booking_access,
    booking_detail,
    visit_erased,
)
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, require_store, staff_user
from tori.handover import owned_orders
from tori.hardware_fit import fit_pairs
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    HandoverEvent,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    ProductTranslation,
    Refund,
    RepairLine,
    RepairQuote,
    RepairStockMovement,
    Service,
    Store,
    User,
    Variant,
)
from tori.order_access import customer
from tori.orders import lock_inventory, lock_variants
from tori.rates import Moment, database_time, local_time
from tori.workshop import day_key, fits, lock_days, minutes, service_names

router = APIRouter()
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
PositiveId = Annotated[int, Field(gt=0, le=2_147_483_647)]
WorkMinutes = Annotated[int, Field(ge=0, le=240, multiple_of=15)]
Decision = Literal["accepted", "refused"]
PartKey = tuple[int, str]


class PartQuantity(BaseModel):
    variant_id: PositiveId
    lot: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ]
    quantity: int = Field(ge=1)


class Part(PartQuantity):
    quantity: int = Field(ge=1, le=100)


class Scope(BaseModel):
    kind: Literal["part", "labour"]
    description: Description
    amount_vnd: int = Field(ge=0, le=1_000_000_000)
    minutes: WorkMinutes = 0
    part: Part | None = None
    fit_evidence_id: PositiveId | None = None


class QuoteRequest(BaseModel):
    previous_version: int = Field(ge=0)
    reason: Description
    starts_at: Moment | None = None
    lines: list[Scope] = Field(max_length=40)


class ConsentRequest(BaseModel):
    version: PositiveId
    decision: Decision


class WorkReport(BaseModel):
    version: PositiveId
    minutes_worked: int = Field(ge=0, le=240)
    used_parts: list[Part] = Field(default_factory=list, max_length=40)
    finished: bool


# "none": nothing is due, because the work is not finished, costs nothing or was
# finished before Tori recorded repair payments.
PaymentState = Literal["none", "due", "paid", "refund_due", "refunded"]


class QuoteView(BaseModel):
    version: int
    reason: str
    issued_at: datetime
    starts_at: datetime | None
    lines: list[Scope]
    total_vnd: int
    old_total_vnd: int | None
    delta_vnd: int | None
    previous_accepted_version: int | None
    added: list[Scope]
    removed: list[Scope]
    complete: bool
    decision: str | None
    decided_at: datetime | None
    work_state: str | None
    minutes_remaining: int
    settlement: Literal["in_store"] = "in_store"
    payment: PaymentState = "none"
    order_id: UUID | None = None
    work_booking_id: UUID | None = None
    work_revision: int | None = None


class StaffQuoteView(QuoteView):
    held_parts: list[PartQuantity]
    consumed_parts: list[PartQuantity]
    # Finished before Tori recorded repair payments. Only staff are told.
    payment_untracked: bool


def assessment_access(
    db: Database, booking_id: UUID, request: Request, *, staff: bool
) -> Booking:
    booking, order = booking_access(db, booking_id, request, staff=staff)
    # Test rides and the free service are visits too, but never get a repair quote.
    if order is not None or booking.service_code != "repair-assessment":
        raise HTTPException(404, detail={"code": "assessment_not_found"})
    return booking


class StaffAssessment(BookingDetail):
    contact: str | None = None
    payment: PaymentState = "none"


AssessmentGroup = Literal["active", "completed", "closed"]
group_states: dict[AssessmentGroup, tuple[str, ...]] = {
    "active": ("booked", "checked_in"),
    "completed": ("completed",),
    "closed": ("cancelled_by_customer", "cancelled_by_shop", "no_show", "corrected"),
}


@router.get("/admin/workshop/assessments")
def assessments(
    request: Request,
    response: Response,
    db: Database,
    view: AssessmentGroup = "active",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    visit: UUID | None = None,
) -> list[StaffAssessment]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = (
            select(Booking, Assessment.request_data["contact"].astext)
            .join(Assessment)
            .where(Booking.state.in_(group_states[view]))
            # Open work by time: overdue, then today, then later. Past work newest first.
            .order_by(
                Booking.starts_at if view == "active" else Booking.starts_at.desc(),
                Booking.id,
            )
            .offset(offset)
            .limit(50)
        )
        if actor.role != "admin":
            query = query.where(Booking.store_id == actor.store_id)
        if visit is not None:
            query = query.where(Booking.id == visit)
        # Kept in the session, so booking_detail does not read them again for each row.
        _kept = [*db.scalars(select(Store)), *db.scalars(select(Service))]
        return [
            StaffAssessment(
                **booking_detail(db, booking, staff=True).model_dump(),
                contact=contact,
                payment=visit_payment(db, booking),
            )
            for booking, contact in db.execute(query)
        ]


def history(db: Database, booking: Booking) -> list[RepairQuote]:
    return list(
        db.scalars(
            select(RepairQuote)
            .where(RepairQuote.assessment_id == booking.id)
            .order_by(RepairQuote.version.desc())
        )
    )


def lines_for(db: Database, quote: RepairQuote) -> list[Scope]:
    values: list[dict[str, Any]] = list(
        db.scalars(
            select(RepairLine.scope)
            .where(
                RepairLine.assessment_id == quote.assessment_id,
                RepairLine.version == quote.version,
            )
            .order_by(RepairLine.ordinal)
        )
    )
    return [Scope.model_validate(value) for value in values]


class ServiceVisit(BaseModel):
    """A finished workshop visit. Its own page tells what is due or paid."""

    id: UUID
    starts_at: datetime
    store_en: str
    store_vi: str
    name_en: str
    name_vi: str
    accepted_quote_vnd: int | None


def service_visits(db: Database, which: ColumnElement[bool]) -> list[ServiceVisit]:
    found = []
    for booking, store in db.execute(
        select(Booking, Store)
        .join(Store, Store.id == Booking.store_id)
        .where(Booking.state == "completed", which)
        .order_by(Booking.starts_at.desc(), Booking.id)
    ):
        accepted = next(
            (quote for quote in history(db, booking) if quote.decision == "accepted"),
            None,
        )
        found.append(
            ServiceVisit(
                id=booking.id,
                starts_at=booking.starts_at,
                store_en=store.name_en,
                store_vi=store.name_vi,
                **service_names(db, booking),
                accepted_quote_vnd=sum(
                    line.amount_vnd for line in lines_for(db, accepted)
                )
                if accepted
                else None,
            )
        )
    return found


@router.get("/me/repairs")
def my_repairs(request: Request, db: Database) -> list[ServiceVisit]:
    """The visits that name no bike. They stand apart: which bike it was is not guessed."""
    user = customer(request, db)
    names_bike = (
        select(BookingUnit.booking_id)
        .join(OrderUnit, OrderUnit.id == BookingUnit.unit_id)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .where(
            BookingUnit.booking_id == Booking.id,
            # The bike itself, or a part that is recorded on one.
            OrderLine.size.is_not(None)
            | OrderUnit.id.in_(select(HandoverEvent.unit_id)),
        )
        .exists()
    )
    return service_visits(
        db,
        and_(
            Booking.service_code == "repair-assessment",
            Booking.id.in_(
                select(Assessment.booking_id).where(Assessment.principal == user.id)
            ),
        )
        | and_(
            # The work of a repair has the order that paid for it: it is listed above.
            Booking.service_code != "repair-assessment",
            Booking.order_id.in_(
                owned_orders(user.id).with_only_columns(Order.id).order_by(None)
            ),
            ~names_bike,
        ),
    )


def visit_payment(db: Database, booking: Booking) -> PaymentState:
    # shortcut: up to four small reads for each of the 50 rows of a page, join them if
    # the list gets slow.
    quotes = history(db, booking) if booking.state == "completed" else []
    if not quotes or quotes[0].work_booking_id is None:
        return "none"
    work = db.get(Booking, quotes[0].work_booking_id)
    return payment_state(
        db, quotes[0], work, sum(line.amount_vnd for line in lines_for(db, quotes[0]))
    )


def quote_parts(lines: list[Scope]) -> Counter[PartKey]:
    return part_counts([line.part for line in lines if line.part is not None])


def part_counts(parts: list[Part]) -> Counter[PartKey]:
    counts: Counter[PartKey] = Counter()
    for part in parts:
        counts[part.variant_id, part.lot] += part.quantity
    return counts


def total_minutes(lines: list[Scope]) -> int:
    return sum(line.minutes for line in lines)


def complete_scope(quote: RepairQuote, lines: list[Scope], remaining: int) -> bool:
    return bool(
        quote.reason
        and quote.starts_at
        and 0 < remaining <= 240
        and all(
            line.description
            and (
                line.kind == "labour"
                and line.minutes > 0
                and line.part is None
                and line.fit_evidence_id is None
                or line.kind == "part"
                and line.part is not None
                and line.fit_evidence_id is not None
                and line.minutes == 0
            )
            for line in lines
        )
    )


def performed(db: Database, quote: RepairQuote) -> int:
    work = db.get(Booking, quote.work_booking_id) if quote.work_booking_id else None
    return (
        minutes(work.starts_at, work.ends_at)
        if work and work.state == "completed"
        else 0
    )


def payment_state(
    db: Database, quote: RepairQuote, work: Booking | None, total: int
) -> PaymentState:
    if work is None or (work.state, work.reason) != ("completed", "finished"):
        return "none"
    if quote.payment_untracked:
        return "none"
    if work.order_id is None:
        return "due" if total else "none"
    refunds = db.scalars(
        select(Refund.status).where(Refund.booking_id == work.id)
    ).all()
    if not refunds:
        return "paid"
    return "refunded" if set(refunds) == {"succeeded"} else "refund_due"


def quote_view(db: Database, quotes: list[RepairQuote]) -> QuoteView:
    if not quotes:
        raise HTTPException(404, detail={"code": "repair_quote_not_found"})
    quote = quotes[0]
    current = lines_for(db, quote)
    prior = next((item for item in quotes[1:] if item.decision == "accepted"), None)
    older = lines_for(db, prior) if prior else []
    added = current.copy()
    removed = []
    for line in older:
        if line in added:
            added.remove(line)
        else:
            removed.append(line)
    total = sum(line.amount_vnd for line in current)
    old_total = sum(line.amount_vnd for line in older) if prior else None
    work = db.get(Booking, quote.work_booking_id) if quote.work_booking_id else None
    proposed = total_minutes(current) - sum(performed(db, item) for item in quotes[1:])
    return QuoteView(
        version=quote.version,
        reason=quote.reason,
        issued_at=quote.issued_at,
        starts_at=quote.starts_at,
        lines=current,
        total_vnd=total,
        old_total_vnd=old_total,
        delta_vnd=total - old_total if old_total is not None else None,
        previous_accepted_version=prior.version if prior else None,
        added=added,
        removed=removed,
        complete=complete_scope(quote, current, proposed),
        decision=quote.decision,
        decided_at=quote.decided_at,
        work_state=(work.reason if work.state == "completed" else work.state)
        if work
        else None,
        minutes_remaining=max(0, proposed - performed(db, quote)),
        payment=payment_state(db, quote, work, total),
        order_id=work.order_id if work else None,
        work_booking_id=work.id if work else None,
        work_revision=work.revision if work else None,
    )


def movements(
    db: Database, booking: Booking, version: int | None = None
) -> list[RepairStockMovement]:
    query = select(RepairStockMovement).where(
        RepairStockMovement.assessment_id == booking.id
    )
    if version is not None:
        query = query.where(RepairStockMovement.version == version)
    return list(db.scalars(query))


def held_parts(rows: list[RepairStockMovement]) -> Counter[PartKey]:
    counts: Counter[PartKey] = Counter()
    for row in rows:
        counts[row.variant_id, row.lot] += row.held_delta
    return counts


def consumed_parts(rows: list[RepairStockMovement]) -> Counter[PartKey]:
    counts: Counter[PartKey] = Counter()
    for row in rows:
        counts[row.variant_id, row.lot] -= row.physical_delta
    return counts


def quantities(counts: Counter[PartKey]) -> list[PartQuantity]:
    return [
        PartQuantity(variant_id=variant, lot=lot, quantity=count)
        for (variant, lot), count in sorted(counts.items())
        if count > 0
    ]


def staff_quote_view(
    db: Database, booking: Booking, quotes: list[RepairQuote]
) -> StaffQuoteView:
    view = quote_view(db, quotes)
    rows = movements(db, booking)
    return StaffQuoteView(
        **view.model_dump(),
        held_parts=quantities(
            held_parts([row for row in rows if row.version == view.version])
        ),
        consumed_parts=quantities(consumed_parts(rows)),
        payment_untracked=quotes[0].payment_untracked and view.total_vnd > 0,
    )


def move_parts(
    db: Database,
    booking: Booking,
    quote: RepairQuote,
    held: Counter[PartKey],
    used: Counter[PartKey],
    *,
    operation: str,
    actor: UUID,
    now: datetime,
    stock: dict[tuple[int, int, str], Inventory],
) -> None:
    for (variant, lot), hold_delta in held.items():
        take = used[variant, lot]
        item = stock.get((booking.store_id, variant, lot))
        if item is None or hold_delta > item.on_hand - item.held:
            raise conflict("repair_parts_unavailable")
        item.held += hold_delta
        item.on_hand -= take
        item.revision += 1
        db.add(
            RepairStockMovement(
                assessment_id=booking.id,
                version=quote.version,
                operation=operation,
                store_id=booking.store_id,
                variant_id=variant,
                lot=lot,
                physical_delta=-take,
                held_delta=hold_delta,
                actor_id=actor,
                recorded_at=now,
            )
        )


def check_report(
    quote: RepairQuote,
    work: Booking,
    report: WorkReport,
    not_held: Counter[tuple[int, str]],
    began: datetime,
    now: datetime,
) -> None:
    """Work may start early: the bike is here and the parts are held once the customer agrees."""
    worked = report.minutes_worked
    quoted = int(work.policy["quoted_minutes"])
    # Approval is needed for any work, so no minute can lie before it.
    since = min(quote.decided_at or work.starts_at, work.starts_at)
    if not_held:
        raise conflict("repair_work_parts_not_held")
    if not worked and (report.finished or report.used_parts):
        raise conflict("repair_work_minutes_missing")
    if not worked and now < work.starts_at:
        raise conflict("repair_work_not_begun", allowed_from=work.starts_at.isoformat())
    if worked > quoted:
        raise conflict("repair_work_over_quote", minutes=quoted)
    if began < since:
        raise conflict(
            "repair_work_over_clock",
            minutes=int((now - since).total_seconds() // 60),
            since=since.isoformat(),
            allowed_from=(since + timedelta(minutes=worked)).isoformat(),
        )


def release_work(
    db: Database,
    booking: Booking,
    quote: RepairQuote,
    work: Booking,
    actor: UUID,
    report: WorkReport | None = None,
) -> None:
    held = held_parts(movements(db, booking, quote.version))
    stock = lock_inventory(db, {variant for variant, _ in held})
    worked = report.minutes_worked if report else 0
    began = database_time(db) - timedelta(minutes=worked)
    began_day = began.astimezone(local_time).date()
    lock_days(
        db,
        {(work.store_id, work.day)}
        | ({(work.store_id, began_day)} if worked else set()),
    )
    now = database_time(db)
    if report is None and now >= work.starts_at:
        raise conflict("repair_work_report_required")
    used = part_counts(report.used_parts) if report else Counter()
    if report:
        check_report(quote, work, report, used - held, began, now)
    move_parts(
        db,
        booking,
        quote,
        Counter({part: -quantity for part, quantity in held.items() if quantity}),
        used,
        operation="release",
        actor=actor,
        now=now,
        stock=stock,
    )
    if worked:
        if began < work.starts_at:
            # Done early: the bench was busy then, and the planned slot is free again.
            work.starts_at, work.day = began, began_day
        work.ends_at = work.starts_at + timedelta(minutes=worked)
        work.state = "completed"
        work.completed_at = now
    else:
        work.state = "released"
    work.reason = "finished" if report and report.finished else "paused"
    work.policy = {"reported_by": str(actor), "reported_at": now.isoformat()}


@router.post(
    "/admin/bookings/{booking_id}/quotes", dependencies=mutation, status_code=201
)
def issue_quote(
    booking_id: UUID,
    data: QuoteRequest,
    request: Request,
    response: Response,
    db: Database,
) -> StaffQuoteView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        booking = assessment_access(db, booking_id, request, staff=True)
        require_store(actor, booking.store_id)
        if booking.state != "completed":
            raise conflict("assessment_not_completed")
        if visit_erased(db, booking.id):
            raise conflict("account_deleted")
        quotes = history(db, booking)
        version = quotes[0].version if quotes else 0
        if version != data.previous_version:
            raise conflict("repair_quote_changed", version=version)
        if quotes and quotes[0].work_booking_id:
            work = db.get(Booking, quotes[0].work_booking_id)
            if work is not None and work.reason == "finished":
                raise conflict("repair_work_finished")
            if work is not None and work.state == "booked":
                release_work(db, booking, quotes[0], work, actor.id)
        quote = RepairQuote(
            assessment_id=booking.id,
            version=version + 1,
            author_id=actor.id,
            issued_at=database_time(db),
            reason=data.reason,
            starts_at=data.starts_at,
        )
        db.add(quote)
        db.flush()
        db.add_all(
            RepairLine(
                assessment_id=booking.id,
                version=quote.version,
                ordinal=ordinal,
                scope=line.model_dump(mode="json"),
            )
            for ordinal, line in enumerate(data.lines)
        )
        total = sum(line.amount_vnd for line in data.lines)
        old_total = (
            sum(line.amount_vnd for line in lines_for(db, quotes[0]))
            if quotes
            else None
        )
        audit_change(
            db,
            actor.id,
            "repair.quote",
            subject_id=booking.id,
            store_id=booking.store_id,
            order_id=booking.order_id,
            changes={
                "version": [quote.version],
                **changed(
                    {"total_vnd": old_total} if quotes else None, {"total_vnd": total}
                ),
            },
            reason_ref=f"quote:{quote.version}",
        )
        # A guest is no user and gets no mail.
        customer = db.get(User, db.get_one(Assessment, booking.id).principal)
        if customer is not None:
            path = f"/workshop/bookings/{booking.id}"
            notify_account(db, "repair_quote", customer, path=path)
        return staff_quote_view(db, booking, [quote, *quotes])


def read_quote(
    booking_id: UUID, request: Request, response: Response, db: Database, *, staff: bool
) -> QuoteView | None:
    """The newest quote; most visits have none, which is no error."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db) if staff else None
        booking = assessment_access(db, booking_id, request, staff=staff)
        if actor:
            require_store(actor, booking.store_id)
        quotes = history(db, booking)
        if not quotes:
            return None
        if actor:
            return staff_quote_view(db, booking, quotes)
        return quote_view(db, quotes)


@router.get("/bookings/{booking_id}/quote")
def get_quote(
    booking_id: UUID, request: Request, response: Response, db: Database
) -> QuoteView | None:
    return read_quote(booking_id, request, response, db, staff=False)


@router.get("/admin/bookings/{booking_id}/quote", response_model=StaffQuoteView | None)
def get_staff_quote(
    booking_id: UUID, request: Request, response: Response, db: Database
) -> QuoteView | None:
    return read_quote(booking_id, request, response, db, staff=True)


class RepairPart(BaseModel):
    variant_id: int
    sku: str
    name: str
    options: dict[str, str]
    lot: str
    available: int
    fit_evidence_id: int | None
    fits: str | None


@router.get("/admin/repair-parts/{store_id}")
def repair_parts(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    request: Request,
    response: Response,
    db: Database,
    q: Annotated[str, Query(max_length=200)] = "",
    locale: Literal["vi", "en"] = "vi",
) -> list[RepairPart]:
    """Parts on the shelf of this store, once per bike or part they are known to fit."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        host = aliased(Variant)
        query = (
            select(
                Inventory,
                Variant,
                ProductTranslation.name,
                HardwareFitEvidence.id,
                host.sku,
            )
            .join(Variant, Variant.id == Inventory.variant_id)
            .outerjoin(
                ProductTranslation,
                and_(
                    ProductTranslation.product_id == Variant.product_id,
                    ProductTranslation.locale == locale,
                ),
            )
            .outerjoin(
                HardwareFitEvidence,
                and_(
                    HardwareFitEvidence.attachment_variant_id == Variant.id,
                    HardwareFitEvidence.attachment_lot == Inventory.lot,
                    HardwareFitEvidence.withdrawn_at.is_(None),
                ),
            )
            .outerjoin(host, host.id == HardwareFitEvidence.host_variant_id)
            .where(
                Inventory.store_id == store_id,
                Variant.size.is_(None),
                Inventory.on_hand > Inventory.held,
            )
        )
        for word in fold(q).split():
            query = query.where(
                folded(
                    func.concat_ws(" ", ProductTranslation.name, Variant.sku, host.sku)
                ).contains(word, autoescape=True)
            )
        rows = db.execute(
            query.order_by(
                HardwareFitEvidence.id.is_(None),
                ProductTranslation.name,
                Variant.sku,
                Inventory.lot,
                HardwareFitEvidence.id,
            ).limit(20)
        ).all()
        usable = fit_pairs(db, {str(pin) for *_, pin, _ in rows if pin is not None})
        return [
            RepairPart(
                variant_id=part.id,
                sku=part.sku,
                name=name or part.sku,
                options=part.options,
                lot=stock.lot,
                available=stock.on_hand - stock.held,
                fit_evidence_id=pin if str(pin) in usable else None,
                fits=fits_sku if str(pin) in usable else None,
            )
            for stock, part, name, pin, fits_sku in rows
        ]


@router.post("/bookings/{booking_id}/consent", dependencies=mutation)
def consent(
    booking_id: UUID,
    data: ConsentRequest,
    request: Request,
    response: Response,
    db: Database,
) -> QuoteView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        principals = assessment_principals(db, request)
        booking = assessment_access(db, booking_id, request, staff=False)
        quotes = history(db, booking)
        if not quotes or quotes[0].version != data.version:
            raise conflict(
                "repair_quote_changed", version=quotes[0].version if quotes else 0
            )
        quote = quotes[0]
        if quote.decision is not None:
            if quote.decision == data.decision:
                return quote_view(db, quotes)
            raise conflict("repair_decision_recorded")
        if data.decision == "accepted":
            reserve_work(db, booking, quotes, principals[0])
        quote.decision = data.decision
        quote.decided_by = principals[0]
        quote.decided_at = database_time(db)
        return quote_view(db, quotes)


def reserve_work(
    db: Database, booking: Booking, quotes: list[RepairQuote], actor: UUID
) -> None:
    quote = quotes[0]
    lines = lines_for(db, quote)
    remaining = total_minutes(lines) - sum(performed(db, item) for item in quotes[1:])
    if not complete_scope(quote, lines, remaining) or quote.starts_at is None:
        raise conflict("repair_scope_incomplete")
    parts = quote_parts(lines)
    consumed = consumed_parts(movements(db, booking))
    if consumed - parts:
        raise conflict("repair_scope_excludes_used_parts")
    needed = parts - consumed
    part_lines = [
        line
        for line in lines
        if line.part and needed[line.part.variant_id, line.part.lot]
    ]
    ids = {
        line.fit_evidence_id for line in part_lines if line.fit_evidence_id is not None
    }
    evidence = {
        row.id: row
        for row in db.scalars(
            select(HardwareFitEvidence).where(HardwareFitEvidence.id.in_(ids))
        )
    }
    locked = {
        variant
        for row in evidence.values()
        for variant in (row.host_variant_id, row.attachment_variant_id)
    }
    lock_variants(db, locked)
    pairs = fit_pairs(db, {str(pin) for pin in ids}, locked)
    for line in part_lines:
        pair = pairs.get(str(line.fit_evidence_id))
        record = (
            evidence.get(line.fit_evidence_id)
            if line.fit_evidence_id is not None
            else None
        )
        if (
            line.part is None
            or pair is None
            or record is None
            or record.attachment_variant_id != line.part.variant_id
            or pair.units.get(line.part.variant_id) != line.part.lot
        ):
            raise conflict("repair_fit_unavailable")
    stock = lock_inventory(db, {variant for variant, _ in needed})
    day = day_key(booking.store_id, quote.starts_at)
    days = lock_days(db, {day})
    now = database_time(db)
    work = Booking(
        id=uuid4(),
        service_code=booking.service_code,
        service_revision=booking.service_revision,
        name="Repair",
        store_id=booking.store_id,
        day=day[1],
        starts_at=quote.starts_at,
        ends_at=quote.starts_at + timedelta(minutes=((remaining + 14) // 15) * 15),
        state="booked",
        gross_minor=0,
        discount_minor=0,
        net_minor=0,
        policy={"quoted_minutes": remaining},
    )
    if not fits(db, days, [work], now):
        raise conflict("workshop_unavailable")
    move_parts(
        db,
        booking,
        quote,
        needed,
        Counter(),
        operation="reserve",
        actor=actor,
        now=now,
        stock=stock,
    )
    db.add(work)
    db.flush()
    quote.work_booking_id = work.id


@router.post("/admin/bookings/{booking_id}/repair-work", dependencies=mutation)
def report_work(
    booking_id: UUID,
    data: WorkReport,
    request: Request,
    response: Response,
    db: Database,
) -> StaffQuoteView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        booking = assessment_access(db, booking_id, request, staff=True)
        require_store(actor, booking.store_id)
        quotes = history(db, booking)
        if not quotes or quotes[0].version != data.version:
            raise conflict(
                "repair_quote_changed", version=quotes[0].version if quotes else 0
            )
        quote = quotes[0]
        work = db.get(Booking, quote.work_booking_id) if quote.work_booking_id else None
        if work is None or work.state != "booked":
            raise conflict("repair_work_not_active")
        release_work(db, booking, quote, work, actor.id, data)
        audit_change(
            db,
            actor.id,
            "repair.work",
            subject_id=booking.id,
            store_id=booking.store_id,
            order_id=booking.order_id,
            changes={
                "minutes_worked": [data.minutes_worked],
                "finished": [data.finished],
            },
        )
        return staff_quote_view(db, booking, quotes)
