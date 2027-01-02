import os
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import test_abuse_limits
import test_account_data
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_account_data import (
    Person,
    Shop,
    customer_life,
    signed_in_ago,
    visitor,
    warranty_life,
)
from test_account_security import FixedClock, mails
from test_cash import cash_headers, history, sign_in
from test_checkout import audit_mark, pay_request, pickup_slot
from test_social_signup import FakeProvider

from tori import account_deletion
from tori.account import Mailbox
from tori.account_deletion import (
    blockers,
    erase,
    lock_history,
    page_size,
    unpaid_repair_wait,
)
from tori.account_export import guest_visits, linked_orders
from tori.account_mail import queue_proof
from tori.assistant_ai import guest_owner
from tori.assistant_memory import Owner, remember
from tori.auth import login_provider, passwords
from tori.db import Base, database_engine
from tori.held_refunds import refund_provider
from tori.login_providers import VerifiedIdentity
from tori.main import app
from tori.models import (
    AccountDeletion,
    AdminAuditEvent,
    Assessment,
    AssistantExchange,
    AssistantPreference,
    Booking,
    CartLine,
    DeliveryTrip,
    DeskRoleChange,
    FitNotice,
    FrameSerial,
    GuestSession,
    HandoverEvent,
    HardwareFitEvidence,
    Identity,
    MailProof,
    Order,
    OrderClaim,
    OrderHistory,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    Quote,
    Refund,
    RepairLine,
    RepairQuote,
    ReturnClaim,
    ReturnPhoto,
    Review,
    ReviewChange,
    RewardAccount,
    RewardEntry,
    SupportMessage,
    SupportThread,
    User,
    Variant,
    WarrantyRequest,
)
from tori.models import Session as LoginSession
from tori.orders import close_without_capture, decide_capture
from tori.rates import database_time
from tori.refunds import ChargeSnapshot

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_account_data.shop
accessory = test_account_data.accessory
own_url = "/api/me/deletion"
desk_url = "/api/admin/account-deletions"


def requested(client: TestClient) -> None:
    response = client.post(own_url)
    assert response.status_code == 200, response.text
    assert response.json()["requested_at"] is not None


def desk_pages(admin: TestClient) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for offset in range(0, 10_000, page_size):
        listed = admin.get(desk_url, params={"offset": offset})
        assert listed.status_code == 200, listed.text
        assert listed.headers["Cache-Control"] == "no-store"
        page: list[dict[str, object]] = listed.json()
        rows += page
        if len(page) < page_size:
            return rows
    raise AssertionError("The desk never reached its last page")


def waiting(admin: TestClient, person: Person) -> dict[str, object] | None:
    # Other tests leave blocked requests open, so look through every page.
    return next(
        (row for row in desk_pages(admin) if row["email"] == person.email), None
    )


def confirm(admin: TestClient, person: Person) -> tuple[int, object]:
    row = waiting(admin, person)
    assert row is not None
    result = admin.post(f"{desk_url}/{row['id']}/confirm")
    return result.status_code, result.json()["detail"] if result.content else None


def wait_until_blocking(db: Session, waiting: int = 1) -> None:
    holder = db.scalar(select(func.pg_backend_pid()))
    blocked = text(
        "SELECT count(*) FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid))"
    )
    with database_engine().connect() as watcher:
        for _ in range(200):
            if watcher.scalars(blocked, {"pid": holder}).one() >= waiting:
                return
            watcher.rollback()
            time.sleep(0.05)
    pytest.fail("Nobody waited for this transaction")


def traces(mark: str) -> set[str]:
    """Every table that still holds the text anywhere, whatever the column."""
    with Session(database_engine()) as db:
        return {
            name
            for name in Base.metadata.tables
            if db.scalar(
                text(f'SELECT 1 FROM "{name}" t WHERE t::text LIKE :mark LIMIT 1'),
                {"mark": f"%{mark}%"},
            )
        }


def photos(person: Person) -> int | None:
    with Session(database_engine()) as db:
        return db.scalar(
            select(func.count()).where(ReturnPhoto.order_id == person.order)
        )


@accessory
def test_confirmed_deletion_removes_the_person_and_keeps_the_accounts(
    shop: Shop,
) -> None:
    other, person = customer_life(shop), customer_life(shop)
    before = traces(other.mark)
    assert traces(person.mark) == before
    assert photos(person) == photos(other) == 2
    assert {"users", "orders", "quotes", "outbox_jobs", "assessments"} <= before
    revenue = shop.admin.get("/api/admin/revenue").json()
    page = f"/api/admin/orders/{person.order}"
    order = shop.admin.get(page).json()

    with Session(database_engine()) as db, db.begin():
        db.get_one(User, person.id).personal_home = True
        db.get_one(RewardAccount, person.id).offers = True
        assert db.get(AssistantPreference, person.id) is not None
    requested(person.client)
    row = waiting(shop.admin, person)
    assert row is not None and row["blockers"] == []
    mark = audit_mark()
    assert confirm(shop.admin, person) == (204, None)

    assert traces(person.mark) == set()
    assert traces(other.mark) == before
    assert (photos(person), photos(other)) == (0, 2)
    # The books still add up, and the desk can still open the order.
    assert shop.admin.get("/api/admin/revenue").json() == revenue
    after = shop.admin.get(page)
    assert after.status_code == 200, after.text
    for name in ("state", "cash", "units"):
        assert after.json()[name] == order[name], name
    with Session(database_engine()) as db:
        payment = db.get(Payment, person.order)
        assert payment is not None and payment.state == "cash_received"
        user = db.get(User, person.id)
        assert user is not None and not user.active and user.password_hash is None
        assert user.email == f"deleted-{person.id}@deleted.invalid"
        # Nor the choices the person made for suggestions and point offers.
        assert user.personal_home is False
        assert db.get_one(RewardAccount, person.id).offers is False
        assert db.get(AssistantPreference, person.id) is None
        [event] = db.scalars(select(AdminAuditEvent).where(AdminAuditEvent.id > mark))
        assert (event.actor_id, event.action, event.subject_id, event.store_id) == (
            shop.admin_id,
            "account.delete",
            str(person.id),
            None,
        )
        # Points are part of the books: the database refuses to change them.
        kept = select(func.count()).where(RewardEntry.user_id == person.id)
        assert db.scalar(kept) == 1
    # What the review says stays public; the name its author chose does not.
    reviews = shop.admin.get(f"/api/products/{shop.sku}/reviews").json()["items"]
    [kept_review] = [row for row in reviews if row["body"] == person.review]
    assert (kept_review["rating"], kept_review["display_name"]) == (5, None)

    assert person.client.get("/api/me").status_code == 401
    login = {"email": person.email, "password": "local-test"}
    assert visitor(uuid4().hex).post("/api/auth/login", json=login).status_code == 401
    assert mails(person.email) == []
    assert waiting(shop.admin, person) is None

    # The same person can come back, as someone the shop has never met.
    with Session(database_engine()) as db, db.begin():
        again = User(email=person.email, password_hash=passwords.hash("local-test"))
        db.add(again)
        db.flush()
        db.add(
            Identity(
                provider="google", subject=f"google-{person.mark}", user_id=again.id
            )
        )
    fresh = visitor(uuid4().hex)
    assert fresh.post("/api/auth/login", json=login).status_code == 200
    data = fresh.post("/api/me/export").json()
    assert (data["orders"], data["support"], data["addresses"]) == ([], [], [])


def warranty_rows(
    person: Person,
) -> tuple[list[tuple[str, str, str | None]], list[object]]:
    with Session(database_engine()) as db:
        claims = db.execute(
            select(
                WarrantyRequest.status, WarrantyRequest.fault, WarrantyRequest.note
            ).where(WarrantyRequest.order_id == person.order)
        ).tuples()
        notes = db.scalars(
            select(OrderHistory.details)
            .where(
                OrderHistory.order_id == person.order,
                OrderHistory.operation.startswith("warranty:"),
            )
            .order_by(OrderHistory.id)
        ).all()
        return list(claims), list(notes)


def frame(serial: str) -> tuple[str, bool] | None:
    with Session(database_engine()) as db:
        row = db.execute(
            select(FrameSerial.brand, FrameSerial.holds).where(
                FrameSerial.serial == serial
            )
        ).one_or_none()
        return None if row is None else (row.brand, row.holds)


@accessory
def test_warranty_words_go_and_the_claim_and_frame_stay(shop: Shop) -> None:
    other, person = customer_life(shop), customer_life(shop)
    kept, serial = warranty_life(shop, other), warranty_life(shop, person)
    assert {"warranty_requests", "order_history"} <= traces(person.mark)
    theirs = warranty_rows(other)
    assert photos(person) == photos(other) == 3

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)

    assert traces(person.mark) == set()
    assert (photos(person), photos(other)) == (0, 3)
    # The brand and the books still see which bike was claimed and how it ended.
    assert warranty_rows(person) == (
        [("refused", "[deleted]", "[deleted]")],
        [None, {"note": "[deleted]"}],
    )
    assert frame(serial) == frame(kept) == ("Tori", True)
    assert warranty_rows(other) == theirs


def staff_words(shop: Shop, person: Person) -> None:
    """A substitute the customer agreed to, and a frame serial corrected later."""
    with Session(database_engine()) as db, db.begin():
        unit = db.scalars(
            select(OrderUnit.id)
            .join(OrderLine)
            .where(OrderLine.order_id == person.order)
        ).first()
        assert unit is not None
        desk = {"actor_id": shop.staff_id, "store_id": shop.stores[0]}
        facts = {"sku": shop.sku, "revision": 1, "lot": "B2", "position": None}
        consent = {"consent_reference": f"Agreed by phone, {person.mark}"}
        serial = uuid4().hex[:12].upper()
        for row in (
            HandoverEvent(
                bike_unit_id=unit,
                unit_id=unit,
                facts={**facts, "kind": "inspection"},
                **desk,
            ),
            HandoverEvent(
                bike_unit_id=unit,
                unit_id=unit,
                facts={**facts, "kind": "replacement", **consent},
                **desk,
            ),
            FrameSerial(unit_id=unit, brand="Tori", serial=serial, holds=False, **desk),
            FrameSerial(
                unit_id=unit,
                brand="Tori",
                serial=f"{serial}-2",
                reason=f"Misread, {person.mark} called",
                **desk,
            ),
        ):
            db.add(row)
            db.flush()


