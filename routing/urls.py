"""URL routes of the routing app."""

from django.urls import path

from routing.views import RouteView

urlpatterns = [
    path("api/v1/route/", RouteView.as_view(), name="route"),
]
