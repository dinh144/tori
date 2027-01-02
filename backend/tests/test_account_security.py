import os
from datetime import datetime, timedelta, tzinfo
from typing import Any, Self
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from tori.account_mail import FakeMailtrap, MailMessage, deliver_mail
from tori.account_security import max_requests, password_tries
from tori.auth import (
    account_attempts,
    device_words,
    passwords,
    session_cookie,
    token_hash,
)
from tori.db import database_engine
from tori.main import app
from tori.models import MailProof, User
from tori.models import Session as LoginSession

pytestmark = test_checkout.pytestmark
origin = test_checkout.origin
headers = test_checkout.headers
old_password = "the old password"
new_password = "a brand new password"
password_url = "/api/me/password"


class FixedClock(datetime):
    """One half-hour window for the account limits, whenever the test runs."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        # In the future: sign-in's cleanup deletes counts older than the real clock.
        return cls(2100, 1, 1, 0, 10, tzinfo=tz)


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])


def register(password: str | None = old_password) -> str:
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(
                email=email,
                password_hash=password and passwords.hash(password),
                email_verified_at=func.now(),
            )
        )
    return email


def browser(agent: str = "") -> TestClient:
    return TestClient(
        app,
        base_url=origin,
        client=(uuid4().hex, 5000),
        headers={**headers, "user-agent": agent},
    )


def sign_in(
    email: str, password: str = old_password, agent: str = "", expected: int = 200
) -> TestClient:
    client = browser(agent)
    data = {"email": email, "password": password}
    assert client.post("/api/auth/login", json=data).status_code == expected
    return client


def social_session(email: str) -> TestClient:
    """A session as Google or Facebook sign-in leaves it: no password is known."""
    with Session(database_engine()) as db, db.begin():
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None and user.password_hash is None
        user.password_hash = passwords.hash(old_password)
    client = sign_in(email)
    with Session(database_engine()) as db, db.begin():
        db.execute(update(User).where(User.email == email).values(password_hash=None))
    return client


def mails(email: str) -> list[MailMessage]:
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    return [message for message in mail.messages if message.recipient == email]


def change(
    client: TestClient, current: str, new: str = new_password
) -> tuple[int, object]:
    result = client.post(
        password_url, json={"current_password": current, "password": new}
    )
    return result.status_code, result.json()["detail"] if result.content else None


def test_password_change_keeps_this_session_and_ends_the_others() -> None:
    email = register()
    here, elsewhere = sign_in(email), sign_in(email)
    stranger = sign_in(register())
    assert here.get(password_url).json() == {"set": True}
    here.post("/api/auth/email/forgot", json={"email": email})
    [reset] = mails(email)

    assert change(here, "not the password") == (400, {"code": "wrong_password"})
    assert change(here, old_password, "too short")[0] == 422
    assert elsewhere.get("/api/me").status_code == 200
    assert mails(email) == []

    assert change(here, old_password) == (204, None)
    assert here.get("/api/me").status_code == 200
    assert elsewhere.get("/api/me").status_code == 401
    assert stranger.get("/api/me").status_code == 200
    sign_in(email, old_password, expected=401)
    sign_in(email, new_password)

    [notice] = mails(email)
    assert notice.purpose == "password_changed"
    assert notice.link == f"{origin}/account/forgot"
    # A reset link from before the change no longer works.
    token = parse_qs(urlsplit(reset.link).fragment)["token"][0]
    spent = browser().post(
        "/api/auth/email/reset", json={"token": token, "password": old_password}
    )
    assert spent.status_code == 400


def test_password_change_ends_copies_of_this_session_too() -> None:
    email = register()
    here = sign_in(email, agent=windows_edge)
    copy = browser()
    copy.cookies.set(session_cookie, here.cookies[session_cookie])
    assert copy.get("/api/me").status_code == 200
    changed = here.post(
        password_url, json={"current_password": old_password, "password": new_password}
    )
    assert changed.status_code == 204
    cookie = changed.headers["set-cookie"]
    assert all(word in cookie for word in ("HttpOnly", "Secure", "SameSite=lax"))
    assert copy.get("/api/me").status_code == 401
    [row] = listed(here)
    assert (row["browser"], row["current"]) == ("Edge", True)


def test_moving_to_another_address_gives_no_new_tries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.account_security.datetime", FixedClock)
    email, unset = register(), register(None)
    client, social = sign_in(email), social_session(unset)

    def elsewhere(person: TestClient) -> TestClient:
        moved = browser()
        moved.cookies.set(session_cookie, person.cookies[session_cookie])
        return moved

    codes = [change(elsewhere(client), "guess")[0] for _ in range(password_tries + 1)]
    assert codes == [400] * password_tries + [429]
    assert change(elsewhere(client), old_password)[0] == 429
    # The count belongs to the account: someone else is not held up.
    assert change(sign_in(register()), old_password)[0] == 204

    links = [
        elsewhere(social).post(f"{password_url}/link").status_code
        for _ in range(max_requests + 1)
    ]
    assert links == [204] * max_requests + [429]
    assert len(mails(unset)) == max_requests


def test_password_change_needs_a_session_the_site_and_few_tries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.account_security.datetime", FixedClock)
    email = register()
    assert change(browser(), old_password)[0] == 401
    client = sign_in(email)
    foreign = client.post(
        password_url,
        json={"current_password": old_password, "password": new_password},
        headers={"Origin": "https://elsewhere.test"},
    )
    assert foreign.status_code == 403
    # The sign-in above was the first attempt of this minute.
    codes = [change(client, "guess")[0] for _ in range(account_attempts + 1)]
    assert set(codes) == {400, 429} and codes[-1] == 429
    assert change(client, old_password)[0] == 429


def test_password_notice_outlives_a_slow_mail_queue() -> None:
    email = register()
    assert change(sign_in(email), old_password)[0] == 204
    with Session(database_engine()) as db:
        kept = db.scalar(
            select(MailProof.id).where(
                MailProof.email == email,
                MailProof.expires_at > func.now() + timedelta(hours=23),
            )
        )
    assert kept is not None


def test_first_password_is_set_only_through_a_mailed_link() -> None:
    email = register(None)
    client = social_session(email)
    assert client.get(password_url).json() == {"set": False}
    for guess in (old_password, new_password):
        assert change(client, guess) == (409, {"code": "password_not_set"})
    # The public form stays silent about accounts that have no password.
    browser().post("/api/auth/email/forgot", json={"email": email})
    assert mails(email) == []

    assert browser().post(f"{password_url}/link").status_code == 401
    assert client.post(f"{password_url}/link").status_code == 204
    with Session(database_engine()) as db:
        query = select(User.password_hash).where(User.email == email)
        assert db.scalar(query) is None
    [message] = mails(email)
    link = urlsplit(message.link)
    assert link.path == "/account/reset"
    token = parse_qs(link.fragment)["token"][0]
    saved = browser().post(
        "/api/auth/email/reset", json={"token": token, "password": new_password}
    )
    assert saved.status_code == 204
    assert client.get("/api/me").status_code == 401
    signed_in = sign_in(email, new_password)
    assert signed_in.get(password_url).json() == {"set": True}
    # With a password set, only the current password or the public form helps.
    assert signed_in.post(f"{password_url}/link").json() == {
        "detail": {"code": "password_already_set"}
    }


sessions_url = "/api/me/sessions"
windows_edge = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"
)
iphone_safari = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1"
)
linux_chromium = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) HeadlessChrome/143.0.0.0 Safari/537.36"
)


@pytest.mark.parametrize(
    ("agent", "words"),
    [
        (windows_edge, ("Edge", "Windows")),
        (windows_edge.partition(" Edg/")[0], ("Chrome", "Windows")),
        (linux_chromium, ("Chromium", "Linux")),
        (linux_chromium.replace("HeadlessChrome/", "Chromium/"), ("Chromium", "Linux")),
        (iphone_safari, ("Safari", "iPhone")),
        (iphone_safari.replace("Version/19.1", "CriOS/143.0"), ("Chrome", "iPhone")),
        (
            (
                "Mozilla/5.0 (Linux; Android 16; SM-S938B) AppleWebKit/537.36 (KHTML, "
                "like Gecko) SamsungBrowser/29.0 Chrome/136.0 Mobile Safari/537.36"
            ),
            ("Samsung Internet", "Android"),
        ),
        (
            (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:146.0) Gecko/20100101 "
                "Firefox/146.0"
            ),
            ("Firefox", "macOS"),
        ),
        ("Mozilla/5.0 (X11; Linux x86_64) Gecko Firefox/146.0", ("Firefox", "Linux")),
        ("curl/8.17 <script>alert(1)</script>", (None, None)),
        ("", (None, None)),
    ],
)
def test_device_words_come_from_a_fixed_list(
    agent: str, words: tuple[str | None, str | None]
) -> None:
    assert device_words(agent) == words


def listed(client: TestClient) -> list[dict[str, Any]]:
    response = client.get(sessions_url)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    rows: list[dict[str, Any]] = response.json()
    return rows


def test_session_list_names_devices_and_hides_secrets() -> None:
    email = register()
    phone = sign_in(email, agent=iphone_safari)
    refused = sign_in(email, "wrong password", agent=linux_chromium, expected=401)
    assert session_cookie not in refused.cookies
    assert refused.get(sessions_url).status_code == 401
    laptop = sign_in(email, agent=linux_chromium)
    sign_in(register(), agent=windows_edge)
    rows = listed(laptop)
    assert [(row["browser"], row["system"], row["current"]) for row in rows] == [
        ("Chromium", "Linux", True),
        ("Safari", "iPhone", False),
    ]
    assert set(rows[0]) == {
        "id",
        "browser",
        "system",
        "created_at",
        "last_used_at",
        "current",
    }
    page = laptop.get(sessions_url).text
    for client in (phone, laptop):
        token = client.cookies[session_cookie]
        assert token not in page and token_hash(token).hex() not in page
    # Neither the address nor the browser's own words are stored.
    with Session(database_engine()) as db:
        stored = db.execute(
            select(LoginSession.__table__).where(LoginSession.id == UUID(rows[0]["id"]))
        ).one()
    assert "Mozilla" not in str(stored)
    # All but the ids, the hash and the times, whose digits can be anything.
    words = [
        value for value in stored if not isinstance(value, bytes | UUID | datetime)
    ]
    assert words == ["customer", "Chromium", "Linux"]


# The cart locks the account; /api/me only reads it, as the staff pages do.
@pytest.mark.parametrize("path", ["/api/cart", "/api/me"])
def test_last_use_moves_forward_in_steps(path: str) -> None:
    email = register()
    client = sign_in(email)

    def stored(minutes: int | None = None) -> datetime:
        with Session(database_engine()) as db, db.begin():
            row = db.scalar(select(LoginSession).join(User).where(User.email == email))
            assert row is not None
            if minutes is not None:
                row.last_used_at -= timedelta(minutes=minutes)
            return row.last_used_at

    recent = stored(5)
    assert client.get(path).status_code == 200
    assert stored() == recent
    old = stored(60)
    assert client.get(path).status_code == 200
    assert stored() > old + timedelta(minutes=60)


def test_a_customer_ends_one_session_or_all_others() -> None:
    email = register()
    here, tablet, phone, laptop = (sign_in(email) for _ in range(4))
    stranger = sign_in(register())
    ids = {
        client: next(row["id"] for row in listed(client) if row["current"])
        for client in (here, tablet, stranger)
    }
    assert browser().get(sessions_url).status_code == 401
    assert browser().delete(f"{sessions_url}/{ids[tablet]}").status_code == 401
    assert stranger.delete(f"{sessions_url}/{ids[tablet]}").status_code == 404
    # This device signs out with the ordinary button, which also clears its cookie.
    assert here.delete(f"{sessions_url}/{ids[here]}").status_code == 404
    foreign = {"Origin": "https://elsewhere.test"}
    assert here.delete(sessions_url, headers=foreign).status_code == 403
    assert len(listed(here)) == 4

    assert here.delete(f"{sessions_url}/{ids[tablet]}").status_code == 204
    assert here.delete(f"{sessions_url}/{ids[tablet]}").status_code == 404
    assert tablet.get("/api/me").status_code == 401
    assert phone.get("/api/me").status_code == 200

    assert here.delete(sessions_url).status_code == 204
    assert [row["id"] for row in listed(here)] == [ids[here]]
    for ended in (phone, laptop):
        assert ended.get("/api/me").status_code == 401
    assert stranger.get("/api/me").status_code == 200


def test_push_opt_in_belongs_to_the_exact_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "fixture")
    email = register()
    first, second, stranger = sign_in(email), sign_in(email), sign_in(register())
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid4()}"
    body = {"endpoint": endpoint, "keys": {"p256dh": "fixture", "auth": "fixture"}}
    path = "/api/me/push"
    assert browser().post(f"{path}/subscribe", json=body).status_code == 401
    assert first.post(f"{path}/subscribe", json=body).status_code == 204
    for other in (second, stranger):
        assert other.get(path).json()["subscribed"] is False
        assert other.post(f"{path}/subscribe", json=body).status_code == 409
        assert other.post(f"{path}/unsubscribe").status_code == 204
        assert first.get(path).json()["subscribed"] is True
    old_session = browser()
    old_session.cookies.set(session_cookie, first.cookies[session_cookie])
    assert change(first, "not the password") == (400, {"code": "wrong_password"})
    assert first.get(path).json()["subscribed"] is True
    assert change(first, old_password) == (204, None)
    assert first.get(path).json()["subscribed"] is False
    assert old_session.post(f"{path}/subscribe", json=body).status_code == 401
    assert second.post(f"{path}/subscribe", json=body).status_code == 401
    assert first.post(f"{path}/subscribe", json=body).status_code == 204
    assert first.get(path).json()["subscribed"] is True
    assert first.post("/api/logout").status_code == 204
    second = sign_in(email, new_password)
    assert second.post(f"{path}/subscribe", json=body).status_code == 204
    owner = sign_in(email, new_password)
    device = next(
        row for row in owner.get("/api/me/sessions").json() if not row["current"]
    )
    assert owner.delete(f"/api/me/sessions/{device['id']}").status_code == 204
    assert second.post(f"{path}/subscribe", json=body).status_code == 401
    assert stranger.post(f"{path}/subscribe", json=body).status_code == 204


def test_push_device_cap_and_disabled_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = register()
    first, second = sign_in(email), sign_in(email)
    path = "/api/me/push"
    body = {
        "endpoint": f"https://fcm.googleapis.com/fcm/send/{uuid4()}",
        "keys": {"p256dh": "fixture", "auth": "fixture"},
    }
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "")
    assert first.get(path).json()["supported"] is False
    assert (
        first.post(f"{path}/subscribe", json=body).json()["detail"]["code"]
        == "push_unavailable"
    )
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "fixture")
    monkeypatch.setattr("tori.notifications.max_subscriptions", 1)
    assert first.post(f"{path}/subscribe", json=body).status_code == 204
    body["endpoint"] = f"https://fcm.googleapis.com/fcm/send/{uuid4()}"
    assert (
        second.post(f"{path}/subscribe", json=body).json()["detail"]["code"]
        == "push_device_limit"
    )
    assert first.post(f"{path}/unsubscribe").status_code == 204
    assert second.post(f"{path}/subscribe", json=body).status_code == 204


def test_push_endpoint_can_move_to_another_user_after_the_old_session_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "fixture")
    first, next_user = sign_in(register()), sign_in(register())
    body = {
        "endpoint": f"https://fcm.googleapis.com/fcm/send/{uuid4()}",
        "keys": {"p256dh": "fixture", "auth": "fixture"},
    }
    path = "/api/me/push"
    assert first.post(f"{path}/subscribe", json=body).status_code == 204
    refusal = next_user.post(f"{path}/subscribe", json=body)
    assert refusal.status_code == 409
    assert refusal.json()["detail"]["code"] == "push_endpoint_in_use"

    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(LoginSession)
            .where(LoginSession.token_hash == token_hash(first.cookies[session_cookie]))
            .values(expires_at=func.now() - timedelta(seconds=1))
        )
    assert next_user.post(f"{path}/subscribe", json=body).status_code == 204
    assert next_user.get(path).json()["subscribed"] is True
    assert first.post(f"{path}/subscribe", json=body).status_code == 401


def test_ended_sessions_are_neither_listed_nor_kept() -> None:
    email = register()
    sign_in(email)
    with Session(database_engine()) as db, db.begin():
        owner = select(User.id).where(User.email == email).scalar_subquery()
        db.execute(
            update(LoginSession)
            .where(LoginSession.user_id == owner)
            .values(expires_at=func.now() - timedelta(seconds=1))
        )
    client = sign_in(email)
    assert len(listed(client)) == 1
    with Session(database_engine()) as db:
        count = select(func.count()).select_from(LoginSession).join(User)
        assert db.scalar(count.where(User.email == email)) == 1


def test_sessions_from_before_the_list_keep_working() -> None:
    client = sign_in(register())
    hashed = token_hash(client.cookies[session_cookie])
    migrations = ScriptDirectory.from_config(Config("alembic.ini"))
    revision = migrations.get_revision("f_session_devices")
    push = migrations.get_revision("f_push_subscriptions")
    assert revision is not None and push is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        push.module.downgrade()
        revision.module.downgrade()
        revision.module.upgrade()
        push.module.upgrade()
        row = connection.execute(
            text(
                "SELECT id, browser, expires_at - created_at AS life, "
                "last_used_at = created_at AS unused FROM sessions "
                "WHERE token_hash = :hashed"
            ),
            {"hashed": hashed},
        ).one()
        assert row.id is not None and row.browser is None and row.unused
        assert row.life == timedelta(days=7)
        transaction.rollback()
