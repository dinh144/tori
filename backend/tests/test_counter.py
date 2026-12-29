"""Selling at the desk: one order in the tables of all others, and the cash of a shift."""

import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_admin_products import add, draft, edit, only, publish
from test_cash import sign_in
from test_checkout import add_code, headers, order_mails, origin, staff_login
from test_size_exchange import add_size

from tori.auth import session_cookie
from tori.db import database_engine
from tori.main import app
from tori.models import (
    DiscountCode,
    Inventory,
    Order,
    PickupSlot,
    Product,
    ProductTranslation,
    StockMovement,
    TillShift,
    Variant,
)
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
accessory = pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
price = 6_500_125
Desk = tuple[TestClient, str, int, int]


@pytest.fixture
def desk(checkout_data: tuple[TestClient, str, list[int]]) -> Iterator[Desk]:
    """A clerk of the first store, an item with one piece in each store."""
    client, sku, stores = checkout_data
    close_all()
    staff_login(client, stores[0])
    yield client, sku, stores[0], stores[1]
    close_all()


def close_all() -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(TillShift)
            .where(TillShift.closed_at.is_(None))
            .values(
                closed_at=func.clock_timestamp(),
                closed_by=TillShift.opened_by,
                expected_vnd=0,
                counted_vnd=0,
            )
        )


def other(client_name: str = "other") -> TestClient:
    return TestClient(app, base_url=origin, client=(client_name + uuid4().hex, 5000))


def open_till(client: TestClient, store: int, opening: int = 500_000) -> str:
    opened = client.post(
        f"/api/admin/till/{store}", headers=headers, json={"opening_vnd": opening}
    )
    assert opened.status_code == 201, opened.text
    return str(opened.json()["shift"]["id"])


def close_till(
    client: TestClient, store: int, shift: str, counted: int
) -> dict[str, Any]:
    closed = client.post(
        f"/api/admin/till/{store}/{shift}/close",
        headers=headers,
        json={"counted_vnd": counted},
    )
    assert closed.status_code == 200, closed.text
    result: dict[str, Any] = closed.json()["past"][0]
    return result


def body(sku: str, quantity: int = 1, **change: Any) -> dict[str, Any]:
    return {
        "locale": "vi",
        "lines": [{"sku": sku, "quantity": quantity}],
        "total_minor": price * quantity,
        "received_minor": 7_000_000 * quantity,
        **change,
    }


def sell(
    client: TestClient, store: int, data: dict[str, Any], key: str | None = None
) -> Any:
    return client.post(
        f"/api/admin/counter/{store}/sales",
        headers={**headers, "Idempotency-Key": key or uuid4().hex},
        json=data,
    )


def sold(client: TestClient, store: int, data: dict[str, Any]) -> str:
    done = sell(client, store, data)
    assert done.status_code == 201, done.text
    return str(done.json()["order_id"])


