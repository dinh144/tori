"""Rows for the search fields and lists of the staff desk, for a local demo only.

The demo history has no open returns, no measured parts and no workshop visit of one
bike. Nobody measured these pairs, and the shop would tell customers that they fit, so
`--desk-samples` is an option of its own that a public shop never needs, and it runs
only together with `--local-only`.
"""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import Text, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account_mail import demo_activity_domain
from tori.handover import handover_store
from tori.models import (
    Booking,
    BookingUnit,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Product,
    ReturnClaim,
    Service,
    Store,
    Variant,
    WorkshopDay,
)
from tori.rates import database_time, local_time, return_cutoff

lot = "DEMO"
label = "Dữ liệu demo: chưa ai đo thật"
# The category of the part, and the interface its evidence is about.
parts = (("chain", "chain"), ("brake-pads", "brake_pad"), ("tyre", "tyre"))
claim_states = ("requested", "requested", "approved")


def add_evidence(db: Session) -> int:
    source = {
        "kind": "measurement",
        "reference": label,
        "recorded_on": database_time(db).astimezone(local_time).date().isoformat(),
    }

    def first(*where: object) -> Variant:
        return db.scalars(
            select(Variant)
            .join(Product)
            .where(
                Product.lifecycle == "active",
                Variant.archived.is_(False),
                *where,  # type: ignore[arg-type]
            )
            .order_by(Variant.sku)
            .limit(1)
        ).one()

    host = first(Product.kind == "bike", Product.category == "road")
    for category, interface in parts:
        part = first(Product.category == category)
        for store_id in db.scalars(select(Store.id)):
            # The pair needs a known lot of the bike, not one more bike to sell.
            for variant, count in ((host, 0), (part, 2)):
                db.execute(
                    insert(Inventory)
                    .values(
                        store_id=store_id, variant_id=variant.id, lot=lot, on_hand=count
                    )
                    .on_conflict_do_nothing()
                )
        db.add(
            HardwareFitEvidence(
                host_variant_id=host.id,
                attachment_variant_id=part.id,
                host_revision=host.revision,
                attachment_revision=part.revision,
                host_lot=lot,
                attachment_lot=lot,
                interface=interface,
                evidence={
                    "dimensions": {"kind": "inspected"},
                    "host_source": source,
                    "attachment_source": source,
                    "installation_source": source,
                },
            )
        )
    return len(parts)


def add_bike_rows(db: Session) -> int:
    """A finished workshop visit and an open return for the bikes handed over last."""
    now = database_time(db)
    email = func.lower(Order.snapshot["contact"]["email"].astext)
    sold = db.execute(
        select(OrderUnit, Order.id, OrderHistory.recorded_at)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .join(Order, Order.id == OrderLine.order_id)
        .join(OrderHistory, OrderHistory.order_id == Order.id)
        .where(
            email.like(f"%@{demo_activity_domain}"),
            OrderHistory.operation == "collect",
            OrderLine.size.is_not(None),
            OrderUnit.disposition == "active",
            ~select(ReturnClaim.id).where(ReturnClaim.unit_id == OrderUnit.id).exists(),
        )
        .order_by(OrderHistory.recorded_at.desc(), OrderUnit.id)
        .limit(len(claim_states))
    ).all()
    service = db.get_one(Service, "build-check")
    for state, (unit, order_id, handed) in zip(claim_states, sold, strict=False):
        store_id = handover_store(unit)
        ends = handed - timedelta(minutes=30)
        starts = ends - timedelta(minutes=service.minutes)
        day = starts.astimezone(local_time).date()
        db.execute(
            insert(WorkshopDay)
            .values(store_id=store_id, day=day, intervals=[])
            .on_conflict_do_nothing()
        )
        visit = Booking(
            id=uuid4(),
            order_id=order_id,
            service_code=service.code,
            service_revision=service.revision,
            name=service.name_vi,
            store_id=store_id,
            day=day,
            starts_at=starts,
            ends_at=ends,
            state="completed",
            checked_in_at=starts,
            completed_at=ends,
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
            policy={},
            reason=label,
        )
        db.add(visit)
        db.flush()
        db.add(BookingUnit(booking_id=visit.id, unit_id=unit.id))
        db.add(
            ReturnClaim(
                unit_id=unit.id,
                order_id=order_id,
                status=state,
                reason="Dữ liệu demo: khách muốn trả xe",
                requested_at=min(now, handed + timedelta(days=1)),
                cutoff_at=return_cutoff(handed),
            )
        )
    return len(sold)


def seed_desk(db: Session) -> tuple[int, int]:
    """How many fit pairs, and how many bikes with a visit and an open return."""
    made = cast(HardwareFitEvidence.evidence, Text).contains(label)
    if db.scalar(select(HardwareFitEvidence.id).where(made).limit(1)) is not None:
        return 0, 0
    bikes = add_bike_rows(db)
    if not bikes:
        raise SystemExit("There are no demo sales yet: run --activity first.")
    return add_evidence(db), bikes
