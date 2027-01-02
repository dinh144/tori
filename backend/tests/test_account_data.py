from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import test_abuse_limits
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_account_security import FixedClock, mails
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import headers, origin, pay_request, set_price, staff_login
from test_rewards import past_order

from tori.db import database_engine
from tori.main import app
from tori.models import (
    AssistantPreference,
    AssistantTurn,
    Brand,
    Checkout,
    Favourite,
    FrameSerial,
    Identity,
    Inventory,
    KnowledgeGap,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Quote,
    ReturnPhoto,
    RewardAccount,
    RewardEntry,
    Setup,
    SetupItem,
    SupportMessage,
    SupportThread,
    Transfer,
    User,
    Variant,
    WarrantyRequest,
)
from tori.models import Session as LoginSession
from tori.orders import close_without_capture, decide_capture
from tori.rates import database_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
# Cash on delivery is for parts only.
accessory = pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
export_url = "/api/me/export"
internal = "Internal note for the shop only"


def visitor(name: str) -> TestClient:
    return TestClient(app, base_url=origin, client=(name, 5000), headers=headers)


@dataclass
class Shop:
    admin: TestClient
    staff: TestClient
    admin_id: UUID
    staff_id: UUID
    sku: str
    stores: list[int]


@dataclass
class Person:
    """Everything a customer can leave behind. Each personal text holds the mark."""

    client: TestClient
    mark: str
    id: UUID
    closed_order: UUID
    order: UUID
    review: str
    claim: str
    thread: str
    booking: str

    @property
    def email(self) -> str:
        return f"{self.mark}@example.test"


@pytest.fixture
def shop(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Shop]:
    _, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == sku)
        ):
            stock.on_hand = 5
    with visitor(f"admin-{sku}") as admin, visitor(f"staff-{sku}") as staff:
        yield Shop(
            admin,
            staff,
            staff_login(admin, None),
            staff_login(staff, stores[0]),
            sku,
            stores,
        )
    # Other files expect to find an empty mail queue, and roll the schema back.
    mails("")
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(Favourite))


def signed_in_ago(email: str, minutes: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(LoginSession)
            .where(LoginSession.user_id.in_(select(User.id).where(User.email == email)))
            .values(proved_at=func.clock_timestamp() - timedelta(minutes=minutes))
        )


def place(buyer: TestClient, shop: Shop, mark: str, method: str | None) -> UUID:
    terms = {"payment_method": method} if method else {}
    body: dict[str, Any] = {
        **pay_request(
            buyer,
            shop.sku,
            1,
            delivery_locality=shop.sku,
            delivery_address=f"12 Hidden Street {mark}",
            **terms,
        ),
        **terms,
        "email": f"{mark}@example.test",
        "name": f"Nguyen {mark}",
    }
    # A cash order takes nothing but a number; the text of a card order carries the mark.
    if method is None:
        body["phone"] = f"0901 {mark}"[:40]
    placed = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    return UUID(placed.json()["order_id"])


