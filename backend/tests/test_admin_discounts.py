import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import DiscountCode, DiscountPolicy, Store, User

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"


@pytest.fixture
def discount_workspace(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex
    code = f"T{unique[:12].upper()}"
    with Session(database_engine()) as db:
        hanoi = db.scalar(select(Store.id).where(Store.code == "hanoi"))
        assert hanoi is not None
        db.add_all(
            User(
                email=f"{unique}-{role}@example.test",
                password_hash=passwords.hash("test-password"),
                role=role,
                store_id=hanoi if role == "staff" else None,
            )
            for role in ("admin", "staff")
        )
        db.commit()
    try:
        yield unique, code
    finally:
        with Session(database_engine()) as db:
            db.execute(delete(DiscountCode).where(DiscountCode.code == code))
            db.execute(delete(User).where(User.email.startswith(unique)))
            db.commit()


def sign_in(client: TestClient, unique: str, role: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": f"{unique}-{role}@example.test", "password": "test-password"},
        headers={"Origin": origin},
    )
    assert response.status_code == 200


def valid_payload(revision: int, value: int = 1000) -> dict[str, object]:
    return {
        "kind": "percent",
        "value": value,
        "revision": revision,
        "stackable": False,
        "active": True,
        "starts_at": "2030-01-01T00:00:00+07:00",
        "ends_at": "2030-02-01T00:00:00+07:00",
    }


def test_staff_cannot_access_discount_admin_endpoints(
    discount_workspace: tuple[str, str],
) -> None:
    unique, code = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "staff")

    assert client.get("/api/admin/discount-policy").status_code == 403
    assert (
        client.put(
            "/api/admin/discount-policy",
            json={"cap_bps": 2000, "revision": 1},
            headers=headers,
        ).status_code
        == 403
    )
    assert client.get("/api/admin/discount-codes").status_code == 403
    assert (
        client.put(
            f"/api/admin/discount-codes/{code}",
            json=valid_payload(0),
            headers=headers,
        ).status_code
        == 403
    )


def test_stale_discount_code_revision_returns_409_without_overwriting(
    discount_workspace: tuple[str, str],
) -> None:
    unique, code = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    created = client.put(
        f"/api/admin/discount-codes/{code}",
        json=valid_payload(0, value=1000),
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["revision"] == 1

    updated = client.put(
        f"/api/admin/discount-codes/{code}",
        json=valid_payload(1, value=2500),
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["revision"] == 2

    stale = client.put(
        f"/api/admin/discount-codes/{code}",
        json=valid_payload(1, value=5000),
        headers=headers,
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"] == {
        "code": "discount_code_changed",
        "revision": 2,
    }

    rows = client.get("/api/admin/discount-codes")
    assert rows.status_code == 200
    saved = next(row for row in rows.json() if row["code"] == code)
    assert saved["revision"] == 2
    assert saved["value"] == 2500


def test_invalid_discount_window_returns_422(
    discount_workspace: tuple[str, str],
) -> None:
    unique, code = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    before = valid_payload(0)
    before["starts_at"] = "2030-05-10T10:00:00+07:00"
    before["ends_at"] = "2030-05-10T09:00:00+07:00"
    assert (
        client.put(
            f"/api/admin/discount-codes/{code}", json=before, headers=headers
        ).status_code
        == 422
    )

    equal = valid_payload(0)
    equal["starts_at"] = "2030-05-10T10:00:00+07:00"
    equal["ends_at"] = "2030-05-10T10:00:00+07:00"
    assert (
        client.put(
            f"/api/admin/discount-codes/{code}", json=equal, headers=headers
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "dates",
    [
        {"starts_at": "0001-01-01T00:00:00+14:00"},
        {"ends_at": "9999-12-31T23:59:00-12:00"},
    ],
)
def test_dates_outside_the_years_of_utc_return_422(
    discount_workspace: tuple[str, str], dates: dict[str, str]
) -> None:
    unique, code = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    sign_in(client, unique, "admin")

    refused = client.put(
        f"/api/admin/discount-codes/{code}",
        json={**valid_payload(0), **dates},
        headers={"Origin": origin},
    )
    # Reading a stored one back fails, so the whole list would answer 500.
    assert client.get("/api/admin/discount-codes").status_code == 200
    assert refused.status_code == 422, refused.text


def test_first_and_last_moments_of_utc_are_saved_and_listed(
    discount_workspace: tuple[str, str],
) -> None:
    unique, code = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    sign_in(client, unique, "admin")
    dates = {
        "starts_at": "0001-01-01T00:00:00Z",
        "ends_at": "9999-12-31T23:59:59.999999Z",
    }

    saved = client.put(
        f"/api/admin/discount-codes/{code}",
        json={**valid_payload(0), **dates},
        headers={"Origin": origin},
    )
    assert saved.status_code == 200, saved.text
    rows = client.get("/api/admin/discount-codes")
    assert rows.status_code == 200
    listed = next(row for row in rows.json() if row["code"] == code)
    assert {name: listed[name] for name in dates} == dates


def test_stale_discount_policy_revision_returns_409_without_overwriting(
    discount_workspace: tuple[str, str],
) -> None:
    unique, _ = discount_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    engine = database_engine()
    with Session(engine) as db:
        policy = db.get_one(DiscountPolicy, 1)
        original_cap = policy.cap_bps
        original_revision = policy.revision
    new_cap = 2000 if original_cap != 2000 else 2500
    try:
        updated = client.put(
            "/api/admin/discount-policy",
            json={"cap_bps": new_cap, "revision": original_revision},
            headers=headers,
        )
        assert updated.status_code == 200, updated.text
        current_revision = updated.json()["revision"]
        assert current_revision == original_revision + 1

        stale = client.put(
            "/api/admin/discount-policy",
            json={"cap_bps": 10_000, "revision": original_revision},
            headers=headers,
        )
        assert stale.status_code == 409, stale.text
        assert stale.json()["detail"] == {
            "code": "discount_policy_changed",
            "revision": current_revision,
        }
        with Session(engine) as db:
            saved = db.get_one(DiscountPolicy, 1)
            assert saved.cap_bps == new_cap
            assert saved.revision == current_revision
    finally:
        with Session(engine) as db, db.begin():
            policy = db.get_one(DiscountPolicy, 1, with_for_update=True)
            policy.cap_bps = original_cap
            policy.revision += 1
