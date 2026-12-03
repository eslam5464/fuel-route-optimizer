import pytest

from routing.services.place_names import alias_keys, place_key


@pytest.mark.parametrize(
    ("raw", "census"),
    [
        ("Big Cabin", "Big Cabin town"),
        ("Mc Calla", "McCalla city"),
        ("De Forest", "DeForest village"),
        ("Winston Salem", "Winston-Salem city"),
        ("St. Louis", "St. Louis city"),
        ("Saint Louis", "St. Louis city"),
        ("Ft Worth", "Fort Worth city"),
        ("Canon City", "Cañon City city"),
        ("Mahwah", "Mahwah township"),
    ],
)
def test_csv_city_matches_census_name(raw: str, census: str) -> None:
    assert place_key(raw) == place_key(census)


def test_consolidated_city_has_short_alias() -> None:
    assert alias_keys("Augusta-Richmond County consolidated government (balance)") == ["augusta"]
    assert alias_keys("Tomah city") == []
