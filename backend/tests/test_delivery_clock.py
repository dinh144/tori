"""Where a simulated parcel is at a given moment, without a database."""

from datetime import UTC, datetime, timedelta

import pytest

from tori.delivery_trips import (
    destination,
    elapsed,
    length,
    moments,
    point,
    routes,
    settle,
    skip,
    trip_seconds,
)
from tori.models import DeliveryTrip

start = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def after(seconds: float) -> datetime:
    return start + timedelta(seconds=seconds)


def trip(seconds: int = 100) -> DeliveryTrip:
    return DeliveryTrip(
        duration_seconds=seconds,
        started_at=start,
        base_seconds=0.0,
        moved_at=start,
        speed=1,
        paused=False,
    )


def test_a_trip_runs_from_the_start_to_the_door_and_stops_there() -> None:
    row = trip()
    # A clock that steps back never moves the parcel back past the start.
    assert elapsed(row, after(-5)) == 0
    assert elapsed(row, after(0)) == 0
    assert elapsed(row, after(25)) == 25
    assert elapsed(row, after(100)) == elapsed(row, after(5000)) == 100
    assert moments(row, after(7)) == {"on_way": None, "near": None, "arrived": None}
    assert moments(row, after(90)) == {
        "on_way": after(8),
        "near": after(85),
        "arrived": None,
    }
    assert moments(row, after(5000))["arrived"] == after(100)


def test_a_pause_holds_the_place_and_keeps_the_times_already_passed() -> None:
    row = trip()
    settle(row, after(20))
    row.paused = True
    assert elapsed(row, after(4000)) == 20
    settle(row, after(4000))
    row.paused = False
    assert elapsed(row, after(4010)) == 30
    times = moments(row, after(4070))
    assert times["on_way"] == after(8)
    assert times["near"] == after(4065)


def test_a_faster_speed_counts_from_the_moment_it_is_chosen() -> None:
    row = trip()
    settle(row, after(10))
    row.speed = 10
    assert elapsed(row, after(12)) == 30
    assert moments(row, after(20))["arrived"] == after(19)
    settle(row, after(12))
    row.speed = 1
    assert elapsed(row, after(13)) == 31


def test_next_step_jumps_to_the_start_of_the_step_that_has_not_begun() -> None:
    row = trip()
    assert [skip(row, after(second)) for second in (1, 2, 3, 4)] == [
        "on_way",
        "near",
        "arrived",
        None,
    ]
    assert moments(row, after(10)) == {
        "on_way": after(1),
        "near": after(2),
        "arrived": after(3),
    }
    assert elapsed(row, after(10)) == 100


def test_a_true_to_life_trip_takes_half_an_hour_to_an_hour() -> None:
    assert trip_seconds("demo", 9_000) == 120
    assert trip_seconds("real", 500) == 30 * 60
    assert trip_seconds("real", 10_000) == 2500
    assert trip_seconds("real", 90_000) == 60 * 60
    assert 30 * 60 <= trip_seconds("real", None) <= 60 * 60


def test_the_place_on_the_road_follows_the_distance_covered() -> None:
    # Two legs of the same length, then one twice as long, along one meridian.
    line = [(105.0, 21.0), (105.0, 21.01), (105.0, 21.02), (105.0, 21.04)]
    assert point(line, 0) == line[0]
    assert point(line, 1) == line[-1]
    assert point(line, 0.25) == pytest.approx((105.0, 21.01))
    assert point(line, 0.75) == pytest.approx((105.0, 21.03))
    assert point([line[0], line[0]], 0.5) == line[0]


def test_every_route_leaves_its_store_and_stays_inside_its_city() -> None:
    places = {store: city["places"] for store, city in routes().items()}
    assert set(places) == {"hanoi", "hcmc"}
    for store, city in routes().items():
        west, south, east, north = city["bounds"]
        assert len(city["places"]) > 50
        for name in city["places"]:
            route = destination(store, name)
            assert route is not None
            assert length(route) > 100, name
            for lng, lat in route:
                assert west <= lng <= east and south <= lat <= north, name
            # Every trip starts at the same door, give or take the kerb.
            assert abs(route[0][0] - city["store"][0]) < 0.002, name
            assert abs(route[0][1] - city["store"][1]) < 0.002, name
    assert destination("hanoi", "Phường Bến Thành") is None
