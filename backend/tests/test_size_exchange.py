import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from test_cash import (
    cash_headers,
    delivery_zone,
    history,
    on_hand,
    sign_in,
    together,
)
from test_checkout import (
    origin,
    pay_request,
    pickup_slot,
    set_price,
    staff_login,
)
from test_rewards import (
    capture,
    card_order,
    collect,
    days_pass,
    decide_return,
    deliver,
    grant,
    ledger,
    points,
    refunds,
    waiting,
)
from test_staff_orders import shown_status

from tori.db import database_engine
from tori.main import app
from tori.models import (
    ExchangeRate,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    Refund,
    ReturnClaim,
    ReturnPhoto,
    StockMovement,
    Variant,
)
from tori.orders import lock_inventory
from tori.size_exchange import exchange_choices, expire_exchanges

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
Shop = tuple[TestClient, TestClient, str, list[int]]
passed = {"condition": "saleable", "verified_issue": "unused"}


def add_size(
    sku: str, size: str, stores: list[int], *, price: int = 6_500_125, stock: int = 1
) -> str:
    """Another size of the same product, in stock at the first store only."""
    with Session(database_engine()) as db, db.begin():
        bought = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        other = Variant(
            product_id=bought.product_id,
            bike_id=bought.bike_id,
            sku=f"{sku}-{size}",
            size=size,
            finish="black",
            options={"size": size, "finish": "black"},
            price_vnd=price,
            weight_grams=5000,
        )
        db.add(other)
        db.flush()
        db.add_all(
            Inventory(
                store_id=store,
                variant_id=other.id,
                on_hand=stock if store == stores[0] else 0,
            )
            for store in stores
        )
        return other.sku


@pytest.fixture
def large(shop: Shop) -> str:
    return add_size(shop[2], "L", shop[3])


def bought(shop: Shop, quantity: int = 1, **data: int) -> UUID:
    buyer, admin, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0], quantity, **data)
    capture(order_id)
    collect(admin, order_id)
    return order_id


def ask(
    buyer: TestClient,
    order_id: UUID,
    target: str | None,
    *,
    key: str | None = None,
    **changes: object,
) -> HTTPResponse:
    units = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_units"]
    return buyer.post(
        f"/api/orders/{order_id}/returns",
        headers=cash_headers(key or uuid4().hex),
        json={
            "unit_ids": [units[0]["unit_id"]],
            "reason": "Too small",
            "issue": "change_of_mind",
            "exchange_sku": target,
            **changes,
        },
    )


def asked(buyer: TestClient, order_id: UUID, target: str | None) -> str:
    result = ask(buyer, order_id, target)
    assert result.status_code == 201, result.text
    return str(result.json()["claim_ids"][0])


def act(
    staff: TestClient, order_id: UUID, claim: str, action: str, **data: str
) -> HTTPResponse:
    return staff.post(
        f"/api/admin/orders/{order_id}/returns/{claim}",
        headers=cash_headers(uuid4().hex),
        json={"action": action, "reason": "Checked", **data},
    )


def done(result: HTTPResponse) -> dict[str, object]:
    assert result.status_code == 200, result.text
    return dict(result.json())


def code(result: HTTPResponse) -> str:
    assert result.status_code == 409, result.text
    return str(result.json()["detail"]["code"])


def moves(order_id: UUID, sku: str) -> list[tuple[str, int, int]]:
    with Session(database_engine()) as db:
        return [
            (row.operation.rsplit(":", 1)[0], row.physical_delta, row.held_delta)
            for row in db.scalars(
                select(StockMovement)
                .join(Variant, Variant.id == StockMovement.variant_id)
                .where(
                    StockMovement.order_id == order_id,
                    Variant.sku == sku,
                    StockMovement.operation.startswith("return:"),
                )
                .order_by(StockMovement.operation)
            )
        ]


def overdue(claim: str) -> None:
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(ReturnClaim, UUID(claim))
        assert row.exchange_expires_at is not None
        row.exchange_expires_at = datetime.now(row.exchange_expires_at.tzinfo)


def view(client: TestClient, order_id: UUID) -> dict[str, object]:
    claim = client.get(f"/api/orders/{order_id}").json()["aftercare"]["return_claims"]
    return dict(claim[-1])


