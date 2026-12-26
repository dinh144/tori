from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_checkout import headers, origin, pay_request, pickup_slot, staff_login

from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import Inventory, Product, ProductTranslation, User, Variant

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data

Data = tuple[TestClient, str, list[int]]


@pytest.fixture
def assistant_data(checkout_data: Data) -> Iterator[Data]:
    _, sku, stores = checkout_data
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as client:
        yield client, sku, stores


def test_recommendations(assistant_data: Data) -> None:
    client, sku, _ = assistant_data
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(
            select(Product)
            .join(Variant, Variant.product_id == Product.id)
            .where(Variant.sku == sku)
        )
        assert product
        product.provenance = {
            **product.provenance,
            "photos": [{"url": "/photos/example/1.webp"}],
        }
        db.add(
            ProductTranslation(
                product_id=product.id, locale="en", name=sku, description=""
            )
        )
    prefs = {"locale": "en", "style": "city", "size": "M", "budget_vnd": 6500125}
    cases: list[tuple[dict[str, object], bool]] = [
        ({}, True),
        ({"style": "road"}, False),
        ({"size": "L"}, False),
        ({"budget_vnd": 6500124}, False),
    ]
    for change, expected in cases:
        response = client.post(
            "/api/recommendations", headers=headers, json={**prefs, **change}
        )
        assert response.status_code == 200, response.text
        assert (sku in [row["sku"] for row in response.json()]) == expected
        for row in response.json():
            assert row["sku"] != sku or row["poster_path"] == "/photos/example/1.webp"
    assert (
        client.post(
            "/api/chat", headers=headers, json={"intent": "recommend", **prefs}
        ).json()
        == client.post("/api/recommendations", headers=headers, json=prefs).json()
    )

    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id
                == select(Variant.id).where(Variant.sku == sku).scalar_subquery()
            )
            .values(held=1)
        )
    assert sku not in [
        row["sku"]
        for row in client.post(
            "/api/recommendations", headers=headers, json=prefs
        ).json()
    ]


def login(client: TestClient) -> None:
    email = f"{uuid4()}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("local-test")))
    assert (
        client.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        ).status_code
        == 200
    )


