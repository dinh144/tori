"""A finished repair is paid in cash, one payment at a time, at the store that did it."""

import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_cash
import test_checkout
import test_repair_guards
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_counter import close_all, close_till, code, open_till, other
from test_repair_guards import Bench, fitted, labour

from tori.db import database_engine
from tori.models import (
    AccountDeletion,
    Assessment,
    Booking,
    Inventory,
    Order,
    OrderHistory,
    RepairPayment,
    RepairStockMovement,
    StockMovement,
    Store,
    User,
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


@pytest.mark.parametrize(("amount", "unit"), [(50_000, 25_000), (50_001, None)])
def test_the_receipt_counts_the_parts(
    bench: Bench, amount: int, unit: int | None
) -> None:
    close_all()
    open_till(bench.staff, bench.store)
    part = {**bench.part, "quantity": 2}
    with Session(database_engine()) as db, db.begin():
        key = (bench.store, part["variant_id"], part["lot"])
        db.get_one(Inventory, key).on_hand = 2
    line = {**fitted(part, bench.pin), "amount_vnd": amount}
    assert bench.accept(labour(60), line) == (200, "")
    bench.began(timedelta(hours=2))
    assert bench.report(60, used_parts=[part], finished=True) == (200, "")
    order = pay(bench).json()["order_id"]
    slip = bench.staff.get(f"/api/admin/orders/{order}/receipt").json()
    assert [
        (row["quantity"], row["unit_minor"], row["total_minor"])
        for row in slip["lines"]
    ] == [(1, 150_000, 150_000), (2, unit, amount)]
    shown = bench.staff.get(f"/api/admin/orders/{order}").json()
    assert [row["quantity"] for row in shown["repair"]["lines"]] == [1, 2]
    close_all()


def pay_twice(done: Bench) -> str:
    """Two staff press at the same moment: one order, the other is told so."""
    with other("second") as second:
        staff_login(second, done.store)
        with ThreadPoolExecutor(2) as pool:
            sent = [
                pool.submit(pay, done, None, client) for client in (done.staff, second)
            ]
            answers = [row.result() for row in sent]
    (paid,) = [row.json()["order_id"] for row in answers if row.status_code == 201]
    (told,) = [row.json()["detail"] for row in answers if row.status_code == 409]
    assert told == {"code": "repair_paid", "order_id": paid}
    return str(paid)


def links(bench: Bench) -> dict[str, bool]:
    with Session(database_engine()) as db:
        principal = db.get_one(Assessment, UUID(bench.booking)).principal
        rows = db.scalars(
            select(RepairPayment).where(
                RepairPayment.assessment_id == UUID(bench.booking)
            )
        ).all()
        orders = db.scalars(select(Order.id).where(Order.principal == principal)).all()
        assert {row.order_id for row in rows} == set(orders)
        return {str(row.order_id): row.replaced for row in rows}


def refund(bench: Bench, give: bool = True) -> None:
    """What the administrator does about a wrong entry: correct it, then hand back."""
    view = quote(bench)
    with other("admin") as admin:
        staff_login(admin, None)
        undone = admin.post(
            f"/api/admin/bookings/{view['work_booking_id']}/correct",
            headers=headers,
            json={"revision": view["work_revision"], "reason": "Not paid after all"},
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["refund_minor"] == total
        if give:
            hand_back(admin, view["order_id"])


def hand_back(admin: Any, order: str) -> None:
    (due,) = admin.get(f"/api/admin/orders/{order}").json()["cash_refunds"]
    back = admin.post(
        f"/api/admin/orders/{order}/cash/refunds/{due['id']}/pay",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"amount_minor": total},
    )
    assert back.status_code == 200, back.text


def test_two_payments_at_the_same_moment_make_one(done: Bench) -> None:
    open_till(done.staff, done.store)
    paid = pay_twice(done)
    assert links(done) == {paid: False}


def test_a_fully_refunded_visit_is_paid_again(done: Bench) -> None:
    shift = open_till(done.staff, done.store)
    before, stock = store_part(done), moves(done)
    first = pay(done, "first").json()
    work = quote(done)["work_booking_id"]
    refund(done, give=False)
    # The money is still with the shop: no second payment yet.
    assert quote(done)["payment"] == "refund_due"
    assert code(pay(done)) == "repair_paid"
    with other("admin") as admin:
        staff_login(admin, None)
        hand_back(admin, first["order_id"])
    # The old request, sent again, is still the old sale and makes nothing new.
    assert pay(done, "first").json() == first
    assert links(done) == {first["order_id"]: False}

    second = pay_twice(done)
    assert links(done) == {first["order_id"]: True, second: False}
    view = quote(done)
    assert (view["payment"], view["order_id"], view["work_state"]) == (
        "paid",
        second,
        "finished",
    )
    assert moves(done) == stock
    after = store_part(done)
    assert after["store"] - before["store"] == 2 * total
    assert after["service"] - before["service"] == 2 * total
    assert after["returned"] - before["returned"] == total
    with Session(database_engine()) as db:
        # The bench was busy once; the first order keeps its price.
        old, new = (
            db.get_one(Booking, UUID(key)) for key in (work, view["work_booking_id"])
        )
        assert (old.state, old.net_minor, str(old.order_id)) == (
            "released",
            total,
            first["order_id"],
        )
        assert (new.state, new.net_minor) == ("completed", total)
        assert (new.starts_at, new.ends_at) == (old.starts_at, old.ends_at)
    for order in (first["order_id"], second):
        slip = done.staff.get(f"/api/admin/orders/{order}/receipt").json()
        assert len(slip["lines"]) == 2
    # The second entry can be wrong too.
    refund(done)
    third = pay(done)
    assert third.status_code == 201, third.text
    assert sorted(links(done).values()) == [False, True, True]
    counted = close_till(done.staff, done.store, shift, 500_000 + total)
    assert counted["difference_vnd"] == 0


def test_a_key_of_an_older_payment_is_refused(done: Bench) -> None:
    open_till(done.staff, done.store)
    pay(done, "first")
    refund(done)
    assert code(pay(done, "first", received_minor=300_000)) == "idempotency_conflict"
    assert pay(done, "second").status_code == 201
    refund(done)
    assert code(pay(done, "first")) == "idempotency_conflict"
    assert len(links(done)) == 2


def test_the_database_allows_one_payment_in_force(done: Bench) -> None:
    open_till(done.staff, done.store)
    assert pay(done).status_code == 201
    with Session(database_engine()) as db:
        db.add(RepairPayment(assessment_id=UUID(done.booking), order_id=uuid4()))
        with pytest.raises(IntegrityError, match="uq_repair_payments_current"):
            db.flush()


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
            elsewhere = db.scalars(
                select(Store.id).where(Store.id != bench.store)
            ).first()
            assert elsewhere
        staff_login(far, elsewhere)
        open_till(far, elsewhere)
        assert pay(bench, client=far).status_code in (403, 404)
    open_till(bench.staff, bench.store)
    with other("customer") as buyer, other("nobody") as nobody:
        test_cash.sign_in(buyer, email=f"{uuid4().hex}@example.test")
        # The guest whose visit it is, a customer, and somebody without a session.
        for client in (bench.guest, buyer, nobody):
            assert pay(bench, client=client).status_code == 403
    with Session(database_engine()) as db:
        assert not db.scalar(
            select(RepairPayment.order_id).where(
                RepairPayment.assessment_id == UUID(bench.booking)
            )
        )
    close_all()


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
        logged = admin.get("/api/admin/audit").json()["entries"]
        (entry,) = [
            row
            for row in logged
            if (row["action"], row["subject_id"])
            == ("booking.action", view["work_booking_id"])
        ]
        assert entry["reason"] == "Not paid after all"
        hand_back(admin, order)
    view = quote(done)
    # The work stays finished, its parts stay used.
    assert (view["payment"], view["work_state"]) == ("refunded", "finished")
    assert moves(done) == stock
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


def release_again() -> None:
    """What the release with repair payments does to the shop as it is now."""
    config = Config("alembic.ini")
    command.downgrade(config, "f_bank_transfer")
    command.upgrade(config, "head")


def test_a_repair_from_before_the_release_is_not_tracked(done: Bench) -> None:
    email = f"{uuid4().hex}@example.test"
    with other("customer") as buyer, other("admin") as admin:
        test_cash.sign_in(buyer, email=email)
        staff_login(admin, None)
        user_id = give_visit(done, email)
        release_again()

        open_till(done.staff, done.store)
        seen = quote(done)
        assert (seen["work_state"], seen["payment"]) == ("finished", "none")
        assert (seen["payment_untracked"], seen["total_vnd"]) == (True, total)
        listed = "/api/admin/workshop/assessments?view=completed&visit="
        (row,) = done.staff.get(listed + done.booking).json()
        assert row["payment"] == "none"
        refused = pay(done)
        assert (refused.status_code, code(refused)) == (409, "repair_payment_untracked")
        with Session(database_engine()) as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(RepairPayment)
                    .where(RepairPayment.assessment_id == UUID(done.booking))
                )
                == 0
            )
        # The customer reads neither a debt nor that it was paid.
        told = quote(done, buyer, "")
        assert (told["payment"], told["order_id"]) == ("none", None)
        assert "payment_untracked" not in told

        assert buyer.post("/api/me/deletion", headers=headers, json={}).is_success
        with Session(database_engine()) as db:
            deletion = db.scalar(
                select(AccountDeletion.id).where(AccountDeletion.user_id == user_id)
            )
        gone = admin.post(
            f"/api/admin/account-deletions/{deletion}/confirm", headers=headers
        )
        assert gone.status_code == 204, gone.text