def test_a_swap_moves_stock_once_and_no_money_or_points(shop: Shop, large: str) -> None:
    buyer, admin, sku, stores = shop
    grant(sku, 900)
    order_id = bought(shop, reward_points=600)
    path = f"/api/orders/{order_id}"
    before = buyer.get(path).json()
    options = before["aftercare"]["return_units"][0]["exchange"]
    assert [(row["sku"], row["size"], row["status"]) for row in options] == [
        (large, "L", "available")
    ]
    stock, entries = on_hand(sku), ledger(order_id)
    claim = asked(buyer, order_id, large)
    # Nothing is held for a request.
    assert on_hand(large) == [(1, 0), (0, 0)]
    assert view(buyer, order_id)["exchange"] == {
        "sku": large,
        "size": "L",
        "finish": "black",
        "options": {"size": "L", "finish": "black"},
        "reserved": False,
        "expires_at": None,
    }
    assert waiting(buyer) == [(6_494, None)]
    done(act(admin, order_id, claim, "approve"))
    assert on_hand(large) == [(1, 1), (0, 0)]
    held = view(buyer, order_id)["exchange"]
    assert isinstance(held, dict) and held["reserved"] and held["expires_at"]
    # The shop hands nothing over before it has looked at the old item.
    assert code(act(admin, order_id, claim, "exchange")) == (
        "return_transition_unavailable"
    )
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as near,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as far,
    ):
        staff_login(near, stores[0])
        staff_login(far, stores[1])
        done(act(near, order_id, claim, "receive", **passed))
        assert act(far, order_id, claim, "exchange").status_code == 404
        desk = near.get(f"/api/admin/orders/{order_id}").json()["returns"][0]
        assert desk["exchange"]["sku"] == large and desk["exchange"]["reserved"]
        # Staff must take the held lot from the shelf; the buyer has no use for it.
        assert desk["exchange_lot"] == claim_row(claim).exchange_lot is not None
        assert "exchange_lot" not in str(buyer.get(f"/api/orders/{order_id}").json())
        result = act(near, order_id, claim, "exchange")
        assert done(result) == {"status": "exchanged"}
    assert on_hand(large) == [(0, 0), (0, 0)]
    assert on_hand(sku) == [(stock[0][0] + 1, stock[0][1]), stock[1]]
    assert moves(order_id, large) == [
        ("return:approve", 0, 1),
        ("return:exchange", -1, -1),
    ]
    assert moves(order_id, sku) == [("return:exchange", 1, 0)]
    details = history(order_id, "return:exchange")[0][1]
    assert details is not None
    assert (details["from"], details["to"]) == (sku, large)
    assert refunds(order_id) == [] and ledger(order_id) == entries
    assert waiting(buyer)[0][0] == 6_494
    after = buyer.get(path).json()
    assert after["total_minor"] == before["total_minor"]
    lines = {row["sku"]: row["quantity"] for row in after["lines"]}
    assert lines == {sku: 1, large: 1}
    old, new = sorted(after["units"], key=lambda row: row["disposition"], reverse=True)
    assert (old["disposition"], new["disposition"]) == ("restored", "active")
    money = ("gross_minor", "discount_minor", "net_minor", "pickup_store_id")
    assert [old[key] for key in money] == [new[key] for key in money]
    # The new item keeps the deadline of the purchase, and its whole price.
    (unit,) = after["aftercare"]["return_units"]
    assert unit["unit_id"] == new["id"]
    assert unit["cutoff_at"] == before["aftercare"]["return_units"][0]["cutoff_at"]
    back = buyer.post(
        f"{path}/returns",
        headers=cash_headers("back"),
        json={
            "unit_ids": [new["id"]],
            "reason": "Neither fits",
            "issue": "change_of_mind",
        },
    )
    claim = back.json()["claim_ids"][0]
    amount = decide_return(admin, order_id, claim, "approve", "receive", "settle")
    assert refunds(order_id) == [amount] == [before["total_minor"]]
    assert on_hand(large) == [(1, 0), (0, 0)]
    # Points spent on the order come back once.
    assert points(buyer) == 900 and waiting(buyer) == []


