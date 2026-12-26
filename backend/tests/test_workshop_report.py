"""The workshop report: its sums, its period in Vietnam time and who may read it."""

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_repair_guards
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_abuse_limits import visitor
from test_cash import sign_in
from test_checkout import staff_login
from test_counter import close_all, open_till
from test_repair_guards import Bench, fitted, labour
from test_repair_payment import pay, quote, refund

from tori.db import database_engine
from tori.models import (
    Assessment,
    Booking,
    RepairLine,
    RepairQuote,
    Service,
    WorkshopDay,
)
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
bench = test_repair_guards.bench
path = "/api/admin/workshop/report"
export = "/api/admin/csv/export/workshop-report"
# So far ahead that no other test has a visit in these days.
first = date(2081, 3, 10)
last = first + timedelta(days=1)
before, after = first - timedelta(days=1), last + timedelta(days=1)
period = f"start={first}&end={last}"


def moment(day: date, clock: str) -> datetime:
    return datetime.combine(day, time.fromisoformat(clock), local_time)


@dataclass
class Shop:
    stores: list[int]
    service: str
    author: UUID

    def visit(
        self,
        state: str,
        *,
        store: int = 0,
        day: date = first,
        minutes: int = 30,
        service: str | None = None,
        name: str = "Visit",
    ) -> UUID:
        booking = uuid4()
        start = moment(day, "08:00")
        with Session(database_engine()) as db, db.begin():
            db.add(
                Booking(
                    id=booking,
                    service_code=service or self.service,
                    service_revision=1,
                    name=name,
                    store_id=self.stores[store],
                    day=day,
                    starts_at=start,
                    ends_at=start + timedelta(minutes=minutes),
                    state=state,
                    gross_minor=0,
                    discount_minor=0,
                    net_minor=0,
                    policy={},
                )
            )
        return booking

    def quote(
        self,
        booking: UUID,
        version: int,
        decision: str | None,
        decided: datetime,
        *amounts: int,
    ) -> None:
        with Session(database_engine()) as db, db.begin():
            if db.get(Assessment, booking) is None:
                db.add(
                    Assessment(
                        booking_id=booking,
                        principal=uuid4(),
                        request_key=uuid4().hex,
                        request_data={},
                        response_data={},
                    )
                )
                db.flush()
            db.add(
                RepairQuote(
                    assessment_id=booking,
                    version=version,
                    author_id=self.author,
                    issued_at=decided,
                    reason="Worn",
                    decision=decision,
                    decided_at=decided if decision else None,
                )
            )
            db.flush()
            db.add_all(
                RepairLine(
                    assessment_id=booking,
                    version=version,
                    ordinal=ordinal,
                    scope={"amount_vnd": amount},
                )
                for ordinal, amount in enumerate(amounts)
            )


@pytest.fixture
def shop(checkout_data: tuple[TestClient, str, list[int]]) -> Iterator[Shop]:
    stores = checkout_data[2]
    service = f"a-{uuid4().hex}"
    with visitor(uuid4().hex) as client:
        author = staff_login(client, None)
    with Session(database_engine()) as db, db.begin():
        db.add(
            Service(
                code=service,
                name_vi="=HYPERLINK(1)",
                name_en="+Tune-up",
                minutes=30,
                price_vnd=0,
                assessment=False,
            )
        )
        for store in stores:
            for day, intervals in (
                (before, [[0, 1440]]),
                (first, [[480, 720], [780, 1020]]),
                (last, [[480, 600]]),
                (after, [[0, 1440]]),
            ):
                db.add(WorkshopDay(store_id=store, day=day, intervals=intervals))
    yield Shop(stores, service, author)
    # Other tests open the workshop after the last day there is.
    with Session(database_engine()) as db, db.begin():
        mine = select(Booking.id).where(Booking.day.between(before, after))
        db.execute(delete(RepairLine).where(RepairLine.assessment_id.in_(mine)))
        db.execute(delete(RepairQuote).where(RepairQuote.assessment_id.in_(mine)))
        db.execute(delete(Assessment).where(Assessment.booking_id.in_(mine)))
        db.execute(delete(Booking).where(Booking.day.between(before, after)))
        db.execute(delete(WorkshopDay).where(WorkshopDay.day.between(before, after)))
        db.execute(delete(Service).where(Service.code == service))


