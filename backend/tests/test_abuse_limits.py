import os
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_rewards import past_order

from tori.assistant_budget import prune
from tori.auth import passwords, session_cookie, token_hash
from tori.checkout import guest_cookie
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AssistantTurn,
    Booking,
    Cart,
    CartService,
    Checkout,
    GuestSession,
    LoginLimit,
    Order,
    User,
    WorkshopDay,
)
from tori.models import Session as LoginSession
from tori.rates import database_time, local_time

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ, reason="Disposable PostgreSQL required"
)
checkout_data = test_checkout.checkout_data
headers = test_checkout.headers
origin = test_checkout.origin
staff_login = test_checkout.staff_login


def open_days(store: int, count: int) -> list[date]:
    """Workshop days nobody has booked, open from 08:00 to 16:00."""
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        last = db.scalar(select(func.max(WorkshopDay.day))) or today
        days = [
            max(today, last) + timedelta(days=ahead) for ahead in range(3, count + 3)
        ]
        db.add_all(
            WorkshopDay(store_id=store, day=day, intervals=[[480, 960]]) for day in days
        )
    return days


def at(day: date, slot: int) -> str:
    start = datetime.combine(day, time(8), local_time) + timedelta(minutes=30 * slot)
    return start.isoformat()


def visitor(address: str) -> TestClient:
    return TestClient(app, base_url=origin, client=(address, 5000), headers=headers)


def book(
    client: TestClient, store: int, start: str, contact: str | None = "0901234567"
) -> Response:
    with Session(database_engine()) as db, db.begin():
        # The limit per minute is not under test here.
        db.execute(delete(LoginLimit).where(LoginLimit.client.like("assessment:%")))
    client.post("/api/bookings/assessment-session")
    response: Response = client.post(
        "/api/bookings/assessments",
        headers={"Idempotency-Key": uuid4().hex},
        json={
            "store_id": store,
            "starts_at": start,
            "service_revision": 1,
            "contact": contact,
        },
    )
    return response


def code(response: Response) -> str:
    return str(response.json()["detail"]["code"])


@pytest.fixture
def stores(checkout_data: tuple[TestClient, str, list[int]]) -> Iterator[list[int]]:
    yield checkout_data[2]


