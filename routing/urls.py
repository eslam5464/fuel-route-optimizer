"""URL routes of the routing app: the API, place autocomplete, the map page and a home redirect."""

from django.urls import path
from django.views.generic import RedirectView

from routing.views import MapView, PlaceSearchView, RouteView

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="map"), name="home"),
    path("api/v1/route/", RouteView.as_view(), name="route"),
    path("api/v1/places/", PlaceSearchView.as_view(), name="places"),
    path("map/", MapView.as_view(), name="map"),
]
