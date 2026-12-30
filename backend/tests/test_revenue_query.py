"""Tests for the natural-language revenue query endpoint."""

import pytest
from fastapi.testclient import TestClient
from test_checkout import headers, origin, staff_login

from tori.main import app


@pytest.fixture
def admin() -> TestClient:
    client = TestClient(app, base_url=origin)
    staff_login(client, None)
    return client


@pytest.fixture
def customer() -> TestClient:
    from test_checkout import customer as make_customer

    client: TestClient
    client, _ = make_customer()
    return client


def test_only_admins_can_ask(customer: TestClient) -> None:
    response = customer.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "tuần này bán được bao nhiêu"},
    )
    assert response.status_code == 403


def test_question_too_long(admin: TestClient) -> None:
    response = admin.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "x" * 501},
    )
    assert response.status_code == 422


def test_no_key_returns_503(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    response = admin.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "doanh thu tháng này"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ai_unavailable"
