from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import (
    Select,
    Subquery,
    and_,
    case,
    delete,
    func,
    or_,
    select,
    union,
    update,
)

from tori.account_export import (
    guest_visits,
    linked_orders,
    under_address,
    visit_for,
)
from tori.account_mail import cancel_visit_reminders, queue_proof
from tori.account_security import limit_account, mutation, require_recent_sign_in
from tori.admin_audit import audit_change
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    AccountDeletion,
    Appointment,
    Assessment,
    AssistantDailyTurn,
    AssistantExchange,
    AssistantPreference,
    Booking,
    CartLine,
    CartProposal,
    CartService,
    Checkout,
    ContentReport,
    CustomerAddress,
    DeliveryTrip,
    DeskRoleChange,
    DiscussionPost,
    Favourite,
    FitNotice,
    FrameSerial,
    GuestSession,
    HandoverEvent,
    Identity,
    KnowledgeGap,
    MailProof,
    Notice,
    Order,
    OrderAccessGrant,
    OrderHistory,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    Quote,
    Refund,
    RepairLine,
    RepairQuote,
    ReturnClaim,
    ReturnPhoto,
    Review,
    ReviewChange,
    RewardAccount,
    RideSignup,
    Setup,
    Shipment,
    SocialSignupProof,
    SupportMessage,
    SupportThread,
    TradeIn,
    User,
    WarrantyRequest,
    removed,
)
from tori.models import Session as LoginSession
from tori.order_access import customer
from tori.orders import locked_order
from tori.rates import database_time
from tori.rewards import lots
from tori.trade_in_credit import old_bike_order, quote_ends

router = APIRouter()
# What the desk can confirm comes first, then the rest, oldest first.
page_size = 50
# Then a price nobody came to pay no longer keeps the personal data here.
unpaid_repair_wait = timedelta(days=30)


class DeletionState(BaseModel):
    requested_at: datetime | None


class DeletionAsk(BaseModel):
    # The trade-in credits the page said would be lost, each with its amount in VND.
    seen_credits: dict[UUID, int] = Field(default_factory=dict, max_length=100)


class DeletionRequest(BaseModel):
    id: UUID
    email: str
    requested_at: datetime
    blockers: list[str]
    unpaid_repair_until: datetime | None


still_open = (
    AccountDeletion.withdrawn_at.is_(None),
    AccountDeletion.confirmed_at.is_(None),
)


def open_request(user: User) -> Select[AccountDeletion]:
    return select(AccountDeletion).where(
        AccountDeletion.user_id == user.id, *still_open
    )


@router.get("/me/deletion")
def deletion_state(request: Request, db: Database) -> DeletionState:
    with db.begin():
        found = db.scalar(open_request(customer(request, db)))
        return DeletionState(requested_at=found.requested_at if found else None)


@router.post("/me/deletion", dependencies=mutation)
def request_deletion(
    request: Request, db: Database, data: DeletionAsk | None = None
) -> DeletionState:
    user = customer(request, db)
    require_recent_sign_in(request, db)
    found = db.scalar(open_request(user))
    if found is None:
        # The locks wait for a return that is giving a credit back right now.
        rows = db.scalars(
            select(TradeIn)
            .where(TradeIn.user_id == user.id)
            .order_by(TradeIn.id)
            .with_for_update()
        ).all()
        # A page from before this check sends nothing: it has to be loaded again.
        seen = data.seen_credits if data else {}
        if received_credits(db, rows).items() - seen.items():
            raise HTTPException(409, detail={"code": "trade_in_credit_unseen"})
        limit_account(db, user, "deletion")
        found = AccountDeletion(user_id=user.id)
        db.add(found)
        queue_proof(db, "deletion_requested", user.email.lower(), user_id=user.id)
        db.flush()
    state = DeletionState(requested_at=found.requested_at)
    db.commit()
    return state