def test_a_swap_back_reuses_the_first_line(shop: Shop, large: str) -> None:
    buyer, admin, sku, _ = shop
    order_id = bought(shop, 2)
    for target in (large, sku):
        with Session(database_engine()) as db:
            source = db.scalars(
                select(OrderUnit.id)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == order_id,
                    OrderLine.sku != target,
                    OrderUnit.disposition == "active",
                )
            ).first()
        claim = ask(buyer, order_id, target, unit_ids=[str(source)])
        assert claim.status_code == 201, claim.text
        claim_id = claim.json()["claim_ids"][0]
        done(act(admin, order_id, claim_id, "approve"))
        done(act(admin, order_id, claim_id, "receive", **passed))
        done(act(admin, order_id, claim_id, "exchange"))
    with Session(database_engine()) as db:
        lines = db.execute(
            select(OrderLine.sku, OrderLine.quantity, OrderUnit.ordinal)
            .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
            .where(OrderLine.order_id == order_id)
            .order_by(OrderLine.sku, OrderUnit.ordinal)
        ).all()
    assert [tuple(row) for row in lines] == [
        *((sku, 3, ordinal) for ordinal in (1, 2, 3)),
        (large, 1, 1),
    ]
    assert on_hand(sku)[0] == (3, 0) and on_hand(large)[0] == (1, 0)


def test_only_the_same_product_at_the_same_price_can_be_swapped(
    shop: Shop, large: str
) -> None:
    buyer, _, sku, stores = shop
    dearer = add_size(sku, "XL", stores, price=6_500_126)
    empty = add_size(sku, "S", stores, stock=0)
    order_id = bought(shop, 2)
    detail = buyer.get(f"/api/orders/{order_id}").json()
    options = detail["aftercare"]["return_units"][0]["exchange"]
    assert {row["sku"]: row["status"] for row in options} == {
        large: "available",
        dearer: "price_differs",
        empty: "out_of_stock",
    }
    assert code(ask(buyer, order_id, dearer)) == "exchange_price_differs"
    assert code(ask(buyer, order_id, empty)) == "exchange_out_of_stock"
    assert code(ask(buyer, order_id, sku)) == "exchange_unavailable"
    assert code(ask(buyer, order_id, "TORI-NONE")) == "exchange_unavailable"
    with Session(database_engine()) as db:
        foreign = db.scalars(
            select(Variant.sku)
            .join(Product, Product.id == Variant.product_id)
            .where(Product.slug != sku, Variant.archived.is_(False))
        ).first()
    if foreign is not None:
        assert code(ask(buyer, order_id, foreign)) == "exchange_unavailable"
    ids = [row["id"] for row in detail["units"]]
    for wrong in ({"issue": "faulty"}, {"issue": None}, {"unit_ids": ids}):
        refused = ask(buyer, order_id, large, **wrong)
        assert refused.status_code == 422, refused.text
    with Session(database_engine()) as db, db.begin():
        row = db.scalars(select(Variant).where(Variant.sku == large)).one()
        row.archived = True
    assert code(ask(buyer, order_id, large)) == "exchange_unavailable"
    with Session(database_engine()) as db, db.begin():
        row = db.scalars(select(Variant).where(Variant.sku == large)).one()
        row.archived = False
    # Same deadline as any change of mind.
    days_pass(order_id)
    late = ask(buyer, order_id, large)
    assert code(late) == "return_window_unavailable"
    unit = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_units"][0]
    assert unit["exchange"] == []
    assert on_hand(large) == [(1, 0), (0, 0)]


def test_a_dollar_order_compares_prices_at_its_own_rate(shop: Shop, large: str) -> None:
    order_id = bought(shop)
    with Session(database_engine()) as db:
        rate = ExchangeRate(
            source=large, effective_on=date(2000, 1, 1), vnd_per_usd=Decimal(25_000)
        )
        db.add(rate)
        db.flush()
        order = db.get_one(Order, order_id)
        order.snapshot = {
            **order.snapshot,
            "quote": {**order.snapshot["quote"], "rate_id": rate.id},
        }
        unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).one()
        for cents, status in ((26_001, "available"), (26_000, "price_differs")):
            unit.gross_minor = unit.net_minor = cents
            db.flush()
            (choice,) = exchange_choices(db, order, {unit.id})[unit.id].values()
            assert choice.status == status
        db.rollback()