def desk_rows(person: Person) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    with Session(database_engine()) as db:
        handovers, frames = (
            [
                dict(row)
                for row in db.execute(
                    select(*table.columns)
                    .join(OrderUnit, OrderUnit.id == table.c.unit_id)
                    .join(OrderLine)
                    .where(OrderLine.order_id == person.order)
                    .order_by(table.c.id)
                ).mappings()
            ]
            for table in map(
                Base.metadata.tables.__getitem__, ("handover_events", "frame_serials")
            )
        )
        return handovers, frames


@accessory
def test_staff_words_on_a_handover_and_a_frame_go_and_the_steps_stay(
    shop: Shop,
) -> None:
    other, person = customer_life(shop), customer_life(shop)
    staff_words(shop, other)
    staff_words(shop, person)
    assert {"handover_events", "frame_serials"} <= traces(person.mark)
    theirs = desk_rows(other)
    (inspected, replaced), (misread, corrected) = desk_rows(person)

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)

    assert traces(person.mark) == set()
    # The key stays: it marks the substitute whose warranty terms count.
    facts = {**replaced["facts"], "consent_reference": "[deleted]"}
    assert desk_rows(person) == (
        [inspected, {**replaced, "facts": facts}],
        [misread, {**corrected, "reason": "[deleted]"}],
    )
    assert desk_rows(other) == theirs


@accessory
def test_handover_and_frame_history_still_refuse_any_other_change(shop: Shop) -> None:
    person = customer_life(shop)
    staff_words(shop, person)
    before = desk_rows(person)
    (inspected, replaced), (misread, corrected) = before
    erased = """facts = facts || '{"consent_reference": "[deleted]"}'"""
    other = """facts = facts || '{"consent_reference": "Someone else"}'"""
    handover, frame_row = "UPDATE handover_events SET", "UPDATE frame_serials SET"
    for change, row in (
        (f"{handover} facts = facts - 'consent_reference'", replaced),
        (f"{handover} {other}", replaced),
        (f"""{handover} {erased} || '{{"lot": "C3"}}'""", replaced),
        (f"{handover} {erased}, recorded_at = now()", replaced),
        (f"{handover} {erased}", inspected),
        ("DELETE FROM handover_events", replaced),
        (f"{frame_row} reason = 'Someone else'", corrected),
        (f"{frame_row} reason = NULL", corrected),
        (f"{frame_row} reason = '[deleted]', serial = 'OTHER'", corrected),
        (f"{frame_row} reason = '[deleted]'", misread),
        (f"{frame_row} holds = true", misread),
        ("DELETE FROM frame_serials", corrected),
    ):
        with (
            pytest.raises(DBAPIError, match="append-only|immutable"),
            Session(database_engine()) as db,
            db.begin(),
        ):
            # text() would read a colon in the JSON as a parameter.
            db.connection().exec_driver_sql(f"{change} WHERE id = %s", (row["id"],))
    for table in ("handover_events", "frame_serials"):
        with (
            pytest.raises(DBAPIError, match="append-only|immutable"),
            Session(database_engine()) as db,
        ):
            # Never committed, so a missing guard fails here and loses nothing.
            db.execute(text(f"TRUNCATE {table} CASCADE"))
    assert desk_rows(person) == before


@accessory
def test_migration_clears_the_words_of_accounts_deleted_before_it(shop: Shop) -> None:
    other, person = customer_life(shop), customer_life(shop)
    with Session(database_engine()) as db, db.begin():
        user = db.get_one(User, person.id)
        erase(db, user, *lock_history(db, user))
    # Before the migration a deletion left these words where they were.
    staff_words(shop, other)
    staff_words(shop, person)
    assert traces(person.mark) == {"handover_events", "frame_serials"}
    theirs = desk_rows(other)
    (inspected, replaced), (misread, corrected) = desk_rows(person)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_deletion_notes"
    )
    assert revision is not None

    def migrate() -> int:
        """Run it over the rows above; return how many rows it wrote."""
        written = """SELECT count(*) FROM (SELECT xmin FROM handover_events
            UNION ALL SELECT xmin FROM frame_serials) AS history
            WHERE xmin = pg_current_xact_id()::xid"""
        with (
            database_engine().begin() as connection,
            Operations.context(MigrationContext.configure(connection)),
        ):
            revision.module.downgrade()
            revision.module.upgrade()
            return int(connection.scalars(text(written)).one())

    assert migrate() >= 2
    facts = {**replaced["facts"], "consent_reference": "[deleted]"}
    cleared = (
        [inspected, {**replaced, "facts": facts}],
        [misread, {**corrected, "reason": "[deleted]"}],
    )
    assert desk_rows(person) == cleared
    assert desk_rows(other) == theirs
    assert migrate() == 0
    assert desk_rows(person) == cleared
    assert desk_rows(other) == theirs


def test_the_reasons_of_role_changes_go_and_the_steps_stay(shop: Shop) -> None:
    mark = f"pii-{uuid4().hex[:24]}"
    people = [visitor(uuid4().hex) for _ in range(2)]
    emails = [sign_in(client) for client in people]
    with Session(database_engine()) as db, db.begin():
        ids = [
            db.scalars(select(User.id).where(User.email == email)).one()
            for email in emails
        ]
        db.add_all(
            DeskRoleChange(
                user_id=user_id,
                actor_id=shop.admin_id,
                previous_role=before,
                previous_store_id=before_store,
                role=after,
                store_id=after_store,
                reason=f"{user_id} is {mark}",
            )
            for user_id in ids
            for before, before_store, after, after_store in (
                ("customer", None, "staff", shop.stores[0]),
                ("staff", shop.stores[0], "customer", None),
            )
        )
    requested(people[0])
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == emails[0]]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text

    def steps(user_id: UUID) -> list[tuple[str, str, str]]:
        with Session(database_engine()) as db:
            return [
                (step.previous_role, step.role, step.reason)
                for step in db.scalars(
                    select(DeskRoleChange)
                    .where(DeskRoleChange.user_id == user_id)
                    .order_by(DeskRoleChange.id)
                )
            ]

    gone, words = "[deleted]", f"{ids[1]} is {mark}"
    assert steps(ids[0]) == [("customer", "staff", gone), ("staff", "customer", gone)]
    assert steps(ids[1]) == [("customer", "staff", words), ("staff", "customer", words)]


def test_migration_clears_the_role_reasons_of_accounts_deleted_before_it(
    shop: Shop,
) -> None:
    people = [visitor(uuid4().hex) for _ in range(3)]
    emails = [sign_in(client) for client in people]
    # One account is deleted, one only asked for it, one never did.
    requested(people[0])
    requested(people[1])
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == emails[0]]
    with Session(database_engine()) as db:
        ids = [
            db.scalars(select(User.id).where(User.email == email)).one()
            for email in emails
        ]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_role_reasons"
    )
    assert revision is not None

    def reasons(db: Session) -> list[str]:
        """Run it down and up; return the reason kept for each person."""
        with Operations.context(MigrationContext.configure(db.connection())):
            revision.module.downgrade()
            revision.module.upgrade()
        return [
            db.scalars(
                select(DeskRoleChange.reason).where(DeskRoleChange.user_id == user_id)
            ).one()
            for user_id in ids
        ]

    written = text(
        "SELECT count(*) FROM desk_role_changes"
        " WHERE reason = '[deleted]' AND xmin = pg_current_xact_id()::xid"
    )
    with Session(database_engine()) as db, db.begin():
        db.add_all(
            DeskRoleChange(
                user_id=user_id,
                actor_id=shop.admin_id,
                previous_role="staff",
                previous_store_id=shop.stores[0],
                role="customer",
                reason=f"About {user_id}",
            )
            for user_id in ids
        )
    cleared = ["[deleted]", *(f"About {user_id}" for user_id in ids[1:])]
    with Session(database_engine()) as db, db.begin():
        assert reasons(db) == cleared
    with Session(database_engine()) as db, db.begin():
        assert reasons(db) == cleared
        assert db.scalars(written).one() == 0


def test_a_deleted_account_takes_no_new_role(shop: Shop) -> None:
    client = visitor(uuid4().hex)
    email, mark = sign_in(client), f"pii-{uuid4().hex[:24]}"
    with Session(database_engine()) as db:
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    late = shop.admin.put(
        f"/api/admin/users/{user_id}/role",
        json={
            "role": "staff",
            "store_id": shop.stores[0],
            "previous_role": "customer",
            "previous_store_id": None,
            "reason": f"Hired {mark}",
        },
    )
    assert late.status_code == 409, late.text
    assert late.json()["detail"] == {"code": "account_deleted"}
    assert traces(mark) == set()
    with Session(database_engine()) as db:
        assert db.get_one(User, user_id).role == "customer"


