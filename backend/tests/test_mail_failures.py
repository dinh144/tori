import os
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from test_account_mail import job_state, make_due
from test_account_mail import queued_mail as mail_fixture
from test_account_mail import queued_order_mail as order_mail_fixture
from test_checkout import headers, origin, staff_login

from tori.account_mail import (
    FakeMailtrap,
    MailOutcomeUnknown,
    MailRejected,
    MailUnavailable,
    deliver_mail,
    max_mail_attempts,
)
from tori.main import app
from tori.models import MailProof, OutboxJob, Store

page = "/api/admin/mail-failures"
queued_mail = mail_fixture
queued_order_mail = order_mail_fixture


@pytest.fixture
def client(
    queued_mail: tuple[Engine, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    return TestClient(app, base_url=origin)


def test_only_failed_mail_is_listed_and_retry_is_audited(
    queued_order_mail: tuple[Engine, str],
    queued_mail: tuple[Engine, str, str],
    client: TestClient,
) -> None:
    engine, key = queued_order_mail
    _, waiting, recipient = queued_mail
    with Session(engine) as db, db.begin():
        db.get_one(OutboxJob, waiting).next_run_at = datetime.now(UTC) + timedelta(
            days=1
        )
        job = db.get_one(OutboxJob, key)
        job.payload = {"recipient": recipient, "body": "private message text"}
        order_id = str(job.order_id)
    failed = Mock(send=Mock(side_effect=MailUnavailable()))
    for _ in range(max_mail_attempts):
        make_due(engine, key)
        assert deliver_mail(engine, failed)
    admin = staff_login(client, None)
    response = client.get(page)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert (
        recipient not in response.text and "private message text" not in response.text
    )
    assert all(row["key"] != waiting for row in response.json()["rows"])
    row = next(row for row in response.json()["rows"] if row["key"] == key)
    assert row == {
        "key": key,
        "kind": "confirm_order",
        "order_id": order_id,
        "attempts": max_mail_attempts,
        "can_retry": True,
        "maybe_sent": False,
        "provider_skips": False,
        "time": row["time"],
    }
    assert abs(datetime.now(UTC) - datetime.fromisoformat(row["time"])) < timedelta(
        minutes=1
    )

    body = {"key": key, "attempts": row["attempts"]}
    assert client.post(f"{page}/retry", json=body).status_code == 403
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 204
    assert all(row["key"] != key for row in client.get(page).json()["rows"])
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 409
    adapter = FakeMailtrap()
    assert deliver_mail(engine, adapter)
    assert [message.recipient for message in adapter.messages] == [recipient]
    assert job_state(engine, key) == ("done", max_mail_attempts + 1)
    body["attempts"] = max_mail_attempts + 1
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 409
    log = client.get("/api/admin/audit", params={"action": "mail.retry"})
    assert log.status_code == 200
    entries = [entry for entry in log.json()["entries"] if entry["subject_id"] == key]
    assert len(entries) == 1
    assert entries[0]["actor_id"] == str(admin)
    assert entries[0]["order_id"] == order_id
    assert recipient not in log.text and "private message text" not in log.text


def test_unknown_delivery_and_unauthorized_roles_cannot_retry(
    queued_mail: tuple[Engine, str, str],
    client: TestClient,
) -> None:
    engine, key, recipient = queued_mail
    failed = Mock(send=Mock(side_effect=[OSError("unknown delivery"), MailRejected()]))
    assert deliver_mail(engine, failed)
    make_due(engine, key)
    assert deliver_mail(engine, failed)
    body = {"key": key, "attempts": 2}
    assert client.get(page).status_code == 401
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 401
    with Session(engine) as db:
        store = db.scalars(select(Store.id).limit(1)).one()
    staff_login(client, store)
    assert client.get(page).status_code == 403
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 403
    staff_login(client, None)
    response = client.get(page)
    assert response.status_code == 200
    assert recipient not in response.text
    row = next(row for row in response.json()["rows"] if row["key"] == key)
    assert row["attempts"] == 2
    assert row["can_retry"] is False
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 409
    assert job_state(engine, key) == ("failed", 2)


@pytest.mark.parametrize("worker_died", [False, True])
def test_an_unknown_outcome_is_listed_and_sent_again_only_on_purpose(
    queued_mail: tuple[Engine, str, str],
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    worker_died: bool,
) -> None:
    engine, key, recipient = queued_mail
    if worker_died:
        with Session(engine) as db, db.begin():
            job = db.get_one(OutboxJob, key)
            job.status, job.lease_generation = "leased", 1
            job.lease_until = datetime.now(UTC) - timedelta(minutes=1)
            job.payload = {**job.payload, "smtp_attempt": True}
    lost = Mock(send=Mock(side_effect=MailOutcomeUnknown(recipient)))
    assert deliver_mail(engine, lost)
    assert job_state(engine, key) == ("unknown", 1)
    assert [key in line for line in caplog.messages] == [True]
    assert recipient not in caplog.text

    staff_login(client, None)
    [row] = [row for row in client.get(page).json()["rows"] if row["key"] == key]
    assert row["maybe_sent"] is True and row["can_retry"] is True
    body = {"key": key, "attempts": 1}
    refused = client.post(f"{page}/retry", headers=headers, json=body)
    assert refused.status_code == 409
    assert job_state(engine, key) == ("unknown", 1)
    meant = {**body, "may_send_twice": True}
    assert client.post(f"{page}/retry", headers=headers, json=meant).status_code == 204
    adapter = FakeMailtrap()
    assert deliver_mail(engine, adapter)
    assert [message.recipient for message in adapter.messages] == [recipient]


def test_a_mail_that_cannot_be_sent_any_more_is_not_offered(
    queued_mail: tuple[Engine, str, str], client: TestClient
) -> None:
    engine, key, _ = queued_mail
    assert deliver_mail(engine, Mock(send=Mock(side_effect=MailRejected())))
    staff_login(client, None)

    def offered() -> bool:
        rows = client.get(page).json()["rows"]
        return bool(next(row for row in rows if row["key"] == key)["can_retry"])

    assert offered()
    with Session(engine) as db, db.begin():
        proof_id = db.get_one(OutboxJob, key).payload["proof_id"]
        proof = db.get_one(MailProof, proof_id)
        proof.expires_at = func.clock_timestamp()
    assert not offered()
    body = {"key": key, "attempts": 1}
    assert client.post(f"{page}/retry", headers=headers, json=body).status_code == 409
    assert job_state(engine, key) == ("failed", 1)


@pytest.mark.parametrize(
    ("provider", "email", "purpose"),
    [("1", "buyer@example.org", "reset"), ("", "new@tori.vn", "staff_invite")],
)
def test_a_mail_the_provider_would_skip_is_refused_with_its_reason(
    queued_mail: tuple[Engine, str, str],
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    email: str,
    purpose: str,
) -> None:
    engine, key, recipient = queued_mail
    assert deliver_mail(engine, Mock(send=Mock(side_effect=MailRejected())))
    with Session(engine) as db, db.begin():
        proof_id = db.get_one(OutboxJob, key).payload["proof_id"]
        proof = db.get_one(MailProof, proof_id)
        proof.email, proof.purpose = email, purpose
    staff_login(client, None)
    body = {"key": key, "attempts": 1}
    try:
        monkeypatch.setenv("TORI_SMTP_CONFIGURED", provider)
        [row] = [row for row in client.get(page).json()["rows"] if row["key"] == key]
        assert (row["can_retry"], row["provider_skips"]) == (False, True)
        refused = client.post(f"{page}/retry", headers=headers, json=body)
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "mail_provider_skips"
        assert job_state(engine, key) == ("failed", 1)

        # The other provider sends it.
        monkeypatch.setenv("TORI_SMTP_CONFIGURED", "" if provider else "1")
        [row] = [row for row in client.get(page).json()["rows"] if row["key"] == key]
        assert (row["can_retry"], row["provider_skips"]) == (True, False)
    finally:
        # The fixture removes its proof by this address.
        with Session(engine) as db, db.begin():
            db.get_one(MailProof, proof_id).email = recipient
