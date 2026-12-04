"""Request validation and response shapes for the route and place search APIs.

Each serializer has a TypedDict with the same fields. The serializer validates and
renders at runtime; the TypedDict lets mypy check the code that builds the data.
"""

from typing import Literal, TypedDict

from django.conf import settings
from rest_framework import serializers

from routing.services.geocoding import ResolvedLocation
from routing.services.optimizer import FuelStop
from routing.services.planner import TripPlan
from routing.services.providers import Route
from routing.services.station_index import StationOnRoute

_LOCATION_HELP = "'City, ST', 'lat,lon', or a US address (an address needs ORS_API_KEY)."


# --- Request -----------------------------------------------------------------------


class RouteRequestData(TypedDict):
    """Validated input of a route request.

    Attributes:
        start: Start location text.
        finish: Finish location text.
    """

    start: str
    finish: str


class RouteRequestSerializer(serializers.Serializer[RouteRequestData]):
    """Validate the start and finish of a route request.

    Attributes:
        start: Start location text.
        finish: Finish location text.
    """

    start = serializers.CharField(max_length=200, help_text=_LOCATION_HELP)
    finish = serializers.CharField(max_length=200, help_text=_LOCATION_HELP)

    def validate(self, attrs: RouteRequestData) -> RouteRequestData:
        """Reject a trip whose start and finish are the same text.

        Args:
            attrs: The validated fields.

        Returns:
            The fields unchanged.

        Raises:
            serializers.ValidationError: If start and finish match, ignoring case
                and surrounding spaces.
        """
        if attrs["start"].strip().lower() == attrs["finish"].strip().lower():
            raise serializers.ValidationError("start and finish must be different places.")
        return attrs


# --- Response ----------------------------------------------------------------------
# Declared field by field so the contract is explicit and checked on the way out.


class LocationData(TypedDict):
    """A resolved start or finish.

    Attributes:
        query: The text the client sent.
        display_name: Matched "Place, ST", the coordinates, or the query text for a
            geocoded address.
        lat: Latitude in degrees.
        lon: Longitude in degrees.
        resolved_by: "coordinates", "local", or the provider name when geocoded.
    """

    query: str
    display_name: str
    lat: float
    lon: float
    resolved_by: str


class LocationSerializer(serializers.Serializer[LocationData]):
    """Render a LocationData."""

    query = serializers.CharField()
    display_name = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    resolved_by = serializers.CharField()


class LineStringData(TypedDict):
    """A GeoJSON LineString.

    Attributes:
        type: Always "LineString".
        coordinates: [lon, lat] pairs, start to finish.
    """

    type: Literal["LineString"]
    coordinates: list[list[float]]


class LineStringSerializer(serializers.Serializer[LineStringData]):
    """Render a LineStringData."""

    type = serializers.CharField()
    coordinates = serializers.ListField(child=serializers.ListField(child=serializers.FloatField()))


class RouteData(TypedDict):
    """The route.

    Attributes:
        distance_miles: Driving distance reported by the provider.
        geometry: The simplified route line.
    """

    distance_miles: float
    geometry: LineStringData


class RouteSerializer(serializers.Serializer[RouteData]):
    """Render a RouteData."""

    distance_miles = serializers.FloatField()
    geometry = LineStringSerializer()


class FuelStopData(TypedDict):
    """One purchase.

    Attributes:
        stop_number: 1-based position in driving order.
        station_id: OPIS truck stop ID.
        name: Truck stop name.
        address: Highway and exit text.
        city: City.
        state: Two-letter state code.
        lat: Station latitude (city centroid).
        lon: Station longitude (city centroid).
        mile_marker: Miles from the start along the route.
        off_route_miles: Distance from the route to the station.
        price_per_gallon: Price in USD.
        gallons: Gallons to buy.
        cost: gallons * price_per_gallon, in USD.
    """

    stop_number: int
    station_id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lon: float
    mile_marker: float
    off_route_miles: float
    price_per_gallon: float
    gallons: float
    cost: float


