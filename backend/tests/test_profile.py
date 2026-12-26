"""The customer's own name and phone, and what the workshop did for their bikes."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
import test_account_data
import test_checkout
import test_handover_guards
import test_repair_guards
import test_repair_payment
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session
from test_abuse_limits import visitor
from test_account_data import customer_life
from test_account_deletion import confirm, requested
from test_after_sale import guest_visit
from test_bank_transfer_attacks import guard
from test_cash import sign_in
from test_checkout import origin, staff_login
from test_counter import open_till
from test_handover_guards import Desk
from test_repair_guards import Bench, labour
from test_repair_payment import pay
from test_returns import Shop

from tori.db import database_engine
from tori.main import app
from tori.models import Assessment, Booking, BookingUnit, Order, OrderUnit, User

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
accessory = test_account_data.accessory
bench = test_repair_guards.bench
done = test_repair_payment.done
desk = test_handover_guards.desk
shop = test_rewards.shop
account_shop = test_account_data.shop
url = "/api/me/profile"


@contextmanager
def member() -> Iterator[TestClient]:
    with visitor(uuid4().hex) as client:
        sign_in(client)
        yield client


def test_only_a_signed_in_customer_has_a_profile(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    body = {"display_name": "Lan", "phone": "0901234567"}
    with visitor(uuid4().hex) as guest, visitor(uuid4().hex) as staff:
        staff_login(staff, checkout_data[2][0])
        for client in (guest, staff):
            assert client.get(url).status_code == 401
            assert client.put(url, json=body).status_code == 401
    with TestClient(app, base_url=origin) as elsewhere:
        sign_in(elsewhere)
        refused = elsewhere.put(url, json=body, headers={"Origin": "https://evil.test"})
        assert refused.status_code == 403
        assert elsewhere.get(url).json() == {"display_name": None, "phone": None}


def test_a_customer_changes_and_clears_only_their_own_name_and_phone(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    with member() as lan, member() as minh:
        saved = lan.put(
            url, json={"display_name": "  Lan Anh ", "phone": " 0901 234 567 "}
        )
        assert saved.status_code == 200, saved.text
        assert saved.headers["Cache-Control"] == "no-store"
        assert (
            saved.json()
            == lan.get(url).json()
            == {"display_name": "Lan Anh", "phone": "0901 234 567"}
        )
        assert minh.get(url).json() == {"display_name": None, "phone": None}
        cleared = lan.put(url, json={"display_name": " ", "phone": None})
        assert cleared.json() == {"display_name": None, "phone": None}


def test_the_profile_takes_the_phone_numbers_that_checkout_takes(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    with member() as client:
        for phone in ("0901234567", "+84 901 234 567", "+33 6 12 34 56 78"):
            saved = client.put(url, json={"display_name": "Lan", "phone": phone})
            assert saved.status_code == 200, saved.text
        for change in (
            {"phone": "12345"},
            {"phone": "0901234567 / 0907654321"},
            {"phone": "call me"},
            {"phone": "0" * 41},
            {"display_name": "x" * 151},
            {"display_name": "La\x00n"},
            {"role": "admin"},
        ):
            body = {"display_name": "Other", "phone": "0901234567", **change}
            assert client.put(url, json=body).status_code == 422, change
        assert client.get(url).json() == {
            "display_name": "Lan",
            "phone": "+33 6 12 34 56 78",
        }


@accessory
def test_a_new_name_leaves_past_orders_as_they_were(
    account_shop: test_account_data.Shop,
) -> None:
    person = customer_life(account_shop)

    def kept() -> tuple[object, ...]:
        with Session(database_engine()) as db:
            snapshot = db.get_one(Order, person.order).snapshot
        shown = person.client.get(f"/api/orders/{person.order}").json()
        del shown["server_time"]
        desk = account_shop.admin.get(f"/api/admin/orders/{person.order}").json()
        return snapshot, shown, desk

    before = kept()
    assert person.mark in str(before[0])
    renamed = {"display_name": "Someone Else", "phone": "0987654321"}
    assert person.client.put(url, json=renamed).status_code == 200
    assert kept() == before


@accessory
def test_the_profile_is_exported_and_erased_with_the_account(
    account_shop: test_account_data.Shop,
) -> None:
    person = customer_life(account_shop)
    mine = {"display_name": f"Lan {person.mark}", "phone": "0901234567"}
    assert person.client.put(url, json=mine).status_code == 200
    profile = person.client.post("/api/me/export").json()["profile"]
    assert {key: profile[key] for key in mine} == mine

    requested(person.client)
    assert confirm(account_shop.admin, person) == (204, None)
    with Session(database_engine()) as db:
        user = db.get_one(User, person.id)
        assert (user.display_name, user.phone) == (None, None)


# The history of a bike


def test_a_bike_shows_its_own_finished_visits_newest_first(
    desk: Desk, shop: Shop
) -> None:
    buyer, _, _, stores = shop
    first, second = desk.bikes

    def history(client: TestClient = buyer) -> dict[str, list[str]]:
        return {
            bike["bike_unit_id"]: [visit["id"] for visit in bike["visits"]]
            for bike in client.get("/api/me/bikes").json()
        }

    assert history() == {str(first): [], str(second): []}
    older = desk.visit(first, stores[0])
    desk.visit(first, stores[0], done=False)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Booking)
            .where(Booking.id == UUID(older))
            .values(
                starts_at=Booking.starts_at - timedelta(hours=3),
                ends_at=Booking.ends_at - timedelta(hours=3),
            )
        )
        start = db.get_one(Booking, UUID(older)).starts_at + timedelta(hours=1)
    # The free first-year service names the bike in its terms, not in booking_units.
    free = guest_visit(desk.order_id, str(first), stores[0], start.isoformat())
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, free).state = "completed"
    newest = desk.visit(first, stores[0])
    assert history() == {str(first): [newest, str(free), older], str(second): []}

    [bike] = [
        row
        for row in buyer.get("/api/me/bikes").json()
        if row["bike_unit_id"] == str(first)
    ]
    assert bike["visits"][0]["name_en"] and bike["visits"][0]["name_vi"]
    assert bike["visits"][0]["store_en"] and bike["visits"][0]["store_vi"]
    # Visits without a repair quote say nothing about money.
    assert {visit["accepted_quote_vnd"] for visit in bike["visits"]} == {None}

    # A part fitted to the bike brings its workshop visit along.
    status, reason = desk.write(first, unit_id=str(desk.part), kind="loose")
    assert status == 201, reason
    fitting = desk.visit(desk.part, stores[0])
    assert fitting in history()[str(first)]
    assert history()[str(second)] == []
    with member() as stranger:
        assert history(stranger) == {}


def repairs(client: TestClient) -> list[dict[str, object]]:
    found = client.get("/api/me/repairs")
    assert found.status_code == 200, found.text
    return list(found.json())


def give_to(client: TestClient, booking: str) -> None:
    """The visit was booked by this account."""
    email = client.get("/api/me").json()["email"]
    with Session(database_engine()) as db, db.begin():
        user = db.scalars(select(User.id).where(User.email == email)).one()
        db.get_one(Assessment, UUID(booking)).principal = user


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_repair_shows_the_total_the_customer_accepted_and_no_debt(
    bench: Bench,
) -> None:
    assert bench.guest.get("/api/me/repairs").status_code == 401
    with member() as owner, member() as stranger:
        give_to(owner, bench.booking)
        bench.guest = owner

        def total() -> object:
            [visit] = repairs(owner)
            assert visit["id"] == bench.booking
            # The shop has no record of the money for a repair, so it claims none.
            assert set(visit) == {
                "id",
                "starts_at",
                "store_en",
                "store_vi",
                "name_en",
                "name_vi",
                "accepted_quote_vnd",
            }
            return visit["accepted_quote_vnd"]

        assert total() is None
        offer = bench.quote(labour(30, 150_000), labour(15, 40_000))
        assert total() is None
        assert bench.answer(offer["version"]) == (200, "")
        assert total() == 190_000
        # A dearer quote counts only once the customer agrees to it.
        dearer = bench.quote(labour(45, 900_000))
        assert total() == 190_000
        assert bench.answer(dearer["version"], "refused") == (200, "")
        assert total() == 190_000
        assert repairs(stranger) == []


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_only_finished_repair_visits_are_history(bench: Bench) -> None:
    with member() as owner:
        give_to(owner, bench.booking)
        assert len(repairs(owner)) == 1
        for state in ("booked", "checked_in", "cancelled_by_customer", "no_show"):
            with Session(database_engine()) as db, db.begin():
                db.get_one(Booking, UUID(bench.booking)).state = state
            assert repairs(owner) == [], state


def test_a_rollback_stops_while_an_account_has_a_name_or_phone(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    """The older release would leave them behind when it deletes the account."""
    question = text(guard("f_customer_profile"))
    with member() as client:
        email = client.get("/api/me").json()["email"]

        def stops() -> bool:
            with Session(database_engine()) as db:
                # Other tests leave accounts behind: only this one counts.
                db.execute(
                    text(
                        "CREATE TEMP TABLE users ON COMMIT DROP AS"
                        " SELECT * FROM public.users WHERE email = :email"
                    ),
                    {"email": email},
                )
                return bool(db.scalar(question))

        assert not stops()
        for mine in (
            {"display_name": "Lan", "phone": None},
            {"display_name": None, "phone": "0901234567"},
        ):
            assert client.put(url, json=mine).status_code == 200
            assert stops()
        cleared = {"display_name": None, "phone": None}
        assert client.put(url, json=cleared).status_code == 200
        assert not stops()


def test_a_visit_that_names_no_bike_stands_in_the_list_without_a_bike(
    desk: Desk, shop: Shop
) -> None:
    buyer, _, _, stores = shop
    first, _ = desk.bikes

    def loose() -> list[object]:
        return [visit["id"] for visit in repairs(buyer)]

    def on_bikes() -> set[str]:
        bikes = buyer.get("/api/me/bikes").json()
        return {visit["id"] for bike in bikes for visit in bike["visits"]}

    named = desk.visit(first, stores[0])
    assert (loose(), on_bikes()) == ([], {named})
    # A service bought for a bike that the order does not name.
    unnamed, open_visit = (
        desk.visit(first, stores[0], done=done) for done in (True, False)
    )
    with Session(database_engine()) as db, db.begin():
        db.execute(
            delete(BookingUnit).where(
                BookingUnit.booking_id.in_([UUID(unnamed), UUID(open_visit)])
            )
        )
    assert (loose(), on_bikes()) == ([unnamed], {named})
    # A part stands on no bike until the shop records it on one.
    fitting = desk.visit(desk.part, stores[0])
    assert (set(loose()), on_bikes()) == ({unnamed, fitting}, {named})
    assert desk.write(first, unit_id=str(desk.part), kind="loose")[0] == 201
    assert (loose(), on_bikes()) == ([unnamed], {named, fitting})
    with member() as stranger:
        assert repairs(stranger) == []
    # The visits of a bike that went back named a bike: they leave with it.
    with Session(database_engine()) as db, db.begin():
        db.get_one(OrderUnit, first).disposition = "returned"
    assert (loose(), on_bikes()) == ([unnamed], set())


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_paid_repair_stands_once_in_the_list(done: Bench) -> None:
    with member() as owner:
        give_to(owner, done.booking)
        open_till(done.staff, done.store)
        paid = pay(done)
        assert paid.status_code == 201, paid.text
        # The payment is an order of this account, with the work as its visit.
        assert paid.json()["order_id"] in owner.get("/api/me/orders").text
        assert [visit["id"] for visit in repairs(owner)] == [done.booking]


@pytest.mark.parametrize("who", ["guest", "store", "other store", "admin", "locked"])
def test_nobody_else_reads_or_changes_a_name_phone_or_history(
    checkout_data: tuple[TestClient, str, list[int]], who: str
) -> None:
    mine = {"display_name": "Lan", "phone": "0901234567"}
    with member() as lan, visitor(uuid4().hex) as other:
        assert lan.put(url, json=mine).status_code == 200
        email = lan.get("/api/me").json()["email"]
        if who == "locked":
            other = lan
            with Session(database_engine()) as db, db.begin():
                db.execute(update(User).where(User.email == email).values(active=False))
        elif who != "guest":
            stores = checkout_data[2]
            staff_login(
                other,
                {"store": stores[0], "other store": stores[1], "admin": None}[who],
            )
        for path in (url, "/api/me/bikes", "/api/me/repairs"):
            assert other.get(path).status_code == 401
        assert other.put(url, json={**mine, "display_name": "X"}).status_code == 401
        with Session(database_engine()) as db:
            kept = db.scalars(select(User).where(User.email == email)).one()
            assert (kept.display_name, kept.phone) == ("Lan", "0901234567")