def test_acceptance_checks_price_and_stock_again(shop: Shop, large: str) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    set_price(large, 7_000_000)
    assert code(act(admin, order_id, claim, "approve")) == "exchange_price_differs"
    set_price(large, 6_500_125)
    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == large)
        ):
            stock.on_hand = 0
    assert code(act(admin, order_id, claim, "approve")) == "exchange_out_of_stock"
    assert claim_row(claim).status == "requested"
    # The goods can still come back for their price.
    done(act(admin, order_id, claim, "approve_as_return"))
    done(act(admin, order_id, claim, "receive", **passed))
    assert code(act(admin, order_id, claim, "exchange")) == (
        "return_transition_unavailable"
    )
    assert done(act(admin, order_id, claim, "settle"))["refund_minor"] == 6_500_125
    # Not a shortcut for ordinary requests.
    other = bought(shop)
    plain = buyer.post(
        f"/api/orders/{other}/returns",
        headers=cash_headers("plain"),
        json={
            "unit_ids": [buyer.get(f"/api/orders/{other}").json()["units"][0]["id"]],
            "reason": "Plain",
        },
    ).json()["claim_ids"][0]
    assert code(act(admin, other, plain, "approve_as_return")) == (
        "return_transition_unavailable"
    )


def claim_row(claim: str) -> ReturnClaim:
    with Session(database_engine()) as db:
        return db.get_one(ReturnClaim, UUID(claim))


@pytest.mark.parametrize(
    "end", ["reject", "withdraw", "expire", "damaged", "faulty", "refund"]
)
def test_every_other_ending_frees_the_new_item(
    shop: Shop, large: str, end: str
) -> None:
    buyer, admin, sku, _ = shop
    order_id = bought(shop)
    stock = on_hand(sku)
    claim = asked(buyer, order_id, large)
    if end == "reject":
        done(act(admin, order_id, claim, "reject"))
        assert on_hand(large) == [(1, 0), (0, 0)] and moves(order_id, large) == []
        return
    done(act(admin, order_id, claim, "approve"))
    assert on_hand(large) == [(1, 1), (0, 0)]
    if end == "withdraw":
        left = buyer.post(
            f"/api/orders/{order_id}/returns/{claim}/withdraw",
            headers=cash_headers("left"),
        )
        assert left.status_code == 200, left.text
    elif end == "expire":
        expire_exchanges(database_engine())
        assert on_hand(large) == [(1, 1), (0, 0)]
        overdue(claim)
        expire_exchanges(database_engine())
        expire_exchanges(database_engine())
        assert history(order_id, "return:expire")[0][1] == {"by": "system"}
        assert len(history(order_id, "return:expire")) == 1
    elif end == "damaged":
        done(
            act(
                admin,
                order_id,
                claim,
                "receive",
                condition="damaged",
                verified_issue="unused",
            )
        )
    elif end == "faulty":
        done(
            act(
                admin,
                order_id,
                claim,
                "receive",
                condition="saleable",
                verified_issue="faulty",
            )
        )
    else:
        done(act(admin, order_id, claim, "receive", **passed))
        # The shop has the goods: only staff can end it now.
        assert claim_row(claim).exchange_expires_at is None
        assert done(act(admin, order_id, claim, "settle"))["refund_minor"] == 6_500_125
    assert on_hand(large) == [(1, 0), (0, 0)]
    assert [row[1:] for row in moves(order_id, large)].count((0, -1)) == 1
    if end == "withdraw":
        assert on_hand(sku) == stock and refunds(order_id) == []
        return
    # Otherwise it goes on as a normal return with a refund.
    if end == "expire":
        assert claim_row(claim).status == "approved"
        assert waiting(buyer) == [(6_500, None)]
        done(act(admin, order_id, claim, "receive", **passed))
    if end != "refund":
        assert code(act(admin, order_id, claim, "exchange")) == (
            "return_transition_unavailable"
        )
        assert done(act(admin, order_id, claim, "settle"))["refund_minor"] == 6_500_125
    assert refunds(order_id) == [6_500_125]
    # Collected and brought back is not cancelled.
    assert not buyer.get(f"/api/orders/{order_id}").json()["cancelled"]


