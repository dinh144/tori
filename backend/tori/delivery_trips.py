"""The simulated ride of a parcel. No carrier is connected and nothing is delivered.

Dispatch, delivery, cash and stock keep their own rules in fulfilment and cash: a trip
starts by the rules of the ordinary dispatch, and arriving at the door confirms nothing.
The ride of a cash order ends with what the cash routes record at the door.
"""

import json
from datetime import date, datetime, timedelta
from functools import cache
from itertools import pairwise
from math import cos, hypot, radians
from pathlib import Path
from typing import Annotated, Literal, NotRequired, TypedDict
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from tori.admin_audit import AuditAction, Changes, audit_change, changed, fields
from tori.cash import CashAbsence, cash_delivery, parcel_attempt
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import (
    locked_shipment,
    mutation,
    owner_order,
    require_accepted,
    send_parcel,
    staff_order,
    staff_user,
)
from tori.models import DeliveryTrip, Order, Payment, Shipment, Store
from tori.rates import database_time

router = APIRouter()
routes_path = Path(__file__).resolve().parents[1] / "data" / "delivery-routes.json"

Pace = Literal["demo", "real"]
Step = Literal["left", "on_way", "near", "arrived"]
Moment = Literal["on_way", "near", "arrived"]
Point = tuple[float, float]

demo_seconds = 120
# Share of the ride at which each step begins; "left" is the start itself.
shares: dict[Moment, float] = {"on_way": 0.08, "near": 0.85, "arrived": 1.0}


class City(TypedDict):
    province: str
    store: Point
    bounds: tuple[float, float, float, float]
    # Ward name to an encoded line, five decimals, from the store to its centre.
    places: dict[str, str]
    about: NotRequired[str]


@cache
def routes() -> dict[str, City]:
    stored: dict[str, City] = json.loads(routes_path.read_text(encoding="utf-8"))
    return stored


def decode(line: str) -> list[Point]:
    """The common encoded polyline: differences in five-bit groups, latitude first."""
    numbers: list[int] = []
    value = shift = 0
    for letter in line:
        bits = ord(letter) - 63
        value |= (bits & 31) << shift
        shift += 5
        if bits < 32:
            numbers.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    lat = lng = 0
    points = []
    for north, east in zip(numbers[::2], numbers[1::2], strict=True):
        lat += north
        lng += east
        points.append((lng / 1e5, lat / 1e5))
    return points


@cache
def destination(store: str, place: str | None) -> list[Point] | None:
    city = routes().get(store)
    line = city["places"].get(place) if city and place else None
    return decode(line) if line else None


def distance(one: Point, two: Point) -> float:
    """Metres, on a flat map: a ride inside one city."""
    east = (two[0] - one[0]) * cos(radians(one[1]))
    return hypot(east, two[1] - one[1]) * 111_195


def length(line: list[Point]) -> float:
    return sum(distance(one, two) for one, two in pairwise(line))


def point(line: list[Point], fraction: float) -> Point:
    left = length(line) * fraction
    for one, two in pairwise(line):
        leg = distance(one, two)
        if left < leg:
            share = left / leg
            return (
                one[0] + (two[0] - one[0]) * share,
                one[1] + (two[1] - one[1]) * share,
            )
        left -= leg
    return line[-1]


def trip_seconds(pace: Pace, metres: float | None) -> int:
    if pace == "demo":
        return demo_seconds
    # A loaded bicycle in city traffic: 4 metres a second, between 30 and 60 minutes.
    return 2700 if metres is None else min(3600, max(1800, round(metres / 4)))


def elapsed(trip: DeliveryTrip, now: datetime) -> float:
    """Seconds of the ride covered so far."""
    if trip.paused:
        return trip.base_seconds
    gone = max(0.0, (now - trip.moved_at).total_seconds()) * trip.speed
    return min(float(trip.duration_seconds), trip.base_seconds + gone)


def moments(trip: DeliveryTrip, now: datetime) -> dict[Moment, datetime | None]:
    """When each step began. Nobody writes them down until the speed changes."""
    covered = elapsed(trip, now)
    times: dict[Moment, datetime | None] = {}
    for step, share in shares.items():
        mark = trip.duration_seconds * share
        times[step] = getattr(trip, f"{step}_at") or (
            trip.moved_at + timedelta(seconds=(mark - trip.base_seconds) / trip.speed)
            if covered >= mark
            else None
        )
    return times


