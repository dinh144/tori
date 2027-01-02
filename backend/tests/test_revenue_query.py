"""Tests for the natural-language revenue query endpoint."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, time
from types import SimpleNamespace
from typing import ParamSpec, TypeVar
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import anthropic
import httpx2
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session
from test_checkout import (
    checkout_data,
    headers,
    origin,
    staff_login,
)
from test_checkout import pytestmark as requires_db
from test_revenue import Till, till

from tori import revenue, revenue_query
from tori.account_mail import demo_activity_domain
from tori.admin import administrator
from tori.auth import require_origin
from tori.db import database_engine, db_session
from tori.main import app
from tori.models import Session as LoginSession
from tori.rates import local_time

__all__ = ["checkout_data", "till"]

path = "/api/admin/revenue/ask"
question = "Net revenue in the last 30 days?"
Parameters = ParamSpec("Parameters")
Result = TypeVar("Result")


def selection(period: str = "30d") -> SimpleNamespace:
    return SimpleNamespace(
        type="tool_use",
        name="get_revenue",
        input={"metric": "net_revenue", "period": period},
    )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> tuple[AsyncMock, Mock, Mock]:
    usage = anthropic.types.Usage(
        input_tokens=250,
        output_tokens=30,
        cache_creation_input_tokens=10,
        cache_read_input_tokens=50,
    )
    create = AsyncMock(return_value=SimpleNamespace(content=[selection()], usage=usage))

    @asynccontextmanager
    async def fake_provider(key: str) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(messages=SimpleNamespace(create=create))

    reserve = Mock(return_value=object())
    settle = Mock()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-test")
    monkeypatch.setattr(revenue_query, "provider", fake_provider)
    monkeypatch.setattr(revenue_query, "reserve", reserve)
    monkeypatch.setattr(revenue_query, "settle", settle)
    return create, reserve, settle


class RevenueClient:
    def __init__(self, endpoint: FastAPI) -> None:
        self.endpoint = endpoint

    def post(
        self, path: str, *, headers: dict[str, str], json: dict[str, str]
    ) -> httpx2.Response:
        async def send() -> httpx2.Response:
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.endpoint), base_url=origin
            ) as client:
                return await client.post(path, headers=headers, json=json)

        return asyncio.run(send())


@pytest.fixture
def authorized_endpoint(monkeypatch: pytest.MonkeyPatch) -> RevenueClient:
    endpoint = FastAPI()
    endpoint.include_router(revenue_query.router, prefix="/api")

    async def actor() -> SimpleNamespace:
        return SimpleNamespace(id=uuid4())

    async def database() -> Mock:
        return Mock(spec=Session)

    async def origin_check(request: Request) -> None:
        require_origin(request)

    async def run_inline(
        function: Callable[Parameters, Result],
        *args: Parameters.args,
        **kwargs: Parameters.kwargs,
    ) -> Result:
        return function(*args, **kwargs)

    endpoint.dependency_overrides[administrator] = actor
    endpoint.dependency_overrides[db_session] = database
    endpoint.dependency_overrides[require_origin] = origin_check
    monkeypatch.setattr(revenue_query, "run_in_threadpool", run_inline)
    monkeypatch.setenv("APP_ORIGIN", origin)
    return RevenueClient(endpoint)


@requires_db
@pytest.mark.parametrize("demo,expected", [(None, 1234), (False, 234)])
def test_fresh_admin_answer_matches_report_and_settles_priced_usage(
    checkout_data: tuple[TestClient, str, list[int]],
    till: Till,
    model: tuple[AsyncMock, Mock, Mock],
    monkeypatch: pytest.MonkeyPatch,
    demo: bool | None,
    expected: int,
) -> None:
    clock = datetime.combine(
        date(2072, 3 if demo is None else 5, 10), time(12), local_time
    )
    monkeypatch.setattr(revenue, "database_time", lambda db: clock)
    till.sell(clock, [(till.stores[0], 234)], currency="USD")
    till.sell(
        clock,
        [(till.stores[0], 1000)],
        currency="USD",
        email=f"revenue-query-{demo}@{demo_activity_domain}",
    )
    till.db.commit()
    admin = TestClient(app, base_url=origin)
    staff_login(admin, None)
    body: dict[str, str | bool] = {"question": question}
    if demo is not None:
        body["demo"] = demo
    response = admin.post(path, headers=headers, json=body)
    assert response.status_code == 200, response.text
    report = admin.get("/api/admin/revenue/report", params={"demo": demo is not False})
    assert report.status_code == 200, report.text
    figures = report.json()
    assert response.json()["answer"] == {
        "metric": "net_revenue",
        "first_day": figures["first_day"],
        "last_day": figures["last_day"],
        "currencies": [{"currency": "USD", "value": expected}],
    }
    assert figures["currencies"][0]["current"]["net_minor"] == expected
    assert response.headers["Cache-Control"] == "no-store"
    create, reserve, settle = model
    create.assert_awaited_once()
    assert reserve.call_args.args[2] >= 41_750
    settle.assert_called_once_with(reserve.return_value, 41_750)


@pytest.mark.parametrize(
    "asked",
    [
        "Net revenue this week?",
        "Doanh thu tuần này?",
        "Net revenue in the last 30 days and this week?",
        "Net revenue in the last 30 days for buyer@example.test?",
    ],
)
def test_unsupported_or_private_question_never_reaches_provider(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
    asked: str,
) -> None:
    response = authorized_endpoint.post(path, headers=headers, json={"question": asked})
    assert response.status_code == 200
    assert response.json() == {"understood": False, "answer": None}
    model[0].assert_not_awaited()
    model[1].assert_not_called()


@pytest.mark.parametrize("blocks", [[], [selection("12w")], [selection(), selection()]])
def test_bad_model_selection_never_returns_prose_or_figures(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
    blocks: list[SimpleNamespace],
) -> None:
    create, _, _ = model
    create.return_value.content = [
        SimpleNamespace(type="text", text="Invented sales: $999"),
        *blocks,
    ]
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == 200
    assert response.json() == {"understood": False, "answer": None}


def test_budget_refusal_never_calls_provider(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
) -> None:
    create, reserve, settle = model
    reserve.side_effect = lambda principal, address, maximum: (
        "budget" if maximum > 40_000 else reserve.return_value
    )
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == 503
    create.assert_not_awaited()
    settle.assert_not_called()


def test_provider_failure_settles_and_does_not_return_figures(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
) -> None:
    create, reserve, settle = model
    create.side_effect = anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://example.test")
    )
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "ai_unavailable"}}
    settle.assert_called_once_with(reserve.return_value, reserve.call_args.args[2])


@requires_db
def test_session_revoked_during_provider_call_never_gets_figures(
    checkout_data: tuple[TestClient, str, list[int]],
    model: tuple[AsyncMock, Mock, Mock],
) -> None:
    admin = TestClient(app, base_url=origin)
    principal = staff_login(admin, None)
    create, _, _ = model
    reply: SimpleNamespace = create.return_value

    def revoke(**kwargs: object) -> SimpleNamespace:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(LoginSession).where(LoginSession.user_id == principal))
        return reply

    create.side_effect = revoke
    response = admin.post(path, headers=headers, json={"question": question})
    assert response.status_code == 401
    assert "answer" not in response.json()


@requires_db
def test_guests_get_401(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    with TestClient(app, base_url=origin) as guest:
        response = guest.post(
            "/api/admin/revenue/ask",
            headers=headers,
            json={"question": "tuần này bán được bao nhiêu"},
        )
        assert response.status_code == 401


@requires_db
def test_staff_get_403(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    staff = TestClient(app, base_url=origin)
    staff_login(staff, checkout_data[2][0])
    response = staff.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "tuần này bán được bao nhiêu"},
    )
    assert response.status_code == 403


def test_question_too_long(authorized_endpoint: RevenueClient) -> None:
    response = authorized_endpoint.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "x" * 501},
    )
    assert response.status_code == 422


def test_no_key_returns_503(
    authorized_endpoint: RevenueClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    response = authorized_endpoint.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "Doanh thu 30 ngày qua?"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ai_unavailable"