def test_a_delivered_item_is_swapped_from_the_store_that_sent_it(
    shop: Shop, large: str
) -> None:
    buyer, admin, sku, stores = shop
    delivery_zone(sku, stores[1])
    body = pay_request(
        buyer, sku, 1, delivery_locality=sku, delivery_address="Test address"
    )
    placed = buyer.post("/api/orders", headers=cash_headers("sent"), json=body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    shipment = buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]
    deliver(admin, order_id, shipment["id"])
    # The new size is only at the other store.
    assert code(ask(buyer, order_id, large)) == "exchange_out_of_stock"
    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == large)
        ):
            stock.on_hand = 1
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    done(act(admin, order_id, claim, "receive", **passed))
    done(act(admin, order_id, claim, "exchange"))
    assert on_hand(large) == [(1, 0), (0, 0)]
    detail = buyer.get(f"/api/orders/{order_id}").json()
    # The old unit keeps its parcel: a list of its goods must look at the disposition.
    assert {(row["shipment_id"], row["disposition"]) for row in detail["units"]} == {
        (shipment["id"], "restored"),
        (shipment["id"], "active"),
    }
    assert len(detail["aftercare"]["return_units"]) == 1

    # The price moved to the new item, so its refund gives back all the store sold.
    claim = asked(buyer, order_id, None)
    for action, data in (("approve", {}), ("receive", passed), ("settle", {})):
        done(act(admin, order_id, claim, action, **data))
    with Session(database_engine()) as db, db.begin():
        refund = db.scalars(select(Refund).where(Refund.order_id == order_id)).one()
        refund.status = "succeeded"
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as desk:
        staff_login(desk, stores[1])
        assert shown_status(desk, order_id) == "refunded"
    # The delivery fee, which is no store's, was kept.
    assert shown_status(admin, order_id) == "partly_refunded"


