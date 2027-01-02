import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_account_deletion import wait_until_blocking
from test_rewards import past_order

from tori.auth import session_cookie, token_hash
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    OrderAccessGrant,
    OrderClaim,
    Store,
    SupportThread,
    User,
)
from tori.models import Session as Login
from tori.order_access import grant_cookie
from tori.rates import local_time
from tori.support import require_bot_allowed

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ, reason="Disposable PostgreSQL required"
)
root = "/api/support/threads"
checkout_data = test_checkout.checkout_data
full_cap = test_checkout.full_cap
origin = "https://tori.test"


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])


def actor(role: str = "customer", index: int = 0) -> TestClient:
    token = uuid4().hex
    client = TestClient(
        app, base_url=origin, headers={"Origin": origin}, client=(token, 5000)
    )
    client.cookies.set(session_cookie, token)
    with Session(database_engine()) as db:
        stores = list(db.scalars(select(Store.id).order_by(Store.id)))
        user = User(
            email=token + "@example.test",
            role=role,
            store_id=stores[index] if role == "staff" else None,
        )
        db.add(user)
        db.flush()
        db.add(
            Login(
                token_hash=token_hash(token),
                user_id=user.id,
                role=role,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()
    return client


def message(body: str) -> dict[str, str]:
    return {"client_id": str(uuid4()), "body": body}


def test_assistant_replies_pause_when_support_claims_the_thread() -> None:
    owner, staff, stranger = actor(), actor("staff"), actor()
    created = owner.post(root, json=message("Help finding a bike"))
    assert created.status_code == 200, created.text
    thread_id = created.json()["id"]
    advice = {
        "intent": "recommend",
        "thread_id": thread_id,
        "locale": "en",
        "style": "city",
        "size": "M",
        "budget_vnd": 7000000,
    }
    assert owner.post("/api/chat", json=advice).status_code == 200
    assert stranger.post("/api/chat", json=advice).status_code == 404
    assert staff.post(f"{root}/{thread_id}/claim").status_code == 200
    for request in (
        advice,
        {"intent": "propose", "thread_id": thread_id, "sku": "unused", "quantity": 1},
    ):
        paused = owner.post("/api/chat", json=request)
        assert paused.status_code == 409
        assert paused.json()["detail"] == "bot_paused"
    assert (
        owner.post(
            "/api/chat",
            json={key: value for key, value in advice.items() if key != "thread_id"},
        ).status_code
        == 200
    )


def test_bot_guard_rechecks_closed_thread() -> None:
    owner = actor()
    created = owner.post(root, json=message("Help"))
    assert created.status_code == 200
    thread_id = UUID(created.json()["id"])
    with Session(database_engine()) as db, db.begin():
        thread = db.get(SupportThread, thread_id)
        assert thread is not None and thread.customer_id is not None
        assert not thread.closed
        assert owner.post(f"{root}/{thread_id}/close").status_code == 200
        with pytest.raises(HTTPException) as paused:
            require_bot_allowed(db, thread.customer_id, thread_id)
        assert (paused.value.status_code, paused.value.detail) == (409, "bot_paused")


def test_downgrade_refuses_support_data_but_allows_empty_tables() -> None:
    owner = actor()
    assert owner.post(root, json=message("Keep this conversation")).status_code == 200
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_support"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        connection.execute(text("DELETE FROM support_hours"))
        # A later revision hangs photos on the messages and is downgraded before.
        connection.execute(
            text(
                "ALTER TABLE return_photos DROP CONSTRAINT "
                "fk_return_photos_thread_id_message_seq_support_messages"
            )
        )
        with (
            pytest.raises(DBAPIError, match="Cannot discard support data"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()

        connection.execute(text("TRUNCATE support_messages, support_threads"))
        connection.execute(text("INSERT INTO support_hours VALUES (1, 1, '{}')"))
        with (
            pytest.raises(DBAPIError, match="Cannot discard support data"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()

        connection.execute(text("DELETE FROM support_hours"))
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()


def test_claimed_order_support(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None
) -> None:
    guest, sku, stores = checkout_data
    data = test_checkout.pay_request(
        guest,
        sku,
        2,
        discount_codes=[test_checkout.add_code(sku)],
        pickup_store_id=stores[0],
    )
    order = guest.post(
        "/api/orders",
        headers={"Origin": origin, "Idempotency-Key": "claimable"},
        json=data,
    ).json()
    assert order["state"] == "kept"
    order_id = UUID(order["order_id"])
    token = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        grant = OrderAccessGrant(
            token_hash=token_hash(token),
            order_id=order_id,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        db.add(grant)
    guest.cookies.set(grant_cookie, token)
    created = guest.post(
        root,
        headers=test_checkout.headers,
        json={**message("Help"), "order_id": str(order_id)},
    )
    thread = created.json()["id"]
    url = f"{root}/{thread}/messages"
    assert guest.get(root).json()["threads"][0]["preview"] is None
    owner, stranger = actor(), actor()
    assert owner.get(url).status_code == 404
    with Session(database_engine()) as db, db.begin():
        login = db.get(Login, token_hash(owner.cookies[session_cookie]))
        assert login is not None
        db.add(OrderClaim(order_id=order_id, user_id=login.user_id))
        db.delete(grant)
    assert [t["id"] for t in owner.get(root).json()["threads"]] == [thread]
    assert stranger.get(root).json()["threads"] == []
    assert stranger.get(url).status_code == 404
    assert stranger.post(url, json=message("Private")).status_code == 404
    assert owner.post(url, json=message("Follow-up")).status_code == 200
    assert [m["body"] for m in owner.get(url).json()["messages"]] == [
        "Help",
        "Follow-up",
    ]


def order_link(order_id: UUID, left: timedelta) -> TestClient:
    token = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        ends = datetime.now(UTC) + left
        db.add(
            OrderAccessGrant(
                token_hash=token_hash(token), order_id=order_id, expires_at=ends
            )
        )
    client = TestClient(
        app, base_url=origin, headers={"Origin": origin}, client=(token, 5000)
    )
    client.cookies.set(grant_cookie, token)
    return client


def test_the_links_of_one_order_share_its_chats_until_they_expire(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    order_id = test_checkout.create_paid_split_delivery(buyer, sku, stores)
    hour = timedelta(hours=1)
    links = [order_link(order_id, hour) for _ in range(2)]
    order = {"order_id": str(order_id)}
    opened = [
        links[0].post(root, json={**message(text), **order}) for text in ("One", "Two")
    ]
    assert [answer.status_code for answer in opened] == [200, 200]
    url = f"{root}/{opened[0].json()['id']}/messages"
    assert links[1].get(url).json()["messages"][0]["body"] == "One"

    with Session(database_engine()) as db, db.begin():
        someone = User(email=f"{uuid4().hex}@example.test")
        db.add(someone)
        db.flush()
        user_id = someone.id
    foreign = order_link(past_order(user_id), hour)
    assert foreign.get(root).json()["threads"] == []
    assert foreign.get(url).status_code == 404
    assert foreign.post(url, json=message("Hello?")).status_code == 404

    # Each link has its own row, so only the lock of the order keeps the third apart.
    with ThreadPoolExecutor(2) as pool:
        with Session(database_engine()) as db, db.begin():
            key = func.hashtext(str(order_id))
            db.execute(select(func.pg_advisory_xact_lock(15022, key)))
            thirds = [
                pool.submit(link.post, root, json={**message("Three"), **order})
                for link in links
            ]
            wait_until_blocking(db, 2)
        codes = sorted(third.result(timeout=20).status_code for third in thirds)
    assert codes == [200, 409]

    # The chats of one order leave room for those of every other guest.
    own = foreign.post(
        root,
        json=message("Mine") | {"order_id": str(foreign.get(root).json()["order_id"])},
    )
    assert own.status_code == 200, own.text

    late = order_link(order_id, -hour)
    assert late.get(root).status_code == 401
    assert late.get(url).status_code == 401
    assert late.post(url, json=message("Still me")).status_code == 401
    links[0].post(f"{url.removesuffix('/messages')}/close")
    # Nobody waits in a closed chat, so nobody can take it.
    claimed = actor("staff").post(f"{url.removesuffix('/messages')}/claim")
    assert claimed.status_code == 409


def test_only_the_stores_of_a_guest_order_read_its_chat(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    placed = buyer.post(
        "/api/orders",
        headers={"Origin": origin, "Idempotency-Key": "chat"},
        json=test_checkout.pay_request(
            buyer,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=test_checkout.pickup_slot(stores[0]),
        ),
    )
    order_id = UUID(placed.json()["order_id"])
    other_store = stores[1]
    guest = order_link(order_id, timedelta(hours=1))
    body = {**message("Private"), "order_id": str(order_id)}
    thread = guest.post(root, json=body).json()["id"]
    with actor() as customer:
        general = customer.post(root, json=message("Hello")).json()["id"]
    path = f"{root}/{thread}"

    def listed(client: TestClient) -> set[str]:
        return {row["id"] for row in client.get(root).json()["threads"]}

    def move(client: TestClient, store: int) -> None:
        with Session(database_engine()) as db, db.begin():
            login = db.get_one(Login, token_hash(client.cookies[session_cookie]))
            db.get_one(User, login.user_id).store_id = store
            db.flush()
            # The move ends every sign-in, so this is the next one.
            token = uuid4().hex
            db.add(
                Login(
                    token_hash=token_hash(token),
                    user_id=login.user_id,
                    role="staff",
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        client.cookies.set(session_cookie, token)

    staff, outsider, admin = actor("staff"), actor("staff"), actor("admin")
    move(staff, stores[0])
    move(outsider, other_store)
    shown = listed(outsider)
    assert thread not in shown and general in shown
    assert outsider.post(f"{path}/claim").status_code == 404
    assert outsider.get(f"{path}/messages").status_code == 404
    assert {thread, general} <= listed(staff) & listed(admin)
    assert outsider.post(f"{root}/{general}/claim").status_code == 200

    assert staff.post(f"{path}/claim").status_code == 200
    assert staff.get(f"{path}/messages").status_code == 200
    # Whoever moves to another store leaves the chat to those who can read it.
    move(staff, other_store)
    assert thread not in listed(staff)
    assert staff.get(f"{path}/messages").status_code == 404
    assert staff.get(f"{path}/photos/{uuid4()}").status_code == 404
    for action in ("close", "release"):
        assert staff.post(f"{path}/{action}").status_code == 404
    assert staff.post(f"{path}/messages", json=message("Hi")).status_code == 404
    assert thread in listed(admin)
    assert admin.post(f"{path}/claim").status_code == 200


def test_two_administrators_cannot_overwrite_each_others_hours() -> None:
    admins = [actor("admin"), actor("admin")]
    hours = "/api/support/hours"
    current = admins[0].get(hours).json()
    with ThreadPoolExecutor(2) as pool:
        with Session(database_engine()) as db, db.begin():
            db.execute(select(func.pg_advisory_xact_lock(15022, 0)))
            edits = [pool.submit(one.put, hours, json=current) for one in admins]
            wait_until_blocking(db, 2)
        codes = sorted(edit.result(timeout=20).status_code for edit in edits)
    assert codes == [200, 409]
    assert admins[0].get(hours).json()["revision"] == current["revision"] + 1


def test_private_reconnect() -> None:
    owner, other = actor(), actor()
    first = message("Hello")
    created = owner.post(root, json=first)
    assert created.status_code == 200
    assert created.headers["cache-control"] == "no-store"
    thread = created.json()["id"]
    assert owner.post(root, json=first).json()["id"] == thread
    assert owner.post(root, json={**first, "body": "changed"}).status_code == 409
    third = actor()
    assert third.post(root, json=first).json()["id"] != thread
    url = f"{root}/{thread}/messages"
    second = message("Help")
    for _ in range(2):
        assert owner.post(url, json=second).status_code == 200
    assert owner.post(url, json={**second, "body": "changed"}).status_code == 409
    assert [
        (m["seq"], m["body"]) for m in owner.get(url + "?after=1").json()["messages"]
    ] == [(2, "Help")]
    assert other.get(root).json()["threads"] == []
    assert other.get(url).status_code == 404
    assert other.post(url, json=second).status_code == 404
    assert other.post(f"{root}/{thread}/close").status_code == 404
    assert other.post(f"{root}/{thread}/claim").status_code == 403
    assert (
        owner.post(
            url, json=second, headers={"origin": "https://other.test"}
        ).status_code
        == 403
    )


def test_shared_claim() -> None:
    owner, a, b, admin = actor(), actor("staff"), actor("staff", 1), actor("admin")
    tid = owner.post(root, json=message("Help")).json()["id"]
    path = f"{root}/{tid}"
    url = path + "/messages"
    with Session(database_engine()) as db:
        uid = db.scalar(
            select(User.id).where(
                User.email == owner.cookies[session_cookie] + "@example.test"
            )
        )
        assert uid
        require_bot_allowed(db, uid, UUID(tid))
        with pytest.raises(HTTPException) as foreign:
            require_bot_allowed(db, uuid4(), UUID(tid))
        assert foreign.value.status_code == 404
    for staff in (a, b, admin):
        waiting = next(t for t in staff.get(root).json()["threads"] if t["id"] == tid)
        assert waiting["preview"] == "Help"
        assert staff.post(root, json=message("Hi")).status_code == 403
        assert staff.get(url).status_code == 404
        assert staff.post(url, json=message("Hi")).status_code == 404
    barrier = Barrier(2)

    def claim(client: TestClient) -> int:
        barrier.wait()
        return int(client.post(path + "/claim").status_code)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(claim, [a, b]))
    assert sorted(results) == [200, 409]
    winner, loser = (a, b) if results[0] == 200 else (b, a)
    assert winner.post(url, json=message("Reply")).status_code == 200
    assert loser.get(url).status_code == 404
    assert loser.post(url, json=message("No")).status_code == 404
    assert loser.post(path + "/close").status_code == 404
    assert loser.post(path + "/release").status_code == 404
    assert owner.post(path + "/release").status_code == 403
    assert owner.get(url + "?after=1").json()["messages"][0]["staff"]
    with Session(database_engine()) as db:
        with pytest.raises(HTTPException) as paused:
            require_bot_allowed(db, uid, UUID(tid))
        assert paused.value.status_code == 409
    released = winner.post(path + "/release")
    assert released.status_code == 200 and not released.json()["assigned"]
    assert winner.get(url).status_code == 404
    assert winner.post(path + "/claim").status_code == 200
    with Session(database_engine()) as db, db.begin():
        user = db.scalar(
            select(User).where(
                User.email == winner.cookies[session_cookie] + "@example.test"
            )
        )
        assert user
        user.role = "customer"
        user.store_id = None
    assert winner.get(url).status_code == 401
    assert winner.post(url, json=message("No")).status_code == 401
    assert not owner.get(url).json()["thread"]["assigned"]
    assert admin.post(path + "/claim").status_code == 200
    assert admin.post(path + "/close").status_code == 200
    with Session(database_engine()) as db:
        events = db.execute(
            select(AdminAuditEvent.action, AdminAuditEvent.subject_id).where(
                AdminAuditEvent.subject_id == path.rsplit("/", 1)[1]
            )
        ).all()
    actions = {action for action, _ in events}
    assert actions >= {
        "support.claim",
        "support.release",
        "support.close",
        "support.reply",
    }
    assert owner.post(url, json=message("Later")).status_code == 409
    assert loser.post(path + "/claim").status_code == 409


def test_hours_and_queue() -> None:
    owner, admin = actor(), actor("admin")
    hours = "/api/support/hours"
    for user in (actor("staff"), actor("staff", 1), owner):
        assert user.get(hours).status_code == 403
    current = admin.get(hours).json()
    today = datetime.now(local_time).date()

    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    shift = {"start": "09:00", "end": "17:00"}
    updated = {
        **current,
        "week": [shift] * 7,
        "holidays": {
            day(0): None,
            day(1): None,
            day(2): {"start": "10:00", "end": "13:00"},
        },
    }
    assert owner.put(hours, json=updated).status_code == 403
    assert actor("staff").put(hours, json=updated).status_code == 403
    assert (
        admin.put(
            hours, json={**updated, "week": [{"start": "18:00", "end": "12:00"}] * 7}
        ).status_code
        == 422
    )
    assert admin.put(hours, json=updated).status_code == 200
    assert admin.put(hours, json=updated).status_code == 409
    first = owner.post(root, json=message("Hello")).json()["id"]
    second = owner.post(root, json=message("More")).json()["id"]
    state = owner.get(root).json()
    assert not state["open"]
    assert state["next_open"] == day(2) + "T10:00:00+07:00"
    assert state["threads"][1]["position"] == state["threads"][0]["position"] + 1
    assert owner.post(f"{root}/{first}/close").status_code == 200
    assert owner.get(root).json()["threads"][1]["id"] == second
    assert (
        owner.get(root).json()["threads"][1]["position"]
        == state["threads"][0]["position"]
    )


def test_simultaneous_retries_and_inactive_claimant() -> None:
    owner, staff, other = actor(), actor("staff"), actor("staff", 1)
    data = message("One question")
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: owner.post(root, json=data), range(2)))
    tid = responses[0].json()["id"]
    assert responses[1].json()["id"] == tid
    path = f"{root}/{tid}"
    assert staff.post(path + "/claim").status_code == 200
    with ThreadPoolExecutor(2) as pool:
        sent = list(
            pool.map(
                lambda client: client.post(path + "/messages", json=message("Ok")),
                [owner, staff],
            )
        )
    assert all(r.status_code == 200 for r in sent)
    assert [m["seq"] for m in owner.get(path + "/messages").json()["messages"]] == [
        1,
        2,
        3,
    ]
    with Session(database_engine()) as db, db.begin():
        user = db.scalar(
            select(User).where(
                User.email == staff.cookies[session_cookie] + "@example.test"
            )
        )
        assert user
        user.active = False
    assert staff.get(root).status_code == 401
    assert staff.post(path + "/close").status_code == 401
    assert other.post(path + "/claim").status_code == 200


def test_customer_holds_three_open_threads() -> None:
    with actor() as customer:
        threads = []
        for number in range(3):
            first = message(f"Question {number}")
            started = customer.post(root, json=first)
            assert started.status_code == 200
            threads.append(started.json()["id"])
        # A repeated send is the same thread, not a fourth one.
        assert customer.post(root, json=first).json()["id"] == threads[-1]
        refused = customer.post(root, json=message("One more"))
        assert refused.status_code == 409
        assert refused.json()["detail"] == "too_many_threads"
        assert customer.post(f"{root}/{threads[0]}/close").status_code == 200
        assert customer.post(root, json=message("One more")).status_code == 200


def test_customer_sends_thirty_messages_in_ten_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC).replace(minute=5)
    monkeypatch.setattr("tori.support.database_time", lambda db: now)
    with actor() as customer, actor("staff") as staff:
        thread = customer.post(root, json=message("Hello")).json()["id"]
        url = f"{root}/{thread}/messages"
        for number in range(29):
            last = message(f"Line {number}")
            assert customer.post(url, json=last).status_code == 200
        refused = customer.post(url, json=message("Too much"))
        assert refused.status_code == 429
        assert refused.json()["detail"] == "too_many_messages"
        assert refused.headers["retry-after"] == "600"
        assert customer.post(url, json=last).status_code == 200
        assert staff.post(f"{root}/{thread}/claim").status_code == 200
        for number in range(31):
            answer = staff.post(url, json=message(f"Answer {number}"))
            assert answer.status_code == 200
        now += timedelta(minutes=10)
        assert customer.post(url, json=message("Later")).status_code == 200


def test_inbox_is_bounded_and_reads_in_a_fixed_number_of_queries() -> None:
    engine = database_engine()
    with actor("staff") as staff, actor() as customer:
        mine = customer.post(root, json=message("Mine")).json()["id"]
        assert staff.post(f"{root}/{mine}/claim").status_code == 200
        with Session(engine) as db, db.begin():
            owner = db.get_one(SupportThread, UUID(mine)).customer_id
            db.add_all(
                SupportThread(customer_id=owner, first_id=uuid4()) for _ in range(60)
            )
        statements: list[str] = []

        def count(*args: object) -> None:
            statements.append(str(args[2]))

        event.listen(engine, "before_cursor_execute", count)
        try:
            shown = staff.get(root).json()["threads"]
            staff_queries = len(statements)
            own = customer.get(root).json()["threads"]
        finally:
            event.remove(engine, "before_cursor_execute", count)
        waiting = [row for row in shown if row["position"] is not None]
        assert [row["position"] for row in waiting] == list(range(1, 51))
        assert mine in [row["id"] for row in shown if row["assigned"]]
        assert len(own) == 50
        assert own == sorted(own, key=lambda row: str(row["created_at"]))
        # One of them looks at the session again once the account is read.
        # Two looks at the session, its last use, and one read for all previews: none per row.
        assert staff_queries <= 8 and len(statements) - staff_queries <= 7
        with Session(engine) as db, db.begin():
            db.execute(
                update(SupportThread)
                .where(SupportThread.customer_id == owner)
                .values(closed=True)
            )
