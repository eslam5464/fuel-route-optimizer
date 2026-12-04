"""Suggest US places for a partly typed start or finish, from the local Census table.

Used by the map's autocomplete. It makes no external call, and every suggestion is a
"City, ST" name that `resolve_location` turns back into the same place locally, so a
picked suggestion also costs no geocoding call.
"""

from dataclasses import dataclass

from django.db.models import Case, IntegerField, Q, QuerySet, Value, When

from routing.models import Place
from routing.services.geocoding import state_code
from routing.services.place_names import display_name, place_key

MIN_KEY_LENGTH = 2
# Census suffixes of county subdivisions. An alias row keeps the name it came from,
# so "San Benito-Bitterwater CCD" (alias "San Benito") ranks as a county subdivision.
_COUSUB_SUFFIXES = (" CCD", " barrio-pueblo", " township", " district", " precinct")


@dataclass(frozen=True)
class PlaceSuggestion:
    """One autocomplete suggestion.

    Attributes:
        display_name: "City, ST", for example "Chicago, IL".
        lat: Latitude of the place, in degrees.
        lon: Longitude of the place, in degrees.
    """

    display_name: str
    lat: float
    lon: float


def search_places(query: str, limit: int = 8) -> list[PlaceSuggestion]:
    """Find places whose name starts with the typed text.

    Matching uses the same normalized key as station geocoding, so case, spaces,
    punctuation and "St."/"Saint" do not matter. An exact name comes first. Then
    incorporated cities (and consolidated-city aliases such as Nashville) come
    before CDPs, which come before county subdivisions; within each group the
    larger place by land area wins. The Census data has no population, and land
    area alone would rank big Alaska CDPs above Chicago.

    Args:
        query: Typed text, for example "chi", "st lou" or "springfield, il". Text
            after the last comma is read as a state code or name and filters the
            results.
        limit: Maximum number of suggestions.

    Returns:
        Up to `limit` suggestions, best first. Empty when the name part has fewer
        than 2 letters or digits, or the state is not a US state.
    """
    city, comma, state = query.rpartition(",")
    if not comma:
        city, state = query, ""
    prefix = place_key(city)
    if len(prefix) < MIN_KEY_LENGTH:
        return []
    places = places_with_prefix(prefix)
    if state.strip():
        code = state_code(state)
        if code is None:
            return []
        places = places.filter(state=code)
    exact_first = Case(
        When(key=prefix, then=Value(0)), default=Value(1), output_field=IntegerField()
    )
    is_cousub = Q(kind=Place.Kind.COUSUB)
    for suffix in _COUSUB_SUFFIXES:
        is_cousub |= Q(name__endswith=suffix)
    group = Case(
        When(is_cousub, then=Value(2)),
        When(name__endswith=" CDP", then=Value(1)),
        default=Value(0),
        output_field=IntegerField(),
    )
    ranked = places.order_by(exact_first, group, "-land_sqmi", "name")[:limit]
    return [PlaceSuggestion(_city_state(place), place.lat, place.lon) for place in ranked]


def places_with_prefix(prefix: str) -> QuerySet[Place]:
    """Select the places whose key starts with `prefix`, using the key index.

    `key__startswith` becomes `LIKE 'chi%'`, which SQLite runs as a full scan of the
    table (LIKE ignores case, so it cannot use a case-sensitive index). Keys hold only
    the characters a-z and 0-9, so every key starting with "chi" sorts between "chi"
    and "chi{" ("{" comes right after "z"), and that range uses the index.

    Args:
        prefix: A normalized key prefix from `place_key`.

    Returns:
        The matching places, unordered.
    """
    return Place.objects.filter(key__gte=prefix, key__lt=prefix + "{")


def _city_state(place: Place) -> str:
    """Build the "City, ST" name that resolves back to this place.

    Args:
        place: A row of the Place table.

    Returns:
        The name. For an alias row (key "nashville" from "Nashville-Davidson") the
        city is the part of the name before the hyphen, so the name matches the
        alias key.
    """
    name = display_name(place.name)
    if place.kind == Place.Kind.ALIAS:
        name = name.split("-", 1)[0].strip()
    return f"{name}, {place.state}"
