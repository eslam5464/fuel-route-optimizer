from decimal import Decimal

from routing.models import FuelStation, Place


def test_place_and_station_read_well_in_logs_and_shell() -> None:
    place = Place(state="IL", key="chicago", name="Chicago city", kind="place", lat=0, lon=0)
    station = FuelStation(
        opis_id=1, name="PILOT #1", address="I-80", city="Joliet", state="IL",
        retail_price=Decimal("3.09900000"), lat=0, lon=0, geocode_source="gazetteer",
    )  # fmt: skip
    assert str(place) == "Chicago city, IL"
    assert str(station) == "PILOT #1 (Joliet, IL) $3.09900000"