def test_work_in_progress_during_the_release_is_tracked(bench: Bench) -> None:
    close_all()
    assert bench.accept(labour(60)) == (200, "")
    release_again()
    bench.began(timedelta(hours=2))
    assert bench.report(60, finished=True) == (200, "")
    seen = quote(bench)
    assert (seen["payment"], seen["payment_untracked"]) == ("due", False)
    open_till(bench.staff, bench.store)
    assert pay(bench).status_code == 201
    close_all()


def give_visit(bench: Bench, email: str, owner: str = "account") -> UUID:
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
        visit = db.get_one(Assessment, UUID(bench.booking))
        if owner == "account":
            visit.principal = user_id
        visit.request_data = {**visit.request_data, "contact": email}
        return user_id


def in_turn(visit: UUID, *steps: Callable[[], Any]) -> list[int]:
    """Each step starts while the visit is held and the steps before it wait."""
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    with ThreadPoolExecutor(2) as threads, Session(database_engine()) as db:
        db.get_one(Booking, visit, with_for_update=True)
        running = []
        for count, step in enumerate(steps, 1):
            running.append(threads.submit(step))
            for _ in range(200):
                # Each look needs a transaction of its own.
                with database_engine().connect() as watcher:
                    blocked = watcher.scalar(waiting)
                if blocked == count:
                    break
                time.sleep(0.05)
            assert blocked == count
        db.rollback()
        return [step.result().status_code for step in running]


