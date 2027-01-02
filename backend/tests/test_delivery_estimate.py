from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import age_rates, headers, origin, pay_request, staff_login
from test_rewards import capture, deliver

from tori.account_mail import demo_activity_domain
from tori.db import database_engine
from tori.delivery_estimate import move, span, working_days_between
from tori.main import app
from tori.models import (
    Checkout,
    DeliveryCoverage,
    ExchangeRate,
    Inventory,
    Order,
    PickupSlot,
    Product,
    ProductTranslation,
    Quote,
    Shipment,
    ShippingWeightBand,
    User,
    Variant,
)
from tori.rates import charge_minor, database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
every_day = [0, 1, 2, 3, 4, 5, 6]
weekdays = [0, 1, 2, 3, 4]
friday, monday = date(2026, 12, 25), date(2026, 12, 28)


def test_days_are_counted_on_the_days_the_shop_delivers() -> None:
    assert working_days_between(friday, monday, weekdays) == 1
    assert working_days_between(friday, monday, every_day) == 3
    assert working_days_between(monday, friday, weekdays) == -1
    # A parcel handed over on a day off counts as the next working day.
    assert working_days_between(friday, friday + timedelta(days=1), weekdays) == 1
    assert move(friday, 1, weekdays) == monday
    assert move(monday, -1, weekdays) == friday
    assert move(friday, 0, weekdays) == friday


@pytest.mark.parametrize(
    ("past", "expected"),
    [
        ([], (0, 5, "thin")),
        # Nine deliveries are not enough, and what they show can only widen the range.
        ([0] * 8 + [8], (0, 8, "thin")),
        ([-2, 0, 0], (-2, 5, "thin")),
        # One very late parcel in twenty does not stretch the range.
        ([0] * 10 + [1] * 7 + [2] * 2 + [30], (0, 2, "history")),
        # Always a range, never one promised day.
        ([0] * 10, (0, 1, "history")),
    ],
)
def test_few_deliveries_give_a_wide_range(
    past: list[int], expected: tuple[int, int, str]
) -> None:
    assert span(past) == expected


def today() -> date:
    with Session(database_engine()) as db:
        return database_time(db).astimezone(local_time).date()


def at_noon(day: date) -> datetime:
    return datetime.combine(day, time(12), local_time)


def past_delivery(
    locality: str,
    store: int,
    late: int = 0,
    *,
    ago: int = 20,
    status: str = "delivered",
    domain: str = "example.test",
) -> None:
    promised = today() - timedelta(days=ago)
    with Session(database_engine()) as db, db.begin():
        user = User(email=f"{uuid4().hex}@{domain}")
        db.add(user)
        db.flush()
        checkout = Checkout(user_id=user.id, is_current=False)
        db.add(checkout)
        db.flush()
        quote = Quote(
            checkout_id=checkout.id,
            cart_revision=1,
            expires_at=at_noon(promised),
            snapshot={},
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=user.id,
            request_key=uuid4().hex,
            request_digest="test",
            currency="VND",
            state="kept",
            deadline=at_noon(promised),
            total_minor=0,
            snapshot={"request": {"delivery_locality": locality}},
        )
        db.add(order)
        db.flush()
        db.add(
            Shipment(
                order_id=order.id,
                store_id=store,
                status=status,
                promised_on=promised,
                coverage_revision=1,
                fee_vnd=0,
                delivered_at=at_noon(promised + timedelta(days=late)),
            )
        )


def ask(client: TestClient, sku: str, locality: str) -> object:
    answer = client.get(
        "/api/delivery-estimate", params={"sku": sku, "locality": locality}
    )
    assert answer.status_code == 200, answer.text
    found = answer.json()
    return (found["refusal"] or found["estimate"]) if found else None


