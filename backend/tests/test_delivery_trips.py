"""A simulated trip: who may see it, who may steer it, and what it never decides."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_cash import (
    delivery_order,
    delivery_zone,
    history,
    sign_in,
    together,
)
from test_checkout import (
    headers,
    order_mails,
    origin,
    pay_request,
    set_price,
    staff_login,
)
from test_rewards import past_order

from tori.account_deletion import without_person
from tori.account_export import order_records
from tori.account_mail import MailMessage
from tori.admin_audit import audit_change
from tori.auth import token_hash
from tori.cash import cash_delivery
from tori.db import database_engine
from tori.delivery_trips import last_trip, ward
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Checkout,
    DeliveryCoverage,
    DeliveryLocality,
    DeliveryTrip,
    GuestSession,
    Order,
    OrderAccessGrant,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Shipment,
    ShippingWeightBand,
    Store,
    Transfer,
    User,
)
from tori.models import Session as LoginSession
from tori.order_access import grant_cookie
from tori.orders import decide_capture
from tori.rates import database_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
address = "12 Hàng Bài, Phường Cầu Giấy, Thành phố Hà Nội"


def client(name: str) -> TestClient:
    return TestClient(app, base_url=origin, client=(f"{name}-{uuid4().hex}", 5000))


def hanoi_order(
    buyer: TestClient, sku: str, stores: list[int]
) -> tuple[UUID, str, int, int]:
    """A paid order that the Hanoi store delivers inside the city."""
    with Session(database_engine()) as db, db.begin():
        store = db.scalars(select(Store.id).where(Store.code == "hanoi")).one()
        db.merge(DeliveryLocality(code="ha-noi", active=True))
        db.flush()
        db.merge(DeliveryCoverage(locality="ha-noi", store_id=store, lead_days=0))
        db.merge(
            ShippingWeightBand(
                locality="ha-noi", max_weight_grams=50_000, fee_vnd=0, active=True
            )
        )
    body = pay_request(
        buyer, sku, 1, delivery_locality="ha-noi", delivery_address=address
    )
    placed = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "order"}, json=body
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    total = buyer.get(f"/api/orders/{order_id}").json()["total_minor"]
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, f"intent-{sku}", total, "VND")
    shipment = buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]
    assert shipment["store_id"] == store and shipment["status"] == "preparing"
    path = f"/api/admin/orders/{order_id}/shipments/{shipment['id']}"
    return order_id, path, store, next(other for other in stores if other != store)


def simulated_mails(order_id: UUID) -> list[MailMessage]:
    """The mails about the parcel; each says what it is and promises nothing more."""
    mails = [mail for mail in order_mails(order_id) if mail.purpose != "confirm_order"]
    for mail in mails:
        words = f"{mail.subject} {mail.body}"
        assert mail.subject.startswith("Mô phỏng · ")
        for claim in ("TORI-", "mã vận đơn", "hãng vận chuyển"):
            assert claim not in words
    return mails


def rewind(seconds: float) -> None:
    """Let this much time pass for every trip on the road."""
    with Session(database_engine()) as db, db.begin():
        gone = timedelta(seconds=seconds)
        db.execute(
            update(DeliveryTrip).values(
                started_at=DeliveryTrip.started_at - gone,
                moved_at=DeliveryTrip.moved_at - gone,
            )
        )


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_customer_follows_a_trip_that_never_delivers_by_itself(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    seen = f"/api/orders/{order_id}/trips"
    with client("staff") as staff:
        staff_login(staff, store)
        # Nothing to follow before staff start a ride; the order itself says "preparing".
        assert buyer.get(seen).json()["deliveries"] == []

        begun = staff.post(
            f"{path}/trip", headers=headers, json={"action": "start", "pace": "demo"}
        )
        assert begun.status_code == 200, begun.text
        # The parcel left by the ordinary rules, with no number and no carrier.
        assert len(history(order_id, "dispatch:")) == 1
        [parcel] = buyer.get(f"/api/orders/{order_id}").json()["shipments"]
        assert parcel["status"] == "shipped" and parcel["tracking"] is None
        [sent] = simulated_mails(order_id)
        assert sent.purpose == "notify_shipped_simulated"
        rewind(60)
        answer = buyer.get(seen)
        assert answer.headers["Cache-Control"] == "no-store"
        row = answer.json()["deliveries"][0]
        assert row["status"] == "shipped"
        assert row["place"] == "Phường Cầu Giấy"
        moving = row["trip"]
        assert moving["state"] == "moving" and moving["step"] == "on_way"
        assert 0.49 < moving["fraction"] < 0.6
        assert 50 < moving["remaining_seconds"] <= 60
        # The house number and street never appear, only the ward.
        assert "Hàng Bài" not in answer.text and "12" not in row["place"]
        road = buyer.get(f"{seen}/{moving['id']}/road").json()
        assert len(road["line"]) > 10 and road["bounds"][0] < road["line"][0][0]
        west, east = sorted((road["line"][0][0], road["line"][-1][0]))
        assert west - 0.05 < moving["position"][0] < east + 0.05

        rewind(5000)
        door = buyer.get(seen).json()["deliveries"][0]
        assert door["trip"]["state"] == "arrived" and door["trip"]["fraction"] == 1
        assert door["status"] == "shipped" and door["delivered_at"] is None

        assert staff.post(f"{path}/deliver", headers=headers).status_code == 200
        done = buyer.get(seen).json()["deliveries"][0]
        assert done["status"] == "delivered" and done["trip"]["state"] == "delivered"
        assert done["delivered_at"] is not None
        [over] = simulated_mails(order_id)
        assert over.purpose == "notify_delivered"
        late = staff.post(
            f"{path}/trip", headers=headers, json={"action": "start", "pace": "demo"}
        )
        assert late.status_code == 409


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_only_the_buyer_and_the_store_in_charge_see_and_steer_a_trip(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, elsewhere = hanoi_order(buyer, sku, stores)
    start = {"action": "start", "pace": "demo"}
    with (
        client("here") as here,
        client("there") as there,
        client("admin") as admin,
        client("other") as other,
        client("guest") as guest,
    ):
        staff_login(here, store)
        staff_login(there, elsewhere)
        staff_login(admin, None)
        email = sign_in(other)
        assert (
            there.post(f"{path}/trip", headers=headers, json=start).status_code == 404
        )
        for stranger in (buyer, other, guest):
            refused = stranger.post(f"{path}/trip", headers=headers, json=start)
            assert refused.status_code == 403
        assert here.post(f"{path}/trip", headers=headers, json=start).status_code == 200
        # A page of another site cannot press the button for the staff member.
        assert here.post(f"{path}/trip", json=start).status_code == 403

        seen = f"/api/orders/{order_id}/trips"
        trip = buyer.get(seen).json()["deliveries"][0]["trip"]["id"]
        for page in (seen, f"{seen}/{trip}/road"):
            assert buyer.get(page).status_code == 200
            assert other.get(page).status_code == 404
            assert guest.get(page).status_code == 401
            # Staff read it through their own address, with their own rights.
            assert here.get(page).status_code in (401, 404)
        # The link in a guest's mail opens this order for a while.
        token = uuid4().hex
        guest.cookies.set(grant_cookie, token)
        with Session(database_engine()) as db, db.begin():
            db.add(
                OrderAccessGrant(
                    token_hash=token_hash(token),
                    order_id=order_id,
                    expires_at=database_time(db) + timedelta(hours=1),
                )
            )
        for page in (seen, f"{seen}/{trip}/road"):
            assert guest.get(page).status_code == 200
        with Session(database_engine()) as db, db.begin():
            db.get_one(OrderAccessGrant, token_hash(token)).expires_at = database_time(
                db
            )
        assert guest.get(seen).status_code == 404
        desk = f"/api/admin/orders/{order_id}/trips"
        for page in (desk, f"{desk}/{trip}/road"):
            assert here.get(page).status_code == 200
            assert admin.get(page).status_code == 200
            assert buyer.get(page).status_code == 403
        assert there.get(f"{desk}/{trip}/road").status_code == 404
        assert there.get(desk).json()["deliveries"] == []
        assert buyer.get(f"{seen}/{uuid4()}/road").status_code == 404
        # An order of their own does not open the road to someone else's address.
        with Session(database_engine()) as db:
            user_id = db.scalars(select(User.id).where(User.email == email)).one()
        own = past_order(user_id)
        assert other.get(f"/api/orders/{own}/trips").json()["deliveries"] == []
        assert other.get(f"/api/orders/{own}/trips/{trip}/road").status_code == 404


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_two_people_start_one_trip(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("one") as one, client("two") as two:
        staff_login(one, store)
        staff_login(two, store)
        start: dict[str, object] = {"action": "start", "pace": "demo"}
        assert together(
            (one, f"{path}/trip", "a", start), (two, f"{path}/trip", "b", start)
        ) == [200, 200]
        other_pace = one.post(
            f"{path}/trip", headers=headers, json={"action": "start", "pace": "real"}
        )
        assert other_pace.status_code == 409
        assert other_pace.json()["detail"]["code"] == "trip_running"
    assert len(history(order_id, "dispatch:")) == 1
    with Session(database_engine()) as db:
        rows = db.scalars(
            select(DeliveryTrip).join(Shipment).where(Shipment.order_id == order_id)
        ).all()
        assert [row.attempt for row in rows] == [1]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_only_the_buyer_and_who_may_send_read_the_address_and_phone(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, _, store, elsewhere = hanoi_order(buyer, sku, stores)
    with Session(database_engine()) as db:
        contact = db.get_one(Order, order_id).snapshot["contact"]
        name, phone = contact["name"], contact["phone"]
    seen, desk = f"/api/orders/{order_id}", f"/api/admin/orders/{order_id}"
    with (
        client("here") as here,
        client("there") as there,
        client("admin") as admin,
        client("other") as other,
        client("guest") as guest,
    ):
        staff_login(here, store)
        staff_login(there, elsewhere)
        staff_login(admin, None)
        sign_in(other)
        for shown in (buyer.get(seen), here.get(desk), admin.get(desk)):
            assert shown.headers["Cache-Control"] == "no-store"
            assert shown.json()["delivery"] == {
                "name": name,
                "address": address,
                "phone": phone,
            }
        for reader, page, status in (
            (guest, seen, 401),
            (other, seen, 404),
            (here, seen, 401),
            (buyer, desk, 403),
            (there, desk, 404),
        ):
            refused = reader.get(page)
            assert refused.status_code == status
            assert "Hàng Bài" not in refused.text and phone not in refused.text

        # A store with another part of the order, or a parcel it never sent, learns
        # no address.
        with Session(database_engine()) as db, db.begin():
            transfer = Transfer(
                order_id=order_id,
                source_store_id=elsewhere,
                destination_store_id=store,
                status="allocated",
            )
            db.add(transfer)
            sent = db.scalars(
                select(OrderUnit).join(OrderLine).where(OrderLine.order_id == order_id)
            ).one()
            db.flush()
            db.add(
                OrderUnit(
                    line_id=sent.line_id,
                    ordinal=2,
                    source_store_id=elsewhere,
                    pickup_store_id=store,
                    transfer_id=transfer.id,
                    gross_minor=0,
                    discount_minor=0,
                    net_minor=0,
                )
            )
        elsewhere_seen = there.get(desk)
        assert elsewhere_seen.status_code == 200
        assert elsewhere_seen.json()["delivery"] is None
        for parcel, told in (
            ("reserved", False),
            ("cancelled", False),
            ("preparing", True),
        ):
            with Session(database_engine()) as db, db.begin():
                db.execute(
                    update(Shipment)
                    .where(Shipment.order_id == order_id)
                    .values(status=parcel)
                )
            for sender in (here, admin):
                assert (sender.get(desk).json()["delivery"] is not None) is told

        # The link in a guest's mail opens this order for a while.
        token = uuid4().hex
        guest.cookies.set(grant_cookie, token)
        with Session(database_engine()) as db, db.begin():
            db.add(
                OrderAccessGrant(
                    token_hash=token_hash(token),
                    order_id=order_id,
                    expires_at=database_time(db) + timedelta(hours=1),
                )
            )
        assert guest.get(seen).json()["delivery"] == {
            "name": name,
            "address": address,
            "phone": phone,
        }

        for page in ("/api/admin/orders", f"{seen}/trips", f"{desk}/trips"):
            listed = (buyer if page.startswith(seen) else here).get(page)
            assert listed.status_code == 200
            assert "Hàng Bài" not in listed.text and phone not in listed.text
        for mail in order_mails(order_id):
            assert "Hàng Bài" not in mail.body and phone not in mail.body

        # What an erased account leaves of the order names nobody.
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, order_id)
            order.snapshot = without_person(order.snapshot)
        assert buyer.get(seen).json()["delivery"] is None
        assert here.get(desk).json()["delivery"] is None
        assert admin.get(desk).json()["delivery"] is None


def shown_trip(path: str) -> str:
    with Session(database_engine()) as db:
        trip = last_trip(db, UUID(path.rsplit("/", 1)[1]))
    return str(trip.id if trip else uuid4())


def steer(staff: TestClient, path: str, code: int = 200, **body: object) -> Any:
    """Press a button on a page that shows the last trip, unless `trip_id` differs."""
    if "revision" in body and "trip_id" not in body:
        body["trip_id"] = shown_trip(path)
    answer = staff.post(f"{path}/trip", headers=headers, json=body)
    assert answer.status_code == code, answer.text
    return answer.json()["trip" if code == 200 else "detail"]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_staff_pause_speed_up_and_skip_a_trip(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, elsewhere = hanoi_order(buyer, sku, stores)
    with client("staff") as staff, client("there") as there:
        staff_login(staff, store)
        staff_login(there, elsewhere)
        steer(staff, path, 409, action="pause", revision=1)
        steer(staff, path, action="start", pace="demo")
        rewind(30)
        stopped = steer(staff, path, action="pause", revision=1)
        assert stopped["state"] == "paused" and stopped["revision"] == 2
        assert 0.25 <= stopped["fraction"] < 0.35
        rewind(1000)
        assert (
            buyer.get(f"/api/orders/{order_id}/trips").json()["deliveries"][0]["trip"][
                "fraction"
            ]
            == stopped["fraction"]
        )
        # A second screen still showing the first state changes nothing.
        stale = steer(staff, path, 409, action="speed", revision=1, speed=10)
        assert stale["code"] == "trip_changed"
        steer(staff, path, 422, action="speed", revision=2, speed=31)
        steer(there, path, 404, action="resume", revision=2)
        assert (
            buyer.post(
                f"{path}/trip",
                headers=headers,
                json={"action": "next", "revision": 2, "trip_id": stopped["id"]},
            ).status_code
            == 403
        )
        steer(staff, path, action="resume", revision=2)
        fast = steer(staff, path, action="speed", revision=3, speed=10)
        assert fast["speed"] == 10 and fast["state"] == "moving"
        near = steer(staff, path, action="next", revision=4)
        assert near["step"] == "near" and 0.85 <= near["fraction"] < 1
        door = steer(staff, path, action="next", revision=5)
        assert door["state"] == "arrived"
        for action in ({"action": "next"}, {"action": "pause"}):
            assert (
                steer(staff, path, 409, revision=6, **action)["code"] == "trip_arrived"
            )
    shipment = buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]
    assert shipment["status"] == "shipped"
    # Each change staff made is on the record, the refused ones are not.
    with Session(database_engine()) as db:
        logged = db.execute(
            select(
                AdminAuditEvent.store_id,
                AdminAuditEvent.action,
                AdminAuditEvent.details,
            )
            .where(
                AdminAuditEvent.subject_id == shipment["id"],
                AdminAuditEvent.action.startswith("trip."),
            )
            .order_by(AdminAuditEvent.id)
        ).all()
    assert {row.store_id for row in logged} == {store}
    assert [(row.action, row.details) for row in logged] == [
        ("trip.start", None),
        ("trip.pause", None),
        ("trip.resume", None),
        ("trip.speed", {"speed": 10}),
        ("trip.next", None),
        ("trip.next", None),
    ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_parcel_with_a_tracking_number_is_not_simulated(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff:
        staff_login(staff, store)
        sent = {"tracking": "BY-HAND"}
        assert (
            staff.post(f"{path}/dispatch", headers=headers, json=sent).status_code
            == 200
        )
        refused = steer(staff, path, 409, action="start", pace="demo")
        assert refused["code"] == "parcel_has_tracking"
        assert buyer.get(f"/api/orders/{order_id}/trips").json()["deliveries"] == []
        desk = staff.get(f"/api/admin/orders/{order_id}/trips")
        assert desk.json()["deliveries"] == []
    [parcel] = buyer.get(f"/api/orders/{order_id}").json()["shipments"]
    assert parcel["tracking"] == "BY-HAND"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_change_log_opens_with_trips_and_trade_ins(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    _, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("admin") as admin:
        staff_login(admin, None)
        steer(admin, path, action="start", pace="demo")
        steer(admin, path, action="speed", revision=1, speed=10)
        with Session(database_engine()) as db, db.begin():
            actor = db.scalars(select(AdminAuditEvent.actor_id)).first()
            assert actor is not None
            quote = {"old_vnd": None, "new_vnd": 5_000_000}
            audit_change(db, actor, "trade_in.quote", store_id=store, details=quote)
        page = admin.get("/api/admin/audit")
        assert page.status_code == 200, page.text
        # Newest first: older entries of other tests must not replace these.
        entries = reversed(page.json()["entries"])
        rows = {row["action"]: row["details"] for row in entries}
        assert rows["trade_in.quote"] == quote
        assert rows["trip.start"] is None and rows["trip.speed"] == {"speed": 10}


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_failed_attempt_keeps_its_reason_and_the_next_start_is_a_new_attempt(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    seen = f"/api/orders/{order_id}/trips"
    with client("staff") as staff:
        staff_login(staff, store)
        steer(staff, path, action="start", pace="demo")
        rewind(5000)
        steer(staff, path, 422, action="fail", revision=1, reason="   ")
        failed = steer(staff, path, action="fail", revision=1, reason="Không có nhà")
        assert failed["state"] == "failed" and failed["failed_reason"] == "Không có nhà"
        assert (
            steer(staff, path, 409, action="fail", revision=2, reason="x")["code"]
            == "trip_not_running"
        )
        shown = buyer.get(seen).json()["deliveries"][0]
        assert shown["status"] == "shipped" and shown["trip"]["state"] == "failed"
        again = steer(staff, path, action="start", pace="demo")
        assert again["attempt"] == 2 and again["state"] == "moving"
        assert again["failed_reason"] is None
        # A page left open on the first ride: its revision fits, its ride is over.
        for action in ({"action": "fail", "reason": "Vắng"}, {"action": "pause"}):
            stale = steer(staff, path, 409, trip_id=failed["id"], revision=1, **action)
            assert stale["code"] == "trip_changed"
        now = buyer.get(seen).json()["deliveries"][0]["trip"]
        assert (now["id"], now["state"], now["revision"]) == (again["id"], "moving", 1)
    with Session(database_engine()) as db:
        logged = db.scalars(
            select(AdminAuditEvent.action).where(
                AdminAuditEvent.subject_id == path.rsplit("/", 1)[1]
            )
        ).all()
    assert sorted(logged) == [
        "shipment.dispatch",
        "shipment.miss",
        "trip.start",
        "trip.start",
    ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_failed_attempt_with_cash_counts_as_a_missed_visit(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    order_id, path, _ = delivery_order(buyer, sku)
    with client("staff") as staff, client("two") as two:
        staff_login(staff, stores[0])
        staff_login(two, stores[0])
        steer(staff, path, action="start", pace="demo")
        fail: dict[str, Any] = {
            "action": "fail",
            "trip_id": shown_trip(path),
            "revision": 1,
            "reason": "Vắng",
        }
        # Two people report the same visit: it counts once.
        assert 200 in together(
            (staff, f"{path}/trip", "a", fail), (two, f"{path}/trip", "b", fail)
        )
        assert len(history(order_id, "cash:absent:")) == 1
        # Arriving never takes the money: the order is still unpaid at the door.
        steer(staff, path, action="start", pace="demo")
        # A page left open on the first ride does not count against the second.
        assert steer(two, path, 409, **fail)["code"] == "trip_changed"
        assert len(history(order_id, "cash:absent:")) == 1
        rewind(5000)
        assert buyer.get(f"/api/orders/{order_id}").json()["cash"]["state"] == (
            "cash_due"
        )
        back = steer(staff, path, action="fail", revision=1, reason="Vắng lần hai")
        assert back["state"] == "returning" and back["failed_reason"] == "Vắng lần hai"
        assert len(history(order_id, "cash:absent:")) == 2
        steer(staff, path, 409, action="start", pace="demo")


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_missed_visit_does_not_count_on_a_parcel_delivered_meanwhile(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Between looking at the ride and counting the visit, another screen acts."""
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    order_id, path, _ = delivery_order(buyer, sku)
    shipment_id = UUID(path.rsplit("/", 1)[1])

    def act_then_count(*args: Any) -> Any:
        with Session(database_engine()) as db, db.begin():
            shipment = db.get_one(Shipment, shipment_id)
            shipment.status = "delivered"
            shipment.delivered_at = database_time(db)
        return cash_delivery(*args)

    monkeypatch.setattr("tori.delivery_trips.cash_delivery", act_then_count)
    with client("staff") as staff:
        staff_login(staff, stores[0])
        steer(staff, path, action="start", pace="demo")
        late = steer(staff, path, 409, action="fail", revision=1, reason="Vắng")
        assert late["code"] == "shipment_not_deliverable"
    assert history(order_id, "cash:absent:") == []
    with Session(database_engine()) as db:
        trip = db.scalars(
            select(DeliveryTrip).where(DeliveryTrip.shipment_id == shipment_id)
        ).one()
        assert (trip.failed_at, trip.failed_reason, trip.paused) == (None, None, False)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_reading_a_trip_waits_for_no_lock(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    """Pages ask again and again; they must not queue behind a payment or a desk."""
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    seen, desk = f"/api/orders/{order_id}/trips", f"/api/admin/orders/{order_id}/trips"
    token = uuid4().hex
    with (
        ThreadPoolExecutor(1) as pool,
        client("staff") as staff,
        client("guest") as guest,
        Session(database_engine()) as holder,
    ):
        staff_login(staff, store)
        guest.cookies.set(grant_cookie, token)
        trip = steer(staff, path, action="start", pace="demo")["id"]
        with holder.begin():
            now = database_time(holder)
            holder.add(
                OrderAccessGrant(
                    token_hash=token_hash(token),
                    order_id=order_id,
                    expires_at=now + timedelta(hours=1),
                )
            )
            # Old enough for the next request to write the time down.
            holder.execute(
                update(LoginSession).values(last_used_at=now - timedelta(days=2))
            )
        with holder.begin():
            for table in (
                User,
                LoginSession,
                GuestSession,
                OrderAccessGrant,
                Checkout,
                Order,
                Shipment,
                DeliveryTrip,
            ):
                holder.execute(select(table).with_for_update())
            for reader, page in (
                (buyer, seen),
                (guest, seen),
                (staff, desk),
                (buyer, f"{seen}/{trip}/road"),
                (staff, f"{desk}/{trip}/road"),
            ):
                assert pool.submit(reader.get, page).result(20).status_code == 200


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize("second", ["collect", "absent"])
def test_the_cash_ends_the_ride_of_a_cash_order(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    second: str,
) -> None:
    """The cash routes say how a visit went; the ride follows them."""
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    order_id, path, _ = delivery_order(buyer, sku)

    def visit(key: str, **body: object) -> None:
        for _ in range(2):  # A repeated press changes nothing.
            answer = staff.post(
                f"{path}/cash", headers={**headers, "Idempotency-Key": key}, json=body
            )
            assert answer.status_code == 200, answer.text

    def ride() -> dict[str, Any]:
        [row] = buyer.get(f"/api/orders/{order_id}/trips").json()["deliveries"]
        return {"status": row["status"], **row["trip"]}

    with client("staff") as staff:
        staff_login(staff, stores[0])
        steer(staff, path, action="start", pace="demo")
        rewind(5000)
        assert ride()["state"] == "arrived"
        plain = staff.post(f"{path}/deliver", headers=headers)
        assert plain.status_code == 409
        assert plain.json()["detail"]["code"] == "cash_confirmation_required"
        visit("one", action="absent", failed_attempts=0, reason="Vắng")
        first = ride()
        assert (first["status"], first["state"]) == ("shipped", "failed")
        assert (first["failed_reason"], first["revision"]) == ("Vắng", 2)
        gone = steer(staff, path, 409, action="fail", revision=2, reason="Vắng")
        assert gone["code"] == "trip_not_running"
        # A second person reports the same visit from a page that shows the first count.
        twice = staff.post(
            f"{path}/cash",
            headers={**headers, "Idempotency-Key": "same visit"},
            json={"action": "absent", "failed_attempts": 1, "reason": "Vắng"},
        )
        assert twice.status_code == 409
        assert twice.json()["detail"]["code"] == "new_trip_required"
        assert ride()["status"] == "shipped"

        again = steer(staff, path, action="start", pace="demo")
        assert (again["attempt"], again["state"]) == (2, "moving")
        if second == "collect":
            due = buyer.get(f"/api/orders/{order_id}").json()["cash"]["amount_minor"]
            visit("two", action="collect", amount_minor=due)
            assert (ride()["status"], ride()["state"]) == ("delivered", "delivered")
            cash = buyer.get(f"/api/orders/{order_id}").json()["cash"]
            assert cash["state"] == "cash_received"
        else:
            visit("two", action="absent", failed_attempts=1, reason="Lại vắng")
            last = ride()
            assert (last["status"], last["state"]) == ("returning", "returning")
            assert last["failed_reason"] == "Lại vắng"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_a_refused_parcel_keeps_its_ride_as_it_was(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The ride ends where the parcel turned back, also an hour later."""
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    email = sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, stores[0])
    order_id, path, _ = delivery_order(buyer, sku)
    seen, desk = f"/api/orders/{order_id}/trips", f"/api/admin/orders/{order_id}/trips"
    with client("staff") as staff:
        staff_login(staff, stores[0])
        steer(staff, path, action="start", pace="demo")
        rewind(60)
        turns: tuple[tuple[str, dict[str, object]], ...] = (
            ("returning", {"action": "refuse", "reason": "Khách từ chối"}),
            (
                "returned",
                {"action": "return", "condition": "saleable", "reason": "Nguyên hộp"},
            ),
        )
        for status, body in turns:
            answer = staff.post(
                f"{path}/cash",
                headers={**headers, "Idempotency-Key": status},
                json=body,
            )
            assert answer.status_code == 200, answer.text
            rewind(3600)
            with Session(database_engine()) as db:
                user = db.scalars(select(User).where(User.email == email)).one()
                [order] = order_records(db, user)
            [exported] = order["shipments"][0]["simulated_trips"]
            # Still named as a simulation, with no reason staff did not write for it.
            views = [(exported["state"], exported["steps"])]
            for reader, page in ((buyer, seen), (staff, desk)):
                [row] = reader.get(page).json()["deliveries"]
                assert row["status"] == status and row["trip"]["failed_reason"] is None
                views.append((row["trip"]["state"], row["trip"]["steps"]))
            for state, steps in views:
                assert state == "returning"
                reached = {step["step"] for step in steps if step["at"] is not None}
                assert reached == {"left", "on_way"}
            for button in ({"action": "resume"}, {"action": "speed", "speed": 30}):
                shown = row["trip"]["revision"]
                over = steer(staff, path, 409, revision=shown, **button)
                assert over["code"] == "trip_not_running"


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_the_ride_of_a_delivered_parcel_stops_at_the_hour_it_was_delivered(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff:
        staff_login(staff, store)
        steer(staff, path, action="start", pace="demo")
        rewind(60)
        assert staff.post(f"{path}/deliver", headers=headers).status_code == 200
    gone = timedelta(hours=1)
    rewind(gone.total_seconds())
    with Session(database_engine()) as db, db.begin():
        shipment = db.get_one(Shipment, UUID(path[-36:]))
        assert shipment.delivered_at is not None
        shipment.delivered_at -= gone
    [row] = buyer.get(f"/api/orders/{order_id}/trips").json()["deliveries"]
    assert (row["trip"]["state"], row["trip"]["fraction"]) == ("delivered", 1.0)
    # No step gets a time after the parcel was handed over.
    reached = {step["step"] for step in row["trip"]["steps"] if step["at"] is not None}
    assert reached == {"left", "on_way"}


def test_a_ward_of_another_province_has_no_road() -> None:
    def going_to(province: str) -> str | None:
        request = {"delivery_locality": province, "delivery_address": address}
        return ward(Order(snapshot={"request": request}), "hanoi")

    assert going_to("ha-noi") == "Phường Cầu Giấy"
    assert going_to("da-nang") is None


# What the mail worker of the release before this one takes from the queue.
kinds_before = (
    "send_mail_proof",
    "confirm_order",
    "notify_shipped",
    "notify_delivered",
    "invite_pickup",
    "notify_fit_withdrawal",
)


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
def test_an_older_mail_worker_leaves_the_mail_of_a_ride_alone(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    """After a rollback it would write to the buyer about a tracking number."""
    buyer, sku, stores = checkout_data
    order_id, path, store, _ = hanoi_order(buyer, sku, stores)
    with client("staff") as staff:
        staff_login(staff, store)
        steer(staff, path, action="start", pace="demo")
    with Session(database_engine()) as db:
        sent = db.scalars(
            select(OutboxJob.kind).where(
                OutboxJob.order_id == order_id,
                OutboxJob.kind.contains("shipped"),
                ~OutboxJob.kind.startswith("push_"),
            )
        ).all()
    assert sent == ["notify_shipped_simulated"]
    assert not set(sent) & set(kinds_before)
