from unittest.mock import Mock

import pytest
from django.core.cache import cache

from routing.models import Place
from routing.services.geocoding import LocationNotFoundError, resolve_location
from routing.services.providers import LatLon


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


@pytest.fixture
def provider() -> Mock:
    mock = Mock()
    mock.name = "fake"
    mock.geocode.return_value = LatLon(lat=40.75, lon=-73.99)
    return mock


def test_coordinates_cost_no_external_call(provider: Mock) -> None:
    result = resolve_location(" 41.88 , -87.63 ", provider)
    assert (result.point, result.source, result.external_calls) == (
        LatLon(41.88, -87.63),
        "coordinates",
        0,
    )
    provider.geocode.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("text", ["Chicago, IL", "chicago, illinois", "Chicago, IL, USA"])
def test_city_state_resolved_locally(provider: Mock, text: str) -> None:
    Place.objects.create(
        state="IL", key="chicago", name="Chicago city", kind="place", lat=41.8, lon=-87.6
    )
    result = resolve_location(text, provider)
    assert (result.source, result.external_calls) == ("local", 0)
    assert result.point == LatLon(41.8, -87.6)
    provider.geocode.assert_not_called()


@pytest.mark.django_db
def test_free_text_uses_provider_once_then_cache(provider: Mock) -> None:
    first = resolve_location("350 5th Ave, New York", provider)
    second = resolve_location("350 5th Ave, New York", provider)
    assert (first.external_calls, second.external_calls) == (1, 0)
    assert provider.geocode.call_count == 1


def test_location_outside_usa_is_rejected(provider: Mock) -> None:
    with pytest.raises(LocationNotFoundError):
        resolve_location("48.85,2.35", provider)  # Paris


@pytest.mark.django_db
def test_unknown_location_is_rejected(provider: Mock) -> None:
    provider.geocode.return_value = None
    with pytest.raises(LocationNotFoundError):
        resolve_location("Nowhere At All", provider)


def test_country_suffix_needs_separator() -> None:
    """ ", USA" and " US" are stripped; the "us" inside "Columbus" is not."""
    from routing.services.geocoding import _COUNTRY_SUFFIX_RE

    assert _COUNTRY_SUFFIX_RE.sub("", "Chicago, IL, USA") == "Chicago, IL"
    assert _COUNTRY_SUFFIX_RE.sub("", "Chicago, IL US") == "Chicago, IL"
    assert _COUNTRY_SUFFIX_RE.sub("", "Columbus") == "Columbus"


def test_display_name_for_coordinates(provider: Mock) -> None:
    assert resolve_location("41.88,-87.63", provider).display_name == "41.88000,-87.63000"


def test_unknown_state_is_not_looked_up_locally(provider: Mock) -> None:
    provider.geocode.return_value = None
    with pytest.raises(LocationNotFoundError):
        resolve_location("Chicago, ZZ", provider)
    provider.geocode.assert_called_once_with("Chicago, ZZ")