def dates(first: int, last: int, basis: str, demo: bool = False) -> dict[str, object]:
    """The days from today."""
    return {
        "earliest": (today() + timedelta(days=first)).isoformat(),
        "latest": (today() + timedelta(days=last)).isoformat(),
        "basis": basis,
        "demo": demo,
        "overdue": False,
    }


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_product_page_gets_a_range_from_its_store_area_and_past_deliveries(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    assert ask(client, sku, sku) == "delivery_unserved"
    delivery_zone(sku, stores[0])
    # Nothing delivered yet: the plan of one day, and a wide margin after it.
    assert ask(client, sku, sku) == dates(1, 6, "thin")
    for _ in range(10):
        past_delivery(sku, stores[0], 2)
    # Another store, another area, an old delivery and a parcel that came back say nothing.
    past_delivery(sku, stores[1], 9)
    past_delivery(uuid4().hex, stores[0], 9)
    past_delivery(sku, stores[0], 9, ago=400)
    past_delivery(sku, stores[0], 9, status="returned")
    assert ask(client, sku, sku) == dates(3, 4, "history")
    # Demo deliveries count, and say so.
    past_delivery(sku, stores[0], 2, domain=demo_activity_domain)
    assert ask(client, sku, sku) == dates(3, 4, "history", demo=True)


def test_bike_delivery_cannot_start_before_store_readiness(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    starts = at_noon(today() + timedelta(days=2))
    slot = PickupSlot(store_id=stores[0], starts_at=starts)
    monkeypatch.setattr("tori.fulfilment.first_pickup_slot", lambda *_: slot)
    for _ in range(10):
        past_delivery(sku, stores[0], -1)
    assert ask(client, sku, sku) == dates(2, 3, "history")


def test_the_range_keeps_to_the_working_days_of_the_route(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    only = (today() + timedelta(days=3)).weekday()
    with Session(database_engine()) as db, db.begin():
        route = db.get(DeliveryCoverage, (sku, stores[0]))
        assert route is not None
        route.service_days = [only]
    assert ask(client, sku, sku) == dates(3, 3 + 5 * 7, "thin")


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_first_day_is_never_a_day_off(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        route = db.get(DeliveryCoverage, (sku, stores[0]))
        assert route is not None
        # Planned for tomorrow, the only day of the week with deliveries.
        route.service_days = [(today() + timedelta(days=1)).weekday()]
    for _ in range(10):
        past_delivery(sku, stores[0], -7, ago=20)
    # Past parcels came a delivery day early, but today nobody delivers.
    assert ask(client, sku, sku) == dates(1, 8, "history")


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_store_that_would_send_the_item_decides(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=4))
    assert ask(client, sku, sku) == dates(1, 6, "thin")

    def empty(store: int) -> None:
        with Session(database_engine()) as db, db.begin():
            stock = db.scalar(
                select(Inventory)
                .join(Variant)
                .where(Variant.sku == sku, Inventory.store_id == store)
            )
            assert stock is not None
            stock.on_hand = 0

    empty(stores[0])
    assert ask(client, sku, sku) == dates(4, 9, "thin")
    empty(stores[1])
    assert ask(client, sku, sku) == "stock_unavailable"


@pytest.mark.parametrize(
    ("weight", "fee"),
    [
        (300, 30_000),
        (2_000, 30_000),
        (2_001, 100_000),
        (14_500, 100_000),
        (50_001, "delivery_weight_unserved"),
        (None, "delivery_weight_missing"),
    ],
)
def test_the_fee_on_the_product_is_the_fee_at_checkout(
    checkout_data: tuple[TestClient, str, list[int]],
    weight: int | None,
    fee: int | str,
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.add(ShippingWeightBand(locality=sku, max_weight_grams=2_000, fee_vnd=30_000))
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.weight_grams = weight
        rate = ExchangeRate(
            source=f"fake-{sku}", effective_on=today(), vnd_per_usd=Decimal(25000)
        )
        db.add(rate)
        fees = {
            "vi": fee,
            "en": charge_minor(fee, rate) if isinstance(fee, int) else fee,
        }
    try:
        compare_fees(client, sku, fees)
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(ExchangeRate).where(ExchangeRate.source == f"fake-{sku}"))


def previews(client: TestClient, sku: str) -> dict[str, Response]:
    """The checkout's answer for one piece sent to the area, in both languages."""
    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    ).json()
    return {
        locale: client.post(
            "/api/quotes/preview",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": locale,
                "delivery_locality": sku,
                "delivery_address": "Test",
            },
        )
        for locale in ("vi", "en")
    }


def test_comparison_weight_is_display_only(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tori import catalogue

    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    estimates = catalogue.estimated_weights()
    monkeypatch.setattr(
        catalogue, "estimated_weights", lambda: {sku: estimates["giant-escape-disc-2"]}
    )
    with Session(database_engine()) as db, db.begin():
        db.add(ShippingWeightBand(locality=sku, max_weight_grams=2_000, fee_vnd=30_000))
        product = db.scalar(select(Product).where(Product.slug == sku))
        assert product is not None
        db.add(
            ProductTranslation(
                product_id=product.id, locale="vi", name="Xe thử", description=""
            )
        )
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.weight_grams = None

    def detail() -> dict[str, object]:
        response = client.get(f"/api/products/{sku}")
        assert response.status_code == 200, response.text
        return dict(response.json()["variants"][0])

    displayed = detail()
    assert displayed["pickup_only"] is True
    estimate = displayed["estimated_weight"]
    assert isinstance(estimate, dict)
    assert estimate["grams"] == 12_991
    assert estimate["source_name"] == "Trek FX 2 Gen 4"

    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    ).json()
    checkout = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "locale": "vi",
        "delivery_locality": sku,
        "delivery_address": "Test",
    }

    def check_delivery_refusal(code: str) -> None:
        shown = client.get(
            "/api/delivery-estimate", params={"sku": sku, "locality": sku}
        ).json()
        assert shown["refusal"] == code and shown["fee_vnd"] is None
        quote = client.post("/api/quotes", headers=headers, json=checkout)
        assert quote.status_code == 409
        assert quote.json()["detail"]["code"] == code

    check_delivery_refusal("delivery_weight_missing")
    with Session(database_engine()) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.weight_grams = 50_001

    assert detail()["estimated_weight"] is None
    check_delivery_refusal("delivery_weight_unserved")

    with Session(database_engine()) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.weight_grams = 300

    shown = client.get(
        "/api/delivery-estimate", params={"sku": sku, "locality": sku}
    ).json()
    assert shown["fee_vnd"] == 30_000
    quote = client.post("/api/quotes", headers=headers, json=checkout)
    assert quote.status_code == 201, quote.text
    assert quote.json()["shipping_weight_grams"] == 300
    assert quote.json()["fee_minor"] == 30_000


