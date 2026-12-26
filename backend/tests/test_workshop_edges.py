"""The exact edge of the workshop and pickup rules: hours, room, and who may still come."""

from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, code, open_days, visitor
from test_checkout import (
    headers,
    origin,
    pay_mixed_workshop,
    pay_request,
    pickup_slot,
    staff_login,
)

from tori.booking_api import ServiceUpdate, after_deadline, free_room
from tori.db import database_engine
from tori.main import app
from tori.models import Booking, PickupSlot, WorkshopDay
from tori.orders import decide_capture
from tori.rates import database_time, local_time
from tori.workshop import (
    day_key,
    earliest_pickup,
    fits,
    load_days,
    on_grid,
    slot_available,
)

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]
second = timedelta(seconds=1)


def visit(store: int, day: date, opens: int, closes: int) -> Booking:
    """A paid visit between two minutes of this day, not saved yet."""
    midnight = datetime.combine(day, time(), local_time)
    return Booking(
        id=uuid4(),
        service_code="quick-check",
        service_revision=1,
        name="Quick check",
        store_id=store,
        day=day,
        starts_at=midnight + timedelta(minutes=opens),
        ends_at=midnight + timedelta(minutes=closes),
        state="booked",
        gross_minor=0,
        discount_minor=0,
        net_minor=0,
        policy={},
    )


def test_a_bike_needs_a_day_and_other_goods_only_their_workshop_visit() -> None:
    now = datetime(2026, 12, 1, 9, tzinfo=local_time)
    day = timedelta(hours=24)
    assert earliest_pickup(now, now, False, []) == now
    assert earliest_pickup(now, now, True, []) == now + day
    # The day counts from the order, also when the visit is planned later on.
    assert earliest_pickup(now, now - day, True, []) == now
    assert earliest_pickup(now, now, False, [now + second]) == now + second
    assert earliest_pickup(now, now, True, [now + second]) == now + day


def test_visits_start_on_a_whole_quarter_of_an_hour() -> None:
    start = datetime(2026, 12, 1, 9, 45, tzinfo=local_time)
    assert on_grid(start)
    for late in (
        timedelta(minutes=1),
        second,
        timedelta(microseconds=1),
    ):
        assert not on_grid(start + late)


def test_a_pickup_time_is_free_until_it_is_full_closed_or_too_early(
    checkout_data: Data,
) -> None:
    client, sku, (store, other) = checkout_data
    slot_id = pickup_slot(store)
    with Session(database_engine()) as db:
        slot = db.get_one(PickupSlot, slot_id)
        now, start = database_time(db), slot.starts_at

        def free(
            *, at: datetime = now, ready: datetime = start, shop: int = store
        ) -> bool:
            return slot_available(db, slot, at, ready, shop)

        assert free()
        assert not free(ready=start + second)
        assert free(at=start - second) and not free(at=start)
        assert not free(shop=other)
        slot.closed = True
        assert not free()
        db.rollback()
    body = pay_request(client, sku, 1, pickup_store_id=store, pickup_slot_id=slot_id)
    key = {**headers, "Idempotency-Key": "slot"}
    placed = client.post("/api/orders", headers=key, json=body)
    assert placed.status_code == 201, placed.text
    with Session(database_engine()) as db:
        slot = db.get_one(PickupSlot, slot_id)
        assert not slot_available(db, slot, now, start, store)
        # The order that has the place keeps it.
        mine = UUID(placed.json()["order_id"])
        assert slot_available(db, slot, now, start, store, exclude=mine)


def test_a_workshop_day_takes_four_hours_inside_its_opening_time(
    checkout_data: Data,
) -> None:
    store = checkout_data[2][0]
    (day,) = open_days(store, 1)  # 08:00, minute 480, to 16:00, minute 960.
    with Session(database_engine()) as db:
        now = database_time(db)

        def room(*visits: tuple[int, int], at: datetime = now) -> bool:
            rows = [visit(store, day, opens, closes) for opens, closes in visits]
            days = load_days(db, {day_key(store, row.starts_at) for row in rows})
            return fits(db, days, rows, at)

        assert room((480, 600), (600, 720))
        assert not room((480, 600), (600, 735))
        assert not room((480, 600), (585, 615))
        assert room((930, 960)) and not room((930, 975)) and not room((465, 495))
        opening = datetime.combine(day, time(8), local_time)
        assert room((480, 510), at=opening - second)
        assert not room((480, 510), at=opening)


def test_free_visits_take_two_hours_of_a_day_and_paid_work_the_last_minute(
    checkout_data: Data,
) -> None:
    client, _, (store, _) = checkout_data
    (day,) = open_days(store, 1)
    with Session(database_engine()) as db:
        assert free_room(db, store, day, 120)
        assert not free_room(db, store, day, 121)

    def times() -> list[str]:
        found = client.get(
            "/api/workshop/availability",
            params={
                "store_id": store,
                "day": day.isoformat(),
                "service": "quick-check",
            },
        )
        assert found.status_code == 200, found.text
        return list(found.json()["starts_at"])

    # 30 minutes of the four hours are left, and a quick check takes 30.
    with Session(database_engine()) as db, db.begin():
        long = visit(store, day, 480, 690)
        long_id = long.id
        db.add(long)
    assert datetime.fromisoformat(times()[0]) == datetime.combine(
        day, time(11, 30), local_time
    )
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, long_id).ends_at += timedelta(minutes=15)
    assert times() == []


