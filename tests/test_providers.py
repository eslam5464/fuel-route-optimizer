"""Provider tests with the HTTP layer mocked: no network."""

from typing import Any
from unittest.mock import Mock

import pytest
import requests

from routing.services.providers import (
    GeocodingUnavailableError,
    LatLon,
    OpenRouteServiceProvider,
    OsrmProvider,
    RoutingError,
    decode_polyline,
    get_provider,
)

# Google's documented example: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453).
EXAMPLE_POLYLINE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
START, FINISH = LatLon(38.5, -120.2), LatLon(43.252, -126.453)


def fake_response(status: int, body: Any) -> Mock:
    response = Mock(status_code=status)
    if isinstance(body, Exception):
        response.json.side_effect = body
    else:
        response.json.return_value = body
    return response


def ors(body: Any, status: int = 200) -> OpenRouteServiceProvider:
    provider = OpenRouteServiceProvider("test-key", "https://ors.test", 5, "driving-hgv")
    provider.session.request = Mock(return_value=fake_response(status, body))  # type: ignore[method-assign]
    return provider


def osrm(body: Any, status: int = 200) -> OsrmProvider:
    provider = OsrmProvider("https://osrm.test", 5)
    provider.session.request = Mock(return_value=fake_response(status, body))  # type: ignore[method-assign]
    return provider


def test_decode_polyline_matches_reference_example() -> None:
    lat, lon = decode_polyline(EXAMPLE_POLYLINE)
    assert lat.tolist() == [38.5, 40.7, 43.252]
    assert lon.tolist() == [-120.2, -120.95, -126.453]


def test_ors_route_sends_truck_request_and_parses_miles() -> None:
    provider = ors({"routes": [{"geometry": EXAMPLE_POLYLINE, "summary": {"distance": 512.3}}]})
    route = provider.route(START, FINISH)

    assert route.distance_miles == 512.3
    assert route.lat.tolist() == [38.5, 40.7, 43.252]
    method, url = provider.session.request.call_args.args  # type: ignore[attr-defined]
    body = provider.session.request.call_args.kwargs["json"]  # type: ignore[attr-defined]
    assert (method, url) == (
        "POST",
        "https://ors.test/openrouteservice/v2/directions/driving-hgv/json",
    )
    assert body["coordinates"] == [[-120.2, 38.5], [-126.453, 43.252]]  # [lon, lat]
    assert (body["units"], body["radiuses"]) == ("mi", [-1, -1])
    assert provider.session.headers["Authorization"] == "test-key"


def test_osrm_route_converts_meters_to_miles() -> None:
    provider = osrm(
        {"code": "Ok", "routes": [{"geometry": EXAMPLE_POLYLINE, "distance": 1609.344}]}
    )
    assert provider.route(START, FINISH).distance_miles == pytest.approx(1.0)


def test_osrm_no_route_is_routing_error() -> None:
    with pytest.raises(RoutingError, match="NoRoute"):
        osrm({"code": "NoRoute", "routes": []}).route(START, FINISH)


def test_http_error_includes_provider_message() -> None:
    provider = ors({"error": {"code": 2010, "message": "Could not find routable point"}}, 404)
    with pytest.raises(RoutingError, match="HTTP 404: Could not find routable point"):
        provider.route(START, FINISH)


def test_http_error_with_non_json_body() -> None:
    with pytest.raises(RoutingError, match=r"^Routing provider returned HTTP 503$"):
        ors(ValueError("not json"), 503).route(START, FINISH)


def test_network_error_is_routing_error() -> None:
    provider = osrm({})
    provider.session.request.side_effect = requests.ConnectTimeout()  # type: ignore[attr-defined]
    with pytest.raises(RoutingError, match="unreachable: ConnectTimeout"):
        provider.route(START, FINISH)


def test_ors_geocode_returns_first_feature_or_none() -> None:
    found = ors({"features": [{"geometry": {"coordinates": [-73.98, 40.75]}}]})
    assert found.geocode("350 5th Ave, New York") == LatLon(40.75, -73.98)
    _, url = found.session.request.call_args.args  # type: ignore[attr-defined]
    assert url == "https://ors.test/pelias/v1/search"
    assert ors({"features": []}).geocode("nowhere") is None


def test_osrm_has_no_geocoder() -> None:
    with pytest.raises(GeocodingUnavailableError):
        osrm({}).geocode("350 5th Ave, New York")


@pytest.mark.parametrize(("key", "expected"), [("abc", "openrouteservice"), ("", "osrm")])
def test_provider_chosen_by_api_key(settings: Any, key: str, expected: str) -> None:
    settings.ORS_API_KEY = key
    get_provider.cache_clear()
    try:
        assert get_provider().name == expected
    finally:
        get_provider.cache_clear()


def test_success_with_non_json_body_is_routing_error() -> None:
    provider = ors(ValueError("not json"))
    with pytest.raises(RoutingError, match="invalid response"):
        provider.route(START, FINISH)


def test_ors_route_with_malformed_body_is_routing_error() -> None:
    with pytest.raises(RoutingError, match="no route"):
        ors({"routes": []}).route(START, FINISH)


def test_ors_geocode_with_malformed_feature_is_routing_error() -> None:
    with pytest.raises(RoutingError, match="invalid response"):
        ors({"features": [{"geometry": {}}]}).geocode("somewhere")