def read(client: TestClient, query: str) -> Any:
    answer = client.get(f"{path}?{query}")
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    return answer.json()


def table(client: TestClient, query: str) -> list[dict[str, str]]:
    answer = client.get(f"{export}?{query}")
    assert answer.status_code == 200, answer.text
    assert (
        'filename="tori-workshop-report.csv"' in answer.headers["content-disposition"]
    )
    return list(csv.DictReader(io.StringIO(answer.text.removeprefix("\ufeff"))))


def test_the_report_counts_visits_minutes_and_services(shop: Shop) -> None:
    for state in ("booked", "completed", "no_show", "corrected", "checked_in"):
        shop.visit(state)
    shop.visit("cancelled_by_customer")
    shop.visit("cancelled_by_customer", day=last)
    shop.visit("cancelled_by_shop")
    # Never visits: unpaid, or work that a newer quote replaced.
    for state in ("held", "expired", "released"):
        shop.visit(state)
    shop.visit("completed", service="repair-assessment")
    shop.visit("completed", service="repair-assessment", name="Repair", minutes=45)
    for day in (before, after):
        shop.visit("completed", day=day)
    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, shop.stores[0])
        found = read(clerk, period)
    assert (found["first_day"], found["last_day"]) == (str(first), str(last))
    assert found["visits"] == 10
    assert (found["cancelled"], found["missed"]) == (3, 1)
    assert (found["minutes_booked"], found["minutes_open"]) == (225, 600)
    assert {row["state"]: row["visits"] for row in found["states"]} == {
        "booked": 1,
        "checked_in": 1,
        "completed": 3,
        "no_show": 1,
        "corrected": 1,
        "cancelled_by_customer": 2,
        "cancelled_by_shop": 1,
    }
    # Without the cancelled ones; the repair itself is not its assessment.
    assert [
        (row["code"], row["name_en"], row["visits"], row["minutes"])
        for row in found["services"]
    ] == [
        (shop.service, "+Tune-up", 5, 150),
        ("repair", "Repair", 1, 45),
        ("repair-assessment", found["services"][2]["name_en"], 1, 30),
    ]


def test_quotes_count_on_the_vietnamese_day_of_the_answer(shop: Shop) -> None:
    visits = [shop.visit("completed", day=before) for _ in range(5)]
    # 23:59 and 00:00 in Vietnam are both the evening of one day in UTC.
    shop.quote(visits[0], 1, "accepted", moment(before, "23:59"), 7_000_000)
    shop.quote(visits[1], 1, "accepted", moment(first, "00:00"), 100_000, 50_000)
    shop.quote(visits[2], 1, "refused", moment(last, "23:59"), 200_000)
    shop.quote(visits[3], 1, "refused", moment(after, "00:00"), 9_000_000)
    # A newer agreement contains the older one.
    shop.quote(visits[4], 1, "accepted", moment(first, "09:00"), 300_000)
    shop.quote(visits[4], 2, "accepted", moment(last, "09:00"), 300_000, 80_000)
    shop.quote(visits[4], 3, None, moment(last, "10:00"), 5_000_000)
    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, shop.stores[0])
        found = read(clerk, period)
    assert found["visits"] == 0
    assert found["accepted"] == {"quotes": 2, "total_vnd": 530_000}
    assert found["refused"] == {"quotes": 1, "total_vnd": 200_000}


def test_who_reads_which_store(shop: Shop) -> None:
    own, other = shop.stores
    shop.visit("completed")
    for _ in range(2):
        booking = shop.visit("completed", store=1)
        shop.quote(booking, 1, "accepted", moment(first, "10:00"), 1_000)
    both = f"{period}&store_id="
    with visitor(uuid4().hex) as guest, visitor(uuid4().hex) as buyer:
        sign_in(buyer)
        for client in (guest, buyer):
            for url in (path, export):
                assert client.get(f"{url}?{period}").status_code in (401, 403)
    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as neighbour:
        staff_login(clerk, own)
        staff_login(neighbour, other)
        assert read(clerk, period)["visits"] == read(clerk, both + str(own))["visits"]
        assert read(clerk, period)["visits"] == 1
        assert read(clerk, period)["accepted"]["quotes"] == 0
        assert read(neighbour, period)["visits"] == 2
        for url in (path, export):
            assert clerk.get(f"{url}?{both}{other}").status_code == 404
        assert {row["store"] for row in table(clerk, period)} != {"all"}
    with visitor(uuid4().hex) as admin:
        staff_login(admin, None)
        assert read(admin, period)["visits"] == 3
        assert read(admin, period)["accepted"] == {"quotes": 2, "total_vnd": 2_000}
        assert read(admin, both + str(other))["visits"] == 2
        assert admin.get(f"{path}?{both}2147483647").status_code == 404
        assert {row["store"] for row in table(admin, period)} == {"all"}


