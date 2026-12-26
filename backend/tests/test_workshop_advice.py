import json
from collections.abc import Iterator

import pytest
import test_checkout
from fake_claude import Server
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from test_checkout import headers

from tori import assistant_ai, workshop_advice
from tori.db import database_engine
from tori.models import (
    AssistantAddressKey,
    AssistantDailySpend,
    AssistantSetting,
    AssistantTurn,
    LoginLimit,
    Service,
)

Data = tuple[TestClient, str, list[int]]
checkout_data = test_checkout.checkout_data


@pytest.fixture
def client(checkout_data: Data) -> Iterator[TestClient]:
    """The tests share one address and one day, so each starts with nothing counted."""
    with Session(database_engine()) as db, db.begin():
        for table in (LoginLimit, AssistantAddressKey, AssistantTurn):
            db.execute(delete(table))
        db.execute(update(AssistantDailySpend).values(nanodollars=0))
    yield checkout_data[0]
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(AssistantTurn))
        db.execute(update(AssistantDailySpend).values(nanodollars=0))
        db.execute(
            update(Service).where(Service.code == "fit-basics").values(active=True)
        )


def use(monkeypatch: pytest.MonkeyPatch, server: Server) -> Server:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "mock-key")
    monkeypatch.setattr(assistant_ai, "provider", server.connect)
    return server


def ask(client: TestClient, problem: str = "yên cao quá") -> Response:
    return client.post(
        "/api/workshop/suggestion", headers=headers, json={"problem": problem}
    )


def last_turn() -> tuple[str, str | None, int]:
    with Session(database_engine()) as db:
        turn = db.scalars(
            select(AssistantTurn).order_by(AssistantTurn.at.desc())
        ).first()
        assert turn is not None and turn.tools == ["suggest_service"]
        return turn.mode, turn.reason, turn.nanodollars


def spent() -> int:
    with Session(database_engine()) as db:
        return sum(db.scalars(select(AssistantDailySpend.nanodollars)))


def test_a_service_on_offer_is_suggested_and_private_data_stays_here(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = use(monkeypatch, Server([[" fit-basics\n"]]))
    response = ask(client, "yên cao quá, gọi 0901234567")
    assert response.status_code == 200, response.text
    assert response.json() == {"service": "fit-basics", "answered": True}
    assert response.headers["cache-control"] == "no-store"
    (sent,) = server.requests
    assert "0901234567" not in json.dumps(sent)
    assert "yên cao quá" in json.loads(sent["messages"][0]["content"])["problem"]
    assert "test-ride" not in sent["system"]
    assert last_turn() == ("model", None, spent())
    assert 0 < spent() < assistant_ai.MAX_ROUND_COST


@pytest.mark.parametrize(
    "reply",
    ["none", "", "test-ride", "no-such-service", "fit-basics, only 50.000 VND today"],
)
def test_any_other_reply_is_no_suggestion(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    use(monkeypatch, Server([[reply]]))
    assert ask(client).json() == {"service": None, "answered": reply != ""}


def test_a_service_that_is_switched_off_is_not_suggested(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Service).where(Service.code == "fit-basics").values(active=False)
        )
    server = use(monkeypatch, Server([["fit-basics"]]))
    assert ask(client).json() == {"service": None, "answered": True}
    assert "fit-basics" not in server.requests[0]["system"]


def test_a_provider_that_fails_or_is_slow_gives_none_and_is_charged_in_full(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Server([["fit-basics"]], status=529))
    assert ask(client).json() == {"service": None, "answered": False}
    most = assistant_ai.MAX_ROUND_COST
    assert last_turn() == ("fallback", "unavailable", most)
    monkeypatch.setattr(workshop_advice, "DEADLINE", 0.05)
    use(monkeypatch, Server([["fit-basics"]], delay=1))
    assert ask(client).json() == {"service": None, "answered": False}
    assert last_turn() == ("fallback", "timeout", most)
    assert spent() == 2 * most


def test_without_a_key_or_when_switched_off_or_over_the_cap_nothing_is_asked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ask(client).json() == {"service": None, "answered": False}
    assert last_turn() == ("fallback", "no_model", 0)
    server = use(monkeypatch, Server([["fit-basics"]]))
    with Session(database_engine()) as db:
        setting = db.get(AssistantSetting, 1)
        assert setting is not None
        before = {
            "enabled": setting.enabled,
            "daily_nanodollars": setting.daily_nanodollars,
        }
    try:
        for change, reason in (
            ({"enabled": False}, "disabled"),
            ({"enabled": True, "daily_nanodollars": 1}, "budget"),
        ):
            with Session(database_engine()) as db, db.begin():
                db.execute(update(AssistantSetting).values(**change))
            assert ask(client).json() == {"service": None, "answered": False}
            assert last_turn() == ("fallback", reason, 0)
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(update(AssistantSetting).values(**before))
    assert server.requests == []
    assert spent() == 0


def test_the_chat_limit_the_origin_and_the_length_are_checked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = use(monkeypatch, Server([["none"]]))
    assert ask(client, "  ").status_code == 422
    assert ask(client, "x" * 501).status_code == 422
    refused = client.post("/api/workshop/suggestion", json={"problem": "x"})
    assert refused.status_code == 403
    monkeypatch.setenv("TORI_CHAT_PER_MINUTE", "1")
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    statuses = [ask(client).status_code for _ in range(3)]
    assert statuses[0] == 200 and 429 in statuses
    assert len(server.requests) == statuses.count(200)
