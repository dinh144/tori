import os
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from tori.account_mail import (
    cancel_test_ride_reminders,
    queue_test_ride_reminder,
    test_ride_reminder_key,
)
from tori.admin_audit import AuditField, audit_change, changed, fields, named
from tori.aftercare import capture_for_refund, reserve_refund
from tori.auth import client_address, count_attempt, rate_limit, session_cookie
from tori.catalogue import RateView
from tori.checkout import (
    CartRevision,
    conflict,
    guest_cookie,
    issue_guest,
    lock_guest,
    lock_login_user,
    set_guest_cookie,
)
from tori.db import Database
from tori.fulfilment import (
    account_order,
    mutation,
    owner_order,
    record,
    require_accepted,
    require_store,
    staff_order,
    staff_user,
    trade_in_refusal,
)
from tori.hardware_fit import fit_pairs
from tori.models import (
    Appointment,
    Assessment,
    Booking,
    BookingUnit,
    FitNotice,
    HardwareFitEvidence,
    OrderLine,
    OrderUnit,
    OutboxJob,
    PickupSlot,
    Refund,
    Service,
    Shipment,
    Store,
    User,
    WorkshopDay,
    removed,
)
from tori.order_access import account_deleted
from tori.orders import IdempotencyKey, lock_variants
from tori.rates import Day, Moment, database_time, latest_rate, local_time
from tori.workshop import (
    FittedReturnTerms,
    booking_names,
    capacity_states,
    day_key,
    fits,
    goods_ready,
    lock_days,
    minutes,
    no_show_fee,
    pinned_fit_valid,
    service_names,
    within_day,
)

router = APIRouter()
CustomerAction = Literal["cancel", "reschedule", "accept-loose"]
StaffAction = Literal[
    "cancel",
    "reschedule",
    "check-in",
    "complete",
    "no-show",
    "correct",
    "record-fit-remedy",
]


class ServiceView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name_en: str
    name_vi: str
    minutes: int
    price_vnd: int
    assessment: bool
    active: bool
    revision: int