def test_one_address_books_six_assessments_a_day(
    stores: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    # One day for the whole test, also across midnight.
    with Session(database_engine()) as db:
        now = database_time(db)
    monkeypatch.setattr("tori.booking_api.database_time", lambda db: now)
    address = uuid4().hex
    days = open_days(stores[0], 3)
    for number in range(6):
        with visitor(address) as client:
            booked = book(client, stores[0], at(days[number // 3], number % 3))
            assert booked.status_code == 201, booked.text
            # A taken time is refused before it counts.
            assert code(book(client, stores[0], at(days[0], 0))) == (
                "workshop_unavailable"
            )
    with visitor(address) as client:
        refused = book(client, stores[0], at(days[2], 0))
        assert refused.status_code == 429 and code(refused) == "assessment_day_limit"
        assert int(refused.headers["retry-after"]) <= 24 * 60 * 60
    with visitor(uuid4().hex) as neighbour:
        assert book(neighbour, stores[0], at(days[2], 0)).status_code == 201


def test_one_guest_holds_two_open_assessments(stores: list[int]) -> None:
    day = open_days(stores[0], 1)[0]
    with visitor(uuid4().hex) as client:
        first = book(client, stores[0], at(day, 0)).json()
        assert book(client, stores[0], at(day, 1)).status_code == 201
        refused = book(client, stores[0], at(day, 2))
        assert refused.status_code == 409 and code(refused) == "assessment_open_limit"
        path = f"/api/bookings/{first['id']}/cancel"
        assert client.post(path, json={"revision": 1}).status_code == 200
        assert book(client, stores[0], at(day, 2)).status_code == 201


def test_assessments_leave_half_of_the_day_to_paid_work(stores: list[int]) -> None:
    day, other = open_days(stores[0], 2)
    for slot in range(4):
        with visitor(uuid4().hex) as client:
            assert book(client, stores[0], at(day, slot)).status_code == 201
    with visitor(uuid4().hex) as client:
        assert code(book(client, stores[0], at(day, 6))) == "workshop_unavailable"
        moved = book(client, stores[0], at(other, 0)).json()
        refused = client.post(
            f"/api/bookings/{moved['id']}/reschedule",
            json={"revision": 1, "starts_at": at(day, 6)},
        )
        assert code(refused) == "workshop_unavailable"
        query = f"/api/workshop/availability?store_id={stores[0]}&day={day}&service="
        assert client.get(f"{query}repair-assessment").json()["starts_at"] == []
        assert client.get(f"{query}ride-ready").json()["starts_at"]


def test_guest_leaves_a_phone_number_or_email_for_the_store(stores: list[int]) -> None:
    day = open_days(stores[0], 1)[0]
    with visitor(uuid4().hex) as client:
        assert code(book(client, stores[0], at(day, 0), None)) == "contact_required"
        for unusable in ("", "call me", "12345", "a@b", "0" * 300):
            assert book(client, stores[0], at(day, 0), unusable).status_code == 422, (
                unusable
            )
        booked = book(client, stores[0], at(day, 0), " +84 90 123 45 67 ")
        assert booked.status_code == 201 and "contact" not in booked.json()
    with visitor(uuid4().hex) as staff:
        staff_login(staff, stores[0])
        shown, offset = None, 0
        while shown is None:
            url = f"/api/admin/workshop/assessments?offset={offset}"
            page = staff.get(url).json()
            assert page
            shown = next((r for r in page if r["id"] == booked.json()["id"]), None)
            offset += 50
        assert shown["contact"] == "+84 90 123 45 67"


def test_staff_see_open_assessments_first_and_page_through_the_rest(
    stores: list[int],
) -> None:
    days = open_days(stores[0], 2)
    booked = {}
    for name, day, slot in (("far", days[1], 0), ("near", days[0], 0)):
        with visitor(uuid4().hex) as client:
            booked[name] = book(client, stores[0], at(day, slot)).json()["id"]
    with visitor(uuid4().hex) as client:
        gone = book(client, stores[0], at(days[1], 1)).json()["id"]
        client.post(f"/api/bookings/{gone}/cancel", json={"revision": 1})
    with Session(database_engine()) as db, db.begin():
        overdue = db.get_one(Booking, UUID(booked["near"]))
        overdue.starts_at -= timedelta(days=4000)
        overdue.ends_at -= timedelta(days=4000)
    url = "/api/admin/workshop/assessments"
    with visitor(uuid4().hex) as staff:
        staff_login(staff, stores[0])
        # Other tests leave bookings here, so walk the pages to reach the last one.
        seen: list[dict[str, str]] = []
        while page := staff.get(f"{url}?offset={len(seen)}").json():
            assert len(page) <= 50
            seen += page
        starts = [datetime.fromisoformat(row["starts_at"]) for row in seen]
        assert starts == sorted(starts)
        ids = [row["id"] for row in seen]
        assert len(ids) == len(set(ids)) and gone not in ids
        assert ids.index(booked["near"]) < ids.index(booked["far"])
        closed = staff.get(f"{url}?view=closed").json()
        assert closed[0]["id"] == gone
        assert {row["state"] for row in closed} <= {
            "cancelled_by_customer",
            "cancelled_by_shop",
            "no_show",
            "corrected",
        }
        assert all(
            row["state"] == "completed"
            for row in staff.get(f"{url}?view=completed").json()
        )
        assert staff.get(f"{url}?view=all").status_code == 422


def guest_expiry(client: TestClient) -> datetime:
    """When the session ends, which must also be when the browser drops the cookie."""
    cookie = next(item for item in client.cookies.jar if item.name == guest_cookie)
    assert cookie.value is not None and cookie.expires is not None
    with Session(database_engine()) as db:
        ends = db.scalars(
            select(GuestSession.expires_at).where(
                GuestSession.token_hash == token_hash(cookie.value)
            )
        ).one()
    assert abs(ends.timestamp() - cookie.expires) < 60
    return ends


def test_guest_keeps_the_assessment_until_the_work_is_done(stores: list[int]) -> None:
    day, later = open_days(stores[0], 2)
    with visitor(uuid4().hex) as client:
        booked = book(client, stores[0], at(day, 0)).json()
        path = f"/api/bookings/{booked['id']}"
        month = timedelta(days=30)
        assert guest_expiry(client) >= datetime.fromisoformat(booked["ends_at"]) + month
        moved = client.post(
            f"{path}/reschedule", json={"revision": 1, "starts_at": at(later, 0)}
        ).json()
        ends = datetime.fromisoformat(moved["ends_at"])
        assert guest_expiry(client) >= ends + month
        with Session(database_engine()) as db, db.begin():
            # The inspection is over, and the session is about to end.
            booking = db.get_one(Booking, UUID(booked["id"]))
            now = database_time(db)
            booking.starts_at = now - timedelta(days=40, hours=1)
            booking.ends_at = now - timedelta(days=40)
            booking.state = "completed"
            session = db.scalars(
                select(GuestSession).where(
                    GuestSession.token_hash == token_hash(client.cookies[guest_cookie])
                )
            ).one()
            session.expires_at = now + timedelta(hours=1)
        assert client.get(path).status_code == 200
        kept = guest_expiry(client)
        assert kept > now + timedelta(days=29)
        with Session(database_engine()) as db, db.begin():
            db.get_one(Booking, UUID(booked["id"])).state = "cancelled_by_shop"
        assert "set-cookie" not in client.get(path).headers


def test_account_sign_out_ends_access_to_a_guest_visit(stores: list[int]) -> None:
    day = open_days(stores[0], 1)[0]
    login = {"email": f"{uuid4().hex}@example.test", "password": "member password"}
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(email=login["email"], password_hash=passwords.hash(login["password"]))
        )
    with visitor(uuid4().hex) as client:
        booked = book(client, stores[0], at(day, 0))
        assert booked.status_code == 201, booked.text
        path = f"/api/bookings/{booked.json()['id']}"
        assert client.post("/api/auth/login", json=login).status_code == 200
        assert client.get(path).status_code == 200
        assert client.post("/api/logout").status_code == 204
        assert client.get(path).status_code == 401
        # The visit never belonged to the account, so signing in does not open it.
        assert client.post("/api/auth/login", json=login).status_code == 200
        assert client.get(path).status_code == 404


def rows(db: Session) -> list[int]:
    return [
        db.scalars(select(func.count()).select_from(table)).one()
        for table in (GuestSession, Checkout, Cart)
    ]


def test_looking_at_an_empty_cart_writes_nothing(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, _ = checkout_data
    with Session(database_engine()) as db:
        before = rows(db)
    with visitor(uuid4().hex) as client, visitor(uuid4().hex) as member:
        for _ in range(3):
            seen = client.get("/api/cart")
            assert seen.status_code == 200 and "set-cookie" not in seen.headers
        with Session(database_engine()) as db:
            assert rows(db) == before
        cart = seen.json()
        assert cart["lines"] == [] and cart["services"] == []
        edit = {"checkout_id": cart["checkout_id"], "revision": cart["revision"]}
        added = client.put(f"/api/cart/lines/{sku}", json={**edit, "quantity": 1})
        assert added.status_code == 200, added.text
        assert added.json()["checkout_id"] != cart["checkout_id"]
        assert client.get("/api/cart").json()["lines"][0]["sku"] == sku
        # A second tab still holds the empty cart: it must look again first.
        stale = client.put(f"/api/cart/lines/{sku}", json={**edit, "quantity": 5})
        assert stale.status_code == 409 and code(stale) == "cart_changed"

        # The cart follows the guest into the account.
        with Session(database_engine()) as db, db.begin():
            token = uuid4().hex
            user = User(email=f"{token}@example.test", role="customer")
            db.add(user)
            db.flush()
            db.add(
                LoginSession(
                    token_hash=token_hash(token),
                    user_id=user.id,
                    role="customer",
                    expires_at=database_time(db) + timedelta(hours=1),
                )
            )
        member.cookies.set(session_cookie, token)
        empty = member.get("/api/cart").json()
        assert empty["checkout_id"] == cart["checkout_id"]
        client.cookies.set(session_cookie, token)
        merged = client.get("/api/cart").json()
        assert merged["checkout_id"] == added.json()["checkout_id"]
        assert member.get("/api/cart").json()["lines"][0]["sku"] == sku


def test_daily_purge_removes_empty_carts_of_ended_guests(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, _ = checkout_data
    with visitor(uuid4().hex) as empty, visitor(uuid4().hex) as full:
        for client in (empty, full):
            cart = client.get("/api/cart").json()
            for quantity in (1, 0) if client is empty else (1,):
                edit = {key: cart[key] for key in ("checkout_id", "revision")}
                path = f"/api/cart/lines/{sku}"
                cart = (
                    client.put(path, json={**edit, "quantity": quantity})
                    if quantity
                    else client.delete(path, params=edit)
                ).json()
        tokens = [token_hash(item.cookies[guest_cookie]) for item in (empty, full)]
        with Session(database_engine()) as db, db.begin():
            guests = select(GuestSession.token_hash).where(
                GuestSession.token_hash.in_(tokens)
            )
            prune(db, date(2000, 1, 1))
            assert set(db.scalars(guests)) == set(tokens)
            for guest in db.scalars(
                select(GuestSession).where(GuestSession.token_hash.in_(tokens))
            ):
                guest.expires_at = database_time(db) - timedelta(hours=1)
            db.flush()
            prune(db, date(2000, 1, 1))
            # A cart with goods in it stays, as before.
            assert list(db.scalars(guests)) == [tokens[1]]


def test_daily_purge_keeps_guests_with_a_visit_or_an_order(stores: list[int]) -> None:
    day = open_days(stores[0], 1)[0]
    with visitor(uuid4().hex) as client:
        assert book(client, stores[0], at(day, 0)).status_code == 201
        visit = token_hash(client.cookies[guest_cookie])
    with Session(database_engine()) as db, db.begin():
        ended = database_time(db) - timedelta(hours=1)
        guests = {
            name: GuestSession(token_hash=token_hash(uuid4().hex), expires_at=ended)
            for name in ("ordered", "gone", "planned")
        }
        user = User(email=f"{uuid4().hex}@example.test")
        db.add_all([*guests.values(), user])
        db.flush()
        user_id = user.id
        ids = {name: guest.id for name, guest in guests.items()}
        # Only a workshop visit in the cart: goods are not what makes a cart worth keeping.
        checkout = Checkout(guest_id=ids["planned"])
        db.add(checkout)
        db.flush()
        db.add(Cart(checkout_id=checkout.id))
        db.flush()
        db.add(
            CartService(
                id=uuid4(),
                checkout_id=checkout.id,
                service_code="quick-check",
                store_id=stores[0],
                starts_at=datetime.fromisoformat(at(day, 4)),
            )
        )
        turns = [
            AssistantTurn(
                at=ended - timedelta(days=days),
                mode="model",
                tools=[],
                stops=[],
                milliseconds=1,
                nanodollars=1,
            )
            for days in (89, 90)
        ]
        db.add_all(turns)
        db.flush()
        turn_ids = [turn.id for turn in turns]
    order_id = past_order(user_id)
    with Session(database_engine()) as db, db.begin():
        # The cart moved to the account, the order kept the name of the guest.
        db.get_one(Order, order_id).principal = ids["ordered"]
        booked = db.scalars(
            select(GuestSession).where(GuestSession.token_hash == visit)
        ).one()
        booked.expires_at = ended
        db.flush()
        prune(db, date(2000, 1, 1))
        db.expire_all()
        kept = {name for name, key in ids.items() if db.get(GuestSession, key)}
        assert kept == {"ordered", "planned"}
        assert db.get(GuestSession, booked.id) is not None
        # The month report of the administrator needs the turns of ninety days.
        found = [db.get(AssistantTurn, turn) is not None for turn in turn_ids]
        assert found == [True, False]


def test_refused_requests_never_repeat_what_the_customer_sent(
    stores: list[int],
) -> None:
    with visitor(uuid4().hex) as client:
        order = client.post(
            "/api/orders",
            headers={"Idempotency-Key": uuid4().hex},
            json={
                "email": "secret at mail.test",
                "name": ["Secret Name"],
                "phone": "0909123456" * 5,
            },
        )
        quote = client.post(
            "/api/quotes",
            json={"delivery_address": "12 Secret Street", "locale": "vi"},
        )
        # Already covered before this rule held for every path.
        login = client.post("/api/auth/login", json={"email": ["secret@mail.test"]})
    for response in (order, quote, login):
        assert response.status_code == 422
        for sent in ("secret", "Secret", "0909123456"):
            assert sent not in response.text
        assert all(
            set(issue) == {"type", "loc", "msg"} for issue in response.json()["detail"]
        )
