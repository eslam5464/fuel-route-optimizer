"""Plan a trip: resolve locations, route, find stations, choose stops.

This is the only place that knows the order of the phases. Views call `plan_trip`
and serialize what it returns; services below it know nothing about HTTP.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from django.conf import settings
from django.core.cache import cache

from routing.services.geo import simplify_polyline
from routing.services.geocoding import ResolvedLocation, resolve_location
from routing.services.optimizer import FuelPlan, Station, plan_fuel_stops
from routing.services.providers import LatLon, Route, RoutingProvider, get_provider
from routing.services.station_index import StationOnRoute, get_station_index

logger = logging.getLogger(__name__)


@dataclass
class TripPlan:
    """Everything the API response needs for one trip.

    Attributes:
        start: The resolved start location.
        finish: The resolved finish location.
        route: The simplified route geometry and its driving distance.
        stations_on_route: Candidate stations near the route, by station ID, so the
            response can add name, address and offset to each fuel stop.
        fuel: The chosen stops and the totals.
        provider: Name of the routing provider used.
        route_cache_hit: True when the route came from the cache (no routing call).
        external_calls: HTTP requests made to outside services for this trip.
        timings_ms: Milliseconds spent in each phase, plus "total".
    """

    start: ResolvedLocation
    finish: ResolvedLocation
    route: Route
    stations_on_route: dict[int, StationOnRoute]
    fuel: FuelPlan
    provider: str
    route_cache_hit: bool
    external_calls: int
    timings_ms: dict[str, float] = field(default_factory=dict)


class _Timer:
    """Collects the wall-clock time of named phases.

    Attributes:
        timings_ms: Phase name to elapsed milliseconds, rounded to 0.01 ms.
    """

    def __init__(self) -> None:
        self.timings_ms: dict[str, float] = {}

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        """Time the code inside the `with` block and store it under `name`.

        Args:
            name: Phase name, used as the key in `timings_ms`.

        Yields:
            Nothing; the block runs while the timer is open.
        """
        started = time.perf_counter()
        try:
            yield
        finally:
            self.timings_ms[name] = round((time.perf_counter() - started) * 1000, 2)


def plan_trip(
    start_text: str, finish_text: str, provider: RoutingProvider | None = None
) -> TripPlan:
    """Plan the cheapest fuel stops for a trip between two US locations.

    Args:
        start_text: Start as "lat,lon", "City, ST" or a free-text address.
        finish_text: Finish, in the same forms.
        provider: Routing provider to use; defaults to the one chosen by settings.

    Returns:
        The route, the fuel plan, the external call count and the phase timings.

    Raises:
        LocationNotFoundError: If a location cannot be resolved or is outside the USA.
        GeocodingUnavailableError: If a location needs a geocoder and the provider
            has none (OSRM).
        RoutingError: If the provider fails or finds no route.
        NoStationInRangeError: If some stretch of the route is longer than the
            truck can drive between stations.
    """
    provider = provider or get_provider()
    timer = _Timer()
    started = time.perf_counter()

    with timer.phase("geocode"):
        start = resolve_location(start_text, provider)
        finish = resolve_location(finish_text, provider)

    with timer.phase("routing"):
        route, cache_hit = _cached_route(provider, start.point, finish.point)

    with timer.phase("station_search"):
        index = get_station_index()
        on_route = index.stations_along(route.lat, route.lon, settings.CORRIDOR_MILES)

    with timer.phase("optimize"):
        fuel = _optimize(on_route, route.distance_miles)

    timer.timings_ms["total"] = round((time.perf_counter() - started) * 1000, 2)
    external_calls = start.external_calls + finish.external_calls + (0 if cache_hit else 1)
    logger.info(
        "trip %r -> %r: %.0f mi, %d candidate stations, %d stops, %d external calls, %s",
        start_text,
        finish_text,
        route.distance_miles,
        len(on_route),
        len(fuel.stops),
        external_calls,
        timer.timings_ms,
    )
    return TripPlan(
        start=start,
        finish=finish,
        route=route,
        stations_on_route={s.station.id: s for s in on_route},
        fuel=fuel,
        provider=provider.name,
        route_cache_hit=cache_hit,
        external_calls=external_calls,
        timings_ms=timer.timings_ms,
    )


def _cached_route(provider: RoutingProvider, start: LatLon, finish: LatLon) -> tuple[Route, bool]:
    """Return the simplified route between two points, from the cache when possible.

    The key uses the resolved coordinates (5 decimals, about 1 m), so "Chicago, IL"
    and "chicago, illinois" share an entry.

    Args:
        provider: Provider to ask on a cache miss.
        start: Resolved start point.
        finish: Resolved finish point.

    Returns:
        The route, and True when it came from the cache.

    Raises:
        RoutingError: If the provider fails on a cache miss.
    """
    key = f"route:{provider.name}:{start.lat:.5f},{start.lon:.5f}:{finish.lat:.5f},{finish.lon:.5f}"
    route = cache.get(key)
    if route is not None:
        return route, True
    full = provider.route(start, finish)  # the one routing call
    # Simplify once, before caching: the map and the corridor search both work on a
    # line within about 30 m of the original. New York to Los Angeles measured
    # 35,367 points before and 3,330 after (about 90% fewer).
    keep = simplify_polyline(full.lat, full.lon, settings.ROUTE_SIMPLIFY_TOLERANCE_MILES)
    route = Route(lat=full.lat[keep], lon=full.lon[keep], distance_miles=full.distance_miles)
    cache.set(key, route, settings.ROUTE_CACHE_TIMEOUT_SECONDS)
    return route, False


def _optimize(on_route: list[StationOnRoute], route_miles: float) -> FuelPlan:
    """Run the fuel-stop optimizer with the truck settings.

    Args:
        on_route: Candidate stations with their mile markers.
        route_miles: Route length in miles.

    Returns:
        The chosen stops and the totals.

    Raises:
        NoStationInRangeError: If some stretch is longer than the truck can drive.
    """
    capacity_gallons = settings.TANK_RANGE_MILES / settings.MILES_PER_GALLON
    stations = [Station(id=s.station.id, mile=s.mile, price=s.station.price) for s in on_route]
    # When starting fuel is costed, price it like the first station on the route:
    # the closest real price to where the tank was last filled.
    start_price = on_route[0].station.price if settings.COST_START_FUEL and on_route else None
    return plan_fuel_stops(
        stations,
        route_miles,
        tank_range_miles=settings.TANK_RANGE_MILES,
        mpg=settings.MILES_PER_GALLON,
        start_fuel_gallons=capacity_gallons * settings.START_FUEL_FRACTION,
        start_fuel_price=start_price,
    )
