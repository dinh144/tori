from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import pairwise
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, PrivateAttr
from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.hardware_fit import FitPair
from tori.models import (
    Appointment,
    Booking,
    BookingUnit,
    OrderUnit,
    PickupSlot,
    Service,
    WorkshopDay,
)
from tori.rates import Moment, local_time


class FittedReturnTerms(BaseModel):
    revision: int = 1
    notice_en: str = "Accessories fitted by our workshop cannot be returned for a change of mind. You can still report faulty, wrong or incorrectly matched goods."
    notice_vi: str = "Phụ kiện do xưởng lắp không được trả vì đổi ý. Bạn vẫn có thể báo hàng lỗi, giao sai hoặc không tương thích như đã tư vấn."


def earliest_pickup(
    now: datetime, lead_from: datetime, includes_bike: bool, work_ends: list[datetime]
) -> datetime:
    lead = lead_from + timedelta(hours=24) if includes_bike else now
    return max(now, lead, *work_ends) if work_ends else max(now, lead)


def occupied(db: Session, slot_id: int, *, exclude: UUID | None = None) -> int:
    query = (
        select(func.count())
        .select_from(Appointment)
        .where(
            Appointment.slot_id == slot_id, Appointment.state.in_(("held", "booked"))
        )
    )
    if exclude is not None:
        query = query.where(Appointment.order_id != exclude)
    return db.scalar(query) or 0


def slot_available(
    db: Session,
    slot: PickupSlot,
    now: datetime,
    earliest: datetime,
    store_id: int | None,
    *,
    exclude: UUID | None = None,
) -> bool:
    return (
        not slot.closed
        and slot.store_id == store_id
        and slot.starts_at > now
        and slot.starts_at >= earliest
        and occupied(db, slot.id, exclude=exclude) < slot.capacity
    )


class ServiceSelection(BaseModel):
    service: str = Field(min_length=1, max_length=80)
    store_id: int = Field(gt=0, le=2_147_483_647)
    starts_at: Moment
    goods_skus: list[str] = Field(default_factory=list, max_length=100)
    fit_pin: str | None = Field(default=None, min_length=1, max_length=128)


class CartServiceView(ServiceSelection):
    id: UUID


class ServiceOffer(CartServiceView):
    service_revision: int
    name: str
    ends_at: datetime
    gross_minor: int
    discount_minor: int = 0
    net_minor: int
    no_show_fee_minor: int
    no_show_refund_minor: int
    fitted_return_terms: FittedReturnTerms | None = None
    _fit_pair: FitPair | None = PrivateAttr(default=None)


def pinned_fit_valid(
    booking: Booking, pair: FitPair | None, units: list[tuple[int, OrderUnit]]
) -> bool:
    if booking.fit_pin is None:
        return False
    return (
        pair is not None
        and booking.policy.get("fit_pair") == pair.model_dump(mode="json")
        and len(units) == 2
        and {variant: unit.lot for variant, unit in units} == pair.units
        and all(goods_ready(unit, booking.store_id) for _, unit in units)
    )


def goods_ready(unit: OrderUnit, store_id: int) -> bool:
    return (
        unit.disposition == "active"
        and unit.source_store_id == store_id
        and unit.transfer_id is None
        and unit.pickup_store_id in (None, store_id)
    )


def no_show_fee(net_minor: int) -> int:
    return (net_minor * 30 + 50) // 100


def day_key(store_id: int, start: datetime) -> tuple[int, date]:
    return store_id, start.astimezone(local_time).date()


def minutes(start: datetime, end: datetime) -> int:
    return (end - start) // timedelta(minutes=1)


def on_grid(start: datetime) -> bool:
    local = start.astimezone(local_time)
    return local.minute % 15 == 0 and local.second == local.microsecond == 0