def customer_life(shop: Shop) -> Person:
    mark = f"pii-{uuid4().hex[:24]}"
    buyer = visitor(uuid4().hex)
    sign_in(buyer, email=f"{mark}@example.test")

    closed_order = place(buyer, shop, mark, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, closed_order)
    order = place(buyer, shop, mark, "cash_delivery")
    detail = buyer.get(f"/api/orders/{order}").json()
    desk = f"/api/admin/orders/{order}"
    shipment = f"{desk}/shipments/{detail['shipments'][0]['id']}"
    sent = shop.staff.post(f"{shipment}/dispatch", json={"tracking": f"VN {mark}"})
    assert sent.status_code == 200, sent.text
    paid = shop.staff.post(
        f"{shipment}/cash",
        headers=cash_headers("collect"),
        json={"action": "collect", "amount_minor": detail["total_minor"]},
    )
    assert paid.status_code == 200, paid.text

    detail = buyer.get(f"/api/orders/{order}").json()
    claimed = buyer.post(
        f"/api/orders/{order}/returns",
        headers=cash_headers("return"),
        json={
            "unit_ids": [detail["units"][0]["id"]],
            "reason": f"Call {mark} about it",
            "revision": detail["revision"],
        },
    )
    assert claimed.status_code == 201, claimed.text
    claim = claimed.json()["claim_ids"][0]
    rejected = shop.admin.post(
        f"{desk}/returns/{claim}",
        headers=cash_headers("reject"),
        json={"action": "reject", "reason": f"{internal}: {mark}"},
    )
    assert rejected.status_code == 200, rejected.text

    assert buyer.put(f"/api/me/favourites/{shop.sku}").status_code == 204

    review = f"Rides well {uuid4().hex}"
    reviewed = buyer.post(
        f"/api/products/{shop.sku}/reviews",
        json={
            "line_id": detail["lines"][0]["id"],
            "rating": 5,
            "body": review,
            "display_name": "Reviewer name",
        },
    )
    assert reviewed.status_code == 201, reviewed.text

    asked = buyer.post(
        "/api/support/threads",
        json={"client_id": str(uuid4()), "body": f"I am {mark}"},
    )
    assert asked.status_code == 200, asked.text
    thread = asked.json()["id"]
    threads = f"/api/support/threads/{thread}"
    assert shop.staff.post(f"{threads}/claim").status_code == 200
    answer = {"client_id": str(uuid4()), "body": f"Hello {mark}, we can help"}
    replied = shop.staff.post(f"{threads}/messages", json=answer)
    assert replied.status_code == 200, replied.text
    assert buyer.post(f"{threads}/close").status_code == 200

    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        buyer, shop.stores[0], test_abuse_limits.at(day, 0), f"zalo-{mark}@example.test"
    )
    assert booked.status_code == 201, booked.text
    booking = booked.json()["id"]
    cancelled = buyer.post(
        f"/api/bookings/{booking}/cancel",
        json={"revision": 1, "reason": f"{mark} is ill"},
    )
    assert cancelled.status_code == 200, cancelled.text

    with Session(database_engine()) as db, db.begin():
        user = db.scalar(select(User).where(User.email == f"{mark}@example.test"))
        assert user is not None
        user_id = user.id
        now = database_time(db)
        db.add_all(
            [
                Identity(provider="google", subject=f"google-{mark}", user_id=user_id),
                RewardAccount(user_id=user_id),
                AssistantPreference(user_id=user_id, height_cm=172),
                setup := Setup(
                    user_id=user_id, request_key=uuid4(), request_digest="test"
                ),
                turn := AssistantTurn(
                    id=uuid4(),
                    mode="fallback",
                    tools=[],
                    stops=[],
                    milliseconds=1,
                    nanodollars=0,
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                KnowledgeGap(
                    turn_id=turn.id,
                    user_id=user_id,
                    question=f"Do you wrap gifts for {mark}?",
                    before=f"This is {mark}",
                    answer="Tori has not published that.",
                    reason="unknown",
                ),
                # One sent with the request, one left behind.
                *(
                    ReturnPhoto(
                        order_id=order,
                        claim_id=claim_id,
                        owner_id=user_id,
                        created_at=now,
                        content=b"photo",
                    )
                    for claim_id in (UUID(claim), None)
                ),
                ReturnPhoto(
                    review_id=UUID(reviewed.json()["id"]),
                    owner_id=user_id,
                    created_at=now,
                    content=b"review",
                ),
                ReturnPhoto(
                    thread_id=UUID(thread),
                    message_seq=1,
                    owner_id=user_id,
                    created_at=now,
                    content=b"chat",
                ),
                SetupItem(
                    setup_id=setup.id,
                    position=0,
                    selection={"sku": shop.sku, "mode": "bike", "quantity": 1},
                ),
                RewardEntry(
                    key=f"earn:{order}",
                    order_id=order,
                    user_id=user_id,
                    kind="earn",
                    points=700,
                    usable_at=now - timedelta(days=1),
                    expires_at=now + timedelta(days=300),
                ),
            ]
        )
    return Person(
        buyer, mark, user_id, closed_order, order, review, claim, thread, booking
    )


def warranty_life(shop: Shop, person: Person) -> str:
    """A refused claim with words from both sides, and the frame serial staff read."""
    serial = f"TR-{uuid4().hex[:12].upper()}"
    with Session(database_engine()) as db, db.begin():
        unit = db.scalars(
            select(OrderUnit.id)
            .join(OrderLine)
            .where(OrderLine.order_id == person.order)
        ).first()
        assert unit is not None
        now = database_time(db)
        claim = WarrantyRequest(
            order_id=person.order,
            unit_id=unit,
            status="refused",
            fault=f"Creaks, call {person.mark}",
            note=f"Not covered, sorry {person.mark}",
            requested_at=now,
            updated_at=now,
        )
        db.add_all(
            [
                claim,
                FrameSerial(
                    unit_id=unit,
                    brand="Tori",
                    serial=serial,
                    actor_id=shop.staff_id,
                    store_id=shop.stores[0],
                ),
            ]
        )
        db.flush()
        db.add(
            ReturnPhoto(
                order_id=person.order,
                warranty_id=claim.id,
                owner_id=person.id,
                created_at=now,
                content=b"fault",
            )
        )
        db.add_all(
            OrderHistory(
                order_id=person.order,
                operation=f"warranty:{claim.id}:{step}",
                actor_id=actor,
                recorded_at=now,
                details=details,
            )
            for step, actor, details in (
                ("requested", person.id, None),
                ("refused", shop.staff_id, {"note": claim.note}),
            )
        )
    return serial


@accessory
def test_export_holds_the_customers_own_data_and_nothing_else(shop: Shop) -> None:
    other = customer_life(shop)
    person = customer_life(shop)
    warranty_life(shop, other)
    serial = warranty_life(shop, person)
    response = person.client.post(export_url)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Content-Type"] == "application/json"
    assert response.headers["Content-Disposition"] == (
        'attachment; filename="tori-data.json"'
    )
    data = response.json()

    assert set(data) == {
        "exported_at",
        "profile",
        "staff_invitations",
        "addresses",
        "address_book",
        "stock_alerts",
        "orders",
        "bookings",
        "reviews",
        "support",
        "points",
        "setups",
        "trade_ins",
        "votes",
        "builds",
        "favourites",
        "notices",
        "rides",
        "assistant_questions",
        "assistant_memory",
        "questions_and_comments",
        "reports",
    }
    assert data["profile"]["email"] == person.email
    assert data["profile"]["sign_in_with"] == ["password", "google"]
    assert data["profile"]["personal_home"] is False
    assert data["assistant_memory"] == {"height_cm": 172, "budget_vnd": None}
    address = f"12 Hidden Street {person.mark}"
    assert data["addresses"] == [{"locality": shop.sku, "address": address}]

    orders = {order["id"]: order for order in data["orders"]}
    assert set(orders) == {str(person.order), str(person.closed_order)}
    order = orders[str(person.order)]
    assert order["contact"]["name"] == f"Nguyen {person.mark}"
    assert order["delivery_address"] == address
    assert order["payment"] == {
        "method": "cash_delivery",
        "state": "cash_received",
        "expected_minor": 300_000,
    }
    assert [line["sku"] for line in order["lines"]] == [shop.sku]
    [shipment] = order["shipments"]
    assert (shipment["status"], shipment["tracking"]) == (
        "delivered",
        f"VN {person.mark}",
    )
    [claim] = order["returns"]
    assert claim["reason"] == f"Call {person.mark} about it"
    assert claim["status"] == "rejected"
    [photo] = claim["photos"]
    assert person.client.get(photo).content == b"photo"
    assert claim["exchange_sku"] is None
    [warranty] = order["warranties"]
    assert (warranty["status"], warranty["fault"], warranty["note"]) == (
        "refused",
        f"Creaks, call {person.mark}",
        f"Not covered, sorry {person.mark}",
    )
    assert warranty["item"] == order["lines"][0]["name"]
    [fault] = warranty["photos"]
    assert person.client.get(fault).content == b"fault"
    assert order["frame_serials"] == [
        {"item": warranty["item"], "brand": "Tori", "serial": serial}
    ]

    [booking] = data["bookings"]
    assert booking["id"] == person.booking
    assert booking["contact"] == f"zalo-{person.mark}@example.test"
    [review] = data["reviews"]
    assert (review["rating"], review["body"]) == (5, person.review)
    assert (review["display_name"], review["hidden"]) == ("Reviewer name", False)
    [thread] = data["support"]
    assert [(row["from"], row["body"]) for row in thread["messages"]] == [
        ("you", f"I am {person.mark}"),
        ("shop", f"Hello {person.mark}, we can help"),
    ]
    assert data["points"]["balance"] == 700
    assert [row["points"] for row in data["points"]["entries"]] == [700]
    [setup] = data["setups"]
    assert setup["items"] == [{"sku": shop.sku, "mode": "bike", "quantity": 1}]
    [favourite] = data["favourites"]
    assert favourite["product"] == shop.sku
    # The dispatched parcel, and every notice is theirs.
    assert {"order_shipped", "support_reply"} <= {
        row["kind"] for row in data["notices"]
    }
    [asked] = data["assistant_questions"]
    assert asked.pop("asked_at")
    assert asked == {
        "question": f"Do you wrap gifts for {person.mark}?",
        "question_before": f"This is {person.mark}",
        "answer": "Tori has not published that.",
    }

    text = response.text
    for foreign in (
        other.mark,
        other.review,
        str(other.id),
        str(shop.admin_id),
        str(shop.staff_id),
        internal,
        "password_hash",
        "$argon2",
    ):
        assert foreign not in text


@accessory
def test_export_names_the_brand_of_a_frame_not_its_code(shop: Shop) -> None:
    person = customer_life(shop)
    serial = warranty_life(shop, person)
    code = f"b-{uuid4().hex}"
    with Session(database_engine()) as db, db.begin():
        db.add(Brand(code=code, name=f"Maker {code}"))
        # A product that staff added has only a code, and the serial is kept under it.
        old = db.scalars(select(FrameSerial).filter_by(serial=serial)).one()
        old.holds = False
        db.flush()
        db.add(
            FrameSerial(
                unit_id=old.unit_id,
                brand=code,
                serial=serial,
                actor_id=old.actor_id,
                store_id=old.store_id,
            )
        )
    data = person.client.post(export_url).json()
    [frame] = [frame for order in data["orders"] for frame in order["frame_serials"]]
    assert (frame["brand"], frame["serial"]) == (f"Maker {code}", serial)


@accessory
def test_export_leaves_out_what_a_guest_did_in_the_same_browser(shop: Shop) -> None:
    """The guest cookie outlives a sign-in, and the cart moves to the account."""
    guest, member = f"pii-{uuid4().hex[:24]}", f"pii-{uuid4().hex[:24]}"
    browser = visitor(uuid4().hex)

    def price(mark: str) -> None:
        terms: dict[str, Any] = {
            "delivery_locality": shop.sku,
            "delivery_address": f"12 Hidden Street {mark}",
        }
        pay_request(browser, shop.sku, 1, **terms)

    order = place(browser, shop, guest, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order)
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        browser, shop.stores[0], test_abuse_limits.at(day, 0), f"{guest}@example.test"
    )
    assert booked.status_code == 201, booked.text
    price(guest)
    sign_in(browser)
    price(member)
    with Session(database_engine()) as db:
        prices = select(func.count()).select_from(Quote).join(Checkout)
        moved = Quote.snapshot["request"]["delivery_address"].astext.contains(guest)
        # The prices the guest asked for now hang on the member's own checkout.
        assert db.scalar(prices.where(moved, Checkout.user_id.is_not(None))) == 2

    response = browser.post(export_url)
    assert response.status_code == 200, response.text
    data = response.json()
    assert guest not in response.text
    assert [row["address"] for row in data["addresses"]] == [
        f"12 Hidden Street {member}"
    ]
    assert data["orders"] == data["bookings"] == []