def on_hand(sku: str, store: int) -> tuple[int, int]:
    with Session(database_engine()) as db:
        return (
            db.execute(
                select(func.sum(Inventory.on_hand), func.sum(Inventory.held))
                .join(Variant)
                .where(Variant.sku == sku, Inventory.store_id == store)
            )
            .tuples()
            .one()
        )


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def test_a_sale_is_a_paid_and_collected_order_like_any_other(desk: Desk) -> None:
    client, sku, store, elsewhere = desk
    mark = test_checkout.audit_mark()
    open_till(client, store)
    done = sell(client, store, body(sku))
    assert done.status_code == 201, done.text
    assert done.headers["cache-control"] == "no-store"
    result = done.json()
    order_id = result["order_id"]
    assert result["change_minor"] == 7_000_000 - price
    # The stock of this store, at once; the other store keeps its own.
    assert on_hand(sku, store) == (0, 0)
    assert on_hand(sku, elsewhere) == (1, 0)
    with Session(database_engine()) as db:
        moves = db.scalars(
            select(StockMovement).where(StockMovement.order_id == UUID(order_id))
        ).all()
        assert [(row.physical_delta, row.held_delta) for row in moves] == [(-1, 0)]

    listed = client.get("/api/admin/orders", params={"q": order_id}).json()
    assert [(row["id"], row["state"], row["customer_name"]) for row in listed] == [
        (order_id, "kept", None)
    ]
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    assert detail["cash"]["state"] == "cash_received"
    assert detail["pickup"]["state"] == "collected"
    assert detail["counter"]["received_minor"] == 7_000_000
    unit = detail["units"][0]["id"]
    assert [row["unit_id"] for row in detail["counter"]["return_units"]] == [unit]
    warranty = client.get(f"/api/admin/orders/{order_id}/warranty").json()
    assert warranty[0]["received_at"] and warranty[0]["can_request"]
    assert warranty[0]["can_record_serial"]
    # The bike can be written into the handover card.
    assert detail["units"][0]["can_hand_over"]

    receipt = client.get(f"/api/admin/orders/{order_id}/receipt")
    assert receipt.headers["cache-control"] == "no-store"
    slip = receipt.json()
    assert (slip["total_minor"], slip["received_minor"], slip["change_minor"]) == (
        price,
        7_000_000,
        7_000_000 - price,
    )
    assert slip["store_id"] == store
    assert [(row["sku"], row["quantity"]) for row in slip["lines"]] == [(sku, 1)]
    assert {"till.open", "counter.sale"} <= test_checkout.audit_actions(mark)

    # Nothing of it waits in the pickup queue or shows in the calendar.
    queue = client.get(f"/api/admin/pickup-queue/{store}").json()
    assert order_id not in [row["order_id"] for row in queue["items"]]
    with Session(database_engine()) as db:
        shift = db.scalars(
            select(TillShift).where(
                TillShift.store_id == store, TillShift.closed_at.is_(None)
            )
        ).one()
        slot = db.get_one(PickupSlot, shift.slot_id)
        assert slot.closed and slot.capacity == 0
        day = shift.opened_at.astimezone(local_time).date()
    calendar = client.get(f"/api/admin/pickup-calendar/{store}/{day}").json()
    assert shift.slot_id not in [row["id"] for row in calendar]


def test_the_sale_counts_as_revenue_of_its_store_and_day(desk: Desk) -> None:
    client, sku, store, _ = desk
    admin = other()
    staff_login(admin, None)

    def takings() -> tuple[int, int]:
        report = admin.get("/api/admin/revenue/report").json()
        vnd = next(
            (row for row in report["currencies"] if row["currency"] == "VND"), None
        )
        if vnd is None:
            return 0, 0
        today = vnd["points"][-1]["net_minor"]
        own = [row["net_minor"] for row in vnd["stores"] if row["store_id"] == store]
        return today, sum(own)

    before = takings()
    open_till(client, store)
    sold(client, store, body(sku))
    after = takings()
    assert (after[0] - before[0], after[1] - before[1]) == (price, price)


