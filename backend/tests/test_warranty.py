import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
import test_size_exchange
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_checkout import (
    audit_mark,
    create_paid_split_delivery,
    headers,
    origin,
    staff_login,
)
from test_size_exchange import act, add_size, asked, bought, done

from tori.account_deletion import erase, lock_history
from tori.admin_audit import reasons
from tori.auth import passwords
from tori.catalogue import BikeDetail
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Bike,
    Brand,
    FrameSerial,
    HandoverEvent,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    Product,
    ProductFinish,
    ReturnClaim,
    Shipment,
    User,
    Variant,
)
from tori.real_catalogue import KINDS
from tori.warranty import ends_on
from tori.warranty_terms import find_terms, records

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
large = test_size_exchange.large
Shop = test_size_exchange.Shop
official_hosts = {
    "Giant": {"giant.vn", "www.giant-bicycles.com"},
    "Liv": {"www.liv-cycling.com"},
    "Trek": {"www.trekbikes.com"},
    "Bontrager": {"www.trekbikes.com"},
    "Specialized": {"www.specialized.com"},
    "Canyon": {"www.canyon.com"},
    "Brompton": {"global.brompton.com"},
    "Bell": {"www.bellhelmets.com"},
    "CamelBak": {"www.camelbak.com"},
    "Fizik": {"www.fizik.com"},
    "Maxxis": {"www.maxxis.com"},
    "Shimano": {"bike.shimano.com"},
    "SRAM": {"www.sram.com"},
    "Wahoo": {"www.wahoofitness.com"},
}


def set_brand(sku: str, brand: str) -> None:
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(select(Product).where(Product.slug == sku))
        assert product
        product.provenance = {"brand": brand}


def order_units(order_id: UUID) -> list[OrderUnit]:
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(OrderUnit)
                .join(OrderLine)
                .where(OrderLine.order_id == order_id)
                .order_by(OrderUnit.source_store_id)
            )
        )


def deliver(shipment_id: UUID | None, when: datetime) -> None:
    with Session(database_engine()) as db, db.begin():
        shipment = db.get(Shipment, shipment_id)
        assert shipment
        shipment.status = "delivered"
        shipment.shipped_at = shipment.delivered_at = when


def test_every_term_names_an_official_page_and_only_known_gaps_remain() -> None:
    for row in records():
        assert urlsplit(row.source_url).hostname in official_hosts[row.brand]
        assert urlsplit(row.source_url).scheme == "https"
        assert row.read_on >= date(2026, 12, 23)
    catalogue = json.loads(
        (Path(__file__).parents[1] / "data" / "catalogue-real.json").read_text()
    )
    slugs = {item["id"] for item in catalogue}
    kinds = {KINDS[item["department"]] for item in catalogue}
    pairs = {f"{KINDS[item['department']]}/{item['category']}" for item in catalogue}
    for row in records():
        assert set(row.covers) <= slugs | kinds | pairs
    assert {
        item["id"]
        for item in catalogue
        if not find_terms(
            item["brand"], KINDS[item["department"]], item["category"], item["id"]
        )
    } == {
        "castelli-entrata-2-bibshort",
        "fizik-tempo-powerstrap-r5",
        "jett-alloy-rear-kickstand",
        "jett-alloy-rear-rack",
        "jett-gear-cable",
        "jett-handlebar-phone-holder",
        "jett-rear-40mm-2-bolt-kickstand",
        "jett-road-brake-cable",
        "jett-triple-compound-72mm-brake-pads",
        "muc-off-bio-drivetrain-cleaner-500ml",
        "muc-off-wet-weather-lube-50ml",
        "rapha-mens-core-lightweight-jersey",
        "rapha-womens-core-bib-shorts",
        "sahoo-12-in-1-multi-tool",
        "sahoo-le-saddle-bag",
        "schwalbe-tube-19l",
        "sram-hrd-disc-brake-pads",
        "thule-yepp-2-maxi-frame-mount",
        "thule-yepp-2-maxi-rack-mount",
        "topeak-cagemount",
        "tubolito-tubo-road-700c",
    }


def test_warranty_end_follows_the_calendar_and_is_never_guessed() -> None:
    late = datetime.fromisoformat("2026-08-30T18:30:00+00:00")  # 31 August in Vietnam
    assert ends_on(late, 6) == date(2027, 2, 28)
    assert ends_on(late, 60) == date(2031, 8, 31)
    assert ends_on(late, "lifetime") is None
    assert ends_on(None, 24) is None