@pytest.mark.parametrize("first", ["payment", "guest"])
def test_a_guest_reads_the_quote_while_the_repair_is_paid(
    done: Bench, first: str
) -> None:
    open_till(done.staff, done.store)
    steps = {
        "payment": lambda: pay(done),
        "guest": lambda: done.guest.get(f"/api/bookings/{done.booking}/quote"),
    }
    second = "guest" if first == "payment" else "payment"
    answers = in_turn(UUID(done.booking), steps[first], steps[second])
    assert dict(zip((first, second), answers, strict=True)) == {
        "payment": 201,
        "guest": 200,
    }
    assert quote(done, done.guest, "")["payment"] == "paid"


@pytest.mark.parametrize("owner", ["account", "guest"])
@pytest.mark.parametrize("first", ["payment", "deletion"])
def test_a_deletion_at_the_same_moment_leaves_no_trace(
    done: Bench, first: str, owner: str
) -> None:
    email = f"{uuid4().hex}@example.test"
    open_till(done.staff, done.store)
    with (
        other("customer") as buyer,
        other("admin") as admin,
        Session(database_engine()) as db,
    ):
        test_cash.sign_in(buyer, email=email)
        staff_login(admin, None)
        user_id = give_visit(done, email, owner)
        assert buyer.post("/api/me/deletion", headers=headers, json={}).is_success
        # The repair no longer holds the deletion.
        work = db.get_one(Booking, UUID(quote(done)["work_booking_id"]))
        assert work.completed_at
        work.completed_at -= timedelta(days=31)
        asked = select(AccountDeletion.id).where(AccountDeletion.user_id == user_id)
        confirm = f"/api/admin/account-deletions/{db.scalar(asked)}/confirm"
        db.commit()

        steps = {
            "payment": lambda: pay(done),
            "deletion": lambda: admin.post(confirm, headers=headers),
        }
        second = "deletion" if first == "payment" else "payment"
        answers = in_turn(UUID(done.booking), steps[first], steps[second])
        assert dict(zip((first, second), answers, strict=True)) == {
            "payment": 201,
            "deletion": 204,
        }
    with Session(database_engine()) as db:
        order = db.get_one(Order, UUID(quote(done)["order_id"]))
        assert email not in str(order.snapshot)
        assert order.total_minor == total
        visit = db.get_one(Assessment, UUID(done.booking))
        assert visit.request_data["contact"] is None


