from datetime import timedelta
from uuid import UUID, uuid4

import demo_helpers
import pytest
from demo_helpers import run
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_cash import sign_in
from test_checkout import headers, origin, pay_request, pickup_slot, staff_login
from test_rewards import capture

import tori.demand_forecast as forecast_module
from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    GroupRide,
    Inventory,
    LaunchItem,
    Order,
    PreOwnedBike,
    Product,
    User,
    Variant,
)
from tori.rates import database_time, local_time
from tori.revenue import current_revenue_report

empty_database = demo_helpers.empty_database


@pytest.fixture
def catalogue(empty_database: None) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    with Session(database_engine()) as db, db.begin():
        assert seed_demo(db) > 0


def showcase(action: str) -> str:
    status, output = run("tori.showcase", action)
    assert status == 0, output
    return output


def stock() -> list[tuple[int, int, str, int, int]]:
    with Session(database_engine()) as db:
        return list(
            db.execute(
                select(
                    Inventory.store_id,
                    Inventory.variant_id,
                    Inventory.lot,
                    Inventory.on_hand,
                    Inventory.held,
                )
                .join(Variant, Variant.id == Inventory.variant_id)
                .join(Product, Product.id == Variant.product_id)
                .where(Product.provenance["pre_owned"].astext.is_distinct_from("true"))
                .order_by(Inventory.store_id, Inventory.variant_id, Inventory.lot)
            ).tuples()
        )


def test_add_twice_renew_and_remove(catalogue: None) -> None:
    with TestClient(app, base_url=origin) as admin, Session(database_engine()) as db:
        actor = staff_login(admin, None)
        email = db.get_one(User, actor).email
        db.commit()
        before = stock()
        revenue = current_revenue_report(db, "30d", False)
        added = showcase("add")
        assert str(actor) in added and email not in added
        first = showcase("status")
        assert first.count("Present") == 10
        assert "0 xe / bikes, 0 lịch đạp / rides, 0 bình chọn / ballots" in showcase(
            "add"
        )
        assert showcase("status") == first
        units = db.execute(
            select(PreOwnedBike, Inventory).join(
                Inventory, Inventory.variant_id == PreOwnedBike.variant_id
            )
        ).all()
        assert {unit.condition_grade for unit, _ in units} == {
            "like_new",
            "good",
            "fair",
        }
        assert all(
            unit.inspected_by == actor and row.lot == "resale" and row.on_hand == 1
            for unit, row in units
        )
        assert set(db.scalars(select(AdminAuditEvent.action))) >= {
            "pre_owned.create",
            "ride.create",
            "launch.create",
            "launch.open",
        }
        for locale, label in (("vi", "Mẫu"), ("en", "Sample")):
            response = admin.get(f"/api/bikes?locale={locale}&pre_owned=true")
            assert response.status_code == 200
            assert response.text.count(label) >= 3
            assert label not in admin.get(f"/api/bikes?locale={locale}").text
        db.commit()
        with db.begin():
            now = database_time(db)
            db.execute(update(GroupRide).values(starts_at=now - timedelta(days=1)))
            db.execute(
                update(LaunchItem).values(
                    opened_at=now - timedelta(days=8), closes_at=now - timedelta(days=1)
                )
            )
        assert not admin.get("/api/rides").json()
        assert all(
            item["state"] == "ended" for item in admin.get("/api/launch/items").json()
        )
        showcase("add")
        assert len(admin.get("/api/rides").json()) == 4
        ballots = admin.get("/api/launch/items").json()
        assert len(ballots) == 3 and all(item["state"] == "open" for item in ballots)
        assert stock() == before
        assert current_revenue_report(db, "30d", False) == revenue
        db.commit()
        assert showcase("remove").count("Removed") == 10
        assert "No showcase samples" in showcase("status")
        assert "No showcase samples" in showcase("remove")
        assert stock() == before
        assert current_revenue_report(db, "30d", False) == revenue