@accessory
def test_export_holds_what_a_guest_did_under_the_proven_address(shop: Shop) -> None:
    """The same rule as deletion: what would be erased can be read first."""
    mine, other = (f"pii-{uuid4().hex[:24]}" for _ in range(2))
    client, member = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(client, email=f"{mine}@EXAMPLE.test")
    sign_in(member)
    order = place(visitor(uuid4().hex), shop, mine, None)
    theirs_order = place(visitor(uuid4().hex), shop, other, None)
    # Typed with the same address, but added to another account: theirs now.
    claimed = place(visitor(uuid4().hex), shop, mine, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, claimed)
        owner = db.scalars(select(User.id).where(User.role == "admin").limit(1)).one()
        db.add(OrderClaim(order_id=claimed, user_id=owner))
    photos = {}
    with Session(database_engine()) as db, db.begin():
        for order_id, mark in ((order, mine), (theirs_order, other), (claimed, other)):
            thread = SupportThread(order_id=order_id, first_id=uuid4(), closed=True)
            photo = ReturnPhoto(
                order_id=order_id,
                owner_id=uuid4(),
                created_at=database_time(db),
                content=b"photo",
            )
            db.add_all([thread, photo])
            db.flush()
            db.add(
                SupportMessage(
                    thread_id=thread.id,
                    seq=1,
                    sender_id=uuid4(),
                    staff=False,
                    client_id=uuid4(),
                    body=f"About the order {mark}",
                )
            )
            photos[order_id] = f"/api/orders/{order_id}/return-photos/{photo.id}"
    visits = []
    days = test_abuse_limits.open_days(shop.stores[0], 3)
    for day, buyer, contact in zip(
        days,
        (visitor(uuid4().hex), visitor(uuid4().hex), member),
        (email.lower(), f"{other}@example.test", email),
        strict=True,
    ):
        booked = test_abuse_limits.book(
            buyer, shop.stores[0], test_abuse_limits.at(day, 0), contact
        )
        assert booked.status_code == 201, booked.text
        visits.append(booked.json()["id"])

    response = client.post(export_url)
    assert response.status_code == 200, response.text
    data = response.json()
    assert [row["id"] for row in data["orders"]] == [str(order)]
    assert [row["address"] for row in data["addresses"]] == [f"12 Hidden Street {mine}"]
    # The guest's visit only: not another guest's, not one another account booked.
    [visit] = data["bookings"]
    assert (visit["id"], visit["contact"]) == (visits[0], email.lower())
    [theirs] = member.post(export_url).json()["bookings"]
    assert theirs["id"] == visits[2] and set(theirs) == set(visit)
    assert other not in response.text
    [thread] = data["support"]
    assert [row["body"] for row in thread["messages"]] == [f"About the order {mine}"]
    assert client.get(photos[order]).content == b"photo"
    for foreign in (photos[theirs_order], photos[claimed]):
        assert client.get(foreign).status_code == 404
    assert member.get(photos[order]).status_code == 404