class WorkshopStore(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name_en: str
    name_vi: str


class ServiceCatalogue(BaseModel):
    services: list[ServiceView]
    # What an English checkout charges a paid service by.
    usd_rate: RateView | None
    stores: list[WorkshopStore]
    fitted_return_terms: FittedReturnTerms = Field(default_factory=FittedReturnTerms)


Interval = tuple[int, int]


class WorkshopDayEdit(BaseModel):
    revision: int = Field(ge=0)
    intervals: list[Interval] = Field(max_length=48)


class WorkshopAvailability(BaseModel):
    store_id: int
    day: date
    revision: int
    service: str
    service_revision: int
    server_time: datetime
    starts_at: list[datetime]


# Booked from a bike or an order, never from the service list.
visit_only = ("test-ride", "first-year-service")


@router.get("/services")
def list_services(db: Database) -> ServiceCatalogue:
    rate = latest_rate(db, database_time(db).astimezone(local_time).date())
    return ServiceCatalogue(
        usd_rate=RateView.model_validate(rate) if rate else None,
        services=[
            ServiceView.model_validate(service)
            for service in db.scalars(
                select(Service)
                .where(Service.active.is_(True), Service.code.not_in(visit_only))
                .order_by(Service.code)
            )
        ],
        stores=[
            WorkshopStore.model_validate(store)
            for store in db.scalars(select(Store).order_by(Store.id))
        ],
    )


def day_bookings(db: Database, store_id: int, day: date) -> list[Booking]:
    return list(
        db.scalars(
            select(Booking).where(
                Booking.store_id == store_id,
                Booking.day == day,
                Booking.state.in_(capacity_states),
            )
        )
    )


def free_room(
    db: Database, store_id: int, day: date, needed: int, moving: UUID | None = None
) -> bool:
    """Free assessments share half of the 240 minutes; paid work can use them all."""
    taken = db.scalars(
        select(Booking)
        .join(Assessment)
        .where(
            Booking.store_id == store_id,
            Booking.day == day,
            Booking.state.in_(capacity_states),
            Booking.id.is_distinct_from(moving),
        )
    )
    used = sum(minutes(booking.starts_at, booking.ends_at) for booking in taken)
    return used + needed <= 120


@router.get("/workshop/availability")
def workshop_availability(
    store_id: Annotated[int, Query(gt=0, le=2_147_483_647)],
    day: Day,
    service: Annotated[str, Query(min_length=1, max_length=80)],
    request: Request,
    response: Response,
    db: Database,
    booking_id: UUID | None = None,
) -> WorkshopAvailability:
    response.headers["Cache-Control"] = "no-store"
    if db.get(Store, store_id) is None:
        raise HTTPException(404, detail={"code": "unknown_store"})
    option = db.get(Service, service)
    if option is None:
        raise HTTPException(404, detail={"code": "service_unavailable"})
    moving: Booking | None = None
    if booking_id is not None:
        try:
            candidate, _ = booking_access(
                db, booking_id, request, staff=False, allow_grant=True
            )
        except HTTPException:
            candidate = None
        if candidate is not None and candidate.service_code == service:
            moving = candidate
    if not option.active and moving is None:
        raise HTTPException(404, detail={"code": "service_unavailable"})
    calendar = db.get(WorkshopDay, (store_id, day))
    now = database_time(db)
    starts = []
    if calendar is not None:
        booked = [
            row
            for row in day_bookings(db, store_id, day)
            if moving is None or row.id != moving.id
        ]
        midnight = datetime.combine(day, time.min, local_time)
        duration = timedelta(minutes=option.minutes)
        used = sum(minutes(booking.starts_at, booking.ends_at) for booking in booked)
        if used + option.minutes <= 240 and (
            not option.assessment
            or free_room(
                db,
                store_id,
                day,
                option.minutes,
                moving.id if moving is not None else None,
            )
        ):
            for opens, closes in calendar.intervals:
                for offset in range(opens, closes - option.minutes + 1, 15):
                    start = midnight + timedelta(minutes=offset)
                    end = start + duration
                    if (
                        start > now
                        and (moving is None or start != moving.starts_at)
                        and all(
                            end <= booking.starts_at or start >= booking.ends_at
                            for booking in booked
                        )
                    ):
                        starts.append(start)
    return WorkshopAvailability(
        store_id=store_id,
        day=day,
        revision=calendar.revision if calendar else 0,
        service=service,
        service_revision=option.revision,
        server_time=now,
        starts_at=starts,
    )


def clock(intervals: Iterable[Sequence[int]]) -> list[str]:
    return [
        "–".join(f"{minute // 60:02}:{minute % 60:02}" for minute in interval)
        for interval in intervals
    ]


@router.put("/admin/workshop/days/{store_id}/{day}", dependencies=mutation)
def edit_workshop_day(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    day: date,
    data: WorkshopDayEdit,
    request: Request,
    response: Response,
    db: Database,
) -> WorkshopDayEdit:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        intervals = sorted(data.intervals)
        if any(
            not 0 <= opens < closes <= 1440 or opens % 15 or closes % 15
            for opens, closes in intervals
        ) or any(end > start for (_, end), (start, _) in pairwise(intervals)):
            raise HTTPException(422, detail={"code": "invalid_workshop_intervals"})
        if data.revision == 0:
            created = db.scalar(
                insert(WorkshopDay)
                .values(store_id=store_id, day=day, intervals=intervals)
                .on_conflict_do_nothing()
                .returning(WorkshopDay.revision)
            )
            if created is not None:
                audit_change(
                    db,
                    actor.id,
                    "workshop.day",
                    store_id=store_id,
                    changes={"day": [day.isoformat()], "intervals": [clock(intervals)]},
                )
                return WorkshopDayEdit(revision=created, intervals=intervals)
        calendar = db.get(WorkshopDay, (store_id, day), with_for_update=True)
        revision = calendar.revision if calendar else 0
        if calendar is None or revision != data.revision:
            raise conflict("workshop_day_changed", revision=revision)
        before = clock(calendar.intervals)
        calendar.intervals = [list(interval) for interval in intervals]
        if any(
            not within_day(calendar, booking.starts_at, booking.ends_at)
            for booking in day_bookings(db, store_id, day)
        ):
            raise conflict("workshop_day_has_bookings", revision=revision)
        calendar.revision += 1
        audit_change(
            db,
            actor.id,
            "workshop.day",
            store_id=store_id,
            changes={
                "day": [day.isoformat()],
                **changed({"intervals": before}, {"intervals": clock(intervals)}),
            },
        )
        return WorkshopDayEdit(revision=calendar.revision, intervals=intervals)


ServiceCode = Annotated[str, Path(max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]


class ServiceUpdate(BaseModel):
    name_en: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    name_vi: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    minutes: int = Field(ge=15, le=240, multiple_of=15)
    price_vnd: int = Field(ge=0, le=1_000_000_000)
    active: bool = True
    assessment: bool = False
    revision: int = Field(ge=0)

    @model_validator(mode="after")
    def valid_assessment(self) -> "ServiceUpdate":
        if self.assessment and (self.price_vnd != 0 or self.minutes > 120):
            raise ValueError("Assessment services must be free and at most 120 minutes")
        return self


def service_facts(row: Service | ServiceUpdate) -> dict[AuditField, Any]:
    return fields(
        row, "name_vi", "name_en", "minutes", "price_vnd", "assessment", "active"
    )


@router.get("/admin/services")
def list_admin_services(
    request: Request, response: Response, db: Database
) -> list[ServiceView]:
    response.headers["Cache-Control"] = "no-store"
    staff_user(request, db, admin_only=True)
    return [
        ServiceView.model_validate(service)
        for service in db.scalars(select(Service).order_by(Service.code))
    ]


@router.put("/admin/services/{code}", dependencies=mutation)
def update_service(
    code: ServiceCode,
    data: ServiceUpdate,
    request: Request,
    response: Response,
    db: Database,
) -> ServiceView:
    response.headers["Cache-Control"] = "no-store"
    if code in ("repair-assessment", *visit_only) and not data.assessment:
        raise HTTPException(
            422,
            detail=[
                {
                    "type": "value_error",
                    "loc": ["body", "assessment"],
                    "msg": f"{code} must remain an assessment service",
                }
            ],
        )
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if data.revision == 0:
            created = db.scalar(
                insert(Service)
                .values(
                    code=code,
                    name_en=data.name_en,
                    name_vi=data.name_vi,
                    minutes=data.minutes,
                    price_vnd=data.price_vnd,
                    assessment=data.assessment,
                    active=data.active,
                )
                .on_conflict_do_nothing()
                .returning(Service.revision)
            )
            if created is not None:
                audit_change(
                    db,
                    actor.id,
                    "service.edit",
                    subject_id=code,
                    target=named(data),
                    changes=changed(None, service_facts(data)),
                )
                return ServiceView(
                    code=code,
                    name_en=data.name_en,
                    name_vi=data.name_vi,
                    minutes=data.minutes,
                    price_vnd=data.price_vnd,
                    assessment=data.assessment,
                    active=data.active,
                    revision=created,
                )
        row = db.get(Service, code, with_for_update=True)
        revision = row.revision if row is not None else 0
        if row is None or revision != data.revision:
            raise conflict("service_changed", revision=revision)
        target, before = named(row), service_facts(row)
        row.name_en = data.name_en
        row.name_vi = data.name_vi
        row.minutes = data.minutes
        row.price_vnd = data.price_vnd
        row.assessment = data.assessment
        row.active = data.active
        row.revision += 1
        audit_change(
            db,
            actor.id,
            "service.edit",
            subject_id=code,
            target=target,
            changes=changed(before, service_facts(row)),
        )
        return ServiceView.model_validate(row)


class BookingAction(CartRevision):
    starts_at: Moment | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=1000)
    fitted_unit_ids: list[UUID] = Field(default_factory=list, max_length=100)
    confirmed_not_fitted: bool = False
    confirmed_safe_clearance: bool = False


class FitNoticeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    evidence_id: int
    withdrawn_at: datetime
    reason: str
    resolution: dict[str, str] | None
    staff_attestation: dict[str, str] | None


class BookingDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    order_id: UUID | None
    service_code: str
    name: str
    # Optional: older rows of assessments.response_data have no such names.
    name_en: str = ""
    name_vi: str = ""
    store_id: int
    store_name_en: str = ""
    store_name_vi: str = ""
    starts_at: datetime
    ends_at: datetime
    state: str
    revision: int
    gross_minor: int
    discount_minor: int
    net_minor: int
    checked_in_at: datetime | None
    completed_at: datetime | None
    reason: str | None
    no_show_fee_minor: int = 0
    no_show_refund_minor: int = 0
    refund_minor: int = 0
    unit_ids: list[UUID] = Field(default_factory=list)
    fitted_unit_ids: list[UUID] = Field(default_factory=list)
    fit_notice: FitNoticeView | None = None
    # What a free visit is for: the bike to try, or the bike to service.
    visit: dict[str, str] | None = None
    reminder_at: datetime | None = None


def booking_detail(
    db: Database, booking: Booking, refund_minor: int = 0, *, staff: bool = False
) -> BookingDetail:
    detail = BookingDetail.model_validate(booking)
    names = service_names(db, booking)
    detail.name_en, detail.name_vi = names["name_en"], names["name_vi"]
    store = db.get(Store, booking.store_id)
    if store is not None:
        detail.store_name_en = store.name_en
        detail.store_name_vi = store.name_vi
    detail.no_show_fee_minor = no_show_fee(booking.net_minor)
    detail.no_show_refund_minor = booking.net_minor - detail.no_show_fee_minor
    detail.refund_minor = refund_minor
    detail.visit = booking.policy.get("visit")
    if booking.service_code == "test-ride" and booking.state == "booked":
        reminder = db.get(
            OutboxJob, test_ride_reminder_key(booking.id, booking.revision)
        )
        if reminder is not None and reminder.status in ("pending", "leased"):
            detail.reminder_at = reminder.next_run_at
    notice = db.get(FitNotice, booking.id)
    if notice is not None:
        detail.fit_notice = FitNoticeView.model_validate(notice)
        if not staff:
            for name in ("resolution", "staff_attestation"):
                kept = dict(getattr(detail.fit_notice, name) or {})
                if kept.pop("actor_id", None):
                    setattr(detail.fit_notice, name, kept)
    for link in db.scalars(
        select(BookingUnit)
        .where(BookingUnit.booking_id == booking.id)
        .order_by(BookingUnit.unit_id)
    ):
        detail.unit_ids.append(link.unit_id)
        if link.fitted:
            detail.fitted_unit_ids.append(link.unit_id)
    return detail


max_open_assessments = 2
max_test_ride_moves = 3


class AssessmentRequest(BaseModel):
    # How the store reaches this person: a phone number or an email address.
    contact: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True,
                max_length=254,
                pattern=r"^(\+?[0-9][0-9 .()-]{7,19}"
                r"|[^\s@]+@[^\s@]+[.\u3002\uff0e\uff61][^\s@]+)$",
            ),
        ]
        | None
    ) = None
    store_id: int = Field(gt=0, le=2_147_483_647)
    starts_at: Moment
    service_revision: int = Field(gt=0)


