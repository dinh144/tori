import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session
from test_cash import sign_in
from test_checkout import (
    audit_actions,
    audit_mark,
    checkout_data,
    headers,
    origin,
    staff_login,
)

from tori.account_mail import FakeMailtrap, MailMessage, deliver_mail
from tori.db import database_engine
from tori.demo import seed_rides
from tori.main import app
from tori.models import (
    GroupRide,
    LoginLimit,
    OutboxJob,
    RideSignup,
    Store,
)
from tori.models import Session as LoginSession
from tori.rates import database_time, local_time

__all__ = ["checkout_data"]
pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
Data = tuple[TestClient, str, list[int]]


@pytest.fixture(autouse=True)
def fresh(checkout_data: Data) -> Iterator[None]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    yield


def browser() -> TestClient:
    return TestClient(app, base_url=origin)


@pytest.fixture
def stores(checkout_data: Data) -> list[int]:
    return checkout_data[2]


@pytest.fixture
def admin(checkout_data: Data) -> TestClient:
    client = browser()
    staff_login(client, None)
    return client


def soon(**later: int) -> str:
    when = datetime.now(local_time) + timedelta(**(later or {"days": 3}))
    return when.replace(second=0, microsecond=0).isoformat()


def body(store: int, **extra: object) -> dict[str, Any]:
    return {
        "store_id": store,
        "name_vi": "Vòng hồ sáng Chủ nhật",
        "name_en": "Sunday lake loop",
        "about_vi": "Đạp chậm quanh hồ.",
        "about_en": "An easy loop around the lake.",
        "starts_at": soon(),
        "minutes": 90,
        "km": 20,
        "level": "easy",
        "places": 5,
        **extra,
    }


def create(client: TestClient, store: int, **extra: object) -> dict[str, Any]:
    made = client.post("/api/staff/rides", headers=headers, json=body(store, **extra))
    assert made.status_code == 201, made.text
    return {**made.json(), "revision": 1}


def change(client: TestClient, ride: dict[str, Any], **extra: object) -> Any:
    sent = {key: ride[key] for key in body(0)} | {"revision": ride["revision"]}
    return client.patch(
        f"/api/staff/rides/{ride['id']}", headers=headers, json=sent | extra
    )


def cancel(client: TestClient, ride: dict[str, Any], reason: str = "Bão") -> Any:
    return client.post(
        f"/api/staff/rides/{ride['id']}/cancel",
        headers=headers,
        json={"revision": ride["revision"], "reason": reason},
    )


def join(client: TestClient, ride: str) -> Any:
    return client.put(f"/api/rides/{ride}/signup", headers=headers)


def leave(client: TestClient, ride: str) -> Any:
    return client.delete(f"/api/rides/{ride}/signup", headers=headers)


def public(ride: str) -> dict[str, Any] | None:
    listed = browser().get("/api/rides").json()
    return next((one for one in listed if one["id"] == ride), None)


def rider() -> tuple[TestClient, str]:
    client = browser()
    return client, sign_in(client)


def mails(ride: str) -> list[MailMessage]:
    """What the worker sends for this ride now."""
    with Session(database_engine()) as db, db.begin():
        later = database_time(db) + timedelta(days=1)
        db.execute(
            update(OutboxJob)
            .where(
                ~(OutboxJob.payload["ride_id"].astext == ride)
                | OutboxJob.payload["ride_id"].is_(None)
            )
            .values(next_run_at=later)
        )
    mailtrap = FakeMailtrap()
    while deliver_mail(database_engine(), mailtrap):
        pass
    return mailtrap.messages


def wait_until_waiting(requests: int) -> None:
    """The second waits behind the first, not behind the test, so count who waits."""
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    with database_engine().connect() as watcher:
        for _ in range(200):
            if watcher.scalars(waiting).one() >= requests:
                return
            watcher.rollback()
            time.sleep(0.05)
    pytest.fail("The requests did not wait for the ride")