def test_product_shows_brand_terms_or_says_none(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, _ = checkout_data
    path = f"/api/products/{sku}/warranty"
    assert client.get(path).json() == []
    set_brand(sku, "Sahoo")
    assert client.get(path).json() == []
    set_brand(sku, "Giant")
    terms = client.get(path).json()
    assert {term["part"]["en"]: term["term"] for term in terms}["Frame"] == 60
    assert (terms[0]["source_url"], terms[0]["read_on"]) == (
        "https://giant.vn/bao-hanh",
        "2026-12-23",
    )
    # A product that staff added has its brand from the shop's list only.
    with Session(database_engine()) as db, db.begin():
        db.execute(
            insert(Brand).values(code="giant", name="Giant").on_conflict_do_nothing()
        )
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        product.provenance = {}
        product.brand_code = db.scalars(
            select(Brand.code).where(Brand.name == "Giant")
        ).one()
    assert client.get(path).json() == terms
    # The shop is the dealer, so a term never sends the buyer to look for one.
    assert not any("authorised" in row.condition.en for row in records() if row.vietnam)
    assert all(
        term["condition"]["vi"] and term["source_url"] and term["read_on"]
        for term in terms
    )
    assert client.get(f"/api/products/{uuid4().hex}/warranty").status_code == 404
    # The assistant and the Android app read BikeDetail, so the terms stay out of it.
    assert not {"warranty", "warranties"} & BikeDetail.model_fields.keys()


@pytest.mark.parametrize(
    ("code", "name", "other", "other_name"),
    [("giant", "Giant", "trek", "Trek"), ("jett", "Jett", "giant", "Giant")],
)
def test_a_renamed_brand_keeps_its_terms_and_frame_numbers(
    shop: Shop, code: str, name: str, other: str, other_name: str
) -> None:
    """Giant and Trek have published terms, Jett has none."""
    buyer, admin, sku, _ = shop
    path = f"/api/products/{sku}/warranty"
    with Session(database_engine()) as db, db.begin():
        db.execute(
            insert(Brand)
            .values([{"code": code, "name": name}, {"code": other, "name": other_name}])
            .on_conflict_do_nothing()
        )

    def list_under(brand: str) -> None:
        with Session(database_engine()) as db, db.begin():
            product = db.scalars(select(Product).where(Product.slug == sku)).one()
            product.provenance, product.brand_code = {}, brand

    def rename(brand: str, to: str) -> None:
        rows = admin.get("/api/admin/brands").json()
        (revision,) = [row["revision"] for row in rows if row["code"] == brand]
        result = admin.patch(
            f"/api/admin/brands/{brand}",
            headers=headers,
            json={"name": to, "revision": revision},
        )
        assert result.status_code == 200, result.text

    list_under(code)
    terms = buyer.get(path).json()
    assert bool(terms) == (code == "giant")
    first = bought(shop)
    (unit,) = order_units(first)
    serial = uuid4().hex[:12].upper()
    assert put_serial(admin, unit, first, serial=serial)[0] == 200

    def check() -> None:
        """What the page shows, a new order saves and the frame number allows."""
        assert buyer.get(path).json() == terms
        order_id = bought(shop)
        with Session(database_engine()) as db:
            assert db.get_one(Order, order_id).snapshot["warranties"] == {sku: terms}
        (sold,) = order_units(order_id)
        assert put_serial(admin, sold, order_id, serial=serial) == (409, "serial_taken")
        # The first bike still has the brand it was sold with.
        assert put_serial(admin, unit, first, serial=serial)[0] == 200

    try:
        rename(code, f"{name} Bicycles")
        check()
        rename(code, name)
        check()
        rename(code, "Between two names")
        rename(other, name)
        rename(code, other_name)
        check()
        # The other brand did not take anything over with the name.
        list_under(other)
        assert buyer.get(path).json() != terms
        order_id = bought(shop)
        (sold,) = order_units(order_id)
        assert put_serial(admin, sold, order_id, serial=serial)[0] == 200
    finally:
        # Other tests look brands up by name.
        rename(code, "Between two names")
        rename(other, other_name)
        rename(code, name)


def test_order_keeps_the_terms_it_was_placed_with(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    client = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    set_brand(sku, "Trek")
    order_id = create_paid_split_delivery(client, sku, stores)
    set_brand(sku, "Giant")
    path = f"/api/orders/{order_id}/warranty"
    first, second = order_units(order_id)
    received = datetime.fromisoformat("2026-12-20T03:00:00+00:00")
    deliver(first.shipment_id, received)
    response = client.get(path)
    assert response.headers["cache-control"] == "no-store"
    units = {UUID(unit["unit_id"]): unit for unit in response.json()}
    assert units.keys() == {first.id, second.id}
    terms = {term["part"]["en"]: term for term in units[first.id]["terms"]}
    assert units[first.id]["saved_with_order"]
    assert terms["Frame and rigid fork"]["term"] == "lifetime"
    assert terms["Frame and rigid fork"]["ends_on"] is None
    parts = "Trek and Bontrager parts, paint and decals"
    # Trek counts from the purchase: a card is paid when the order is placed.
    with Session(database_engine()) as db:
        placed = datetime.fromisoformat(
            db.get_one(Order, order_id).snapshot["reserved_at"]
        )
    assert terms[parts]["ends_on"] == str(ends_on(placed, 24))
    with Session(database_engine()) as db, db.begin():
        payment = db.get_one(Payment, order_id)
        payment.provider_session_id = payment.provider_intent_id = None
        payment.method, payment.state = "cash_delivery", "cash_received"
    # Cash is paid when the bike arrives.
    cash = {UUID(unit["unit_id"]): unit for unit in client.get(path).json()}[first.id]
    assert {term["part"]["en"]: term for term in cash["terms"]}[parts][
        "ends_on"
    ] == "2028-12-20"
    assert units[second.id]["received_at"] is None
    assert all(term["ends_on"] is None for term in units[second.id]["terms"])

    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id)
        assert order
        order.snapshot = {k: v for k, v in order.snapshot.items() if k != "warranties"}
    older = {UUID(unit["unit_id"]): unit for unit in client.get(path).json()}[first.id]
    assert not older["saved_with_order"]
    assert "Frame" in {term["part"]["en"] for term in older["terms"]}
    assert all(term["ends_on"] is None for term in older["terms"])

    set_brand(sku, "Trek")
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as other:
        assert other.get(path).status_code == 401
        other.get("/api/cart")
        assert other.get(path).status_code in (401, 404)


def test_no_end_date_when_the_page_does_not_cover_vietnam(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    client = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    set_brand(sku, "Canyon")
    order_id = create_paid_split_delivery(client, sku, stores)
    first, _ = order_units(order_id)
    deliver(first.shipment_id, datetime.fromisoformat("2026-12-20T03:00:00+00:00"))
    unit = next(
        unit
        for unit in client.get(f"/api/orders/{order_id}/warranty").json()
        if unit["unit_id"] == str(first.id)
    )
    assert unit["received_at"] and unit["terms"][0]["term"] == 72
    assert [term["ends_on"] for term in unit["terms"]] == [None, None]
    # Fizik's page lists the countries it ships to, and Vietnam is not one of them.
    assert {row.vietnam for row in records() if row.brand == "Fizik"} == {False}


def customer(order_id: UUID | None = None) -> TestClient:
    """A signed-in customer, who owns the order when one is given."""
    client = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        user = User(email=email, password_hash=passwords.hash("local-test"))
        db.add(user)
        db.flush()
        if order_id:
            db.add(OrderClaim(order_id=order_id, user_id=user.id))
    assert client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": email, "password": "local-test"},
    ).is_success
    return client


def staff(store: int | None) -> TestClient:
    client = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    staff_login(client, store)
    return client


now = datetime.fromisoformat("2026-12-20T03:00:00+00:00")


def test_frame_serial_scope_correction_and_privacy(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    public, sku, stores = checkout_data
    set_brand(sku, "Giant")
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    first, second = order_units(order_id)
    path = f"/api/admin/orders/{order_id}/units/{first.id}/serial"
    serial = uuid4().hex[:12].upper()
    body = {"serial": f" {serial[:6].lower()} {serial[6:]} ", "previous": None}
    desk, wrong_desk, owner = staff(stores[0]), staff(stores[1]), customer(order_id)
    assert owner.put(path, headers=headers, json=body).status_code == 403
    assert wrong_desk.put(path, headers=headers, json=body).status_code == 404
    early = desk.put(path, headers=headers, json=body)
    assert early.status_code == 409
    assert early.json()["detail"]["code"] == "bike_not_handed_over"

    deliver(first.shipment_id, now)
    deliver(second.shipment_id, now)
    assert owner.get("/api/me/bikes").json()[0]["serial"] is None
    mark = audit_mark()
    for bad in ("", "ab", "x" * 41, "số khung"):
        refused = desk.put(path, headers=headers, json={**body, "serial": bad})
        assert refused.status_code == 422
    for _ in range(2):  # a retry changes nothing
        saved = desk.put(path, headers=headers, json=body)
        assert saved.status_code == 200, saved.text
        assert saved.json() == {"serial": serial}

    fixed = uuid4().hex[:12].upper()
    stale = desk.put(path, headers=headers, json={"serial": fixed, "previous": None})
    assert stale.json()["detail"]["code"] == "serial_changed"
    change = {"serial": fixed, "previous": serial}
    silent = desk.put(path, headers=headers, json=change)
    assert silent.json()["detail"]["code"] == "reason_required"
    change["reason"] = "Misread one digit"
    assert desk.put(path, headers=headers, json=change).is_success
    with Session(database_engine()) as db:
        rows = db.scalars(
            select(FrameSerial)
            .where(FrameSerial.unit_id == first.id)
            .order_by(FrameSerial.id)
        ).all()
        assert [(row.serial, row.reason, row.holds) for row in rows] == [
            (serial, None, False),
            (fixed, "Misread one digit", True),
        ]
        audit = db.scalars(
            select(AdminAuditEvent)
            .where(AdminAuditEvent.id > mark, AdminAuditEvent.action == "order.serial")
            .order_by(AdminAuditEvent.id)
        ).all()
        assert [(row.subject_id, row.store_id) for row in audit] == [
            (str(first.id), stores[0])
        ] * 2
    for change_history in (
        "UPDATE frame_serials SET serial = 'OTHER' WHERE unit_id = :unit",
        "DELETE FROM frame_serials WHERE unit_id = :unit",
    ):
        with (
            pytest.raises(DBAPIError),
            Session(database_engine()) as db,
            db.begin(),
        ):
            db.execute(text(change_history), {"unit": first.id})

    card = next(
        card
        for card in owner.get("/api/me/bikes").json()
        if card["bike_unit_id"] == str(first.id)
    )
    assert card["serial"] == fixed
    order_path = f"/api/orders/{order_id}"
    assert fixed in owner.get(f"{order_path}/handover").text
    mine = {row["unit_id"]: row for row in owner.get(f"{order_path}/warranty").json()}
    assert mine[str(first.id)]["serial"] == fixed
    assert mine[str(second.id)]["serial"] is None
    stranger = customer()
    for page in ("handover", "warranty"):
        assert stranger.get(f"{order_path}/{page}").status_code == 404
    assert stranger.get("/api/me/bikes").json() == []
    desk_path = f"/api/admin/orders/{order_id}"
    assert fixed in desk.get(f"{desk_path}/warranty").text
    assert "no-store" in desk.get(f"{desk_path}/warranty").headers["cache-control"]
    assert fixed in staff(None).get(f"{desk_path}/warranty").text
    other = wrong_desk.get(f"{desk_path}/warranty")
    assert [row["unit_id"] for row in other.json()] == [str(second.id)]
    assert fixed not in other.text and fixed not in wrong_desk.get(desk_path).text
    assert owner.get(f"{desk_path}/warranty").status_code == 403
    for page in ("", "/warranty"):
        assert fixed not in public.get(f"/api/products/{sku}{page}").text


def test_one_serial_is_one_bike_per_brand_until_it_is_sold_again(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    set_brand(sku, "Giant")
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    units = order_units(order_id)
    for unit in units:
        deliver(unit.shipment_id, now)
    admins = [staff(None), staff(None)]
    serial = uuid4().hex[:12].upper()

    def save(index: int) -> int:
        return (
            admins[index]
            .put(
                f"/api/admin/orders/{order_id}/units/{units[index].id}/serial",
                headers=headers,
                json={"serial": serial, "previous": None},
            )
            .status_code
        )

    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(save, range(2)))
    assert sorted(codes) == [200, 409]
    kept, blocked = codes.index(200), codes.index(409)
    assert save(blocked) == 409

    # The first bike came back to stock, and the same bike is now the other sale.
    with Session(database_engine()) as db, db.begin():
        returned = db.get(OrderUnit, units[kept].id)
        assert returned
        returned.disposition = "restored"
    assert save(blocked) == 200
    assert save(kept) == 409
    # Only the bike the customer still has is theirs to see.
    shown = guest.get(f"/api/orders/{order_id}/warranty").json()
    assert [(row["unit_id"], row["serial"]) for row in shown] == [
        (str(units[blocked].id), serial)
    ]

    # Another brand may use the same number.
    with Session(database_engine()) as db, db.begin():
        db.add(
            FrameSerial(
                unit_id=units[kept].id,
                brand="Trek",
                serial=serial,
                actor_id=db.scalars(select(User.id)).first(),
                store_id=stores[0],
            )
        )


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_only_bikes_take_a_frame_serial(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    unit = order_units(order_id)[0]
    deliver(unit.shipment_id, now)
    refused = staff(None).put(
        f"/api/admin/orders/{order_id}/units/{unit.id}/serial",
        headers=headers,
        json={"serial": "ABC123", "previous": None},
    )
    assert refused.status_code == 404


def test_warranty_request_runs_from_fault_to_closed(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    set_brand(sku, "Giant")
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    first, second = order_units(order_id)
    owner = customer(order_id)
    path = f"/api/orders/{order_id}/warranty-requests"
    body = {"unit_id": str(first.id), "fault": "The headset creaks"}

    def ask(
        client: TestClient, data: dict[str, str], key: str | None = None
    ) -> tuple[int, dict[str, Any]]:
        response = client.post(
            path, headers={**headers, "Idempotency-Key": key or uuid4().hex}, json=data
        )
        return response.status_code, response.json()

    early = ask(owner, body)
    assert early == (409, {"detail": {"code": "warranty_unavailable"}})
    deliver(first.shipment_id, now)
    deliver(second.shipment_id, now)
    assert ask(customer(), body)[0] == 404
    assert ask(owner, {**body, "unit_id": str(uuid4())})[0] == 409
    assert ask(owner, {**body, "fault": "  "})[0] == 422
    created = ask(owner, body, "one")
    assert created[0] == 201
    assert ask(owner, body, "one") == created
    assert ask(owner, {**body, "fault": "Other"}, "one")[0] == 409
    again = ask(owner, body)
    assert again == (409, {"detail": {"code": "warranty_already_requested"}})

    def seen(client: TestClient, page: str) -> dict[str, Any]:
        rows = client.get(page).json()
        found: dict[str, Any] = next(
            row for row in rows if row["unit_id"] == str(first.id)
        )
        return found

    mine = f"/api/orders/{order_id}/warranty"
    unit = seen(owner, mine)
    assert not unit["can_request"]
    assert [(row["status"], row["fault"]) for row in unit["requests"]] == [
        ("requested", "The headset creaks")
    ]
    frame = next(term for term in unit["terms"] if term["part"]["en"] == "Frame")
    assert (unit["received_at"][:10], frame["ends_on"]) == ("2026-12-20", "2031-12-20")

    request_id = created[1]["request_id"]
    desk, wrong_desk = staff(stores[0]), staff(stores[1])
    queue = "/api/admin/warranty-requests"
    assert request_id in {row["id"] for row in desk.get(queue).json()}
    assert request_id not in {row["id"] for row in wrong_desk.get(queue).json()}
    assert owner.get(queue).status_code == 403
    decide = f"/api/admin/orders/{order_id}/warranty-requests/{request_id}"

    def move(
        client: TestClient, previous: str, status: str, note: str | None = None
    ) -> tuple[int, str | None]:
        response = client.post(
            decide,
            headers=headers,
            json={"previous": previous, "status": status, "note": note},
        )
        detail = response.json().get("detail")
        return response.status_code, detail["code"] if detail else None

    assert move(owner, "requested", "accepted")[0] == 403
    assert move(wrong_desk, "requested", "accepted")[0] == 404
    with Session(database_engine()) as db:
        user_id = db.get_one(OrderClaim, order_id).user_id
    # The step would stand in the history of an order it does not belong to.
    foreign = decide.replace(str(order_id), str(test_rewards.past_order(user_id)))
    wrong_order = desk.post(
        foreign, headers=headers, json={"previous": "requested", "status": "accepted"}
    )
    assert wrong_order.status_code == 404
    assert move(desk, "requested", "refused") == (409, "reason_required")
    assert move(desk, "requested", "repaired") == (409, "warranty_step_unavailable")
    mark = audit_mark()
    assert move(desk, "requested", "accepted") == (200, None)
    assert move(desk, "requested", "refused", "Late") == (409, "warranty_changed")
    assert move(desk, "accepted", "sent_to_brand", "Sent on Monday") == (200, None)
    row = seen(owner, mine)["requests"][0]
    assert (row["status"], row["note"]) == ("sent_to_brand", "Sent on Monday")
    # A step without a message keeps the answer the customer already has.
    assert move(desk, "sent_to_brand", "repaired") == (200, None)
    row = seen(owner, mine)["requests"][0]
    assert (row["status"], row["note"]) == ("repaired", "Sent on Monday")
    assert move(desk, "repaired", "closed", "Collect it today") == (200, None)
    assert seen(owner, mine)["requests"][0]["note"] == "Collect it today"
    assert move(desk, "closed", "accepted") == (409, "warranty_step_unavailable")
    assert request_id not in {row["id"] for row in desk.get(queue).json()}
    with Session(database_engine()) as db:
        steps = db.execute(
            select(OrderHistory.operation, OrderHistory.details)
            .where(
                OrderHistory.order_id == order_id,
                OrderHistory.operation.startswith("warranty:"),
            )
            .order_by(OrderHistory.id)
        ).all()
        assert [step.operation.split(":")[2] for step in steps] == [
            "requested",
            "accepted",
            "sent_to_brand",
            "repaired",
            "closed",
        ]
        assert steps[2].details == {"note": "Sent on Monday"}
        audited = db.scalars(
            select(AdminAuditEvent)
            .where(
                AdminAuditEvent.id > mark,
                AdminAuditEvent.action == "warranty.update",
            )
            .order_by(AdminAuditEvent.id)
        ).all()
        assert [event.subject_id for event in audited] == [request_id] * 4
        # The change log still tells each message at the step it was sent with.
        said = reasons(db, audited)
        assert [said.get(event.id) for event in audited] == [
            None,
            "Sent on Monday",
            None,
            "Collect it today",
        ]

    # A closed request leaves room for the next fault; a refusal tells the reason.
    assert seen(owner, mine)["can_request"]
    status, second_request = ask(owner, {**body, "fault": "The paint peels"})
    assert status == 201
    decide = f"{decide.rsplit('/', 1)[0]}/{second_request['request_id']}"
    assert move(desk, "requested", "refused", "Scratched in a fall") == (200, None)
    refused = seen(owner, mine)["requests"][1]
    assert (refused["status"], refused["note"]) == ("refused", "Scratched in a fall")


@pytest.mark.parametrize("checkout_data", ["part"], indirect=True)
def test_a_part_without_terms_can_be_claimed_but_a_returned_one_cannot(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    first, second = order_units(order_id)
    for unit in (first, second):
        deliver(unit.shipment_id, now)
    with Session(database_engine()) as db, db.begin():
        db.add(
            ReturnClaim(
                unit_id=second.id,
                order_id=order_id,
                status="requested",
                reason="Wrong part",
                requested_at=now,
                cutoff_at=now,
            )
        )
    path = f"/api/orders/{order_id}/warranty"

    def ask(unit: OrderUnit) -> int:
        return guest.post(
            f"{path}-requests",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"unit_id": str(unit.id), "fault": "It broke"},
        ).status_code

    can = {row["unit_id"]: row["can_request"] for row in guest.get(path).json()}
    assert can == {str(first.id): True, str(second.id): False}
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(ask, [first, first])) == [201, 409]
    assert ask(second) == 409
    desk = staff(None).get(f"/api/admin/orders/{order_id}/warranty").json()
    claimed = next(row for row in desk if row["unit_id"] == str(first.id))
    assert claimed["terms"] == [] and claimed["requests"][0]["fault"] == "It broke"


passed = {"condition": "saleable", "verified_issue": "unused"}


def put_serial(
    client: TestClient, unit: OrderUnit, order_id: UUID, **data: str | None
) -> tuple[int, str | None]:
    result = client.put(
        f"/api/admin/orders/{order_id}/units/{unit.id}/serial",
        headers=headers,
        json={"previous": None, **data},
    )
    detail = result.json().get("detail")
    return result.status_code, detail["code"] if detail else None


def warranty(client: TestClient, order_id: UUID) -> list[dict[str, Any]]:
    result = client.get(f"/api/orders/{order_id}/warranty")
    assert result.status_code == 200, result.text
    return list(result.json())


def request_service(client: TestClient, order_id: UUID, unit: OrderUnit) -> Any:
    return client.post(
        f"/api/orders/{order_id}/warranty-requests",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"unit_id": str(unit.id), "fault": "It creaks"},
    )


def set_disposition(unit: OrderUnit, value: str) -> None:
    with Session(database_engine()) as db, db.begin():
        db.get_one(OrderUnit, unit.id).disposition = value


def test_a_request_goes_to_the_store_that_handed_the_bike_over(shop: Shop) -> None:
    buyer, _, _, stores = shop
    order_id = bought(shop)
    (unit,) = order_units(order_id)
    with Session(database_engine()) as db, db.begin():
        # The other store had sent this bike over for the pickup.
        db.get_one(OrderUnit, unit.id).source_store_id = stores[1]
    asked = request_service(buyer, order_id, unit)
    assert asked.status_code == 201, asked.text
    queues = [
        {row["id"] for row in staff(store).get("/api/admin/warranty-requests").json()}
        for store in stores
    ]
    assert [asked.json()["request_id"] in queue for queue in queues] == [True, False]


def test_a_return_pauses_the_warranty_work_and_a_withdrawal_resumes_it(
    shop: Shop,
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    (unit,) = order_units(order_id)
    serial = uuid4().hex[:12].upper()
    assert put_serial(admin, unit, order_id, serial=serial)[0] == 200
    request_id = request_service(buyer, order_id, unit).json()["request_id"]
    before = warranty(buyer, order_id)
    path = f"/api/admin/orders/{order_id}/warranty-requests/{request_id}"

    def move(previous: str, status: str) -> int:
        return admin.post(
            path,
            headers=headers,
            json={"previous": previous, "status": status, "note": "Checked"},
        ).status_code

    def offered() -> list[str]:
        (row,) = admin.get(f"/api/admin/orders/{order_id}/warranty").json()
        return list(row["next_steps"])

    def ask_return() -> str:
        result = buyer.post(
            f"/api/orders/{order_id}/returns",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"unit_ids": [str(unit.id)], "reason": "Changed my mind"},
        )
        assert result.status_code == 201, result.text
        return str(result.json()["claim_ids"][0])

    # An open request never costs the buyer the days they have to return the bike.
    claim = ask_return()
    assert offered() == ["refused"]
    assert move("requested", "accepted") == 409
    withdrawn = buyer.post(
        f"/api/orders/{order_id}/returns/{claim}/withdraw",
        headers={**headers, "Idempotency-Key": uuid4().hex},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert warranty(buyer, order_id) == before
    assert offered() == ["accepted", "refused"]
    assert move("requested", "accepted") == 200

    claim = ask_return()
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    done(act(admin, order_id, claim, "settle"))
    assert offered() == ["refused", "closed"]
    assert move("accepted", "sent_to_brand") == move("accepted", "repaired") == 409
    # The store still sees the request, so it can close it.
    queue = "/api/admin/warranty-requests"
    assert request_id in {row["id"] for row in admin.get(queue).json()}
    assert move("accepted", "closed") == 200
    # The bike is no longer the buyer's, and neither is its serial.
    assert warranty(buyer, order_id) == []
    assert serial not in buyer.get(f"/api/orders/{order_id}/handover").text


def test_an_exchanged_bike_starts_its_own_warranty_and_serial(
    shop: Shop, large: str
) -> None:
    buyer, admin, sku, _ = shop
    set_brand(sku, "Giant")
    order_id = bought(shop)
    (old,) = order_units(order_id)
    first = uuid4().hex[:12].upper()
    assert put_serial(admin, old, order_id, serial=first)[0] == 200
    test_rewards.days_pass(order_id, 3)
    (before,) = warranty(buyer, order_id)
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    # Until the swap the buyer's bike is still the first one.
    assert warranty(buyer, order_id)[0]["serial"] == first
    assert put_serial(admin, old, order_id, serial=first)[0] == 200
    done(act(admin, order_id, claim, "exchange"))

    (after,) = warranty(buyer, order_id)
    new = next(unit for unit in order_units(order_id) if unit.id != old.id)
    assert after["unit_id"] == str(new.id) and after["size"] == "L"
    assert after["serial"] is None and after["can_request"]
    assert after["saved_with_order"]
    with Session(database_engine()) as db:
        swapped_at = db.scalars(
            select(OrderHistory.recorded_at).where(
                OrderHistory.order_id == order_id,
                OrderHistory.operation == f"return:exchange:{claim}",
            )
        ).one()
    assert datetime.fromisoformat(after["received_at"]) == swapped_at
    assert before["received_at"] < after["received_at"]
    assert [
        (term["part"], term["term"], term["ends_on"]) for term in after["terms"]
    ] == [
        (term["part"], term["term"], ends and ends.isoformat())
        for term in before["terms"]
        for ends in [ends_on(swapped_at, term["term"])]
    ]
    # The first bike left with its number; the new one cannot borrow a live number.
    assert first not in buyer.get(f"/api/orders/{order_id}/handover").text
    assert put_serial(admin, old, order_id, serial=first) == (
        409,
        "bike_not_handed_over",
    )
    second = uuid4().hex[:12].upper()
    assert put_serial(admin, new, order_id, serial=second)[0] == 200
    assert warranty(buyer, order_id)[0]["serial"] == second
    # The first bike is on the shelf again, so its next buyer gets its number.
    other = bought(shop)
    (resold,) = order_units(other)
    assert put_serial(admin, resold, other, serial=second) == (409, "serial_taken")
    assert put_serial(admin, resold, other, serial=first)[0] == 200


@pytest.mark.parametrize("held", ["quarantined", "awaiting_receipt"])
def test_a_bike_that_is_not_back_on_the_shelf_keeps_its_serial(
    shop: Shop, held: str
) -> None:
    _, admin, _, _ = shop
    orders = [bought(shop), bought(shop)]
    units = [order_units(order_id)[0] for order_id in orders]
    serial = uuid4().hex[:12].upper()
    assert put_serial(admin, units[0], orders[0], serial=serial)[0] == 200
    set_disposition(units[0], held)
    refused = put_serial(admin, units[1], orders[1], serial=serial)
    assert refused == (409, "serial_taken")


def test_two_stores_racing_for_a_returned_serial_get_one_winner(shop: Shop) -> None:
    _, admin, _, _ = shop
    orders = [bought(shop) for _ in range(3)]
    units = [order_units(order_id)[0] for order_id in orders]
    serial = uuid4().hex[:12].upper()
    assert put_serial(admin, units[0], orders[0], serial=serial)[0] == 200
    set_disposition(units[0], "restored")
    desks = [staff(None), staff(None)]
    with ThreadPoolExecutor(2) as pool:
        with Session(database_engine()) as db, db.begin():
            db.scalars(
                select(FrameSerial)
                .where(FrameSerial.unit_id == units[0].id)
                .with_for_update()
            ).all()
            saves = [
                pool.submit(
                    put_serial, desks[i], units[i + 1], orders[i + 1], serial=serial
                )
                for i in range(2)
            ]
            blocked = text(
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE datname = current_database() AND wait_event_type = 'Lock'"
            )
            deadline = time.monotonic() + 20
            while db.scalar(blocked) != 2 and time.monotonic() < deadline:
                time.sleep(0.05)
                db.execute(text("SELECT pg_stat_clear_snapshot()"))
        results = sorted((save.result(timeout=20) for save in saves), key=str)
    assert results == [(200, None), (409, "serial_taken")]


def test_staff_words_typed_after_the_account_is_deleted_are_not_kept(
    shop: Shop,
) -> None:
    _, admin, sku, _ = shop
    order_id = bought(shop)
    (unit,) = order_units(order_id)
    serial, fixed = uuid4().hex[:12].upper(), uuid4().hex[:12].upper()
    with Session(database_engine()) as db, db.begin():
        user = db.get_one(User, db.get_one(Order, order_id).principal)
        erase(db, user, *lock_history(db, user))
    assert put_serial(admin, unit, order_id, serial=serial) == (200, None)
    why = {"previous": serial, "reason": "Misread, Lan called"}
    assert put_serial(admin, unit, order_id, serial=fixed, **why) == (200, None)
    replaced = admin.post(
        f"/api/admin/orders/{order_id}/handover",
        headers=headers,
        json={
            "bike_unit_id": str(unit.id),
            "unit_id": str(unit.id),
            "previous": 0,
            "kind": "replacement",
            "substitute_sku": sku,
            "substitute_lot": "B2",
            "consent_reference": "Lan agreed by phone",
        },
    )
    assert replaced.status_code == 201, replaced.text
    with Session(database_engine()) as db:
        reasons = db.scalars(
            select(FrameSerial.reason)
            .where(FrameSerial.unit_id == unit.id)
            .order_by(FrameSerial.id)
        ).all()
        # No words were typed for the first serial, so none are marked as removed.
        assert reasons == [None, "[deleted]"]
        facts = db.get_one(HandoverEvent, replaced.json()["id"]).facts
        assert facts["consent_reference"] == "[deleted]"
        assert (facts["sku"], facts["lot"]) == (sku, "B2")


def test_a_substitute_bike_brings_its_own_brand_and_terms(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    set_brand(sku, "Giant")
    order_id = bought(shop)
    (unit,) = order_units(order_id)
    serial = uuid4().hex[:12].upper()
    assert put_serial(admin, unit, order_id, serial=serial)[0] == 200
    (before,) = warranty(buyer, order_id)
    other_size = add_size(sku, "XL", stores)
    other_brand = f"trek-{uuid4().hex}"
    with Session(database_engine()) as db, db.begin():
        first = db.scalars(select(Product).where(Product.slug == sku)).one()
        model = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        trek_bike = Bike(slug=other_brand, category=first.category)
        db.add(trek_bike)
        db.flush()
        trek = Product(
            slug=other_brand,
            kind=first.kind,
            category=first.category,
            bike_id=trek_bike.id,
            provenance={"brand": "Trek"},
        )
        db.add(trek)
        db.flush()
        db.add(ProductFinish(product_id=trek.id, name="black"))
        db.flush()
        db.add(
            Variant(
                product_id=trek.id,
                bike_id=trek_bike.id,
                sku=other_brand,
                size="M",
                finish="black",
                options={"size": "M", "finish": "black"},
                price_vnd=model.price_vnd,
                weight_grams=5000,
                archived=True,
            )
        )

    def substitute(target: str, previous: int) -> int:
        result = admin.post(
            f"/api/admin/orders/{order_id}/handover",
            headers=headers,
            json={
                "bike_unit_id": str(unit.id),
                "unit_id": str(unit.id),
                "previous": previous,
                "kind": "replacement",
                "substitute_sku": target,
                "substitute_lot": "B2",
                "consent_reference": "Signed note",
            },
        )
        assert result.status_code == 201, result.text
        return int(result.json()["id"])

    # Another size of the same bike keeps what the order saved, but not the frame.
    event = substitute(other_size, 0)
    assert warranty(buyer, order_id) == [{**before, "serial": None}]
    assert serial not in buyer.get(f"/api/orders/{order_id}/handover").text
    # The frame that went back is free for whoever buys it next.
    other = bought(shop)
    (resold,) = order_units(other)
    assert put_serial(admin, resold, other, serial=serial)[0] == 200
    substitute(other_brand, event)
    (after,) = warranty(buyer, order_id)
    assert {term["part"]["en"]: term["term"] for term in after["terms"]}[
        "Frame and rigid fork"
    ] == "lifetime"
    # The order never saved these terms, so the shop gives no end date.
    assert not after["saved_with_order"]
    assert {term["ends_on"] for term in after["terms"]} == {None}
    trek_serial = uuid4().hex[:12].upper()
    assert put_serial(admin, unit, order_id, serial=trek_serial)[0] == 200
    assert warranty(buyer, order_id)[0]["serial"] == trek_serial
    with Session(database_engine()) as db:
        rows = db.execute(
            select(FrameSerial.brand, FrameSerial.holds)
            .where(FrameSerial.unit_id == unit.id)
            .order_by(FrameSerial.id)
        ).all()
    assert [tuple(row) for row in rows] == [("Giant", False), ("Trek", True)]


def test_a_serial_waits_for_the_customer_to_take_the_bike(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    guest = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(guest, sku, stores)
    unit = order_units(order_id)[0]
    with Session(database_engine()) as db, db.begin():
        shipment = db.get_one(Shipment, unit.shipment_id)
        shipment.status = "shipped"
        shipment.shipped_at = now
    desk = staff(stores[0])
    serial = uuid4().hex[:12].upper()
    assert put_serial(desk, unit, order_id, serial=serial)[0] == 200
    assert serial not in str(warranty(guest, order_id))
    assert serial in desk.get(f"/api/admin/orders/{order_id}/warranty").text
    deliver(unit.shipment_id, now)
    assert serial in str(warranty(guest, order_id))


def test_a_store_cannot_tell_whether_another_stores_order_exists(shop: Shop) -> None:
    _, _, _, stores = shop
    order_id = bought(shop)
    answers = [
        staff(stores[1]).get(f"/api/admin/orders/{target}/warranty")
        for target in (order_id, uuid4())
    ]
    assert [answer.status_code for answer in answers] == [404, 404]
    assert answers[0].json() == answers[1].json()
    assert staff(stores[0]).get(f"/api/admin/orders/{order_id}/warranty").is_success