def assessment_principals(db: Database, request: Request) -> list[UUID]:
    user = lock_login_user(request, db)
    if user is not None and user.role != "customer":
        raise HTTPException(401, detail={"code": "customer_session_required"})
    guest = lock_guest(request, db)
    principals = ([user.id] if user else []) + ([guest.id] if guest else [])
    if not principals:
        raise HTTPException(401, detail={"code": "customer_session_required"})
    return principals


def keep_guest_access(
    db: Database,
    request: Request,
    response: Response,
    booking: Booking,
    principal: UUID,
) -> None:
    """The guest session is the only key to a guest's assessment, quote and approval."""
    # Signed in, the guest ends with the sign-in: see issue_session.
    guest = None if session_cookie in request.cookies else lock_guest(request, db)
    if (
        guest is None
        or guest.id != principal
        or booking.state not in ("booked", "checked_in", "completed")
    ):
        return
    now = database_time(db)
    until = max(now, booking.ends_at) + timedelta(days=30)
    guest.expires_at = max(guest.expires_at, until)
    set_guest_cookie(response, request.cookies[guest_cookie], guest.expires_at - now)


def count_assessment(db: Database, request: Request, now: datetime) -> None:
    """Counted in the booking's transaction, so only a booked assessment uses it up."""
    # Two stores offer eight a day: one address can never fill the calendar for good.
    limit = int(os.environ.get("TORI_ASSESSMENTS_PER_DAY", "6"))
    tomorrow = now.astimezone(local_time).date() + timedelta(days=1)
    # Named by its end: rate_limit deletes windows that started half an hour ago.
    window = datetime.combine(tomorrow, time.min, local_time)
    key = f"assessment-day:{client_address(request)}"
    if count_attempt(db, key, window) > limit:
        raise HTTPException(
            429,
            detail={"code": "assessment_day_limit"},
            headers={"Retry-After": str(int((window - now).total_seconds()) + 1)},
        )


