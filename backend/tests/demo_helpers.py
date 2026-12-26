import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, make_url, select, text
from sqlalchemy.orm import Session
from test_checkout import origin

from tori.db import Base, database_engine
from tori.demo import accounts
from tori.models import (
    Assessment,
    Booking,
    Service,
    SupportThread,
    TradeIn,
    WorkshopDay,
)
from tori.rates import local_time

backend = Path(__file__).resolve().parents[1]
secrets = {variable: f"{variable.lower()}-{uuid4().hex}" for *_, variable in accounts}


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if "TORI_TEST_DATABASE_URL" not in os.environ:
        pytest.skip("Set TORI_TEST_DATABASE_URL to a disposable PostgreSQL server")
    url = make_url(os.environ["TORI_TEST_DATABASE_URL"])
    name = f"tori_demo_{uuid4().hex}"
    server = create_engine(url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    try:
        monkeypatch.setenv(
            "DATABASE_URL", url.set(database=name).render_as_string(hide_password=False)
        )
        monkeypatch.setenv("APP_ORIGIN", origin)
        monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
        monkeypatch.delenv("STRIPE_LOG", raising=False)
        for variable in secrets:
            monkeypatch.delenv(variable, raising=False)
        yield
        database_engine().dispose()
    finally:
        with server.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        server.dispose()


def run(*command: str, **environment: str) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, "-m", *command],
        cwd=backend,
        env={**os.environ, **environment},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = done.stdout + done.stderr
    assert not any(secret in output for secret in environment.values())
    return done.returncode, output


def activity_counts() -> dict[str, int]:
    tables = (
        "orders",
        "order_history",
        "assessments",
        "desk_stock_movements",
        "refunds",
        "users",
        "sessions",
        "outbox_jobs",
        "reviews",
        "review_changes",
        "product_views",
    )
    with database_engine().connect() as db:
        return {
            table: db.scalar(text(f"SELECT count(*) FROM {table}")) or 0
            for table in tables
        }


def customer_rows(db: Session, visitor: UUID) -> list[tuple[list[Base], str]]:
    """Unsaved rows of a real customer without an order, and what the seed calls them."""
    booking = uuid4()
    day = db.scalars(select(WorkshopDay).order_by(WorkshopDay.day.desc())).first()
    service = db.get_one(Service, "repair-assessment")
    assert day is not None
    starts = datetime.combine(day.day, time(9), local_time)
    visit = Booking(
        id=booking,
        service_code=service.code,
        service_revision=service.revision,
        name=service.name_en,
        store_id=day.store_id,
        day=day.day,
        starts_at=starts,
        ends_at=starts + timedelta(minutes=30),
        state="booked",
        gross_minor=0,
        discount_minor=0,
        net_minor=0,
        policy={},
    )
    # A guest books without an account.
    assessment = Assessment(
        booking_id=booking,
        principal=uuid4(),
        request_key="real",
        request_data={},
        response_data={},
    )
    trade_in = TradeIn(
        user_id=visitor,
        store_id=day.store_id,
        request_key="real",
        bike="Bike",
        condition="Used",
        status="requested",
        requested_at=starts,
        updated_at=starts,
    )
    return [
        ([visit, assessment], "workshop bookings"),
        ([SupportThread(customer_id=visitor, first_id=uuid4())], "support chats"),
        ([trade_in], "trade-ins"),
    ]
