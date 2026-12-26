"""A finished repair is paid once, in cash, at the store that did it."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
import test_repair_guards
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session
from test_counter import close_all, close_till, code, open_till, other
from test_repair_guards import Bench, fitted, labour

from tori.db import database_engine
from tori.models import (
    Assessment,
    Booking,
    Order,
    RepairPayment,
    RepairStockMovement,
    StockMovement,
    Store,
)

pytestmark = [
    test_checkout.pytestmark,
    pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True),
]
checkout_data = test_checkout.checkout_data
bench = test_repair_guards.bench
headers = test_checkout.headers
staff_login = test_checkout.staff_login
total = 200_000


@pytest.fixture
def done(bench: Bench) -> Iterator[Bench]:
    """Finished work: labour for 150,000 and a part for 50,000."""
    close_all()
    assert bench.accept(labour(60), fitted(bench.part, bench.pin)) == (200, "")
    bench.began(timedelta(hours=2))
    assert bench.report(60, used_parts=[bench.part], finished=True) == (200, "")
    yield bench
    close_all()


def pay(bench: Bench, key: str | None = None, client: Any = None, **change: Any) -> Any:
    return (client or bench.staff).post(
        f"/api/admin/bookings/{bench.booking}/payment",
        headers={**headers, "Idempotency-Key": key or uuid4().hex},
        json={"received_minor": 500_000, **change},
    )


def quote(bench: Bench, client: Any = None, admin: str = "admin/") -> dict[str, Any]:
    found = (client or bench.staff).get(f"/api/{admin}bookings/{bench.booking}/quote")
    assert found.status_code == 200, found.text
    return dict(found.json())


def store_part(bench: Bench) -> dict[str, int]:
    with other("money") as admin:
        staff_login(admin, None)
        report = admin.get("/api/admin/revenue/report").json()
    for row in report["currencies"]:
        if row["currency"] == "VND":
            shop = [p for p in row["stores"] if p["store_id"] == bench.store]
            kind = [p for p in row["kinds"] if p["kind"] == "service"]
            return {
                name: sum(part[f"{field}_minor"] for part in parts)
                for name, parts, field in (
                    ("store", shop, "captured_sales"),
                    ("service", kind, "captured_sales"),
                    ("returned", kind, "settled_sale_refunds"),
                )
            }
    return {"store": 0, "service": 0, "returned": 0}


def moves(bench: Bench) -> tuple[int, int, tuple[int, int]]:
    with Session(database_engine()) as db:
        return (
            db.scalar(select(func.count()).select_from(StockMovement)) or 0,
            db.scalar(select(func.count()).select_from(RepairStockMovement)) or 0,
            bench.stock(),
        )


def test_the_payment_is_counted_once_and_moves_no_stock(done: Bench) -> None:
    shift = open_till(done.staff, done.store)
    before, stock = store_part(done), moves(done)
    assert quote(done)["payment"] == "due"
    # A total sent by the page is ignored.
    paid = pay(done, "one", total_minor=1, amount_minor=1)
    assert paid.status_code == 201, paid.text
    sale = paid.json()
    assert (sale["total_minor"], sale["change_minor"]) == (total, 300_000)
    assert pay(done, "one", total_minor=1, amount_minor=1).json() == sale
    assert code(pay(done, "two")) == "repair_paid"
    assert moves(done) == stock
    after = store_part(done)
    assert after["store"] - before["store"] == total
    assert after["service"] - before["service"] == total

    slip = done.staff.get(f"/api/admin/orders/{sale['order_id']}/receipt").json()
    assert [(row["name"], row["unit_minor"]) for row in slip["lines"]] == [
        ("Replace cable", 150_000),
        ("New bar", 50_000),
    ]
    assert slip["total_minor"] == total
    # The guest sees it where the visit is shown.
    seen = quote(done, done.guest, "")
    assert (seen["payment"], seen["order_id"]) == ("paid", sale["order_id"])
    rows = done.staff.get("/api/admin/workshop/assessments?view=completed").json()
    assert {r["id"]: r["payment"] for r in rows}[done.booking] == "paid"
    counted = close_till(done.staff, done.store, shift, 500_000 + total)
    assert counted["difference_vnd"] == 0


def test_two_payments_at_the_same_moment_make_one(done: Bench) -> None:
    open_till(done.staff, done.store)
    with other("second") as second:
        staff_login(second, done.store)
        with ThreadPoolExecutor(2) as pool:
            sent = [
                pool.submit(pay, done, None, client) for client in (done.staff, second)
            ]
            answers = sorted(row.result().status_code for row in sent)
    assert answers == [201, 409]
    with Session(database_engine()) as db:
        paid = db.get_one(RepairPayment, UUID(done.booking))
        principal = db.get_one(Assessment, UUID(done.booking)).principal
        orders = db.scalars(select(Order.id).where(Order.principal == principal)).all()
        assert orders == [paid.order_id]


def test_only_a_finished_repair_is_paid_by_its_own_store(bench: Bench) -> None:
    close_all()
    assert code(pay(bench)) == "repair_not_approved"
    bench.quote(labour(60))
    assert code(pay(bench)) == "repair_not_approved"
    assert bench.accept(labour(60)) == (200, "")
    assert code(pay(bench)) == "repair_not_finished"
    bench.began(timedelta(hours=2))
    assert bench.report(30) == (200, "")  # paused
    assert code(pay(bench)) == "repair_not_finished"
    assert quote(bench)["payment"] == "none"
    assert bench.accept(labour(60)) == (200, "")
    bench.began(timedelta(hours=1))
    assert bench.report(30, finished=True) == (200, "")
    assert code(pay(bench)) == "till_closed"
    assert code(pay(bench, received_minor=149_999)) == "cash_short"
    with other("far") as far:
        with Session(database_engine()) as db:
            elsewhere = db.scalar(select(Store.id).where(Store.id != bench.store))
        staff_login(far, elsewhere)
        assert pay(bench, client=far).status_code in (403, 404)
    assert pay(bench, client=bench.guest).status_code in (401, 403)
    with Session(database_engine()) as db:
        assert db.get(RepairPayment, UUID(bench.booking)) is None


def test_a_wrong_payment_goes_back_through_the_refund(done: Bench) -> None:
    shift = open_till(done.staff, done.store)
    before, stock = store_part(done), moves(done)
    order = pay(done).json()["order_id"]
    view = quote(done)
    correct = f"/api/admin/bookings/{view['work_booking_id']}/correct"
    data = {"revision": view["work_revision"], "reason": "Not paid after all"}
    assert done.staff.post(correct, headers=headers, json=data).status_code == 403
    with other("admin") as admin:
        staff_login(admin, None)
        undone = admin.post(correct, headers=headers, json=data)
        assert undone.status_code == 200, undone.text
        assert undone.json()["refund_minor"] == total
        assert quote(done)["payment"] == "refund_due"
        again = {**data, "revision": undone.json()["revision"]}
        twice = admin.post(correct, headers=headers, json=again)
        assert code(twice) == "booking_correction_unavailable"
        (refund,) = admin.get(f"/api/admin/orders/{order}").json()["cash_refunds"]
        back = admin.post(
            f"/api/admin/orders/{order}/cash/refunds/{refund['id']}/pay",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"amount_minor": total},
        )
        assert back.status_code == 200, back.text
    view = quote(done)
    # The work stays finished, its parts stay used and the visit is not paid again.
    assert (view["payment"], view["work_state"]) == ("refunded", "finished")
    assert moves(done) == stock
    assert code(pay(done)) == "repair_paid"
    assert store_part(done)["returned"] - before["returned"] == total
    assert close_till(done.staff, done.store, shift, 500_000)["difference_vnd"] == 0


def test_downgrade_keeps_the_orders(done: Bench) -> None:
    open_till(done.staff, done.store)
    order = UUID(pay(done).json()["order_id"])
    config = Config("alembic.ini")
    command.downgrade(config, "f_bank_transfer")
    try:
        assert not inspect(database_engine()).has_table("repair_payments")
        with Session(database_engine()) as db:
            assert db.scalar(select(Booking.net_minor).where(Booking.order_id == order))
    finally:
        command.upgrade(config, "head")
    # The link is back, so the visit is still paid only once.
    assert code(pay(done)) == "repair_paid"
