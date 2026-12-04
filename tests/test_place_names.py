import pytest

from routing.services.place_names import alias_keys, display_name, place_key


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


@pytest.mark.parametrize(
    ("census", "shown"),
    [
        ("St. Louis city", "St. Louis"),
        ("Mahwah township", "Mahwah"),
        ("McCalla city", "McCalla"),
        ("Cañon City city", "Cañon City"),
        ("Abanda CDP", "Abanda"),
        ("Nashville-Davidson metropolitan government (balance)", "Nashville-Davidson"),
        ("Juneau city and borough", "Juneau"),
    ],
)
def test_display_name_drops_census_suffix_and_keeps_case(census: str, shown: str) -> None:
    assert display_name(census) == shown
