"""Search and filters of the staff order list."""

from datetime import datetime, timedelta
from unicodedata import normalize
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session
from test_cash import (
    cash_headers,
    delivery_order,
    delivery_zone,
    pickup_order,
    sign_in,
)
from test_checkout import (
    create_paid_split_delivery,
    headers,
    make_overdue,
    origin,
    pay_request,
    pickup_slot,
    set_price,
    staff_login,
)

from tori.aftercare import capture_for_refund, reserve_refund
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Booking,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Payment,
    Refund,
    Service,
    Shipment,
    Transfer,
    User,
    Variant,
    WorkshopDay,
)
from tori.orders import decide_capture, expire_due
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


def place(sku: str, store: int, state: str, **contact: str) -> UUID:
    """An order for pickup at one store, with this contact."""
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as buyer:
        body = pay_request(
            buyer, sku, 1, pickup_store_id=store, pickup_slot_id=pickup_slot(store)
        )
        placed = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={**body, **contact},
        )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        db.get_one(Order, order_id).state = state
    return order_id


def shown_status(client: TestClient, order_id: UUID) -> str:
    """The payment status, which the list and the page of the order must agree on."""
    [row] = client.get("/api/admin/orders", params={"q": str(order_id)}).json()
    page = client.get(f"/api/admin/orders/{order_id}").json()
    assert page["payment_status"] == row["payment_status"]
    status: str = row["payment_status"]
    return status


def hold_refunds(order_id: UUID) -> None:
    """Every refund and the payment wait for a check, a refund under its amount."""
    with Session(database_engine()) as db, db.begin():
        db.get_one(Payment, order_id).review_reason = "payment"
        for refund in db.scalars(select(Refund).where(Refund.order_id == order_id)):
            refund.status = "needs_review"
            refund.review_reason = str(refund.amount_minor)


def shown_reasons(client: TestClient, order_id: UUID) -> list[str]:
    [row] = client.get("/api/admin/orders", params={"q": str(order_id)}).json()
    reasons: list[str] = row["payment_reviews"]
    page = client.get(f"/api/admin/orders/{order_id}").json()
    assert page["payment_reviews"] == reasons
    return reasons


def test_desk_shows_each_store_its_refunds_and_when_all_is_cancelled(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores)
    path, desk = f"/api/orders/{order_id}", f"/api/admin/orders/{order_id}"
    refunds = [
        {"amount_minor": 6_500_125, "status": "due", "includes_delivery_fee": False},
        {"amount_minor": 6_650_125, "status": "due", "includes_delivery_fee": True},
    ]
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as one,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as two,
    ):
        staff_login(admin, None)
        staff_login(one, stores[0])
        staff_login(two, stores[1])

        def shown(client: TestClient) -> list[dict[str, object]]:
            data = client.get(desk).json()
            assert data["currency"] == "VND"
            assert data["payment_method"] == "card"
            if client is not admin:
                assert data["total_minor"] is None
                assert data["customer_email"] is None
            return sorted(data["refunds"], key=lambda row: row["amount_minor"])

        def cancelled() -> set[bool]:
            """What the customer's page and list, the desk pages and lists say."""
            lists = [
                client.get("/api/admin/orders", params={"q": str(order_id)}).json()[0]
                for client in (admin, one, two)
            ]
            lists.append(buyer.get("/api/me/orders").json()[0])
            pages = [client.get(desk).json() for client in (admin, one, two)]
            return {
                row["cancelled"] for row in (buyer.get(path).json(), *lists, *pages)
            }

        assert shown(admin) == shown(one) == shown(two) == []
        delivery = one.get(desk).json()["delivery"]
        assert delivery["address"] == "Example address"
        assert delivery["phone"]
        assert cancelled() == {False}
        units = admin.get(desk).json()["units"]
        assert {row["can_hand_over"] for row in units} == {False}
        for done, store in enumerate(stores[:2]):
            order = buyer.get(path).json()
            shipments = {
                row["store_id"]: row["id"]
                for row in admin.get(desk).json()["shipments"]
            }
            response = buyer.post(
                f"{path}/cancel",
                headers={**headers, "Idempotency-Key": uuid4().hex},
                json={
                    "revision": order["revision"],
                    "shipment_ids": [shipments[store]],
                },
            )
            assert response.status_code == 200, response.text
            assert shown(admin) == refunds[: done + 1]
            assert cancelled() == {done == 1}
        assert shown(one) == refunds[:1]
        assert shown(two) == refunds[1:]
        hold_refunds(order_id)
        assert shown_reasons(admin, order_id) == ["6500125", "6650125", "payment"]
        assert shown_reasons(one, order_id) == ["6500125", "payment"]
        assert shown_reasons(two, order_id) == ["6650125", "payment"]