def start(ride: str) -> None:
    with Session(database_engine()) as db, db.begin():
        row = db.get_one(GroupRide, UUID(ride))
        row.starts_at = database_time(db) - timedelta(minutes=1)


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def test_a_customer_signs_up_once_and_cancels(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])["id"]
    client, email = rider()
    assert browser().get("/api/me/rides").json() is None
    assert join(browser(), ride).status_code == 401
    assert client.put(f"/api/rides/{ride}/signup").status_code == 403
    for _ in range(2):
        assert join(client, ride).status_code == 204
    shown = public(ride)
    assert shown is not None and (shown["places"], shown["left"]) == (5, 4)
    assert email not in browser().get("/api/rides").text
    assert [one["id"] for one in client.get("/api/me/rides").json()["rides"]] == [ride]
    for _ in range(2):
        assert leave(client, ride).status_code == 204
    shown = public(ride)
    assert shown is not None and shown["left"] == 5
    assert client.get("/api/me/rides").json()["rides"] == []


def test_signing_up_needs_a_verified_email(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])["id"]
    client = browser()
    sign_in(client, verified=False)
    assert code(join(client, ride)) == "email_unverified"
    assert client.get("/api/me/rides").json()["verified"] is False


def test_a_full_ride_takes_no_more(admin: TestClient, stores: list[int]) -> None:
    ride = create(admin, stores[0], places=1)["id"]
    first, _ = rider()
    second, _ = rider()
    assert join(first, ride).status_code == 204
    assert code(join(second, ride)) == "ride_full"
    assert join(first, ride).status_code == 204


def test_two_at_the_same_moment_do_not_take_the_last_place_twice(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0], places=1)["id"]
    clients = [rider()[0] for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        with Session(database_engine()) as db, db.begin():
            db.get_one(GroupRide, UUID(ride), with_for_update=True)
            answers = [pool.submit(join, client, ride) for client in clients]
            wait_until_waiting(2)
        done = sorted(answer.result(timeout=20).status_code for answer in answers)
    assert done == [204, 409]
    with Session(database_engine()) as db:
        rows = select(RideSignup).where(RideSignup.ride_id == UUID(ride))
        assert len(db.scalars(rows).all()) == 1


def test_nobody_creates_joins_or_changes_a_ride_of_the_past(
    admin: TestClient, stores: list[int]
) -> None:
    past = admin.post(
        "/api/staff/rides",
        headers=headers,
        json=body(stores[0], starts_at=soon(minutes=-5)),
    )
    assert code(past) == "ride_in_past"
    ride = create(admin, stores[0])
    client, _ = rider()
    other, _ = rider()
    assert join(client, ride["id"]).status_code == 204
    assert code(change(admin, ride, starts_at=soon(minutes=-5))) == "ride_in_past"
    start(ride["id"])
    assert public(ride["id"]) is None
    assert code(join(other, ride["id"])) == "ride_started"
    assert code(leave(client, ride["id"])) == "ride_started"
    assert code(change(admin, ride)) == "ride_started"
    assert code(cancel(admin, ride)) == "ride_started"


def test_store_staff_handle_only_their_store(stores: list[int]) -> None:
    near, far = browser(), browser()
    staff_login(near, stores[0])
    staff_login(far, stores[1])
    ride = create(near, stores[0])
    assert (
        far.post("/api/staff/rides", headers=headers, json=body(stores[0])).status_code
        == 404
    )
    assert change(far, ride).status_code == 404
    assert change(near, ride, store_id=stores[1]).status_code == 404
    assert cancel(far, ride).status_code == 404
    assert ride["id"] not in far.get("/api/staff/rides").text
    customer, _ = rider()
    for client in (customer, browser()):
        assert client.get("/api/staff/rides").status_code == 403
        assert cancel(client, ride).status_code == 403


def test_places_never_go_below_the_people_and_old_pages_lose(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])
    emails = []
    for _ in range(2):
        client, email = rider()
        join(client, ride["id"])
        emails.append(email)
    assert code(change(admin, ride, places=1)) == "places_below_signups"
    assert change(admin, ride, places=2).status_code == 204
    assert code(change(admin, ride, places=9)) == "ride_changed"
    assert code(cancel(admin, ride)) == "ride_changed"
    listed = admin.get("/api/staff/rides").json()
    [row] = [one for one in listed if one["id"] == ride["id"]]
    assert sorted(row["people"]) == sorted(emails)
    assert row["places"] == 2 and row["left"] == 0