def settle(trip: DeliveryTrip, now: datetime) -> None:
    """Write down the ride so far, so that its speed can change from here."""
    covered = elapsed(trip, now)
    for step, at in moments(trip, now).items():
        setattr(trip, f"{step}_at", at)
    trip.base_seconds = covered
    trip.moved_at = now


def miss(trip: DeliveryTrip, now: datetime, reason: str) -> None:
    """Nobody took the parcel: this ride is over."""
    settle(trip, now)
    trip.paused = True
    trip.failed_at = now
    trip.failed_reason = reason
    trip.revision += 1


def skip(trip: DeliveryTrip, now: datetime) -> Moment | None:
    """Jump to the start of the next step; none is left at the door."""
    settle(trip, now)
    for step, share in shares.items():
        if getattr(trip, f"{step}_at") is None:
            trip.base_seconds = trip.duration_seconds * share
            setattr(trip, f"{step}_at", now)
            return step
    return None


def step_of(trip: DeliveryTrip) -> Moment | None:
    reached = [step for step in shares if getattr(trip, f"{step}_at") is not None]
    return reached[-1] if reached else None


class StepView(BaseModel):
    step: Step
    at: datetime | None


class TripView(BaseModel):
    id: UUID
    attempt: int
    pace: Pace
    state: Literal["moving", "paused", "arrived", "failed", "delivered", "returning"]
    step: Step
    steps: list[StepView]
    fraction: float
    # Share of the ride covered each second, for the page to move on between answers.
    rate: float
    remaining_seconds: int
    # On the stored road, or none when there is none for this destination.
    position: Point | None
    speed: int
    failed_at: datetime | None
    failed_reason: str | None
    revision: int


class DeliveryView(BaseModel):
    shipment_id: UUID
    store_id: int
    status: str
    promised_on: date
    delivered_at: datetime | None
    # The ward whose centre stands for the address. The address itself stays here.
    place: str | None
    trip: TripView


class DeliveriesView(BaseModel):
    server_time: datetime
    deliveries: list[DeliveryView]


class RoadView(BaseModel):
    store: str
    bounds: tuple[float, float, float, float]
    line: list[Point]


def ward(order: Order, store: str) -> str | None:
    """The ward in the address, if the store has a road to it on file."""
    request = order.snapshot.get("request") or {}
    city = routes().get(store)
    if city is None or request.get("delivery_locality") != city["province"]:
        return None
    parts = [part.strip() for part in (request["delivery_address"] or "").split(",")]
    return next((part for part in reversed(parts) if part in city["places"]), None)


def trip_view(
    trip: DeliveryTrip, shipment: Shipment, store: str, now: datetime
) -> TripView:
    if shipment.delivered_at is not None:
        now = min(now, shipment.delivered_at)
    times = moments(trip, now)
    covered = elapsed(trip, now)
    delivered = shipment.status == "delivered"
    state: Literal["moving", "paused", "arrived", "failed", "delivered", "returning"]
    if delivered:
        state = "delivered"
    elif shipment.status != "shipped":
        state = "returning"
    elif trip.failed_at is not None:
        state = "failed"
    elif times["arrived"] is not None:
        state = "arrived"
    else:
        state = "paused" if trip.paused else "moving"
    fraction = 1.0 if delivered else covered / trip.duration_seconds
    line = destination(store, trip.place)
    steps = [
        StepView(step="left", at=trip.started_at),
        *(StepView(step=step, at=at) for step, at in times.items()),
    ]
    return TripView(
        id=trip.id,
        attempt=trip.attempt,
        pace="demo" if trip.pace == "demo" else "real",
        state=state,
        step=next(row.step for row in reversed(steps) if row.at is not None),
        steps=steps,
        fraction=fraction,
        rate=trip.speed / trip.duration_seconds if state == "moving" else 0,
        remaining_seconds=round((trip.duration_seconds - covered) / trip.speed),
        position=point(line, fraction) if line else None,
        speed=trip.speed,
        failed_at=trip.failed_at,
        failed_reason=trip.failed_reason,
        revision=trip.revision,
    )


def last_trip(db: Database, shipment_id: UUID) -> DeliveryTrip | None:
    return db.scalar(
        select(DeliveryTrip)
        .where(DeliveryTrip.shipment_id == shipment_id)
        .order_by(DeliveryTrip.attempt.desc())
        .limit(1)
    )