def test_a_store_sees_only_its_part_of_a_refund_for_two_stores(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores)
    path = f"/api/orders/{order_id}"
    order = buyer.get(path).json()
    with Session(database_engine()) as db, db.begin():
        # Different prices, so that the part of one store is not that of the other.
        first, second = db.scalars(
            select(OrderUnit)
            .join(Shipment, OrderUnit.shipment_id == Shipment.id)
            .where(Shipment.order_id == order_id)
            .order_by(Shipment.store_id)
        )
        for unit, more in ((first, 1_000), (second, -1_000)):
            unit.gross_minor += more
            unit.net_minor += more
    response = buyer.post(
        f"{path}/cancel",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={
            "revision": order["revision"],
            "shipment_ids": [row["id"] for row in order["shipments"]],
        },
    )
    assert response.status_code == 200, response.text
    for store, amount, fee in (
        (None, 13_150_250, True),
        (stores[0], 6_501_125, False),
        (stores[1], 6_499_125, False),
    ):
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as desk:
            staff_login(desk, store)
            assert desk.get(f"/api/admin/orders/{order_id}").json()["refunds"] == [
                {"amount_minor": amount, "status": "due", "includes_delivery_fee": fee}
            ]


def test_a_store_sees_the_refund_of_its_own_visit_and_not_of_the_delivery_fee_alone(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores, workshop=True)
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        assert visit.store_id == stores[0]
        day = db.get_one(WorkshopDay, (stores[0], visit.day))
        db.add(WorkshopDay(store_id=stores[1], day=visit.day, intervals=day.intervals))
        db.flush()
        values = {
            column.key: getattr(visit, column.key)
            for column in inspect(Booking).column_attrs
        }
        other = Booking(**{**values, "id": uuid4(), "store_id": stores[1]})
        db.add(other)
        db.flush()
        capture = capture_for_refund(db, order)
        for amount, fee, visit_id in ((1, 0, visit.id), (2, 0, other.id), (0, 3, None)):
            reserve_refund(
                db,
                order,
                capture,
                uuid4().hex,
                [],
                fee,
                service_amount=amount,
                booking_id=visit_id,
            )
    hold_refunds(order_id)
    for store, amounts in ((None, [1, 2, 3]), (stores[0], [1]), (stores[1], [2])):
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as desk:
            staff_login(desk, store)
            refunds = desk.get(f"/api/admin/orders/{order_id}").json()["refunds"]
            assert sorted(row["amount_minor"] for row in refunds) == amounts
            assert shown_reasons(desk, order_id) == [*map(str, amounts), "payment"]