@accessory
def test_the_reason_for_hiding_a_review_goes_and_the_step_stays(shop: Shop) -> None:
    other, person = customer_life(shop), customer_life(shop)

    def moderated(who: Person) -> list[tuple[bool, str]]:
        with Session(database_engine()) as db:
            changes = db.scalars(
                select(ReviewChange)
                .join(Review)
                .where(Review.author_id == who.id)
                .order_by(ReviewChange.id)
            )
            return [(change.hidden, change.reason) for change in changes]

    for who in (other, person):
        with Session(database_engine()) as db:
            review = db.scalars(select(Review.id).where(Review.author_id == who.id))
            path = f"/api/admin/reviews/{review.one()}"
        for hidden in (True, False):
            told = {"hidden": hidden, "reason": f"Asked by {who.mark}"}
            assert shop.admin.patch(path, json=told).status_code == 204
    theirs = [(True, f"Asked by {other.mark}"), (False, f"Asked by {other.mark}")]
    assert moderated(other) == theirs

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)
    assert traces(person.mark) == set()
    assert moderated(person) == [(True, "[deleted]"), (False, "[deleted]")]
    assert moderated(other) == theirs


@accessory
def test_a_review_hidden_while_confirming_keeps_no_reason(shop: Shop) -> None:
    person = customer_life(shop)
    requested(person.client)
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        Session(database_engine()) as desk,
        desk.begin(),
    ):
        # What the review desk does, stopped just before it commits.
        review = desk.scalars(
            select(Review).where(Review.author_id == person.id).with_for_update()
        ).one()
        review.hidden = True
        change = ReviewChange(
            review_id=review.id,
            actor_id=desk.scalars(select(User.id).where(User.role == "admin")).first(),
            hidden=True,
            reason=f"Asked by {person.mark}",
        )
        desk.add(change)
        desk.flush()
        change_id = change.id
        confirmed = pool.submit(confirm, shop.admin, person)
        wait_until_blocking(desk)
        desk.commit()
        assert confirmed.result(timeout=30) == (204, None)
    with Session(database_engine()) as db:
        assert db.get_one(ReviewChange, change_id).reason == "[deleted]"
    assert traces(person.mark) == set()


@accessory
def test_staff_words_on_a_cash_order_go_and_the_amounts_stay(shop: Shop) -> None:
    other, person = customer_life(shop), customer_life(shop)

    def missed_then_paid(buyer: Person) -> tuple[UUID, int]:
        order = test_account_data.place(buyer.client, shop, buyer.mark, "cash_delivery")
        detail = buyer.client.get(f"/api/orders/{order}").json()
        shipment = f"/api/admin/orders/{order}/shipments/{detail['shipments'][0]['id']}"
        sent = shop.staff.post(f"{shipment}/dispatch", json={"tracking": "demo"})
        assert sent.status_code == 200, sent.text
        amount: int = detail["total_minor"]
        for step in (
            {
                "action": "absent",
                "failed_attempts": 0,
                "reason": f"Nobody home, call {buyer.mark}",
            },
            {"action": "collect", "amount_minor": amount, "reference": "SLIP-0042"},
        ):
            done = shop.staff.post(
                f"{shipment}/cash", headers=cash_headers(uuid4().hex), json=step
            )
            assert done.status_code == 200, done.text
        return order, amount

    def refused_at_counter(buyer: Person) -> UUID:
        terms: dict[str, int | str] = {
            "pickup_store_id": shop.stores[0],
            "pickup_slot_id": pickup_slot(shop.stores[0]),
            "payment_method": "cash_pickup",
        }
        placed = buyer.client.post(
            "/api/orders",
            headers=cash_headers(uuid4().hex),
            json={
                **pay_request(buyer.client, shop.sku, 1, **terms),
                "payment_method": "cash_pickup",
            },
        )
        assert placed.status_code == 201, placed.text
        order = UUID(placed.json()["order_id"])
        done = shop.staff.post(
            f"/api/admin/orders/{order}/cash/pickup",
            headers=cash_headers(uuid4().hex),
            json={"action": "refuse", "reason": f"Refused by {buyer.mark}"},
        )
        assert done.status_code == 200, done.text
        return order

    def refused_at_door_then_returned(buyer: Person) -> UUID:
        order = test_account_data.place(buyer.client, shop, buyer.mark, "cash_delivery")
        detail = buyer.client.get(f"/api/orders/{order}").json()
        shipment = f"/api/admin/orders/{order}/shipments/{detail['shipments'][0]['id']}"
        sent = shop.staff.post(f"{shipment}/dispatch", json={"tracking": "demo"})
        assert sent.status_code == 200, sent.text
        for step in (
            {"action": "refuse", "reason": f"Refused by {buyer.mark}"},
            {
                "action": "return",
                "condition": "saleable",
                "reason": f"Back from {buyer.mark}",
            },
        ):
            done = shop.staff.post(
                f"{shipment}/cash", headers=cash_headers(uuid4().hex), json=step
            )
            assert done.status_code == 200, done.text
        return order

    def amounts(orders: list[UUID]) -> list[tuple[int, str]]:
        with Session(database_engine()) as db:
            rows = [db.get_one(Payment, order) for order in orders]
            return [(row.expected_minor, row.state) for row in rows]

    def logged(orders: list[UUID]) -> set[str | None]:
        """The reasons that the change log shows for these orders."""
        page = shop.admin.get("/api/admin/audit?limit=100").json()["entries"]
        names = set(map(str, orders))
        return {entry["reason"] for entry in page if entry["order_id"] in names}

    kept, paid = missed_then_paid(other), missed_then_paid(person)
    theirs, mine = (
        [refused_at_counter(buyer), refused_at_door_then_returned(buyer)]
        for buyer in (other, person)
    )
    steps = ("cash:pickup_refused", "cash:refuse:", "cash:return:")
    their_steps = [history(order, step) for order in theirs for step in steps]
    my_steps = [history(order, step) for order in mine for step in steps]
    assert [len(rows) for rows in my_steps] == [1, 0, 0, 0, 1, 1]
    owed = amounts(mine)
    assert all(amount > 0 and state == "void" for amount, state in owed)
    missed = {"store_id": shop.stores[0], "reason": f"Nobody home, call {other.mark}"}
    assert history(kept[0], "cash:absent") == [(shop.staff_id, missed)]
    assert "order_history" in traces(person.mark)
    # The log looks the words up and keeps no copy that a deletion could not reach.
    assert "admin_audit_events" not in traces(person.mark)
    told = {
        None,
        f"Nobody home, call {person.mark}",
        f"Refused by {person.mark}",
        f"Back from {person.mark}",
    }
    assert logged([paid[0], *mine]) == told

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)

    assert traces(person.mark) == set()
    assert logged([paid[0], *mine]) == {None, "[deleted]"}
    assert history(paid[0], "cash:absent") == [
        (shop.staff_id, {**missed, "reason": "[deleted]"})
    ]
    assert history(kept[0], "cash:absent") == [(shop.staff_id, missed)]
    assert [history(order, step) for order in mine for step in steps] == [
        [(actor, {**details, "reason": "[deleted]"}) for actor, details in rows]
        for rows in my_steps
    ]
    assert [history(order, step) for order in theirs for step in steps] == their_steps
    assert amounts(mine) == owed
    # The payment reference stays, so that the money can be traced.
    for order, amount in (kept, paid):
        collected = {
            "store_id": shop.stores[0],
            "amount_minor": amount,
            "reference": "SLIP-0042",
        }
        assert history(order, "deliver:") == [(shop.staff_id, collected)]


@accessory
def test_reasons_of_refunds_paid_by_hand_go_and_never_come_back(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = customer_life(shop)

    def refunded() -> tuple[UUID, UUID, int]:
        order_id = test_account_data.place(person.client, shop, person.mark, None)
        with Session(database_engine()) as db, db.begin():
            order = db.get_one(Order, order_id)
            total = order.total_minor
            decide_capture(db, order_id, f"pi_{uuid4().hex}", total, order.currency)
        detail = person.client.get(f"/api/orders/{order_id}").json()
        cancelled = person.client.post(
            f"/api/orders/{order_id}/cancel",
            headers=cash_headers(uuid4().hex),
            json={
                "revision": detail["revision"],
                "shipment_ids": [row["id"] for row in detail["shipments"]],
            },
        )
        assert cancelled.status_code == 200, cancelled.text
        with Session(database_engine()) as db, db.begin():
            refund = db.scalars(select(Refund).where(Refund.order_id == order_id)).one()
            assert refund.amount_minor == total
            refund.status = "succeeded"
            return order_id, refund.id, total

    def close_by_hand(refund_id: UUID, total: int) -> None:
        with Session(database_engine()) as db, db.begin():
            refund = db.get_one(Refund, refund_id)
            refund.status, refund.review_reason = "needs_review", "refund_bounced"
        asked = SimpleNamespace(
            check_charge=lambda intent: ChargeSnapshot(intent, "VND", total, False, ())
        )
        monkeypatch.setitem(app.dependency_overrides, refund_provider, lambda: asked)
        closed = shop.admin.post(
            f"/api/admin/refunds/{refund_id}/paid-by-hand",
            headers=cash_headers(uuid4().hex),
            json={"amount_minor": total, "reason": f"Transfer to {person.mark}"},
        )
        assert closed.status_code == 200, closed.text

    def logged(refund_id: UUID) -> object:
        page = shop.admin.get("/api/admin/audit?action=refund.paid_by_hand").json()
        [entry] = [e for e in page["entries"] if e["subject_id"] == str(refund_id)]
        return entry["refund"]["reason"]

    before, before_refund, total = refunded()
    after, after_refund, _ = refunded()
    close_by_hand(before_refund, total)
    assert logged(before_refund) == f"Transfer to {person.mark}"

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)
    assert traces(person.mark) == set()
    assert logged(before_refund) == "[deleted]"

    # Stripe can take a refund back long after the account is gone.
    close_by_hand(after_refund, total)
    assert traces(person.mark) == set()
    assert logged(after_refund) == "[deleted]"
    for order_id in (before, after):
        assert history(order_id, "cash:by_hand:") == [
            (shop.admin_id, {"amount_minor": total, "reason": "[deleted]"})
        ]


