from pathlib import Path

import pytest
from django.core.management import call_command

from routing.models import Place

HEADER = "state,name,kind,lat,lon,land_sqmi\n"


def write_csv(tmp_path: Path, rows: str) -> Path:
    path = tmp_path / "places.csv"
    path.write_text(HEADER + rows, encoding="utf-8")
    return path


@pytest.mark.django_db
def test_incorporated_place_beats_township_with_same_name(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path,
        "NJ,Springfield township,cousub,40.0,-74.0,50\nNJ,Springfield city,place,40.1,-74.1,5\n",
    )
    call_command("load_places", file=path)
    place = Place.objects.get(state="NJ", key="springfield")
    assert (place.kind, place.lat) == ("place", 40.1)


@pytest.mark.django_db
def test_larger_area_wins_between_same_kind(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path, "TX,Pecos city,place,31.4,-103.5,7\nTX,Pecos CDP,place,35.0,-100.0,1\n"
    )
    call_command("load_places", file=path)
    assert Place.objects.get(state="TX", key="pecos").lat == 31.4


@pytest.mark.django_db
def test_land_area_is_stored(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "TX,Pecos city,place,31.4,-103.5,7.25\n")
    call_command("load_places", file=path)
    assert Place.objects.get(state="TX", key="pecos").land_sqmi == 7.25


@pytest.mark.django_db
def test_consolidated_city_gets_alias_key(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path,
        "GA,Augusta-Richmond County consolidated government (balance),place,33.4,-82.0,300\n",
    )
    call_command("load_places", file=path)
    alias = Place.objects.get(state="GA", key="augusta")
    assert alias.kind == "alias"


@pytest.mark.django_db
def test_reload_replaces_table(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "IL,Utica village,place,41.3,-89.0,1\n")
    call_command("load_places", file=path)
    call_command("load_places", file=path)
    assert Place.objects.count() == 1