def test_a_store_sees_the_whole_refund_of_a_payment_that_was_not_kept(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    twice = create_paid_split_delivery(buyer, sku, stores)

    def set_stock(count: int) -> None:
        with Session(database_engine()) as db, db.begin():
            variant = select(Variant.id).where(Variant.sku == sku)
            db.execute(
                update(Inventory)
                .where(Inventory.variant_id.in_(variant))
                .values(on_hand=count)
            )

    set_stock(1)
    late = place(sku, stores[0], "pending")
    make_overdue(late)
    expire_due(database_engine())
    set_stock(0)
    for order_id, amount, seen_by in (
        (twice, 13_150_250, stores[:2]),
        (late, 6_500_125, stores[:1]),
    ):
        with Session(database_engine()) as db, db.begin():
            assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == (
                "reversal"
            )
        for store in (None, *stores[:2]):
            with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as desk:
                staff_login(desk, store)
                page = desk.get(f"/api/admin/orders/{order_id}")
                if store is not None and store not in seen_by:
                    assert page.status_code == 404
                    continue
                refunds = page.json()["refunds"]
                assert [row["amount_minor"] for row in refunds] == [amount]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_order_search_and_filters_stay_inside_store_rights(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    mark = sku[:12]
    here = place(
        sku,
        stores[0],
        "kept",
        name=f"Nguyễn Văn {mark}",
        email=f"an_{mark}@example.test",
        phone="0901 234 567",
    )
    there = place(
        sku,
        stores[1],
        "pending",
        name=f"Trần Thị {mark}",
        email=f"binh.{mark}@example.test",
        phone="+84 907 654 321",
    )
    with (
        TestClient(app, base_url=origin, client=(f"adm-{sku}", 5000)) as admin,
        TestClient(app, base_url=origin, client=(f"stf-{sku}", 5000)) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])

        def found(client: TestClient, **params: str | int) -> set[UUID]:
            answer = client.get("/api/admin/orders", params={"limit": 100, **params})
            assert answer.status_code == 200, answer.text
            rows = {UUID(row["id"]): row for row in answer.json()}
            for row in rows.values():
                assert set(row) == {
                    "id",
                    "state",
                    "cancelled",
                    "payment_reviews",
                    "demo",
                    "customer_name",
                    "placed_at",
                    "currency",
                    "total_minor",
                    "name_en",
                    "name_vi",
                    "item_count",
                    "fulfilment",
                    "payment_status",
                }
                assert client is admin or row["total_minor"] is None
            for order_id, name in ((here, "Nguyễn Văn"), (there, "Trần Thị")):
                if order_id in rows:
                    assert rows[order_id]["customer_name"] == f"{name} {mark}"
            # The name is the only contact detail in the list.
            assert f"{mark}@example.test" not in answer.text
            # Other tests leave orders behind with their own contacts.
            return rows.keys() & {here, there}

        assert found(admin, q=mark) == {here, there}
        for term in (
            str(here),
            str(here).upper()[:13],
            str(here).upper()[:8],
            f"  nguyễn văn {mark} ",
            f"AN_{mark}@example",
        ):
            assert found(admin, q=term) == {here}, term
            assert found(staff, q=term) == {here}, term
        # However the customer or the staff member writes the number.
        for number in ("0901234567", "+84 901 234 567", "0901.234.567", "234567"):
            assert here in found(admin, q=number), number
            assert there not in found(admin, q=number), number
        assert there in found(admin, q="0907654321")
        # Wildcards are plain characters, and digits in a name search no phone.
        assert found(admin, q=f"%{mark}") == set()
        assert found(admin, q=f"binh_{mark}") == set()
        assert found(admin, q="Nobody 0901234567") == set()

        for term in (str(there), f"Trần Thị {mark}", f"binh.{mark}", "0907654321"):
            assert there not in found(staff, q=term), term
        own_store = staff.get("/api/admin/orders", params={"limit": 100})
        assert f"Nguyễn Văn {mark}" in own_store.text
        assert f"Trần Thị {mark}" not in own_store.text

        assert found(admin, q=mark, state="kept") == {here}
        assert found(admin, q=mark, state="closed") == set()
        assert found(admin, q=mark, store_id=stores[0]) == {here}
        assert found(admin, q=mark, store_id=stores[1]) == {there}
        assert found(admin, q=mark, store_id=stores[1], state="kept") == set()
        assert found(staff, q=mark, store_id=stores[0]) == {here}
        refused = staff.get("/api/admin/orders", params={"store_id": stores[1]})
        assert refused.status_code == 404
        assert refused.json()["detail"] == {"code": "fulfilment_not_found"}
        # A deleted account leaves its orders without a contact.
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, there)
            order.snapshot = {k: v for k, v in order.snapshot.items() if k != "contact"}
        nameless = admin.get("/api/admin/orders", params={"q": str(there)}).json()
        assert [row["customer_name"] for row in nameless] == [None]
        for bad in ({"state": "lost"}, {"store_id": 0}, {"q": "x" * 321}):
            assert admin.get("/api/admin/orders", params=bad).status_code == 422, bad


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_order_search_by_name_ignores_accents(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    mark = sku[:12]
    # One customer typed the marks apart from the letters, the other none at all.
    names = (normalize("NFD", f"Đặng Nguyễn {mark}"), f"DANG NGUYEN {mark}")
    orders = {
        place(sku, store, "kept", name=name)
        for store, name in zip(stores, names, strict=True)
    }
    with TestClient(app, base_url=origin, client=(f"adm-{sku}", 5000)) as admin:
        staff_login(admin, None)
        for typed in ("đặng nguyễn", "dang nguyen", "ĐẶNG NGUYỄN", "Đang nguyên"):
            for term in (f"{typed} {mark}", normalize("NFD", f"{typed} {mark}")):
                answer = admin.get("/api/admin/orders", params={"q": term})
                assert {UUID(row["id"]) for row in answer.json()} == orders, term


def test_order_date_on_the_list_and_the_customer_page_and_total_for_administrators(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    placed = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": uuid4().hex}, json=body
    )
    order_id = placed.json()["order_id"]
    engine = database_engine()
    with Session(engine) as db:
        saved = db.get_one(Order, UUID(order_id))
        at, total = datetime.fromisoformat(saved.snapshot["reserved_at"]), 6_500_125
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])

        def shown(client: TestClient, path: str) -> tuple[datetime | None, object]:
            data = client.get(path, params={"q": order_id}).json()
            row = data[0] if isinstance(data, list) else data
            day = row["placed_at"]
            return day and datetime.fromisoformat(day), row.get("total_minor")

        listed = "/api/admin/orders"
        assert shown(admin, listed) == (at, total)
        # Order values add up to revenue, which one store cannot see.
        assert shown(staff, listed) == (at, None)
        assert shown(buyer, f"/api/orders/{order_id}") == (at, total)
        detail = f"/api/admin/orders/{order_id}"
        admin_detail = admin.get(detail).json()
        assert admin_detail["customer_email"] == body["email"]
        assert admin_detail["customer_phone"] == body["phone"]
        assert admin_detail["total_minor"] == total
        staff_detail = staff.get(detail).json()
        assert staff_detail["total_minor"] == total
        assert staff_detail["payment_method"] == "card"
        assert staff_detail["payment_status"] == "unpaid"
        assert staff_detail["amount_due_minor"] == total
        assert staff_detail["customer_email"] is None
        assert staff_detail["customer_phone"] is None

        statements: list[str] = []

        def count(*args: object) -> None:
            statements.append(str(args[2]))

        event.listen(engine, "before_cursor_execute", count)
        try:
            admin.get(listed, params={"q": order_id, "limit": 1})
            one = len(statements)
            admin.get(listed, params={"limit": 100})
        finally:
            event.remove(engine, "before_cursor_execute", count)
        # The session, its second look and last use, the rows, their reviews and what was cancelled.
        assert one <= 6 and len(statements) - one <= 6

        # An order from before the time was stored has no date to show.
        with Session(engine) as db, db.begin():
            saved = db.get_one(Order, UUID(order_id))
            saved.snapshot = {
                key: value
                for key, value in saved.snapshot.items()
                if key != "reserved_at"
            }
        assert shown(admin, listed) == (None, total)
        assert shown(buyer, f"/api/orders/{order_id}") == (None, total)