@pytest.mark.parametrize(
    ("status", "actions"),
    [
        ("approved", ["approve"]),
        ("rejected", ["reject"]),
        ("received", ["approve", "receive"]),
        ("completed", ["approve", "receive", "settle"]),
        ("exchanged", ["approve", "receive", "exchange"]),
    ],
)
def test_the_change_log_shows_and_filters_every_outcome_of_a_claim(
    shop: Shop, large: str, status: str, actions: list[str]
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    for action in actions:
        data = passed if action == "receive" else {}
        result = done(act(admin, order_id, claim, action, **data))
    assert result["status"] == status
    for action_filter in ({}, {"action": f"return.{status}"}):
        log = admin.get("/api/admin/audit", params={**action_filter, "limit": 1})
        assert log.status_code == 200, log.text
        [entry] = log.json()["entries"]
        assert (entry["action"], entry["subject_id"], entry["order_id"]) == (
            f"return.{status}",
            claim,
            str(order_id),
        )


def test_the_database_refuses_stock_held_by_a_closed_claim(
    shop: Shop, large: str
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    with (
        pytest.raises(IntegrityError, match="exchange_hold"),
        Session(database_engine()) as db,
        db.begin(),
    ):
        db.get_one(ReturnClaim, UUID(claim)).status = "withdrawn"


def test_the_last_item_goes_to_one_of_two_swaps(shop: Shop, large: str) -> None:
    buyer, admin, _, _ = shop
    orders = [bought(shop), bought(shop)]
    claims = [asked(buyer, order_id, large) for order_id in orders]
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as second:
        staff_login(second, None)
        approve: dict[str, object] = {"action": "approve", "reason": "Yes"}
        calls = [
            (person, f"/api/admin/orders/{order_id}/returns/{claim}", "yes", approve)
            for person, order_id, claim in zip(
                (admin, second), orders, claims, strict=True
            )
        ]
        assert together(*calls) == [200, 409]
    assert on_hand(large) == [(1, 1), (0, 0)]
    assert sorted(claim_row(claim).status for claim in claims) == [
        "approved",
        "requested",
    ]


def test_the_last_item_goes_to_a_swap_or_to_a_sale(shop: Shop, large: str) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as other:
        sign_in(other)
        body = pay_request(
            other,
            large,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        )
        statuses = together(
            (other, "/api/orders", "buy", dict(body)),
            (
                admin,
                f"/api/admin/orders/{order_id}/returns/{claim}",
                "yes",
                {"action": "approve", "reason": "Yes"},
            ),
        )
    assert statuses in ([200, 409], [201, 409])
    assert on_hand(large) == [(1, 1), (0, 0)]


def test_two_staff_and_a_repeated_request_hand_over_once(
    shop: Shop, large: str
) -> None:
    buyer, admin, sku, stores = shop
    order_id = bought(shop)
    unit = buyer.get(f"/api/orders/{order_id}").json()["units"][0]["id"]
    request: dict[str, object] = {
        "unit_ids": [unit],
        "reason": "Too small",
        "issue": "change_of_mind",
        "exchange_sku": large,
    }
    path = f"/api/orders/{order_id}/returns"
    assert together((buyer, path, "same", request), (buyer, path, "same", request)) == [
        201,
        201,
    ]
    claims = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_claims"]
    assert len(claims) == 1
    claim = claims[0]["id"]
    changed = buyer.post(
        path, headers=cash_headers("same"), json={**request, "exchange_sku": sku}
    )
    assert code(changed) == "idempotency_conflict"
    desk = f"/api/admin/orders/{order_id}/returns/{claim}"
    approve: dict[str, object] = {"action": "approve", "reason": "Yes"}
    assert together((admin, desk, "yes", approve), (admin, desk, "yes", approve)) == [
        200,
        200,
    ]
    assert on_hand(large) == [(1, 1), (0, 0)]
    done(act(admin, order_id, claim, "receive", **passed))
    stock = on_hand(sku)
    swap: dict[str, object] = {"action": "exchange", "reason": "Handed over"}
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as staff:
        staff_login(staff, stores[0])
        assert together((admin, desk, "a", swap), (staff, desk, "b", swap)) == [
            200,
            409,
        ]
    assert on_hand(large) == [(0, 0), (0, 0)]
    assert on_hand(sku)[0] == (stock[0][0] + 1, 0)
    assert len(buyer.get(f"/api/orders/{order_id}").json()["units"]) == 2


@pytest.mark.parametrize("rival", ["withdraw", "expire"])
def test_receipt_racing_the_end_of_a_reservation(
    shop: Shop, large: str, rival: str
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    overdue(claim)
    start = Barrier(2)

    def end() -> int:
        start.wait(timeout=10)
        if rival == "expire":
            expire_exchanges(database_engine())
            return 200
        return buyer.post(
            f"/api/orders/{order_id}/returns/{claim}/withdraw",
            headers=cash_headers("end"),
        ).status_code

    def receive() -> int:
        start.wait(timeout=10)
        return act(admin, order_id, claim, "receive", **passed).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        ended, received = pool.submit(end), pool.submit(receive)
        statuses = ended.result(timeout=30), received.result(timeout=30)
    row = claim_row(claim)
    held = on_hand(large)[0][1]
    if rival == "expire":
        assert statuses == (200, 200) and row.status == "received"
        assert row.exchange_lot is None
    else:
        assert sorted(statuses) == [200, 409]
        assert row.status in ("withdrawn", "received")
    # Held exactly when the claim still says so.
    assert held == (row.exchange_lot is not None)


def test_opposite_swaps_at_the_same_time_do_not_block_each_other(
    shop: Shop, large: str
) -> None:
    buyer, admin, sku, stores = shop
    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == large)
        ):
            stock.on_hand = 5
    orders = []
    for bought_sku, target in ((sku, large), (large, sku)):
        order_id = card_order(buyer, bought_sku, stores[0])
        capture(order_id)
        collect(admin, order_id)
        claim = asked(buyer, order_id, target)
        done(act(admin, order_id, claim, "approve"))
        done(act(admin, order_id, claim, "receive", **passed))
        orders.append((order_id, claim))
    before = on_hand(sku), on_hand(large)
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as second:
        staff_login(second, None)
        swap: dict[str, object] = {"action": "exchange", "reason": "Handed over"}
        calls = [
            (person, f"/api/admin/orders/{order_id}/returns/{claim}", "go", swap)
            for person, (order_id, claim) in zip((admin, second), orders, strict=True)
        ]
        assert together(*calls) == [200, 200]
    # One of each came in and one of each went out.
    assert [(row[0][0], row[0][1] + 1) for row in (on_hand(sku), on_hand(large))] == [
        row[0] for row in before
    ]


def test_downgrades_keep_exchanges_and_sent_photos(shop: Shop, large: str) -> None:
    buyer, _, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    scripts = ScriptDirectory.from_config(config)
    with Session(database_engine()) as db, db.begin():
        db.add(
            ReturnPhoto(
                order_id=order_id,
                claim_id=UUID(claim),
                owner_id=uuid4(),
                created_at=claim_row(claim).requested_at,
                content=b"photo",
            )
        )
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        for name, clear in (
            (
                "f_return_exchange",
                """UPDATE return_claims SET exchange_variant_id = NULL,
                exchange_lot = NULL, exchange_expires_at = NULL""",
            ),
            ("f_return_photos", "TRUNCATE return_photos"),
        ):
            revision = scripts.get_revision(name)
            assert revision is not None
            with (
                pytest.raises(DBAPIError, match="Refusing to discard"),
                connection.begin_nested(),
            ):
                revision.module.downgrade()
            connection.execute(text(clear))
            revision.module.downgrade()
        transaction.rollback()


def test_goods_brought_after_the_deadline_are_an_ordinary_return(
    shop: Shop, large: str
) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))
    overdue(claim)
    # The minute job has not freed the item yet.
    done(act(admin, order_id, claim, "receive", **passed))
    assert claim_row(claim).exchange_lot is None
    assert on_hand(large) == [(1, 0), (0, 0)]
    assert code(act(admin, order_id, claim, "exchange")) == (
        "return_transition_unavailable"
    )
    assert done(act(admin, order_id, claim, "settle"))["refund_minor"] == 6_500_125


