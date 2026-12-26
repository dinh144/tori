from datetime import datetime, timedelta
from uuid import UUID, uuid4

import demo_helpers
import pytest
from demo_helpers import activity_counts, customer_rows, run
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from tori.account_mail import is_demo_activity
from tori.db import database_engine
from tori.demo_activity import (
    Activity,
    backdated,
    reached,
    seed_activity,
)
from tori.demo_history import Plan, open_outcomes, plan_history
from tori.main import app
from tori.models import (
    DeskStockMovement,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderAction,
    RepairPayment,
    User,
    Variant,
)
from tori.rates import database_time, local_time

# A module name, so pytest finds the fixture.
empty_database = demo_helpers.empty_database


def test_demo_activity_leaves_a_real_order_under_a_demo_key_alone(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    history = plan_history(engine, datetime.now(local_time).date(), orders=60)
    activity = Activity(engine, app, history)
    plans = history.orders
    index, plan = 36, plans[36]
    assert plan.key == "demo-activity-order-037"
    assert plan.outcome not in open_outcomes
    # A real customer happens to send the same key from their own account.
    real = "real-customer@example.test"
    with monkeypatch.context() as patch:
        patch.setattr("tori.demo_activity.customer_email", lambda number: real)
        _, real_id, _ = activity.place(plan, index)
    with Session(engine) as db:
        before = db.get_one(Order, real_id)
        snapshot, deadline = before.snapshot, before.deadline

    status, output = run("tori.demo", "--activity", "--allow-orders", "--orders", "60")
    assert status == 1, output
    assert "so they were skipped: demo-activity-order-037" in output
    with Session(engine) as db:
        order = db.get_one(Order, real_id)
        assert order.snapshot == snapshot
        assert order.deadline == deadline
        assert db.get(OrderAction, (real_id, backdated)) is None
        assert reached(db, real_id) == "cash_due"
        keyed = select(Order.id).where(Order.request_key == plan.key)
        assert list(db.scalars(keyed)) == [real_id]
        demo = select(Order.snapshot["contact"]["email"].astext)
        emails = list(db.scalars(demo.where(Order.id != real_id)))
        # Each paid demo repair has an order of its own beside the planned ones.
        repairs = db.scalar(select(func.count()).select_from(RepairPayment))
        assert len(emails) == len(plans) - 1 + (repairs or 0)
        assert all(is_demo_activity(email) for email in emails)


def test_demo_activity_rerun_moves_a_receipt_a_crash_left_at_seed_time(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    add_receipt = Activity.add_receipt

    def crash(self: Activity, store: str, sku: str, units: int, reason: str) -> None:
        add_receipt(self, store, sku, units, reason)
        raise RuntimeError("stopped before the receipt was moved back")

    engine = database_engine()
    monkeypatch.setattr(Activity, "add_receipt", crash)
    with pytest.raises(RuntimeError):
        seed_activity(engine, orders=60)
    monkeypatch.setattr(Activity, "add_receipt", add_receipt)

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    with Session(engine) as db:
        now = database_time(db)
        received = list(db.scalars(select(DeskStockMovement.recorded_at)))
        assert len(received) == len(
            plan_history(engine, datetime.now(local_time).date(), orders=60).receipts
        )
        assert all(at < now - timedelta(days=90) for at in received)


def test_demo_activity_refuses_a_rerun_with_another_plan(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    plans = plan_history(engine, datetime.now(local_time).date(), orders=20).orders
    place = Activity.place

    def crash(self: Activity, plan: Plan, index: int) -> tuple[TestClient, UUID, int]:
        if index == 5:
            raise RuntimeError("stopped before the sixth order")
        return place(self, plan, index)

    monkeypatch.setattr(Activity, "place", crash)
    with pytest.raises(RuntimeError):
        seed_activity(engine, orders=20)
    monkeypatch.setattr(Activity, "place", place)

    def archive(archived: bool) -> None:
        with Session(engine) as db, db.begin():
            db.execute(
                update(Variant)
                .where(Variant.sku == next(iter(plans[0].basket)))
                .values(archived=archived)
            )

    def refuses_other_plans() -> None:
        before = activity_counts()
        refused = "does not match.*nothing was changed"
        with pytest.raises(SystemExit, match=refused):
            seed_activity(engine, orders=100)
        with pytest.raises(SystemExit, match=refused):
            seed_activity(engine, seed=7, orders=20)
        archive(True)
        with pytest.raises(SystemExit, match=refused):
            seed_activity(engine, orders=20)
        archive(False)
        assert activity_counts() == before

    refuses_other_plans()
    # The same arguments and catalogue finish the interrupted run.
    added, stuck, taken, _ = seed_activity(engine, orders=20)
    assert added["orders"] == len(plans) - 5
    assert added["stock_moves"] == 0 and stuck == [] and taken == []
    refuses_other_plans()
    added, _, _, _ = seed_activity(engine, orders=20)
    assert not any(added.values())


def test_desk_samples_go_only_into_a_local_demo_without_real_customers(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()

    def refused(expected: int, reason: str, *flags: str) -> None:
        status, output = run("tori.demo", "--desk-samples", *flags)
        assert status == expected, output
        assert reason in output
        with Session(engine) as db:
            assert db.scalar(select(HardwareFitEvidence.id)) is None
            assert (
                db.scalar(select(Inventory.lot).where(Inventory.lot == "DEMO")) is None
            )

    # A public demo shop has no real customers either: only a person can tell.
    refused(2, "--desk-samples needs --local-only")
    visitor = uuid4()
    with Session(engine) as db, db.begin():
        db.add(User(id=visitor, email="visitor@example.test", password_hash="none"))
    with Session(engine, expire_on_commit=False) as db:
        for rows, name in customer_rows(db, visitor):
            for row in rows:
                db.add(row)
                db.flush()
            db.commit()
            refused(1, f"{name} of real customers", "--local-only")
            for row in reversed(rows):
                db.delete(row)
                db.flush()
            db.commit()
    history = plan_history(engine, datetime.now(local_time).date(), orders=20)
    with monkeypatch.context() as patch:
        patch.setattr(
            "tori.demo_activity.customer_email", lambda number: "real@example.test"
        )
        Activity(engine, app, history).place(history.orders[0], 0)
    refused(1, "orders of real customers", "--local-only")