def test_accounts_are_found_by_email_and_by_the_name_on_an_order(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    mark = sku[:12]
    email = sign_in(buyer)
    order_id = place(sku, stores[0], "kept", name=f"Đặng Ánh {mark}")
    with Session(database_engine()) as db, db.begin():
        user = db.scalars(select(User).where(User.email == email)).one()
        db.get_one(Order, order_id).principal = user.id
    with TestClient(app, base_url=origin, client=(f"adm-{sku}", 5000)) as admin:
        staff_login(admin, None)

        def found(q: str) -> list[str]:
            answer = admin.get("/api/admin/users", params={"q": q})
            return [row["email"] for row in answer.json()]

        assert found(f"  {email.upper()} ") == found(f"dang anh {mark}") == [email]
        assert found(f"%{mark}") == []


def test_the_staff_list_is_newest_first_on_every_page(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    mark = sku[:12]
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id.in_(select(Variant.id).where(Variant.sku == sku))
            )
            .values(on_hand=9)
        )
    placed = [
        place(sku, stores[index % 2], "kept", name=f"Lan {mark}") for index in range(4)
    ]
    with Session(database_engine()) as db, db.begin():
        # Neither a later deadline nor a payment to check moves an old order up.
        db.get_one(Order, placed[0]).deadline += timedelta(days=9)
        db.get_one(Payment, placed[1]).review_reason = "unknown_refund"
        # Two orders of one moment keep one order between the pages.
        same = db.get_one(Order, placed[3])
        same.snapshot = {
            **same.snapshot,
            "reserved_at": db.get_one(Order, placed[2]).snapshot["reserved_at"],
        }
    with TestClient(app, base_url=origin, client=(f"adm-{sku}", 5000)) as admin:
        staff_login(admin, None)
        shown = [
            UUID(row["id"])
            for offset in (0, 2)
            for row in admin.get(
                "/api/admin/orders", params={"q": mark, "limit": 2, "offset": offset}
            ).json()
        ]
    assert shown == [*sorted(placed[2:]), placed[1], placed[0]]