def delivery_view(
    db: Database, shipment: Shipment, trip: DeliveryTrip, now: datetime
) -> DeliveryView:
    store = db.get_one(Store, shipment.store_id).code
    return DeliveryView(
        shipment_id=shipment.id,
        store_id=shipment.store_id,
        status=shipment.status,
        promised_on=shipment.promised_on,
        delivered_at=shipment.delivered_at,
        place=trip.place,
        trip=trip_view(trip, shipment, store, now),
    )


def deliveries(db: Database, order: Order, store_id: int | None) -> DeliveriesView:
    """The parcels with a simulated ride, also those that came back unsold."""
    now = database_time(db)
    shipments = select(Shipment).where(Shipment.order_id == order.id)
    if store_id is not None:
        shipments = shipments.where(Shipment.store_id == store_id)
    return DeliveriesView(
        server_time=now,
        deliveries=[
            delivery_view(db, shipment, trip, now)
            for shipment in db.scalars(shipments.order_by(Shipment.id))
            if (trip := last_trip(db, shipment.id)) is not None
        ],
    )


def road(db: Database, order: Order, trip_id: UUID, store_id: int | None) -> RoadView:
    trip = db.get(DeliveryTrip, trip_id)
    shipment = db.get(Shipment, trip.shipment_id) if trip else None
    if (
        trip is None
        or shipment is None
        or shipment.order_id != order.id
        or store_id is not None
        and shipment.store_id != store_id
    ):
        raise HTTPException(404, detail={"code": "trip_not_found"})
    store = db.get_one(Store, shipment.store_id).code
    line = destination(store, trip.place)
    if line is None:
        raise HTTPException(404, detail={"code": "road_not_found"})
    return RoadView(store=store, bounds=routes()[store]["bounds"], line=line)


@router.get("/orders/{order_id}/trips")
def customer_trips(
    order_id: UUID, request: Request, response: Response, db: Database
) -> DeliveriesView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True, lock=False)
        return deliveries(db, order, None)


@router.get("/orders/{order_id}/trips/{trip_id}/road")
def customer_road(
    order_id: UUID, trip_id: UUID, request: Request, response: Response, db: Database
) -> RoadView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True, lock=False)
        return road(db, order, trip_id, None)


@router.get("/admin/orders/{order_id}/trips")
def staff_trips(
    order_id: UUID, request: Request, response: Response, db: Database
) -> DeliveriesView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, lock=False)
        return deliveries(db, staff_order(db, order_id, lock=False), actor.store_id)


@router.get("/admin/orders/{order_id}/trips/{trip_id}/road")
def staff_road(
    order_id: UUID, trip_id: UUID, request: Request, response: Response, db: Database
) -> RoadView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, lock=False)
        return road(db, staff_order(db, order_id, lock=False), trip_id, actor.store_id)


class TripStart(BaseModel):
    action: Literal["start"]
    pace: Pace


class TripChange(BaseModel):
    # The trip the staff screen showed: two people pressing at once change it once, and
    # a page left open on one ride never changes the next.
    trip_id: UUID
    revision: int = Field(ge=1, strict=True)


class TripMove(TripChange):
    action: Literal["pause", "resume", "next"]


class TripSpeed(TripChange):
    action: Literal["speed"]
    speed: Literal[1, 2, 5, 10, 30]


class TripFailure(TripChange):
    action: Literal["fail"]
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


TripAction = Annotated[
    TripStart | TripMove | TripSpeed | TripFailure, Field(discriminator="action")
]


steered: dict[str, AuditAction] = {
    "pause": "trip.pause",
    "resume": "trip.resume",
    "next": "trip.next",
    "speed": "trip.speed",
}


def audit_trip(
    db: Database,
    actor_id: UUID,
    shipment: Shipment,
    action: AuditAction,
    speed: int | None = None,
    changes: Changes | None = None,
) -> None:
    # Whole numbers only: the change log, also that of the release before, reads no text.
    audit_change(
        db,
        actor_id,
        action,
        subject_id=shipment.id,
        store_id=shipment.store_id,
        details={"speed": speed} if speed else None,
        order_id=shipment.order_id,
        changes=changes,
    )