def test_remove_keeps_what_a_customer_used_and_forecast_ignores_it(
    catalogue: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        TestClient(app, base_url=origin) as admin,
        TestClient(app, base_url=origin) as buyer,
        TestClient(app, base_url=origin) as guest,
        Session(database_engine()) as db,
    ):
        staff_login(admin, None)
        email = sign_in(buyer, verified=True)
        showcase("add")
        before = stock()
        forecast_path = "/api/admin/demand-forecast"
        forecast = admin.get(forecast_path)
        assert forecast.status_code == 200
        ballot, *_ = buyer.get("/api/launch/items").json()
        ride, *_ = buyer.get("/api/rides").json()
        vote = f"/api/launch/items/{ballot['id']}/vote"
        signup = f"/api/rides/{ride['id']}/signup"
        for path in (vote, signup):
            assert guest.put(path, headers=headers).status_code == 401
        assert buyer.put(vote, headers=headers).json() == {"votes": 1}
        assert buyer.put(signup, headers=headers).status_code == 204
        listing = db.scalars(
            select(PreOwnedBike).order_by(PreOwnedBike.unit_code)
        ).first()
        assert listing is not None
        listing_id, code = listing.id, listing.unit_code
        saved = db.scalars(
            select(Product.slug)
            .join(PreOwnedBike)
            .where(PreOwnedBike.unit_code == "TORI-SHOWCASE-2")
        ).one()
        assert (
            buyer.put(f"/api/me/favourites/{saved}", headers=headers).status_code < 300
        )
        cards = buyer.get("/api/me/favourites").json()["cards"]
        assert [card["slug"] for card in cards] == [saved]
        request = pay_request(
            buyer,
            code,
            1,
            pickup_store_id=listing.store_id,
            pickup_slot_id=pickup_slot(listing.store_id),
        )
        placed = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={**request, "email": email},
        )
        assert placed.status_code == 201, placed.text
        order_id = UUID(placed.json()["order_id"])
        output = showcase("remove")
        kept = [line for line in output.splitlines() if "Kept" in line]
        assert len(kept) == 4 and output.count("Removed") == 6
        for identity in (code, "TORI-SHOWCASE-2", ballot["id"], ride["id"]):
            assert any(identity in line and "Sample" in line for line in kept)
        assert "@" not in output
        assert buyer.get("/api/me/launch-votes").json()["items"] == [ballot["id"]]
        assert buyer.get("/api/me/rides").json()["rides"][0]["id"] == ride["id"]
        db.commit()
        capture(order_id)
        order = db.get_one(Order, order_id)
        assert order.state == "kept"
        next_week = database_time(db) + timedelta(days=8)
        monkeypatch.setattr(forecast_module, "database_time", lambda _: next_week)
        expected_forecast = forecast.json()
        expected_forecast["first_day"] = (
            next_week.astimezone(local_time).date().isoformat()
        )
        expected_forecast["last_day"] = (
            next_week.astimezone(local_time).date() + timedelta(days=27)
        ).isoformat()
        assert admin.get(forecast_path).json() == expected_forecast
        assert stock() == before
        assert code in showcase("remove")
        assert db.get(PreOwnedBike, listing_id) is not None


def test_add_requires_active_admin_and_rolls_back_a_partial_seed(
    catalogue: None,
) -> None:
    with Session(database_engine()) as db, db.begin():
        db.add(User(email="inactive@example.test", role="admin", active=False))
    status, output = run("tori.showcase", "add")
    assert status != 0 and "active admin is required" in output and "@" not in output
    with TestClient(app, base_url=origin) as admin, Session(database_engine()) as db:
        staff_login(admin, None)
        with db.begin():
            db.execute(
                update(Product)
                .where(Product.slug == "canyon-grizl-6")
                .values(lifecycle="archived")
            )
        before = stock()
        status, output = run("tori.showcase", "add")
        assert status != 0 and "canyon-grizl-6" in output
        assert "@" not in output
        assert "No showcase samples" in showcase("status")
        assert not db.scalars(
            select(AdminAuditEvent).where(AdminAuditEvent.action == "pre_owned.create")
        ).all()
        assert stock() == before
