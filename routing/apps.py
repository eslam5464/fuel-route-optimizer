"""App configuration for the routing app."""

from django.apps import AppConfig


class RoutingConfig(AppConfig):
    """Registers the routing app: fuel stations, places, and the route API."""

    name = "routing"