def test_a_lot_that_arrives_during_approval_is_no_server_error(
    shop: Shop, large: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    with Session(database_engine()) as db, db.begin():
        variant_id = db.scalars(select(Variant.id).where(Variant.sku == large)).one()
        db.scalars(
            select(Inventory).where(
                Inventory.variant_id == variant_id, Inventory.store_id == stores[0]
            )
        ).one().on_hand = 0

    def then_receive(
        db: Session, variants: set[int]
    ) -> dict[tuple[int, int, str], Inventory]:
        locked = lock_inventory(db, variants)
        with Session(database_engine()) as other, other.begin():
            other.add(
                Inventory(
                    store_id=stores[0], variant_id=variant_id, lot="new", on_hand=1
                )
            )
        return locked

    with monkeypatch.context() as patch:
        patch.setattr("tori.size_exchange.lock_inventory", then_receive)
        assert code(act(admin, order_id, claim, "approve")) == "exchange_out_of_stock"
    done(act(admin, order_id, claim, "approve"))
    assert claim_row(claim).exchange_lot == "new"


def test_a_swapped_bike_keeps_the_revision_it_was_handed_over_with(
    shop: Shop, large: str
) -> None:
    buyer, admin, _, _ = shop

    def set_revision(value: int) -> None:
        with Session(database_engine()) as db, db.begin():
            row = db.scalars(select(Variant).where(Variant.sku == large)).one()
            row.revision = value

    with Session(database_engine()) as db, db.begin():
        for stock in db.scalars(
            select(Inventory).join(Variant).where(Variant.sku == large)
        ):
            stock.on_hand = 2
    order_id = bought(shop, 2)
    for expected in (7, 8):
        set_revision(expected)
        aftercare = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]
        old = next(
            row["unit_id"]
            for row in aftercare["return_units"]
            if large in [option["sku"] for option in row["exchange"]]
        )
        asked_for = ask(buyer, order_id, large, unit_ids=[old])
        assert asked_for.status_code == 201, asked_for.text
        claim = asked_for.json()["claim_ids"][0]
        done(act(admin, order_id, claim, "approve"))
        done(act(admin, order_id, claim, "receive", **passed))
        done(act(admin, order_id, claim, "exchange"))
    set_revision(9)
    bikes = sorted(
        (row for row in buyer.get("/api/me/bikes").json() if row["sku"] == large),
        key=lambda row: row["revision"],
    )
    assert [row["revision"] for row in bikes] == [7, 8]
    recorded = admin.post(
        f"/api/admin/orders/{order_id}/handover",
        headers=cash_headers("inspection"),
        json={
            "kind": "inspection",
            "previous": 0,
            "unit_id": bikes[0]["bike_unit_id"],
            "bike_unit_id": bikes[0]["bike_unit_id"],
        },
    )
    assert recorded.status_code in (200, 201), recorded.text
    card = next(
        row
        for row in buyer.get("/api/me/bikes").json()
        if row["bike_unit_id"] == bikes[0]["bike_unit_id"]
    )
    assert card["events"][0]["revision"] == 7


