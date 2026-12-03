"""Geometry helpers on a spherical Earth.

A sphere instead of the WGS84 ellipsoid is off by at most about 0.5% in distance,
far below the error of locating truck stops by city centroid.
"""

import numpy as np
from numpy.typing import NDArray

EARTH_RADIUS_MILES = 3958.8

FloatArray = NDArray[np.float64]


def to_unit_vectors(lat: FloatArray, lon: FloatArray) -> FloatArray:
    """Convert latitude and longitude to 3D points on the unit sphere.

    Straight-line (chord) distance between these points grows monotonically with the
    great-circle distance, so an ordinary KD-tree on them answers "within X miles"
    exactly, with no distortion near the poles or across longitudes.

    Args:
        lat: Latitudes in degrees.
        lon: Longitudes in degrees.

    Returns:
        Array of shape (n, 3) with x, y, z on the unit sphere.
    """
    lat_r, lon_r = np.radians(lat), np.radians(lon)
    cos_lat = np.cos(lat_r)
    return np.column_stack((cos_lat * np.cos(lon_r), cos_lat * np.sin(lon_r), np.sin(lat_r)))


def miles_to_chord(miles: float) -> float:
    """Convert a great-circle distance to a chord length on the unit sphere.

    Args:
        miles: Distance along the Earth's surface.

    Returns:
        Straight-line distance between the two points on the unit sphere.
    """
    return float(2 * np.sin(miles / (2 * EARTH_RADIUS_MILES)))


def chord_to_miles(chord: FloatArray) -> FloatArray:
    """Convert chord lengths on the unit sphere to great-circle miles.

    Args:
        chord: Straight-line distances on the unit sphere.

    Returns:
        Distances along the Earth's surface, in miles.
    """
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0, 1))


def haversine_miles(
    lat1: FloatArray, lon1: FloatArray, lat2: FloatArray, lon2: FloatArray
) -> FloatArray:
    """Return the great-circle distance between paired points (haversine formula).

    Args:
        lat1: Latitudes of the first points, in degrees.
        lon1: Longitudes of the first points, in degrees.
        lat2: Latitudes of the second points, in degrees.
        lon2: Longitudes of the second points, in degrees.

    Returns:
        Distance from each first point to its paired second point, in miles.
    """
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def cumulative_miles(lat: FloatArray, lon: FloatArray) -> FloatArray:
    """Return the distance along a polyline from its first point to each point.

    Args:
        lat: Latitudes of the vertices, in degrees.
        lon: Longitudes of the vertices, in degrees.

    Returns:
        Miles from the first vertex, one value per vertex; starts at 0.
    """
    segments = haversine_miles(lat[:-1], lon[:-1], lat[1:], lon[1:])
    return np.concatenate(([0.0], np.cumsum(segments)))


def resample_polyline(
    lat: FloatArray, lon: FloatArray, step_miles: float
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Return evenly spaced points along a polyline.

    Routing engines return dense vertices in cities and sparse ones on straight
    interstates. Even spacing makes the corridor search uniform and bounds its cost
    by route length, not by how detailed the geometry happens to be.

    Args:
        lat: Latitudes of the vertices, in degrees.
        lon: Longitudes of the vertices, in degrees.
        step_miles: Largest spacing between consecutive output points.

    Returns:
        (lat, lon, mile) arrays of the sampled points; mile is the distance along
        the polyline from its start. The first and last vertices are included.
    """
    miles = cumulative_miles(lat, lon)
    total = float(miles[-1])
    count = max(2, int(np.ceil(total / step_miles)) + 1)
    sample_miles = np.linspace(0.0, total, count)
    # Linear interpolation in lat/lon is accurate at a ~1 mile step.
    return np.interp(sample_miles, miles, lat), np.interp(sample_miles, miles, lon), sample_miles


def simplify_polyline(lat: FloatArray, lon: FloatArray, tolerance_miles: float) -> NDArray[np.intp]:
    """Simplify a polyline with the Douglas-Peucker algorithm.

    The provider's geometry for a cross-country trip has about 35,000 points.
    Points that lie within `tolerance_miles` of the simplified line are dropped,
    so the drawn route looks the same with about a tenth of the points.

    Distances are measured on the sphere: a point's distance to the line A-B is its
    distance to the great circle through A and B, from the unit vectors' dot
    product with that circle's normal. No map projection is involved.

    Args:
        lat: Latitudes in degrees.
        lon: Longitudes in degrees.
        tolerance_miles: Largest allowed distance between a dropped point and the
            simplified line.

    Returns:
        Indices of the points to keep, in order. Always includes the first and last.
    """
    n = len(lat)
    if n < 3:
        return np.arange(n)
    x, y, z = to_unit_vectors(lat, lon).T
    # For a unit normal N of the plane through A and B, |P . N| = sin(angle from P to
    # that great circle). Comparing it with sin(tolerance) avoids an arcsin per point.
    limit = np.sin(tolerance_miles / EARTH_RADIUS_MILES)
    keep = np.zeros(n, dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, n - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        # Normal N = A x B, written out with plain floats: much faster than np.cross
        # for a single pair, and this loop runs thousands of times.
        ax, ay, az = float(x[first]), float(y[first]), float(z[first])
        bx, by, bz = float(x[last]), float(y[last]), float(z[last])
        nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        norm = (nx * nx + ny * ny + nz * nz) ** 0.5
        inner = slice(first + 1, last)
        if norm < 1e-15:  # A and B coincide: measure the chord to A instead
            offsets = np.sqrt((x[inner] - ax) ** 2 + (y[inner] - ay) ** 2 + (z[inner] - az) ** 2)
            threshold = miles_to_chord(tolerance_miles)
        else:
            offsets = np.abs(x[inner] * nx + y[inner] * ny + z[inner] * nz) / norm
            threshold = limit
        farthest = int(np.argmax(offsets))
        if offsets[farthest] > threshold:
            split = first + 1 + farthest
            keep[split] = True
            stack.extend(((first, split), (split, last)))
    return np.flatnonzero(keep)