class FuelStopSerializer(serializers.Serializer[FuelStopData]):
    """Render a FuelStopData."""

    stop_number = serializers.IntegerField()
    station_id = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    mile_marker = serializers.FloatField()
    off_route_miles = serializers.FloatField()
    price_per_gallon = serializers.FloatField()
    gallons = serializers.FloatField()
    cost = serializers.FloatField()


class SummaryData(TypedDict):
    """Trip totals and the assumptions they were computed with.

    Attributes:
        total_gallons: Gallons bought, plus the starting fuel when it is costed.
        total_cost: Cost of those gallons, in USD.
        number_of_stops: Number of fuel stops.
        mpg: Miles per gallon assumed.
        tank_range_miles: Miles on a full tank.
        start_fuel_gallons: Fuel in the tank at departure.
        start_fuel_costed: Whether the starting fuel is included in the cost.
        start_fuel_cost: Cost charged for the starting fuel (0 when not costed).
        corridor_miles: How far from the route a station may be.
        stations_considered: Stations found within the corridor.
    """

    total_gallons: float
    total_cost: float
    number_of_stops: int
    mpg: float
    tank_range_miles: float
    start_fuel_gallons: float
    start_fuel_costed: bool
    start_fuel_cost: float
    corridor_miles: float
    stations_considered: int


class SummarySerializer(serializers.Serializer[SummaryData]):
    """Render a SummaryData."""

    total_gallons = serializers.FloatField()
    total_cost = serializers.FloatField()
    number_of_stops = serializers.IntegerField()
    mpg = serializers.FloatField()
    tank_range_miles = serializers.FloatField()
    start_fuel_gallons = serializers.FloatField()
    start_fuel_costed = serializers.BooleanField()
    start_fuel_cost = serializers.FloatField()
    corridor_miles = serializers.FloatField()
    stations_considered = serializers.IntegerField()


class MetaData(TypedDict):
    """How the answer was produced.

    Attributes:
        provider: Routing provider name.
        external_calls: HTTP requests made to outside services.
        route_cache_hit: True when the route came from the cache.
        timings_ms: Milliseconds per phase, plus "total".
    """

    provider: str
    external_calls: int
    route_cache_hit: bool
    timings_ms: dict[str, float]


class MetaSerializer(serializers.Serializer[MetaData]):
    """Render a MetaData."""

    provider = serializers.CharField()
    external_calls = serializers.IntegerField()
    route_cache_hit = serializers.BooleanField()
    timings_ms = serializers.DictField(child=serializers.FloatField())


class TripResponseData(TypedDict):
    """The full response body of the route API.

    Attributes:
        start: The resolved start.
        finish: The resolved finish.
        route: Distance and geometry.
        fuel_stops: Purchases in driving order.
        summary: Totals and assumptions.
        meta: Provider, external calls, cache hit and timings.
    """

    start: LocationData
    finish: LocationData
    route: RouteData
    fuel_stops: list[FuelStopData]
    summary: SummaryData
    meta: MetaData


class TripResponseSerializer(serializers.Serializer[TripResponseData]):
    """Render a TripResponseData."""

    start = LocationSerializer()
    finish = LocationSerializer()
    route = RouteSerializer()
    fuel_stops = FuelStopSerializer(many=True)
    summary = SummarySerializer()
    meta = MetaSerializer()


def trip_to_dict(plan: TripPlan) -> TripResponseData:
    """Flatten a TripPlan into the response shape.

    Money is rounded to cents, prices to 0.1 cent, miles to 0.1 mile.

    Args:
        plan: The planned trip.

    Returns:
        The response body, ready for TripResponseSerializer.
    """
    stops = [
        _fuel_stop(number, stop, plan.stations_on_route[stop.station.id])
        for number, stop in enumerate(plan.fuel.stops, start=1)
    ]
    return TripResponseData(
        start=_location(plan.start),
        finish=_location(plan.finish),
        route=_route(plan.route),
        fuel_stops=stops,
        summary=SummaryData(
            total_gallons=round(plan.fuel.total_gallons, 2),
            total_cost=round(plan.fuel.total_cost, 2),
            number_of_stops=len(stops),
            mpg=settings.MILES_PER_GALLON,
            tank_range_miles=settings.TANK_RANGE_MILES,
            start_fuel_gallons=round(plan.fuel.start_fuel_gallons, 2),
            start_fuel_costed=settings.COST_START_FUEL,
            start_fuel_cost=round(plan.fuel.start_fuel_cost, 2),
            corridor_miles=settings.CORRIDOR_MILES,
            stations_considered=len(plan.stations_on_route),
        ),
        meta=MetaData(
            provider=plan.provider,
            external_calls=plan.external_calls,
            route_cache_hit=plan.route_cache_hit,
            timings_ms=plan.timings_ms,
        ),
    )


