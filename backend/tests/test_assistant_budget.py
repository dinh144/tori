from datetime import date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import Table, create_engine, event
from sqlalchemy.orm import Session

from tori import assistant_budget
from tori.assistant_budget import Reservation
from tori.models import (
    AssistantAddressKey,
    AssistantDailySpend,
    AssistantDailyTurn,
    AssistantSetting,
)
from tori.rates import local_time

today = date(2027, 1, 2)


@pytest.fixture
def budget(monkeypatch: pytest.MonkeyPatch) -> Session:
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def skip_postgres_timeout(
        connection: object,
        cursor: object,
        sql: str,
        parameters: object,
        context: object,
        many: bool,
    ) -> tuple[str, object]:
        if sql.startswith("SET LOCAL statement_timeout"):
            sql = "SELECT 1"
        return sql, parameters

    for model in (
        AssistantSetting,
        AssistantDailySpend,
        AssistantDailyTurn,
        AssistantAddressKey,
    ):
        table = model.__table__
        assert isinstance(table, Table)
        table.create(engine)
    monkeypatch.setattr(assistant_budget, "database_engine", lambda: engine)
    monkeypatch.setattr(
        assistant_budget,
        "database_time",
        lambda _: datetime(2027, 1, 2, 12, tzinfo=local_time),
    )
    with Session(engine) as db, db.begin():
        db.add_all(
            [
                AssistantSetting(
                    id=1, enabled=False, daily_nanodollars=10, monthly_nanodollars=15
                ),
                AssistantDailySpend(day=date(2027, 1, 1), nanodollars=5),
                AssistantDailySpend(day=today, nanodollars=0),
            ]
        )
    return Session(engine)


@pytest.mark.parametrize("cap", ["daily_nanodollars", "monthly_nanodollars"])
def test_only_customer_assistant_obeys_switch_and_all_share_caps(
    budget: Session, cap: str
) -> None:
    with budget, budget.begin():
        settings = budget.get(AssistantSetting, 1)
        assert settings is not None
        setattr(settings, cap, None)

    reserve = assistant_budget.reserve
    staff = uuid4()
    assert reserve(uuid4(), "192.0.2.1", 1) == "disabled"
    scan = reserve(None, "192.0.2.1", 3, customer_assistant=False)
    assert isinstance(scan, Reservation)
    revenue = reserve(staff, "192.0.2.2", 7, customer_assistant=False)
    assert isinstance(revenue, Reservation)
    for principal in (None, staff):
        assert reserve(principal, "192.0.2.3", 1, customer_assistant=False) == "budget"
    with budget, budget.begin():
        settings = budget.get(AssistantSetting, 1)
        assert settings is not None
        settings.enabled = True
    assert reserve(uuid4(), "192.0.2.3", 1) == "budget"


@pytest.mark.parametrize("existing_turn", [False, True])
def test_refunded_scan_turn_leaves_room_for_chat(
    budget: Session, monkeypatch: pytest.MonkeyPatch, existing_turn: bool
) -> None:
    with budget, budget.begin():
        settings = budget.get(AssistantSetting, 1)
        assert settings is not None
        settings.enabled = True
    monkeypatch.setenv("TORI_CHAT_PER_DAY", "2" if existing_turn else "1")
    reserve = assistant_budget.reserve
    address = "192.0.2.1"
    if existing_turn:
        assert isinstance(reserve(uuid4(), address, 1), Reservation)
    scan = reserve(None, address, 1, customer_assistant=False)
    assert isinstance(scan, Reservation)
    assert reserve(uuid4(), address, 1) == "address_limit"
    assistant_budget.settle(scan, 0, return_address_turn=True)
    assert isinstance(reserve(uuid4(), address, 1), Reservation)
    assert reserve(uuid4(), address, 1) == "address_limit"
    with budget:
        spend = budget.get(AssistantDailySpend, today)
        usage = budget.get(AssistantDailyTurn, (today, scan.network))
        assert spend is not None and usage is not None
        assert spend.nanodollars == usage.nanodollars == (2 if existing_turn else 1)