def lock_days(
    db: Session, keys: set[tuple[int, date]]
) -> dict[tuple[int, date], WorkshopDay]:
    for store_id, day in sorted(keys):
        db.execute(
            insert(WorkshopDay)
            .values(store_id=store_id, day=day, intervals=[])
            .on_conflict_do_nothing()
        )
        db.execute(
            select(WorkshopDay)
            .where(WorkshopDay.store_id == store_id, WorkshopDay.day == day)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()
    return load_days(db, keys)


def load_days(
    db: Session, keys: set[tuple[int, date]]
) -> dict[tuple[int, date], WorkshopDay]:
    return {
        (day.store_id, day.day): day
        for day in db.scalars(
            select(WorkshopDay).where(
                tuple_(WorkshopDay.store_id, WorkshopDay.day).in_(keys)
            )
        )
    }


capacity_states = ("held", "booked", "checked_in", "completed", "no_show", "corrected")


def within_day(day: WorkshopDay, start: datetime, end: datetime) -> bool:
    midnight = datetime.combine(day.day, datetime.min.time(), local_time)
    return any(
        midnight + timedelta(minutes=opens) <= start
        and end <= midnight + timedelta(minutes=closes)
        for opens, closes in day.intervals
    )


def fits(
    db: Session,
    days: dict[tuple[int, date], WorkshopDay],
    offers: list[ServiceOffer] | list[Booking],
    now: datetime,
    *,
    exclude: set[UUID] | None = None,
) -> bool:
    requests: dict[tuple[int, date], list[tuple[datetime, datetime]]] = defaultdict(
        list
    )
    for offer in offers:
        key = day_key(offer.store_id, offer.starts_at)
        day = days.get(key)
        start, end = offer.starts_at, offer.ends_at
        if (
            day is None
            or start <= now
            or not on_grid(start)
            or not on_grid(end)
            or not within_day(day, start, end)
        ):
            return False
        requests[key].append((start, end))
    if not requests:
        return True
    for booked in db.scalars(
        select(Booking).where(
            tuple_(Booking.store_id, Booking.day).in_(requests),
            Booking.state.in_(capacity_states),
            Booking.id.not_in(exclude or set()),
        )
    ):
        requests[booked.store_id, booked.day].append((booked.starts_at, booked.ends_at))
    for windows in requests.values():
        windows.sort()
        if sum(minutes(start, end) for start, end in windows) > 240:
            return False
        if any(end > start for (_, end), (start, _) in pairwise(windows)):
            return False
    return True


def reserve(
    db: Session, order_id: UUID, offers: list[ServiceOffer], state: str
) -> list[Booking]:
    bookings = [
        Booking(
            id=uuid4(),
            order_id=order_id,
            cart_service_id=offer.id,
            service_code=offer.service,
            service_revision=offer.service_revision,
            name=offer.name,
            store_id=offer.store_id,
            day=day_key(offer.store_id, offer.starts_at)[1],
            starts_at=offer.starts_at,
            ends_at=offer.ends_at,
            state=state,
            gross_minor=offer.gross_minor,
            discount_minor=offer.discount_minor,
            net_minor=offer.net_minor,
            fit_pin=offer.fit_pin,
            policy={
                "no_show_grace_minutes": 15,
                "no_show_percent": 30,
                "customer_move_hours": 24,
                **(
                    {"fit_pair": offer._fit_pair.model_dump(mode="json")}
                    if offer._fit_pair is not None
                    else {}
                ),
                **(
                    {"fitted_return_terms": offer.fitted_return_terms.model_dump()}
                    if offer.fitted_return_terms is not None
                    else {}
                ),
            },
        )
        for offer in offers
    ]
    db.add_all(bookings)
    return bookings


def service_names(
    db: Session, booking: Booking, services: dict[str, Service] | None = None
) -> dict[str, str]:
    """Both names of a booked service: the booking keeps only the one it was made with."""
    # The visit after an accepted repair quote carries the code of its assessment.
    if booking.name == "Repair":
        return {"name_en": "Repair", "name_vi": "Sửa xe"}
    service = (
        services[booking.service_code]
        if services is not None
        else db.get_one(Service, booking.service_code)
    )
    return {"name_en": service.name_en, "name_vi": service.name_vi}


def booking_names(db: Session, booking: Booking) -> dict[str, str]:
    names = service_names(db, booking)
    return {"vi": names["name_vi"], "en": names["name_en"]}


def services_by_code(
    db: Session, codes: set[str], *, lock: bool = False
) -> dict[str, Service]:
    query = select(Service).where(Service.code.in_(codes)).order_by(Service.code)
    if lock:
        query = query.with_for_update(read=True)
    return {service.code: service for service in db.scalars(query)}


def has_dependent_work(db: Session, unit_ids: set[UUID]) -> bool:
    return (
        db.scalar(
            select(Booking.id)
            .join(BookingUnit)
            .where(
                BookingUnit.unit_id.in_(unit_ids),
                Booking.state.in_(("held", "booked", "checked_in")),
            )
            .limit(1)
        )
        is not None
    )