def test_opening_hours_are_whole_and_do_not_overlap(checkout_data: Data) -> None:
    store = checkout_data[2][0]
    with visitor(uuid4().hex) as admin:
        staff_login(admin, None)
        (day,) = open_days(store, 1)
        path = f"/api/admin/workshop/days/{store}/{day}"

        def save(*intervals: list[int]) -> int:
            with Session(database_engine()) as db:
                revision = db.get_one(WorkshopDay, (store, day)).revision
            body = {"revision": revision, "intervals": intervals}
            return admin.put(path, json=body).status_code

        for wrong in (
            [[600, 600]],
            [[720, 600]],
            [[485, 600]],
            [[0, 1455]],
            [[-15, 600]],
            [[480, 720], [705, 900]],
        ):
            assert save(*wrong) == 422, wrong
        assert save([480, 720], [720, 900]) == 200
        assert save([0, 1440]) == 200


def test_a_free_service_is_free_and_two_hours_at_most() -> None:
    def service(**change: Any) -> ServiceUpdate:
        values = {
            "name_en": "Check",
            "name_vi": "Kiểm tra",
            "minutes": 120,
            "price_vnd": 0,
            "assessment": True,
            "revision": 0,
        }
        return ServiceUpdate.model_validate(values | change)

    assert service().minutes == 120
    assert service(minutes=240, price_vnd=1, assessment=False).minutes == 240
    for wrong in ({"minutes": 135}, {"price_vnd": 1}):
        with pytest.raises(ValidationError, match="must be free"):
            service(**wrong)
    with pytest.raises(ValidationError):
        service(minutes=255, assessment=False)


def test_a_visit_counts_as_open_until_it_is_over(checkout_data: Data) -> None:
    store = checkout_data[2][0]
    (day,) = open_days(store, 1)
    with visitor(uuid4().hex) as client:
        first = book(client, store, at(day, 0)).json()["id"]
        assert book(client, store, at(day, 1)).status_code == 201

        def change(**values: Any) -> None:
            with Session(database_engine()) as db, db.begin():
                db.execute(
                    update(Booking).where(Booking.id == UUID(first)).values(**values)
                )

        change(state="checked_in")
        refused = book(client, store, at(day, 2))
        assert (refused.status_code, code(refused)) == (409, "assessment_open_limit")
        # Nobody came and nobody wrote it down: that visit is in the past.
        with Session(database_engine()) as db, db.begin():
            past = database_time(db) - timedelta(days=1)
            yesterday = past.astimezone(local_time).date()
            if db.get(WorkshopDay, (store, yesterday)) is None:
                db.add(WorkshopDay(store_id=store, day=yesterday, intervals=[]))
        change(
            state="booked",
            day=yesterday,
            starts_at=past,
            ends_at=past + timedelta(minutes=30),
        )
        assert book(client, store, at(day, 2)).status_code == 201


def test_the_free_service_starts_before_its_year_is_over() -> None:
    row = visit(1, date(2026, 12, 1), 540, 570)
    after_deadline(row)
    for until, late in ((row.starts_at + second, False), (row.starts_at, True)):
        row.policy = {"visit": {"until": until.isoformat()}}
        if late:
            with pytest.raises(HTTPException, match="visit_after_deadline"):
                after_deadline(row)
        else:
            after_deadline(row)


def test_goods_stay_while_the_workshop_works_on_them(checkout_data: Data) -> None:
    order_id, _, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
        work = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        work.state, work.checked_in_at = "checked_in", database_time(db)
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        early = admin.post(f"/api/admin/orders/{order_id}/collect", headers=headers)
    assert (early.status_code, code(early)) == (409, "goods_needed_by_booking")


def test_when_a_paid_visit_may_still_move(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, (store, _) = checkout_data
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
        work = db.scalars(select(Booking.id).where(Booking.order_id == order_id)).one()

    def move(
        who: TestClient, area: str, minutes: int, now: datetime
    ) -> tuple[int, str]:
        monkeypatch.setattr("tori.booking_api.database_time", lambda db: now)
        with Session(database_engine()) as db:
            revision = db.get_one(Booking, work).revision
        moved = who.post(
            f"/api/{area}bookings/{work}/reschedule",
            headers=headers,
            json={
                "revision": revision,
                "starts_at": (start + timedelta(minutes=minutes)).isoformat(),
            },
        )
        return moved.status_code, "" if moved.is_success else code(moved)

    day = timedelta(hours=24)
    # The goods are collected an hour after the start, and the visit takes 30 minutes.
    late = (409, "workshop_finishes_after_pickup")
    assert move(client, "", 45, start - 2 * day) == late
    assert move(client, "", 30, start - 2 * day) == (200, "")
    assert move(client, "", 0, start - 2 * day) == (200, "")
    # A customer moves it up to a day before, staff until it begins.
    assert move(client, "", 15, start - day) == (200, "")
    assert move(client, "", 0, start) == (409, "staff_reschedule_required")
    start_now = start + timedelta(minutes=15)
    with TestClient(app, base_url=origin) as desk:
        staff_login(desk, store)
        assert move(desk, "admin/", 30, start_now) == (409, "booking_not_movable")
        assert move(desk, "admin/", 30, start_now - second) == (200, "")
    last = start + timedelta(minutes=30) - day
    assert move(client, "", 0, last + second) == (409, "staff_reschedule_required")
    assert move(client, "", 0, last) == (200, "")
