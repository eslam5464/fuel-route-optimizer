import pytest

from routing.models import Place
from routing.services.geocoding import _lookup_city_state
from routing.services.place_names import alias_keys, place_key
from routing.services.place_search import places_with_prefix, search_places

PLACES = [
    # state, census name, kind, land area
    ("IL", "Chicago city", "place", 227.0),
    ("CA", "Chico city", "place", 33.0),
    ("OK", "Chickasha city", "place", 28.0),
    ("TX", "Pecos city", "place", 7.0),
    ("TX", "Pecos Ranch CDP", "place", 100.0),
    ("IL", "Springfield city", "place", 66.0),
    ("MO", "Springfield city", "place", 82.0),
    ("TN", "Nashville-Davidson metropolitan government (balance)", "place", 475.0),
    ("TN", "Nashville-Davidson metropolitan government (balance)", "alias", 475.0),
    ("MO", "St. Louis city", "place", 61.0),
    ("AK", "Chistochina CDP", "place", 400.0),
    ("TX", "Chireno-Martinsville CCD", "cousub", 300.0),
    ("TX", "San Antonio city", "place", 498.0),
    ("CA", "San Benito-Bitterwater CCD", "alias", 1040.0),
]


@pytest.fixture
def places() -> None:
    for i, (state, name, kind, area) in enumerate(PLACES):
        key = alias_keys(name)[0] if kind == "alias" else place_key(name)
        Place.objects.create(
            state=state, key=key, name=name, kind=kind, lat=30.0 + i, lon=-90.0, land_sqmi=area
        )


def names(query: str, **kwargs: int) -> list[str]:
    return [s.display_name for s in search_places(query, **kwargs)]


@pytest.mark.django_db
def test_prefix_matches_ranked_by_land_area(places: None) -> None:
    assert names("chi")[:3] == ["Chicago, IL", "Chico, CA", "Chickasha, OK"]


@pytest.mark.django_db
def test_cities_rank_before_larger_cdps_and_county_subdivisions(places: None) -> None:
    assert names("chi")[3:] == ["Chistochina, AK", "Chireno-Martinsville, TX"]


@pytest.mark.django_db
def test_alias_of_a_county_subdivision_ranks_like_one(places: None) -> None:
    assert names("san") == ["San Antonio, TX", "San Benito, CA"]


@pytest.mark.django_db
def test_exact_match_beats_larger_prefix_match(places: None) -> None:
    assert names("pecos") == ["Pecos, TX", "Pecos Ranch, TX"]


@pytest.mark.django_db
def test_matching_ignores_case_spaces_and_abbreviations(places: None) -> None:
    assert names("ST LOU") == ["St. Louis, MO"]
    assert names("saint l") == ["St. Louis, MO"]


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["springfield, il", "Springfield, Illinois", "spring, IL"])
def test_state_after_comma_filters(places: None, query: str) -> None:
    assert names(query) == ["Springfield, IL"]


@pytest.mark.django_db
def test_unknown_state_returns_nothing(places: None) -> None:
    assert names("springfield, zz") == []


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["", "c", " , IL", "!!"])
def test_short_query_returns_nothing(places: None, query: str) -> None:
    assert names(query) == []


@pytest.mark.django_db
def test_limit(places: None) -> None:
    assert names("chi", limit=2) == ["Chicago, IL", "Chico, CA"]


@pytest.mark.django_db
def test_alias_uses_the_name_before_the_hyphen(places: None) -> None:
    assert names("nashville") == ["Nashville, TN", "Nashville-Davidson, TN"]


@pytest.mark.django_db
def test_every_name_resolves_back_to_its_place(places: None) -> None:
    for query in ["chi", "pecos", "spring", "nash", "st lou"]:
        for suggestion in search_places(query):
            place = _lookup_city_state(suggestion.display_name)
            assert place is not None, suggestion.display_name
            assert (place.lat, place.lon) == (suggestion.lat, suggestion.lon)


@pytest.mark.django_db
def test_prefix_range_matches_like_startswith(places: None) -> None:
    for prefix in ["chi", "sa", "nashville", "pecos", "zz"]:
        expected = set(Place.objects.filter(key__startswith=prefix).values_list("id", flat=True))
        assert set(places_with_prefix(prefix).values_list("id", flat=True)) == expected


@pytest.mark.django_db
def test_prefix_lookup_uses_an_index() -> None:
    plan = places_with_prefix("chi").explain()
    assert "USING INDEX" in plan or "USING COVERING INDEX" in plan, plan