def test_a_store_reads_refunded_once_its_whole_part_is_back(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores, workshop=True)
    engine = database_engine()

    def refund(units: list[UUID], visit: UUID | None = None) -> None:
        with Session(engine) as db, db.begin():
            order = db.get_one(Order, order_id)
            sale = capture_for_refund(db, order)
            service = db.get_one(Booking, visit).net_minor if visit else 0
            goods = [db.get_one(OrderUnit, unit) for unit in units]
            made = reserve_refund(
                db,
                order,
                sale,
                uuid4().hex,
                goods,
                service_amount=service,
                booking_id=visit,
            )
            assert made is not None
            made.status = "succeeded"

    with Session(engine) as db, db.begin():
        first, second = db.scalars(
            select(OrderUnit.id)
            .join(Shipment, OrderUnit.shipment_id == Shipment.id)
            .where(Shipment.order_id == order_id)
            .order_by(Shipment.store_id)
        )
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        assert visit.store_id == stores[0]
        assert visit.net_minor > 0
        visit_id = visit.id
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as one,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as two,
    ):
        for client, store in ((admin, None), (one, stores[0]), (two, stores[1])):
            staff_login(client, store)

        def shown() -> list[str]:
            return [shown_status(client, order_id) for client in (admin, one, two)]

        refund([first])
        # The first store still keeps the money for its visit.
        assert shown() == ["partly_refunded", "partly_refunded", "paid"]
        refund([], visit_id)
        assert shown() == ["partly_refunded", "refunded", "paid"]
        refund([second])
        # Only the delivery fee, which is no store's, was kept.
        assert shown() == ["partly_refunded", "refunded", "refunded"]


