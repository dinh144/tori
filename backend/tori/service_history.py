from collections import Counter, defaultdict
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import String, and_, cast, or_, select, tuple_
from sqlalchemy.orm import aliased

from tori.db import Database
from tori.handover import owned_orders
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    RepairLine,
    RepairQuote,
    RepairStockMovement,
    Service,
    Store,
    Variant,
)
from tori.order_access import customer
from tori.rates import local_time
from tori.repair import Scope, consumed_parts
from tori.workshop import service_names

router = APIRouter()
history_limit = 50


class PartView(BaseModel):
    name: str
    quantity: int


class ServiceJob(BaseModel):
    id: UUID
    completed_on: date
    store: dict[str, str]
    service: dict[str, str]
    work: list[str]
    parts: list[PartView]
    note: str | None


class BikeHistory(BaseModel):
    bike_id: UUID | None
    bike_name: str | None
    jobs: list[ServiceJob]


@router.get("/me/service-history")
def service_history(request: Request, db: Database) -> list[BikeHistory]:
    with db.begin():
        user = customer(request, db)
        orders = owned_orders(user.id).with_only_columns(Order.id).order_by(None)
        intake = aliased(Assessment)
        jobs = db.execute(
            select(Booking, Store, Service, RepairQuote)
            .join(Store, Store.id == Booking.store_id)
            .join(Service, Service.code == Booking.service_code)
            .outerjoin(RepairQuote, RepairQuote.work_booking_id == Booking.id)
            .outerjoin(Assessment, Assessment.booking_id == Booking.id)
            .outerjoin(intake, intake.booking_id == RepairQuote.assessment_id)
            .where(
                Booking.state == "completed",
                Booking.completed_at.is_not(None),
                Booking.service_code != "test-ride",
                or_(
                    and_(
                        RepairQuote.work_booking_id.is_(None),
                        Booking.service_code != "repair-assessment",
                        or_(
                            Booking.order_id.in_(orders),
                            and_(
                                Booking.order_id.is_(None),
                                Assessment.principal == user.id,
                            ),
                        ),
                    ),
                    and_(
                        intake.principal == user.id,
                        RepairQuote.decision == "accepted",
                        Booking.reason == "finished",
                    ),
                ),
            )
            .order_by(Booking.completed_at.desc(), Booking.id)
            .limit(history_limit)
        ).all()
        if not jobs:
            return []

        job_ids = [booking.id for booking, _, _, _ in jobs]
        # Older first-year visits record the bike in the visit policy.
        links = (
            select(BookingUnit.booking_id, BookingUnit.unit_id)
            .where(BookingUnit.booking_id.in_(job_ids))
            .union(
                select(Booking.id, OrderUnit.id)
                .join(
                    OrderUnit,
                    cast(OrderUnit.id, String)
                    == Booking.policy["visit"]["unit_id"].astext,
                )
                .where(
                    Booking.id.in_(job_ids),
                    Booking.service_code == "first-year-service",
                )
            )
            .subquery()
        )
        units: defaultdict[UUID, list[tuple[UUID, str, str, bool | None]]] = (
            defaultdict(list)
        )
        for booking_id, unit_id, name, kind, fitted in db.execute(
            select(
                links.c.booking_id,
                OrderUnit.id,
                OrderLine.name,
                Product.kind,
                BookingUnit.fitted,
            )
            .select_from(links)
            .join(OrderUnit, OrderUnit.id == links.c.unit_id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .outerjoin(
                BookingUnit,
                (BookingUnit.booking_id == links.c.booking_id)
                & (BookingUnit.unit_id == OrderUnit.id),
            )
            .where(OrderLine.order_id.in_(orders))
            .order_by(OrderUnit.id)
        ):
            units[booking_id].append((unit_id, name, kind, fitted))

        quote_keys = {
            (quote.assessment_id, quote.version)
            for _, _, _, quote in jobs
            if quote is not None
        }
        lines: defaultdict[tuple[UUID, int], list[Scope]] = defaultdict(list)
        used_parts: defaultdict[UUID, list[RepairStockMovement]] = defaultdict(list)
        if quote_keys:
            for assessment_id, version, scope in db.execute(
                select(RepairLine.assessment_id, RepairLine.version, RepairLine.scope)
                .where(
                    tuple_(RepairLine.assessment_id, RepairLine.version).in_(quote_keys)
                )
                .order_by(RepairLine.ordinal)
            ):
                lines[assessment_id, version].append(Scope.model_validate(scope))
            for movement in db.scalars(
                select(RepairStockMovement).where(
                    RepairStockMovement.assessment_id.in_(
                        {assessment_id for assessment_id, _ in quote_keys}
                    )
                )
            ):
                used_parts[movement.assessment_id].append(movement)

        groups: dict[UUID | None, BikeHistory] = {}
        for booking, store, service, quote in jobs:
            linked_units = units[booking.id]
            bikes: list[tuple[UUID | None, str | None]] = [
                (unit, name) for unit, name, kind, _ in linked_units if kind == "bike"
            ]
            parts = Counter(
                name
                for _, name, kind, fitted in linked_units
                if kind != "bike" and fitted
            )
            work: list[str] = []
            if quote is not None:
                used = consumed_parts(used_parts[quote.assessment_id])
                for line in lines[quote.assessment_id, quote.version]:
                    if line.kind == "labour":
                        work.append(line.description)
                    elif line.part is not None:
                        key = (line.part.variant_id, line.part.lot)
                        quantity = min(used[key], line.part.quantity)
                        if quantity > 0:
                            parts[line.description] += quantity
                            used[key] -= quantity
            assert booking.completed_at is not None
            names = service_names(db, booking, {service.code: service})
            job = ServiceJob(
                id=booking.id,
                completed_on=booking.completed_at.astimezone(local_time).date(),
                store={"vi": store.name_vi, "en": store.name_en},
                service={"vi": names["name_vi"], "en": names["name_en"]},
                work=work,
                parts=[
                    PartView(name=name, quantity=count) for name, count in parts.items()
                ],
                note=quote.reason if quote is not None else None,
            )
            for unit, bike_name in bikes or [(None, None)]:
                if unit not in groups:
                    groups[unit] = BikeHistory(
                        bike_id=unit, bike_name=bike_name, jobs=[]
                    )
                groups[unit].jobs.append(job)
        return sorted(groups.values(), key=lambda group: group.bike_id is None)
