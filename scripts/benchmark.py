"""Measure API response times against a running server.

    uv run python scripts/benchmark.py [--base-url http://localhost:8000] [--repeat 20]

Start the server fresh first, so the first request of each route is a real cold
request (route not cached). Reports, per route: the cold request, then the median
and p95 of the repeated (cached) requests, measured by the client end to end.
"""

import argparse
import statistics
import time
from typing import Any

import requests

ROUTES = [
    ("New York, NY", "Los Angeles, CA"),
    ("Chicago, IL", "Houston, TX"),
    ("Dallas, TX", "Austin, TX"),
]


def timed_get(
    session: requests.Session, url: str, start: str, finish: str
) -> tuple[float, requests.Response]:
    """Request one route and time it from the client side.

    Args:
        session: HTTP session, reused so connection setup is not measured each time.
        url: The route API URL.
        start: Start location text.
        finish: Finish location text.

    Returns:
        The elapsed time in milliseconds, and the response.

    Raises:
        requests.HTTPError: If the API answers with an error status.
    """
    started = time.perf_counter()
    response = session.get(url, params={"start": start, "finish": finish}, timeout=60)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.raise_for_status()
    return elapsed_ms, response


def percentile(sorted_values: list[float], fraction: float) -> float:
    """Return a percentile by the nearest-rank method.

    Args:
        sorted_values: Measurements in ascending order.
        fraction: Percentile as a fraction, e.g. 0.95.

    Returns:
        The value at that rank.
    """
    return sorted_values[round(fraction * (len(sorted_values) - 1))]


def main() -> None:
    """Run every route once cold, then `--repeat` times warm, and print a table."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--repeat", type=int, default=20)
    args = parser.parse_args()
    url = f"{args.base_url.rstrip('/')}/api/v1/route/"
    session = requests.Session()

    print(f"{'route':<36}{'miles':>8}{'stops':>6}{'cost':>10}{'calls':>6}"
          f"{'cold ms':>9}{'warm p50':>10}{'warm p95':>10}{'KB':>6}")  # fmt: skip
    for start, finish in ROUTES:
        cold_ms, response = timed_get(session, url, start, finish)
        body: dict[str, Any] = response.json()
        warm = sorted(timed_get(session, url, start, finish)[0] for _ in range(args.repeat))
        print(
            f"{start + ' -> ' + finish:<36}{body['route']['distance_miles']:>8.0f}"
            f"{body['summary']['number_of_stops']:>6}{body['summary']['total_cost']:>10.2f}"
            f"{body['meta']['external_calls']:>6}{cold_ms:>9.0f}"
            f"{statistics.median(warm):>10.1f}{percentile(warm, 0.95):>10.1f}"
            f"{len(response.content) / 1024:>6.0f}"
        )
        print(f"{'':<36}provider {body['meta']['provider']}, "
              f"cold server phases: {body['meta']['timings_ms']}")  # fmt: skip
        if body["meta"]["route_cache_hit"]:
            print(f"{'':<36}WARNING: first request was a cache hit; restart the server.")


if __name__ == "__main__":
    main()
