from datetime import datetime, timedelta
from uuid import UUID

import demo_helpers
import pytest
from demo_helpers import activity_counts, run
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.demo_activity import (
    Activity,
    backdated,
    reached,
    seed_activity,
)
from tori.demo_history import Plan, plan_history, planned
from tori.hardware_fit import fit_pairs
from tori.main import expire_cash_orders
from tori.models import (
    Booking,
    BookingUnit,
    HardwareFitEvidence,
    Order,
    OrderAction,
    Payment,
    Refund,
    RepairQuote,
    ReturnClaim,
    SupportThread,
    TradeIn,
    WarrantyRequest,
    WorkshopDay,
)
from tori.rates import database_time, local_time

# A module name, so pytest finds the fixture.
empty_database = demo_helpers.empty_database


def test_demo_activity_rerun_finishes_an_order_a_crash_left_half_done(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    post = Activity.post

    def crash(
        self: Activity, client: TestClient, path: str, key: str, body: object
    ) -> object:
        done = post(self, client, path, key, body)
        if key.endswith("-approve"):
            raise RuntimeError("stopped after the first refund approval")
        return done

    engine = database_engine()
    monkeypatch.setattr(Activity, "post", crash)
    with pytest.raises(RuntimeError):
        seed_activity(engine, orders=60)
    monkeypatch.setattr(Activity, "post", post)

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    assert "Finished 1 half-done orders." in output
    plans = plan_history(engine, datetime.now(local_time).date(), orders=60).orders
    with Session(engine) as db:
        assert list(db.scalars(select(Refund.status))) == ["succeeded"] * 2
        assert set(db.scalars(select(ReturnClaim.status))) == {"completed"}
        for plan in plans:
            order_id = db.scalar(select(Order.id).where(Order.request_key == plan.key))
            assert order_id is not None, plan.key
            assert reached(db, order_id) == planned[plan.outcome], plan.key
            marker = db.get(OrderAction, (order_id, backdated))
            assert marker is not None, plan.key

    # Something to pick on the staff desk of a local demo, once and only when asked.
    status, output = run("tori.demo", "--desk-samples")
    assert status == 2, output
    with Session(engine) as db:
        assert db.scalar(select(HardwareFitEvidence.id)) is None
    for _ in range(2):
        status, output = run("tori.demo", "--desk-samples", "--local-only")
        assert status == 0, output
        with Session(engine) as db:
            waiting = select(ReturnClaim.unit_id).where(
                ReturnClaim.status != "completed"
            )
            units = set(db.scalars(waiting))
            assert len(units) == 3
            assert set(db.scalars(select(BookingUnit.unit_id))) == units
            pins = {str(pin) for pin in db.scalars(select(HardwareFitEvidence.id))}
            assert len(pins) == 3
            assert fit_pairs(db, pins).keys() == pins


def test_demo_activity_rerun_counts_a_voided_waiting_pickup_as_done(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    engine = database_engine()
    # The server voids open pickups once their deadline passes.
    pickups = select(Payment.order_id).where(
        Payment.method == "cash_pickup", Payment.state == "cash_due"
    )
    with Session(engine) as db, db.begin():
        waiting = list(db.scalars(pickups))
        assert len(waiting) == 2
        db.execute(
            update(Order)
            .where(Order.id.in_(waiting))
            .values(deadline=database_time(db) - timedelta(minutes=1))
        )
    expire_cash_orders(engine)
    with Session(engine) as db:
        assert {reached(db, order_id) for order_id in waiting} == {"void"}
    before = activity_counts()

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    assert "did not reach their planned state" not in output
    assert "Finished" not in output
    assert activity_counts() == before


def test_demo_activity_rerun_leaves_half_done_orders_the_server_voided(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    plans = plan_history(engine, datetime.now(local_time).date(), orders=60).orders
    # A finished plan, one that would stay open, and a pickup.
    keys = {
        next(plan.key for plan in plans if plan.outcome == outcome)
        for outcome in ("cancel", "shipped", "collect")
    }
    act, backdate = Activity.act, Activity.backdate

    def crash_act(
        self: Activity, plan: Plan, buyer: TestClient, order_id: UUID, amount: int
    ) -> None:
        # As if the run stopped right after placing these orders.
        if plan.key not in keys:
            act(self, plan, buyer, order_id, amount)

    def crash_backdate(self: Activity, order_id: UUID, plan: Plan) -> bool:
        return plan.key in keys or backdate(self, order_id, plan)

    monkeypatch.setattr(Activity, "act", crash_act)
    monkeypatch.setattr(Activity, "backdate", crash_backdate)
    seed_activity(engine, orders=60)
    monkeypatch.setattr(Activity, "act", act)
    monkeypatch.setattr(Activity, "backdate", backdate)
    # Their deadlines pass before the rerun, so the server voids them.
    with Session(engine) as db, db.begin():
        half_done = db.scalars(
            update(Order)
            .where(Order.request_key.in_(keys))
            .values(deadline=database_time(db) - timedelta(minutes=1))
            .returning(Order.id)
        ).all()
        assert len(half_done) == 3
    expire_cash_orders(engine)

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    assert "did not reach their planned state" not in output
    assert "Finished" not in output
    assert "The server voided 3 half-done orders" in output
    with Session(engine) as db:
        for order_id in half_done:
            assert db.get_one(Payment, order_id).state == "void"
            assert db.get(OrderAction, (order_id, backdated)) is not None
    before = activity_counts()

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    assert "voided" not in output
    assert activity_counts() == before


def test_demo_activity_rerun_takes_a_half_done_repair_and_warranty_on(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    post = Activity.post
    engine = database_engine()
    # Each run stops one step further on, right after the shop took that step.
    for last in ("-quote", "-work", "warranty-01"):

        def crash(
            self: Activity,
            client: TestClient,
            path: str,
            key: str,
            body: object,
            last: str = last,
        ) -> object:
            done = post(self, client, path, key, body)
            if key.endswith(last):
                raise RuntimeError(f"stopped after {last}")
            return done

        monkeypatch.setattr(Activity, "post", crash)
        with pytest.raises(RuntimeError):
            seed_activity(engine, orders=60)
    monkeypatch.setattr(Activity, "post", post)

    _, stuck, taken, _ = seed_activity(engine, orders=60)
    assert stuck == [] and taken == []
    with Session(engine) as db:
        for column in (
            Booking.completed_at,
            WarrantyRequest.updated_at,
            SupportThread.created_at,
            TradeIn.requested_at,
        ):
            times = [at for at in db.scalars(select(column)) if at is not None]
            # Trade-ins need ImageMagick for their photo.
            assert times or column is TradeIn.requested_at
            assert all(at.microsecond == 0 for at in times)
        assert set(db.scalars(select(RepairQuote.version))) == {1}
    # A rerun with nothing left to do needs no free workshop day.
    with Session(engine) as db, db.begin():
        db.execute(
            update(WorkshopDay)
            .where(WorkshopDay.day > database_time(db).date())
            .values(intervals=[])
        )
    added, stuck, _, _ = seed_activity(engine, orders=60)
    assert stuck == [] and not any(added.values())
