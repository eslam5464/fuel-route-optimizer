"""In-memory spatial index of fuel stations, built once per process.

Why in memory and not a database query per request: 6,621 stations fit in well
under a megabyte of numpy arrays. A KD-tree over them answers "which stations lie
within 10 miles of this route" in a few milliseconds with no database round trip,
and needs no PostGIS install. (PostGIS `ST_DWithin` on a geography column is the
natural production upgrade once the station list grows or changes often.)
"""

import functools
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.spatial import KDTree

from routing.services.geo import (
    FloatArray,
    chord_to_miles,
    miles_to_chord,
    resample_polyline,
    to_unit_vectors,
)

# Spacing of the points we sample along the route for the corridor search.
ROUTE_SAMPLE_STEP_MILES = 1.0


@dataclass(frozen=True)
class StationRecord:
    """The station fields the planner and the response need.

    Attributes:
        id: OPIS truck stop ID.
        name: Truck stop name.
        address: Highway and exit text.
        city: City.
        state: Two-letter state code.
        lat: Latitude in degrees.
        lon: Longitude in degrees.
        price: Price per gallon in USD.
    """

    id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lon: float
    price: float


@dataclass(frozen=True)
class StationOnRoute:
    """A station near the route, projected onto it.

    Attributes:
        station: The station.
        mile: Distance along the route from the start to the route point closest to
            the station. Accurate to half the sampling step (0.5 mile).
        off_route_miles: Great-circle distance from that route point to the station.
    """

    station: StationRecord
    mile: float
    off_route_miles: float


class StationIndex:
    """KD-tree over station positions on the unit sphere.

    Args:
        stations: Stations to index. The index does not change after it is built.

    Attributes:
        stations: The indexed stations; tree point i is stations[i].
    """

    def __init__(self, stations: Sequence[StationRecord]) -> None:
        self.stations = list(stations)
        lat = np.array([s.lat for s in self.stations], dtype=np.float64)
        lon = np.array([s.lon for s in self.stations], dtype=np.float64)
        self._points = to_unit_vectors(lat, lon)
        self._tree = KDTree(self._points) if self.stations else None

    def __len__(self) -> int:
        """Return the number of indexed stations."""
        return len(self.stations)

    def stations_along(
        self, route_lat: FloatArray, route_lon: FloatArray, corridor_miles: float
    ) -> list[StationOnRoute]:
        """Find the stations within `corridor_miles` of a route.

        1. Sample the route every mile.
        2. Ask the station KD-tree for stations within the corridor of each sample
           (a ball query per sample: O(P log N), never a scan of all stations).
        3. Project each candidate onto the route with a KD-tree of the samples:
           its nearest sample gives the mile marker and the off-route distance.

        Distance to the nearest sample overstates distance to the route line by at
        most sqrt(d^2 + 0.5^2) - d, about 0.01 mile at d = 10 miles, so a station on
        the corridor edge may be left out. That is the only approximation.

        Args:
            route_lat: Route vertex latitudes in degrees, start to finish.
            route_lon: Route vertex longitudes in degrees, start to finish.
            corridor_miles: Largest distance from the route for a station to count.

        Returns:
            Stations near the route, ordered by mile marker.
        """
        if self._tree is None or len(route_lat) < 2:
            return []
        lat, lon, sample_miles = resample_polyline(route_lat, route_lon, ROUTE_SAMPLE_STEP_MILES)
        route_points = to_unit_vectors(lat, lon)

        hits = self._tree.query_ball_point(
            route_points, r=miles_to_chord(corridor_miles), return_sorted=False
        )
        candidate_ids = np.unique(np.concatenate([np.asarray(h, dtype=np.intp) for h in hits]))
        if candidate_ids.size == 0:
            return []

        distances, nearest = KDTree(route_points).query(self._points[candidate_ids])
        off_route = chord_to_miles(distances)
        on_route = [
            StationOnRoute(
                station=self.stations[station_id],
                mile=float(sample_miles[sample]),
                off_route_miles=float(off),
            )
            for station_id, sample, off in zip(candidate_ids, nearest, off_route, strict=True)
            if off <= corridor_miles
        ]
        return sorted(on_route, key=lambda s: s.mile)


@functools.cache
def get_station_index() -> StationIndex:
    """Return the process-wide station index, loading it on first use.

    Cached for the life of the process. After re-running `load_stations`, restart the
    server (or call `get_station_index.cache_clear()`).

    Returns:
        Index of every FuelStation in the database.
    """
    # Imported here so StationIndex itself has no Django dependency.
    from routing.models import FuelStation

    rows = FuelStation.objects.values_list(
        "opis_id", "name", "address", "city", "state", "lat", "lon", "retail_price"
    )
    return StationIndex(
        [
            StationRecord(
                id=opis_id,
                name=name,
                address=address,
                city=city,
                state=state,
                lat=lat,
                lon=lon,
                price=float(price),
            )
            for opis_id, name, address, city, state, lat, lon, price in rows.iterator()
        ]
    )