@accessory
def test_staff_words_on_a_workshop_visit_go_and_the_rest_stays(shop: Shop) -> None:
    other, person = customer_life(shop), customer_life(shop)
    attested = {"kind": "confirmed_not_fitted", "actor_id": str(shop.staff_id)}
    resolved = {"kind": "loose_consent", "actor_id": str(shop.staff_id)}
    # Paid repair work under the order: its reason is a fixed code, unless somebody
    # typed one. A visit that is no repair work keeps no reason at all.
    reasons = {
        uuid4(): ("Repair", "finished", "finished"),
        uuid4(): ("Repair", "paused", "paused"),
        uuid4(): ("Repair", f"finished, call {person.mark}", None),
        uuid4(): ("Bike check", "finished", None),
    }
    with Session(database_engine()) as db, db.begin():
        part = db.scalars(select(Variant).where(Variant.sku == shop.sku)).one()
        evidence = HardwareFitEvidence(
            host_variant_id=part.id,
            attachment_variant_id=part.id,
            host_revision=part.revision,
            attachment_revision=part.revision,
            interface="valve",
            evidence={},
        )
        db.add(evidence)
        visit = db.get_one(Booking, UUID(person.booking))
        values = {row.key: getattr(visit, row.key) for row in Booking.__table__.columns}
        for work, (name, reason, _) in reasons.items():
            row = {"id": work, "order_id": person.order, "name": name, "reason": reason}
            db.add(Booking(**{**values, **row, "state": "completed"}))
        db.flush()
        for buyer in (other, person):
            db.add_all(
                [
                    RepairQuote(
                        assessment_id=UUID(buyer.booking),
                        version=1,
                        author_id=shop.staff_id,
                        issued_at=database_time(db),
                        reason=f"Agreed by phone with {buyer.mark}",
                        decision="refused",
                    ),
                    FitNotice(
                        booking_id=UUID(buyer.booking),
                        evidence_id=evidence.id,
                        withdrawn_at=database_time(db),
                        reason="Measured again",
                        staff_attestation={
                            **attested,
                            "reason": f"Checked with {buyer.mark}",
                        },
                        resolution={
                            **resolved,
                            "reason": f"Settled with {buyer.mark}",
                        },
                    ),
                ]
            )
    theirs = traces(other.mark)
    assert {"repair_quotes", "fit_notices"} <= theirs

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)

    assert traces(person.mark) == set()
    assert traces(other.mark) == theirs
    with Session(database_engine()) as db:
        quote = db.get_one(RepairQuote, (UUID(person.booking), 1))
        assert (quote.reason, quote.decision) == ("[deleted]", "refused")
        notice = db.get_one(FitNotice, UUID(person.booking))
        assert notice.staff_attestation == {**attested, "reason": ""}
        assert notice.resolution == {**resolved, "reason": ""}
        assert notice.reason == "Measured again"
        assert db.get_one(Booking, UUID(person.booking)).reason is None
        for work, (_, _, kept) in reasons.items():
            assert db.get_one(Booking, work).reason == kept


@accessory
def test_staff_words_written_after_the_deletion_are_not_kept(shop: Shop) -> None:
    person = customer_life(shop)
    visit = UUID(person.booking)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, visit).state = "no_show"
    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)

    def corrected() -> None:
        with Session(database_engine()) as db:
            revision = db.get_one(Booking, visit).revision
        late = shop.admin.post(
            f"/api/admin/bookings/{visit}/correct",
            json={"revision": revision, "reason": f"{person.mark} was here"},
        )
        assert late.status_code == 200, late.text
        assert late.json()["state"] == "corrected"

    corrected()
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, visit).state = "completed"
    quoted = shop.staff.post(
        f"/api/admin/bookings/{visit}/quotes",
        json={"previous_version": 0, "reason": f"For {person.mark}", "lines": []},
    )
    assert quoted.status_code == 409, quoted.text
    assert quoted.json()["detail"]["code"] == "account_deleted"
    with Session(database_engine()) as db:
        review = db.scalars(
            select(Review.id).where(Review.author_id == person.id)
        ).one()
    hidden = shop.admin.patch(
        f"/api/admin/reviews/{review}",
        json={"hidden": True, "reason": f"{person.mark} asked for it"},
    )
    assert hidden.status_code == 204, hidden.text
    assert traces(person.mark) == set()
    with Session(database_engine()) as db:
        change = db.scalars(
            select(ReviewChange).where(ReviewChange.review_id == review)
        ).one()
        assert (change.hidden, change.reason) == (True, "[deleted]")


@accessory
def test_a_simulated_delivery_is_exported_and_then_loses_its_words(
    shop: Shop,
) -> None:
    person = customer_life(shop)
    order = test_account_data.place(person.client, shop, person.mark, "cash_delivery")
    detail = person.client.get(f"/api/orders/{order}").json()
    shipment_id = detail["shipments"][0]["id"]
    shipment = f"/api/admin/orders/{order}/shipments/{shipment_id}"
    ride = {"action": "start", "pace": "demo"}
    started = shop.staff.post(f"{shipment}/trip", json=ride)
    assert started.status_code == 200, started.text
    steered = shop.staff.post(
        f"{shipment}/trip",
        json={
            "action": "fail",
            "trip_id": started.json()["trip"]["id"],
            "revision": 1,
            "reason": f"Nobody home, call {person.mark}",
        },
    )
    assert steered.status_code == 200, steered.text
    again = shop.staff.post(f"{shipment}/trip", json=ride)
    assert again.json()["trip"]["attempt"] == 2, again.text
    paid = shop.staff.post(
        f"{shipment}/cash",
        headers=cash_headers("collect"),
        json={"action": "collect", "amount_minor": detail["total_minor"]},
    )
    assert paid.status_code == 200, paid.text
    with Session(database_engine()) as db, db.begin():
        # The ward stands for the address; this test's address has no road on file.
        db.execute(
            update(DeliveryTrip)
            .where(DeliveryTrip.shipment_id == shipment_id)
            .values(place="Phường Cầu Giấy")
        )

    exported = person.client.post("/api/me/export").json()
    [row] = [row for row in exported["orders"] if row["id"] == str(order)]
    [sent] = row["shipments"]
    assert [trip["attempt"] for trip in sent["simulated_trips"]] == [1, 2]
    missed, delivered = sent["simulated_trips"]
    assert missed["state"] == "failed" and missed["failed_at"] is not None
    assert missed["failed_reason"] == f"Nobody home, call {person.mark}"
    assert [step["step"] for step in missed["steps"]] == [
        "left",
        "on_way",
        "near",
        "arrived",
    ]
    assert delivered["state"] == "delivered" and delivered["failed_reason"] is None
    assert {"delivery_trips", "order_history"} <= traces(person.mark)

    requested(person.client)
    assert confirm(shop.admin, person) == (204, None)
    assert traces(person.mark) == set()
    with Session(database_engine()) as db:
        trips = db.execute(
            select(DeliveryTrip.place, DeliveryTrip.failed_reason)
            .where(DeliveryTrip.shipment_id == shipment_id)
            .order_by(DeliveryTrip.attempt)
        ).all()
        assert [tuple(trip) for trip in trips] == [(None, "[deleted]"), (None, None)]
        [miss] = db.scalars(
            select(OrderHistory.details).where(
                OrderHistory.order_id == order,
                OrderHistory.operation.startswith("cash:absent:"),
            )
        )
        assert miss == {"store_id": shop.stores[0], "reason": "[deleted]"}


@accessory
def test_a_claimed_guest_order_goes_with_the_account(shop: Shop) -> None:
    """The guest's own cart, prices, letters, chat and mailed links carry data as well."""
    mark, kept = (f"pii-{uuid4().hex[:24]}" for _ in range(2))
    guest, client = visitor(uuid4().hex), visitor(uuid4().hex)
    order_id = test_account_data.place(guest, shop, mark, None)
    email = sign_in(client)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
        db.add(OrderClaim(order_id=order_id, user_id=user_id))
        queue_proof(db, "access", f"{mark}@example.test", order_id=order_id)
        # What the guest and somebody else's browser told the assistant.
        somebody = GuestSession(
            token_hash=uuid4().bytes, expires_at=database_time(db) + timedelta(days=1)
        )
        db.add(somebody)
        db.flush()
        principal = db.get_one(Order, order_id).principal
        for guest_id, words in ((principal, mark), (somebody.id, kept)):
            db.add(
                AssistantExchange(
                    guest_id=guest_id,
                    question=f"I am {words}",
                    answer=f"Hello {words}",
                    product_ids=[],
                )
            )
        thread = SupportThread(order_id=order_id, first_id=uuid4())
        db.add(thread)
        db.flush()
        db.add(
            SupportMessage(
                thread_id=thread.id,
                seq=1,
                sender_id=order_id,
                staff=False,
                client_id=uuid4(),
                body=f"I am {mark}",
            )
        )
    tables = {"assistant_exchanges", "mail_proofs", "support_messages", "quotes"}
    assert tables <= traces(mark)
    requested(client)
    [row] = [row for row in shop.admin.get(desk_url).json() if row["email"] == email]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    assert traces(mark) == traces(email) == set()
    assert traces(kept) == {"assistant_exchanges"}