def running(db: Database, shipment: Shipment, data: TripChange) -> DeliveryTrip:
    """The trip on the road, if it still is the one the staff screen showed."""
    trip = last_trip(db, shipment.id)
    if shipment.status != "shipped" or trip is None or trip.failed_at is not None:
        raise conflict("trip_not_running")
    if (trip.id, trip.revision) != (data.trip_id, data.revision):
        raise conflict("trip_changed", revision=trip.revision)
    return trip


@router.post(
    "/admin/orders/{order_id}/shipments/{shipment_id}/trip", dependencies=mutation
)
def steer(
    order_id: UUID,
    shipment_id: UUID,
    data: TripAction,
    request: Request,
    response: Response,
    db: Database,
) -> DeliveryView:
    response.headers["Cache-Control"] = "no-store"
    if isinstance(data, TripStart):
        return start(order_id, shipment_id, data.pace, request, db)
    if isinstance(data, TripFailure):
        return fail(order_id, shipment_id, data, request, response, db)
    with db.begin():
        actor = staff_user(request, db)
        staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        trip = running(db, shipment, data)
        now = database_time(db)
        settle(trip, now)
        before = {**fields(trip, "speed", "paused"), "step": step_of(trip)}
        if trip.arrived_at is not None:
            raise conflict("trip_arrived", revision=trip.revision)
        if isinstance(data, TripSpeed):
            trip.speed = data.speed
        elif data.action == "next":
            skip(trip, now)
        else:
            trip.paused = data.action == "pause"
        trip.revision += 1
        speed = data.speed if isinstance(data, TripSpeed) else None
        after = {**fields(trip, "speed", "paused"), "step": step_of(trip)}
        changes = changed(before, after)
        audit_trip(db, actor.id, shipment, steered[data.action], speed, changes)
        return delivery_view(db, shipment, trip, now)


def fail(
    order_id: UUID,
    shipment_id: UUID,
    data: TripFailure,
    request: Request,
    response: Response,
    db: Database,
) -> DeliveryView:
    """Nobody took the parcel. Once more it may go out; then it comes back."""
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        trip = running(db, shipment, data)
        cash = db.get_one(Payment, order.id).method == "cash_delivery"
        key = f"trip:{trip.id}"
        missed = shipment.cash_delivery_attempts
    # The rule for missed visits counts this one and ends the ride as well.
    absence = CashAbsence(action="absent", failed_attempts=missed, reason=data.reason)
    if cash:
        cash_delivery(order_id, shipment_id, absence, request, response, db, key)
    else:
        parcel_attempt(order_id, shipment_id, absence, request, response, db, key)
    with db.begin():
        shipment = db.get_one(Shipment, shipment_id, populate_existing=True)
        trip = db.get_one(DeliveryTrip, trip.id, populate_existing=True)
        return delivery_view(db, shipment, trip, database_time(db))


def start(
    order_id: UUID,
    shipment_id: UUID,
    pace: Pace,
    request: Request,
    db: Database,
) -> DeliveryView:
    with db.begin():
        actor = staff_user(request, db)
        order = staff_order(db, order_id)
        shipment = locked_shipment(db, order_id, shipment_id, actor)
        require_accepted(order)
        trip = last_trip(db, shipment.id)
        if trip is None:
            # A number means that somebody really carries it.
            if shipment.tracking is not None:
                raise conflict("parcel_has_tracking", revision=order.revision)
            # Sent by the ordinary rules, together with its ride or not at all.
            send_parcel(db, actor, order, shipment, None)
        elif shipment.status != "shipped":
            raise conflict("shipment_not_dispatchable", revision=order.revision)
        now = database_time(db)
        if trip is not None and trip.failed_at is None:
            if trip.pace != pace:
                raise conflict("trip_running", revision=trip.revision)
            return delivery_view(db, shipment, trip, now)
        store = db.get_one(Store, shipment.store_id).code
        place = ward(order, store)
        line = destination(store, place)
        trip = DeliveryTrip(
            shipment_id=shipment.id,
            attempt=trip.attempt + 1 if trip else 1,
            place=place,
            pace=pace,
            duration_seconds=trip_seconds(pace, length(line) if line else None),
            started_at=now,
            base_seconds=0,
            moved_at=now,
        )
        db.add(trip)
        db.flush()
        audit_trip(db, actor.id, shipment, "trip.start")
        return delivery_view(db, shipment, trip, now)
