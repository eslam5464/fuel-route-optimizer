"""Load the fuel price CSV into FuelStation, geocoding each station offline.

    uv run python manage.py load_stations [--csv PATH] [--fallback-nominatim]

The CSV has no coordinates, only highway/exit text plus city and state. We geocode by
(city, state) against the Place table (US Census Gazetteer, loaded by `load_places`):
no network, a few seconds for the whole file. Cities missing from the Gazetteer
(mostly unincorporated communities) can be looked up once on OpenStreetMap Nominatim
with --fallback-nominatim; answers are stored in data/geocode_cache.json, so later runs
(and the Docker build) stay offline and give the same result.

Run `load_places` first. Idempotent: replaces the FuelStation table in one transaction.
"""

import csv
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.models import FuelStation, Place
from routing.services.place_names import place_key

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# Nominatim usage policy: max 1 request per second and an identifying User-Agent.
NOMINATIM_DELAY_SECONDS = 1.1
NOMINATIM_USER_AGENT = "fuel-route-optimizer/0.1 (offline station geocoding, take-home demo)"
DEFAULT_CACHE = settings.DATA_DIR / "geocode_cache.json"

# "STATE|key" -> [lat, lon], or None when Nominatim has no answer for that city.
GeocodeCache = dict[str, list[float] | None]
PlaceIndex = dict[tuple[str, str], tuple[float, float]]


@dataclass(frozen=True)
class StationRow:
    """One US row of the fuel price CSV.

    Attributes:
        opis_id: OPIS truck stop ID.
        name: Truck stop name.
        address: Highway and exit text, whitespace collapsed.
        city: City as written in the file.
        state: Two-letter state code, uppercase.
        rack_id: Fuel rack ID, or None when blank.
        price: Retail price per gallon, exact.
    """

    opis_id: int
    name: str
    address: str
    city: str
    state: str
    rack_id: int | None
    price: Decimal


@dataclass
class LoadReport:
    """Counts printed at the end of a load.

    Attributes:
        rows_read: Data rows in the CSV.
        non_us: Rows dropped because the state is not a US state (Canadian stops).
        duplicates: Rows merged into another row with the same OPIS ID.
        not_geocoded: Stations dropped because no source had their city.
        via_nominatim: Loaded stations whose coordinates came from the Nominatim cache.
        loaded: Stations written to the database.
    """

    rows_read: int = 0
    non_us: int = 0
    duplicates: int = 0
    not_geocoded: int = 0
    via_nominatim: int = 0
    loaded: int = 0


def read_fuel_csv(path: Path) -> tuple[list[StationRow], int, int]:
    """Read the fuel price CSV, keeping US rows only.

    Args:
        path: Path to the fuel price CSV.

    Returns:
        The US rows, the number of data rows read, and the number of non-US rows dropped.
    """
    rows, rows_read, non_us = [], 0, 0
    with open(path, encoding="utf-8-sig") as handle:
        for raw in csv.DictReader(handle):
            rows_read += 1
            state = raw["State"].strip().upper()
            if state not in US_STATES:  # the file also lists Canadian truck stops
                non_us += 1
                continue
            rack = raw["Rack ID"].strip()
            rows.append(
                StationRow(
                    opis_id=int(raw["OPIS Truckstop ID"]),
                    name=raw["Truckstop Name"].strip(),
                    address=" ".join(raw["Address"].split()),
                    city=raw["City"].strip(),
                    state=state,
                    rack_id=int(rack) if rack else None,
                    price=Decimal(raw["Retail Price"].strip()),
                )
            )
    return rows, rows_read, non_us


def keep_lowest_price(rows: list[StationRow]) -> tuple[list[StationRow], int]:
    """Keep one row per OPIS ID: the one with the lowest price.

    The same truck stop appears several times (name variants, several price lines).
    A driver pays the lowest posted price, so that is the one we plan with.

    Args:
        rows: Station rows, possibly with repeated OPIS IDs.

    Returns:
        One row per OPIS ID, and the number of rows merged away.
    """
    best: dict[int, StationRow] = {}
    for row in rows:
        current = best.get(row.opis_id)
        if current is None or row.price < current.price:
            best[row.opis_id] = row
    return list(best.values()), len(rows) - len(best)


def cache_key(state: str, city: str) -> str:
    """Return the geocode cache key for a city.

    Args:
        state: Two-letter state code.
        city: City name in any spelling.

    Returns:
        "STATE|normalized-city", for example "PA|breezewood".
    """
    return f"{state}|{place_key(city)}"


def geocode_station(
    row: StationRow, places: PlaceIndex, cache: GeocodeCache
) -> tuple[tuple[float, float] | None, str]:
    """Find coordinates for a station's city.

    Args:
        row: The station.
        places: (state, key) -> (lat, lon) from the Place table.
        cache: Nominatim answers loaded from the cache file.

    Returns:
        The (lat, lon) or None, and the FuelStation.GeocodeSource that was tried last.
    """
    coords = places.get((row.state, place_key(row.city)))
    if coords is not None:
        return coords, FuelStation.GeocodeSource.GAZETTEER
    cached = cache.get(cache_key(row.state, row.city))
    if cached is None:
        return None, FuelStation.GeocodeSource.NOMINATIM
    return (cached[0], cached[1]), FuelStation.GeocodeSource.NOMINATIM