def test_the_visit_of_an_account_waits_for_its_payment(done: Bench) -> None:
    email = f"{uuid4().hex}@example.test"
    with other("customer") as buyer, other("admin") as admin:
        test_cash.sign_in(buyer, email=email)
        staff_login(admin, None)
        user_id = give_visit(done, email)
        assert quote(done, buyer, "")["payment"] == "due"

        asked = buyer.post("/api/me/deletion", headers=headers, json={})
        assert asked.status_code == 200, asked.text
        with Session(database_engine()) as db:
            deletion = db.scalar(
                select(AccountDeletion.id).where(AccountDeletion.user_id == user_id)
            )
        confirm = f"/api/admin/account-deletions/{deletion}/confirm"
        refused = admin.post(confirm, headers=headers)
        assert refused.json()["detail"] == {
            "code": "deletion_blocked",
            "reasons": ["unpaid_repair"],
        }
        with Session(database_engine()) as db:
            finished = db.scalars(
                select(Booking.completed_at).where(
                    Booking.id == UUID(quote(done)["work_booking_id"])
                )
            ).one()
        assert finished is not None
        rows = admin.get("/api/admin/account-deletions").json()
        (waits,) = [row for row in rows if row["email"] == email]
        until = datetime.fromisoformat(waits["unpaid_repair_until"])
        assert until == finished + timedelta(days=30)

        open_till(done.staff, done.store)
        order = pay(done).json()["order_id"]
        (row,) = buyer.get("/api/me/orders").json()
        assert (row["order_id"], row["total_minor"]) == (order, total)
        assert (row["payment_status"], row["name_vi"]) == ("paid", "Sửa xe")
        assert row["name_en"] == "Repair"
        shown = buyer.get(f"/api/orders/{order}")
        assert shown.status_code == 200, shown.text
        repair = shown.json()["repair"]
        assert repair["visit_id"] == done.booking
        assert [(row["kind"], row["amount_vnd"]) for row in repair["lines"]] == [
            ("labour", 150_000),
            ("part", 50_000),
        ]
        assert done.staff.get(f"/api/admin/orders/{order}").json()["repair"] == repair
        listed = "/api/admin/workshop/assessments?view=completed&visit="
        (found,) = done.staff.get(listed + done.booking).json()
        assert (found["id"], found["payment"]) == (done.booking, "paid")
        assert done.staff.get(listed + order).json() == []
        points = buyer.get("/api/me/rewards").json()
        assert (points["balance"], points["waiting"]) == (0, [])

        saved = buyer.post("/api/me/export", headers=headers).json()
        assert [row["id"] for row in saved["orders"]] == [order]
        quotes = [row["repair_quote"] for row in saved["bookings"]]
        (told,) = [row for row in quotes if row]
        assert (told["payment"], told["order_id"]) == ("paid", order)

        gone = admin.post(confirm, headers=headers)
        assert gone.status_code == 204, gone.text
    # The money stays in the books, without the person.
    with Session(database_engine()) as db:
        kept = db.get_one(Order, UUID(order))
        assert (kept.total_minor, "contact" in kept.snapshot) == (total, False)
        assert email not in str([kept.snapshot, kept.request_digest])
    assert code(pay(done)) == "repair_paid"
    # The desk still knows that it was paid, and can give the money back.
    seen = quote(done)
    assert (seen["work_state"], seen["payment"]) == ("finished", "paid")
    refund(done)
    assert quote(done)["payment"] == "refunded"
    with Session(database_engine()) as db:
        said = db.scalars(
            select(OrderHistory.details["reason"].astext).where(
                OrderHistory.order_id == UUID(order),
                OrderHistory.operation.startswith("cash:correct:"),
            )
        ).all()
        # Nothing would remove words written after the deletion.
        assert said == [""]
