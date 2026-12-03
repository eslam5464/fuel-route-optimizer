"""Build `data/us_places.csv` from the US Census Gazetteer files (run once, output is committed).

Sources (public domain, US Census Bureau, 2025 Gazetteer):
  https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_place_national.zip
  https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_cousubs_national.zip

Usage:
  uv run python scripts/build_us_places.py <place_national.txt> <cousubs_national.txt>

The output keeps only what we need (state, name, lat, lon, kind, land area) so the
repository carries a 3.7 MB file instead of the raw 7.3 MB text files.
"""

import csv
import sys
from pathlib import Path
from typing import TypedDict

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "us_places.csv"


class PlaceRow(TypedDict):
    """One row of data/us_places.csv. Values stay text, as read from the Census file.

    Attributes:
        state: Two-letter state code.
        name: Census name, e.g. "Breezewood CDP".
        kind: "place" or "cousub".
        lat: Latitude of the internal point, in degrees.
        lon: Longitude of the internal point, in degrees.
        land_sqmi: Land area in square miles.
    """

    state: str
    name: str
    kind: str
    lat: str
    lon: str
    land_sqmi: str


def read_gazetteer(path: str, kind: str) -> list[PlaceRow]:
    """Read one pipe-delimited Census Gazetteer file.

    Args:
        path: Path to the unzipped Gazetteer text file.
        kind: Label stored with every row: "place" or "cousub".

    Returns:
        One PlaceRow per Gazetteer row.
    """
    rows: list[PlaceRow] = []
    with open(path, encoding="utf-8") as handle:
        for raw in csv.DictReader(handle, delimiter="|"):
            row = {key.strip(): value.strip() for key, value in raw.items()}
            rows.append(
                PlaceRow(
                    state=row["USPS"],
                    name=row["NAME"],
                    kind=kind,
                    lat=row["INTPTLAT"],
                    lon=row["INTPTLONG"],
                    land_sqmi=row["ALAND_SQMI"],
                )
            )
    return rows


def main(place_path: str, cousub_path: str) -> None:
    """Write data/us_places.csv from the places and county-subdivision files.

    Args:
        place_path: Path to the Gazetteer places file (incorporated places and CDPs).
        cousub_path: Path to the Gazetteer county subdivisions file (towns, townships).
    """
    rows = read_gazetteer(place_path, "place") + read_gazetteer(cousub_path, "cousub")
    with open(OUTPUT, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(PlaceRow.__annotations__))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {OUTPUT}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
