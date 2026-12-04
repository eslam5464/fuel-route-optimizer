"""Turn a user's start/finish text into coordinates, as cheaply as possible.

Resolution order, cheapest first:
1. "lat,lon"            parsed directly                       0 external calls
2. "City, ST"           looked up in the local Place table    0 external calls
3. anything else        provider geocoder (ORS), cached       1 external call (0 if cached)

Most requests name cities, so most requests spend their whole external-call budget
on the one routing call.
"""

import hashlib
import re
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from routing.models import Place
from routing.services.place_names import place_key
from routing.services.providers import LatLon, RoutingProvider

# Rough box around the 50 states (Hawaii to Maine, Florida Keys to Alaska). It also
# covers parts of Canada and Mexico; it catches obvious mistakes such as swapped
# lat/lon or a European city, not every foreign point.
_US_LAT = (18.0, 72.0)
_US_LON = (-180.0, -65.0)

_COORDS_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
# A trailing ", USA" or " US" is dropped. The separator is required, so "Columbus"
# keeps its "us".
_COUNTRY_SUFFIX_RE = re.compile(r"[,\s]\s*(usa|us|united states( of america)?)\s*$", re.I)

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
    "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}  # fmt: skip
STATE_CODES = frozenset(STATE_NAMES.values())


@dataclass(frozen=True)
class ResolvedLocation:
    """A start or finish turned into coordinates.

    Attributes:
        query: The text the user sent, trimmed.
        point: The coordinates.
        display_name: Human-readable name, e.g. "Chicago city, IL".
        source: How it was resolved: "coordinates", "local", or the provider name.
        external_calls: External API calls this resolution made (0 or 1).
    """

    query: str
    point: LatLon
    display_name: str
    source: str
    external_calls: int


class LocationNotFoundError(Exception):
    """The text could not be turned into a US location. Message is safe to show users."""


def resolve_location(text: str, provider: RoutingProvider) -> ResolvedLocation:
    """Turn start or finish text into coordinates, cheapest method first.

    Args:
        text: "lat,lon", "City, ST" or a free-text US address.
        provider: Geocoder for free-text addresses.

    Returns:
        The coordinates, a display name, and how many external calls were made.

    Raises:
        LocationNotFoundError: If nothing matches, or the point is outside the USA.
        GeocodingUnavailableError: If the text needs a geocoder and the provider
            has none (OSRM).
        RoutingError: If the geocoder request fails.
    """
    query = text.strip()

    if match := _COORDS_RE.match(query):
        point = LatLon(lat=float(match[1]), lon=float(match[2]))
        _require_in_us(point, query)
        return ResolvedLocation(query, point, f"{point.lat:.5f},{point.lon:.5f}", "coordinates", 0)

    if place := _lookup_city_state(query):
        point = LatLon(lat=place.lat, lon=place.lon)
        return ResolvedLocation(query, point, f"{place.name}, {place.state}", "local", 0)

    # Hash the text: cache keys must not contain spaces (memcached rule).
    digest = hashlib.sha256(query.lower().encode()).hexdigest()[:32]
    cache_key = f"geocode:{provider.name}:{digest}"
    cached = cache.get(cache_key)
    if cached is not None:
        return ResolvedLocation(query, cached, query, provider.name, 0)

    found = provider.geocode(query)  # the one external call in this function
    if found is None:
        raise LocationNotFoundError(f"Could not find a US location for '{query}'.")
    _require_in_us(found, query)
    cache.set(cache_key, found, settings.ROUTE_CACHE_TIMEOUT_SECONDS)
    return ResolvedLocation(query, found, query, provider.name, 1)


def _lookup_city_state(query: str) -> Place | None:
    """Look up "City, ST" in the local Place table.

    Args:
        query: Text such as "Chicago, IL", "Chicago, Illinois" or "Chicago, IL, USA".

    Returns:
        The matching place, or None when the text is not "city, state" or the city
        is unknown.
    """
    parts = [p.strip() for p in _COUNTRY_SUFFIX_RE.sub("", query).split(",")]
    if len(parts) != 2:
        return None
    city, state = parts
    code = state_code(state)
    if not code:
        return None
    return Place.objects.filter(state=code, key=place_key(city)).first()


def state_code(text: str) -> str | None:
    """Turn a state written as a code or a full name into its USPS code.

    Args:
        text: For example "IL", "il" or "Illinois".

    Returns:
        The two-letter code, or None when the text is not a US state.
    """
    text = text.strip()
    return text.upper() if text.upper() in STATE_CODES else STATE_NAMES.get(text.lower())


def _require_in_us(point: LatLon, query: str) -> None:
    """Reject points outside the rough US box.

    Args:
        point: Point to check.
        query: Original text, for the error message.

    Raises:
        LocationNotFoundError: If the point is outside the box.
    """
    if not (_US_LAT[0] <= point.lat <= _US_LAT[1] and _US_LON[0] <= point.lon <= _US_LON[1]):
        raise LocationNotFoundError(f"'{query}' is not in the USA.")
