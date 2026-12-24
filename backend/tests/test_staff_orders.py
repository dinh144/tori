"""Search and filters of the staff order list."""

from unicodedata import normalize
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_checkout import (
    headers,
    origin,
    pay_request,
    pickup_slot,
    staff_login,
)

from tori.db import database_engine
from tori.main import app
from tori.models import Order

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
                assert set(row) == {"id", "state", "payment_reviews", "customer_name"}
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
