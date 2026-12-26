"""A cart line moves to another size or colour of its product in one step."""

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_checkout import checkout_data, headers, pytestmark  # noqa: F401

from tori.db import database_engine
from tori.models import Inventory, Variant


@pytest.fixture
def versions(
    checkout_data: tuple[TestClient, str, list[int]],  # noqa: F811
) -> Iterator[tuple[TestClient, str, str]]:
    """The size M of a bike, 12 in stock, and its size L with 12, no weight and another price."""
    client, medium, stores = checkout_data
    large = f"{medium}-L"
    with Session(database_engine()) as db, db.begin():
        first = db.scalars(select(Variant).where(Variant.sku == medium)).one()
        second = Variant(
            product_id=first.product_id,
            bike_id=first.bike_id,
            sku=large,
            options={"size": "L", "finish": "black"},
            size="L",
            finish="black",
            price_vnd=7_000_000,
        )
        db.add(second)
        db.flush()
        db.execute(
            update(Inventory).where(Inventory.variant_id == first.id).values(on_hand=6)
        )
        db.add_all(
            Inventory(store_id=store, variant_id=second.id, on_hand=6)
            for store in stores
        )
    yield client, medium, large


def version(cart: dict[str, Any]) -> dict[str, Any]:
    return {key: cart[key] for key in ("checkout_id", "revision")}


def put(client: TestClient, sku: str, quantity: int) -> dict[str, Any]:
    cart = client.get("/api/cart").json()
    answer = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={**version(cart), "quantity": quantity},
    )
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def change(client: TestClient, sku: str, to: str) -> Any:
    cart = client.get("/api/cart").json()
    return client.put(
        f"/api/cart/lines/{sku}/variant",
        headers=headers,
        json={**version(cart), "sku": to},
    )


def lines(client: TestClient) -> dict[str, int]:
    found = client.get("/api/cart").json()["lines"]
    return {line["sku"]: line["quantity"] for line in found}


def set_variant(sku: str, **values: object) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(update(Variant).where(Variant.sku == sku).values(**values))


def test_a_line_takes_price_stock_and_pickup_rule_of_its_new_size(
    versions: tuple[TestClient, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, medium, large = versions
    # A full cart can still change a line: no line is added.
    monkeypatch.setattr("tori.checkout.max_cart_lines", 1)
    before = put(client, medium, 2)
    answer = change(client, medium, large)
    assert answer.status_code == 200, answer.text
    cart = answer.json()
    assert cart["revision"] == before["revision"] + 1
    [line] = cart["lines"]
    assert (line["sku"], line["size"], line["quantity"]) == (large, "L", 2)
    assert (line["unit_vnd"], line["weight_grams"]) == (7_000_000, None)
    assert [store["available"] for store in line["stock"]] == [6, 6]
    same = change(client, large, large)
    assert same.status_code == 200
    assert same.json()["revision"] == cart["revision"]


def test_a_size_already_in_the_cart_joins_up_to_the_limit_of_a_line(
    versions: tuple[TestClient, str, str],
) -> None:
    client, medium, large = versions
    put(client, medium, 4)
    put(client, large, 7)
    refused = change(client, medium, large)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "line_quantity_limit"
    assert lines(client) == {medium: 4, large: 7}
    put(client, medium, 3)
    assert change(client, medium, large).status_code == 200
    assert lines(client) == {large: 10}


def test_a_refused_change_leaves_the_line_as_it_was(
    versions: tuple[TestClient, str, str],
) -> None:
    client, medium, large = versions
    cart = put(client, medium, 5)
    path = f"/api/cart/lines/{medium}/variant"
    body = {**version(cart), "sku": large}
    assert client.put(path, json=body).status_code == 403
    stale = client.put(path, headers=headers, json={**body, "revision": 99})
    assert stale.json()["detail"]["code"] == "cart_changed"

    def refused(to: str) -> tuple[int, str]:
        answer = change(client, medium, to)
        assert lines(client) == {medium: 5}
        return answer.status_code, answer.json()["detail"]["code"]

    assert refused(f"none-{uuid4()}") == (404, "unknown_sku")
    with Session(database_engine()) as db:
        product = select(Variant.product_id).where(Variant.sku == medium)
        other = db.scalars(
            select(Variant.sku).where(Variant.product_id != product.scalar_subquery())
        ).first()
    assert other is not None
    assert refused(other) == (422, "other_product")
    set_variant(large, price_vnd=None)
    assert refused(large) == (409, "price_unverified")
    set_variant(large, price_vnd=7_000_000, archived=True)
    assert refused(large) == (409, "stock_unavailable")
    set_variant(large, archived=False)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id
                == select(Variant.id).where(Variant.sku == large).scalar_subquery()
            )
            .values(on_hand=2)
        )
    assert refused(large) == (409, "stock_unavailable")
    assert change(client, large, medium).json()["detail"]["code"] == "unknown_sku"