@accessory
def test_an_answer_finished_after_the_deletion_is_not_stored(shop: Shop) -> None:
    mark, kept = (f"pii-{uuid4().hex[:24]}" for _ in range(2))
    client, buyer, rider = (visitor(uuid4().hex) for _ in range(3))
    email = sign_in(client, email=f"{mark}@example.test")
    order_id = test_account_data.place(buyer, shop, mark, None)
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        rider, shop.stores[0], test_abuse_limits.at(day, 0), email
    )
    assert booked.status_code == 201, booked.text
    visit = UUID(booked.json()["id"])
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
        db.get_one(Booking, visit).state = "completed"
        somebody = GuestSession(
            token_hash=uuid4().bytes, expires_at=database_time(db) + timedelta(days=1)
        )
        db.add(somebody)
        db.flush()
        session = db.scalars(
            select(LoginSession.token_hash)
            .join(User, User.id == LoginSession.user_id)
            .where(User.email == email)
        ).one()
        guests = [
            db.get_one(GuestSession, guest_id)
            for guest_id in (
                db.get_one(Order, order_id).principal,
                db.get_one(Assessment, visit).principal,
            )
        ]
        # The questions are asked before the deletion; the answers come after it.
        asked = [Owner(session_hash=session), *map(guest_owner, guests)]
        other = guest_owner(somebody)
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    for owner in asked:
        remember(owner, f"I am {mark}", f"Hello {mark}", [])
    remember(other, f"I am {kept}", f"Hello {kept}", [])
    assert traces(mark) == set()
    assert traces(kept) == {"assistant_exchanges"}


