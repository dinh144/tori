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
from anyio import CancelScope
from anyio.lowlevel import checkpoint
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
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
from tori.assistant_budget import Reservation
from tori.auth import current_user, require_origin
from tori.db import database_engine, db_session, long_session
from tori.main import app
from tori.models import Session as LoginSession
from tori.models import User
from tori.rates import local_time

__all__ = ["checkout_data", "till"]

path = "/api/admin/revenue/ask"
question = "Net revenue in the last 30 days?"
P = ParamSpec("P")
T = TypeVar("T")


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

    reserve = Mock(return_value=Reservation(date(2027, 1, 2), 12_000_000, uuid4()))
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

    user = SimpleNamespace(id=uuid4(), role="admin")

    async def database() -> Mock:
        return Mock(spec=Session)

    async def origin_check(request: Request) -> None:
        require_origin(request)

    async def run_inline(
        function: Callable[P, T], *args: P.args, **kwargs: P.kwargs
    ) -> T:
        return function(*args, **kwargs)

    endpoint.dependency_overrides[db_session] = database
    endpoint.dependency_overrides[long_session] = database
    endpoint.dependency_overrides[require_origin] = origin_check
    monkeypatch.setattr(revenue_query, "run_in_threadpool", run_inline)
    monkeypatch.setattr(revenue_query, "current_user", lambda *_: user)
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
    assert reserve.call_args.kwargs == {"customer_assistant": False}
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
    reserve.return_value = "budget"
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


def test_revenue_asks_without_taking_a_shop_database_slot(
    authorized_endpoint: RevenueClient, model: tuple[AsyncMock, Mock, Mock]
) -> None:
    async def shop_slots_are_busy() -> None:
        pytest.fail("Revenue questions must not take a regular database slot")

    authorized_endpoint.endpoint.dependency_overrides[db_session] = shop_slots_are_busy
    model[0].return_value.content = []
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == 200
    model[0].assert_awaited_once()
    assert model[1].call_args.kwargs == {"customer_assistant": False}


@pytest.mark.parametrize(("role", "status"), [(None, 401), ("staff", 403)])
def test_revenue_refuses_unauthorized_call_before_reserving(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
    monkeypatch: pytest.MonkeyPatch,
    role: str | None,
    status: int,
) -> None:
    if role is not None:
        monkeypatch.setattr(revenue_query, "current_user", lambda *_: User(role=role))
    else:
        monkeypatch.setattr(revenue_query, "current_user", current_user)
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == status
    model[0].assert_not_awaited()
    model[1].assert_not_called()


@pytest.mark.parametrize("during", ["reservation", "provider"])
def test_cancelled_request_settles_reservation(
    model: tuple[AsyncMock, Mock, Mock],
    monkeypatch: pytest.MonkeyPatch,
    during: str,
) -> None:
    create, reserve, settle = model
    request = Request({"type": "http", "headers": []})
    user = User(id=uuid4(), role="admin")
    monkeypatch.setattr(revenue_query, "current_user", lambda *_: user)

    async def send() -> None:
        with Session() as db, CancelScope() as scope:

            async def run_and_cancel(
                function: Callable[P, T], *args: P.args, **kwargs: P.kwargs
            ) -> T:
                await checkpoint()
                result = function(*args, **kwargs)
                if during == "reservation" and function is reserve:
                    scope.cancel()
                    await checkpoint()
                return result

            async def cancelled_provider(**_: object) -> None:
                if during == "provider":
                    scope.cancel()
                await checkpoint()

            monkeypatch.setattr(revenue_query, "run_in_threadpool", run_and_cancel)
            create.side_effect = cancelled_provider
            await revenue_query.ask_revenue(
                revenue_query.Query(question=question), request, db, Response()
            )
        assert scope.cancelled_caught

    asyncio.run(send())
    settle.assert_called_once_with(reserve.return_value, reserve.return_value.maximum)


def test_settlement_database_error_preserves_provider_refusal(
    authorized_endpoint: RevenueClient, model: tuple[AsyncMock, Mock, Mock]
) -> None:
    create, _, settle = model
    create.side_effect = anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://example.test")
    )
    settle.side_effect = SQLAlchemyError("database unavailable")
    response = authorized_endpoint.post(
        path, headers=headers, json={"question": question}
    )
    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "ai_unavailable"}}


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


@pytest.mark.parametrize("key", [None, " \t"])
def test_missing_or_blank_key_returns_503_before_reserving(
    authorized_endpoint: RevenueClient,
    model: tuple[AsyncMock, Mock, Mock],
    monkeypatch: pytest.MonkeyPatch,
    key: str | None,
) -> None:
    if key is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY")
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    response = authorized_endpoint.post(
        "/api/admin/revenue/ask",
        headers=headers,
        json={"question": "Doanh thu 30 ngày qua?"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ai_unavailable"
    model[0].assert_not_awaited()
    model[1].assert_not_called()
