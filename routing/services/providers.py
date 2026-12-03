"""External routing and geocoding providers.

Two interchangeable providers behind one small interface:

* OpenRouteService (used when ORS_API_KEY is set): free key; the free plan allows
  2,000 directions and 3,000 geocodes per day. Has a heavy-goods-vehicle (truck)
  profile and a geocoder.
* OSRM public server (fallback with no key): no signup, car profile, no geocoder.
  Fine for a demo; its usage policy is not meant for production traffic.

Each provider method makes exactly one HTTP request. The caller counts them.
"""

import functools
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import requests

from routing.services.geo import FloatArray

METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class LatLon:
    """A point in degrees.

    Attributes:
        lat: Latitude.
        lon: Longitude.
    """

    lat: float
    lon: float


@dataclass(frozen=True)
class Route:
    """A driving route as returned by a provider.

    Attributes:
        lat: Vertex latitudes in degrees, start to finish.
        lon: Vertex longitudes in degrees, start to finish.
        distance_miles: Driving distance reported by the provider.
    """

    lat: FloatArray
    lon: FloatArray
    distance_miles: float


class RoutingError(Exception):
    """The provider failed or could not build a route. Message is safe to show users."""


class GeocodingUnavailableError(RoutingError):
    """The active provider has no geocoder (OSRM)."""


class RoutingProvider(Protocol):
    """What the planner needs from a provider.

    Attributes:
        name: Short provider name, reported in responses and used in cache keys.
    """

    name: str

    def route(self, start: LatLon, finish: LatLon) -> Route:
        """Return the driving route between two points (one HTTP request)."""
        ...

    def geocode(self, text: str) -> LatLon | None:
        """Return the point for a US address, or None if not found (one HTTP request)."""
        ...


def decode_polyline(encoded: str, precision: int = 5) -> tuple[FloatArray, FloatArray]:
    """Decode a Google encoded polyline.

    Both ORS and OSRM can return the route this way, which is far more compact
    than a JSON list of coordinates. Each coordinate is stored as the difference
    from the previous one, zig-zag encoded and split into 5-bit chunks, each chunk
    written as one printable character.

    Args:
        encoded: The polyline string.
        precision: Decimal places encoded (5 for ORS and OSRM).

    Returns:
        (lat, lon) arrays in degrees.
    """
    factor = 10**precision
    coords: list[tuple[float, float]] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):  # latitude, then longitude
            shift = result = 0
            while True:
                chunk = ord(encoded[index]) - 63
                index += 1
                result |= (chunk & 0x1F) << shift
                shift += 5
                if chunk < 0x20:  # no continuation bit: last chunk of this number
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append((lat / factor, lon / factor))
    array = np.array(coords, dtype=np.float64).reshape(-1, 2)
    return array[:, 0], array[:, 1]


