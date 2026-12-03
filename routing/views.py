"""HTTP layer: validate input, call the planner, map errors to status codes. No logic."""

import time
from typing import Any

from django.views.generic import TemplateView
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.serializers import (
    RouteRequestData,
    RouteRequestSerializer,
    TripResponseSerializer,
    trip_to_dict,
)
from routing.services.geocoding import LocationNotFoundError
from routing.services.optimizer import NoStationInRangeError
from routing.services.planner import plan_trip
from routing.services.providers import GeocodingUnavailableError, RoutingError

# Domain error to (HTTP status, machine-readable code). Checked in order, so the
# subclass GeocodingUnavailableError comes before its parent RoutingError.
_ERRORS: dict[type[Exception], tuple[int, str]] = {
    LocationNotFoundError: (status.HTTP_400_BAD_REQUEST, "location_not_found"),
    GeocodingUnavailableError: (status.HTTP_400_BAD_REQUEST, "geocoding_unavailable"),
    NoStationInRangeError: (status.HTTP_422_UNPROCESSABLE_ENTITY, "no_station_in_range"),
    RoutingError: (status.HTTP_502_BAD_GATEWAY, "routing_failed"),
}


class RouteView(APIView):
    """Plan fuel stops between two US locations.

    GET  /api/v1/route/?start=New York, NY&finish=Los Angeles, CA
    POST /api/v1/route/  {"start": "...", "finish": "..."}
    """

    def get(self, request: Request) -> Response:
        """Plan a trip from query parameters.

        Args:
            request: Request with `start` and `finish` query parameters.

        Returns:
            The trip as JSON, or an error body.
        """
        return self._plan(request.query_params)

    def post(self, request: Request) -> Response:
        """Plan a trip from a JSON body.

        Args:
            request: Request with a JSON body holding `start` and `finish`.

        Returns:
            The trip as JSON, or an error body.
        """
        return self._plan(request.data)

    def _plan(self, data: Any) -> Response:
        """Validate the input, plan the trip and build the response.

        Args:
            data: Query parameters or JSON body.

        Returns:
            200 with the trip; 400, 422 or 502 with {"error", "detail"} for a
            known failure.

        Raises:
            ValidationError: If start or finish is missing or invalid. DRF turns
                it into a 400 response.
        """
        started = time.perf_counter()
        request_serializer = RouteRequestSerializer(data=data)
        request_serializer.is_valid(raise_exception=True)
        validated: RouteRequestData = request_serializer.validated_data
        try:
            plan = plan_trip(validated["start"], validated["finish"])
        except tuple(_ERRORS) as exc:
            http_status, code = next(v for k, v in _ERRORS.items() if isinstance(exc, k))
            return Response({"error": code, "detail": str(exc)}, status=http_status)

        body = trip_to_dict(plan)
        # Include serialization in the reported total: it is part of the response time.
        body["meta"]["timings_ms"]["total"] = round((time.perf_counter() - started) * 1000, 2)
        return Response(TripResponseSerializer(body).data)


class MapView(TemplateView):
    """Leaflet page that calls the API from the browser and draws route and stops."""

    template_name = "routing/map.html"
