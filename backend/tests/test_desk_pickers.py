"""What the staff desk offers to pick from, per store."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_abuse_limits import visitor
from test_checkout import headers, staff_login
from test_returns import Shop, ask_with_photos, bought
from test_rewards import buyer_id, capture, card_order

from tori.db import database_engine
from tori.models import (
    Booking,
    BookingUnit,
    Checkout,
    HardwareFitEvidence,
    Order,
    OrderClaim,
    OrderLine,
    OrderUnit,
    ProductTranslation,
    ReturnClaim,
    Service,
    SupportThread,
    Transfer,
    Variant,
    WorkshopDay,
)
from tori.rates import database_time, local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_parts_to_pick_are_those_on_the_shelf_of_the_own_store(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, (store, other) = checkout_data
    pin, _ = test_checkout.measured_fit(sku, store)
    path = f"/api/admin/repair-parts/{store}"
    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as stranger:
        staff_login(clerk, store)
        staff_login(stranger, other)
        assert stranger.get(path).status_code == 404

        def lots(term: str) -> dict[str, int | None]:
            rows = clerk.get(path, params={"q": term}).json()
            assert {row["sku"] for row in rows} <= {sku}
            return {row["lot"]: row["fit_evidence_id"] for row in rows}

        assert lots(sku.lower())["tested-attachment"] == int(pin)
        assert lots(sku)["replacement"] is None
        assert lots("no such part") == {}
        for refused in (path, "/api/admin/orders"):
            answer = clerk.get(refused, params={"q": "a\x00b"})
            assert answer.status_code == 422, refused
        # What the server would refuse for the quote is not offered as evidence.
        with Session(database_engine()) as db, db.begin():
            evidence = db.get_one(HardwareFitEvidence, int(pin))
            evidence.withdrawn_at = database_time(db)
        assert lots(sku)["tested-attachment"] is None
        assert visitor(uuid4().hex).get(path).status_code in (401, 403)


def test_completed_visits_of_a_unit_are_for_the_store_that_handed_it_over(
    shop: Shop,
) -> None:
    buyer, _, _, stores = shop
    order_id = bought(shop)
    unit = UUID(buyer.get(f"/api/orders/{order_id}").json()["units"][0]["id"])
    done, open_visit = uuid4(), uuid4()
    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        today = now.astimezone(local_time).date()
        row = db.get_one(OrderUnit, unit)
        store = row.pickup_store_id or row.source_store_id
        name = db.get_one(Order, order_id).snapshot["contact"]["name"]
        if db.get(WorkshopDay, (store, today)) is None:
            db.add(WorkshopDay(store_id=store, day=today, intervals=[]))
            db.flush()
        service = db.get_one(Service, "repair-assessment").name_vi
        for visit in (done, open_visit):
            db.add(
                Booking(
                    id=visit,
                    order_id=order_id,
                    service_code="repair-assessment",
                    service_revision=1,
                    name="Assessment",
                    store_id=store,
                    day=today,
                    starts_at=now - timedelta(hours=2),
                    ends_at=now - timedelta(hours=1),
                    state="completed" if visit == done else "booked",
                    completed_at=now if visit == done else None,
                    gross_minor=0,
                    discount_minor=0,
                    net_minor=0,
                    policy={},
                )
            )
            db.flush()
            db.add(BookingUnit(booking_id=visit, unit_id=unit))
    path = f"/api/admin/units/{unit}/completed-visits"
    other = next(item for item in stores if item != store)
    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as stranger:
        staff_login(clerk, store)
        staff_login(stranger, other)
        assert stranger.get(path).status_code == 404
        assert buyer.get(path).status_code in (401, 403)
        assert clerk.get(path.replace(str(unit), str(uuid4()))).status_code == 404

        def found(term: str) -> list[str]:
            rows = clerk.get(path, params={"q": term}).json()
            return [row["id"] for row in rows]

        for term in ("", str(done)[:8], name.upper(), service.upper()):
            assert found(term) == [str(done)], term
        assert found("someone else") == []


def test_open_returns_are_listed_for_the_store_that_takes_them(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    order_id = bought(shop)
    asked = ask_with_photos(buyer, order_id, [], issue="change_of_mind")
    assert asked.status_code == 201, asked.text
    with Session(database_engine()) as db, db.begin():
        claim_id = db.scalars(
            select(ReturnClaim.id).where(ReturnClaim.order_id == order_id)
        ).one()
        name = db.get_one(Order, order_id).snapshot["contact"]["name"]
        line = db.scalars(select(OrderLine).where(OrderLine.order_id == order_id)).one()
        line.name = sku
        product = db.get_one(Variant, line.variant_id).product_id
        for locale, label in (("vi", "Mũ bảo hiểm"), ("en", "Helmet")):
            db.merge(
                ProductTranslation(
                    product_id=product, locale=locale, name=label, description=""
                )
            )

    def listed(client: TestClient, locale: str = "vi") -> list[dict[str, object]]:
        # Other tests leave claims behind, so walk every page.
        seen: list[dict[str, object]] = []
        url = "/api/admin/returns"
        while page := client.get(f"{url}?offset={len(seen)}&locale={locale}").json():
            assert isinstance(page, list), page
            seen += page
        return [row for row in seen if row["id"] == str(claim_id)]

    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as stranger:
        staff_login(clerk, stores[0])
        staff_login(stranger, stores[1])
        (row,) = listed(clerk)
        assert (row["order_id"], row["customer_name"], row["sku"], row["status"]) == (
            str(order_id),
            name,
            sku,
            "requested",
        )
        assert row["store_id"] == stores[0]
        assert row["name"] == "Mũ bảo hiểm"
        assert listed(clerk, "en")[0]["name"] == "Helmet"
        assert listed(stranger) == []
        assert listed(admin) == [row]
        assert buyer.get("/api/admin/returns").status_code in (401, 403)
        with Session(database_engine()) as db, db.begin():
            db.get_one(ReturnClaim, claim_id).status = "withdrawn"
        assert listed(clerk) == []


def test_a_store_that_only_sent_the_goods_sees_no_visit_and_no_return(
    shop: Shop,
) -> None:
    buyer, _, _, (here, sender) = shop
    order_id = bought(shop)
    with Session(database_engine()) as db, db.begin():
        moved = Transfer(
            order_id=order_id,
            source_store_id=sender,
            destination_store_id=here,
            status="arrived",
        )
        db.add(moved)
        db.flush()
        unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
        ).one()
        unit.source_store_id, unit.transfer_id = sender, moved.id
    asked = ask_with_photos(buyer, order_id, [], issue="change_of_mind")
    assert asked.status_code == 201, asked.text
    seen = {}
    for store in (here, sender):
        with visitor(uuid4().hex) as clerk:
            staff_login(clerk, store)
            page = clerk.get(f"/api/admin/orders/{order_id}").json()
            assert len(page["transfers"]) == 1
            seen[store] = (page["pickup"] is not None, len(page["returns"]))
    # The reason of a return and the hour of a pickup are for the store that needs them.
    assert seen == {here: (True, 1), sender: (False, 0)}


def test_support_threads_name_the_customer_to_the_store_of_the_order(
    shop: Shop,
) -> None:
    buyer, admin, _, stores = shop
    order_id = bought(shop)
    with Session(database_engine()) as db, db.begin():
        name = db.get_one(Order, order_id).snapshot["contact"]["name"]
        # An ordinary order belongs to its account without a claim.
        assert db.get(OrderClaim, order_id) is None
        guest = SupportThread(order_id=order_id, first_id=uuid4())
        db.add(guest)
        db.flush()
        guest_thread = str(guest.id)
    root = "/api/support/threads"
    sent = buyer.post(
        root, headers=headers, json={"client_id": str(uuid4()), "body": "Hello"}
    )
    assert sent.status_code == 200, sent.text
    threads = [guest_thread, sent.json()["id"]]

    def named(client: TestClient) -> list[tuple[str | None, str | None]]:
        rows = {row["id"]: row for row in client.get(root).json()["threads"]}
        return [
            (rows[item]["customer_name"], rows[item]["order_id"]) for item in threads
        ]

    def newest(client: TestClient) -> list[bool]:
        rows = {row["id"]: row for row in client.get(root).json()["threads"]}
        return [rows[item]["newest_order"] for item in threads]

    try:
        with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as stranger:
            staff_login(clerk, stores[0])
            staff_login(stranger, stores[1])
            assert named(clerk) == named(admin) == [(name, str(order_id))] * 2
            # The chat of a guest is for the stores of its order only.
            rows = {row["id"]: row for row in stranger.get(root).json()["threads"]}
            assert guest_thread not in rows
            account = rows[threads[1]]
            assert (account["customer_name"], account["order_id"]) == (None, None)
            # The chat of an account names no order, so the desk says which one it is.
            assert newest(clerk) == [False, True]
        # The customer's own list stays as it was.
        (own,) = buyer.get(root).json()["threads"]
        assert own["id"] == threads[1]
        assert (own["customer_name"], own["order_id"]) == (None, None)
    finally:
        with Session(database_engine()) as db, db.begin():
            for item in threads:
                db.get_one(SupportThread, UUID(item)).closed = True


def test_support_thread_links_the_newest_order_that_still_stands(shop: Shop) -> None:
    buyer, admin, sku, stores = shop
    first = bought(shop)
    account = buyer_id(sku)
    sent = buyer.post(
        "/api/support/threads",
        headers=headers,
        json={"client_id": str(uuid4()), "body": "Hello"},
    )
    assert sent.status_code == 200, sent.text

    def linked() -> UUID:
        rows = admin.get("/api/support/threads").json()["threads"]
        (order,) = [row["order_id"] for row in rows if row["id"] == sent.json()["id"]]
        return UUID(order)

    def add(days: int, payable: int, state: str, owner: UUID = account) -> UUID:
        """An order placed and payable so many days after the first one."""
        with Session(database_engine()) as db, db.begin():
            source = db.get_one(Order, first)
            at = datetime.fromisoformat(source.snapshot["reserved_at"])
            checkout = Checkout(user_id=account, is_current=False)
            db.add(checkout)
            db.flush()
            order = Order(
                checkout_id=checkout.id,
                quote_id=source.quote_id,
                principal=owner,
                request_key=uuid4().hex,
                request_digest="",
                state=state,
                deadline=at + timedelta(days=payable),
                currency=source.currency,
                total_minor=source.total_minor,
                snapshot=source.snapshot
                | {"reserved_at": (at + timedelta(days=days)).isoformat()},
            )
            db.add(order)
            db.flush()
            return order.id

    try:
        # An older order may be payable for longer: that does not make it the newest.
        add(-1, 30, "kept")
        assert linked() == first
        cancelled = card_order(buyer, sku, stores[0], 1)
        capture(cancelled)
        assert linked() == cancelled
        with Session(database_engine()) as db, db.begin():
            for unit in db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == cancelled)
            ):
                unit.disposition = "cancelled"
        assert linked() == first
        # Never paid: closed, or past its deadline and not closed yet.
        add(2, 30, "closed")
        add(3, -1, "pending")
        assert linked() == first
        # A claimed guest order belongs to the account that claimed it.
        guest = add(4, 30, "kept", uuid4())
        assert linked() == first
        with Session(database_engine()) as db, db.begin():
            db.add(OrderClaim(order_id=guest, user_id=account))
        assert linked() == guest
    finally:
        with Session(database_engine()) as db, db.begin():
            db.get_one(SupportThread, UUID(sent.json()["id"])).closed = True