def proposal(client: TestClient, sku: str) -> str:
    response = client.post(
        "/api/chat",
        headers=headers,
        json={"intent": "propose", "sku": sku, "quantity": 1},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert (
        data["options"] == {"size": "M", "finish": "black"}
        and data["unit_vnd"] == 6500125
    )
    return f"/api/chat/proposals/{data['id']}/confirm"


confirm = {"confirmed": True}


def test_downgrade_blocks_only_active_proposals(assistant_data: Data) -> None:
    client, sku, _ = assistant_data
    proposal(client, sku)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_assistant"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        with (
            pytest.raises(DBAPIError, match="Cannot discard cart proposals"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()

        with connection.begin_nested() as savepoint:
            connection.execute(text("UPDATE cart_proposals SET consumed = true"))
            revision.module.downgrade()
            savepoint.rollback()

        connection.execute(text("UPDATE cart_proposals SET expires_at = now()"))
        revision.module.downgrade()
        transaction.rollback()


@pytest.mark.parametrize(
    ("limit", "value", "code"),
    [
        ("cart_full", lambda *_: True, "cart_full"),
        ("max_line_quantity", 0, "stock_unavailable"),
    ],
)
def test_proposal_keeps_the_cart_limits(
    assistant_data: Data,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    value: object,
    code: str,
) -> None:
    client, sku, _ = assistant_data
    path = proposal(client, sku)
    monkeypatch.setattr(f"tori.assistant.{limit}", value)
    refused = client.post(path, headers=headers, json=confirm)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == code


def test_confirm_once(assistant_data: Data) -> None:
    client, sku, _ = assistant_data
    path = proposal(client, sku)
    assert client.get("/api/cart").json()["lines"] == []
    assert client.post(path, json=confirm).status_code == 403
    assert (
        client.post(path, headers=headers, json={"confirmed": False}).status_code == 422
    )
    assert (
        client.post(path, headers=headers, json={**confirm, "quantity": 2}).status_code
        == 422
    )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as stranger:
        assert stranger.post(path, headers=headers, json=confirm).status_code == 404
    barrier = Barrier(2)

    def in_tab() -> int:
        barrier.wait(timeout=5)
        return int(client.post(path, headers=headers, json=confirm).status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: in_tab(), range(2))) == [200, 200]
    assert client.post(path, headers=headers, json=confirm).status_code == 200
    cart = client.get("/api/cart").json()
    assert cart["revision"] == 2 and cart["lines"][0]["quantity"] == 1
    assert (
        client.post(proposal(client, sku), headers=headers, json=confirm).status_code
        == 200
    )
    assert client.get("/api/cart").json()["lines"][0]["quantity"] == 2


@pytest.mark.parametrize(
    "change", ["price", "cart", "stock", "sku", "options", "expired", "login"]
)
def test_stale(assistant_data: Data, change: str) -> None:
    from tori.models import CartProposal

    client, sku, _ = assistant_data
    path = proposal(client, sku)
    if change == "cart":
        cart = client.get("/api/cart").json()
        assert (
            client.put(
                f"/api/cart/lines/{sku}",
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quantity": 1,
                },
            ).status_code
            == 200
        )
    elif change == "login":
        login(client)
    else:
        with Session(database_engine()) as db, db.begin():
            variant = db.scalar(select(Variant).where(Variant.sku == sku))
            assert variant
            if change == "price":
                variant.price_vnd = 1
            if change == "stock":
                db.execute(
                    update(Inventory)
                    .where(Inventory.variant_id == variant.id)
                    .values(on_hand=0)
                )
            if change == "options":
                variant.size = "L"
                variant.options = {"size": "L", "finish": "black"}
            if change == "sku":
                variant.sku = uuid4().hex
            if change == "expired":
                db.execute(
                    update(CartProposal)
                    .where(CartProposal.variant_id == variant.id)
                    .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
                )
    assert client.post(path, headers=headers, json=confirm).status_code == (
        404 if change == "login" else 409
    )
    if change == "price":
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(Variant).where(Variant.sku == sku).values(price_vnd=6500125)
            )
        assert client.post(path, headers=headers, json=confirm).status_code == 409
    assert client.get("/api/cart").json()["revision"] == (2 if change == "cart" else 1)


def test_own_status(assistant_data: Data) -> None:
    client, sku, stores = assistant_data
    login(client)
    path = proposal(client, sku)
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    order = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "assistant-order"},
        json=body,
    )
    assert order.status_code == 201, order.text
    status = {"intent": "status", "order_id": order.json()["order_id"]}
    answer = client.post("/api/chat", headers=headers, json=status)
    assert (
        answer.json().keys() == {"status", "eta"}
        and answer.json()["status"] == "pending"
    )
    assert answer.headers["cache-control"] == "no-store"
    for role, code in [("guest", 401), ("customer", 404), ("staff", 401)]:
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as other:
            if role == "customer":
                login(other)
            if role == "staff":
                staff_login(other, stores[1])
            assert (
                other.post("/api/chat", headers=headers, json=status).status_code
                == code
            )
            assert other.post(path, headers=headers, json=confirm).status_code in (
                401,
                404,
            )
            if role == "staff":
                assert (
                    other.post(
                        "/api/chat",
                        headers=headers,
                        json={"intent": "propose", "sku": sku, "quantity": 1},
                    ).status_code
                    == 401
                )
    for intent in ("pay", "cancel", "refund"):
        assert (
            client.post(
                "/api/chat", headers=headers, json={**status, "intent": intent}
            ).status_code
            == 422
        )
    assert client.post(
        "/api/chat",
        headers=headers,
        json={
            "intent": "propose",
            "sku": sku,
            "quantity": 1,
            "thread_id": str(uuid4()),
        },
    ).status_code in (404, 409)
    client.post("/api/logout", headers=headers)
    assert client.post(path, headers=headers, json=confirm).status_code == 404


def test_guest_proposal_cannot_return_after_logout(assistant_data: Data) -> None:
    client, sku, _ = assistant_data
    path = proposal(client, sku)
    login(client)
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.post(path, headers=headers, json=confirm).status_code == 404
    assert client.get("/api/cart").json()["lines"] == []