def test_a_new_time_and_a_cancel_reach_the_people_in_both_languages(
    admin: TestClient, stores: list[int]
) -> None:
    mark = audit_mark()
    ride = create(admin, stores[0])
    client, email = rider()
    gone, _ = rider()
    join(client, ride["id"])
    join(gone, ride["id"])
    leave(gone, ride["id"])

    # Words alone tell nobody.
    assert change(admin, ride, name_vi="Vòng hồ").status_code == 204
    assert mails(ride["id"]) == []
    ride["revision"] += 1
    assert change(admin, ride, store_id=stores[1]).status_code == 204
    [moved] = mails(ride["id"])
    assert moved.recipient == email and moved.link == f"{origin}/rides"
    with Session(database_engine()) as db:
        store = db.get_one(Store, stores[1])
        assert store.name_vi in moved.body and store.name_en in moved.body

    ride = ride | {"revision": ride["revision"] + 1, "store_id": stores[1]}
    assert cancel(admin, ride, " ").status_code == 422
    assert cancel(admin, ride, "Trời bão").status_code == 204
    [told] = mails(ride["id"])
    assert told.subject == "Đã hủy chuyến đạp xe chung / Group ride cancelled"
    assert told.body.count("Trời bão") == 1
    assert "cancel your signup" not in told.body
    assert "Starting point" in moved.body and "Departure" in moved.body
    assert public(ride["id"]) is None
    assert "Trời bão" not in browser().get("/api/rides").text
    [mine] = client.get("/api/me/rides").json()["rides"]
    assert (mine["cancelled"], mine["reason"]) == (True, "Trời bão")
    assert code(join(client, ride["id"])) == "ride_cancelled"
    assert code(cancel(admin, ride | {"revision": 4})) == "ride_cancelled"
    assert audit_actions(mark) == {"ride.create", "ride.change", "ride.cancel"}
    log = admin.get("/api/admin/audit", params={"action": "ride.cancel"}).json()
    entry = next(one for one in log["entries"] if one["subject_id"] == ride["id"])
    assert entry["reason"] == "Trời bão"
    assert email not in str(log)


def test_unsent_changes_make_one_mail_and_the_inbox_cap_holds(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])
    client, _ = rider()
    join(client, ride["id"])
    for day in (4, 5, 6, 7, 8):
        assert change(admin, ride, starts_at=soon(days=day)).status_code == 204
        ride["revision"] += 1
    [one] = mails(ride["id"])
    assert f"{datetime.now(local_time) + timedelta(days=8):%d/%m/%Y}" in one.body
    sent = 1
    for day in (9, 10, 11, 12):
        change(admin, ride, starts_at=soon(days=day))
        ride["revision"] += 1
        sent += len(mails(ride["id"]))
    assert sent == 3
    # Changes never use up the mail that says it is off.
    assert cancel(admin, ride).status_code == 204
    assert len(mails(ride["id"])) == 1