class _HttpProvider:
    """Shared HTTP plumbing: one session per provider, errors turned into RoutingError.

    Args:
        base_url: Provider root URL.
        timeout: Seconds to wait for a response.
    """

    def __init__(self, base_url: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()  # reuses TCP/TLS connections between requests

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send one request and return the decoded JSON body.

        Args:
            method: HTTP method.
            path: Path below the base URL.
            **kwargs: Passed to requests (params, json).

        Returns:
            The parsed JSON response.

        Raises:
            RoutingError: On a network error, an HTTP error status, or a body that
                is not JSON.
        """
        try:
            response = self.session.request(
                method, f"{self.base_url}{path}", timeout=self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            raise RoutingError(f"Routing provider unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise RoutingError(_error_message(response))
        try:
            return response.json()
        except ValueError as exc:
            raise RoutingError("Routing provider returned an invalid response") from exc


def _error_message(response: requests.Response) -> str:
    """Build a short error message from a failed provider response.

    Args:
        response: A response with status 400 or higher.

    Returns:
        "Routing provider returned HTTP <status>", plus the provider's own message
        when the body has one.
    """
    detail = None
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        error = body.get("error") or body.get("message")
        detail = error.get("message") if isinstance(error, dict) else error
    message = f"Routing provider returned HTTP {response.status_code}"
    return f"{message}: {detail}" if detail else message


class OpenRouteServiceProvider(_HttpProvider):
    """OpenRouteService directions and geocoding.

    Args:
        api_key: ORS API key, sent in the Authorization header.
        base_url: HeiGIT API root URL; directions live under /openrouteservice and
            the Pelias geocoder under /pelias.
        timeout: Seconds to wait for a response.
        profile: Routing profile, e.g. "driving-hgv" (truck) or "driving-car".
    """

    name = "openrouteservice"

    def __init__(self, api_key: str, base_url: str, timeout: float, profile: str) -> None:
        super().__init__(base_url, timeout)
        self.profile = profile
        self.session.headers["Authorization"] = api_key

    def route(self, start: LatLon, finish: LatLon) -> Route:
        """Return the driving route between two points.

        Args:
            start: Start point.
            finish: Finish point.

        Returns:
            The route geometry and its length in miles.

        Raises:
            RoutingError: If the request fails or the response has no route.
        """
        body = {
            "coordinates": [[start.lon, start.lat], [finish.lon, finish.lat]],
            "units": "mi",
            "instructions": False,  # we only need the line and the length
            # Snap a city-centre point to the nearest road however far it is
            # (the default 350 m fails for centroids in parks or rivers).
            "radiuses": [-1, -1],
        }
        path = f"/openrouteservice/v2/directions/{self.profile}/json"
        data = self._request("POST", path, json=body)
        try:
            best = data["routes"][0]
            lat, lon = decode_polyline(best["geometry"])
            distance = float(best["summary"]["distance"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RoutingError("Routing provider returned no route") from exc
        return Route(lat=lat, lon=lon, distance_miles=distance)

    def geocode(self, text: str) -> LatLon | None:
        """Return the best US match for a free-text address.

        Args:
            text: Address or place name.

        Returns:
            The point, or None when ORS finds nothing.

        Raises:
            RoutingError: If the request fails or the response is malformed.
        """
        params = {"text": text, "boundary.country": "US", "size": 1}
        data = self._request("GET", "/pelias/v1/search", params=params)
        features = (data.get("features") or []) if isinstance(data, dict) else []
        if not features:
            return None
        try:
            lon, lat = features[0]["geometry"]["coordinates"][:2]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingError("Geocoder returned an invalid response") from exc
        return LatLon(lat=float(lat), lon=float(lon))


class OsrmProvider(_HttpProvider):
    """OSRM routing (car profile), with no geocoder.

    Args:
        base_url: OSRM root URL.
        timeout: Seconds to wait for a response.
    """

    name = "osrm"

    def route(self, start: LatLon, finish: LatLon) -> Route:
        """Return the driving route between two points.

        Args:
            start: Start point.
            finish: Finish point.

        Returns:
            The route geometry and its length in miles (OSRM reports meters).

        Raises:
            RoutingError: If the request fails or OSRM finds no route.
        """
        coords = f"{start.lon},{start.lat};{finish.lon},{finish.lat}"
        params = {"overview": "full", "geometries": "polyline", "steps": "false"}
        data = self._request("GET", f"/route/v1/driving/{coords}", params=params)
        if data.get("code") != "Ok" or not data.get("routes"):
            raise RoutingError(f"Routing provider found no route ({data.get('code')})")
        best = data["routes"][0]
        lat, lon = decode_polyline(best["geometry"])
        return Route(lat=lat, lon=lon, distance_miles=float(best["distance"]) / METERS_PER_MILE)

    def geocode(self, text: str) -> LatLon | None:
        """Refuse: OSRM has no geocoder.

        Args:
            text: Ignored.

        Raises:
            GeocodingUnavailableError: Always.
        """
        raise GeocodingUnavailableError(
            "Free-text addresses need ORS_API_KEY. Without it, use 'City, ST' or 'lat,lon'."
        )


@functools.cache
def get_provider() -> RoutingProvider:
    """Return the provider chosen by settings: ORS with a key, OSRM without.

    Cached so every request in a process reuses one provider and its HTTP
    connections.

    Returns:
        The configured provider.
    """
    from django.conf import settings

    if settings.ORS_API_KEY:
        return OpenRouteServiceProvider(
            api_key=settings.ORS_API_KEY,
            base_url=settings.ORS_BASE_URL,
            timeout=settings.ROUTING_TIMEOUT_SECONDS,
            profile=settings.ORS_PROFILE,
        )
    return OsrmProvider(base_url=settings.OSRM_BASE_URL, timeout=settings.ROUTING_TIMEOUT_SECONDS)