def test_one_refund_over_two_stores_is_split_and_waits_for_both(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = create_paid_split_delivery(buyer, sku, stores)
    with Session(database_engine()) as db, db.begin():
        units = db.scalars(
            select(OrderUnit)
            .join(Shipment, OrderUnit.shipment_id == Shipment.id)
            .where(Shipment.order_id == order_id)
            .order_by(Shipment.store_id)
        ).all()
        order = db.get_one(Order, order_id)
        sale = capture_for_refund(db, order)
        # The second item goes back only in part here.
        made = reserve_refund(
            db, order, sale, uuid4().hex, list(units), at_most=6_500_125 + 1_000
        )
        assert made is not None
        refund_id = made.id
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as one,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as two,
    ):
        desks = (admin, one, two)
        for client, store in zip(desks, (None, *stores[:2]), strict=True):
            staff_login(client, store)
        for client, amount in zip(desks, (6_501_125, 6_500_125, 1_000), strict=True):
            page = client.get(f"/api/admin/orders/{order_id}").json()
            assert [row["amount_minor"] for row in page["refunds"]] == [amount]
            # The customer paid, so a refund on its way leaves nothing to collect.
            assert page["amount_due_minor"] == 0
            assert shown_status(client, order_id) == "refund_due"
        with Session(database_engine()) as db, db.begin():
            db.get_one(Refund, refund_id).status = "succeeded"
        assert [shown_status(client, order_id) for client in desks] == [
            "partly_refunded",
            "refunded",
            "partly_refunded",
        ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_refused_cash_delivery_leaves_nothing_due(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 800_000)
    delivery_zone(sku, stores[0])
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as staff:
        staff_login(staff, stores[0])
        order_id, path, amount = delivery_order(buyer, sku, staff)
        desk = f"/api/admin/orders/{order_id}"
        assert staff.get(desk).json()["amount_due_minor"] == amount
        refused = staff.post(
            f"{path}/cash",
            headers=cash_headers("refuse"),
            json={"action": "refuse", "reason": "Changed mind"},
        )
        assert refused.status_code == 200, refused.text
        page = staff.get(desk).json()
        assert (page["state"], page["cash"]["state"]) == ("kept", "void")
        assert page["amount_due_minor"] == 0


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_only_the_store_that_hands_over_sees_the_cash_due(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    order_id, amount = pickup_order(buyer, sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        sent = Transfer(
            order_id=order_id,
            source_store_id=stores[1],
            destination_store_id=stores[0],
            status="arrived",
        )
        db.add(sent)
        db.flush()
        unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).one()
        unit.source_store_id, unit.transfer_id = stores[1], sent.id

    def check() -> None:
        for store in (None, *stores[:2]):
            with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as desk:
                staff_login(desk, store)
                page = desk.get(f"/api/admin/orders/{order_id}").json()
                due = None if store == stores[1] else amount
                assert page["amount_due_minor"] == due
                assert (page["cash"] and page["cash"]["amount_minor"]) == due
                assert (page["cash_deadline"] is None) == (due is None)

    check()
    # A visit at the other store does not hide the cash from the pickup store.
    with Session(database_engine()) as db, db.begin():
        starts = database_time(db) + timedelta(days=400)
        day = starts.astimezone(local_time).date()
        db.merge(WorkshopDay(store_id=stores[1], day=day, intervals=[[480, 1020]]))
        db.flush()
        db.add(
            Booking(
                id=uuid4(),
                order_id=order_id,
                service_code="quick-check",
                service_revision=1,
                name="Quick Check",
                store_id=stores[1],
                day=day,
                starts_at=starts,
                ends_at=starts + timedelta(hours=1),
                state="booked",
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={},
            )
        )
    check()


def test_an_old_payment_to_check_is_counted_and_found_behind_newer_orders(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    mark = sku[:12]
    old = place(sku, stores[0], "kept", name=f"Lan {mark}")
    there = place(sku, stores[1], "pending", name=f"Lan {mark}")
    path = "/api/admin/payment-reviews"
    with (
        TestClient(app, base_url=origin, client=(f"adm-{sku}", 5000)) as admin,
        TestClient(app, base_url=origin, client=(f"one-{sku}", 5000)) as one,
        TestClient(app, base_url=origin, client=(f"two-{sku}", 5000)) as two,
    ):
        assert admin.get(path).status_code == 403
        staff_login(admin, None)
        staff_login(one, stores[0])
        staff_login(two, stores[1])

        def count(client: TestClient, **params: int) -> int:
            answer = client.get(path, params=params)
            assert answer.status_code == 200, answer.text
            number: int = answer.json()["count"]
            return number

        def found(client: TestClient, **params: str | int) -> list[UUID]:
            answer = client.get("/api/admin/orders", params=params)
            assert answer.status_code == 200, answer.text
            return [UUID(row["id"]) for row in answer.json()]

        # The database keeps the orders of other tests, so count what is new.
        everywhere, here, elsewhere = count(admin), count(one), count(two)
        # An administrator also counts a refund there that is not of the store.
        store = count(admin, store_id=stores[0])
        with Session(database_engine()) as db, db.begin():
            db.get_one(Payment, old).review_reason = "settlement_mismatch"
            saved = db.get_one(Order, old).snapshot
            placed = datetime.fromisoformat(saved["reserved_at"])
            for minutes in range(1, 31):
                later = (placed + timedelta(minutes=minutes)).isoformat()
                copy_order(db, old, snapshot={**saved, "reserved_at": later})
        first = found(admin, q=mark)
        assert len(first) == 25
        assert old not in first
        assert found(admin, q=mark, state="payment_review") == [old]
        checks: dict[str, str | int] = {"q": mark, "state": "payment_review"}
        assert found(one, **checks) == [old]
        assert found(two, **checks) == []
        assert found(admin, **checks, store_id=stores[1]) == []
        assert count(admin) == everywhere + 1
        assert (count(one), count(two)) == (here + 1, elsewhere)
        assert count(admin, store_id=stores[0]) == store + 1
        assert count(admin, store_id=stores[1]) == elsewhere
        assert one.get(path, params={"store_id": stores[1]}).status_code == 404

        # A held refund is one too, only for the store whose items it pays back.
        with Session(database_engine()) as db, db.begin():
            db.get_one(Payment, old).review_reason = None
            order = db.get_one(Order, there)
            unit = db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == there)
            ).one()
            amount = db.get_one(Payment, there).expected_minor
            decide_capture(db, there, uuid4().hex, amount, order.currency)
            sale = capture_for_refund(db, order)
            refund = reserve_refund(db, order, sale, uuid4().hex, [unit])
            assert refund is not None
            refund.status = "blocked"
        assert found(one, **checks) == []
        assert found(two, **checks) == [there]
        assert (count(one), count(two)) == (here, elsewhere + 1)


def test_the_staff_list_says_what_was_bought_and_paid(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores, workshop=True)
    engine = database_engine()
    with Session(engine) as db, db.begin():
        name = db.scalar(select(OrderLine.name).where(OrderLine.order_id == order_id))
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])

        def row(client: TestClient) -> tuple[object, ...]:
            [found] = client.get(
                "/api/admin/orders", params={"q": str(order_id)}
            ).json()
            return tuple(
                found[key]
                for key in ("name_vi", "item_count", "fulfilment", "payment_status")
            )

        assert row(admin) == (name, 2, "delivery", "paid")
        # Each store sends one of the two items, and sees only that one.
        assert row(staff) == (name, 1, "delivery", "paid")
        for state, status in (("deposit_paid", "deposit_paid"), ("created", "unpaid")):
            with Session(engine) as db, db.begin():
                db.get_one(Payment, order_id).state = state
            assert row(admin)[3] == row(staff)[3] == status
        with Session(engine) as db, db.begin():
            db.get_one(Payment, order_id).state = "captured"
            order = db.get_one(Order, order_id)
            sale = capture_for_refund(db, order)
            reserve_refund(db, order, sale, uuid4().hex, [], delivery_fee=1000)
        # The refund is of no store's item, so only the administrator sees it wait.
        assert row(admin)[3] == "refund_due"
        assert row(staff)[3] == "paid"


