"""Startup warm-up in config/wsgi.py, with the station index patched (no database)."""

import importlib
import logging
from types import ModuleType
from unittest.mock import patch

import pytest
from django.db import DatabaseError

PATCH = "routing.services.station_index.get_station_index"


def load_wsgi_module() -> ModuleType:
    # Importing the module runs the warm-up once; patch it so that needs no database.
    with patch(PATCH, return_value=[]):
        return importlib.import_module("config.wsgi")


def test_warm_up_builds_the_index(caplog: pytest.LogCaptureFixture) -> None:
    wsgi = load_wsgi_module()
    with patch(PATCH, return_value=[object()] * 3), caplog.at_level(logging.INFO, "routing"):
        wsgi._warm_up()
    assert "Station index ready: 3 stations" in caplog.text


def test_warm_up_tolerates_a_database_that_is_not_ready(caplog: pytest.LogCaptureFixture) -> None:
    wsgi = load_wsgi_module()
    with (
        patch(PATCH, side_effect=DatabaseError("no such table")),
        caplog.at_level(logging.WARNING, "routing"),
    ):
        wsgi._warm_up()  # must not raise: the server still starts
    assert "Station index not warmed: database not ready" in caplog.text


def test_wsgi_application_is_exposed() -> None:
    assert callable(load_wsgi_module().application)
