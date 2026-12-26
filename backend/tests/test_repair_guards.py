"""What a repair quote and its work report may not do to stock, time and price."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, code, open_days, visitor
from test_checkout import measured_fit, staff_login

from tori.db import database_engine
from tori.models import (
    Booking,
    HardwareFitEvidence,
    Inventory,
    RepairQuote,
    WorkshopDay,
)
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]


@dataclass
class Bench:
    """A finished assessment, its customer and the store's own staff."""

    guest: TestClient
    staff: TestClient
    booking: str
    store: int
    # Later on the day of the assessment, when the workshop is open and free.
    free: str
    part: dict[str, Any]
    pin: int

    def quote(self, *lines: dict[str, Any], **change: Any) -> dict[str, Any]:
        with Session(database_engine()) as db:
            latest = select(func.max(RepairQuote.version)).where(
                RepairQuote.assessment_id == UUID(self.booking)
            )
            previous = db.scalar(latest) or 0
        issued = self.staff.post(
            f"/api/admin/bookings/{self.booking}/quotes",
            json={
                "previous_version": previous,
                "reason": "Cable binds",
                "starts_at": self.free,
                "lines": list(lines),
                **change,
            },
        )
        assert issued.status_code == 201, issued.text
        return dict(issued.json())

    def answer(self, version: int, decision: str = "accepted") -> tuple[int, str]:
        said = self.guest.post(
            f"/api/bookings/{self.booking}/consent",
            json={"version": version, "decision": decision},
        )
        return said.status_code, "" if said.is_success else code(said)

    def accept(self, *lines: dict[str, Any], **change: Any) -> tuple[int, str]:
        return self.answer(self.quote(*lines, **change)["version"])

    def report(self, minutes: int, **change: Any) -> tuple[int, str]:
        with Session(database_engine()) as db:
            version = db.scalar(
                select(func.max(RepairQuote.version)).where(
                    RepairQuote.assessment_id == UUID(self.booking)
                )
            )
        sent = self.staff.post(
            f"/api/admin/bookings/{self.booking}/repair-work",
            json={
                "version": version,
                "minutes_worked": minutes,
                "used_parts": [],
                "finished": False,
                **change,
            },
        )
        return sent.status_code, "" if sent.is_success else code(sent)

    def stock(self, lot: str = "tested-attachment") -> tuple[int, int]:
        with Session(database_engine()) as db:
            row = db.get_one(Inventory, (self.store, self.part["variant_id"], lot))
            return row.on_hand, row.held

    def began(self, ago: timedelta) -> None:
        """The accepted work started this long ago."""
        with Session(database_engine()) as db, db.begin():
            work = db.scalars(
                select(Booking)
                .join(RepairQuote, RepairQuote.work_booking_id == Booking.id)
                .where(
                    RepairQuote.assessment_id == UUID(self.booking),
                    Booking.state == "booked",
                )
            ).one()
            start = database_time(db) - ago
            day = start.astimezone(local_time).date()
            if db.get(WorkshopDay, (self.store, day)) is None:
                db.add(WorkshopDay(store_id=self.store, day=day, intervals=[]))
                db.flush()
            length = work.ends_at - work.starts_at
            work.day, work.starts_at, work.ends_at = day, start, start + length


def labour(minutes: int, amount: int = 150_000) -> dict[str, Any]:
    return {
        "kind": "labour",
        "description": "Replace cable",
        "amount_vnd": amount,
        "minutes": minutes,
    }


def fitted(part: dict[str, Any], pin: int) -> dict[str, Any]:
    return {
        "kind": "part",
        "description": "New bar",
        "amount_vnd": 50_000,
        "part": part,
        "fit_evidence_id": pin,
    }


