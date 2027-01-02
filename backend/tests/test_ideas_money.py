"""Point offers and price suggestions where they meet deposits, cash, credit and races.

Every test ends in the same sums: the budget holds what the claims say, and the quote,
the order, the payment and the refund name one amount.
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from time import sleep
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_point_offers
import test_price_suggestions
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_after_sale import quoted_credit
from test_card_parcel_back import back, dispatch, parcel_paths, refuse, send
from test_cash import cash_headers, pickup_order
from test_checkout import headers, make_overdue, pay_request, pickup_slot, set_price
from test_point_offers import (
    agree,
    book_service,
    clear_offers,
    comeback,
    create,
    edit,
    mine,
    offer_terms,
    old_bike,
    pay,
    seen,
    serve,
    service_quote,
    used,
    visit,
)
from test_price_suggestions import decide, set_limits, slow_bike, suggested
from test_rewards import (
    buyer_id,
    capture,
    card_order,
    collect,
    deliver,
    ledger,
    split_delivery,
)

from tori import point_offers, suggestions
from tori.db import database_engine
from tori.models import (
    Order,
    OrderLine,
    OrderUnit,
    Payment,
    PointClaim,
    PointOffer,
    Quote,
    Refund,
    RewardAccount,
    Service,
    User,
)
from tori.orders import close_without_capture, decide_capture, expire_due
from tori.point_offers import current_offer
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
rewards_shop = test_point_offers.rewards_shop
priced_shop = test_price_suggestions.shop
Shop = tuple[TestClient, TestClient, str, list[int]]
big = 120_158_574
deposit = 12_016_000


@pytest.fixture
def shop(rewards_shop: Shop) -> Iterator[Shop]:
    """The buyer has said nothing about offers."""
    clear_offers()
    yield rewards_shop
    clear_offers()


@pytest.fixture
def agreed(shop: Shop) -> Shop:
    agree(shop[0])
    return shop


def at_once(*calls: Any, lead: float = 0) -> list[Response]:
    """All at the same moment, or the first one `lead` seconds ahead."""
    start = Barrier(len(calls))

    def go(call: Any) -> Response:
        start.wait(timeout=10)
        if call is not calls[0]:
            sleep(lead)
        answer: Response = call()
        return answer

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(go, calls))


# Consent -------------------------------------------------------------------


def test_nothing_personal_is_worked_out_before_the_customer_agrees(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, admin, sku, stores = shop
    old_bike(shop)
    create(admin, offer_terms())
    create(admin, comeback(min_vnd=3_000))

    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("Worked out without consent")

    with monkeypatch.context() as patch:
        patch.setattr(point_offers, "due_service", forbidden)
        patch.setattr(point_offers, "last_order", forbidden)
        patch.setattr(suggestions, "own_bikes", forbidden)
        patch.setattr(suggestions, "past_baskets", forbidden)
        shown = buyer.get(mine).json()
        assert (shown["enabled"], shown["offer"]) == (False, None)
        quoted, body = service_quote(buyer, stores[0])
        assert quoted["point_offer"] is None
        assert buyer.get("/api/me/home").json()["on"] is False
    with Session(database_engine()) as db:
        # A fixture quote can sort ahead of the one the checkout API returned.
        db.add(
            Quote(
                checkout_id=UUID(body["checkout_id"]),
                cart_revision=body["revision"],
                expires_at=database_time(db) + timedelta(days=1),
                snapshot={},
            )
        )
        db.flush()
        stored = db.get_one(Quote, UUID(quoted["quote_id"]))
        assert stored.snapshot["quote"]["point_offer"] is None
        user = db.get_one(User, buyer_id(sku))
        account = db.get(RewardAccount, user.id)
        assert user.personal_home is False
        assert account is None or account.offers is False
    exported = buyer.post("/api/me/export", headers=headers).json()
    assert exported["profile"]["personal_home"] is False
    assert exported["points"]["offers"]["enabled"] is False
    assert agree(buyer)["offer"] is not None
    assert agree(buyer, False)["offer"] is None


def test_the_switch_is_known_to_be_useless_while_the_shop_runs_no_offers(
    shop: Shop,
) -> None:
    buyer, admin, _, _ = shop
    assert buyer.get(mine).json()["available"] is False
    offer = create(admin, offer_terms())
    assert buyer.get(mine).json()["available"] is True
    now = datetime.now(local_time)
    for change in (
        {"active": False},
        {"starts_at": (now + timedelta(days=1)).isoformat()},
        {"budget_points": 300},
    ):
        offer = edit(admin, offer, **{"active": True, **change}).json()
        if "budget_points" in change:
            with Session(database_engine()) as db, db.begin():
                db.execute(
                    update(PointOffer)
                    .where(PointOffer.id == offer["id"])
                    .values(used_points=1, starts_at=now - timedelta(days=1))
                )
        assert buyer.get(mine).json()["available"] is False, change


def test_an_offer_is_for_customers_only_also_in_a_quote(agreed: Shop) -> None:
    _, admin, sku, _ = agreed
    old_bike(agreed)
    create(admin, offer_terms())
    with Session(database_engine()) as db:
        user = db.get_one(User, buyer_id(sku))
        assert current_offer(db, user.id, database_time(db)) is not None
        user.role = "admin"
        db.flush()
        assert current_offer(db, user.id, database_time(db)) is None
        db.rollback()


def test_export_and_deletion_cover_what_an_offer_was_shown_for(agreed: Shop) -> None:
    from tori.account_deletion import erase

    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    quoted, _ = service_quote(buyer, stores[0])
    shown = quoted["point_offer"]
    exported = buyer.post("/api/me/export", headers=headers).json()
    [row] = exported["points"]["offers"]["quoted"]
    assert (row["points"], row["reason"]) == (offer["points"], "bike")
    assert datetime.fromisoformat(row["since"]) == datetime.fromisoformat(
        shown["since"]
    )
    with Session(database_engine()) as db:
        user = db.get_one(User, buyer_id(sku))
        erase(db, user, [], [])
        db.flush()
        stored = db.get_one(Quote, UUID(quoted["quote_id"]))
        assert stored.snapshot["quote"]["point_offer"] is None
        assert user.personal_home is False
        assert db.get_one(RewardAccount, user.id).offers is False
        db.rollback()


# What an order does with its offer -----------------------------------------


def test_switching_off_clears_the_reason_from_a_stored_quote(agreed: Shop) -> None:
    buyer, admin, _, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    quoted, body = service_quote(buyer, stores[0])
    assert quoted["point_offer"]["since"]
    off = buyer.put(mine, headers=headers, json={"enabled": False})
    assert off.status_code == 200, off.text
    with Session(database_engine()) as db:
        stored = db.get_one(Quote, UUID(quoted["quote_id"])).snapshot["quote"]
        assert "point_offer" not in stored
        assert stored["total_minor"] == quoted["total_minor"]
    exported = buyer.post("/api/me/export", headers=headers).json()
    assert exported["points"]["offers"]["quoted"] == []
    refused = pay(buyer, body)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "quote_changed"
    assert used(offer) == 0


def test_a_service_that_costs_nothing_still_books_its_points(agreed: Shop) -> None:
    buyer, admin, _, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    with Session(database_engine()) as db, db.begin():
        service = db.get_one(Service, "ride-ready")
        price, service.price_vnd = service.price_vnd, 0
        service.revision += 1
    try:
        quoted, body = service_quote(buyer, stores[0])
        assert quoted["total_minor"] == 0 and quoted["point_offer"]
        order_id = UUID(pay(buyer, body).json()["order_id"])
        serve(admin, order_id)
    finally:
        with Session(database_engine()) as db, db.begin():
            service = db.get_one(Service, "ride-ready")
            service.price_vnd = price
            service.revision += 1
    assert ledger(order_id) == [("earn", 300)] and used(offer) == 300


def test_an_order_cut_below_the_amount_stops_promising_the_points(
    agreed: Shop,
) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback(min_vnd=1_500_000))
    order_id = split_delivery(buyer, sku, stores, 0)
    page = f"/api/orders/{order_id}"
    detail = buyer.get(page).json()
    assert (detail["offer_points"], used(offer)) == (300, 300)
    first, second = (row["id"] for row in detail["shipments"])
    done = buyer.post(
        f"{page}/shipments/{first}/cancel",
        headers=cash_headers("cut"),
        json={"revision": detail["revision"]},
    )
    assert done.status_code == 200, done.text
    # 1,000,000 VND are left and cannot grow again.
    assert buyer.get(page).json()["offer_points"] == 0
    assert used(offer) == 0
    deliver(admin, order_id, second)
    assert ledger(order_id) == [("earn", 1_000)]


def test_a_card_parcel_that_nobody_takes_frees_the_offer(agreed: Shop) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback(min_vnd=1_500_000))
    order_id = split_delivery(buyer, sku, stores, 0)
    refused, taken = parcel_paths(buyer, order_id)
    dispatch(admin, refused)
    send(admin, refused, "refuse", refuse)
    assert buyer.get(f"/api/orders/{order_id}").json()["offer_points"] == 0
    assert used(offer) == 0
    deliver(admin, order_id, taken[-36:])
    send(admin, refused, "back", back)
    assert ledger(order_id) == [("earn", 1_000)] and used(offer) == 0


def test_a_cancelled_service_stops_promising_the_points_before_the_goods_leave(
    agreed: Shop,
) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    _, service = service_quote(buyer, stores[0])
    body = pay_request(
        buyer,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    assert body["checkout_id"] == service["checkout_id"]
    placed = pay(buyer, body)
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    page = f"/api/orders/{order_id}"
    assert (buyer.get(page).json()["offer_points"], used(offer)) == (300, 300)
    path, revision = visit(order_id)
    done = admin.post(
        f"{path}/cancel",
        headers=headers,
        json={"revision": revision, "reason": "Test"},
    )
    assert done.status_code == 200, done.text
    assert (buyer.get(page).json()["offer_points"], used(offer)) == (0, 0)
    collect(admin, order_id)
    assert ledger(order_id) == [("earn", 6_500)]


@pytest.mark.parametrize("ending", ["collect", "cancel", "refuse", "expire"])
def test_a_deposit_order_books_or_frees_the_offer_once(
    agreed: Shop, ending: str
) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback(min_vnd=100_000_000))
    set_price(sku, big)
    order_id = card_order(buyer, sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        payment = db.get_one(Payment, order_id)
        assert payment.expected_minor == deposit
        assert decide_capture(db, order_id, f"pi-{order_id}", deposit, "VND") == "sale"
    # A tenth is paid: the points wait for the rest.
    assert ledger(order_id) == [] and used(offer) == 300
    desk = f"/api/admin/orders/{order_id}/cash/pickup"
    for _ in range(2):
        if ending == "collect":
            admin.post(
                desk,
                headers=cash_headers("rest"),
                json={"action": "collect", "amount_minor": big - deposit},
            )
        elif ending == "refuse":
            admin.post(
                desk,
                headers=cash_headers("refuse"),
                json={"action": "refuse", "reason": "Scratched"},
            )
        elif ending == "cancel":
            revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
            buyer.post(
                f"/api/orders/{order_id}/cancel",
                headers=cash_headers("cancel"),
                json={"revision": revision},
            )
        else:
            make_overdue(order_id)
            expire_due(database_engine(), cash_only=True)
    with Session(database_engine()) as db:
        back = db.scalar(
            select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
                Refund.order_id == order_id
            )
        )
    if ending == "collect":
        assert ledger(order_id) == [("earn", 300), ("earn", big // 1_000)]
        assert (used(offer), back) == (300, 0)
    else:
        assert ledger(order_id) == []
        assert (used(offer), back) == (0, deposit)
        assert seen(buyer) is not None


@pytest.mark.parametrize("ending", ["collect", "cancel", "expire"])
def test_a_cash_order_books_or_frees_the_offer_once(agreed: Shop, ending: str) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback())
    order_id, amount = pickup_order(buyer, sku, stores[0])
    assert used(offer) == 300 and ledger(order_id) == []
    if ending == "collect":
        paid = admin.post(
            f"/api/admin/orders/{order_id}/cash/pickup",
            headers=cash_headers("paid"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert paid.status_code == 200, paid.text
        assert ledger(order_id) == [("earn", 300), ("earn", 6_500)]
    elif ending == "cancel":
        revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
        buyer.post(
            f"/api/orders/{order_id}/cancel",
            headers=cash_headers("cancel"),
            json={"revision": revision},
        )
    else:
        make_overdue(order_id)
        expire_due(database_engine(), cash_only=True)
    assert used(offer) == (300 if ending == "collect" else 0)


def test_trade_in_credit_does_not_count_towards_the_amount(agreed: Shop) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    set_price(sku, 10_000_000)
    offer = create(admin, comeback(min_vnd=7_000_000))
    credit = quoted_credit(sku, stores[0], 4_000_000)

    def quoted(**terms: str) -> dict[str, Any]:
        body = pay_request(
            buyer,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
            **terms,
        )
        with Session(database_engine()) as db:
            found = db.get_one(Quote, UUID(str(body["quote_id"])))
            return dict(found.snapshot["quote"])

    with_credit = quoted(trade_in_id=str(credit))
    assert with_credit["total_minor"] == 6_000_000
    assert with_credit["point_offer"] is None
    assert quoted()["point_offer"]["id"] == offer["id"]


@pytest.mark.parametrize("ending", ["paid", "closed"])
def test_a_payment_under_review_keeps_the_offer_until_it_is_decided(
    agreed: Shop, ending: str
) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback())
    order_id = card_order(buyer, sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.get_one(Payment, order_id).review_reason = "payment_unresolved"
    make_overdue(order_id)
    expire_due(database_engine())
    assert edit(admin, offer, active=False).status_code == 200
    assert used(offer) == 300
    if ending == "paid":
        capture(order_id)
        collect(admin, order_id)
        assert ledger(order_id) == [("earn", 300), ("earn", 6_500)]
        assert used(offer) == 300
    else:
        for _ in range(2):
            with Session(database_engine()) as db, db.begin():
                close_without_capture(db, order_id)
        assert ledger(order_id) == [] and used(offer) == 0


# Races ---------------------------------------------------------------------


@pytest.mark.parametrize("change", ["points", "end", "switch"])
def test_an_order_races_a_change_of_its_offer(agreed: Shop, change: str) -> None:
    buyer, admin, _, stores = agreed
    old_bike(agreed)
    wins = 0
    for lead in (0, 0.02, 0.04, 0.08, 1):
        clear_offers()
        offer = create(admin, offer_terms())
        _, body = service_quote(buyer, stores[0])

        def other(offer: dict[str, Any] = offer) -> Any:
            if change == "switch":
                return buyer.put(mine, headers=headers, json={"enabled": False})
            terms = {"points": 100} if change == "points" else {"active": False}
            return edit(admin, offer, **terms)

        placed, changed = at_once(lambda body=body: pay(buyer, body), other, lead=lead)
        assert changed.status_code == 200, changed.text
        assert placed.status_code in (201, 409), placed.text
        if placed.status_code == 201:
            wins += 1
            # The customer gets what the quote said, not what came after.
            order_id = UUID(placed.json()["order_id"])
            assert used(offer) == 300
            with Session(database_engine()) as db, db.begin():
                close_without_capture(db, order_id)
        else:
            assert placed.json()["detail"]["code"] == "quote_changed"
        assert used(offer) == 0
        agree(buyer)
        cart = buyer.get("/api/cart").json()
        for service in cart["services"]:
            cart = buyer.request(
                "DELETE",
                f"/api/cart/services/{service['id']}",
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                },
            ).json()
    assert wins, "The order never came first"


def test_two_tabs_place_one_order_and_take_one_offer(agreed: Shop) -> None:
    buyer, admin, _, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    _, body = service_quote(buyer, stores[0])
    codes = sorted(
        answer.status_code
        for answer in at_once(lambda: pay(buyer, body), lambda: pay(buyer, body))
    )
    assert codes == [201, 409] and used(offer) == 300


def test_collection_races_a_cancel(agreed: Shop) -> None:
    buyer, admin, sku, stores = agreed
    old_bike(agreed)
    offer = create(admin, comeback())
    order_id = card_order(buyer, sku, stores[0])
    capture(order_id)
    revision = buyer.get(f"/api/orders/{order_id}").json()["revision"]
    got, cancelled = at_once(
        lambda: admin.post(f"/api/admin/orders/{order_id}/collect", headers=headers),
        lambda: buyer.post(
            f"/api/orders/{order_id}/cancel",
            headers=cash_headers("cancel"),
            json={"revision": revision},
        ),
    )
    assert (got.status_code == 200) != (cancelled.status_code == 200)
    if got.status_code == 200:
        assert ledger(order_id) == [("earn", 300), ("earn", 6_500)]
        assert used(offer) == 300
    else:
        assert ledger(order_id) == [] and used(offer) == 0


@pytest.mark.parametrize("lead", [0, 0.03, 0.06, 1])
def test_an_order_races_an_accepted_price(priced_shop: Shop, lead: float) -> None:
    visitor, admin, sku, stores = priced_shop
    slow_bike(sku, stores)
    set_limits(admin)
    row = suggested(admin, sku)
    [line] = [line for line in row["lines"] if line["new_vnd"]]
    body = pay_request(
        visitor,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    placed, accepted = at_once(
        lambda: visitor.post(
            "/api/orders", headers=cash_headers(uuid4().hex), json=body
        ),
        lambda: decide(admin, row, "accept"),
        lead=lead,
    )
    assert lead < 1 or placed.status_code == 201, placed.text
    assert placed.status_code in (201, 409), placed.text
    # The order took one of the four: the suggestion is about the price, and still holds.
    assert accepted.status_code in (200, 409), accepted.text
    if placed.status_code == 409:
        assert placed.json()["detail"]["code"] == "quote_changed"
        assert accepted.status_code == 200
        return
    order_id = UUID(placed.json()["order_id"])
    capture(order_id)
    if accepted.status_code == 409:
        assert decide(admin, suggested(admin, sku), "accept").status_code == 200
    # Quote, order, payment, item and refund keep the price from before.
    revision = visitor.get(f"/api/orders/{order_id}").json()["revision"]
    cancelled = visitor.post(
        f"/api/orders/{order_id}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": revision},
    )
    assert cancelled.status_code == 200, cancelled.text
    with Session(database_engine()) as db:
        order = db.get_one(Order, order_id)
        amounts = {
            order.total_minor,
            order.snapshot["quote"]["total_minor"],
            db.get_one(Payment, order_id).expected_minor,
            db.scalar(select(Refund.amount_minor).where(Refund.order_id == order_id)),
            db.scalar(
                select(OrderUnit.net_minor)
                .join(OrderLine)
                .where(OrderLine.order_id == order_id)
            ),
        }
    assert amounts == {line["price_vnd"]}
    assert line["price_vnd"] > line["new_vnd"]


def test_every_claim_of_a_booked_visit_is_counted_once(agreed: Shop) -> None:
    buyer, admin, _, stores = agreed
    old_bike(agreed)
    offer = create(admin, offer_terms())
    order_id = book_service(buyer, stores[0])
    serve(admin, order_id)
    with Session(database_engine()) as db:
        claims = db.scalars(
            select(PointClaim).where(PointClaim.offer_id == offer["id"])
        ).all()
    assert [claim.order_id for claim in claims] == [order_id]
    assert ledger(order_id) == [("earn", 300)]