def test_the_account_list_says_which_orders_have_a_bike(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores)
    [row] = buyer.get("/api/me/orders").json()
    assert row["has_bike"] is True
    page = buyer.get(f"/api/orders/{order_id}").json()
    assert row["payment_status"] == page["payment_status"] == "paid"
    # Only the line of a bike records a frame size, see handover.cards.
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OrderLine).where(OrderLine.order_id == order_id).values(size=None)
        )
    [row] = buyer.get("/api/me/orders").json()
    assert row["has_bike"] is False


def test_the_account_list_tells_orders_apart(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores, workshop=True)

    def shown() -> tuple[object, ...]:
        [row] = buyer.get("/api/me/orders").json()
        return row["placed_at"], row["name_en"], row["name_vi"], row["item_count"]

    page = buyer.get(f"/api/orders/{order_id}").json()
    name = page["lines"][0]["name"]
    assert shown() == (page["placed_at"], name, name, 2)

    # An order of only a visit is named by its service, in both languages.
    with Session(database_engine()) as db, db.begin():
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        alone = Order(
            **{
                column.key: getattr(db.get_one(Order, order_id), column.key)
                for column in inspect(Order).column_attrs
                if column.key not in ("id", "request_key", "state")
            },
            id=uuid4(),
            state="closed",
            request_key=uuid4().hex,
        )
        alone.snapshot = {
            key: value for key, value in alone.snapshot.items() if key != "reserved_at"
        }
        db.add(alone)
        db.flush()
        visit.order_id = alone.id
        visit_order = str(alone.id)
    rows = {row["order_id"]: row for row in buyer.get("/api/me/orders").json()}
    row = rows[visit_order]
    assert (row["placed_at"], row["item_count"]) == (None, 0)
    assert (row["name_en"], row["name_vi"]) == ("Quick Check", "Kiểm tra nhanh")