@router.delete("/me/deletion", status_code=204, dependencies=mutation)
def withdraw_deletion(request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        found = db.scalar(open_request(user).with_for_update())
        if found is None:
            raise HTTPException(404, detail={"code": "deletion_not_found"})
        found.withdrawn_at = database_time(db)
    return Response(status_code=204)


def received_credits(db: Database, rows: Iterable[TradeIn]) -> dict[UUID, int | None]:
    """The usable credits among these whose old bike the store already has, in VND."""
    now = database_time(db)
    return {
        row.id: row.credit_vnd
        for row in rows
        if row.order_id is None
        and (ends := quote_ends(row)) is not None
        and ends > now
        and old_bike_order(db, row) is not None
    }


def own_bookings(user: User, orders: Select[UUID] | list[UUID]) -> Select[UUID]:
    return (
        select(Booking.id)
        .outerjoin(Assessment, Assessment.booking_id == Booking.id)
        .where(
            or_(
                Booking.order_id.in_(orders),
                visit_for(orders),
                Assessment.principal == user.id,
            )
        )
    )


def newest_quotes(user: User, owned: Select[UUID]) -> Subquery:
    return (
        select(
            RepairQuote.assessment_id, func.max(RepairQuote.version).label("version")
        )
        .join(Assessment, Assessment.booking_id == RepairQuote.assessment_id)
        .where(
            or_(
                Assessment.principal == user.id,
                Assessment.booking_id.in_(guest_visits(user)),
            )
        )
        .group_by(RepairQuote.assessment_id)
        .subquery()
    )


def unpaid_repair_until(db: Database, user: User) -> datetime | None:
    """Until when finished work with a price to pay at the store holds the deletion."""
    newest = newest_quotes(user, linked_orders(user))
    finished = db.scalar(
        select(func.max(Booking.completed_at))
        .join(RepairQuote, RepairQuote.work_booking_id == Booking.id)
        .join(
            newest,
            (newest.c.assessment_id == RepairQuote.assessment_id)
            & (newest.c.version == RepairQuote.version),
        )
        .join(
            RepairLine,
            (RepairLine.assessment_id == RepairQuote.assessment_id)
            & (RepairLine.version == RepairQuote.version),
        )
        .where(
            Booking.reason == "finished",
            Booking.order_id.is_(None),
            ~RepairQuote.payment_untracked,
            RepairLine.scope["amount_vnd"].as_integer() > 0,
        )
    )
    until = finished and finished + unpaid_repair_wait
    return until if until and until > database_time(db) else None


def blockers(db: Database, user: User) -> list[str]:
    """What the shop and the customer still owe each other."""
    owned = linked_orders(user)
    units = (
        select(OrderUnit.id)
        .join(OrderLine)
        .where(OrderLine.order_id == Order.id)
        .correlate(Order)
    )
    collected = (
        select(Appointment.order_id)
        .where(Appointment.order_id == Order.id, Appointment.state == "collected")
        .correlate(Order)
        .exists()
    )
    in_hand = and_(
        Order.state == "kept",
        or_(
            select(Shipment.id)
            .where(
                Shipment.order_id == Order.id,
                Shipment.status.in_(("reserved", "preparing", "shipped", "returning")),
            )
            .correlate(Order)
            .exists(),
            units.where(OrderUnit.disposition == "awaiting_receipt").exists(),
            units.where(
                OrderUnit.disposition == "active",
                OrderUnit.pickup_store_id.is_not(None),
            ).exists()
            & ~collected,
        ),
    )
    unsettled = (
        select(Payment.order_id)
        .where(
            Payment.order_id == Order.id,
            or_(
                Payment.state.in_(("cash_due", "deposit_paid")),
                Payment.review_reason.is_not(None),
            ),
        )
        .correlate(Order)
        .exists()
    )
    newest = newest_quotes(user, owned)
    checks: list[tuple[str, Select[*tuple[Any, ...]]]] = [
        (
            "open_order",
            select(Order.id).where(
                Order.id.in_(owned),
                or_(Order.state.in_(("pending", "checking")), in_hand, unsettled),
            ),
        ),
        (
            "open_return",
            select(ReturnClaim.id).where(
                ReturnClaim.order_id.in_(owned),
                ReturnClaim.status.not_in(
                    ("completed", "rejected", "withdrawn", "exchanged")
                ),
            ),
        ),
        (
            "open_warranty",
            select(WarrantyRequest.id).where(
                WarrantyRequest.order_id.in_(owned),
                WarrantyRequest.status.not_in(("refused", "closed")),
            ),
        ),
        (
            "pending_refund",
            select(Refund.id).where(
                Refund.order_id.in_(owned), Refund.status != "succeeded"
            ),
        ),
        (
            "workshop",
            select(Booking.id).where(
                or_(
                    Booking.id.in_(own_bookings(user, owned)),
                    Booking.id.in_(guest_visits(user)),
                ),
                Booking.state.in_(("held", "booked", "checked_in")),
            ),
        ),
        # The bike waits here for an answer, or for work that was accepted.
        (
            "workshop",
            select(RepairQuote.version)
            .join(
                newest,
                (newest.c.assessment_id == RepairQuote.assessment_id)
                & (newest.c.version == RepairQuote.version),
            )
            .outerjoin(Booking, Booking.id == RepairQuote.work_booking_id)
            .where(
                or_(
                    RepairQuote.decision.is_(None),
                    Booking.id.is_not(None)
                    & Booking.reason.is_distinct_from("finished"),
                )
            ),
        ),
    ]
    found = {name for name, query in checks if db.scalar(query.limit(1)) is not None}
    if unpaid_repair_until(db, user):
        found.add("unpaid_repair")
    now = database_time(db)
    if any(
        lot.points > 0 and (lot.usable_at is None or lot.usable_at > now)
        for lot in lots(db, user.id)
    ):
        found.add("waiting_points")
    # The warning before the request could not name a credit that came back later.
    # Asking again gives it up, so this never blocks for good.
    credits = db.scalars(
        select(TradeIn)
        .join(AccountDeletion, AccountDeletion.user_id == TradeIn.user_id)
        .where(
            TradeIn.user_id == user.id,
            *still_open,
            TradeIn.updated_at > AccountDeletion.requested_at,
        )
    ).all()
    if received_credits(db, credits):
        found.add("trade_in_credit")
    if user.role != "customer":
        found.add("staff_account")
    return sorted(found)


@router.get("/admin/account-deletions")
def deletion_requests(
    request: Request,
    response: Response,
    db: Database,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[DeletionRequest]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        # shortcut: blockers are worked out for every open request on each page;
        # move them into SQL if open requests ever reach the thousands.
        rows = [
            DeletionRequest(
                id=found.id,
                email=user.email,
                requested_at=found.requested_at,
                blockers=blockers(db, user),
                unpaid_repair_until=unpaid_repair_until(db, user),
            )
            for found, user in db.execute(
                select(AccountDeletion, User)
                .join(User, User.id == AccountDeletion.user_id)
                .where(*still_open)
                .order_by(AccountDeletion.requested_at, AccountDeletion.id)
            )
        ]
    # Stable: within each group the oldest request stays first.
    rows.sort(key=lambda row: bool(row.blockers))
    return rows[offset : offset + page_size]


@router.post(
    "/admin/account-deletions/{request_id}/confirm",
    status_code=204,
    dependencies=mutation,
)
def confirm_deletion(request_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        require_recent_sign_in(request, db)
        user_id = db.scalar(
            select(AccountDeletion.user_id).where(AccountDeletion.id == request_id)
        )
        # The account first, as in every request of the customer: nothing new starts.
        user = db.get(User, user_id, with_for_update=True) if user_id else None
        found = db.scalar(
            select(AccountDeletion)
            .where(AccountDeletion.id == request_id)
            .where(*still_open)
            .with_for_update()
        )
        if user is None or found is None:
            raise HTTPException(404, detail={"code": "deletion_not_found"})
        held, visits = lock_history(db, user)
        reasons = blockers(db, user)
        if reasons:
            raise HTTPException(
                409, detail={"code": "deletion_blocked", "reasons": reasons}
            )
        erase(db, user, held, visits)
        found.confirmed_at = database_time(db)
        found.confirmed_by = actor.id
        audit_change(db, actor.id, "account.delete", subject_id=user.id)
    return Response(status_code=204)


def lock_history(db: Database, user: User) -> tuple[list[UUID], list[UUID]]:
    """Hold what staff could still change, in the order the desk locks it.

    Guest checkout and guest booking never hold the account, so a guest order or
    visit under the address can appear at any moment: only the orders and guest
    visits held here are erased.
    """
    # Sessions, then guests, then orders, as at sign-in and in every guest request.
    db.scalars(
        select(LoginSession.token_hash)
        .where(LoginSession.user_id == user.id)
        .order_by(LoginSession.token_hash)
        .with_for_update()
    ).all()
    linked = linked_orders(user)
    visited = or_(
        Assessment.booking_id.in_(own_bookings(user, linked)),
        Assessment.booking_id.in_(guest_visits(user)),
    )
    db.scalars(
        select(GuestSession.id)
        .where(
            or_(
                GuestSession.id.in_(
                    select(Order.principal).where(Order.id.in_(linked))
                ),
                GuestSession.id.in_(select(Assessment.principal).where(visited)),
            )
        )
        .order_by(GuestSession.id)
        .with_for_update()
    ).all()
    held = [
        order_id
        for order_id in db.scalars(
            select(Order.id)
            .where(Order.id.in_(linked_orders(user)))
            .order_by(Order.checkout_id, Order.id)
        ).all()
        if locked_order(db, order_id) is not None
    ]
    # A claim can commit while we wait on an order lock; keep only orders still linked.
    held = list(
        db.scalars(
            select(Order.id)
            .where(Order.id.in_(held), Order.id.in_(linked_orders(user)))
            .order_by(Order.checkout_id, Order.id)
        ).all()
    )
    locked = db.scalars(
        select(Booking.id)
        .where(
            or_(
                Booking.id.in_(own_bookings(user, held)),
                Booking.id.in_(guest_visits(user)),
            )
        )
        .order_by(Booking.id)
        .with_for_update()
    ).all()
    # Another deletion can clear a contact while we wait; keep only visits still linked.
    visits = list(
        db.scalars(
            select(Assessment.booking_id).where(
                Assessment.booking_id.in_(locked),
                Assessment.booking_id.in_(guest_visits(user)),
            )
        )
    )
    return held, visits


def without_person(snapshot: dict[str, Any]) -> dict[str, Any]:
    kept = {name: value for name, value in snapshot.items() if name != "contact"}
    terms = kept.get("request", {})
    # A delivery area is only valid together with some address.
    if terms.get("delivery_address"):
        kept["request"] = {**terms, "delivery_address": removed}
    return kept


def erase(db: Database, user: User, owned: list[UUID], visits: list[UUID]) -> None:
    """Every table with personal data. The caller holds the account, `owned` and
    `visits`, the guest visits under the proven address."""
    bookings = [*db.scalars(own_bookings(user, owned)), *visits]

    # Orders and payments stay for the books, without the person.
    checkouts = set(db.scalars(select(Checkout.id).where(Checkout.user_id == user.id)))
    # A guest's checkout outlives an unpaid order and may be someone else's cart
    # by now: of it, only the prices this order was placed with go.
    quotes = set()
    for order in db.scalars(select(Order).where(Order.id.in_(owned))):
        quotes.add(order.quote_id)
        order.snapshot = without_person(order.snapshot)
        # A digest over a name, an address and a phone number can be guessed back.
        order.request_digest = removed
    for quote in db.scalars(
        select(Quote).where(or_(Quote.checkout_id.in_(checkouts), Quote.id.in_(quotes)))
    ):
        kept = without_person(quote.snapshot)
        if kept.get("quote", {}).get("point_offer"):
            # It dates the last visit or purchase; an order keeps its own copy.
            kept["quote"] = {**kept["quote"], "point_offer": None}
        quote.snapshot = kept
    for job in db.scalars(
        select(OutboxJob).where(
            OutboxJob.order_id.in_(owned), OutboxJob.kind == "create_session"
        )
    ):
        sent = {
            name: value
            for name, value in job.payload.get("request", {}).items()
            if name != "customer_email"
        }
        job.payload = {**job.payload, "request": sent}
    # The carrier's page for this number shows who received the parcel.
    db.execute(
        update(Shipment).where(Shipment.order_id.in_(owned)).values(tracking=None)
    )
    # The ward comes from the address; a missed visit's reason is staff's own words.
    db.execute(
        update(DeliveryTrip)
        .where(
            DeliveryTrip.shipment_id.in_(
                select(Shipment.id).where(Shipment.order_id.in_(owned))
            )
        )
        .values(
            place=None,
            failed_reason=case(
                (DeliveryTrip.failed_reason.is_(None), None), else_=removed
            ),
        )
    )
    db.execute(
        update(ReturnClaim)
        .where(ReturnClaim.order_id.in_(owned))
        .values(
            reason=removed,
            inspection_reason=case(
                (ReturnClaim.inspection_reason.is_(None), None), else_=removed
            ),
        )
    )
    db.execute(
        delete(ReturnPhoto).where(
            or_(ReturnPhoto.order_id.in_(owned), ReturnPhoto.owner_id == user.id)
        )
    )
    db.execute(delete(OrderAccessGrant).where(OrderAccessGrant.order_id.in_(owned)))
    # Warranty claims keep their steps for the brand; the words of both sides go.
    db.execute(
        update(WarrantyRequest)
        .where(WarrantyRequest.order_id.in_(owned))
        .values(
            fault=removed,
            note=case((WarrantyRequest.note.is_(None), None), else_=removed),
        )
    )
    db.execute(
        update(OrderHistory)
        .where(
            OrderHistory.order_id.in_(owned),
            OrderHistory.operation.startswith("warranty:"),
            OrderHistory.details.has_key("note"),
        )
        .values(details={"note": removed})
    )
    # Handovers and frame serials stay, for they name the bike, not its rider; staff's
    # words go. The database lets these two histories change in no other way.
    units = select(OrderUnit.id).join(OrderLine).where(OrderLine.order_id.in_(owned))
    db.execute(
        update(HandoverEvent)
        .where(
            HandoverEvent.unit_id.in_(units),
            # The key stays: warranty.handed_variant looks for it.
            HandoverEvent.facts.has_key("consent_reference"),
        )
        .values(facts=HandoverEvent.facts.op("||")({"consent_reference": removed}))
    )
    db.execute(
        update(FrameSerial)
        .where(FrameSerial.unit_id.in_(units), FrameSerial.reason.is_not(None))
        .values(reason=removed)
    )
    # A review stays, and so does the record of who hid it; staff's words go. The lock
    # comes first: an administrator may be hiding one with a reason right now.
    reviews = db.scalars(
        select(Review.id)
        .where(Review.author_id == user.id)
        .order_by(Review.id)
        .with_for_update()
    ).all()
    db.execute(
        update(ReviewChange)
        .where(ReviewChange.review_id.in_(reviews))
        .values(reason=removed)
    )
    # Reports on those reviews stay decided; their words and staff's go.
    db.execute(
        update(ContentReport)
        .where(ContentReport.review_id.in_(reviews))
        .values(
            note=None,
            decision_reason=case(
                (ContentReport.decision_reason.is_not(None), removed), else_=None
            ),
        )
    )
    # Missed and refused visits, and returns, keep their steps; staff's words go.
    # The payment `reference` beside them stays, so that the money can be traced.
    db.execute(
        update(OrderHistory)
        .where(
            OrderHistory.order_id.in_(owned),
            or_(
                OrderHistory.operation.startswith("cash:"),
                OrderHistory.operation.startswith("return:"),
                # A handover refused because of the old bike.
                OrderHistory.operation.startswith("cancel:"),
            ),
            OrderHistory.details.has_key("reason"),
        )
        .values(details=OrderHistory.details.op("||")({"reason": removed}))
    )

    # Nobody waits for the answer to an open request: it leaves the store's queue.
    db.execute(
        update(TradeIn)
        .where(TradeIn.user_id == user.id, TradeIn.status == "requested")
        .values(
            status="declined",
            note=removed,
            updated_at=func.now(),
            revision=TradeIn.revision + 1,
        )
    )
    # A trade-in keeps its credit for the order that used it; the words go.
    db.execute(
        update(TradeIn)
        .where(TradeIn.user_id == user.id)
        .values(
            bike=removed,
            condition=removed,
            photo_findings=None,
            note=case((TradeIn.note.is_(None), None), else_=removed),
            proposed_vnd=None,
            proposed_note=None,
            proposed_by=None,
        )
    )

    # Workshop visits: the time and the work stay, the contact and the words go.
    for visit in db.scalars(
        select(Assessment).where(Assessment.booking_id.in_(bookings))
    ):
        visit.request_data = {**visit.request_data, "contact": None}
    cancel_visit_reminders(db, bookings)
    # On repair work the reason is a fixed code that says whether it can be paid.
    db.execute(
        update(Booking)
        .where(
            Booking.id.in_(bookings),
            ~and_(Booking.name == "Repair", Booking.reason.in_(("finished", "paused"))),
        )
        .values(reason=None)
    )
    db.execute(
        update(RepairQuote)
        .where(RepairQuote.assessment_id.in_(bookings))
        .values(reason=removed)
    )
    for notice in db.scalars(
        select(FitNotice).where(FitNotice.booking_id.in_(bookings))
    ):
        if notice.resolution is not None:
            notice.resolution = {**notice.resolution, "reason": ""}
        if notice.staff_attestation is not None:
            notice.staff_attestation = {**notice.staff_attestation, "reason": ""}

    # Letters to the shop hold names, numbers and addresses in free text.
    threads = list(
        db.scalars(
            select(SupportThread.id)
            .where(
                or_(
                    SupportThread.customer_id == user.id,
                    SupportThread.order_id.in_(owned),
                )
            )
            .order_by(SupportThread.id)
            .with_for_update()
        )
    )
    db.execute(delete(SupportMessage).where(SupportMessage.thread_id.in_(threads)))
    db.execute(delete(SupportThread).where(SupportThread.id.in_(threads)))

    # Unsent mail finds its proof or its contact gone and is dropped, and a back-in-stock
    # request goes with its proof. After the chats,
    # whose locks wait for a staff reply that is just queueing its mail.
    linked = (
        select(SocialSignupProof.proof_id)
        .join(
            Identity,
            (Identity.provider == SocialSignupProof.provider)
            & (Identity.subject == SocialSignupProof.subject),
        )
        .where(Identity.user_id == user.id)
    )
    db.execute(
        delete(MailProof).where(
            or_(
                MailProof.user_id == user.id,
                # Not the proofs of an account the dots migration left in another spelling.
                under_address(MailProof.email, user)
                & ~select(User.id)
                .where(
                    User.id != user.id,
                    under_address(User.email, user),
                    or_(
                        User.id == MailProof.user_id,
                        func.lower(User.email) == func.lower(MailProof.email),
                    ),
                )
                .exists(),
                MailProof.order_id.in_(owned),
                MailProof.id.in_(linked),
            )
        )
    )

    db.execute(delete(CartProposal).where(CartProposal.checkout_id.in_(checkouts)))
    db.execute(delete(CartService).where(CartService.checkout_id.in_(checkouts)))
    db.execute(delete(CartLine).where(CartLine.checkout_id.in_(checkouts)))
    db.execute(delete(CustomerAddress).where(CustomerAddress.user_id == user.id))
    db.execute(delete(Setup).where(Setup.user_id == user.id))
    db.execute(delete(Favourite).where(Favourite.user_id == user.id))
    db.execute(delete(Notice).where(Notice.user_id == user.id))
    # The place goes back to the ride.
    db.execute(delete(RideSignup).where(RideSignup.user_id == user.id))
    db.execute(delete(DiscussionPost).where(DiscussionPost.author_id == user.id))
    db.execute(delete(ContentReport).where(ContentReport.reporter_id == user.id))
    db.execute(
        delete(AssistantDailyTurn).where(AssistantDailyTurn.principal == user.id)
    )
    db.execute(delete(KnowledgeGap).where(KnowledgeGap.user_id == user.id))
    db.execute(delete(Identity).where(Identity.user_id == user.id))
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    # A guest's chat outlives its session for as long as an order or a visit names it.
    guests = union(
        select(Order.principal).where(Order.id.in_(owned)),
        select(Assessment.principal).where(Assessment.booking_id.in_(bookings)),
    )
    # An answer still being written belongs to the old conversation and is not stored.
    db.execute(
        update(GuestSession)
        .where(GuestSession.id.in_(guests))
        .values(conversation=func.gen_random_uuid())
    )
    db.execute(delete(AssistantExchange).where(AssistantExchange.guest_id.in_(guests)))
    db.execute(delete(KnowledgeGap).where(KnowledgeGap.guest_id.in_(guests)))

    # What it says about the goods stays public, without the name.
    db.execute(
        update(Review).where(Review.author_id == user.id).values(display_name=None)
    )

    # Role changes keep their steps; staff's words go.
    db.execute(
        update(DeskRoleChange)
        .where(DeskRoleChange.user_id == user.id)
        .values(reason=removed)
    )

    # The row stays: orders, reviews, points and votes refer to it.
    user.email = f"deleted-{user.id}@deleted.invalid"
    user.name = None
    user.phone = None
    user.password_hash = None
    user.email_verified_at = None
    user.active = False
    user.personal_home = False
    db.execute(
        delete(AssistantPreference).where(AssistantPreference.user_id == user.id)
    )
    db.execute(
        update(RewardAccount)
        .where(RewardAccount.user_id == user.id)
        .values(offers=False)
    )