@accessory
def test_guest_data_needs_a_recent_sign_in(shop: Shop) -> None:
    """A session left open reads no export and no photo of a guest order."""
    mark = f"pii-{uuid4().hex[:24]}"
    client = visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@example.test")
    own, guest = (
        place(client, shop, mark, None),
        place(visitor(uuid4().hex), shop, mark, None),
    )
    links = {}
    with Session(database_engine()) as db, db.begin():
        for order_id in (own, guest):
            photo = ReturnPhoto(
                order_id=order_id,
                owner_id=uuid4(),
                created_at=database_time(db),
                content=b"photo",
            )
            db.add(photo)
            db.flush()
            links[order_id] = f"/api/orders/{order_id}/return-photos/{photo.id}"
    signed_in_ago(email, 16)
    for late in (client.post(export_url), client.get(links[guest])):
        assert late.status_code == 401
        assert late.json()["detail"] == {"code": "recent_sign_in_required"}
    # What the account owns itself stays as open as its order page.
    assert client.get(links[own]).content == b"photo"
    signed_in_ago(email, 14)
    assert client.get(links[guest]).content == b"photo"
    response = client.post(export_url)
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()["orders"]} == {str(own), str(guest)}


@accessory
def test_export_links_nothing_to_an_unproven_address(shop: Shop) -> None:
    mark = f"pii-{uuid4().hex[:24]}"
    client = visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@example.test", verified=False)
    order = place(visitor(uuid4().hex), shop, mark, None)
    with Session(database_engine()) as db, db.begin():
        photo = ReturnPhoto(
            order_id=order,
            owner_id=uuid4(),
            created_at=database_time(db),
            content=b"photo",
        )
        db.add(photo)
        db.flush()
        link = f"/api/orders/{order}/return-photos/{photo.id}"
    assert client.get(link).status_code == 404
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        visitor(uuid4().hex), shop.stores[0], test_abuse_limits.at(day, 0), email
    )
    assert booked.status_code == 201, booked.text

    response = client.post(export_url)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["orders"] == data["bookings"] == data["addresses"] == []