def compare_fees(client: TestClient, sku: str, fees: dict[str, int | str]) -> None:
    shown = client.get(
        "/api/delivery-estimate", params={"sku": sku, "locality": sku}
    ).json()
    checkouts = previews(client, sku)
    for locale, field in (("vi", "fee_vnd"), ("en", "fee_usd_minor")):
        preview = checkouts[locale]
        answer = preview.json()
        checkout = (
            answer["fee_minor"]
            if preview.status_code == 200
            else answer["detail"]["code"]
        )
        assert (shown["refusal"] or shown[field]) == checkout == fees[locale]
    assert (shown["estimate"] is None) == isinstance(fees["vi"], str)
    assert ask(client, "no-such-sku", sku) is None


@pytest.mark.parametrize(("age", "fee", "status"), [(3, 400, 200), (4, None, 503)])
def test_a_rate_too_old_for_the_checkout_gives_no_fee_in_dollars(
    checkout_data: tuple[TestClient, str, list[int]],
    age: int,
    fee: int | None,
    status: int,
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.add(
            ExchangeRate(
                source=f"fake-{sku}", effective_on=today(), vnd_per_usd=Decimal(25000)
            )
        )
    # Every stored rate moves: earlier tests leave rates that quotes still name.
    age_rates(age)
    try:
        shown = client.get(
            "/api/delivery-estimate", params={"sku": sku, "locality": sku}
        ).json()
        assert (shown["fee_vnd"], shown["fee_usd_minor"]) == (100_000, fee)
        assert previews(client, sku)["en"].status_code == status
    finally:
        age_rates(-age)
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(ExchangeRate).where(ExchangeRate.source == f"fake-{sku}"))


def place(client: TestClient, sku: str) -> tuple[UUID, dict[str, object]]:
    body = pay_request(client, sku, 1, delivery_locality=sku, delivery_address="Test")
    placed = client.post("/api/orders", headers=cash_headers(sku), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db:
        quote = db.get(Quote, UUID(str(body["quote_id"])))
        assert quote is not None
        return order_id, quote.snapshot["quote"]


def test_checkout_and_order_show_the_same_range(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    sign_in(client)
    delivery_zone(sku, stores[0])
    for _ in range(10):
        past_delivery(sku, stores[0], 2)
    order_id, quote = place(client, sku)
    expected = dates(3, 4, "history")
    assert quote["delivery_estimates"] == [{"store_id": stores[0], **expected}]
    path = f"/api/orders/{order_id}"
    # Unpaid: nothing is on its way.
    assert client.get(path).json()["shipments"][0]["estimate"] is None
    capture(order_id)
    [shipment] = client.get(path).json()["shipments"]
    assert shipment["estimate"] == expected

    def days_later(days: int) -> dict[str, object]:
        with Session(database_engine()) as db, db.begin():
            row = db.get(Shipment, UUID(shipment["id"]))
            order = db.get(Order, order_id)
            assert row is not None and order is not None
            row.promised_on -= timedelta(days=days)
            moved = datetime.fromisoformat(order.snapshot["reserved_at"])
            order.snapshot = {
                **order.snapshot,
                "reserved_at": (moved - timedelta(days=days)).isoformat(),
            }
        result = client.get(path).json()["shipments"][0]["estimate"]
        assert isinstance(result, dict)
        return result

    # Inside the range the past days fall off; after it the page says that it is late.
    assert days_later(4) == dates(0, 0, "history")
    assert days_later(1) == {**dates(-2, -1, "history"), "overdue": True}
    with TestClient(app, base_url=origin, client=(f"admin-{sku}", 5000)) as admin:
        staff_login(admin, None)
        deliver(admin, order_id, shipment["id"])
    assert client.get(path).json()["shipments"][0]["estimate"] is None


def test_a_new_delivery_between_quote_and_order_does_not_void_the_quote(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    delivery_zone(sku, stores[0])
    body = pay_request(client, sku, 1, delivery_locality=sku, delivery_address="Test")
    past_delivery(sku, stores[0], 9)
    placed = client.post("/api/orders", headers=cash_headers(sku), json=body)
    assert placed.status_code == 201, placed.text


def test_a_pickup_quote_has_no_delivery_range(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(
        client,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=test_checkout.pickup_slot(stores[0]),
    )
    with Session(database_engine()) as db:
        quote = db.get(Quote, UUID(str(body["quote_id"])))
        assert quote is not None
        assert quote.snapshot["quote"]["delivery_estimates"] == []