@pytest.fixture
def bench(checkout_data: Data) -> Iterator[Bench]:
    _, sku, (store, _) = checkout_data
    pin, _ = measured_fit(sku, store)
    (day,) = open_days(store, 1)
    with visitor(uuid4().hex) as guest, visitor(uuid4().hex) as staff:
        booked = book(guest, store, at(day, 0))
        assert booked.status_code == 201, booked.text
        booking = booked.json()["id"]
        staff_login(staff, store)
        for revision, step in enumerate(("check-in", "complete"), 1):
            done = staff.post(
                f"/api/admin/bookings/{booking}/{step}", json={"revision": revision}
            )
            assert done.status_code == 200, done.text
        with Session(database_engine()) as db:
            variant_id = db.get_one(HardwareFitEvidence, int(pin)).attachment_variant_id
        part = {"variant_id": variant_id, "lot": "tested-attachment", "quantity": 1}
        yield Bench(guest, staff, booking, store, at(day, 4), part, int(pin))


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_visit_without_a_quote_answers_null_and_no_error(bench: Bench) -> None:
    path = f"bookings/{bench.booking}/quote"
    for client, address in (
        (bench.guest, f"/api/{path}"),
        (bench.staff, f"/api/admin/{path}"),
    ):
        answer = client.get(address)
        assert (answer.status_code, answer.json()) == (200, None)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_work_report_fits_the_clock_the_quote_and_the_held_parts(
    bench: Bench,
) -> None:
    lines = labour(60), fitted(bench.part, bench.pin)
    assert bench.accept(*lines) == (200, "")
    assert bench.stock() == (1, 1)
    assert bench.report(0) == (409, "repair_work_not_begun")  # the work has not begun
    bench.began(timedelta(minutes=30))
    assert bench.report(45) == (
        409,
        "repair_work_over_clock",
    )  # longer than since the start
    bench.began(timedelta(hours=3))
    assert bench.report(75) == (409, "repair_work_over_quote")
    more = {**bench.part, "quantity": 2}
    assert bench.report(25, used_parts=[more]) == (409, "repair_work_parts_not_held")
    other = {**bench.part, "lot": "replacement"}
    assert bench.report(25, used_parts=[other]) == (409, "repair_work_parts_not_held")
    assert bench.report(0, used_parts=[bench.part]) == (
        409,
        "repair_work_minutes_missing",
    )
    assert bench.report(0, finished=True) == (409, "repair_work_minutes_missing")
    # Nothing that was refused moved a part.
    assert (bench.stock(), bench.stock("replacement")) == ((1, 1), (3, 0))

    assert bench.report(25, used_parts=[bench.part]) == (200, "")
    assert bench.stock() == (0, 0)
    # 35 minutes are left. They take a slot of 45, but only 35 were agreed.
    assert bench.accept(*lines) == (200, "")
    bench.began(timedelta(hours=1))
    assert bench.report(40) == (409, "repair_work_over_quote")
    assert bench.report(35, finished=True) == (200, "")
    late = bench.staff.post(
        f"/api/admin/bookings/{bench.booking}/quotes",
        json={"previous_version": 2, "reason": "More", "lines": [labour(90)]},
    )
    assert (late.status_code, code(late)) == (409, "repair_work_finished")


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_work_done_before_the_planned_hour_is_saved_and_frees_the_planned_slot(
    bench: Bench,
) -> None:
    assert bench.accept(labour(60), fitted(bench.part, bench.pin)) == (200, "")
    with Session(database_engine()) as db:
        quote = db.get_one(RepairQuote, (UUID(bench.booking), 1))
        assert quote.work_booking_id is not None and quote.decided_at is not None
        work_id, approved = quote.work_booking_id, quote.decided_at
        planned = db.get_one(Booking, work_id).starts_at
        assert approved < planned
    # No minute may lie before the approval; the refusal names the time that is allowed.
    refused = bench.staff.post(
        f"/api/admin/bookings/{bench.booking}/repair-work",
        json={"version": 1, "minutes_worked": 25, "used_parts": [], "finished": True},
    )
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        {
            "code": "repair_work_over_clock",
            "minutes": 0,
            "since": approved.isoformat(),
            "allowed_from": (approved + timedelta(minutes=25)).isoformat(),
        },
    )
    with Session(database_engine()) as db, db.begin():
        quote = db.get_one(RepairQuote, (UUID(bench.booking), 1))
        quote.decided_at = approved - timedelta(minutes=30)
    done = bench.report(25, used_parts=[bench.part], finished=True)
    assert (done, bench.stock()) == ((200, ""), (0, 0))
    with Session(database_engine()) as db:
        work = db.get_one(Booking, work_id)
        assert (work.state, work.reason) == ("completed", "finished")
        assert work.completed_at is not None
        assert work.ends_at - work.starts_at == timedelta(minutes=25)
        assert work.ends_at <= work.completed_at < planned
        assert work.day == work.starts_at.astimezone(local_time).date()


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_consent_books_only_parts_that_fit_and_are_free_in_an_open_slot(
    bench: Bench,
) -> None:
    unfit = (409, "repair_fit_unavailable")
    # The evidence speaks of one lot of one part.
    other_lot = {**bench.part, "lot": "replacement"}
    assert bench.accept(labour(30), fitted(other_lot, bench.pin)) == unfit
    with Session(database_engine()) as db:
        other = db.scalars(
            select(Inventory)
            .where(Inventory.store_id == bench.store, Inventory.lot == "tested-host")
            .order_by(Inventory.variant_id.desc())
        ).first()
        assert other is not None
        host = {"variant_id": other.variant_id, "lot": other.lot, "quantity": 1}
    assert bench.accept(labour(30), fitted(host, bench.pin)) == unfit

    lines = labour(30), fitted(bench.part, bench.pin)
    # A colleague's page still shows the first quote: it must not hide the second.
    stale = bench.staff.post(
        f"/api/admin/bookings/{bench.booking}/quotes",
        json={"previous_version": 1, "reason": "Old page", "lines": []},
    )
    assert (stale.status_code, code(stale)) == (409, "repair_quote_changed")
    closed = datetime.fromisoformat(bench.free) + timedelta(hours=10)
    full = (409, "workshop_unavailable")
    assert bench.accept(*lines, starts_at=closed.isoformat()) == full

    def hold(quantity: int) -> None:
        with Session(database_engine()) as db, db.begin():
            key = bench.store, bench.part["variant_id"], bench.part["lot"]
            db.get_one(Inventory, key).held = quantity

    hold(1)  # an order has the only one
    assert bench.accept(*lines) == (409, "repair_parts_unavailable")
    hold(0)
    # What was refused is still open, so the customer can answer once there is a part.
    assert bench.accept(*lines) == (200, "")
    assert bench.stock() == (1, 1)
    # An answer stays: the agreed work is not undone by a second click.
    latest = bench.guest.get(f"/api/bookings/{bench.booking}/quote").json()
    refused = bench.answer(latest["version"], "refused")
    assert refused == (409, "repair_decision_recorded")

    # A part that is already on the bike stays on the bill.
    bench.began(timedelta(hours=2))
    assert bench.report(15, used_parts=[bench.part]) == (200, "")
    assert bench.accept(labour(60)) == (409, "repair_scope_excludes_used_parts")
