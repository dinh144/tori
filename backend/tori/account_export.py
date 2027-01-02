"""The customer's own data as one file. Fields are named one by one on purpose: a new
column stays out until someone decides that the customer may read it."""

from collections import defaultdict
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response
from sqlalchemy import (
    ColumnElement,
    Select,
    SQLColumnExpression,
    Text,
    and_,
    case,
    cast,
    false,
    func,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import array

from tori.account_security import limit_account, mutation, require_recent_sign_in
from tori.address import ideographic_stops, normalize_email
from tori.checkout import QuoteView
from tori.db import Database
from tori.delivery_trips import trip_view
from tori.fulfilment import counter_sale, trade_in_refusal
from tori.models import (
    Appointment,
    Assessment,
    AssistantPreference,
    AssistantTurn,
    BankTransfer,
    Booking,
    Brand,
    Checkout,
    ContentReport,
    CustomerAddress,
    DeliveryTrip,
    DiscussionPost,
    Favourite,
    FrameSerial,
    GroupRide,
    Identity,
    KnowledgeGap,
    LaunchBuild,
    LaunchItem,
    LaunchVote,
    MailProof,
    Notice,
    Order,
    OrderClaim,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    PointClaim,
    Product,
    ProductTranslation,
    Quote,
    Refund,
    ReturnClaim,
    ReturnPhoto,
    Review,
    RewardAccount,
    RewardEntry,
    RideSignup,
    Setup,
    SetupItem,
    Shipment,
    StaffInvite,
    StockAlert,
    Store,
    SupportMessage,
    SupportThread,
    TradeIn,
    User,
    Variant,
    WarrantyRequest,
)
from tori.order_access import customer
from tori.rates import database_time
from tori.repair import history, quote_view
from tori.rewards import balance

router = APIRouter()
Record = dict[str, Any]


def owned_orders(user: User) -> Select[UUID]:
    """A claimed guest order belongs to the account that claimed it."""
    return (
        select(Order.id)
        .outerjoin(OrderClaim)
        .where(func.coalesce(OrderClaim.user_id, Order.principal) == user.id)
    )


def under_address(contact: SQLColumnExpression[str], user: User) -> ColumnElement[bool]:
    """A guest's typed contact is the account's address, as `Mailbox` would store it."""
    # The database's own lower() turns 'İ' into 'i'; ICU lowercases like Python.
    typed = func.lower(func.btrim(contact).collate("und-x-icu"))
    domain = func.translate(func.split_part(typed, "@", 2), ideographic_stops, "...")
    address = func.split_part(typed, "@", 1) + "@" + domain
    return address == normalize_email(user.email)


def linked_orders(user: User) -> Select[UUID]:
    """Own orders, and unclaimed guest orders under the address the person proved."""
    if user.email_verified_at is None:
        return owned_orders(user)
    contact = Order.snapshot["contact"]["email"].astext
    guest = (
        Order.principal.not_in(select(User.id))
        & ~select(OrderClaim.order_id).where(OrderClaim.order_id == Order.id).exists()
        & under_address(contact, user)
    )
    return select(Order.id).where(or_(Order.id.in_(owned_orders(user)), guest))


def own_stock_alerts(user: User) -> ColumnElement[bool]:
    """Asked for signed in, or as a guest under the address the person proved."""
    return (
        false()
        if user.email_verified_at is None
        else StockAlert.email == normalize_email(user.email)
    )


def guest_visits(user: User) -> Select[UUID]:
    """Workshop visits booked without an account under the address the person proved."""
    contact = Assessment.request_data["contact"].astext
    return select(Assessment.booking_id).where(
        false()
        if user.email_verified_at is None
        else Assessment.principal.not_in(select(User.id)) & under_address(contact, user)
    )


def visit_for(orders: Select[UUID] | list[UUID]) -> ColumnElement[bool]:
    """A guest's first-year visit for one of these orders: it copied their contact."""
    order_id = Booking.policy["visit"]["order_id"].astext
    return and_(
        Assessment.principal.not_in(select(User.id)),
        order_id.in_(select(cast(Order.id, Text)).where(Order.id.in_(orders))),
    )


def records(db: Database, query: Select[*tuple[Any, ...]]) -> list[Record]:
    return [dict(row) for row in db.execute(query).mappings()]


def by_order(db: Database, query: Select[*tuple[Any, ...]]) -> dict[UUID, list[Record]]:
    grouped = defaultdict(list)
    for row in records(db, query):
        grouped[row.pop("order_id")].append(row)
    return grouped


def order_records(db: Database, user: User) -> list[Record]:
    owned = linked_orders(user)
    lines = by_order(
        db,
        select(
            OrderLine.order_id,
            OrderLine.sku,
            OrderLine.name,
            OrderLine.size,
            OrderLine.finish,
            OrderLine.quantity,
            OrderLine.unit_minor,
        )
        .where(OrderLine.order_id.in_(owned))
        .order_by(OrderLine.id),
    )
    payments = by_order(
        db,
        select(
            Payment.order_id, Payment.method, Payment.state, Payment.expected_minor
        ).where(Payment.order_id.in_(owned)),
    )
    banked = by_order(
        db,
        select(
            BankTransfer.order_id,
            BankTransfer.amount_minor,
            BankTransfer.reference,
            BankTransfer.transferred_at,
            BankTransfer.outcome,
        )
        .where(BankTransfer.order_id.in_(owned))
        .order_by(BankTransfer.received_at, BankTransfer.id),
    )
    shipments = by_order(
        db,
        select(
            Shipment.order_id,
            Shipment.id,
            Shipment.status,
            Shipment.tracking,
            Shipment.promised_on,
            Shipment.shipped_at,
            Shipment.delivered_at,
        )
        .where(Shipment.order_id.in_(owned))
        .order_by(Shipment.id),
    )
    # What the tracker showed for each ride; a missed one stays missed.
    trips = defaultdict(list)
    now = database_time(db)
    for trip, shipment, store in db.execute(
        select(DeliveryTrip, Shipment, Store.code)
        .join(Shipment, Shipment.id == DeliveryTrip.shipment_id)
        .join(Store, Store.id == Shipment.store_id)
        .where(Shipment.order_id.in_(owned))
        .order_by(DeliveryTrip.attempt)
    ):
        view = trip_view(trip, shipment, store, now)
        trips[shipment.id].append(
            {
                "attempt": view.attempt,
                "state": "failed" if view.failed_at else view.state,
                "steps": [step.model_dump() for step in view.steps],
                "failed_at": view.failed_at,
                "failed_reason": view.failed_reason,
            }
        )
    for rows in shipments.values():
        for row in rows:
            row["simulated_trips"] = trips[row.pop("id")]
    pickups = by_order(
        db,
        select(
            Appointment.order_id,
            Store.name_vi.label("store"),
            PickupSlot.starts_at,
            Appointment.state,
        )
        .join(PickupSlot, PickupSlot.id == Appointment.slot_id)
        .join(Store, Store.id == PickupSlot.store_id)
        .where(Appointment.order_id.in_(owned)),
    )
    refunds = by_order(
        db,
        select(Refund.order_id, Refund.amount_minor, Refund.status)
        .where(Refund.order_id.in_(owned))
        .order_by(Refund.id),
    )
    # Links, as the pictures would make the file many megabytes large.
    link = func.concat(
        "/api/orders/", ReturnPhoto.order_id, "/return-photos/", ReturnPhoto.id
    )
    photos = (
        select(func.coalesce(func.array_agg(link), array([], type_=Text)))
        .where(ReturnPhoto.claim_id == ReturnClaim.id)
        .correlate(ReturnClaim)
        .scalar_subquery()
    )
    faults = (
        select(func.coalesce(func.array_agg(link), array([], type_=Text)))
        .where(ReturnPhoto.warranty_id == WarrantyRequest.id)
        .correlate(WarrantyRequest)
        .scalar_subquery()
    )
    returns = by_order(
        db,
        select(
            ReturnClaim.order_id,
            ReturnClaim.requested_at,
            ReturnClaim.issue,
            ReturnClaim.reason,
            ReturnClaim.status,
            Variant.sku.label("exchange_sku"),
            photos.label("photos"),
        )
        .outerjoin(Variant, Variant.id == ReturnClaim.exchange_variant_id)
        .where(ReturnClaim.order_id.in_(owned))
        .order_by(ReturnClaim.requested_at, ReturnClaim.id),
    )
    warranties = by_order(
        db,
        select(
            WarrantyRequest.order_id,
            OrderLine.name.label("item"),
            WarrantyRequest.requested_at,
            WarrantyRequest.updated_at,
            WarrantyRequest.status,
            WarrantyRequest.fault,
            WarrantyRequest.note,
            faults.label("photos"),
        )
        .join(OrderUnit, OrderUnit.id == WarrantyRequest.unit_id)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .where(WarrantyRequest.order_id.in_(owned))
        .order_by(WarrantyRequest.requested_at, WarrantyRequest.id),
    )
    # The serial the customer is shown: the one that still holds.
    frames = by_order(
        db,
        select(
            OrderLine.order_id,
            OrderLine.name.label("item"),
            # A product that staff added has its serial under the code of its brand.
            func.coalesce(Brand.name, FrameSerial.brand).label("brand"),
            FrameSerial.serial,
        )
        .join(OrderUnit, OrderUnit.id == FrameSerial.unit_id)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .outerjoin(Brand, Brand.code == FrameSerial.brand)
        .where(OrderLine.order_id.in_(owned), FrameSerial.holds)
        .order_by(FrameSerial.id),
    )
    result = []
    for order in db.scalars(
        select(Order)
        .where(Order.id.in_(owned))
        .order_by(Order.deadline.desc(), Order.id)
    ):
        request = order.snapshot.get("request", {})
        quote = order.snapshot.get("quote")
        price = QuoteView.model_validate(quote) if quote else None
        refusal = (
            trade_in_refusal(db, order) if price and price.trade_in_minor else None
        )
        result.append(
            {
                "id": order.id,
                "placed_at": order.snapshot.get("reserved_at"),
                "state": order.state,
                "sold_at_counter": counter_sale(db, order.id) is not None,
                "currency": order.currency,
                "total_minor": order.total_minor,
                "fee_minor": price and price.fee_minor,
                "discount_minor": price and price.discount_minor,
                "trade_in_minor": price and price.trade_in_minor,
                "trade_in_refusal": refusal and refusal.model_dump(),
                "contact": order.snapshot.get("contact"),
                "delivery_locality": request.get("delivery_locality"),
                "delivery_address": request.get("delivery_address"),
                "lines": lines[order.id],
                "payment": next(iter(payments[order.id]), None),
                "bank_transfers": banked[order.id],
                "shipments": shipments[order.id],
                "pickup": next(iter(pickups[order.id]), None),
                "refunds": refunds[order.id],
                "returns": returns[order.id],
                "warranties": warranties[order.id],
                "frame_serials": frames[order.id],
            }
        )
    return result


def booking_records(db: Database, user: User) -> list[Record]:
    result = []
    for booking, store, contact, currency in db.execute(
        select(
            Booking,
            Store.name_vi,
            Assessment.request_data["contact"].astext,
            Order.currency,
        )
        .join(Store, Store.id == Booking.store_id)
        .outerjoin(Assessment, Assessment.booking_id == Booking.id)
        .outerjoin(Order, Order.id == Booking.order_id)
        .where(
            or_(
                Booking.order_id.in_(linked_orders(user)),
                visit_for(linked_orders(user)),
                Assessment.principal == user.id,
                Booking.id.in_(guest_visits(user)),
            )
        )
        .order_by(Booking.starts_at, Booking.id)
    ):
        quotes = history(db, booking) if booking.order_id is None else []
        result.append(
            {
                "id": booking.id,
                "order_id": booking.order_id,
                "service": booking.name,
                "store": store,
                "starts_at": booking.starts_at,
                "ends_at": booking.ends_at,
                "state": booking.state,
                "reason": booking.reason,
                "contact": contact,
                "currency": currency,
                "net_minor": booking.net_minor,
                "visit": booking.policy.get("visit"),
                "repair_quote": quote_view(db, quotes) if quotes else None,
            }
        )
    return result


def support_records(db: Database, user: User) -> list[Record]:
    threads = list(
        db.scalars(
            select(SupportThread)
            .where(
                or_(
                    SupportThread.customer_id == user.id,
                    SupportThread.order_id.in_(linked_orders(user)),
                )
            )
            .order_by(SupportThread.created_at, SupportThread.id)
        )
    )
    attached = defaultdict(list)
    for thread_id, seq, photo_id in db.execute(
        select(ReturnPhoto.thread_id, ReturnPhoto.message_seq, ReturnPhoto.id)
        .where(ReturnPhoto.thread_id.in_([thread.id for thread in threads]))
        .order_by(ReturnPhoto.created_at, ReturnPhoto.id)
    ):
        attached[thread_id, seq].append(
            f"/api/support/threads/{thread_id}/photos/{photo_id}"
        )
    messages = defaultdict(list)
    for message in db.scalars(
        select(SupportMessage)
        .where(SupportMessage.thread_id.in_([thread.id for thread in threads]))
        .order_by(SupportMessage.thread_id, SupportMessage.seq)
    ):
        messages[message.thread_id].append(
            {
                "from": "shop" if message.staff else "you",
                "sent_at": message.sent_at,
                "body": message.body,
                "photos": attached[message.thread_id, message.seq],
            }
        )
    return [
        {
            "started_at": thread.created_at,
            "closed": thread.closed,
            "messages": messages[thread.id],
        }
        for thread in threads
    ]


def quoted_prices(user: User) -> Select[dict[str, Any]]:
    return (
        select(Quote.snapshot)
        .join(Checkout)
        .where(
            Checkout.user_id == user.id,
            # A sign-in takes over the browser's cart with the prices a guest asked for.
            Quote.snapshot["principal"].astext == str(user.id),
        )
    )


def offer_records(db: Database, user: User) -> list[Record]:
    """The offers that were kept with a price, each with its reason, once."""
    found = {
        (offer["since"], offer["reason"], offer["points"])
        for snapshot in db.scalars(quoted_prices(user))
        if (offer := snapshot.get("quote", {}).get("point_offer"))
    }
    return [
        {"since": since, "reason": reason, "points": points}
        for since, reason, points in sorted(found)
    ]


def address_records(db: Database, user: User) -> list[Record]:
    """Addresses live in orders and in prices asked for at checkout."""
    ordered = select(Order.snapshot).where(Order.id.in_(linked_orders(user)))
    found = {
        (request.get("delivery_locality"), request["delivery_address"])
        for query in (quoted_prices(user), ordered)
        for snapshot in db.scalars(query)
        if (request := snapshot.get("request", {})).get("delivery_address")
    }
    return [
        {"locality": locality, "address": address}
        for locality, address in sorted(
            found, key=lambda pair: (pair[0] or "", pair[1])
        )
    ]


def account_data(db: Database, user: User, now: datetime) -> Record:
    account = db.get(RewardAccount, user.id)
    providers = db.scalars(
        select(Identity.provider)
        .where(Identity.user_id == user.id)
        .order_by(Identity.provider)
    )
    setups = [
        {
            "saved_at": setup.created_at,
            "items": list(
                db.scalars(
                    select(SetupItem.selection)
                    .where(SetupItem.setup_id == setup.id)
                    .order_by(SetupItem.position)
                )
            ),
        }
        for setup in db.scalars(
            select(Setup)
            .where(Setup.user_id == user.id)
            .order_by(Setup.created_at, Setup.id)
        )
    ]
    return {
        "exported_at": now,
        "profile": {
            "email": user.email,
            "name": user.name,
            "phone": user.phone,
            "email_verified_at": user.email_verified_at,
            "created_at": user.created_at,
            "sign_in_with": [*(["password"] if user.password_hash else []), *providers],
            "personal_home": user.personal_home,
        },
        "assistant_memory": next(
            iter(
                records(
                    db,
                    select(
                        AssistantPreference.height_cm, AssistantPreference.budget_vnd
                    ).where(AssistantPreference.user_id == user.id),
                )
            ),
            None,
        ),
        "staff_invitations": records(
            db,
            select(
                StaffInvite.role,
                StaffInvite.store_id,
                StaffInvite.invited_at,
                MailProof.expires_at,
                MailProof.used_at.label("ended_at"),
            )
            .join(MailProof, MailProof.id == StaffInvite.proof_id)
            .where(MailProof.email == normalize_email(user.email))
            .order_by(StaffInvite.invited_at, StaffInvite.proof_id),
        ),
        "addresses": address_records(db, user),
        "address_book": records(
            db,
            select(
                CustomerAddress.label,
                CustomerAddress.recipient_name,
                CustomerAddress.phone,
                CustomerAddress.locality,
                CustomerAddress.ward,
                CustomerAddress.street,
                CustomerAddress.is_default,
                CustomerAddress.created_at,
                CustomerAddress.updated_at,
            )
            .where(CustomerAddress.user_id == user.id)
            .order_by(CustomerAddress.created_at, CustomerAddress.id),
        ),
        "stock_alerts": records(
            db,
            select(
                Variant.sku,
                ProductTranslation.name,
                StockAlert.locale,
                StockAlert.created_at,
            )
            .join(Variant, Variant.id == StockAlert.variant_id)
            .join(
                ProductTranslation, ProductTranslation.product_id == Variant.product_id
            )
            .where(own_stock_alerts(user), ProductTranslation.locale == "vi")
            .order_by(StockAlert.created_at, StockAlert.id),
        ),
        "orders": order_records(db, user),
        "bookings": booking_records(db, user),
        "reviews": records(
            db,
            select(
                OrderLine.sku,
                OrderLine.name,
                Review.rating,
                Review.body,
                Review.display_name,
                (~Review.shown).label("hidden"),
                Review.sample.label("sample"),
                Review.created_at,
                select(
                    func.coalesce(
                        func.array_agg(
                            func.concat("/api/me/review-photos/", ReturnPhoto.id)
                        ),
                        array([], type_=Text),
                    )
                )
                .where(ReturnPhoto.review_id == Review.id)
                .correlate(Review)
                .scalar_subquery()
                .label("photos"),
            )
            .join(OrderLine, OrderLine.id == Review.line_id)
            .where(Review.author_id == user.id, Review.deleted_at.is_(None))
            .order_by(Review.created_at, Review.id),
        ),
        "support": support_records(db, user),
        "points": {
            "balance": balance(db, user.id, now),
            "entries": records(
                db,
                select(
                    RewardEntry.kind,
                    RewardEntry.points,
                    RewardEntry.order_id,
                    RewardEntry.created_at,
                    RewardEntry.usable_at,
                    RewardEntry.expires_at,
                )
                .where(RewardEntry.user_id == user.id)
                .order_by(RewardEntry.created_at, RewardEntry.key),
            ),
            "offers": {
                "enabled": account is not None and account.offers,
                "taken": records(
                    db,
                    select(PointClaim.order_id, PointClaim.points)
                    .where(PointClaim.user_id == user.id)
                    .order_by(PointClaim.offer_id),
                ),
                "quoted": offer_records(db, user),
            },
        },
        "setups": setups,
        "trade_ins": trade_in_records(db, user),
        "votes": records(
            db,
            select(LaunchItem.name_vi.label("name"), LaunchVote.created_at)
            .join(LaunchVote)
            .where(LaunchVote.user_id == user.id)
            .order_by(LaunchVote.created_at, LaunchItem.id),
        ),
        "rides": records(
            db,
            select(
                GroupRide.name_vi.label("name"),
                GroupRide.starts_at,
                RideSignup.created_at.label("signed_up_at"),
            )
            .join(RideSignup)
            .where(RideSignup.user_id == user.id)
            .order_by(GroupRide.starts_at, GroupRide.id),
        ),
        "builds": records(
            db,
            select(
                LaunchBuild.name,
                LaunchBuild.body,
                LaunchBuild.author,
                LaunchBuild.approved,
                LaunchBuild.reason,
                LaunchBuild.created_at,
            )
            .where(LaunchBuild.author_id == user.id)
            .order_by(LaunchBuild.created_at, LaunchBuild.id),
        ),
        "favourites": records(
            db,
            select(Product.slug.label("product"), Favourite.created_at)
            .join(Favourite)
            .where(Favourite.user_id == user.id)
            .order_by(Favourite.created_at, Product.slug),
        ),
        "notices": records(
            db,
            select(Notice.kind, Notice.reference, Notice.created_at, Notice.read_at)
            .where(Notice.user_id == user.id)
            .order_by(Notice.created_at, Notice.id),
        ),
        "questions_and_comments": records(
            db,
            select(
                DiscussionPost.body,
                DiscussionPost.author,
                DiscussionPost.answer,
                DiscussionPost.hidden,
                case((DiscussionPost.hidden, DiscussionPost.moderation_reason)).label(
                    "reason"
                ),
                Product.slug.label("product"),
                DiscussionPost.journal_slug.label("article"),
                LaunchBuild.name.label("build"),
                DiscussionPost.created_at,
            )
            .outerjoin(Product, Product.id == DiscussionPost.product_id)
            .outerjoin(LaunchBuild, LaunchBuild.id == DiscussionPost.build_id)
            .where(DiscussionPost.author_id == user.id)
            .order_by(DiscussionPost.created_at, DiscussionPost.id),
        ),
        "reports": records(
            db,
            select(ContentReport.reason, ContentReport.note, ContentReport.created_at)
            .where(ContentReport.reporter_id == user.id)
            .order_by(ContentReport.created_at, ContentReport.id),
        ),
        # What the assistant could not answer well, as the shop sees it.
        "assistant_questions": records(
            db,
            select(
                AssistantTurn.at.label("asked_at"),
                KnowledgeGap.question,
                KnowledgeGap.before.label("question_before"),
                KnowledgeGap.answer,
            )
            .join(AssistantTurn, AssistantTurn.id == KnowledgeGap.turn_id)
            .where(KnowledgeGap.user_id == user.id)
            .order_by(AssistantTurn.at, KnowledgeGap.id),
        ),
    }


def trade_in_records(db: Database, user: User) -> list[Record]:
    link = func.concat(
        "/api/trade-ins/", ReturnPhoto.trade_in_id, "/photos/", ReturnPhoto.id
    )
    photos = (
        select(func.coalesce(func.array_agg(link), array([], type_=Text)))
        .where(ReturnPhoto.trade_in_id == TradeIn.id)
        .correlate(TradeIn)
        .scalar_subquery()
    )
    return records(
        db,
        select(
            TradeIn.requested_at,
            TradeIn.updated_at,
            Store.name_vi.label("store"),
            TradeIn.bike,
            TradeIn.condition,
            TradeIn.status,
            TradeIn.credit_vnd,
            TradeIn.note,
            TradeIn.order_id,
            photos.label("photos"),
        )
        .join(Store, Store.id == TradeIn.store_id)
        .where(TradeIn.user_id == user.id)
        .order_by(TradeIn.requested_at, TradeIn.id),
    )


@router.post("/me/export", dependencies=mutation)
def export_account(request: Request, response: Response, db: Database) -> Record:
    """Built for this answer only: nothing is written to disk or kept."""
    user = customer(request, db)
    require_recent_sign_in(request, db)
    limit_account(db, user, "export")
    data = account_data(db, user, database_time(db))
    db.commit()
    response.headers["Content-Disposition"] = 'attachment; filename="tori-data.json"'
    return data