def nominatim_lookup(session: requests.Session, city: str, state: str) -> list[float] | None:
    """Look up one US city on Nominatim.

    Args:
        session: HTTP session carrying the User-Agent that Nominatim requires.
        city: City name.
        state: Two-letter state code.

    Returns:
        [lat, lon] rounded to 6 decimals, or None when Nominatim has no match.

    Raises:
        requests.RequestException: On network or HTTP errors. The caller skips the
            city so it is retried next run, instead of caching a failure as "not found".
    """
    params: dict[str, str | int] = {
        "city": city,
        "state": state,
        "country": "us",
        "format": "jsonv2",
        "limit": 1,
    }
    response = session.get(NOMINATIM_URL, params=params, timeout=10)
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    return [round(float(results[0]["lat"]), 6), round(float(results[0]["lon"]), 6)]


class Command(BaseCommand):
    """Management command `load_stations`."""

    help = "Load and geocode fuel stations from the fuel price CSV."

    def add_arguments(self, parser: Any) -> None:
        """Add the --csv, --cache and --fallback-nominatim options.

        Args:
            parser: The command's argparse parser.
        """
        parser.add_argument("--csv", type=Path, default=settings.FUEL_PRICES_CSV)
        parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
        parser.add_argument(
            "--fallback-nominatim",
            action="store_true",
            help="Look up cities missing from the Gazetteer on Nominatim (1 request/second).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Read, deduplicate, geocode and store the stations, then print a report.

        Args:
            *args: Unused positional arguments.
            **options: Parsed options; uses "csv", "cache" and "fallback_nominatim".

        Raises:
            CommandError: When the Place table is empty (run load_places first).
        """
        if not Place.objects.exists():
            raise CommandError("Place table is empty. Run `manage.py load_places` first.")

        report = LoadReport()
        rows, report.rows_read, report.non_us = read_fuel_csv(options["csv"])
        stations, report.duplicates = keep_lowest_price(rows)

        places: PlaceIndex = {(p.state, p.key): (p.lat, p.lon) for p in Place.objects.all()}
        cache_path: Path = options["cache"]
        cache: GeocodeCache = (
            json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
        )
        if options["fallback_nominatim"]:
            self._fill_cache(stations, places, cache, cache_path)

        objects, dropped = [], []
        for row in stations:
            coords, source = geocode_station(row, places, cache)
            if coords is None:
                dropped.append(row)
                continue
            objects.append(
                FuelStation(
                    opis_id=row.opis_id,
                    name=row.name,
                    address=row.address,
                    city=row.city,
                    state=row.state,
                    rack_id=row.rack_id,
                    retail_price=row.price,
                    lat=coords[0],
                    lon=coords[1],
                    geocode_source=source,
                )
            )

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(objects, batch_size=2000)

        report.not_geocoded = len(dropped)
        report.loaded = len(objects)
        report.via_nominatim = sum(
            o.geocode_source == FuelStation.GeocodeSource.NOMINATIM for o in objects
        )
        self._print_report(report, dropped)

    def _fill_cache(
        self, stations: list[StationRow], places: PlaceIndex, cache: GeocodeCache, path: Path
    ) -> None:
        """Ask Nominatim for every city that neither the Gazetteer nor the cache has.

        Saves the cache every 25 lookups and at the end, so an interrupted run keeps
        its progress.

        Args:
            stations: All stations to load.
            places: (state, key) -> (lat, lon) from the Place table.
            cache: Cache to update in place.
            path: Cache file to write.
        """
        missing = sorted(
            {
                (row.state, row.city)
                for row in stations
                if (row.state, place_key(row.city)) not in places
                and cache_key(row.state, row.city) not in cache
            }
        )
        self.stdout.write(f"Nominatim lookups needed: {len(missing)}")
        session = requests.Session()
        session.headers["User-Agent"] = NOMINATIM_USER_AGENT
        for index, (state, city) in enumerate(missing, start=1):
            try:
                cache[cache_key(state, city)] = nominatim_lookup(session, city, state)
            except requests.RequestException as exc:
                self.stderr.write(f"  {city}, {state}: {type(exc).__name__}, will retry next run")
            if index % 25 == 0:
                self.stdout.write(f"  {index}/{len(missing)}")
                path.write_text(json.dumps(cache, indent=1, sort_keys=True), "utf-8")
            time.sleep(NOMINATIM_DELAY_SECONDS)
        path.write_text(json.dumps(cache, indent=1, sort_keys=True), "utf-8")

    def _print_report(self, report: LoadReport, dropped: list[StationRow]) -> None:
        """Print the load counts and a sample of cities that could not be geocoded.

        Args:
            report: Counts from this load.
            dropped: Stations dropped for lack of coordinates.
        """
        self.stdout.write(f"Rows read:                  {report.rows_read}")
        self.stdout.write(f"Dropped, not in the USA:    {report.non_us}")
        self.stdout.write(f"Merged duplicate OPIS IDs:  {report.duplicates}")
        self.stdout.write(f"Dropped, not geocodable:    {report.not_geocoded}")
        self.stdout.write(f"Geocoded via Nominatim:     {report.via_nominatim}")
        self.stdout.write(self.style.SUCCESS(f"Stations loaded:            {report.loaded}"))
        if dropped:
            sample = ", ".join(sorted({f"{r.city}, {r.state}" for r in dropped})[:15])
            self.stdout.write(f"Ungeocoded cities (sample): {sample}")
