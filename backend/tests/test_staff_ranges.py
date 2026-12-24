import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from tori.main import app

too_big = 2**63  # past bigint; Postgres refused it with a 500 before the bound


@pytest.fixture
def unused_database(monkeypatch: pytest.MonkeyPatch) -> None:
    # The session never connects: the bound refuses first. Kept if a real database is set.
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get(
            "DATABASE_URL", "postgresql+psycopg://unused@127.0.0.1:1/unused"
        ),
    )


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", f"/api/admin/users?offset={too_big}"),
        ("GET", f"/api/admin/orders?offset={too_big}"),
        ("GET", f"/api/admin/stock/1?offset={too_big}"),
        ("GET", f"/api/admin/stock/{too_big}"),
        ("POST", f"/api/admin/stock/{too_big}"),
        ("GET", f"/api/admin/stock-balances/1?offset={too_big}"),
        ("GET", f"/api/admin/stock-balances/{too_big}"),
        ("GET", f"/api/admin/pickup-queue/{too_big}"),
        ("GET", f"/api/admin/pickup-calendar/{too_big}/2000-01-01"),
        ("GET", f"/api/admin/workshop-calendar/{too_big}/2000-01-01"),
    ],
)
def test_out_of_range_ids_are_refused_before_the_database(
    method: str, path: str, unused_database: None
) -> None:
    response = TestClient(app).request(
        method, path, headers={"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 422


# Fixed: every xdist worker must collect the same test names.
unknown = UUID(int=1)


# In UTC the first is already year 10000, and the second still year 0.
@pytest.mark.parametrize(
    "moment", ["9999-12-31T23:59:00-12:00", "0001-01-01T00:00:00+14:00"]
)
@pytest.mark.parametrize(
    ("method", "path", "field"),
    [
        ("GET", "/api/admin/pickup-calendar/1/{day}", "day"),
        ("GET", "/api/workshop/availability?store_id=1&service=x&day={day}", "day"),
        ("POST", "/api/bookings/assessments", "starts_at"),
        ("POST", f"/api/bookings/{unknown}/reschedule", "starts_at"),
        ("POST", f"/api/admin/bookings/{unknown}/reschedule", "starts_at"),
        ("POST", f"/api/admin/bookings/{unknown}/quotes", "starts_at"),
        ("POST", "/api/cart/services", "starts_at"),
        ("PUT", f"/api/cart/services/{unknown}", "starts_at"),
        ("POST", "/api/admin/pickup-slots", "starts_at"),
        ("POST", "/api/admin/pickup-slots", "ends_at"),
        ("PUT", "/api/admin/pickup-slots/1", "ends_at"),
    ],
)
def test_dates_at_the_calendars_ends_are_refused(
    method: str, path: str, field: str, moment: str, unused_database: None
) -> None:
    response = TestClient(app).request(
        method,
        path.format(day=moment[:10]),
        headers={"Origin": "http://localhost:5173"},
        json={field: moment},
    )
    assert response.status_code == 422
    assert "Date out of range" in {
        issue["msg"].removeprefix("Value error, ")
        for issue in response.json()["detail"]
        if issue["loc"][-1] == field
    }
