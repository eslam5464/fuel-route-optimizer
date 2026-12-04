"""Load US places (Census Gazetteer) into the Place table.

    uv run python manage.py load_places [--file data/us_places.csv]

Idempotent: replaces the table in one transaction. Takes a few seconds.
"""

import csv
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from routing.models import Place
from routing.services.place_names import alias_keys, place_key

# Lower rank wins when two Census rows normalize to the same (state, key).
_KIND_RANK: dict[str, int] = {Place.Kind.PLACE: 0, Place.Kind.COUSUB: 1, Place.Kind.ALIAS: 2}


@dataclass(frozen=True)
class _Candidate:
    """One Census row competing for a (state, key) slot.

    Attributes:
        name: Census name, kept for display.
        kind: "place", "cousub" or "alias".
        lat: Latitude in degrees.
        lon: Longitude in degrees.
        land_sqmi: Land area in square miles, used to break ties.
    """

    name: str
    kind: str
    lat: float
    lon: float
    land_sqmi: float

    def rank(self) -> tuple[int, float]:
        """Return the sort key: lower is better.

        Returns:
            (kind rank, negative land area): incorporated places beat county
            subdivisions, which beat aliases; then the larger area wins (the main
            town, not a tiny namesake).
        """
        return (_KIND_RANK[self.kind], -self.land_sqmi)


def best_places(path: Path) -> tuple[dict[tuple[str, str], _Candidate], int]:
    """Read the places CSV and keep the best candidate for each (state, key).

    Args:
        path: CSV with the columns state, name, kind, lat, lon, land_sqmi.

    Returns:
        The winning candidate for each (state, key), and the number of rows read.
    """
    best: dict[tuple[str, str], _Candidate] = {}
    rows_read = 0
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            rows_read += 1
            state, name = row["state"], row["name"]
            candidate = _Candidate(
                name=name,
                kind=row["kind"],
                lat=float(row["lat"]),
                lon=float(row["lon"]),
                land_sqmi=float(row["land_sqmi"] or 0),
            )
            keyed = [(place_key(name), candidate)]
            keyed += [
                (alias, replace(candidate, kind=Place.Kind.ALIAS)) for alias in alias_keys(name)
            ]
            for key, option in keyed:
                current = best.get((state, key))
                if key and (current is None or option.rank() < current.rank()):
                    best[(state, key)] = option
    return best, rows_read


class Command(BaseCommand):
    """Management command `load_places`."""

    help = "Load US Census Gazetteer places into the Place table."

    def add_arguments(self, parser: Any) -> None:
        """Add the --file option.

        Args:
            parser: The command's argparse parser.
        """
        parser.add_argument("--file", type=Path, default=settings.GAZETTEER_FILE)

    def handle(self, *args: Any, **options: Any) -> None:
        """Replace the Place table with the best candidate for each (state, key).

        Args:
            *args: Unused positional arguments.
            **options: Parsed options; uses "file".
        """
        best, rows_read = best_places(options["file"])
        places = [
            Place(
                state=state,
                key=key,
                name=c.name,
                kind=c.kind,
                lat=c.lat,
                lon=c.lon,
                land_sqmi=c.land_sqmi,
            )
            for (state, key), c in best.items()
        ]
        with transaction.atomic():
            Place.objects.all().delete()
            Place.objects.bulk_create(places, batch_size=5000)
        self.stdout.write(
            self.style.SUCCESS(f"Read {rows_read} Gazetteer rows, stored {len(places)} places.")
        )