def test_the_file_holds_the_sums_of_the_page_without_formulas(shop: Shop) -> None:
    booking = shop.visit("completed")
    shop.quote(booking, 1, "refused", moment(first, "10:00"), 1_000)
    shop.visit("no_show")
    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, shop.stores[0])
        rows = table(clerk, period)
    assert {(row["first_day"], row["last_day"]) for row in rows} == {
        (str(first), str(last))
    }
    cells = {
        (row["section"], row["item"]): (row["count"], row["minutes"], row["amount_vnd"])
        for row in rows
    }
    assert cells == {
        ("visits", "all"): ("2", "", ""),
        ("visits", "cancelled"): ("0", "", ""),
        ("visits", "missed"): ("1", "", ""),
        ("minutes", "booked"): ("", "60", ""),
        ("minutes", "open"): ("", "600", ""),
        ("state", "completed"): ("1", "", ""),
        ("state", "no_show"): ("1", "", ""),
        ("service", shop.service): ("2", "60", ""),
        ("quotes", "accepted"): ("0", "", "0"),
        ("quotes", "refused"): ("1", "", "1000"),
    }
    [service] = [row for row in rows if row["section"] == "service"]
    assert (service["name_vi"], service["name_en"]) == ("'=HYPERLINK(1)", "'+Tune-up")


def test_an_empty_period_has_zeros_and_a_wrong_one_is_refused(shop: Shop) -> None:
    empty = date(2085, 1, 1)
    with visitor(uuid4().hex) as clerk:
        staff_login(clerk, shop.stores[0])
        found = read(clerk, f"start={empty}&end={empty}")
        assert (found["visits"], found["states"], found["services"]) == (0, [], [])
        assert (found["minutes_booked"], found["minutes_open"]) == (0, 0)
        assert found["accepted"] == found["refused"] == {"quotes": 0, "total_vnd": 0}
        # Without dates: thirty days that end today, in Vietnam.
        usual = read(clerk, "")
        today = datetime.now(local_time).date()
        assert date.fromisoformat(usual["last_day"]) in (
            today,
            today - timedelta(days=1),
        )
        length = date.fromisoformat(usual["last_day"]) - date.fromisoformat(
            usual["first_day"]
        )
        assert length == timedelta(days=29)
        for url in (path, export):
            for wrong in (
                f"start={last}&end={first}",
                "start=0001-01-01",
                "end=9999-12-31",
            ):
                assert clerk.get(f"{url}?{wrong}").status_code == 422, (url, wrong)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_paying_refunding_and_paying_again_counts_the_work_once(bench: Bench) -> None:
    with Session(database_engine()) as db:
        visit = db.get_one(Booking, UUID(bench.booking)).day
    # The work begins two hours ago, which can be yesterday.
    days = f"start={datetime.now(local_time).date() - timedelta(days=1)}&end={visit}"

    def figures() -> tuple[int, ...]:
        found = read(bench.staff, days)
        repairs = [row for row in found["services"] if row["code"] == "repair"]
        return (
            found["visits"],
            found["minutes_booked"],
            sum(row["visits"] for row in repairs),
            sum(row["minutes"] for row in repairs),
            found["accepted"]["quotes"],
            found["accepted"]["total_vnd"],
        )

    before = figures()
    assert bench.accept(labour(60), fitted(bench.part, bench.pin)) == (200, "")
    bench.began(timedelta(hours=2))
    assert bench.report(60, used_parts=[bench.part], finished=True) == (200, "")
    unpaid = figures()
    # One repair of 60 minutes for 150,000 and 50,000.
    assert [now - then for now, then in zip(unpaid, before, strict=True)] == [
        *(1, 60, 1, 60),
        *(1, 200_000),
    ]
    close_all()
    open_till(bench.staff, bench.store)
    for step in (pay, refund, pay):
        step(bench)
        assert figures() == unpaid
    assert quote(bench)["payment"] == "paid"
    close_all()