@router.post("/bookings/assessments", dependencies=mutation, status_code=201)
def create_assessment(
    data: AssessmentRequest,
    key: IdempotencyKey,
    request: Request,
    response: Response,
    db: Database,
) -> BookingDetail:
    return create_visit(data, key, request, response, db, "repair-assessment")


# Checks what a visit is for under the visit's locks, and returns its facts.
VisitCheck = Callable[[Database, Request], dict[str, str]]


def create_visit(
    data: AssessmentRequest,
    key: str,
    request: Request,
    response: Response,
    db: Database,
    code: str,
    check: VisitCheck | None = None,
    order_id: UUID | None = None,
) -> BookingDetail:
    """A free visit outside checkout: a repair assessment, test ride or free service."""
    response.headers["Cache-Control"] = "no-store"
    rate_limit(db, request, assessment=True)
    with db.begin():
        if order_id is not None:
            account_order(db, order_id, request)
        principals = assessment_principals(db, request)
        if data.contact is None:
            user = db.get(User, principals[0])
            if user is not None:
                data.contact = user.email
            else:
                raise HTTPException(422, detail={"code": "contact_required"})
        payload = data.model_copy(
            update={"starts_at": data.starts_at.astimezone(UTC)}
        ).model_dump(mode="json")
        previous = db.scalar(
            select(Assessment).where(
                Assessment.principal.in_(principals), Assessment.request_key == key
            )
        )
        if previous is not None:
            if previous.request_data != payload:
                raise conflict("idempotency_conflict")
            booking = db.get_one(Booking, previous.booking_id)
            keep_guest_access(db, request, response, booking, previous.principal)
            return BookingDetail.model_validate(previous.response_data)
        service = db.get(Service, code, with_for_update={"read": True})
        if (
            service is None
            or not service.assessment
            or service.price_vnd != 0
            or not service.active
        ):
            raise conflict("service_unavailable")
        if service.revision != data.service_revision:
            raise conflict("service_changed", revision=service.revision)
        if db.get(Store, data.store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        visit = check(db, request) if check is not None else None
        now = database_time(db)
        # The rows of the guest and the user are locked, so two calls cannot both pass.
        held = db.scalar(
            select(func.count())
            .select_from(Booking)
            .join(Assessment)
            .where(
                Assessment.principal.in_(principals),
                Booking.service_code == code,
                or_(
                    Booking.state == "checked_in",
                    (Booking.state == "booked") & (Booking.ends_at > now),
                ),
            )
        )
        if (held or 0) >= max_open_assessments:
            raise conflict("assessment_open_limit")
        day = day_key(data.store_id, data.starts_at)
        days = lock_days(db, {day})
        booking = Booking(
            id=uuid4(),
            order_id=None,
            cart_service_id=None,
            service_code=service.code,
            service_revision=service.revision,
            name=service.name_en,
            store_id=data.store_id,
            day=day[1],
            starts_at=data.starts_at,
            ends_at=data.starts_at + timedelta(minutes=service.minutes),
            state="booked",
            revision=1,
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
            policy={
                "move_hours": 0 if code == "test-ride" else 24,
                "no_show_fee_minor": 0,
                **({"visit": visit} if visit else {}),
            },
        )
        after_deadline(booking)
        if not fits(db, days, [booking], now) or not free_room(
            db, *day, service.minutes
        ):
            raise conflict("workshop_unavailable")
        count_assessment(db, request, now)
        db.add(booking)
        db.flush()
        assessment = Assessment(
            booking_id=booking.id,
            principal=principals[0],
            request_key=key,
            request_data=payload,
            response_data={},
        )
        db.add(assessment)
        db.flush()
        if booking.service_code == "test-ride":
            queue_test_ride_reminder(db, booking, now)
        detail = booking_detail(db, booking)
        assessment.response_data = detail.model_dump(mode="json")
        keep_guest_access(db, request, response, booking, principals[0])
        return detail


def visit_erased(db: Database, booking_id: UUID) -> bool:
    """A deletion cleared this visit; a guest's visit goes with the proven address."""
    visit = db.get_one(Assessment, booking_id)
    return account_deleted(db, visit.principal) or (
        visit.request_data.get("contact") is None
        and db.get(User, visit.principal) is None
    )


def after_deadline(booking: Booking) -> None:
    until = booking.policy.get("visit", {}).get("until")
    if until is not None and booking.starts_at >= datetime.fromisoformat(until):
        raise conflict("visit_after_deadline")


@router.post("/bookings/assessment-session", dependencies=mutation, status_code=204)
def setup_assessment_session(
    request: Request, response: Response, db: Database
) -> None:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = lock_login_user(request, db)
        if user is not None and user.role != "customer":
            raise HTTPException(401, detail={"code": "customer_session_required"})
        if user is not None or lock_guest(request, db) is not None:
            return
    rate_limit(db, request, assessment=True)
    with db.begin():
        issue_guest(response, db)


def booking_access(
    db: Database,
    booking_id: UUID,
    request: Request,
    *,
    staff: bool,
    allow_grant: bool = False,
) -> tuple[Booking, UUID | None]:
    order_id = db.scalar(select(Booking.order_id).where(Booking.id == booking_id))
    if order_id is None:
        assessment = db.get(Assessment, booking_id)
        if assessment is None:
            raise HTTPException(404, detail={"code": "booking_not_found"})
        visit_order = db.scalar(
            select(Booking.policy["visit"]["order_id"].astext).where(
                Booking.id == booking_id
            )
        )
        if staff:
            pass
        elif visit_order is not None:
            # The free first-year service belongs to the order, whoever booked it.
            account_order(db, UUID(visit_order), request)
        elif assessment.principal not in assessment_principals(db, request):
            raise HTTPException(404, detail={"code": "booking_not_found"})
    elif not staff:
        owner_order(db, order_id, request, allow_grant=allow_grant)
    booking = db.get(Booking, booking_id, with_for_update=True)
    assert booking is not None
    return booking, order_id


@router.get("/bookings/{booking_id}")
def get_booking(
    booking_id: UUID, request: Request, response: Response, db: Database
) -> BookingDetail:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        booking, _ = booking_access(
            db, booking_id, request, staff=False, allow_grant=True
        )
        assessment = db.get(Assessment, booking_id)
        if assessment is not None:
            keep_guest_access(db, request, response, booking, assessment.principal)
        return booking_detail(db, booking)


def change_booking(
    booking_id: UUID,
    action: CustomerAction | StaffAction,
    data: BookingAction,
    request: Request,
    response: Response,
    db: Database,
    *,
    staff: bool,
) -> BookingDetail:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = (
            staff_user(request, db, admin_only=action == "correct") if staff else None
        )
        order_id = db.scalar(select(Booking.order_id).where(Booking.id == booking_id))
        order = None
        capture = None
        if order_id is not None:
            order = (
                staff_order(db, order_id)
                if staff
                else owner_order(
                    db, order_id, request, allow_grant=action != "accept-loose"
                )
            )
            require_accepted(order)
            capture = capture_for_refund(db, order)
            booking = db.get(Booking, booking_id, with_for_update=True)
            assert booking is not None
        else:
            booking, _ = booking_access(db, booking_id, request, staff=staff)
        if actor is not None:
            require_store(actor, booking.store_id)
        if booking.revision != data.revision:
            raise conflict("booking_changed", revision=booking.revision)
        notice = db.get(FitNotice, booking.id)
        unresolved = notice is not None and notice.resolution is None
        if notice is None and booking.fit_pin is not None:
            unresolved = (
                db.scalar(
                    select(HardwareFitEvidence.withdrawn_at).where(
                        cast(HardwareFitEvidence.id, String) == booking.fit_pin
                    )
                )
                is not None
            )
        if unresolved and action in ("reschedule", "check-in", "complete", "no-show"):
            raise conflict("fit_withdrawal_unresolved")

        before = fields(booking, "state", "starts_at")
        links = list(
            db.execute(
                select(BookingUnit, OrderUnit)
                .join(OrderUnit)
                .where(BookingUnit.booking_id == booking.id)
                .order_by(OrderUnit.id)
                .with_for_update(of=(BookingUnit, OrderUnit))
            ).tuples()
        )
        keys = {(booking.store_id, booking.day)}
        if data.starts_at is not None:
            keys.add(day_key(booking.store_id, data.starts_at))
        # Work begun before a refused handover is still closed; the goods are in stock.
        refused = (
            action == "complete"
            and order is not None
            and trade_in_refusal(db, order) is not None
        )
        fit_valid = False
        if booking.fit_pin is not None and action in (
            "reschedule",
            "check-in",
            "complete",
        ):
            variants = dict(
                db.execute(
                    select(OrderLine.id, OrderLine.variant_id).where(
                        OrderLine.id.in_(unit.line_id for _, unit in links)
                    )
                )
                .tuples()
                .all()
            )
            variant_ids = set(variants.values())
            lock_variants(db, variant_ids)
            pairs = fit_pairs(db, {booking.fit_pin}, variant_ids)
            fit_valid = refused or pinned_fit_valid(
                booking,
                pairs.get(booking.fit_pin),
                [(variants[unit.line_id], unit) for _, unit in links],
            )
            if not fit_valid:
                raise conflict("workshop_fit_unavailable")
        slot = None
        if order is not None and links and action == "reschedule":
            appointment = db.get(Appointment, order.id, with_for_update=True)
            if appointment and appointment.state == "booked":
                slot = db.get(PickupSlot, appointment.slot_id, with_for_update=True)
        if links and not refused and action in ("reschedule", "check-in", "complete"):
            if any(not goods_ready(unit, booking.store_id) for _, unit in links):
                raise conflict("workshop_goods_unavailable")
            shipment_ids = {
                unit.shipment_id for _, unit in links if unit.shipment_id is not None
            }
            if db.scalar(
                select(Shipment.id)
                .where(Shipment.id.in_(shipment_ids), Shipment.shipped_at.is_not(None))
                .limit(1)
            ):
                raise conflict("workshop_goods_unavailable")
        days = lock_days(db, keys)
        now = database_time(db)
        words = data.reason.strip() if data.reason else ""
        if (
            order.request_digest == removed
            if order is not None
            else visit_erased(db, booking.id)
        ):
            words = ""  # Nothing would remove them later.
        entitlement = 0
        paid_repair = (
            action == "correct"
            and order is not None
            and booking.name == "Repair"
            and booking.state == "completed"
        )
        if action in ("accept-loose", "record-fit-remedy"):
            if order is None or notice is None or not unresolved:
                raise conflict("fit_withdrawal_resolution_unavailable")
            fitted_goods = any(link.fitted for link, _ in links)
            if action == "accept-loose":
                if booking.state == "checked_in" or fitted_goods:
                    raise conflict("fit_inspection_required")
                if booking.state == "booked":
                    booking.state = "cancelled_by_customer"
                    entitlement = booking.net_minor
                resolution = "loose_consent"
            else:
                if not data.reason or not data.reason.strip():
                    raise HTTPException(422, detail={"code": "booking_reason_required"})
                fitted = set(data.fitted_unit_ids)
                if data.confirmed_not_fitted and (
                    fitted_goods or data.confirmed_safe_clearance or fitted
                ):
                    raise conflict("fit_remedy_contradictory")
                if fitted and (
                    booking.state != "checked_in" or data.confirmed_safe_clearance
                ):
                    raise conflict("fit_remedy_not_verified")
                if not fitted.issubset({unit.id for _, unit in links}):
                    raise conflict("fitted_units_not_in_booking")
                if data.confirmed_safe_clearance:
                    if (
                        booking.state not in ("completed", "cancelled_by_shop")
                        or not fitted_goods
                    ):
                        raise conflict("fit_remedy_not_verified")
                    resolution = "inspection_and_clearance"
                elif (
                    not fitted
                    and links
                    and all(unit.disposition != "active" for _, unit in links)
                ):
                    resolution = "goods_removed_from_order"
                elif booking.state in ("booked", "checked_in") and (
                    data.confirmed_not_fitted or fitted
                ):
                    assert actor is not None
                    for link, unit in links:
                        if unit.id in fitted:
                            link.fitted = True
                    booking.state = "cancelled_by_shop"
                    entitlement = booking.net_minor
                    notice.staff_attestation = {
                        "kind": "fitting_halted" if fitted else "confirmed_not_fitted",
                        "actor_id": str(actor.id),
                        "recorded_at": now.isoformat(),
                        "reason": words,
                    }
                    resolution = None
                else:
                    raise conflict("fit_remedy_not_verified")
            if resolution is not None:
                notice.resolution = {
                    "kind": resolution,
                    "actor_id": str(actor.id if actor else order.principal),
                    "recorded_at": now.isoformat(),
                    "reason": words,
                }
        elif action == "cancel":
            if booking.state != "booked" or now >= booking.starts_at:
                raise conflict("booking_not_cancellable")
            booking.state = "cancelled_by_shop" if staff else "cancelled_by_customer"
            entitlement = booking.net_minor
        elif action == "reschedule":
            if booking.state != "booked" or now >= booking.starts_at:
                raise conflict("booking_not_movable")
            move_hours = int(
                booking.policy.get(
                    "move_hours", booking.policy.get("customer_move_hours", 24)
                )
            )
            if (
                not staff
                and move_hours > 0
                and now > booking.starts_at - timedelta(hours=move_hours)
            ):
                raise conflict("staff_reschedule_required")
            if not staff and booking.service_code == "test-ride":
                events = db.get_one(Assessment, booking.id).events
                moves = sum(
                    event["action"] == "reschedule" and not event.get("staff")
                    for event in events
                )
                if moves >= max_test_ride_moves:
                    raise conflict("test_ride_move_limit")
            if data.starts_at is None:
                raise HTTPException(422, detail={"code": "booking_start_required"})
            duration = booking.ends_at - booking.starts_at
            booking.starts_at = data.starts_at
            booking.ends_at = data.starts_at + duration
            booking.day = day_key(booking.store_id, data.starts_at)[1]
            after_deadline(booking)
            with db.no_autoflush:
                if not fits(db, days, [booking], now, exclude={booking.id}) or (
                    order is None
                    and not staff
                    and not free_room(
                        db,
                        booking.store_id,
                        booking.day,
                        minutes(booking.starts_at, booking.ends_at),
                        booking.id,
                    )
                ):
                    raise conflict("workshop_unavailable")
            if slot is not None and slot.starts_at < booking.ends_at:
                raise conflict("workshop_finishes_after_pickup")
        elif action == "check-in":
            if booking.state != "booked":
                raise conflict("booking_not_confirmed")
            booking.state = "checked_in"
            booking.checked_in_at = now
        elif action == "complete":
            if booking.state != "checked_in":
                raise conflict("booking_not_checked_in")
            fitted = set(data.fitted_unit_ids)
            if not fitted.issubset({unit.id for _, unit in links}):
                raise conflict("fitted_units_not_in_booking")
            if fitted and not fit_valid:
                raise conflict("workshop_fit_unavailable")
            for link, unit in links:
                link.fitted = unit.id in fitted
            booking.state = "completed"
            booking.completed_at = now

        elif action == "no-show":
            if not data.reason or not data.reason.strip():
                raise HTTPException(422, detail={"code": "booking_reason_required"})
            if (
                booking.state != "booked"
                or booking.checked_in_at is not None
                or now < booking.starts_at + timedelta(minutes=15)
            ):
                raise conflict("booking_no_show_unavailable")
            booking.state = "no_show"
            entitlement = booking.net_minor - no_show_fee(booking.net_minor)
        elif action == "correct":
            if not data.reason or not data.reason.strip():
                raise HTTPException(422, detail={"code": "booking_reason_required"})
            if paid_repair:
                # The work was done and its parts are used: only the money goes back.
                if db.scalar(select(Refund.id).where(Refund.booking_id == booking.id)):
                    raise conflict("booking_correction_unavailable")
            elif booking.state != "no_show":
                raise conflict("booking_correction_unavailable")
            else:
                booking.state = "corrected"
            entitlement = booking.net_minor

        reserved = (
            db.scalar(
                select(func.sum(Refund.amount_minor)).where(
                    Refund.booking_id == booking.id
                )
            )
            or 0
        )
        refund_minor = max(0, entitlement - int(reserved))
        if refund_minor:
            assert order is not None
            reserve_refund(
                db,
                order,
                capture,
                f"booking:{booking.id}:{action}",
                [],
                service_amount=refund_minor,
                booking_id=booking.id,
            )
        if action != "accept-loose" and not paid_repair:
            booking.reason = words or None
        booking.revision += 1
        if booking.service_code == "test-ride":
            unsent = cancel_test_ride_reminders(db, booking.id)
            if action == "reschedule":
                queue_test_ride_reminder(db, booking, now, replaces_unsent=unsent > 0)
        if order is not None:
            record(
                db,
                order,
                # "cash:" lets account deletion remove the reason.
                f"cash:correct:{booking.id}"
                if paid_repair
                else f"booking:{booking.id}:{action}:{booking.revision}",
                actor.id if actor else order.principal,
                now,
                details={"reason": words} if paid_repair else None,
            )
        else:
            assessment = db.get(Assessment, booking.id)
            assert assessment is not None
            assessment.events = [
                *assessment.events,
                {
                    "action": action,
                    "staff": staff,
                    "revision": booking.revision,
                    "actor_id": str(
                        actor.id if actor else assessment_principals(db, request)[0]
                    ),
                    "recorded_at": now.isoformat(),
                },
            ]
            if not staff:
                keep_guest_access(db, request, response, booking, assessment.principal)
        if actor is not None:
            audit_change(
                db,
                actor.id,
                "booking.action",
                subject_id=booking.id,
                store_id=booking.store_id,
                order_id=booking.order_id,
                target=booking_names(db, booking),
                changes=changed(before, fields(booking, "state", "starts_at")),
                # A paid repair keeps "finished" as its reason; the words are with the order.
                reason_ref=f"order:cash:correct:{booking.id}"
                if paid_repair
                else f"booking:{booking.revision}",
            )
        return booking_detail(db, booking, refund_minor, staff=staff)


@router.post("/bookings/{booking_id}/{action}", dependencies=mutation)
def customer_booking_action(
    booking_id: UUID,
    action: CustomerAction,
    data: BookingAction,
    request: Request,
    response: Response,
    db: Database,
) -> BookingDetail:
    return change_booking(booking_id, action, data, request, response, db, staff=False)


@router.post("/admin/bookings/{booking_id}/{action}", dependencies=mutation)
def staff_booking_action(
    booking_id: UUID,
    action: StaffAction,
    data: BookingAction,
    request: Request,
    response: Response,
    db: Database,
) -> BookingDetail:
    return change_booking(booking_id, action, data, request, response, db, staff=True)
