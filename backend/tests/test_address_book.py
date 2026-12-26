from datetime import timedelta
from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_account_deletion import requested, traces
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import headers, origin, pay_request, set_price, staff_login

from tori.db import database_engine
from tori.main import app
from tori.models import (
    CustomerAddress,
    DeliveryCoverage,
    DeliveryLocality,
    Order,
    User,
)
from tori.models import Session as LoginSession

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
accessory = pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)


def visitor(name: str) -> TestClient:
    return TestClient(app, base_url=origin, client=(name, 5000), headers=headers)


def add_locality(code: str, store_id: int, *, active: bool = True) -> None:
    with Session(database_engine()) as db, db.begin():
        if db.get(DeliveryLocality, code) is None:
            db.add(DeliveryLocality(code=code, active=active))
            db.flush()
        else:
            db.execute(
                update(DeliveryLocality)
                .where(DeliveryLocality.code == code)
                .values(active=active)
            )
        if active and db.get(DeliveryCoverage, (code, store_id)) is None:
            db.add(DeliveryCoverage(locality=code, store_id=store_id, lead_days=1))


def sample_payload(locality: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "label": "Nhà riêng",
        "recipient_name": "Nguyễn Minh Tuệ",
        "phone": "0901234567",
        "locality": locality,
        "ward": "Phường Hoàn Kiếm",
        "street": "12 Hàng Đào",
        "is_default": False,
    }
    payload.update(overrides)
    return payload