def test_a_repeated_press_sells_once(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    key = uuid4().hex
    first = sell(client, store, body(sku), key)
    again = sell(client, store, body(sku), key)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json() == again.json()
    # The cart was changed after an answer got lost: the first sale is the sale.
    changed = sell(client, store, body(sku, received_minor=8_000_000), key)
    assert (changed.status_code, code(changed)) == (409, "counter_sale_recorded")
    assert changed.json()["detail"]["order_id"] == first.json()["order_id"]
    # A clerk who never got the answer asks what became of the cart.
    path = f"/api/admin/counter/{store}/sales"
    assert client.get(f"{path}/{key}").json() == first.json()
    missing = client.get(f"{path}/{uuid4().hex}")
    assert (missing.status_code, code(missing)) == (404, "sale_not_found")
    # Another clerk's key is another sale, here without stock.
    colleague = other()
    staff_login(colleague, store)
    assert code(sell(colleague, store, body(sku), key)) == "stock_unavailable"


def test_two_presses_at_the_same_time_sell_once(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    key, barrier = uuid4().hex, Barrier(2)

    def press(_: int) -> Any:
        barrier.wait()
        return sell(client, store, body(sku), key).json()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(press, range(2))
    assert first == second
    assert on_hand(sku, store) == (0, 0)


def test_two_clerks_race_for_the_last_piece(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    colleague = other()
    staff_login(colleague, store)
    barrier = Barrier(2)

    def press(seller: TestClient) -> Any:
        barrier.wait()
        return sell(seller, store, body(sku))

    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(press, [client, colleague]))
    assert sorted(answer.status_code for answer in answers) == [201, 409]
    lost = next(answer for answer in answers if answer.status_code == 409)
    assert code(lost) == "stock_unavailable"
    assert on_hand(sku, store) == (0, 0)


def test_goods_held_for_a_customer_are_not_sold(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    with Session(database_engine()) as db, db.begin():
        row = db.scalars(
            select(Inventory)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.store_id == store)
        ).one()
        row.held = 1
    refused = sell(client, store, body(sku))
    assert (refused.status_code, code(refused)) == (409, "stock_unavailable")


def test_refusals_leave_nothing_behind(desk: Desk) -> None:
    client, sku, store, _ = desk
    closed = sell(client, store, body(sku))
    assert (closed.status_code, code(closed)) == (409, "till_closed")
    open_till(client, store)

    def orders() -> int:
        with Session(database_engine()) as db:
            return db.scalars(select(func.count(Order.id))).one()

    before = orders()
    stale = sell(client, store, body(sku, total_minor=price - 1))
    assert (stale.status_code, code(stale)) == (409, "counter_price_changed")
    assert stale.json()["detail"]["total_minor"] == price
    short = sell(client, store, body(sku, received_minor=price - 1))
    assert (short.status_code, code(short)) == (409, "cash_short")
    unknown = sell(client, store, body("no-such-item"))
    assert (unknown.status_code, code(unknown)) == (404, "unknown_sku")
    two = body(sku)
    two["lines"] *= 2
    assert sell(client, store, two).status_code == 422
    assert sell(client, store, body(sku, email="nobody")).status_code == 422
    assert sell(client, store, body(sku, phone="12")).status_code == 422
    assert sell(client, store, body(sku, quantity=11)).status_code == 422
    with Session(database_engine()) as db, db.begin():
        db.execute(update(Product).where(Product.slug == sku).values(lifecycle="draft"))
    assert code(sell(client, store, body(sku))) == "stock_unavailable"
    assert orders() == before
    assert on_hand(sku, store) == (1, 0)


def test_only_the_own_store_and_only_staff(desk: Desk) -> None:
    client, sku, store, elsewhere = desk
    shift = open_till(client, store)
    order_id = sold(client, store, body(sku))
    neighbour = other()
    staff_login(neighbour, elsewhere)
    shopper = other()
    sign_in(shopper)
    for person, status in ((neighbour, 404), (shopper, 403)):
        calls = [
            person.get(f"/api/admin/till/{store}"),
            person.post(
                f"/api/admin/till/{store}", headers=headers, json={"opening_vnd": 0}
            ),
            person.post(
                f"/api/admin/till/{store}/{shift}/close",
                headers=headers,
                json={"counted_vnd": 0},
            ),
            person.get(f"/api/admin/counter/{store}/items", params={"q": sku}),
            person.get(
                f"/api/admin/counter/{store}/quote",
                params={"locale": "vi", "sku": sku, "quantity": 1},
            ),
            person.get(f"/api/admin/counter/{store}/sales/x"),
            sell(person, store, body(sku)),
            person.get(f"/api/admin/orders/{order_id}/receipt"),
            person.post(
                f"/api/admin/orders/{order_id}/returns",
                headers={**headers, "Idempotency-Key": "x"},
                json={"unit_ids": [str(uuid4())], "reason": "x"},
            ),
            person.post(
                f"/api/admin/orders/{order_id}/warranty-requests",
                headers={**headers, "Idempotency-Key": "x"},
                json={"unit_id": str(uuid4()), "fault": "x"},
            ),
        ]
        assert [call.status_code for call in calls] == [status] * len(calls)
    # An administrator works at every store, a request without our origin nowhere.
    admin = other()
    staff_login(admin, None)
    assert admin.get(f"/api/admin/till/{store}").status_code == 200
    assert (
        client.post(
            f"/api/admin/till/{store}", headers={"Origin": "https://bad.test"}, json={}
        ).status_code
        == 403
    )


def test_counter_session_accepts_the_shop_origin_and_revokes_the_cookie(
    desk: Desk,
) -> None:
    client, _, store, _ = desk
    token = client.cookies[session_cookie]
    path = f"/api/admin/till/{store}"
    assert other().get(path).status_code == 403
    assert client.get("/api/me").json()["role"] == "staff"
    assert client.get(path).status_code == 200
    assert (
        client.post("/api/logout", headers={"Origin": origin + "/"}).status_code == 403
    )
    assert client.get(path).status_code == 200
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert session_cookie not in client.cookies
    assert (
        other()
        .get("/api/me", headers={"Cookie": f"{session_cookie}={token}"})
        .status_code
        == 401
    )


def test_items_are_found_by_name_code_and_bar_code(desk: Desk) -> None:
    client, sku, store, _ = desk
    name = f"Chuông đồng {sku[:6]}"
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        db.add_all(
            ProductTranslation(
                product_id=product.id, locale=locale, name=label, description=""
            )
            for locale, label in (("vi", name), ("en", f"Brass bell {sku[:6]}"))
        )

    def find(term: str) -> list[dict[str, Any]]:
        found = client.get(f"/api/admin/counter/{store}/items", params={"q": term})
        assert found.status_code == 200, found.text
        rows: list[dict[str, Any]] = found.json()
        return rows

    for term in (name, f"chuong dong {sku[:6]}", f"BRASS BELL {sku[:6]}", sku[:12]):
        assert [(row["sku"], row["exact"]) for row in find(term)] == [(sku, False)]
    (exact,) = find(sku.upper())
    assert exact["exact"] and exact["available"] == 1 and exact["unit_vnd"] == price
    assert find("  ") == []

    barcode = str(uuid4().int)[:13]
    entry = {"sku": sku, "barcode": barcode}
    refused = client.put("/api/admin/barcodes", headers=headers, json=entry)
    assert refused.status_code == 403
    admin = other()
    staff_login(admin, None)
    saved = admin.put("/api/admin/barcodes", headers=headers, json=entry)
    assert saved.status_code == 204, saved.text
    (scanned,) = find(barcode)
    assert scanned["exact"] and scanned["sku"] == sku
    # A code of one item never names another one.
    with Session(database_engine()) as db, db.begin():
        product = db.scalars(select(Product).where(Product.slug == sku)).one()
        db.add(
            Variant(
                product_id=product.id,
                bike_id=product.bike_id,
                size="L",
                finish="black",
                options={"size": "L", "finish": "black"},
                sku=f"{sku}-L",
                price_vnd=price,
            )
        )
    for taken in (barcode, sku):
        clash = admin.put(
            "/api/admin/barcodes",
            headers=headers,
            json={"sku": f"{sku}-L", "barcode": taken},
        )
        assert (clash.status_code, code(clash)) == (409, "barcode_taken")
    assert (
        admin.put(
            "/api/admin/barcodes", headers=headers, json={"sku": sku, "barcode": None}
        ).status_code
        == 204
    )
    assert find(barcode) == []


@accessory
def test_a_product_added_by_staff_is_sold_by_its_bar_code(desk: Desk) -> None:
    client, _, store, _ = desk
    admin = other()
    staff_login(admin, None)
    slug = draft(admin)
    assert add(admin, slug, price_vnd=price).status_code == 201
    row = only(admin, slug)
    barcode = f"B{uuid4().int}"[:13]
    entry = {"sku": row["sku"], "barcode": barcode}
    saved = admin.put("/api/admin/barcodes", headers=headers, json=entry)
    assert saved.status_code == 204, saved.text

    # The till would not know which of the two items such a code means.
    second = draft(admin)
    assert code(add(admin, second, sku=barcode.lower())) == "sku_taken"
    assert add(admin, second).status_code == 201
    clash = edit(admin, second, only(admin, second), sku=barcode)
    assert (clash.status_code, code(clash)) == (409, "sku_taken")

    items = f"/api/admin/counter/{store}/items"
    assert client.get(items, params={"q": barcode}).json() == []  # still a draft
    assert publish(admin, slug, without_photo=True).status_code == 200
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(Inventory.variant_id == row["id"], Inventory.store_id == store)
            .values(on_hand=1)
        )
    (scanned,) = client.get(items, params={"q": barcode}).json()
    assert (scanned["sku"], scanned["exact"], scanned["available"]) == (
        row["sku"],
        True,
        1,
    )
    open_till(client, store)
    sold(client, store, body(row["sku"]))
    assert on_hand(row["sku"], store) == (0, 0)
    assert only(admin, slug)["fixed"] == "sold"


def test_the_shift_counts_all_cash_of_the_desk(desk: Desk) -> None:
    client, sku, store, _ = desk
    admin = other()
    staff_login(admin, None)
    shift = open_till(client, store, 500_000)
    again = client.post(
        f"/api/admin/till/{store}", headers=headers, json={"opening_vnd": 1}
    )
    assert (again.status_code, code(again)) == (409, "till_open")
    order_id = sold(client, store, body(sku))
    # Counted blind: a clerk learns the expected sum with the count, not before it.
    assert (
        client.get(f"/api/admin/till/{store}").json()["shift"]["expected_vnd"] is None
    )
    seen = admin.get(f"/api/admin/till/{store}").json()["shift"]
    assert seen["expected_vnd"] == 500_000 + price
    assert seen["takings"] == {
        "counter": price,
        "pickups": 0,
        "deliveries": 0,
        "paid_back": 0,
    }

    # The customer brings it back; the desk pays the cash out of the same till.
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    unit = detail["units"][0]["id"]
    ask = {"unit_ids": [unit], "reason": "Too small", "issue": "change_of_mind"}
    asked = client.post(
        f"/api/admin/orders/{order_id}/returns",
        headers={**headers, "Idempotency-Key": "return"},
        json=ask,
    )
    assert asked.status_code == 201, asked.text
    replayed = client.post(
        f"/api/admin/orders/{order_id}/returns",
        headers={**headers, "Idempotency-Key": "return"},
        json=ask,
    )
    assert replayed.json() == asked.json()
    (claim,) = asked.json()["claim_ids"]
    for person, step in (
        (admin, {"action": "approve", "reason": "ok"}),
        (
            client,
            {
                "action": "receive",
                "condition": "saleable",
                "verified_issue": "unused",
                "reason": "ok",
            },
        ),
        (admin, {"action": "settle", "reason": "ok"}),
    ):
        moved = person.post(
            f"/api/admin/orders/{order_id}/returns/{claim}",
            headers={**headers, "Idempotency-Key": step["action"]},
            json=step,
        )
        assert moved.status_code == 200, moved.text
    assert on_hand(sku, store) == (1, 0)
    (refund,) = admin.get(f"/api/admin/orders/{order_id}").json()["cash_refunds"]
    paid = admin.post(
        f"/api/admin/orders/{order_id}/cash/refunds/{refund['id']}/pay",
        headers={**headers, "Idempotency-Key": "pay"},
        json={"amount_minor": price},
    )
    assert paid.status_code == 200, paid.text

    closed = close_till(client, store, shift, 480_000)
    assert (closed["expected_vnd"], closed["counted_vnd"]) == (500_000, 480_000)
    assert closed["difference_vnd"] == -20_000
    assert closed["takings"]["paid_back"] == price
    twice = client.post(
        f"/api/admin/till/{store}/{shift}/close",
        headers=headers,
        json={"counted_vnd": 500_000},
    )
    assert (twice.status_code, code(twice)) == (409, "till_closed")
    assert code(sell(client, store, body(sku))) == "till_closed"
    # The next shift starts from its own count.
    open_till(client, store, 100)
    past = admin.get(f"/api/admin/till/{store}").json()
    assert past["shift"]["expected_vnd"] == 100
    assert past["past"][0]["id"] == shift
    # Turnover of earlier shifts is for administrators.
    assert len(client.get(f"/api/admin/till/{store}").json()["past"]) == 1


def test_an_exchange_in_the_next_shift_leaves_the_receipt_and_the_cash(
    desk: Desk,
) -> None:
    client, sku, store, elsewhere = desk
    admin = other()
    staff_login(admin, None)
    large = add_size(sku, "L", [store, elsewhere])
    shift = open_till(client, store, 0)
    order_id = sold(client, store, body(sku))
    receipt = f"/api/admin/orders/{order_id}/receipt"
    slip = client.get(receipt).json()
    close_till(client, store, shift, price)
    shift = open_till(client, store, price)

    unit = client.get(f"/api/admin/orders/{order_id}").json()["units"][0]["id"]
    path = f"/api/admin/orders/{order_id}/returns"
    asked = client.post(
        path,
        headers={**headers, "Idempotency-Key": "exchange"},
        json={
            "unit_ids": [unit],
            "reason": "Too small",
            "issue": "change_of_mind",
            "exchange_sku": large,
        },
    )
    assert asked.status_code == 201, asked.text
    (claim,) = asked.json()["claim_ids"]
    passed = {"condition": "saleable", "verified_issue": "unused"}
    for person, step in (
        (admin, {"action": "approve"}),
        (client, {"action": "receive", **passed}),
        (client, {"action": "exchange"}),
    ):
        moved = person.post(
            f"{path}/{claim}",
            headers={**headers, "Idempotency-Key": step["action"]},
            json={**step, "reason": "ok"},
        )
        assert moved.status_code == 200, moved.text
    assert (on_hand(sku, store), on_hand(large, store)) == ((1, 0), (0, 0))
    # The slip says what was paid for on that day, and its lines add up to the total.
    assert client.get(receipt).json() == slip
    assert close_till(client, store, shift, price)["difference_vnd"] == 0


def test_closing_waits_for_a_sale_that_has_started(desk: Desk) -> None:
    """Whatever the order of the two, the count holds every recorded sale."""
    client, sku, store, _ = desk
    colleague = other()
    staff_login(colleague, store)
    shift = open_till(client, store, 0)
    barrier = Barrier(2)

    def selling() -> Any:
        barrier.wait()
        return sell(client, store, body(sku))

    def closing() -> dict[str, Any]:
        barrier.wait()
        return close_till(colleague, store, shift, 0)

    with ThreadPoolExecutor(2) as pool:
        sale, count = pool.submit(selling), pool.submit(closing)
        answer, closed = sale.result(), count.result()
    assert closed["expected_vnd"] == (price if answer.status_code == 201 else 0)
    if answer.status_code != 201:
        assert code(answer) == "till_closed"


def test_web_cash_at_the_desk_waits_for_the_count(desk: Desk) -> None:
    """The lock that keeps a pickup's cash from falling between two shifts."""
    client, _, store, _ = desk
    open_till(client, store, 0)
    from tori.cash import hold_till

    with Session(database_engine()) as counting, Session(database_engine()) as taking:
        with counting.begin():
            assert counting.scalar(
                select(TillShift.id)
                .where(TillShift.store_id == store, TillShift.closed_at.is_(None))
                .with_for_update()
            )
            with pytest.raises(DBAPIError, match="lock timeout"), taking.begin():
                taking.execute(text("SET LOCAL lock_timeout = '200ms'"))
                hold_till(taking, store)
        with taking.begin():
            assert hold_till(taking, store) is not None


@accessory
def test_discount_codes_follow_the_rules_of_the_shop(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    name = add_code(sku, kind="fixed", value=500_125)
    try:
        cart: dict[str, Any] = {"locale": "vi", "sku": sku, "quantity": 1}
        quoted = client.get(
            f"/api/admin/counter/{store}/quote",
            params={**cart, "discount_code": name.lower()},
        )
        assert quoted.status_code == 200, quoted.text
        assert quoted.json()["discount_minor"] == 500_125
        assert quoted.json()["total_minor"] == 6_000_000
        assert quoted.json()["units"] == {sku: price}
        order_id = sold(
            client,
            store,
            body(
                sku,
                total_minor=6_000_000,
                received_minor=6_000_000,
                discount_codes=[name],
            ),
        )
        slip = client.get(f"/api/admin/orders/{order_id}/receipt").json()
        assert (slip["discount_minor"], slip["discount_codes"]) == (500_125, [name])
        changes: list[tuple[dict[str, Any], int]] = [
            ({"discount_code": "NOSUCHCODE"}, 409),
            ({"sku": [sku, sku], "quantity": [1, 1]}, 422),
            ({"sku": [sku, "x"]}, 422),
            ({"quantity": 11}, 422),
            ({"quantity": 2}, 409),
        ]
        for change, status in changes:
            refused = client.get(
                f"/api/admin/counter/{store}/quote", params={**cart, **change}
            )
            assert refused.status_code == status, refused.text
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(DiscountCode).where(DiscountCode.code == name))


def test_a_contact_gets_the_mail_and_the_account_the_order(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    shopper = other()
    email = sign_in(shopper)
    order_id = sold(
        client,
        store,
        body(sku, name="Counter Buyer", email=email.upper(), phone="0901 234 567"),
    )
    assert [mail.purpose for mail in order_mails(UUID(order_id))] == ["confirm_order"]
    found = client.get("/api/admin/orders", params={"q": "+84901234567"}).json()
    assert order_id in [row["id"] for row in found]

    exported = shopper.post("/api/me/export", headers=headers).json()
    (record,) = exported["orders"]
    assert record["id"] == order_id and record["sold_at_counter"]
    assert record["contact"]["name"] == "Counter Buyer"
    assert record["payment"] == {
        "method": "cash_pickup",
        "state": "cash_received",
        "expected_minor": price,
    }

    asked = shopper.post("/api/me/deletion", headers=headers)
    assert asked.status_code == 200, asked.text
    admin = other()
    staff_login(admin, None)
    requests = admin.get("/api/admin/account-deletions").json()
    (row,) = [row for row in requests if row["email"] == email]
    assert row["blockers"] == []
    gone = admin.post(
        f"/api/admin/account-deletions/{row['id']}/confirm", headers=headers
    )
    assert gone.status_code == 204, gone.text
    with Session(database_engine()) as db:
        order = db.get_one(Order, UUID(order_id))
        kept = str(order.snapshot)
        # Any spelling of the number, but not the same digits inside a random id.
        assert "Counter Buyer" not in kept and not re.search(r"901\W*234", kept)
        assert email.casefold() not in kept.casefold()
    # The books keep the sale, and the receipt still prints.
    assert client.get(f"/api/admin/orders/{order_id}/receipt").status_code == 200


def test_a_sale_without_contact_keeps_no_person_and_sends_no_mail(desk: Desk) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    order_id = sold(client, store, body(sku, name=" ", email="", phone=""))
    assert order_mails(UUID(order_id)) == []
    with Session(database_engine()) as db:
        assert "contact" not in db.get_one(Order, UUID(order_id)).snapshot


def test_staff_ask_for_the_warranty_of_a_counter_sale_only(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, sku, store, _ = desk
    open_till(client, store)
    order_id = sold(client, store, body(sku))
    unit = client.get(f"/api/admin/orders/{order_id}").json()["units"][0]["id"]
    key = {**headers, "Idempotency-Key": "warranty"}
    path = f"/api/admin/orders/{order_id}/warranty-requests"
    asked = client.post(path, headers=key, json={"unit_id": unit, "fault": "Creaks"})
    assert asked.status_code == 201, asked.text
    assert (
        client.post(path, headers=key, json={"unit_id": unit, "fault": "Creaks"}).json()
        == asked.json()
    )
    waiting = client.get("/api/admin/warranty-requests").json()
    assert order_id in [row["order_id"] for row in waiting]

    # The owner of a web order asks on the order's own page.
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id.in_(select(Variant.id).where(Variant.sku == sku))
            )
            .values(on_hand=2)
        )
    shopper = other()
    sign_in(shopper)
    slot = test_checkout.pickup_slot(store)
    where = {"pickup_store_id": store, "pickup_slot_id": slot}
    pay = test_checkout.pay_request(shopper, sku, 1, **where)
    quote = shopper.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": pay["checkout_id"],
            "revision": pay["revision"],
            "locale": "vi",
            "payment_method": "cash_pickup",
            **where,
        },
    ).json()
    placed = shopper.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": sku},
        json={
            **pay,
            "quote_id": quote["quote_id"],
            "payment_method": "cash_pickup",
        },
    )
    assert placed.status_code == 201, placed.text
    web = placed.json()["order_id"]
    taken = client.post(
        f"/api/admin/orders/{web}/cash/pickup",
        headers={**headers, "Idempotency-Key": "take"},
        json={"action": "collect", "amount_minor": price},
    )
    assert taken.status_code == 200, taken.text
    detail = client.get(f"/api/admin/orders/{web}").json()
    assert detail["counter"] is None
    unit = detail["units"][0]["id"]
    refused = client.post(
        f"/api/admin/orders/{web}/warranty-requests",
        headers=key,
        json={"unit_id": unit, "fault": "Creaks"},
    )
    assert (refused.status_code, code(refused)) == (409, "customer_asks_online")
    refused = client.post(
        f"/api/admin/orders/{web}/returns",
        headers=key,
        json={"unit_ids": [unit], "reason": "x"},
    )
    assert (refused.status_code, code(refused)) == (409, "customer_asks_online")
    assert client.get(f"/api/admin/orders/{web}/receipt").status_code == 404
    # Its cash lies in the same till.
    admin = other()
    staff_login(admin, None)
    takings = admin.get(f"/api/admin/till/{store}").json()["shift"]["takings"]
    assert (takings["counter"], takings["pickups"]) == (price, price)


def test_downgrade_keeps_cash_counts_and_bar_codes(desk: Desk) -> None:
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_counter_sales"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        connection.execute(text("DELETE FROM till_shifts"))
        connection.execute(text("UPDATE variants SET barcode = NULL"))
        connection.execute(
            text(
                "UPDATE variants SET barcode = '4006381333931'"
                " WHERE id = (SELECT min(id) FROM variants)"
            )
        )
        with (
            pytest.raises(DBAPIError, match="Cannot discard cash counts"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()
        connection.execute(text("UPDATE variants SET barcode = NULL"))
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()
