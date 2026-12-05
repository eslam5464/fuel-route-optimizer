"""API tests with the routing provider mocked: no network, deterministic."""

from collections.abc import Iterator
from unittest.mock import patch

import numpy as np
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from routing.models import FuelStation, Place
from routing.services.providers import LatLon, Route, RoutingError
from routing.services.station_index import get_station_index

URL = "/api/v1/route/"


class FakeProvider:
    """Straight 700-mile route due east along latitude 35 (one degree = ~56.6 mi)."""

    name = "fake"

    def __init__(self, error: Exception | None = None) -> None:
        self.calls = 0
        self.error = error

    def route(self, start: LatLon, finish: LatLon) -> Route:
        self.calls += 1
        if self.error:
            raise self.error
        lon = np.linspace(start.lon, finish.lon, 50)
        return Route(lat=np.full(50, start.lat), lon=lon, distance_miles=700.0)

    def geocode(self, text: str) -> LatLon | None:
        self.calls += 1
        return None


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture(autouse=True)
def world(db: None, provider: FakeProvider) -> Iterator[None]:
    """Two places 700 road-miles apart, one station 300 miles in, provider patched."""
    cache.clear()
    get_station_index.cache_clear()
    Place.objects.create(state="TX", key="west", name="West", kind="place", lat=35.0, lon=-100.0)
    Place.objects.create(state="OK", key="east", name="East", kind="place", lat=35.0, lon=-88.0)
    FuelStation.objects.create(
        opis_id=7, name="Cheap Stop", address="I-40, EXIT 1", city="Mid", state="OK",
        retail_price="3.000", lat=35.0, lon=-94.86, geocode_source="gazetteer",
    )  # fmt: skip
    with patch("routing.services.planner.get_provider", return_value=provider):
        yield
    get_station_index.cache_clear()


def test_get_returns_route_stops_and_cost(provider: FakeProvider) -> None:
    response = APIClient().get(URL, {"start": "West, TX", "finish": "East, OK"})
    assert response.status_code == 200
    body = response.json()

    assert body["route"]["distance_miles"] == 700.0
    assert body["route"]["geometry"]["type"] == "LineString"
    [stop] = body["fuel_stops"]
    assert stop["station_id"] == 7
    # Station is ~300 mi in: arrive with ~200 mi left, buy ~200 mi = ~20 gal at $3.
    assert stop["gallons"] == pytest.approx(20, abs=0.5)
    assert body["summary"]["total_cost"] == pytest.approx(60, abs=1.5)
    assert body["meta"]["external_calls"] == 1
    assert provider.calls == 1


def test_post_json_body_works() -> None:
    response = APIClient().post(URL, {"start": "West, TX", "finish": "East, OK"}, format="json")
    assert response.status_code == 200


def test_repeat_request_is_served_from_cache(provider: FakeProvider) -> None:
    client = APIClient()
    client.get(URL, {"start": "West, TX", "finish": "East, OK"})
    second = client.get(URL, {"start": "west, texas", "finish": "East, OK"}).json()
    assert second["meta"]["external_calls"] == 0
    assert second["meta"]["route_cache_hit"] is True
    assert provider.calls == 1


def test_missing_parameter_is_400() -> None:
    response = APIClient().get(URL, {"start": "West, TX"})
    assert response.status_code == 400
    assert "finish" in response.json()


def test_unknown_location_is_400() -> None:
    response = APIClient().get(URL, {"start": "Atlantis Under The Sea", "finish": "East, OK"})
    assert response.status_code == 400
    assert response.json()["error"] == "location_not_found"


def test_gap_without_stations_is_422() -> None:
    FuelStation.objects.all().delete()
    get_station_index.cache_clear()
    response = APIClient().get(URL, {"start": "West, TX", "finish": "East, OK"})
    assert response.status_code == 422
    assert response.json()["error"] == "no_station_in_range"


def test_provider_failure_is_502(provider: FakeProvider) -> None:
    provider.error = RoutingError("Routing provider returned HTTP 503")
    response = APIClient().get(URL, {"start": "West, TX", "finish": "East, OK"})
    assert response.status_code == 502
    assert response.json()["error"] == "routing_failed"


def test_map_page_renders() -> None:
    response = APIClient().get("/map/")
    assert response.status_code == 200
    assert b"leaflet" in response.content


def test_map_inputs_use_place_autocomplete() -> None:
    content = APIClient().get("/map/").content
    assert content.count(b'list="place-options"') == 2
    assert b'<datalist id="place-options">' in content
    assert b"/api/v1/places/" in content


def test_map_tiles_send_referer_to_openstreetmap() -> None:
    # Django sends Referrer-Policy: same-origin, so cross-origin tile requests would carry no
    # Referer, and OSM's tile policy then serves an "Access blocked" image instead of the map.
    response = APIClient().get("/map/")
    assert b'referrerPolicy: "strict-origin-when-cross-origin"' in response.content


def test_home_redirects_to_map() -> None:
    response = APIClient().get("/")
    assert response.status_code == 302
    assert response["Location"] == "/map/"


@pytest.mark.django_db
def test_place_autocomplete_returns_local_suggestions() -> None:
    Place.objects.create(
        state="IL", key="chicago", name="Chicago city", kind="place", lat=41.8, lon=-87.6,
        land_sqmi=227.0,
    )  # fmt: skip
    response = APIClient().get("/api/v1/places/", {"q": "chi"})
    assert response.status_code == 200
    assert response.json() == {
        "results": [{"display_name": "Chicago, IL", "lat": 41.8, "lon": -87.6}]
    }


@pytest.mark.django_db
def test_place_autocomplete_is_cacheable_by_the_browser() -> None:
    response = APIClient().get("/api/v1/places/", {"q": "chi"})
    assert "max-age=3600" in response["Cache-Control"]


@pytest.mark.django_db
def test_place_autocomplete_requires_q() -> None:
    response = APIClient().get("/api/v1/places/")
    assert response.status_code == 400
    assert "q" in response.json()


@pytest.mark.django_db
def test_same_start_and_finish_is_rejected() -> None:
    response = APIClient().get(URL, {"start": "Chicago, IL", "finish": " chicago, il "})
    assert response.status_code == 400
    assert "different places" in str(response.json())