@pytest.mark.parametrize(
    "state",
    [
        "requested",
        "held",
        "exchanged",
        "same release",
        "check fails",
        "old release fails",
    ],
)
def test_rollback_stops_when_the_older_release_would_misread_an_exchange(
    shop: Shop, large: str, state: str, tmp_path: Path
) -> None:
    buyer, admin, _, _ = shop
    with Session(database_engine()) as db, db.begin():
        db.execute(
            text(
                """UPDATE return_claims SET status = 'withdrawn', exchange_lot = NULL,
                exchange_expires_at = NULL
                WHERE exchange_lot IS NOT NULL OR status = 'exchanged'"""
            )
        )
    order_id = bought(shop, 1)
    claim = asked(buyer, order_id, large)
    if state in ("held", "exchanged", "same release"):
        done(act(admin, order_id, claim, "approve"))
    if state in ("exchanged", "same release"):
        done(act(admin, order_id, claim, "receive", **passed))
        done(act(admin, order_id, claim, "exchange"))

    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_return_exchange.py"
    assert (here / marker).exists()
    for release in ("new", "old"):
        saved = tmp_path / "state/releases" / release / marker
        saved.parent.mkdir(parents=True)
        if release == "new" or state == "same release":
            saved.touch()
        # Both know the newer reminders, so nothing is asked about those.
        (saved.parent / "f_workshop_reminders.py").touch()
    active = tmp_path / "state/active"
    active.write_text("new\nold\n")
    (tmp_path / "settings").touch()
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    # Stands in for Docker, but the question goes to the real database.
    docker.write_text(
        f"""#!{sys.executable}
import os, sys
from sqlalchemy import create_engine, text
args = sys.argv[1:]
release = os.environ.get("TORI_RELEASE")
if args[0] == "start":
    with open({str(tmp_path / "steps")!r}, "a") as steps:
        print(*args, file=steps)
if "compose" in args and "config" not in args:
    step = next(word for word in args if word in ("up", "start", "stop", "exec"))
    services = [
        word for word in args if word in ("api", "web", "mail-worker", "payment-worker")
    ]
    with open({str(tmp_path / "steps")!r}, "a") as steps:
        print(release, step, *services, file=steps)
    if {state!r} == "old release fails" and (release, step) == ("old", "up"):
        sys.exit(1)
if "psql" in " ".join(args):
    if {state!r} == "check fails":
        sys.exit(1)
    with create_engine(os.environ["DATABASE_URL"]).connect() as db:
        print("t" if db.scalar(text(sys.stdin.read())) else "f")
"""
    )
    docker.chmod(0o755)
    result = subprocess.run(
        [here / "rollback.sh"],
        check=False,
        env={
            **os.environ,
            "PATH": f"{docker.parent}:{os.environ['PATH']}",
            "TORI_DEPLOY_DIR": str(tmp_path / "state"),
            "TORI_ENV_FILE": str(tmp_path / "settings"),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    steps = (tmp_path / "steps").read_text().splitlines()
    # Nobody can approve an exchange between the question and the switch.
    question = ["new stop api mail-worker payment-worker", "new exec"]
    names = ("api", "payment-worker", "mail-worker")
    back = [" ".join(["start", *(f"tori-prod-{name}-1" for name in names)])]
    switch = ["old up api web", "old up mail-worker payment-worker"]
    if state in ("requested", "same release"):
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
        assert steps == (question if state == "requested" else []) + switch
    else:
        assert result.returncode == 1
        assert ("Not rolled back" in result.stderr) == (state in ("held", "exchanged"))
        assert active.read_text() == "new\nold\n"
        # The shop is open again on the release it had.
        failed = state == "old release fails"
        tried = [switch[0], "new up api web"] if failed else []
        assert steps == question + tried + back
