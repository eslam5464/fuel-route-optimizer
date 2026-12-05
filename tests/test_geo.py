"""Geometry tests with hand-checkable values.

On a sphere of radius 3958.8 miles, one degree of arc is 69.09 miles.
"""

import numpy as np
import pytest

from routing.services.geo import (
    chord_to_miles,
    cumulative_miles,
    haversine_miles,
    miles_to_chord,
    resample_polyline,
    simplify_polyline,
    to_unit_vectors,
)

DEGREE = 69.09


def arr(*values: float) -> np.ndarray:
    return np.array(values, dtype=np.float64)


def test_one_degree_along_equator_and_meridian() -> None:
    assert haversine_miles(arr(0), arr(0), arr(0), arr(1))[0] == pytest.approx(DEGREE, abs=0.01)
    assert haversine_miles(arr(40), arr(-100), arr(41), arr(-100))[0] == pytest.approx(
        DEGREE, abs=0.01
    )


def test_new_york_to_los_angeles_straight_line() -> None:
    """Published great-circle distance is about 2,445 miles."""
    distance = haversine_miles(arr(40.7128), arr(-74.0060), arr(34.0522), arr(-118.2437))[0]
    assert distance == pytest.approx(2445, abs=5)


def test_chord_conversion_round_trips_and_matches_haversine() -> None:
    assert chord_to_miles(np.array([miles_to_chord(10.0)]))[0] == pytest.approx(10.0)
    points = to_unit_vectors(arr(40, 41), arr(-100, -100))
    chord = np.linalg.norm(points[0] - points[1])
    assert chord_to_miles(np.array([chord]))[0] == pytest.approx(DEGREE, abs=0.01)


def test_cumulative_and_resampled_miles() -> None:
    lat, lon = arr(0, 0, 0), arr(0, 1, 3)  # 69 then 138 miles
    assert cumulative_miles(lat, lon) == pytest.approx([0, DEGREE, 3 * DEGREE], abs=0.05)
    _, sampled_lon, miles = resample_polyline(lat, lon, step_miles=10)
    assert np.diff(miles).max() <= 10
    assert (sampled_lon[0], sampled_lon[-1], miles[-1]) == pytest.approx(
        (0, 3, 3 * DEGREE), abs=0.05
    )


def test_simplify_drops_collinear_points_and_keeps_corners() -> None:
    # An "L": 11 points east along the equator, then 10 points north.
    lat = np.array([0.0] * 11 + [0.1 * i for i in range(1, 11)])
    lon = np.array([0.1 * i for i in range(11)] + [1.0] * 10)
    assert simplify_polyline(lat, lon, tolerance_miles=0.1).tolist() == [0, 10, 20]


def test_simplify_keeps_point_just_outside_tolerance() -> None:
    # Middle point sits 0.01 degree (0.69 mi) north of a straight equator segment.
    lat, lon = arr(0, 0.01, 0), arr(0, 0.5, 1)
    assert simplify_polyline(lat, lon, tolerance_miles=0.5).tolist() == [0, 1, 2]
    assert simplify_polyline(lat, lon, tolerance_miles=1.0).tolist() == [0, 2]


def test_simplify_keeps_lines_of_one_or_two_points() -> None:
    assert simplify_polyline(arr(0), arr(0), tolerance_miles=1.0).tolist() == [0]
    assert simplify_polyline(arr(0, 1), arr(0, 1), tolerance_miles=1.0).tolist() == [0, 1]


def test_simplify_loop_that_returns_to_its_start() -> None:
    # First and last points coincide, so there is no great circle through them; the
    # point 0.69 mi away is measured from the start instead.
    lat, lon = arr(0, 0.01, 0), arr(0, 0, 0)
    assert simplify_polyline(lat, lon, tolerance_miles=0.5).tolist() == [0, 1, 2]
    assert simplify_polyline(lat, lon, tolerance_miles=1.0).tolist() == [0, 2]