def copy_order(db: Session, order_id: UUID, **changes: object) -> UUID:
    """The order again without its items: closed, so nothing waits for its payment."""
    saved = db.get_one(Order, order_id)
    values = {
        column.key: getattr(saved, column.key) for column in inspect(Order).column_attrs
    }
    new = {"id": uuid4(), "request_key": uuid4().hex, "state": "closed"}
    copy = Order(**{**values, **new, **changes})
    db.add(copy)
    db.flush()
    return copy.id


def test_the_account_list_starts_with_the_newest_order(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores)
    with Session(database_engine()) as db, db.begin():
        saved = db.get_one(Order, order_id)
        placed = datetime.fromisoformat(saved.snapshot["reserved_at"])
        # The time to pay runs the other way: a card gets minutes, cash gets days.
        undated = {k: v for k, v in saved.snapshot.items() if k != "reserved_at"}
        expected = [str(order_id)]
        for days in (1, 2, None):
            moved = timedelta(days=days or 3)
            expected.append(
                str(
                    copy_order(
                        db,
                        order_id,
                        deadline=saved.deadline + moved,
                        snapshot=undated
                        if days is None
                        else {**undated, "reserved_at": (placed - moved).isoformat()},
                    )
                )
            )
    assert [row["order_id"] for row in buyer.get("/api/me/orders").json()] == expected


def test_the_account_list_names_the_bike_then_the_dearest_item(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores)
    with Session(database_engine()) as db, db.begin():
        bike = db.scalars(select(OrderLine).where(OrderLine.order_id == order_id)).one()
        bike.name = "Bike"
        others = db.scalars(
            select(Variant.id).where(Variant.id != bike.variant_id).limit(2)
        ).all()
        # The lowest ids: the order of the ids says nothing about the items.
        for number, (name, price) in enumerate((("Bottle", 1), ("Trainer", 2))):
            db.add(
                OrderLine(
                    id=UUID(int=uuid4().int >> 64 << 2 | number),
                    order_id=order_id,
                    variant_id=others[number],
                    sku=name,
                    name=name,
                    options={},
                    quantity=1,
                    unit_minor=bike.unit_minor + price,
                )
            )
    [row] = buyer.get("/api/me/orders").json()
    assert (row["name_en"], row["name_vi"]) == ("Bike", "Bike")
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OrderLine).where(OrderLine.order_id == order_id).values(size=None)
        )
    [row] = buyer.get("/api/me/orders").json()
    assert (row["name_en"], row["name_vi"]) == ("Trainer", "Trainer")


def test_the_account_list_reads_the_services_once(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    sign_in(buyer)
    order_id = create_paid_split_delivery(buyer, sku, stores, workshop=True)
    engine = database_engine()
    with Session(engine) as db:
        services = db.scalars(select(Service).order_by(Service.code)).all()
    assert len(services) >= 3
    expected: dict[str, tuple[str, str]] = {}

    def add_visit(name: str, service: Service) -> str:
        with Session(engine) as db, db.begin():
            visit = db.scalars(
                select(Booking).where(Booking.order_id == order_id)
            ).one()
            values = {
                column.key: getattr(visit, column.key)
                for column in inspect(Booking).column_attrs
            }
            alone = copy_order(db, order_id)
            new = {"id": uuid4(), "order_id": alone, "state": "cancelled"}
            db.add(
                Booking(**{**values, **new, "service_code": service.code, "name": name})
            )
        return str(alone)

    def statements() -> int:
        seen: list[str] = []

        def count(*args: object) -> None:
            seen.append(str(args[2]))

        event.listen(engine, "before_cursor_execute", count)
        try:
            rows = buyer.get("/api/me/orders").json()
        finally:
            event.remove(engine, "before_cursor_execute", count)
        names = {row["order_id"]: (row["name_en"], row["name_vi"]) for row in rows}
        assert {key: names[key] for key in expected} == expected
        return len(seen)

    first, *others = services
    expected[add_visit(first.name_en, first)] = (first.name_en, first.name_vi)
    one = statements()
    for service in others:
        expected[add_visit(service.name_en, service)] = (
            service.name_en,
            service.name_vi,
        )
    # The visit after an accepted quote keeps its own name.
    expected[add_visit("Repair", first)] = ("Repair", "Sửa xe")
    assert statements() == one