@accessory
@pytest.mark.parametrize("first", ["session", "guest"])
def test_confirming_takes_its_locks_in_the_order_of_a_guest_request(
    shop: Shop, first: str
) -> None:
    """While it waits for a session or a guest, it holds nothing they ask for next."""
    mark = f"pii-{uuid4().hex[:24]}"
    client = visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@example.test")
    order_id = test_account_data.place(visitor(uuid4().hex), shop, mark, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
        principal = db.get_one(Order, order_id).principal
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    session = (
        select(LoginSession.token_hash)
        .join(User, User.id == LoginSession.user_id)
        .where(User.email == email)
        .with_for_update(of=LoginSession)
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with Session(database_engine()) as db, db.begin():
            if first == "session":
                assert db.scalar(session)
            else:
                db.get_one(GuestSession, principal, with_for_update=True)
            done = pool.submit(shop.admin.post, f"{desk_url}/{row['id']}/confirm")
            wait_until_blocking(db)
            if first == "session":
                db.get_one(GuestSession, principal, with_for_update={"nowait": True})
            db.get_one(Order, order_id, with_for_update={"nowait": True})
        response = done.result(timeout=20)
    assert response.status_code == 204, response.text


@accessory
def test_a_guest_visit_under_the_proven_address_goes_with_the_account(
    shop: Shop,
) -> None:
    client, stranger = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(client)
    unverified = sign_in(stranger, verified=False)
    other = f"{uuid4().hex}@example.test"
    days = test_abuse_limits.open_days(shop.stores[0], 3)
    visits = []
    for day, contact in zip(days, (email.upper(), other, unverified), strict=True):
        booked = test_abuse_limits.book(
            visitor(uuid4().hex), shop.stores[0], test_abuse_limits.at(day, 0), contact
        )
        assert booked.status_code == 201, booked.text
        visits.append(UUID(booked.json()["id"]))

    # Like a visit of the account: while the bike is in the shop, nothing is deleted.
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    assert row["blockers"] == ["workshop"]
    with Session(database_engine()) as db, db.begin():
        db.get_one(Booking, visits[0]).state = "completed"
        author = db.scalars(select(User.id).where(User.role == "admin").limit(1)).one()
        quote = RepairQuote(
            assessment_id=visits[0],
            version=1,
            author_id=author,
            issued_at=database_time(db),
            reason="Worn chain",
        )
        db.add(quote)
    # A quote still waiting for the guest's answer keeps the bike in the shop.
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    assert row["blockers"] == ["workshop"]
    marks = [f"pii-{uuid4().hex[:24]}" for _ in visits]
    with Session(database_engine()) as db, db.begin():
        db.get_one(RepairQuote, (visits[0], 1)).decision = "refused"
        # What each guest told the assistant before booking.
        db.add_all(
            AssistantExchange(
                guest_id=db.get_one(Assessment, visit).principal,
                question=f"I am {mark}",
                answer=f"Hello {mark}",
                product_ids=[],
            )
            for visit, mark in zip(visits, marks, strict=True)
        )
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        mine, theirs, _ = (db.get_one(Assessment, visit) for visit in visits)
        assert mine.request_data["contact"] is None
        assert theirs.request_data["contact"] == other
    chats = [traces(mark) for mark in marks]
    assert chats == [set(), {"assistant_exchanges"}, {"assistant_exchanges"}]

    # Only a proven address links a guest visit to a person.
    requested(stranger)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == unverified]
    assert row["blockers"] == []
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        visit = db.get_one(Assessment, visits[2])
        assert visit.request_data["contact"] == unverified


@accessory
def test_a_guest_visit_booked_while_confirming_keeps_its_contact(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guest booking never holds the account, so the erase sees only what was held."""
    client = visitor(uuid4().hex)
    email = sign_in(client)
    requested(client)
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked: list[UUID] = []
    checked = account_deletion.blockers

    def then_a_guest_visit(db: Session, user: User) -> list[str]:
        found = checked(db, user)
        if not booked:
            late = test_abuse_limits.book(
                visitor(uuid4().hex),
                shop.stores[0],
                test_abuse_limits.at(day, 0),
                email,
            )
            assert late.status_code == 201, late.text
            booked.append(UUID(late.json()["id"]))
        return found

    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    monkeypatch.setattr(account_deletion, "blockers", then_a_guest_visit)
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        late = db.get_one(Assessment, booked[0])
        assert late.request_data["contact"] == email


@accessory
def test_request_can_be_withdrawn_until_it_is_confirmed(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tori.account_security.datetime", FixedClock)
    person = customer_life(shop)
    client = person.client
    assert client.get(own_url).json() == {"requested_at": None}
    assert client.delete(own_url).status_code == 404
    requested(client)
    first = client.get(own_url).json()
    requested(client)
    assert client.get(own_url).json() == first
    # Someone else may be using the open session: the owner hears about it, once.
    [notice] = [m for m in mails(person.email) if m.purpose == "deletion_requested"]
    assert notice.link.endswith("/account/security") and "token" not in notice.link

    row = waiting(shop.admin, person)
    assert row is not None
    assert client.delete(own_url).status_code == 204
    assert client.get(own_url).json() == {"requested_at": None}
    assert waiting(shop.admin, person) is None
    assert shop.admin.post(f"{desk_url}/{row['id']}/confirm").status_code == 404
    assert client.get("/api/me").status_code == 200

    requested(client)
    requested_again = waiting(shop.admin, person)
    assert requested_again is not None and requested_again["id"] != row["id"]
    client.delete(own_url)
    requested(client)
    client.delete(own_url)
    assert client.post(own_url).status_code == 429


def test_requesting_needs_a_recent_sign_in(shop: Shop) -> None:
    """Someone at a session left open cannot ask for what cannot be undone."""
    client = visitor(uuid4().hex)
    email = sign_in(client)
    signed_in_ago(email, 16)
    late = client.post(own_url)
    assert late.status_code == 401
    assert late.json()["detail"] == {"code": "recent_sign_in_required"}
    assert client.get(own_url).json() == {"requested_at": None}
    assert client.get("/api/me").status_code == 200
    assert [mail.purpose for mail in mails(email)] == []
    signed_in_ago(email, 14)
    requested(client)


def test_a_recent_sign_in_is_this_browser_s_own(shop: Shop) -> None:
    """Signing in elsewhere does not make a session left open fresh."""
    left_open, elsewhere = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(left_open)
    signed_in_ago(email, 16)
    login = {"email": email, "password": "local-test"}
    assert elsewhere.post("/api/auth/login", json=login).status_code == 200
    late = left_open.post(own_url)
    assert late.status_code == 401
    assert late.json()["detail"] == {"code": "recent_sign_in_required"}
    requested(elsewhere)


def test_a_provider_sign_in_is_not_a_recent_sign_in(shop: Shop) -> None:
    """A provider signs an open browser in without asking: only a password counts."""
    client = visitor(uuid4().hex)
    email = sign_in(client)
    subject = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
        db.add(Identity(provider="google", subject=subject, user_id=user_id))
    signed_in_ago(email, 16)
    adapter = FakeProvider(VerifiedIdentity(subject, email, True))
    app.dependency_overrides[login_provider] = lambda: adapter
    try:
        start = client.get("/api/auth/google/start", follow_redirects=False)
        state = parse_qs(urlsplit(start.headers["Location"]).query)["state"][0]
        back = client.get(
            "/api/auth/google/callback",
            params={"state": state, "code": "code"},
            follow_redirects=False,
        )
        assert (back.status_code, back.headers["Location"]) == (303, "/")
    finally:
        app.dependency_overrides.pop(login_provider)
    assert client.get("/api/me").status_code == 200
    late = client.post(own_url)
    assert late.status_code == 401
    assert late.json()["detail"] == {"code": "recent_sign_in_required"}
    login = {"email": email, "password": "local-test"}
    assert client.post("/api/auth/login", json=login).status_code == 200
    requested(client)


@accessory
def test_a_guest_order_leaves_the_next_cart_in_that_browser_alone(
    shop: Shop,
) -> None:
    """A browser's checkout outlives an order that was never paid."""
    mark, theirs = (f"pii-{uuid4().hex[:24]}" for _ in range(2))
    leaving, browser = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(leaving, email=f"{mark}@example.test")
    order_id = test_account_data.place(browser, shop, mark, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
        checkout_id = db.get_one(Order, order_id).checkout_id
    # The next person at that browser signs in and takes the cart over.
    sign_in(browser)
    body = pay_request(
        browser,
        shop.sku,
        1,
        delivery_locality=shop.sku,
        delivery_address=f"9 Other Street {theirs}",
    )
    assert body["checkout_id"] == str(checkout_id)

    requested(leaving)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    assert row["blockers"] == []
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        quote = db.get_one(Quote, UUID(str(body["quote_id"])))
        assert theirs in quote.snapshot["request"]["delivery_address"]
        assert db.scalar(
            select(func.count()).where(CartLine.checkout_id == checkout_id)
        )
    assert mark not in str(browser.get("/api/cart").json())


@accessory
def test_a_guest_order_placed_while_confirming_keeps_its_contact(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guest checkout never holds the account, so the erase sees only what was held."""
    mark = f"pii-{uuid4().hex[:24]}"
    client = visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@example.test")
    requested(client)
    placed: list[UUID] = []
    checked = account_deletion.blockers

    def then_a_guest_order(db: Session, user: User) -> list[str]:
        found = checked(db, user)
        if not placed:
            placed.append(
                test_account_data.place(visitor(uuid4().hex), shop, mark, None)
            )
        return found

    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    monkeypatch.setattr(account_deletion, "blockers", then_a_guest_order)
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        late = db.get_one(Order, placed[0])
        assert late.state == "pending"
        assert late.snapshot["contact"]["email"] == f"{mark}@example.test"
        assert mark in late.snapshot["request"]["delivery_address"]


@accessory
def test_guest_orders_under_the_proven_address_go_with_the_account(
    shop: Shop,
) -> None:
    mark, unproven = (f"pii-{uuid4().hex[:24]}" for _ in range(2))
    client, stranger = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@EXAMPLE.test")
    unverified = sign_in(stranger, email=f"{unproven}@example.test", verified=False)
    order_id = test_account_data.place(visitor(uuid4().hex), shop, mark, None)
    theirs = test_account_data.place(visitor(uuid4().hex), shop, unproven, None)
    # Typed with the same address, but added to another account: theirs now.
    claimed = test_account_data.place(visitor(uuid4().hex), shop, mark, None)
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, claimed)
        owner = db.scalars(select(User.id).where(User.role == "admin").limit(1)).one()
        db.add(OrderClaim(order_id=claimed, user_id=owner))
        kept = db.get_one(Order, claimed).snapshot["contact"]

    # Like an order of the account: while it is open, nothing is deleted.
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    assert row["blockers"] == ["open_order"]
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    # What is left belongs to the order the other account claimed.
    assert traces(mark) == {"orders", "quotes", "outbox_jobs"}
    with Session(database_engine()) as db:
        mine = db.get_one(Order, order_id)
        assert mine.request_digest == "[deleted]" and mine.total_minor > 0
        quote = db.scalars(select(Quote).where(Quote.checkout_id == mine.checkout_id))
        jobs = db.scalars(
            select(OutboxJob.payload).where(OutboxJob.order_id == mine.id)
        )
        assert mark not in str([mine.snapshot, *quote.all(), *jobs.all()])
        assert db.get_one(Order, claimed).snapshot["contact"] == kept

    # Only a proven address links a guest order to a person.
    requested(stranger)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == unverified]
    assert row["blockers"] == []
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    with Session(database_engine()) as db:
        assert db.get_one(Order, theirs).snapshot["contact"]["email"] == unverified


@accessory
def test_a_dotted_capital_i_is_not_a_plain_i(shop: Shop) -> None:
    """Postgres' own lower() turns 'İ' into 'i', the mailbox normaliser does not."""
    mark = f"pii-{uuid4().hex[:24]}"
    # Stored the way signup stores it: through the mailbox normaliser.
    typed = f"{mark}-İ@example.test"
    dotted = sign_in(visitor(uuid4().hex), email=Mailbox(email=typed).email)
    plain = sign_in(visitor(uuid4().hex), email=f"{mark}-i@example.test")
    order_id = test_account_data.place(visitor(uuid4().hex), shop, f"{mark}-İ", None)
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        visitor(uuid4().hex),
        shop.stores[0],
        test_abuse_limits.at(day, 0),
        typed,
    )
    assert booked.status_code == 201, booked.text
    visit = UUID(booked.json()["id"])
    with Session(database_engine()) as db:
        for email, theirs in ((dotted, True), (plain, False)):
            user = db.scalars(select(User).where(User.email == email)).one()
            orders = db.scalars(linked_orders(user)).all()
            visits = db.scalars(guest_visits(user)).all()
            assert (order_id in orders, visit in visits) == (theirs, theirs)


Change = Callable[[Session, Person], None]


def set_refund(db: Session, person: Person) -> None:
    db.add(
        Refund(
            order_id=person.order,
            settlement_key=f"cash:{person.order}",
            operation=f"test:{uuid4()}",
            amount_minor=1,
            status="cash_due",
        )
    )


def set_return(status: str) -> Change:
    def change(db: Session, person: Person) -> None:
        claim = db.get(ReturnClaim, UUID(person.claim))
        assert claim is not None
        claim.status = status

    return change


def set_payment(db: Session, person: Person) -> None:
    payment = db.get(Payment, person.closed_order)
    assert payment is not None
    payment.review_reason = "settlement_mismatch"


def set_order(db: Session, person: Person) -> None:
    order = db.get(Order, person.closed_order)
    assert order is not None
    order.state = "checking"


def set_booking(state: str) -> Change:
    def change(db: Session, person: Person) -> None:
        booking = db.get(Booking, UUID(person.booking))
        assert booking is not None
        booking.state = state

    return change


def set_repair(
    decision: str | None, work: str | None, price: int = 0, ago: timedelta = timedelta()
) -> Change:
    def change(db: Session, person: Person) -> None:
        visit = db.get(Booking, UUID(person.booking))
        assert visit is not None
        visit.state = "completed"
        job = None
        if work is not None:
            values = {
                column.key: getattr(visit, column.key)
                for column in Booking.__table__.columns
            }
            done = database_time(db) - ago
            job = Booking(
                **{**values, "id": uuid4(), "reason": work, "completed_at": done}
            )
            db.add(job)
            db.flush()
        author = db.scalars(select(User.id).where(User.role == "admin").limit(1)).one()
        db.add(
            RepairQuote(
                assessment_id=visit.id,
                version=1,
                author_id=author,
                issued_at=database_time(db),
                reason="Worn chain",
                decision=decision,
                work_booking_id=job and job.id,
            )
        )
        db.flush()
        db.add(
            RepairLine(
                assessment_id=visit.id,
                version=1,
                ordinal=0,
                scope={"kind": "labour", "description": "", "amount_vnd": price},
            )
        )

    return change


def set_warranty(status: str) -> Change:
    def change(db: Session, person: Person) -> None:
        unit = db.scalars(
            select(OrderUnit.id)
            .join(OrderLine)
            .where(OrderLine.order_id == person.order)
            .limit(1)
        ).one()
        now = database_time(db)
        db.add(
            WarrantyRequest(
                order_id=person.order,
                unit_id=unit,
                status=status,
                fault="The bottom bracket creaks",
                note="Worn, not a fault" if status == "refused" else None,
                requested_at=now,
                updated_at=now,
            )
        )

    return change


def set_points(db: Session, person: Person) -> None:
    now = database_time(db)
    db.add(
        RewardEntry(
            key=f"earn:{person.closed_order}",
            order_id=person.closed_order,
            user_id=person.id,
            kind="earn",
            points=10,
            usable_at=now + timedelta(days=3),
            expires_at=now + timedelta(days=300),
        )
    )


def set_role(db: Session, person: Person) -> None:
    db.execute(update(User).where(User.id == person.id).values(role="admin"))


minute = timedelta(minutes=1)
cases: list[tuple[Change, list[str]]] = [
    (set_order, ["open_order"]),
    (set_payment, ["open_order"]),
    (set_refund, ["pending_refund"]),
    (set_return("approved"), ["open_return"]),
    (set_return("withdrawn"), []),
    (set_return("exchanged"), []),
    (set_warranty("requested"), ["open_warranty"]),
    (set_warranty("accepted"), ["open_warranty"]),
    (set_warranty("sent_to_brand"), ["open_warranty"]),
    (set_warranty("repaired"), ["open_warranty"]),
    (set_warranty("refused"), []),
    (set_warranty("closed"), []),
    (set_booking("booked"), ["workshop"]),
    (set_booking("checked_in"), ["workshop"]),
    (set_booking("no_show"), []),
    (set_repair(None, None), ["workshop"]),
    (set_repair("accepted", "paused"), ["workshop"]),
    (set_repair("accepted", "finished"), []),
    (set_repair("accepted", "finished", 50_000), ["unpaid_repair"]),
    (
        set_repair("accepted", "finished", 50_000, unpaid_repair_wait - minute),
        ["unpaid_repair"],
    ),
    (set_repair("accepted", "finished", 50_000, unpaid_repair_wait), []),
    (set_repair("accepted", "paused", 50_000), ["workshop"]),
    (set_repair("refused", None), []),
    (set_points, ["waiting_points"]),
    (set_role, ["staff_account"]),
]


@accessory
def test_open_business_blocks_confirmation(shop: Shop) -> None:
    person = customer_life(shop)
    for change, reasons in cases:
        with Session(database_engine()) as db:
            change(db, person)
            db.flush()
            user = db.get(User, person.id, populate_existing=True)
            assert user is not None
            assert blockers(db, user) == reasons, change
            db.rollback()

    # The desk sees the reasons, and confirming anyway changes nothing.
    requested(person.client)
    with Session(database_engine()) as db, db.begin():
        set_refund(db, person)
        set_booking("checked_in")(db, person)
    reasons = ["pending_refund", "workshop"]
    row = waiting(shop.admin, person)
    assert row is not None and row["blockers"] == reasons
    before = traces(person.mark)
    assert confirm(shop.admin, person) == (
        409,
        {"code": "deletion_blocked", "reasons": reasons},
    )
    assert traces(person.mark) == before
    assert person.client.get("/api/me").status_code == 200


@accessory
def test_goods_on_their_way_block_confirmation(shop: Shop) -> None:
    """Orders placed through the shop itself, at each step before the goods arrive."""
    person = customer_life(shop)
    requested(person.client)
    delivery = test_account_data.place(
        person.client, shop, person.mark, "cash_delivery"
    )
    desk = f"/api/admin/orders/{delivery}"
    detail = person.client.get(f"/api/orders/{delivery}").json()
    shipment = f"{desk}/shipments/{detail['shipments'][0]['id']}"

    def open_now() -> object:
        row = waiting(shop.admin, person)
        assert row is not None
        return row["blockers"]

    assert open_now() == ["open_order"]
    sent = shop.staff.post(f"{shipment}/dispatch", json={"tracking": "VN1"})
    assert sent.status_code == 200 and open_now() == ["open_order"]
    collect = {"action": "collect", "amount_minor": detail["total_minor"]}
    paid = shop.staff.post(
        f"{shipment}/cash", headers={"Idempotency-Key": "paid"}, json=collect
    )
    assert paid.status_code == 200 and open_now() == []

    terms: dict[str, int | str] = {
        "pickup_store_id": shop.stores[0],
        "pickup_slot_id": pickup_slot(shop.stores[0]),
        "payment_method": "cash_pickup",
    }
    body = {**pay_request(person.client, shop.sku, 1, **terms)}
    placed = person.client.post(
        "/api/orders",
        headers={"Idempotency-Key": "pickup"},
        json={**body, "payment_method": "cash_pickup"},
    )
    assert placed.status_code == 201, placed.text
    assert open_now() == ["open_order"]
    taken = shop.staff.post(
        f"/api/admin/orders/{placed.json()['order_id']}/cash/pickup",
        headers={"Idempotency-Key": "taken"},
        json={**collect, "amount_minor": placed.json()["cash"]["amount_minor"]},
    )
    assert taken.status_code == 200, taken.text
    assert open_now() == []


def test_deletion_is_refused_to_everyone_without_the_right(
    shop: Shop,
) -> None:
    signed_out = visitor(uuid4().hex)
    owner, neighbour = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(owner)
    sign_in(neighbour)
    profile_url = "/api/me/profile"
    profile = {"name": "Nguyễn Hà", "phone": "0901234567"}
    with Session(database_engine()) as db:
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
    assert owner.put(profile_url, json=profile).status_code == 204
    for call in (signed_out.get, signed_out.post, signed_out.delete):
        assert call(own_url).status_code == 401
    for operator in (shop.admin, shop.staff):
        assert operator.post(own_url).status_code == 401
    foreign = {"Origin": "https://elsewhere.test"}
    assert owner.post(own_url, headers=foreign).status_code == 403
    requested(owner)
    assert owner.delete(own_url, headers=foreign).status_code == 403

    # Another customer neither sees nor withdraws the request.
    assert neighbour.get(own_url).json() == {"requested_at": None}
    assert neighbour.delete(own_url).status_code == 404
    [row] = [row for row in shop.admin.get(desk_url).json() if row["email"] == email]
    path = f"{desk_url}/{row['id']}/confirm"
    for person in (signed_out, neighbour, owner, shop.staff):
        assert person.get(desk_url).status_code == 403
        assert person.post(path).status_code == 403
    assert shop.admin.post(path, headers=foreign).status_code == 403
    assert shop.admin.post(f"{desk_url}/{uuid4()}/confirm").status_code == 404
    assert owner.get("/api/me").status_code == 200
    assert shop.admin.post(path).status_code == 204
    assert owner.put(profile_url, json=profile).status_code == 401
    assert owner.post("/api/me/export").status_code == 401
    with Session(database_engine()) as db:
        deleted_user = db.get_one(User, user_id)
        assert (deleted_user.name, deleted_user.phone) == (None, None)
    assert shop.admin.post(path).status_code == 404


def test_confirming_needs_a_recent_sign_in(shop: Shop) -> None:
    client = visitor(uuid4().hex)
    email = sign_in(client)
    requested(client)
    [row] = [row for row in shop.admin.get(desk_url).json() if row["email"] == email]
    path = f"{desk_url}/{row['id']}/confirm"

    def signed_in(minutes: int) -> None:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(LoginSession)
                .where(LoginSession.user_id == shop.admin_id)
                .values(proved_at=func.now() - timedelta(minutes=minutes))
            )

    signed_in(16)
    refused = shop.admin.post(path)
    assert refused.status_code == 401
    assert refused.json()["detail"] == {"code": "recent_sign_in_required"}
    # Only the last step asks for it: the list still opens.
    assert shop.admin.get(desk_url).status_code == 200
    assert client.get("/api/me").status_code == 200
    signed_in(14)
    assert shop.admin.post(path).status_code == 204


def test_an_admin_with_only_a_provider_sign_in_sets_a_password_and_confirms(
    shop: Shop,
) -> None:
    """The way out that the desk names in its refusal."""
    client = visitor(uuid4().hex)
    email = sign_in(client)
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    path = f"{desk_url}/{row['id']}/confirm"
    with Session(database_engine()) as db, db.begin():
        admin = db.get_one(User, shop.admin_id)
        admin_email, admin.password_hash = admin.email, None
        db.execute(
            update(LoginSession)
            .where(LoginSession.user_id == admin.id)
            .values(proved_at=None)
        )
    assert shop.admin.post(path).status_code == 401
    assert shop.admin.post("/api/me/password/link").status_code == 204
    [message] = mails(admin_email)
    token = message.link.partition("#token=")[2]
    login = {"email": admin_email, "password": "a new password"}
    saved = shop.admin.post(
        "/api/auth/email/reset", json={"token": token, "password": login["password"]}
    )
    assert saved.status_code == 204, saved.text
    assert shop.admin.post("/api/auth/login", json=login).status_code == 200
    assert shop.admin.post(path).status_code == 204


def test_granting_a_desk_role_needs_a_recent_sign_in(shop: Shop) -> None:
    client = visitor(uuid4().hex)
    email = sign_in(client)
    admin_email = shop.admin.get("/api/me").json()["email"]
    with Session(database_engine()) as db:
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
    path = f"/api/admin/users/{user_id}/role"
    staff = {"role": "staff", "store_id": shop.stores[0]}
    before = {"previous_role": "customer", "previous_store_id": None}

    def set_admin_password(password_hash: str | None) -> None:
        with Session(database_engine()) as db, db.begin():
            db.get_one(User, shop.admin_id).password_hash = password_hash

    def refused(status: int, code: str) -> None:
        for grant in (staff, {"role": "admin", "store_id": None}):
            late = shop.admin.put(path, json={**grant, **before, "reason": "New hire"})
            assert late.status_code == status
            assert late.json()["detail"] == {"code": code}
        with Session(database_engine()) as db:
            assert db.get_one(User, user_id).role == "customer"
            assert db.scalars(changes).all() == []
        # A refused grant leaves the person signed in and the admin's list open.
        assert client.get("/api/me").status_code == 200
        assert shop.admin.get("/api/admin/users").status_code == 200

    def take_away() -> None:
        taken = shop.admin.put(
            path,
            json={
                "role": "customer",
                "store_id": None,
                "previous_role": "staff",
                "previous_store_id": shop.stores[0],
                "reason": "Left the shop",
            },
        )
        assert taken.status_code == 200, taken.text
        assert taken.json()["role"] == "customer"

    changes = select(DeskRoleChange.id).where(DeskRoleChange.user_id == user_id)
    signed_in_ago(admin_email, 16)
    refused(401, "recent_sign_in_required")
    with Session(database_engine()) as db:
        password_hash = db.get_one(User, shop.admin_id).password_hash
    # Signing in again cannot help an admin who has only Google or Facebook.
    set_admin_password(None)
    refused(409, "password_not_set")
    set_admin_password(password_hash)
    login = {"email": admin_email, "password": "local-test"}
    assert shop.admin.post("/api/auth/login", json=login).status_code == 200
    signed_in_ago(admin_email, 14)
    granted = shop.admin.put(path, json={**staff, **before, "reason": "New hire"})
    assert granted.status_code == 200, granted.text
    assert granted.json()["role"] == "staff"
    # So does moving someone who already works here, or making them an admin.
    signed_in_ago(admin_email, 16)
    store = {"previous_role": "staff", "previous_store_id": shop.stores[0]}
    for grant in (
        {"role": "staff", "store_id": shop.stores[1]},
        {"role": "admin", "store_id": None},
    ):
        late = shop.admin.put(path, json={**grant, **store, "reason": "New post"})
        assert late.status_code == 401
        assert late.json()["detail"] == {"code": "recent_sign_in_required"}
        with Session(database_engine()) as db:
            kept = db.get_one(User, user_id)
            assert (kept.role, kept.store_id) == ("staff", shop.stores[0])
            assert len(db.scalars(changes).all()) == 1
    # Taking the role away does not wait for a password, not even a first one.
    set_admin_password(None)
    take_away()
    with Session(database_engine()) as db:
        assert db.get_one(User, user_id).role == "customer"
        assert len(db.scalars(changes).all()) == 2


def test_a_reset_mail_cannot_bring_the_address_back(shop: Shop) -> None:
    client = visitor(uuid4().hex)
    email = sign_in(client)
    with ThreadPoolExecutor(max_workers=1) as pool, Session(database_engine()) as db:
        user = db.scalars(
            select(User).where(User.email == email).with_for_update()
        ).one()
        erase(db, user, *lock_history(db, user))
        db.flush()
        asked = pool.submit(
            visitor(uuid4().hex).post, "/api/auth/email/forgot", json={"email": email}
        )
        wait_until_blocking(db)
        db.commit()
        assert asked.result().status_code == 202
    assert traces(email) == set()
    assert mails(email) == []


def test_withdrawal_and_confirmation_have_one_winner(shop: Shop) -> None:
    for _ in range(5):
        client = visitor(uuid4().hex)
        email = sign_in(client)
        requested(client)
        listed = shop.admin.get(desk_url).json()
        [row] = [row for row in listed if row["email"] == email]
        with ThreadPoolExecutor(max_workers=2) as pool:
            withdrawn = pool.submit(client.delete, own_url)
            confirmed = pool.submit(shop.admin.post, f"{desk_url}/{row['id']}/confirm")
            codes = withdrawn.result().status_code, confirmed.result().status_code
        assert codes in ((204, 404), (401, 204))
        with Session(database_engine()) as db:
            saved = db.get(AccountDeletion, UUID(row["id"]))
            assert saved is not None
            assert (saved.withdrawn_at is None) != (saved.confirmed_at is None)


def test_downgrade_keeps_the_record_of_deletions(shop: Shop) -> None:
    client = visitor(uuid4().hex)
    sign_in(client)
    requested(client)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_account_deletion"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        with (
            pytest.raises(DBAPIError, match="Cannot discard account deletions"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()
        connection.execute(text("DELETE FROM account_deletions"))
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()


@accessory
def test_the_desk_shows_what_it_can_confirm_first_and_pages_the_rest(
    shop: Shop,
) -> None:
    tag = uuid4().hex[:12]
    names = [f"blocked-{tag}-{number}@example.test" for number in range(page_size + 1)]
    with Session(database_engine()) as db, db.begin():
        # A staff account cannot be deleted, so each of these stays blocked.
        held = [User(email=name, role="admin") for name in names]
        db.add_all(held)
        db.flush()
        ids = [user.id for user in held]
        earlier = database_time(db) - timedelta(days=1)
        db.add_all(AccountDeletion(user_id=id, requested_at=earlier) for id in ids)
    client = visitor(uuid4().hex)
    email = sign_in(client)
    requested(client)
    try:
        first = shop.admin.get(desk_url).json()
        assert email in [row["email"] for row in first]
        rows = desk_pages(shop.admin)
        listed = [row["email"] for row in rows]
        assert len(listed) == len(set(listed))
        assert set(names) <= set(listed)
        blocked = [bool(row["blockers"]) for row in rows]
        assert blocked == sorted(blocked)
    finally:
        client.delete(own_url)
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(AccountDeletion)
                .where(
                    AccountDeletion.user_id.in_(ids),
                    AccountDeletion.withdrawn_at.is_(None),
                )
                .values(withdrawn_at=func.clock_timestamp())
            )


@pytest.mark.parametrize(
    "state",
    [
        "nothing",
        "notice sent",
        "password notice",
        "deletion notice",
        "deletion",
        "same release",
    ],
)
def test_rollback_stops_when_the_older_release_would_misread_account_data(
    shop: Shop, state: str, tmp_path: Path
) -> None:
    client = visitor(uuid4().hex)
    email = sign_in(client)
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalar(select(User.id).where(User.email == email))
        assert user_id is not None
        if state in ("notice sent", "password notice", "same release"):
            queue_proof(db, "password_changed", email, user_id=user_id)
    if state in ("deletion notice", "deletion"):
        requested(client)
    if state in ("notice sent", "deletion"):
        mails(email)
    if state == "deletion":
        with Session(database_engine()) as db:
            request_id = db.scalar(
                select(AccountDeletion.id).where(AccountDeletion.user_id == user_id)
            )
        done = shop.admin.post(f"{desk_url}/{request_id}/confirm")
        assert done.status_code == 204, done.text

    here = Path(__file__).parents[2]
    marker = "backend/migrations/versions/f_account_deletion.py"
    assert (here / marker).exists()
    for release in ("new", "old"):
        saved = tmp_path / "state/releases" / release / marker
        saved.parent.mkdir(parents=True)
        if release == "new" or state == "same release":
            saved.touch()
        # Both know the newer reminders, so nothing is asked about those.
        (saved.parent / "f_workshop_reminders.py").touch()
    active = tmp_path / "state/active"
    active.write_text("new\nold\n")
    (tmp_path / "settings").touch()
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    # Stands in for Docker, but the question goes to the real database.
    docker.write_text(
        f"""#!{sys.executable}
import os, sys
from sqlalchemy import create_engine, text
args = sys.argv[1:]
if args[0] == "start":
    with open({str(tmp_path / "steps")!r}, "a") as steps:
        print(*args, file=steps)
if "compose" in args and "config" not in args:
    step = next(word for word in args if word in ("up", "start", "stop", "exec"))
    services = [
        word for word in args if word in ("api", "web", "mail-worker", "payment-worker")
    ]
    with open({str(tmp_path / "steps")!r}, "a") as steps:
        print(os.environ.get("TORI_RELEASE"), step, *services, file=steps)
if "psql" in " ".join(args):
    with create_engine(os.environ["DATABASE_URL"]).connect() as db:
        # Other tests leave mail and deletions behind: only this person's rows count.
        for table, column in (("mail_proofs", "user_id"), ("admin_audit_events", "subject_id")):
            db.execute(text(
                f"CREATE TEMP TABLE {{table}} AS SELECT * FROM public.{{table}} "
                f"WHERE {{column}}::text = '{user_id}'"
            ))
        print("t" if db.scalar(text(sys.stdin.read())) else "f")
"""
    )
    docker.chmod(0o755)
    result = subprocess.run(
        [here / "rollback.sh"],
        check=False,
        env={
            **os.environ,
            "PATH": f"{docker.parent}:{os.environ['PATH']}",
            "TORI_DEPLOY_DIR": str(tmp_path / "state"),
            "TORI_ENV_FILE": str(tmp_path / "settings"),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    steps = (tmp_path / "steps").read_text().splitlines()
    question = ["new stop api mail-worker payment-worker", "new exec"]
    names = ("api", "payment-worker", "mail-worker")
    back = [" ".join(["start", *(f"tori-prod-{name}-1" for name in names)])]
    switch = ["old up api web", "old up mail-worker payment-worker"]
    if state in ("password notice", "deletion notice", "deletion"):
        assert result.returncode == 1
        assert "Not rolled back" in result.stderr
        assert active.read_text() == "new\nold\n"
        assert steps == question + back
    else:
        assert result.returncode == 0, result.stderr
        assert active.read_text() == "old\nnew\n"
        assert steps == (question if state != "same release" else []) + switch


@accessory
def test_an_ideographic_stop_in_a_guest_contact_is_a_dot(shop: Shop) -> None:
    mark = f"pii-{uuid4().hex[:24]}"
    owner = sign_in(visitor(uuid4().hex), email=f"{mark}@mail.example.test")
    [day] = test_abuse_limits.open_days(shop.stores[0], 1)
    booked = test_abuse_limits.book(
        visitor(uuid4().hex),
        shop.stores[0],
        test_abuse_limits.at(day, 0),
        f"{mark}@mail\u3002example\u3002test",
    )
    assert booked.status_code == 201, booked.text
    with Session(database_engine()) as db:
        user = db.scalars(select(User).where(User.email == owner)).one()
        assert UUID(booked.json()["id"]) in db.scalars(guest_visits(user)).all()


@accessory
def test_a_proof_in_the_older_spelling_opens_its_order_and_goes_with_the_account(
    shop: Shop,
) -> None:
    mark = f"pii-{uuid4().hex[:24]}"
    client, guest = visitor(uuid4().hex), visitor(uuid4().hex)
    email = sign_in(client, email=f"{mark}@example.test")
    old = f"{mark}@example\u3002test"
    order_id = test_account_data.place(guest, shop, mark, None)

    def queue_old(purpose: str, order_id: UUID | None = None) -> None:
        with Session(database_engine()) as db, db.begin():
            proof_id = queue_proof(db, purpose, email, order_id=order_id)
            db.flush()
            db.get_one(MailProof, proof_id).email = old

    queue_old("access", order_id)
    [link] = [message.link for message in mails(old)]
    token = link.partition("#token=")[2]
    opened = guest.post("/api/order-access/redeem", json={"token": token})
    assert opened.status_code == 200, opened.text
    with Session(database_engine()) as db, db.begin():
        close_without_capture(db, order_id)

    queue_old("verify")
    requested(client)
    [row] = [row for row in desk_pages(shop.admin) if row["email"] == email]
    done = shop.admin.post(f"{desk_url}/{row['id']}/confirm")
    assert done.status_code == 204, done.text
    assert traces(mark) == set()


@pytest.mark.parametrize("stored", ["now", "before the dots"])
@pytest.mark.parametrize("stops", [(".", "\u3002"), ("\u3002", ".")])
def test_deletion_leaves_the_proofs_of_an_account_in_another_spelling(
    shop: Shop, stops: tuple[str, str], stored: str
) -> None:
    """The dots migration keeps both accounts when two spellings were taken."""
    mark = f"pii-{uuid4().hex[:24]}"
    leaving, staying = (f"{mark}@example{stop}test" for stop in stops)
    with Session(database_engine()) as db:
        users = [User(email=email) for email in (leaving, staying)]
        db.add_all(users)
        db.flush()
        kept = users[1].id
        for user in users:
            # A sign-in with a provider asks for the address and names no account.
            for purpose, owner in (("reset", user.id), ("social_existing", None)):
                proof_id = queue_proof(db, purpose, user.email, user_id=owner)
                db.flush()
                if stored == "before the dots":
                    db.get_one(MailProof, proof_id).email = user.email
        erase(db, users[0], *lock_history(db, users[0]))
        db.flush()
        left = select(MailProof.user_id, MailProof.email).where(
            MailProof.email.contains(mark)
        )
        dots = f"{mark}@example.test"
        # Without an account a proof goes with the spelling it is stored in.
        assert {tuple(row) for row in db.execute(left)} == (
            {(kept, staying), (None, staying)}
            if stored == "before the dots" or staying == dots
            else {(kept, dots)}
        )
