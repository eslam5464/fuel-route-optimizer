"""Planner tests: phases wired together, call counting and the route cache.

No database and no network: the provider is a fake and the station index is
built in memory. Inputs are "lat,lon" so location resolution makes no call.
"""

from collections.abc import Iterator
from contextlib import AbstractContextManager
from unittest.mock import patch

import numpy as np
import pytest
from django.core.cache import cache

from routing.services.optimizer import NoStationInRangeError
from routing.services.planner import plan_trip
from routing.services.providers import LatLon, Route
from routing.services.station_index import StationIndex, StationRecord

START, FINISH = "35.0,-100.0", "35.0,-88.0"  # about 680 miles due east


class FakeProvider:
    """Straight route along latitude 35, 700 road-miles long."""

    name = "fake"

    def __init__(self) -> None:
        self.route_calls = 0

    def route(self, start: LatLon, finish: LatLon) -> Route:
        self.route_calls += 1
        lon = np.linspace(start.lon, finish.lon, 50)
        return Route(lat=np.full(50, start.lat), lon=lon, distance_miles=700.0)

    def geocode(self, text: str) -> LatLon | None:
        raise AssertionError("lat,lon input must not be geocoded")


def station(id: int, lon: float, price: float) -> StationRecord:
    return StationRecord(
        id=id, name=f"S{id}", address="", city="", state="", lat=35.0, lon=lon, price=price
    )


@pytest.fixture(autouse=True)
def clear_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


def use_stations(*stations: StationRecord) -> AbstractContextManager[object]:
    return patch("routing.services.planner.get_station_index", return_value=StationIndex(stations))


def test_one_routing_call_then_cache_hit_with_zero_calls() -> None:
    provider = FakeProvider()
    with use_stations(station(1, lon=-94.86, price=3.0)):
        first = plan_trip(START, FINISH, provider)
        second = plan_trip(START, FINISH, provider)

    assert (first.external_calls, first.route_cache_hit) == (1, False)
    assert (second.external_calls, second.route_cache_hit) == (0, True)
    assert provider.route_calls == 1
    assert second.fuel == first.fuel


def test_plans_one_stop_and_reports_timings() -> None:
    # 700 miles on a 500-mile tank: one stop, at the only station (about mile 290).
    with use_stations(station(7, lon=-94.86, price=3.0)):
        trip = plan_trip(START, FINISH, FakeProvider())

    [stop] = trip.fuel.stops
    assert stop.station.id == 7
    assert 7 in trip.stations_on_route
    # Arrive with 500 - 290 = 210 miles of fuel and 410 miles to go: buy exactly
    # the missing 200 miles, which is 20 gallons at $3.00.
    assert stop.gallons == pytest.approx(20.0, abs=0.1)
    assert trip.fuel.total_cost == pytest.approx(60.0, abs=0.3)
    assert trip.provider == "fake"
    assert set(trip.timings_ms) == {"geocode", "routing", "station_search", "optimize", "total"}


def test_no_station_in_range_propagates() -> None:
    with use_stations(), pytest.raises(NoStationInRangeError):
        plan_trip(START, FINISH, FakeProvider())