def test_address_book_requires_customer_session_and_origin(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, _, stores = checkout_data
    guest = visitor(f"guest-{uuid4().hex}")
    staff = visitor(f"staff-{uuid4().hex}")
    admin = visitor(f"admin-{uuid4().hex}")
    staff_login(staff, stores[0])
    staff_login(admin, None)

    for client in (guest, staff, admin):
        assert client.get("/api/me/addresses").status_code == 401
        assert (
            client.post("/api/me/addresses", json=sample_payload("ha-noi")).status_code
            == 401
        )
        assert (
            client.put(
                f"/api/me/addresses/{uuid4()}", json=sample_payload("ha-noi")
            ).status_code
            == 401
        )
        assert client.post(f"/api/me/addresses/{uuid4()}/default").status_code == 401
        assert client.delete(f"/api/me/addresses/{uuid4()}").status_code == 401

    buyer = visitor(f"buyer-{uuid4().hex}")
    sign_in(buyer)
    no_origin = TestClient(app, base_url=origin, client=("no-origin", 5000))
    no_origin.cookies.update(buyer.cookies)
    assert (
        no_origin.post("/api/me/addresses", json=sample_payload("ha-noi")).status_code
        == 403
    )


def test_address_book_crud_default_and_ordering(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    loc_a, loc_b = f"loc-a-{sku}", f"loc-b-{sku}"
    add_locality(loc_a, stores[0])
    add_locality(loc_b, stores[0])

    buyer = visitor(f"crud-{uuid4().hex}")
    sign_in(buyer)
    listed = buyer.get("/api/me/addresses")
    assert listed.status_code == 200
    assert listed.headers["Cache-Control"] == "no-store"
    assert listed.json() == []

    first = buyer.post(
        "/api/me/addresses",
        json=sample_payload(loc_a, label="  Nhà  ", street="  12 Lê Lợi  "),
    )
    assert first.status_code == 201, first.text
    first_data = first.json()
    assert first_data["label"] == "Nhà"
    assert first_data["street"] == "12 Lê Lợi"
    assert first_data["is_default"] is False

    second = buyer.post(
        "/api/me/addresses",
        json=sample_payload(
            loc_b,
            label="",
            ward="   ",
            recipient_name="Trần An",
            street="99 Nguyễn Huệ",
            is_default=True,
        ),
    )
    assert second.status_code == 201, second.text
    second_data = second.json()
    assert second_data["label"] is None
    assert second_data["ward"] is None
    assert second_data["is_default"] is True

    items = buyer.get("/api/me/addresses").json()
    assert [row["id"] for row in items] == [second_data["id"], first_data["id"]]

    promoted = buyer.post(f"/api/me/addresses/{first_data['id']}/default")
    assert promoted.status_code == 200
    assert promoted.json()["is_default"] is True

    promoted_again = buyer.post(f"/api/me/addresses/{first_data['id']}/default")
    assert promoted_again.status_code == 200
    assert promoted_again.json()["is_default"] is True

    items = buyer.get("/api/me/addresses").json()
    assert [(row["id"], row["is_default"]) for row in items] == [
        (first_data["id"], True),
        (second_data["id"], False),
    ]

    updated = buyer.put(
        f"/api/me/addresses/{second_data['id']}",
        json=sample_payload(
            loc_b,
            label="Công ty",
            recipient_name="Trần Bình",
            phone="0911222333",
            ward="Phường Sài Gòn",
            street="100 Nguyễn Huệ",
            is_default=True,
        ),
    )
    assert updated.status_code == 200
    assert updated.json()["recipient_name"] == "Trần Bình"
    assert updated.json()["is_default"] is True

    updated_default_again = buyer.put(
        f"/api/me/addresses/{second_data['id']}",
        json=sample_payload(
            loc_b,
            label="Công ty",
            recipient_name="Trần Bình",
            phone="0911222333",
            ward="Phường Sài Gòn",
            street="100 Nguyễn Huệ",
            is_default=True,
        ),
    )
    assert updated_default_again.status_code == 200
    assert updated_default_again.json()["is_default"] is True

    updated_optional_none = buyer.put(
        f"/api/me/addresses/{first_data['id']}",
        json=sample_payload(
            loc_a,
            label=None,
            ward=None,
            street="14 Lê Lợi",
            is_default=False,
        ),
    )
    assert updated_optional_none.status_code == 200
    assert updated_optional_none.json()["label"] is None
    assert updated_optional_none.json()["ward"] is None
    assert updated_optional_none.json()["street"] == "14 Lê Lợi"
    assert updated_optional_none.json()["is_default"] is False

    items = buyer.get("/api/me/addresses").json()
    assert [(row["id"], row["is_default"]) for row in items] == [
        (second_data["id"], True),
        (first_data["id"], False),
    ]

    deleted = buyer.delete(f"/api/me/addresses/{first_data['id']}")
    assert deleted.status_code == 204
    assert buyer.delete(f"/api/me/addresses/{first_data['id']}").status_code == 404
    assert [row["id"] for row in buyer.get("/api/me/addresses").json()] == [
        second_data["id"]
    ]


def test_address_book_validation_and_limit(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    active_loc = f"active-{sku}"
    inactive_loc = f"inactive-{sku}"
    add_locality(active_loc, stores[0], active=True)
    add_locality(inactive_loc, stores[0], active=False)

    buyer = visitor(f"limit-{uuid4().hex}")
    sign_in(buyer)

    for bad in (
        sample_payload(active_loc, recipient_name="   "),
        sample_payload(active_loc, phone=""),
        sample_payload(active_loc, street=" \t "),
        sample_payload(active_loc, street="12\x00Ha Noi"),
        sample_payload(active_loc, label="Home\x00"),
        {**sample_payload(active_loc), "extra": "ignored"},
        sample_payload("no-such-locality"),
        sample_payload(inactive_loc),
    ):
        assert buyer.post("/api/me/addresses", json=bad).status_code == 422

    for index in range(20):
        created = buyer.post(
            "/api/me/addresses",
            json=sample_payload(active_loc, street=f"{index + 1} Test Street"),
        )
        assert created.status_code == 201, created.text

    overflow = buyer.post(
        "/api/me/addresses",
        json=sample_payload(active_loc, street="21 Test Street"),
    )
    assert overflow.status_code == 409
    assert overflow.json()["detail"]["code"] == "address_limit_reached"


def test_address_book_is_isolated_between_customers(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    loc = f"iso-{sku}"
    add_locality(loc, stores[0])

    alice = visitor(f"alice-{uuid4().hex}")
    bob = visitor(f"bob-{uuid4().hex}")
    sign_in(alice)
    sign_in(bob)

    saved = alice.post(
        "/api/me/addresses",
        json=sample_payload(loc, recipient_name="Alice", is_default=True),
    ).json()

    assert bob.get("/api/me/addresses").json() == []
    assert (
        bob.put(
            f"/api/me/addresses/{saved['id']}",
            json=sample_payload(loc, recipient_name="Bob"),
        ).status_code
        == 404
    )
    assert bob.post(f"/api/me/addresses/{saved['id']}/default").status_code == 404
    assert bob.delete(f"/api/me/addresses/{saved['id']}").status_code == 404

    still_alice = alice.get("/api/me/addresses").json()
    assert len(still_alice) == 1
    assert still_alice[0]["recipient_name"] == "Alice"
    assert still_alice[0]["is_default"] is True


@accessory
def test_editing_or_deleting_saved_address_keeps_existing_orders_unchanged(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])

    buyer = visitor(f"order-{uuid4().hex}")
    email = sign_in(buyer)

    saved = buyer.post(
        "/api/me/addresses",
        json=sample_payload(
            sku,
            recipient_name="Lê Minh",
            phone="0988777666",
            ward="Phường Bến Thành",
            street="45 Lê Lai",
            is_default=True,
        ),
    ).json()

    full_address = f"{saved['street']}, {saved['ward']}, {sku}"
    body = {
        **pay_request(
            buyer,
            sku,
            1,
            payment_method="cash_delivery",
            delivery_locality=saved["locality"],
            delivery_address=full_address,
        ),
        "payment_method": "cash_delivery",
        "email": email,
        "name": saved["recipient_name"],
        "phone": saved["phone"],
    }
    placed = buyer.post("/api/orders", headers=cash_headers(uuid4().hex), json=body)
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["order_id"]

    before_order = buyer.get(f"/api/orders/{order_id}").json()
    before_order.pop("server_time", None)

    edited = buyer.put(
        f"/api/me/addresses/{saved['id']}",
        json=sample_payload(
            sku,
            recipient_name="Người Khác",
            phone="0900000000",
            ward="Phường Tân Định",
            street="999 Hai Bà Trưng",
            is_default=True,
        ),
    )
    assert edited.status_code == 200
    assert buyer.delete(f"/api/me/addresses/{saved['id']}").status_code == 204

    after_order = buyer.get(f"/api/orders/{order_id}").json()
    after_order.pop("server_time", None)
    assert after_order == before_order
    with Session(database_engine()) as db:
        order = db.get(Order, order_id)
        assert order is not None
        assert order.snapshot["contact"]["name"] == "Lê Minh"
        assert order.snapshot["contact"]["phone"] == "0988777666"
        assert order.snapshot["request"]["delivery_locality"] == sku
        assert order.snapshot["request"]["delivery_address"] == full_address


def test_saved_addresses_export_and_delete_with_account(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    loc = f"exp-{sku}"
    add_locality(loc, stores[0])

    admin = visitor(f"admin-{uuid4().hex}")
    staff_login(admin, None)

    mark = f"addr-{uuid4().hex}"
    buyer = visitor(mark)
    email = sign_in(buyer)
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalar(select(User.id).where(User.email == email))
        assert user_id is not None
        db.execute(
            update(LoginSession)
            .where(LoginSession.user_id == user_id)
            .values(proved_at=func.clock_timestamp() - timedelta(minutes=1))
        )

    created = buyer.post(
        "/api/me/addresses",
        json=sample_payload(
            loc,
            label="Nhà riêng",
            recipient_name=f"Name {mark}",
            phone="0901234567",
            ward="Phường Bến Nghé",
            street=f"10 Street {mark}",
            is_default=True,
        ),
    )
    assert created.status_code == 201

    exported = buyer.post("/api/me/export")
    assert exported.status_code == 200
    saved = {key: value for key, value in created.json().items() if key != "id"}
    assert saved["label"] == "Nhà riêng"
    assert saved["recipient_name"] == f"Name {mark}"
    assert saved["phone"] == "0901234567"
    assert exported.json()["address_book"] == [saved]

    requested(buyer)
    with Session(database_engine()) as db:
        row = db.scalar(
            select(CustomerAddress).where(CustomerAddress.user_id == user_id)
        )
        assert row is not None
    # Confirm deletion via admin endpoint using a minimal Person-like lookup.
    pending = next(
        item
        for item in admin.get("/api/admin/account-deletions").json()
        if item["email"] == email
    )
    assert (
        admin.post(f"/api/admin/account-deletions/{pending['id']}/confirm").status_code
        == 204
    )
    assert "customer_addresses" not in traces(mark)
    with Session(database_engine()) as db:
        assert (
            db.scalar(select(func.count()).where(CustomerAddress.user_id == user_id))
            == 0
        )