def _location(location: ResolvedLocation) -> LocationData:
    """Convert a resolved location to its response shape.

    Args:
        location: A resolved start or finish.

    Returns:
        The location in response shape.
    """
    return LocationData(
        query=location.query,
        display_name=location.display_name,
        lat=round(location.point.lat, 6),
        lon=round(location.point.lon, 6),
        resolved_by=location.source,
    )


def _route(route: Route) -> RouteData:
    """Convert a route to its response shape: distance plus a GeoJSON LineString.

    Args:
        route: The simplified route.

    Returns:
        The route in response shape.
    """
    # GeoJSON order is [lon, lat]; 5 decimals is about 1 m.
    coordinates = [
        [round(lon, 5), round(lat, 5)]
        for lat, lon in zip(route.lat.tolist(), route.lon.tolist(), strict=True)
    ]
    return RouteData(
        distance_miles=round(route.distance_miles, 1),
        geometry=LineStringData(type="LineString", coordinates=coordinates),
    )


def _fuel_stop(number: int, stop: FuelStop, on_route: StationOnRoute) -> FuelStopData:
    """Convert one purchase to its response shape, with the station details.

    Args:
        number: 1-based position of the stop in driving order.
        stop: The purchase chosen by the optimizer.
        on_route: The station it was bought at, with its place on the route.

    Returns:
        The fuel stop in response shape.
    """
    station = on_route.station
    return FuelStopData(
        stop_number=number,
        station_id=station.id,
        name=station.name,
        address=station.address,
        city=station.city,
        state=station.state,
        lat=station.lat,
        lon=station.lon,
        mile_marker=round(on_route.mile, 1),
        off_route_miles=round(on_route.off_route_miles, 1),
        price_per_gallon=round(station.price, 3),
        gallons=round(stop.gallons, 2),
        cost=round(stop.cost, 2),
    )


# --- Place autocomplete ------------------------------------------------------------


class PlaceSearchRequestData(TypedDict):
    """Validated input of a place search.

    Attributes:
        q: Typed text, for example "chi" or "springfield, il".
    """

    q: str


class PlaceSearchRequestSerializer(serializers.Serializer[PlaceSearchRequestData]):
    """Validate the typed text of a place search.

    Attributes:
        q: Typed text.
    """

    q = serializers.CharField(
        max_length=100, help_text="Start of a US city name, optionally ', ST' to filter."
    )


class PlaceSuggestionData(TypedDict):
    """One suggestion in the place search response.

    Attributes:
        display_name: "City, ST"; send it as start or finish to plan with no geocoding
            call.
        lat: Latitude in degrees.
        lon: Longitude in degrees.
    """

    display_name: str
    lat: float
    lon: float


class PlaceSuggestionSerializer(serializers.Serializer[PlaceSuggestionData]):
    """Render one place suggestion.

    Attributes:
        display_name: "City, ST".
        lat: Latitude in degrees.
        lon: Longitude in degrees.
    """

    display_name = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()


class PlaceSearchResponseData(TypedDict):
    """Body of the place search response.

    Attributes:
        results: Suggestions, best first.
    """

    results: list[PlaceSuggestionData]


class PlaceSearchResponseSerializer(serializers.Serializer[PlaceSearchResponseData]):
    """Render the place search response.

    Attributes:
        results: Suggestions, best first.
    """

    results = PlaceSuggestionSerializer(many=True)
