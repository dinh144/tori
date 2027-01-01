"""Tests for the natural-language revenue query endpoint."""

import pytest
from fastapi.testclient import TestClient
from test_checkout import (
    checkout_data,
    headers,
    origin,
    staff_login,
)

from tori.main import app

__all__ = ["checkout_data"]


def test_guests_get_401(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    with TestClient(app, base_url=origin) as guest:
        response = guest.post(
            "/api/admin/revenue/ask",
            headers=headers,
            json={"question": "tuần này bán được bao nhiêu"},
        )
        assert response.status_code == 401


def test_staff_get_403(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    staff = TestClient(app, base_url=origin)
    staff_login(staff, checkout_data[2][0])
    response = staff.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "tuần này bán được bao nhiêu"},
    )
    assert response.status_code == 403


def test_question_too_long(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    admin = TestClient(app, base_url=origin)
    staff_login(admin, None)
    response = admin.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "x" * 501},
    )
    assert response.status_code == 422


def test_no_key_returns_503(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    admin = TestClient(app, base_url=origin)
    staff_login(admin, None)
    response = admin.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "doanh thu tháng này"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ai_unavailable"
