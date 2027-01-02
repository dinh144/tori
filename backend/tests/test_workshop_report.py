from datetime import datetime, timedelta
from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_checkout import headers, member_login, origin, staff_login
from test_revenue import Till

from tori.db import database_engine
from tori.main import app
from tori.models import (
    Assessment,
    Booking,
    BookingUnit,
    RepairQuote,
    RepairStockMovement,
    Service,
    Variant,
    WorkshopDay,
    unverified_lot,
)
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
path = "/api/admin/workshop/report"
now = datetime(2071, 3, 10, 12, tzinfo=local_time)


def test_workshop_totals_follow_each_event_and_store(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, sku, (store, other) = checkout_data
    actor = staff_login(admin, None)
    monkeypatch.setattr("tori.workshop_report.database_time", lambda db: now)
    first = now.replace(hour=0) - timedelta(days=29)
    with Session(database_engine()) as db, db.begin():
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        service = Service(
            code=sku,
            name_vi="Kiểm tra xe",
            name_en="Bike check",
            minutes=30,
            price_vnd=0,
            assessment=True,
        )
        db.add(service)
        db.flush()

        def visit(
            booked: datetime,
            state: str,
            started: datetime | None = None,
            finished: datetime | None = None,
            *,
            shop: int = store,
            reason: str | None = None,
        ) -> Booking:
            key = (shop, booked.date())
            if db.get(WorkshopDay, key) is None:
                db.add(WorkshopDay(store_id=shop, day=key[1], intervals=[]))
                db.flush()
            row = Booking(
                id=uuid4(),
                service_code=sku,
                service_revision=1,
                name="Bike check",
                store_id=shop,
                day=key[1],
                starts_at=booked,
                ends_at=booked + timedelta(minutes=30),
                state=state,
                checked_in_at=started,
                completed_at=finished,
                reason=reason,
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
                policy={},
            )
            db.add(row)
            db.flush()
            return row

        fitted = visit(first, "completed", first, first + timedelta(hours=2))
        order, units = Till(db, variant, [store, other]).sell(
            first, [(store, 100), (store, 100)]
        )
        fitted.order_id = order.id
        db.add_all(
            BookingUnit(booking_id=fitted.id, unit_id=unit.id, fitted=index == 0)
            for index, unit in enumerate(units)
        )
        visit(
            first - timedelta(days=1),
            "completed",
            first - timedelta(hours=1),
            first + timedelta(hours=2),
        )
        visit(now, "checked_in", now)
        visit(now - timedelta(days=1), "no_show")
        visit(now - timedelta(days=1), "corrected")
        visit(now, "completed", now, now, shop=other)
        visit(first - timedelta(days=2), "no_show")

        dropped = now - timedelta(hours=5)
        assessment = visit(dropped, "completed", dropped, dropped + timedelta(hours=1))
        paused = visit(
            dropped + timedelta(hours=2),
            "completed",
            finished=dropped + timedelta(hours=3),
            reason="paused",
        )
        ready = visit(
            dropped + timedelta(hours=4), "completed", finished=now, reason="finished"
        )
        db.add(
            Assessment(
                booking_id=assessment.id,
                principal=actor,
                request_key=sku,
                request_data={},
                response_data={},
            )
        )
        db.flush()
        for version, work in enumerate((paused, ready), 1):
            db.add(
                RepairQuote(
                    assessment_id=assessment.id,
                    version=version,
                    author_id=actor,
                    issued_at=dropped,
                    reason="Test repair",
                    decision="accepted",
                    work_booking_id=work.id,
                )
            )
        db.flush()
        for version, operation, delta, held in (
            (1, "release", -2, -2),
            (2, "reserve", 0, 4),
            (2, "release", -3, -4),
        ):
            db.add(
                RepairStockMovement(
                    assessment_id=assessment.id,
                    version=version,
                    operation=operation,
                    store_id=store,
                    variant_id=variant.id,
                    lot=unverified_lot,
                    physical_delta=delta,
                    held_delta=held,
                    actor_id=actor,
                    recorded_at=now,
                )
            )

    result = admin.get(path, params={"store_id": store})
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    report = result.json()
    assert (
        report["started"],
        report["finished"],
        report["no_shows"],
        report["average_ready_minutes"],
    ) == (3, 3, 1, 200)
    assert report["services"] == [
        {"name_en": "Bike check", "name_vi": "Kiểm tra xe", "quantity": 3}
    ]
    assert report["parts"] == [{"sku": sku, "quantity": 6}]
    assert len(report["points"]) == 30
    assert report["points"][0] == {
        "first_day": first.date().isoformat(),
        "last_day": first.date().isoformat(),
        "started": 1,
        "finished": 2,
        "no_shows": 0,
    }
    assert report["points"][-2]["no_shows"] == 1
    assert report["points"][-1]["finished"] == 1
    assert report["points"][-1]["started"] == 2

    weekly = admin.get(path, params={"store_id": other, "period": "12w"}).json()
    assert (weekly["started"], weekly["finished"], weekly["no_shows"]) == (1, 1, 0)
    assert weekly["average_ready_minutes"] == 0
    assert len(weekly["points"]) == 12
    assert weekly["parts"] == []
    assert admin.get(path, params={"store_id": 0}).status_code == 422
    assert admin.get(path, params={"period": "1y"}).status_code == 422


def test_workshop_report_refuses_staff_and_guests(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    guest, _, (store, _) = checkout_data
    assert guest.get(path).status_code == 403
    login = guest.post("/api/auth/login", headers=headers, json=member_login())
    assert login.status_code == 200, login.text
    assert guest.get(path).status_code == 403
    with TestClient(app, base_url=origin) as staff:
        staff_login(staff, store)
        assert staff.get(path, params={"store_id": store}).status_code == 403