@pytest.mark.parametrize("ended", ["failed", "leased"])
def test_a_change_that_failed_never_repeats_the_cancellation(
    admin: TestClient, stores: list[int], ended: str
) -> None:
    ride = create(admin, stores[0])
    client, _ = rider()
    join(client, ride["id"])
    assert change(admin, ride, starts_at=soon(days=9)).status_code == 204
    ride["revision"] += 1
    with Session(database_engine()) as db, db.begin():
        job = db.scalars(
            select(OutboxJob).where(OutboxJob.payload["ride_id"].astext == ride["id"])
        ).one()
        key = job.operation_key
        job.status, job.lease_generation = ended, 1
        job.payload = {**job.payload, "unsent_through": 1}
        if ended == "leased":
            job.lease_until = database_time(db) + timedelta(minutes=1)
    assert cancel(admin, ride).status_code == 204
    assert len(mails(ride["id"])) == 1
    if ended == "failed":
        rows = admin.get("/api/admin/mail-failures").json()["rows"]
        assert [row["can_retry"] for row in rows if row["key"] == key] == [False]
        retry = {"key": key, "attempts": 1}
        answer = admin.post(
            "/api/admin/mail-failures/retry", headers=headers, json=retry
        )
        assert answer.status_code == 409
    with Session(database_engine()) as db, db.begin():
        db.get_one(OutboxJob, key).status = "pending"
    assert mails(ride["id"]) == []


def test_a_cancellation_is_sent_while_an_older_change_waits_to_be_retried(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])
    client, _ = rider()
    join(client, ride["id"])
    assert change(admin, ride, starts_at=soon(days=8)).status_code == 204
    ride["revision"] += 1
    with Session(database_engine()) as db, db.begin():
        job = db.scalars(
            select(OutboxJob).where(OutboxJob.payload["ride_id"].astext == ride["id"])
        ).one()
        key = job.operation_key
        job.status, job.lease_generation = "leased", 1
        job.lease_until = database_time(db) + timedelta(minutes=1)
    assert change(admin, ride, starts_at=soon(days=9)).status_code == 204
    ride["revision"] += 1
    with Session(database_engine()) as db, db.begin():
        job = db.get_one(OutboxJob, key)
        job.status, job.lease_until = "pending", None
        job.next_run_at = database_time(db) + timedelta(hours=1)
    assert len(mails(ride["id"])) == 1
    assert cancel(admin, ride).status_code == 204
    [off] = mails(ride["id"])
    assert "Group ride cancelled" in off.subject


def test_a_signup_is_in_the_data_file_and_goes_with_the_account(
    admin: TestClient, stores: list[int]
) -> None:
    ride = create(admin, stores[0])["id"]
    client, email = rider()
    join(client, ride)
    [mine] = client.post("/api/me/export", headers=headers).json()["rides"]
    assert mine["name"] == "Vòng hồ sáng Chủ nhật"
    assert client.post("/api/me/deletion", headers=headers).status_code == 200
    asked = next(
        one
        for one in admin.get("/api/admin/account-deletions").json()
        if one["email"] == email
    )
    gone = admin.post(
        f"/api/admin/account-deletions/{asked['id']}/confirm", headers=headers
    )
    assert gone.status_code == 204, gone.text
    shown = public(ride)
    assert shown is not None and shown["left"] == 5


def test_loading_the_demo_twice_adds_the_rides_once(checkout_data: Data) -> None:
    with Session(database_engine()) as db, db.begin():
        stores = {
            store.code: store.id
            for store in db.scalars(
                select(Store).where(Store.code.in_(("hanoi", "hcmc")))
            )
        }
        db.execute(delete(GroupRide).where(GroupRide.places == 12))
        assert seed_rides(db, stores) == 3
        assert seed_rides(db, stores) == 0
        assert all(
            one.starts_at > database_time(db)
            for one in db.scalars(select(GroupRide).where(GroupRide.places == 12))
        )
        db.execute(delete(GroupRide).where(GroupRide.places == 12))


def test_an_ended_session_sees_the_page_of_a_guest(checkout_data: Data) -> None:
    client, _ = rider()
    assert client.get("/api/me/rides").json() == {"verified": True, "rides": []}
    with Session(database_engine()) as db, db.begin():
        db.execute(update(LoginSession).values(expires_at=database_time(db)))
    ended = client.get("/api/me/rides")
    assert (ended.status_code, ended.json()) == (200, None)