def test_export_of_a_new_account_is_empty_but_complete(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client = checkout_data[0]
    email = sign_in(client)
    data = client.post(export_url, headers=headers).json()
    assert data["profile"]["email"] == email
    assert [data[name] for name in ("addresses", "orders", "support")] == [[], [], []]
    assert data["points"] == {
        "balance": 0,
        "entries": [],
        "offers": {"enabled": False, "taken": [], "quoted": []},
    }


def test_profile_is_private_and_exported(shop: Shop) -> None:
    url = "/api/me/profile"
    owner, neighbour, guest = (visitor(uuid4().hex) for _ in range(3))
    for client in (owner, neighbour):
        sign_in(client)
    details = {"name": "Nguyễn Hà", "phone": "+84 901 234 567"}
    saved = owner.put(url, json={key: f" {value} " for key, value in details.items()})
    assert saved.status_code == 204, saved.text
    assert saved.headers["Cache-Control"] == "no-store"
    for client, expected in ((owner, details), (neighbour, dict.fromkeys(details))):
        profile = client.get("/api/me").json()
        exported = client.post(export_url).json()["profile"]
        assert {key: profile[key] for key in details} == expected
        assert {key: exported[key] for key in details} == expected

    for client in (guest, shop.admin, shop.staff):
        assert client.put(url, json=details).status_code == 401
    assert guest.get("/api/me").status_code == 401
    assert guest.post(export_url).status_code == 401
    assert (
        owner.put(
            url, json=details, headers={"Origin": "https://elsewhere.test"}
        ).status_code
        == 403
    )
    assert (
        neighbour.put(
            url, json={**details, "email": owner.get("/api/me").json()["email"]}
        ).status_code
        == 422
    )
    assert all(neighbour.get("/api/me").json()[key] is None for key in details)

    bad_phone = "0901234567, 0912345678"
    refused = owner.put(url, json={"name": "Changed", "phone": bad_phone})
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"] == ["body", "phone"]
    assert bad_phone not in refused.text
    assert {key: owner.get("/api/me").json()[key] for key in details} == details


def test_claimed_guest_order_belongs_to_the_account_that_claimed_it(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    first, second = visitor(uuid4().hex), visitor(uuid4().hex)
    ids = []
    for client in (first, second):
        email = sign_in(client)
        with Session(database_engine()) as db:
            ids.append(db.scalars(select(User.id).where(User.email == email)).one())
    order = past_order(ids[0])
    with Session(database_engine()) as db, db.begin():
        db.add(OrderClaim(order_id=order, user_id=ids[1]))
    assert first.post(export_url).json()["orders"] == []
    [claimed] = second.post(export_url).json()["orders"]
    assert claimed["id"] == str(order)


@accessory
def test_export_is_for_signed_in_customers_and_limited(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.account_security.datetime", FixedClock)
    assert visitor(uuid4().hex).post(export_url).status_code == 401
    for operator in (shop.admin, shop.staff):
        assert operator.post(export_url).status_code == 401
    client = visitor(uuid4().hex)
    sign_in(client)
    foreign = {"Origin": "https://elsewhere.test"}
    assert client.post(export_url, headers=foreign).status_code == 403
    assert client.get(export_url).status_code == 405
    codes = [client.post(export_url).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    refused = client.post(export_url)
    assert 0 < int(refused.headers["Retry-After"]) <= 1800
    # The limit belongs to the account, not to a shared address.
    neighbour = visitor(uuid4().hex)
    sign_in(neighbour)
    assert neighbour.post(export_url).status_code == 200


def test_orders_saved_before_the_rate_had_its_value_stay_open(shop: Shop) -> None:
    """The release before `vnd_per_usd` saved the cart's rate without it."""
    saved = {"source": "ExchangeRate-API", "effective_on": "2026-12-01"}
    here, there = shop.stores
    buyer, account, guest = (visitor(uuid4().hex) for _ in range(3))
    email = sign_in(account)

    def order(local: bool) -> UUID:
        slot = {"pickup_slot_id": test_checkout.pickup_slot(here)} if local else {}
        body = pay_request(buyer, shop.sku, 1, pickup_store_id=here, **slot)
        with Session(database_engine()) as db, db.begin():
            quote = db.get_one(Quote, UUID(str(body["quote_id"])))
            cart = {**quote.snapshot["cart"], "usd_rate": saved}
            quote.snapshot = {**quote.snapshot, "cart": cart}
        placed = buyer.post(
            "/api/orders",
            headers=cash_headers(uuid4().hex),
            json={**body, "email": email},
        )
        assert placed.status_code == 201, placed.text
        order_id = UUID(placed.json()["order_id"])
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(Order, order_id)
            assert row.snapshot["cart"]["usd_rate"] == saved
            intent, total = f"old-{order_id}", row.total_minor
            assert decide_capture(db, order_id, intent, total, row.currency) == "sale"
        return order_id

    order(local=True)
    # Goods from the other store: the customer picks a time once they have arrived.
    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == shop.sku)
        ):
            stock.on_hand = 5 if stock.store_id == there else stock.held
    moved = order(local=False)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Transfer).where(Transfer.order_id == moved).values(status="arrived")
        )

    path = f"/api/orders/{moved}"
    opened = buyer.get(path)
    assert opened.status_code == 200, opened.text
    assert opened.json()["can_book"] and opened.json()["pickup_earliest_at"]
    desk = shop.staff.get(f"/api/admin/orders/{moved}")
    assert desk.status_code == 200, desk.text
    export = account.post(export_url)
    assert export.status_code == 200, export.text
    assert str(moved) in {row["id"] for row in export.json()["orders"]}

    asked = guest.post(
        "/api/order-access", json={"email": email, "order_id": str(moved)}
    )
    assert asked.status_code == 202, asked.text
    [link] = [mail.link for mail in mails(email) if mail.purpose == "access"]
    token = parse_qs(urlsplit(link).fragment)["token"][0]
    assert guest.post("/api/order-access/redeem", json={"token": token}).is_success
    by_link = guest.get(path)
    assert by_link.status_code == 200, by_link.text
    booked = guest.post(
        f"{path}/appointments",
        json={
            "slot_id": test_checkout.pickup_slot(here),
            "revision": by_link.json()["revision"],
        },
    )
    assert booked.status_code == 200, booked.text
