"""The exact edge of a shop rule: the last case that is allowed and the first that is not."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_handover_guards
import test_rewards
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_abuse_limits import at, code, open_days
from test_account_deletion import wait_until_blocking
from test_after_sale import (
    book_service,
    exchange,
    first_service,
    quoted_credit,
    soon_day,
    starts,
)
from test_cash import (
    cash_headers,
    delivery_zone,
    on_hand,
    pickup_order,
    restock,
    sign_in,
)
from test_checkout import (
    headers,
    measured_fit,
    origin,
    pay_mixed_workshop,
    pay_request,
    pickup_slot,
    quote_mixed_workshop,
    set_price,
    staff_login,
)
from test_handover_guards import Desk
from test_returns import Shop, bought
from test_rewards import (
    ask_return,
    buyer_id,
    capture,
    card_order,
    collect,
    collected_at,
    days_pass,
    decide_return,
    grant,
    ledger,
    points,
    refunds,
    return_unit,
    terms,
)
from test_size_exchange import act, add_size, asked, done, passed

from tori.checkout import Allocation, positive_lines
from tori.db import database_engine
from tori.discounts import check_charge
from tori.main import app
from tori.models import (
    Booking,
    BookingUnit,
    CartService,
    DeliveryCoverage,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    Quote,
    ReturnClaim,
    ReturnPhoto,
    RewardEntry,
    RewardRule,
    Variant,
    WarrantyRequest,
    WorkshopDay,
)
from tori.order_access import lock_photo_limit
from tori.orders import (
    close_without_capture,
    decide_capture,
    expire_due,
    expire_order,
)
from tori.rates import database_time, local_time
from tori.return_photos import count_upload
from tori.rewards import RuleTerms, active_rule, expire
from tori.size_exchange import expire_exchange
from tori.staff_operations import most_on_hand
from tori.warranty import purchased, tidy_serial

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
desk = test_handover_guards.desk
Data = tuple[TestClient, str, list[int]]


def cart_version(client: TestClient) -> dict[str, Any]:
    cart = client.get("/api/cart").json()
    return {"checkout_id": cart["checkout_id"], "revision": cart["revision"]}


def test_a_part_added_for_a_bike_stays_a_single_one(shop: Shop, desk: Desk) -> None:
    buyer = shop[0]
    with Session(database_engine()) as db, db.begin():
        part = select(Variant.id).where(Variant.sku == desk.part_sku)
        db.execute(
            update(Inventory)
            .where(Inventory.variant_id.in_(part))
            .values(on_hand=Inventory.held + 5)
        )
    added = buyer.post(
        f"/api/me/bikes/{desk.bikes[0]}/items",
        headers=headers,
        json={"sku": desk.part_sku, "loose": True, **cart_version(buyer)},
    )
    assert added.status_code == 201, added.text
    path = f"/api/cart/lines/{desk.part_sku}"
    more = buyer.put(path, headers=headers, json={**cart_version(buyer), "quantity": 2})
    assert (more.status_code, code(more)) == (409, "bike_item_quantity_fixed")
    [line] = buyer.get("/api/cart").json()["lines"]
    assert (line["quantity"], line["bike_unit_id"]) == (1, str(desk.bikes[0]))


def test_the_cart_takes_only_workshop_visits_that_can_be_booked(
    checkout_data: Data,
) -> None:
    client, sku, (store, _) = checkout_data
    (day,) = open_days(store, 1)
    start = datetime.combine(day, time(8), local_time)
    with Session(database_engine()) as db:
        now = database_time(db)
    past = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)

    def add(**change: Any) -> tuple[int, str]:
        answer = client.post(
            "/api/cart/services",
            headers=headers,
            json={
                **cart_version(client),
                "service": "quick-check",
                "store_id": store,
                "starts_at": start.isoformat(),
                **change,
            },
        )
        return answer.status_code, "" if answer.is_success else code(answer)

    assert add() == (201, "")
    selection = (422, "invalid_service_selection")
    assert add(starts_at=past.isoformat()) == selection
    # A fit is proven for goods, so it needs the goods.
    assert add(fit_pin="1") == selection
    assert add(goods_skus=[sku, sku]) == selection
    # A free assessment is booked on its own, never bought.
    assert add(service="repair-assessment") == (422, "invalid_service_or_store")
    with Session(database_engine()) as db, db.begin():
        checkout_id = UUID(cart_version(client)["checkout_id"])
        db.add_all(
            CartService(
                id=uuid4(),
                checkout_id=checkout_id,
                service_code="quick-check",
                store_id=store,
                starts_at=start,
                goods_skus=[],
            )
            for _ in range(98)
        )
    assert add() == (201, "")
    assert add() == (409, "too_many_services")


def test_a_quote_lasts_ten_minutes_and_an_unpaid_order_thirty(
    checkout_data: Data,
) -> None:
    client, sku, (store, _) = checkout_data
    where = {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
    body = pay_request(client, sku, 1, **where)
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={**cart_version(client), "locale": "vi", **where},
    ).json()
    assert datetime.fromisoformat(quote["expires_at"]) - datetime.fromisoformat(
        quote["server_time"]
    ) == timedelta(minutes=10)
    placed = client.post(
        "/api/orders",
        headers=cash_headers("hold"),
        json={**body, "quote_id": quote["quote_id"]},
    ).json()
    assert datetime.fromisoformat(placed["deadline"]) - datetime.fromisoformat(
        placed["server_time"]
    ) == timedelta(minutes=30)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_cash_at_the_door_is_for_one_parcel_from_one_store(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2))
    where = {"delivery_locality": sku, "delivery_address": "Test address"}

    def refusal(quantity: int) -> str | None:
        # The card quote shows that the goods themselves can be sent.
        pay_request(buyer, sku, quantity, **where)
        answer = buyer.post(
            "/api/quotes",
            headers=headers,
            json={
                **cart_version(buyer),
                "locale": "vi",
                "payment_method": "cash_delivery",
                **where,
            },
        )
        return None if answer.is_success else str(answer.json()["detail"]["reason"])

    # Each store has one of them.
    assert (refusal(1), refusal(2)) == (None, "delivery_split")


def test_the_smallest_charge_is_refused_and_free_goods_are_no_line_to_pay() -> None:
    check_charge(0, "VND", 0)
    for total, currency in ((1, "VND"), (9_999, "VND"), (49, "USD")):
        with pytest.raises(HTTPException, match="charge_below_minimum"):
            check_charge(total, currency, 1)
    # Three units at 1: the discount makes two of them free.
    line = Allocation(
        sku="a", store_id=1, quantity=3, unit_minor=1, extra_discount_units=2
    )
    assert positive_lines([line]) == {("a", 1): 1}


def test_an_order_needs_the_pickup_time_and_the_fit_of_its_quote(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data

    def pay(cart: dict[str, Any], quote_id: str) -> tuple[int, str]:
        answer = client.post(
            "/api/orders",
            headers=cash_headers(uuid4().hex),
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quote_id": quote_id,
                "email": "buyer@example.test",
                "name": "Buyer",
                "phone": "0901234567",
            },
        )
        return answer.status_code, "" if answer.is_success else code(answer)

    slot_id = pickup_slot(stores[0])
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot_id
    )
    with Session(database_engine()) as db, db.begin():
        # Nobody has booked it yet, so the shop may still move it.
        db.get_one(PickupSlot, slot_id).ends_at += timedelta(hours=1)
    assert pay(body, str(body["quote_id"])) == (409, "slot_unavailable")

    pin, host_sku = measured_fit(sku, stores[0])
    cart, quoted, _ = quote_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    assert quoted.status_code == 201, quoted.text
    quote_id = quoted.json()["quote_id"]
    with Session(database_engine()) as db, db.begin():
        quote = db.get_one(Quote, UUID(quote_id))
        assert quote.snapshot["fit_pairs"]
        kept = quote.snapshot
        quote.snapshot = {**kept, "fit_pairs": {}}
    assert pay(cart, quote_id) == (409, "quote_changed")
    with Session(database_engine()) as db, db.begin():
        db.get_one(Quote, UUID(quote_id)).snapshot = kept
    assert pay(cart, quote_id) == (201, "")


def test_only_a_due_order_without_a_payment_review_gives_its_stock_back(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    where = {"pickup_store_id": stores[0], "pickup_slot_id": pickup_slot(stores[0])}
    order_ids = []
    with TestClient(app, base_url=origin, client=(f"second-{sku}", 5000)) as other:
        restock(sku, 2)
        for buyer in (client, other):
            where["pickup_slot_id"] = pickup_slot(stores[0])
            placed = buyer.post(
                "/api/orders",
                headers=cash_headers("due"),
                json=pay_request(buyer, sku, 1, **where),
            )
            assert placed.status_code == 201, placed.text
            order_ids.append(UUID(placed.json()["order_id"]))
    reviewed, plain = order_ids

    def expire(order_id: UUID) -> bool:
        with Session(database_engine()) as db, db.begin():
            return expire_order(db, order_id)

    assert not expire(plain)
    with Session(database_engine()) as db, db.begin():
        # Longest overdue in the whole shop, so the sweep meets these two first.
        long_ago = datetime(2020, 1, 1, tzinfo=UTC)
        for number, order_id in enumerate(order_ids):
            db.get_one(Order, order_id).deadline = long_ago + timedelta(days=number)
        db.get_one(Payment, reviewed).review_reason = "settlement_mismatch"
    assert not expire(reviewed)
    assert on_hand(sku)[0] == (2, 2)
    # An order under review never takes the turn of the next one.
    assert expire_due(database_engine(), limit=1) == 1
    with Session(database_engine()) as db:
        states = [db.get_one(Order, order_id).state for order_id in order_ids]
    assert states == ["pending", "checking"]
    assert on_hand(sku)[0] == (2, 1)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, reviewed)


def test_goods_that_arrived_at_the_pickup_store_are_put_back_there(
    checkout_data: Data,
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    placed = client.post("/api/orders", headers=cash_headers("move"), json=body)
    path = f"/api/orders/{placed.json()['order_id']}"
    with Session(database_engine()) as db, db.begin():
        order_id = UUID(placed.json()["order_id"])
        assert decide_capture(db, order_id, uuid4().hex, 13_000_250, "VND") == "sale"
    [transfer] = client.get(path).json()["transfers"]
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        for step in ("dispatch", "receive"):
            moved = admin.post(
                f"/api/admin{path.removeprefix('/api')}/transfers/{transfer['id']}/{step}",
                headers=headers,
            )
            assert moved.status_code == 200, moved.text
    cancelled = client.post(
        f"{path}/cancel",
        headers=cash_headers("cancel"),
        json={"revision": client.get(path).json()["revision"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert on_hand(sku) == [(2, 0), (0, 0)]


def test_a_stock_count_may_reach_the_most_a_shelf_can_hold(
    checkout_data: Data,
) -> None:
    _, sku, (store, _) = checkout_data
    with TestClient(app, base_url=origin) as clerk:
        staff_login(clerk, store)

        def count(delta: int, revision: int) -> tuple[int, str]:
            answer = clerk.post(
                f"/api/admin/stock/{store}",
                headers=headers,
                json={
                    "sku": sku,
                    "lot": "unverified",
                    "action": "adjust",
                    "delta": delta,
                    "revision": revision,
                    "reason": "Recounted",
                },
            )
            return answer.status_code, "" if answer.is_success else code(answer)

        assert count(most_on_hand, 1) == (409, "stock_outside_bounds")
        assert count(most_on_hand - 1, 1) == (200, "")
        assert count(-most_on_hand, 2) == (200, "")
        assert count(-1, 3) == (409, "stock_outside_bounds")


def test_the_first_pickup_offered_for_a_deposit_is_one_it_can_be_held_for(
    checkout_data: Data,
) -> None:
    client, sku, (store, _) = checkout_data
    set_price(sku, 120_000_000)
    pay_request(
        client, sku, 1, pickup_store_id=store, pickup_slot_id=pickup_slot(store)
    )

    def first_offered() -> int | None:
        answer = client.post(
            "/api/quotes/preview",
            headers=headers,
            json={**cart_version(client), "locale": "vi", "pickup_store_id": store},
        )
        assert answer.status_code == 200, answer.text
        found: int | None = answer.json()["first_pickup_slot_id"]
        return found

    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        # Every time inside the seven days is closed for the length of this test.
        early = list(
            db.scalars(
                select(PickupSlot.id).where(
                    PickupSlot.store_id == store,
                    PickupSlot.starts_at < now + timedelta(days=8),
                    ~PickupSlot.closed,
                )
            )
        )
        db.execute(
            update(PickupSlot).where(PickupSlot.id.in_(early)).values(closed=True)
        )
        late = PickupSlot(
            store_id=store,
            starts_at=now + timedelta(days=8),
            ends_at=now + timedelta(days=8, hours=1),
            capacity=1,
        )
        db.add(late)
    try:
        assert first_offered() is None
        set_price(sku, 90_000_000)
        assert first_offered() is not None
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(PickupSlot).where(PickupSlot.id.in_(early)).values(closed=False)
            )


def test_reward_terms_come_all_together_or_not_at_all() -> None:
    assert RuleTerms(revision=0).earn_vnd is None
    for missing in terms:
        some = {name: value for name, value in terms.items() if name != missing}
        with pytest.raises(ValidationError, match="all terms"):
            RuleTerms(revision=0, **some)


def test_a_second_administrator_waits_for_the_terms_that_came_first(
    shop: Shop,
) -> None:
    admin = shop[1]
    with ThreadPoolExecutor(1) as pool:
        with Session(database_engine()) as db, db.begin():
            current = active_rule(db)
            assert current is not None
            mine = {**terms, "revision": current.version}
            db.add(
                RewardRule(
                    version=current.version + 1, actor_id=current.actor_id, **terms
                )
            )
            db.flush()
            late = pool.submit(
                lambda: admin.post(
                    "/api/admin/reward-rules", headers=headers, json=mine
                )
            )
            wait_until_blocking(db)
        answer = late.result(timeout=20)
    assert (answer.status_code, code(answer)) == (409, "reward_rule_changed")


def test_points_of_an_exchanged_bike_are_free_after_the_deadline(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    large = add_size(sku, "L", stores)
    order_id = bought(shop)
    exchange(buyer, admin, order_id, large)
    assert points(buyer) == 0
    days_pass(order_id)
    # The exchange is over, so no open return keeps the points waiting.
    assert points(buyer) == 6_500


def test_points_lapse_at_their_last_moment(shop: Shop) -> None:
    sku = shop[2]
    grant(sku, 700)
    user_id = buyer_id(sku)
    with Session(database_engine()) as db:
        ends = db.scalars(
            select(RewardEntry.expires_at).where(RewardEntry.user_id == user_id)
        ).one()
        assert ends is not None

        def lapsed(now: datetime) -> list[int]:
            expire(db, user_id, now)
            db.flush()
            return list(
                db.scalars(
                    select(RewardEntry.points).where(
                        RewardEntry.user_id == user_id, RewardEntry.kind == "expire"
                    )
                )
            )

        assert lapsed(ends - timedelta(microseconds=1)) == []
        assert lapsed(ends) == [-700]
        assert lapsed(ends) == [-700]
        db.rollback()


def test_points_wait_until_the_workshop_visit_of_the_order_is_done(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    (day,) = open_days(stores[0], 1)
    added = buyer.post(
        "/api/cart/services",
        headers=headers,
        json={
            **cart_version(buyer),
            "service": "quick-check",
            "store_id": stores[0],
            "starts_at": at(day, 0),
        },
    )
    assert added.status_code == 201, added.text
    order_id = bought(shop)
    with Session(database_engine()) as db:
        visit = db.scalars(select(Booking.id).where(Booking.order_id == order_id)).one()
    assert ledger(order_id) == []
    for step, earned in (("check-in", []), ("complete", [("earn", 6_500)])):
        revision = buyer.get(f"/api/bookings/{visit}").json()["revision"]
        moved = admin.post(
            f"/api/admin/bookings/{visit}/{step}",
            headers=headers,
            json={"revision": revision},
        )
        assert moved.status_code == 200, moved.text
        assert ledger(order_id) == earned


def test_trade_in_credit_needs_a_bike_in_the_cart(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    _, part = measured_fit(sku, stores[0])
    where = {"pickup_store_id": stores[0], "pickup_slot_id": pickup_slot(stores[0])}
    pay_request(buyer, part, 1, **where)
    refused = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            **cart_version(buyer),
            "locale": "vi",
            "trade_in_id": str(quoted_credit(sku, stores[0], 1_000_000)),
            **where,
        },
    )
    assert (refused.status_code, code(refused)) == (409, "trade_in_needs_bike")


def test_what_a_return_leaves_behind(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop, 2)
    path = f"/api/orders/{order_id}"

    def ask_again(unit: int) -> str:
        detail = buyer.get(path).json()
        answer = buyer.post(
            f"{path}/returns",
            headers=cash_headers(uuid4().hex),
            json={"unit_ids": [detail["units"][unit]["id"]], "reason": "Again"},
        )
        assert answer.status_code == 409, answer.text
        return code(answer)

    # The buyer keeps paying for goods the shop refuses, but nobody sells them again.
    assert return_unit(buyer, admin, order_id, 0, "ineligible") == 0
    assert return_unit(buyer, admin, order_id, 1) == 6_500_125
    units = buyer.get(path).json()["units"]
    assert [unit["disposition"] for unit in units] == ["quarantined", "restored"]
    assert ask_again(1) == "return_already_requested"
    assert ask_again(0) == "return_window_unavailable"


def test_a_late_fault_report_is_no_way_to_change_ones_mind(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    days_pass(order_id)
    claim = ask_return(buyer, order_id, 0, "faulty")
    # Staff found no fault, and the days for a change of mind were over.
    decide_return(admin, order_id, claim, "approve", "receive")
    refused = admin.post(
        f"/api/admin/orders/{order_id}/returns/{claim}",
        headers=cash_headers("settle"),
        json={"action": "settle", "reason": "No fault"},
    )
    assert (refused.status_code, code(refused)) == (409, "voluntary_return_unavailable")
    detail = admin.get(f"/api/admin/orders/{order_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["returns"][0]["unused_return_ineligible"] is True
    rejected = admin.post(
        f"/api/admin/orders/{order_id}/returns/{claim}",
        headers=cash_headers("reject-after-inspection"),
        json={"action": "settle_ineligible", "reason": "No fault"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json() == {"status": "rejected", "refund_minor": 0}
    customer = buyer.get(f"/api/orders/{order_id}").json()
    assert customer["aftercare"]["return_claims"][0]["status"] == "rejected"
    assert customer["units"][0]["disposition"] == "quarantined"
    assert refunds(order_id) == []


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("fitted", [False, True])
def test_a_part_the_workshop_fitted_is_not_swapped_for_another(
    shop: Shop, fitted: bool
) -> None:
    buyer, admin, sku, stores = shop
    other = f"{sku}-large"
    with Session(database_engine()) as db, db.begin():
        part = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        twin = Variant(
            product_id=part.product_id,
            sku=other,
            options={"size": "large"},
            price_vnd=part.price_vnd,
        )
        db.add(twin)
        db.flush()
        db.add(Inventory(store_id=stores[0], variant_id=twin.id, on_hand=1))
    order_id = bought(shop, 2)
    claim = asked(buyer, order_id, other)
    done(act(admin, order_id, claim, "approve"))
    with Session(database_engine()) as db, db.begin():
        unit_ids = db.scalars(
            select(OrderUnit.id).join(OrderLine).where(OrderLine.order_id == order_id)
        ).all()
        # Yesterday: other tests plan the days from today on anew.
        start = database_time(db) - timedelta(days=1)
        day = start.astimezone(local_time).date()
        if db.get(WorkshopDay, (stores[0], day)) is None:
            db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[]))
            db.flush()
        visit = Booking(
            id=uuid4(),
            order_id=order_id,
            service_code="quick-check",
            service_revision=1,
            name="Quick check",
            store_id=stores[0],
            day=day,
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            state="completed",
            completed_at=start,
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
            policy={"fitted_return_terms": {}},
        )
        db.add(visit)
        db.flush()
        db.add_all(
            BookingUnit(booking_id=visit.id, unit_id=unit_id, fitted=fitted)
            for unit_id in unit_ids
        )
    # The order page offers no change of mind for the one that is not claimed yet.
    [left] = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_units"]
    assert left["change_of_mind"] is not fitted
    assert [row["sku"] for row in left["exchange"]] == ([] if fitted else [other])
    done(act(admin, order_id, claim, "receive", **passed))
    [seen] = buyer.get(f"/api/orders/{order_id}").json()["aftercare"]["return_claims"]
    assert seen["exchange"]["reserved"] is not fitted
    swapped = act(admin, order_id, claim, "exchange")
    assert swapped.status_code == (409 if fitted else 200), swapped.text


def test_a_reserved_exchange_is_kept_until_its_last_day(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    large = add_size(sku, "L", stores)
    order_id = bought(shop)
    claim = asked(buyer, order_id, large)
    done(act(admin, order_id, claim, "approve"))

    def look() -> bool:
        """The sweep chose this one, but a new look under the lock decides."""
        with Session(database_engine()) as db, db.begin():
            expire_exchange(db, order_id, UUID(claim))
        with Session(database_engine()) as db:
            return db.get_one(ReturnClaim, UUID(claim)).exchange_lot is not None

    assert look() and on_hand(large)[0] == (1, 1)
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(ReturnClaim, UUID(claim))
        row.exchange_expires_at = database_time(db) - timedelta(seconds=1)
    assert not look() and on_hand(large)[0] == (1, 0)


def test_one_person_sends_twenty_photos_a_day(shop: Shop) -> None:
    owner_id = buyer_id(shop[2])
    with Session(database_engine()) as db, db.begin():
        earlier = database_time(db) - timedelta(hours=1)
        db.add_all(
            ReturnPhoto(order_id=None, owner_id=owner_id, created_at=earlier)
            for _ in range(19)
        )

    def count() -> None:
        with Session(database_engine()) as db, db.begin():
            sent = count_upload(db, owner_id)
            db.add(ReturnPhoto(order_id=None, owner_id=owner_id, created_at=sent))

    with ThreadPoolExecutor(1) as pool:
        with Session(database_engine()) as db, db.begin():
            # A photo for another order of this person is being counted.
            lock_photo_limit(db, owner_id)
            twentieth = pool.submit(count)
            wait_until_blocking(db)
        twentieth.result(timeout=20)
    with pytest.raises(HTTPException, match="photo_limit"):
        count()


def test_a_warranty_request_takes_only_the_listed_steps(shop: Shop) -> None:
    buyer, admin, _, _ = shop
    order_id = bought(shop)
    [unit] = buyer.get(f"/api/orders/{order_id}/warranty").json()

    def ask() -> tuple[int, dict[str, Any]]:
        answer = buyer.post(
            f"/api/orders/{order_id}/warranty-requests",
            headers=cash_headers(uuid4().hex),
            json={"unit_id": unit["unit_id"], "fault": "It creaks"},
        )
        return answer.status_code, answer.json()

    status, asked_for = ask()
    assert status == 201
    listed = {
        "requested": ["accepted", "refused"],
        "accepted": ["sent_to_brand", "repaired", "refused", "closed"],
        "sent_to_brand": ["repaired", "refused", "closed"],
        "repaired": ["closed"],
        "refused": [],
        "closed": [],
    }
    for reached, following in listed.items():
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(WarrantyRequest, UUID(asked_for["request_id"]))
            row.status, row.note = reached, "Checked"
        [seen] = admin.get(f"/api/admin/orders/{order_id}/warranty").json()
        assert seen["next_steps"] == following
        # One request at a time, until this one has ended.
        if following:
            assert ask() == (409, {"detail": {"code": "warranty_already_requested"}})
    assert ask()[0] == 201


def test_a_frame_number_has_three_to_forty_signs() -> None:
    assert tidy_serial("a 1-") == "A1-"
    assert tidy_serial("A" * 40) == "A" * 40
    for wrong in ("A1", "A" * 41):
        with pytest.raises(ValueError, match="invalid serial"):
            tidy_serial(wrong)


def test_goods_paid_in_cash_are_bought_when_they_are_handed_over(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id, amount = pickup_order(buyer, sku, stores[0])

    def bought_at() -> datetime | None:
        with Session(database_engine()) as db:
            unit = db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
            ).one()
            return purchased(db, db.get_one(Order, order_id), unit)

    assert bought_at() is None
    paid = admin.post(
        f"/api/admin/orders/{order_id}/cash/pickup",
        headers=cash_headers("paid"),
        json={"action": "collect", "amount_minor": amount},
    )
    assert paid.status_code == 200, paid.text
    assert bought_at() == collected_at(order_id)


def test_a_part_goes_on_the_bike_at_the_desk_of_the_store_that_handed_over_both(
    shop: Shop, desk: Desk
) -> None:
    buyer, admin, _, stores = shop
    bike = desk.bikes[0]
    added = buyer.post(
        f"/api/me/bikes/{bike}/items",
        headers=headers,
        json={"sku": desk.part_sku, "loose": True, **cart_version(buyer)},
    )
    assert added.status_code == 201, added.text
    # The quote is for the cart as it is, with the part that belongs to the bike.
    order_id = card_order(buyer, desk.part_sku, stores[0])
    capture(order_id)
    collect(admin, order_id)

    def offered() -> object:
        [unit] = admin.get(f"/api/admin/orders/{order_id}").json()["units"]
        return unit["owned_bike"] and unit["owned_bike"]["id"]

    assert offered() == str(bike)
    with Session(database_engine()) as db, db.begin():
        db.get_one(OrderUnit, bike).pickup_store_id = stores[1]
    assert offered() is None


def test_cash_is_not_taken_for_an_order_that_owes_none(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id, amount = pickup_order(buyer, sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        db.get_one(Payment, order_id).state = "void"
    refused = admin.post(
        f"/api/admin/orders/{order_id}/cash/pickup",
        headers=cash_headers("void"),
        json={"action": "collect", "amount_minor": amount},
    )
    assert (refused.status_code, code(refused)) == (409, "pickup_not_ready")
    with Session(database_engine()) as db:
        assert db.get_one(Payment, order_id).state == "void"


def test_a_missed_free_service_is_used_until_staff_correct_it(shop: Shop) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop)
    [bike] = first_service(buyer, order_id)
    start = starts(buyer, stores[0], soon_day(stores[0]), "first-year-service")[0]
    status, visit = book_service(
        buyer, order_id, bike["unit_id"], stores[0], start, "missed"
    )
    assert status == 201, visit
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(Booking, UUID(str(visit["id"])))
        row.state = "no_show"
    assert first_service(buyer, order_id)[0]["can_book"] is False
    corrected = admin.post(
        f"/api/admin/bookings/{visit['id']}/correct",
        headers=headers,
        json={"revision": visit["revision"], "reason": "Wrong button"},
    )
    assert corrected.status_code == 200, corrected.text
    assert first_service(buyer, order_id)[0]["can_book"] is True


def test_a_count_from_before_a_sale_is_refused(checkout_data: Data) -> None:
    client, sku, (store, _) = checkout_data
    with TestClient(app, base_url=origin) as clerk:
        staff_login(clerk, store)
        path = f"/api/admin/stock/{store}"

        def seen() -> dict[str, Any]:
            [row] = clerk.get(path, params={"sku": sku}).json()
            return dict(row)

        def count(page: dict[str, Any]) -> tuple[int, str]:
            answer = clerk.post(
                path,
                headers=headers,
                json={
                    "sku": sku,
                    "lot": page["lot"],
                    "action": "adjust",
                    "delta": 1,
                    "revision": page["revision"],
                    "reason": "Recounted",
                },
            )
            return answer.status_code, "" if answer.is_success else code(answer)

        before = seen()
        where = {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
        placed = client.post(
            "/api/orders",
            headers=cash_headers("sale"),
            json=pay_request(client, sku, 1, **where),
        )
        assert placed.status_code == 201, placed.text
        assert count(before) == (409, "stock_changed")
        held = seen()
        capture(UUID(placed.json()["order_id"]))
        assert count(held) == (409, "stock_changed")
        assert count(seen()) == (200, "")


@pytest.mark.parametrize("withdrawn", [False, True])
def test_a_returned_part_is_sold_again_only_while_its_fit_is_trusted(
    checkout_data: Data, withdrawn: bool
) -> None:
    client, sku, (store, _) = checkout_data
    pin, host_sku = measured_fit(sku, store)
    order_id, _, amount = pay_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        # The workshop fitted them, and then the customer took them.
        visit.state, visit.completed_at = "completed", database_time(db)
        db.execute(
            update(BookingUnit)
            .where(BookingUnit.booking_id == visit.id)
            .values(fitted=True)
        )
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        collect(admin, order_id)
        claim = ask_return(client, order_id, 0, "faulty")
        if withdrawn:
            with Session(database_engine()) as db, db.begin():
                db.get_one(HardwareFitEvidence, int(pin)).withdrawn_at = database_time(
                    db
                )
        decide_return(
            admin, order_id, claim, "approve", "receive", "settle", issue="faulty"
        )
    [first, _] = client.get(f"/api/orders/{order_id}").json()["units"]
    assert first["disposition"] == ("quarantined" if withdrawn else "restored")
