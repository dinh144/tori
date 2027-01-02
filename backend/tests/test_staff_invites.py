"""An administrator invites staff by a one-time link, and locks their accounts."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_abuse_limits import visitor
from test_account_deletion import traces, wait_until_blocking
from test_admin import origin, pytestmark, workspace

from tori.account_mail import FakeMailtrap, deliver_mail
from tori.auth import passwords
from tori.db import database_engine
from tori.models import (
    AccountDeletion,
    AdminAuditEvent,
    DeskRoleChange,
    LoginLimit,
    MailProof,
    MailProofToken,
    OutboxJob,
    Store,
    User,
)
from tori.models import Session as LoginSession

__all__ = ["pytestmark", "workspace"]
invites = "/api/admin/staff-invites"
password = "a-long-test-password"
stored = passwords.hash(password)
invalid = {"detail": {"code": "invalid_mail_proof"}}
type Shop = tuple[TestClient, int]


def address() -> str:
    return f"{uuid4().hex}@example.test"


def account(role: str = "customer", store: int | None = None) -> tuple[str, UUID]:
    email = address()
    with Session(database_engine()) as db, db.begin():
        user = User(email=email, password_hash=stored, role=role, store_id=store)
        db.add(user)
        db.flush()
        return email, user.id


def sign_in(email: str) -> TestClient:
    client = visitor(uuid4().hex)
    answer = client.post("/api/auth/login", json={"email": email, "password": password})
    assert answer.status_code == 200
    return client


@pytest.fixture
def shop(workspace: tuple[str, str, str]) -> Iterator[Shop]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
        store = db.scalars(select(Store.id).where(Store.code == "hanoi")).one()
    yield sign_in(account("admin")[0]), store


def invite(shop: Shop, email: str, role: str = "staff") -> str:
    admin, store = shop
    body = {
        "email": email,
        "role": role,
        "store_id": store if role == "staff" else None,
        "reason": "New colleague",
    }
    answer = admin.post(invites, json=body)
    assert answer.status_code == 201
    assert answer.headers["cache-control"] == "no-store"
    link = str(answer.json()["link"])
    assert link.startswith(f"{origin}/account/staff-invite#token=")
    return link.partition("#token=")[2]


def join(token: str, client: TestClient | None = None) -> Response:
    if client is not None:
        return client.post("/api/auth/staff-invite/join", json={"token": token})
    return visitor(uuid4().hex).post(
        "/api/auth/staff-invite/new", json={"token": token, "password": password}
    )


def standing(email: str) -> tuple[str, int | None, bool] | None:
    with Session(database_engine()) as db:
        row = db.scalar(select(User).where(User.email == email))
        return (row.role, row.store_id, row.active) if row else None


def lock(admin: TestClient, user_id: UUID, locked: bool = True) -> Response:
    return admin.put(
        f"/api/admin/users/{user_id}/lock",
        json={"locked": locked, "reason": "Left the shop"},
    )


def change_role(
    admin: TestClient,
    user_id: UUID,
    previous: tuple[str, int | None],
    role: str,
    store: int | None = None,
) -> Response:
    return admin.put(
        f"/api/admin/users/{user_id}/role",
        json={
            "role": role,
            "store_id": store,
            "previous_role": previous[0],
            "previous_store_id": previous[1],
            "reason": "Other work",
        },
    )


def code(answer: Response) -> tuple[int, str]:
    return answer.status_code, answer.json()["detail"]["code"]


def test_only_an_administrator_invites_and_locks(shop: Shop) -> None:
    _, store = shop
    _, target = account("staff", store)
    body = {"email": address(), "role": "staff", "store_id": store, "reason": "x"}
    for role, own_store in (("staff", store), ("customer", None)):
        client = sign_in(account(role, own_store)[0])
        for answer in (
            client.get(invites),
            client.post(invites, json=body),
            client.post(f"{invites}/{uuid4()}/withdraw"),
            lock(client, target),
        ):
            assert code(answer) == (403, "staff_access_required")
    assert code(lock(visitor(uuid4().hex), target))[0] in (401, 403)


def test_an_invitation_works_once_and_gives_role_and_store(shop: Shop) -> None:
    admin, store = shop
    email = address()
    token = invite(shop, email)
    [entry] = [row for row in admin.get(invites).json() if row["email"] == email]
    assert (entry["role"], entry["store_id"]) == ("staff", store)
    assert token not in str(entry) and traces(token) == set()
    assert join(token).status_code == 204
    assert standing(email) == ("staff", store, True)
    assert (join(token).status_code, join(token).json()) == (400, invalid)
    # Whoever tried it on a browser that is signed in stays signed in there.
    second = invite(shop, address(), "admin")
    answer = admin.post(
        "/api/auth/staff-invite/new", json={"token": second, "password": password}
    )
    assert answer.status_code == 204 and "set-cookie" not in answer.headers
    assert admin.get("/api/me").json()["role"] == "admin"
    staff = sign_in(email)
    assert [row["id"] for row in staff.get("/api/admin/desk-stores").json()] == [store]
    other = store + 1 if store == 1 else store - 1
    assert staff.get(f"/api/admin/stock/{other}").status_code == 404
    log = admin.get("/api/admin/audit").json()["entries"]
    happened = [row for row in log if row["action"] == "staff.join"]
    assert happened[0]["reason"] == "New colleague"
    assert any(row["person_email"] == email for row in log)
    with Session(database_engine()) as db:
        for event in db.scalars(select(AdminAuditEvent)):
            assert email not in str((event.target, event.changes, event.details))


def test_ended_links_open_nothing(shop: Shop) -> None:
    admin, _ = shop
    email = address()
    older, newer = invite(shop, email), invite(shop, email)
    assert join(older).json() == invalid
    [entry] = [row for row in admin.get(invites).json() if row["email"] == email]
    withdrawn = f"{invites}/{entry['id']}/withdraw"
    assert admin.post(withdrawn).status_code == 204
    assert admin.post(withdrawn).status_code == 404
    log = admin.get("/api/admin/audit").json()["entries"]
    made = [row for row in log if row["subject_id"] == entry["id"]]
    assert [row["action"] for row in made] == ["staff.withdraw", "staff.invite"]
    for row in made:
        assert row["changes"]["role"] == ["staff"] and row["store_id"] == shop[1]
        assert row["changes"]["store"][0]["vi"]
        assert row["person_email"] == entry["email"]
        assert "token" not in str(row)
    assert join(newer).json() == invalid
    late = invite(shop, email)
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(MailProof)
            .where(MailProof.email == email)
            .values(expires_at=func.now())
        )
    assert join(late).json() == invalid
    short = visitor(uuid4().hex).post(
        "/api/auth/staff-invite/new",
        json={"token": invite(shop, email), "password": "too-short"},
    )
    assert short.status_code == 422
    assert standing(email) is None


def test_an_account_gets_the_role_only_from_its_signed_in_owner(shop: Shop) -> None:
    _, store = shop
    email, _ = account()
    token = invite(shop, email)
    # A stolen link sets no password here, and its answer names no account.
    assert (join(token).status_code, join(token).json()) == (400, invalid)
    assert code(join(token, visitor(uuid4().hex)))[0] == 401
    assert join(token, sign_in(account()[0])).json() == invalid
    assert standing(email) == ("customer", None, True)
    owner, elsewhere = sign_in(email), sign_in(email)
    assert join(token, owner).status_code == 204
    assert standing(email) == ("staff", store, True)
    assert owner.get("/api/me").json()["role"] == "staff"
    assert elsewhere.get("/api/me").status_code == 401
    # The new session never typed a password.
    assert join(token, owner).json() == invalid


def test_an_invitation_never_changes_who_works_here(shop: Shop) -> None:
    admin, store = shop
    for role, own_store in (("admin", None), ("staff", store)):
        email, _ = account(role, own_store)
        body = {"email": email, "role": "admin", "reason": "x"}
        assert code(admin.post(invites, json=body)) == (409, "already_staff")
    # Staff by another way since: the open link does nothing any more.
    email, user_id = account()
    token = invite(shop, email)
    with Session(database_engine()) as db, db.begin():
        db.get_one(User, user_id).role = "admin"
    assert join(token, sign_in(email)).json() == invalid
    assert standing(email) == ("admin", None, True)


def test_handing_out_access_needs_a_recent_password(shop: Shop) -> None:
    admin, store = shop
    _, user_id = account("staff", store)
    assert lock(admin, user_id).status_code == 200
    with Session(database_engine()) as db, db.begin():
        db.execute(update(LoginSession).values(proved_at=None))
    body = {"email": address(), "role": "staff", "store_id": store, "reason": "x"}
    refused = (401, "recent_sign_in_required")
    assert code(admin.post(invites, json=body)) == refused
    assert code(lock(admin, user_id, False)) == refused
    # This opens the locked account again; taking a role away stays quick.
    now = ("staff", store)
    assert code(change_role(admin, user_id, now, "customer")) == refused
    with Session(database_engine()) as db:
        assert db.get_one(User, user_id).role == "staff"
    _, working = account("staff", store)
    assert change_role(admin, working, now, "customer").status_code == 200


def test_bad_grants_are_refused(shop: Shop) -> None:
    admin, store = shop
    for role, own_store in (("staff", None), ("staff", 2_000_000), ("admin", store)):
        body = {"email": address(), "role": role, "store_id": own_store, "reason": "x"}
        assert code(admin.post(invites, json=body)) == (422, "invalid_staff_store")
    body = {"email": address(), "role": "customer", "reason": "x"}
    assert admin.post(invites, json=body).status_code == 422


def test_staff_mail_switch_without_smtp_keeps_the_manual_link(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_MAIL_ON", "1")
    assert invite(shop, f"{uuid4().hex}@tori.internal")


def test_a_mailed_link_is_not_shown(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_MAIL_ON", "1")
    admin, store = shop
    with Session(database_engine()) as db, db.begin():
        db.execute(update(OutboxJob).values(status="done"))
    monkeypatch.setenv("TORI_SMTP_CONFIGURED", "1")
    assert invite(shop, address())
    email = f"{uuid4().hex}@tori.internal"
    body = {"email": email, "role": "staff", "store_id": store, "reason": "x"}
    assert admin.post(invites, json=body).json() == {"link": None}
    with Session(database_engine()) as db:
        assert not db.scalar(
            select(MailProofToken).join(MailProof).where(MailProof.email == email)
        )
    adapter = FakeMailtrap()
    assert deliver_mail(database_engine(), adapter)
    [mail] = adapter.messages
    assert mail.recipient == email and "72" in mail.body
    assert [admin.post(invites, json=body).status_code for _ in range(3)] == [
        201,
        201,
        429,
    ]
    # The third refusal keeps the newest one open; the mailed one is older.
    assert join(mail.link.partition("#token=")[2]).json() == invalid


def test_a_lock_ends_everything_and_an_unlock_gives_it_back(shop: Shop) -> None:
    admin, store = shop
    email, user_id = account("staff", store)
    staff = sign_in(email)
    answer = lock(admin, user_id)
    assert answer.status_code == 200 and answer.json()["active"] is False
    assert staff.get("/api/me").status_code == 401
    assert staff.get("/api/admin/desk-stores").status_code == 401
    stranger = visitor(uuid4().hex)
    tried = [
        stranger.post("/api/auth/login", json={"email": who, "password": password})
        for who in (email, address())
    ]
    assert [answer.status_code for answer in tried] == [401, 401]
    assert tried[0].json() == tried[1].json()
    missing = address()
    with Session(database_engine()) as db, db.begin():
        assert not db.scalar(select(MailProof).where(MailProof.email == email))
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.status == "pending")
            .values(next_run_at=func.clock_timestamp() + timedelta(days=1))
        )
    forgot = [
        stranger.post("/api/auth/email/forgot", json={"email": who})
        for who in (email, missing)
    ]
    assert [answer.status_code for answer in forgot] == [202, 202]
    assert [answer.content for answer in forgot] == [b"", b""]
    with Session(database_engine()) as db:
        proofs = db.scalars(
            select(MailProof).where(MailProof.email.in_((email, missing)))
        ).all()
        assert {proof.email for proof in proofs} == {email, missing}
        assert all(
            proof.purpose == "reset" and proof.user_id is None for proof in proofs
        )
        assert not db.scalar(
            select(MailProofToken).where(
                MailProofToken.proof_id.in_([proof.id for proof in proofs])
            )
        )
    mail = FakeMailtrap()
    assert deliver_mail(database_engine(), mail)
    assert deliver_mail(database_engine(), mail)
    assert not mail.messages
    with Session(database_engine()) as db:
        assert not db.scalar(
            select(MailProof).where(MailProof.email.in_((email, missing)))
        )
        reasons = db.scalars(
            select(DeskRoleChange.reason).where(DeskRoleChange.user_id == user_id)
        ).all()
        assert reasons == ["Left the shop"]
    assert lock(admin, user_id, False).json()["store_id"] == store
    assert standing(email) == ("staff", store, True)
    assert sign_in(email).get("/api/admin/desk-stores").status_code == 200


def test_a_reset_link_from_before_the_lock_is_refused(shop: Shop) -> None:
    from tori.account_mail import queue_proof
    from tori.auth import token_hash

    admin, store = shop
    email, user_id = account("staff", store)
    token = "r" * 43
    with Session(database_engine()) as db, db.begin():
        db.execute(
            delete(MailProofToken).where(MailProofToken.token_hash == token_hash(token))
        )
        proof_id = queue_proof(db, "reset", email, user_id=user_id)
        db.flush()
        db.add(MailProofToken(token_hash=token_hash(token), proof_id=proof_id))
    lock(admin, user_id)
    answer = visitor(uuid4().hex).post(
        "/api/auth/email/reset", json={"token": token, "password": password}
    )
    assert (answer.status_code, answer.json()) == (400, invalid)


def test_nobody_locks_themselves_or_a_customer(shop: Shop) -> None:
    admin, _ = shop
    email = admin.get("/api/me").json()["email"]
    with Session(database_engine()) as db:
        own = db.scalars(select(User.id).where(User.email == email)).one()
    assert code(lock(admin, own)) == (409, "cannot_lock_self")
    assert code(lock(admin, account()[1])) == (409, "not_staff")
    assert code(lock(admin, uuid4())) == (404, "user_not_found")


def test_links_of_a_locked_administrator_end(shop: Shop) -> None:
    admin, store = shop
    email, user_id = account("admin")
    token = invite((sign_in(email), store), address(), "admin")
    lock(admin, user_id)
    assert join(token).json() == invalid
    lock(admin, user_id, False)
    assert join(token).json() == invalid


def test_ending_a_role_also_ends_open_invites(shop: Shop) -> None:
    admin, store = shop
    email, user_id = account()
    token = invite(shop, email, "admin")
    staff = ("staff", store)
    assert change_role(admin, user_id, ("customer", None), *staff).status_code == 200
    assert email not in [row["email"] for row in admin.get(invites).json()]
    assert change_role(admin, user_id, staff, "customer").status_code == 200
    assert join(token, sign_in(email)).json() == invalid
    assert standing(email) == ("customer", None, True)


@pytest.mark.parametrize("end", ["role", "lock"])
def test_an_invite_open_beside_a_role_ends_with_it(shop: Shop, end: str) -> None:
    admin, store = shop
    email, user_id = account()
    invite(shop, email, "admin")
    # The role came by another way, so the invitation is still open.
    with Session(database_engine()) as db, db.begin():
        user = db.get_one(User, user_id)
        user.role, user.store_id = "staff", store
        # Stored addresses may hold capitals; an invitation never does.
        user.email = email.upper()
    if end == "lock":
        answer = lock(admin, user_id)
    else:
        answer = change_role(admin, user_id, ("staff", store), "customer")
    assert answer.status_code == 200
    assert email not in [row["email"] for row in admin.get(invites).json()]


def test_a_locked_account_can_only_become_a_customer(shop: Shop) -> None:
    admin, store = shop
    other = store + 1 if store == 1 else store - 1
    email, user_id = account("staff", store)
    staff, now = sign_in(email), ("staff", store)
    lock(admin, user_id)
    for refused in (("admin", None), ("staff", other), now):
        answer = change_role(admin, user_id, now, *refused)
        assert code(answer) == (409, "account_locked")
    assert standing(email) == ("staff", store, False)
    answer = change_role(admin, user_id, now, "customer")
    assert answer.status_code == 200 and answer.json()["active"] is True
    assert standing(email) == ("customer", None, True)
    assert staff.get("/api/me").status_code == 401
    log = admin.get("/api/admin/audit").json()["entries"]
    entry = next(row for row in log if row["action"] == "role.change")
    assert entry["person_email"] == email and entry["reason"] == "Other work"
    assert entry["changes"]["role"] == ["staff", "customer"]
    assert entry["changes"]["active"] == [False, True]
    customer = sign_in(email)
    assert customer.get("/api/me").json()["role"] == "customer"
    assert code(customer.get("/api/admin/desk-stores")) == (
        403,
        "staff_access_required",
    )
    # An inactive customer stays as it is.
    with Session(database_engine()) as db, db.begin():
        db.get_one(User, user_id).active = False
    for role in ("customer", "admin"):
        answer = change_role(admin, user_id, ("customer", None), role)
        assert code(answer) == (409, "account_locked")


def together(*calls: Callable[[], Response]) -> list[int]:
    """All wait for the same turn, so none has finished before the others start."""
    with ThreadPoolExecutor(len(calls)) as pool:
        with Session(database_engine()) as db, db.begin():
            db.execute(select(func.pg_advisory_xact_lock(15021, 20)))
            answers = [pool.submit(call) for call in calls]
            wait_until_blocking(db, len(calls))
        return sorted(answer.result(timeout=20).status_code for answer in answers)


def test_two_administrators_cannot_lock_each_other(shop: Shop) -> None:
    (one, first), (two, second) = account("admin"), account("admin")
    clients = sign_in(one), sign_in(two)
    codes = together(lambda: lock(clients[0], second), lambda: lock(clients[1], first))
    assert codes == [200, 401]
    rows = [standing(one), standing(two)]
    assert sorted(row[2] for row in rows if row) == [False, True]


def test_one_link_is_accepted_once_at_the_same_time(shop: Shop) -> None:
    token = invite(shop, address())
    assert together(lambda: join(token), lambda: join(token)) == [204, 400]


def test_export_names_the_invitation_and_deletion_removes_it(shop: Shop) -> None:
    admin, store = shop
    email, user_id = account()
    invite(shop, email)
    owner = sign_in(email)
    [told] = owner.post("/api/me/export").json()["staff_invitations"]
    assert (told["role"], told["store_id"]) == ("staff", store)
    assert "reason" not in told
    asked = owner.post("/api/me/deletion")
    assert asked.status_code < 300
    with Session(database_engine()) as db:
        request_id = db.scalars(
            select(AccountDeletion.id).where(AccountDeletion.user_id == user_id)
        ).one()
    done = admin.post(f"/api/admin/account-deletions/{request_id}/confirm")
    assert done.status_code < 300, done.text
    assert traces(email) == set()
