import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests
from django.core.management import CommandError, call_command

from routing.management.commands.load_stations import StationRow, keep_lowest_price
from routing.models import FuelStation, Place

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


def row(opis_id: int, price: str) -> StationRow:
    return StationRow(opis_id, "S", "I-1", "Town", "TX", None, Decimal(price))


def test_duplicates_keep_lowest_price() -> None:
    stations, merged = keep_lowest_price([row(1, "3.50"), row(1, "3.10"), row(2, "4.00")])
    assert merged == 1
    assert {s.opis_id: s.price for s in stations} == {1: Decimal("3.10"), 2: Decimal("4.00")}


@pytest.mark.django_db
def test_load_geocodes_from_places_then_cache_and_reports(tmp_path: Path) -> None:
    Place.objects.create(
        state="OK", key="bigcabin", name="Big Cabin town", kind="place", lat=36.5, lon=-95.2
    )
    csv_path = tmp_path / "fuel.csv"
    csv_path.write_text(
        HEADER
        + '7,WOODSHED,"I-44,  EXIT 283",Big Cabin,OK,307,3.00733333\n'
        + "7,WOODSHED OF BIG CABIN,I-44,Big Cabin,OK,307,3.10\n"  # duplicate, dearer
        + "8,BREEZEWOOD STOP,I-70,Breezewood,PA,1,3.20\n"  # only in the cache
        + "9,NOWHERE STOP,I-1,Nowhere,NV,1,3.30\n"  # in no source
        + "10,CALGARY STOP,HWY-2,Calgary,AB,1,1.50\n",  # Canada
        encoding="utf-8",
    )
    cache_path = tmp_path / "cache.json"
    cache_path.write_text(json.dumps({"PA|breezewood": [39.99, -78.24]}), encoding="utf-8")

    call_command("load_stations", csv=csv_path, cache=cache_path)

    stations = {s.opis_id: s for s in FuelStation.objects.all()}
    assert set(stations) == {7, 8}
    assert stations[7].retail_price == Decimal("3.00733333")  # all 8 decimals kept
    assert stations[7].address == "I-44, EXIT 283"  # whitespace collapsed
    assert (stations[7].geocode_source, stations[7].lat) == ("gazetteer", 36.5)
    assert (stations[8].geocode_source, stations[8].lat) == ("nominatim", 39.99)


@pytest.mark.django_db
def test_load_requires_places(tmp_path: Path) -> None:
    with pytest.raises(CommandError, match="load_places"):
        call_command("load_stations", csv=tmp_path / "unused.csv")


@pytest.mark.django_db
def test_fallback_nominatim_caches_hits_and_misses_but_not_network_errors(
    tmp_path: Path,
) -> None:
    Place.objects.create(
        state="TX", key="austin", name="Austin city", kind="place", lat=30, lon=-97
    )
    csv_path = tmp_path / "fuel.csv"
    csv_path.write_text(
        HEADER
        + "1,FOUND STOP,I-1,Foundville,TX,1,3.00\n"
        + "2,UNKNOWN STOP,I-1,Nowhere,TX,1,3.00\n"
        + "3,OFFLINE STOP,I-1,Flaky,TX,1,3.00\n",
        encoding="utf-8",
    )
    cache_path = tmp_path / "cache.json"
    answers = {
        "Foundville": Mock(
            status_code=200, json=Mock(return_value=[{"lat": "31.5", "lon": "-96.5"}])
        ),
        "Nowhere": Mock(status_code=200, json=Mock(return_value=[])),
    }

    def fake_get(url: str, params: dict[str, str], timeout: int) -> Mock:
        if params["city"] == "Flaky":
            raise requests.ConnectionError("offline")
        return answers[params["city"]]

    with (
        patch("routing.management.commands.load_stations.requests.Session") as session_cls,
        patch("routing.management.commands.load_stations.time.sleep"),
    ):
        session_cls.return_value.get.side_effect = fake_get
        call_command("load_stations", csv=csv_path, cache=cache_path, fallback_nominatim=True)

    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    # A match and a real "no match" are cached; the network error is retried next run.
    assert cache == {"TX|foundville": [31.5, -96.5], "TX|nowhere": None}
    assert set(FuelStation.objects.values_list("opis_id", flat=True)) == {1}
    assert FuelStation.objects.get(opis_id=1).geocode_source == "nominatim"
