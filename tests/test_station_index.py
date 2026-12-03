"""Corridor search tests on a straight route along the equator.

At the equator one degree of longitude or latitude is 69.09 miles, which makes the
expected distances easy to check by hand.
"""

import numpy as np
import pytest

from routing.services.station_index import StationIndex, StationRecord

MILES_PER_DEGREE = 69.09


def station(id: int, lat: float, lon: float, price: float = 3.0) -> StationRecord:
    return StationRecord(
        id=id, name=f"S{id}", address="", city="", state="", lat=lat, lon=lon, price=price
    )


# Route from lon -100 to lon -95 on the equator: about 345 miles, only two vertices.
ROUTE_LAT = np.array([0.0, 0.0])
ROUTE_LON = np.array([-100.0, -95.0])


def test_finds_station_near_route_with_mile_marker_and_offset() -> None:
    # 1 degree along the route (69.1 mi), 0.05 degree off it (3.5 mi).
    index = StationIndex([station(1, lat=0.05, lon=-99.0)])
    [hit] = index.stations_along(ROUTE_LAT, ROUTE_LON, corridor_miles=10)
    assert hit.station.id == 1
    assert hit.mile == pytest.approx(MILES_PER_DEGREE, abs=1.0)
    assert hit.off_route_miles == pytest.approx(0.05 * MILES_PER_DEGREE, abs=0.1)


def test_excludes_stations_outside_corridor() -> None:
    index = StationIndex([station(1, lat=0.5, lon=-98.0)])  # 34.5 miles off the route
    assert index.stations_along(ROUTE_LAT, ROUTE_LON, corridor_miles=10) == []


def test_excludes_stations_beyond_route_ends() -> None:
    index = StationIndex([station(1, lat=0.0, lon=-90.0)])  # 345 miles past the finish
    assert index.stations_along(ROUTE_LAT, ROUTE_LON, corridor_miles=10) == []


def test_results_are_ordered_by_mile() -> None:
    index = StationIndex(
        [station(1, 0.01, -96.0), station(2, 0.01, -99.0), station(3, 0.01, -97.5)]
    )
    hits = index.stations_along(ROUTE_LAT, ROUTE_LON, corridor_miles=5)
    assert [h.station.id for h in hits] == [2, 3, 1]


def test_empty_index_returns_nothing() -> None:
    assert StationIndex([]).stations_along(ROUTE_LAT, ROUTE_LON, corridor_miles=10) == []


def test_station_on_corridor_edge_is_included_just_inside() -> None:
    # 9.9 and 10.1 miles north of the route, mid-way along it.
    index = StationIndex(
        [station(1, 9.9 / MILES_PER_DEGREE, -97.5), station(2, 10.1 / MILES_PER_DEGREE, -97.5)]
    )
    assert [h.station.id for h in index.stations_along(ROUTE_LAT, ROUTE_LON, 10)] == [1]


@pytest.mark.django_db
def test_index_loads_stations_from_database() -> None:
    from routing.models import FuelStation
    from routing.services.station_index import get_station_index

    FuelStation.objects.create(
        opis_id=5, name="A", address="I-1", city="X", state="TX",
        retail_price="3.12345678", lat=0.01, lon=-99.0, geocode_source="gazetteer",
    )  # fmt: skip
    get_station_index.cache_clear()
    try:
        index = get_station_index()
        assert len(index) == 1
        assert index.stations[0].price == pytest.approx(3.12345678)
    finally:
        get_station_index.cache_clear()
