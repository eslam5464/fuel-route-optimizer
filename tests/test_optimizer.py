"""Optimizer tests. Expected values are worked out by hand in each docstring."""

import random

import pytest

from routing.services.optimizer import FuelPlan, NoStationInRangeError, Station, plan_fuel_stops

TANK = 500.0  # miles
MPG = 10.0
FULL = TANK / MPG  # 50 gallons


def plan(stations: list[Station], route_miles: float, **kwargs: float) -> FuelPlan:
    kwargs.setdefault("start_fuel_gallons", FULL)
    return plan_fuel_stops(stations, route_miles, tank_range_miles=TANK, mpg=MPG, **kwargs)


def test_short_route_needs_no_stop() -> None:
    """100-mile trip on a full 500-mile tank: buy nothing."""
    result = plan([Station(id=1, mile=50, price=3.0)], route_miles=100)
    assert result.stops == []
    assert result.total_gallons == 0
    assert result.total_cost == 0


def test_one_stop_buys_just_enough_to_finish() -> None:
    """700 miles, full tank, one station at mile 300 ($3).

    Arrive at mile 300 with 200 miles left; need 400 to finish: buy 200 miles = 20 gal = $60.
    """
    result = plan([Station(id=1, mile=300, price=3.0)], route_miles=700)
    assert [(s.station.id, s.gallons, s.cost) for s in result.stops] == [(1, 20.0, 60.0)]
    assert result.total_gallons == 20.0
    assert result.total_cost == 60.0


def test_skips_buying_when_cheaper_station_is_ahead() -> None:
    """900 miles, full tank. A@100 $4.00, B@400 $3.00.

    At A (400 miles left) the cheaper B is reachable, so buy nothing at A.
    At B (100 miles left) the finish is 500 miles away: buy 400 miles = 40 gal * $3 = $120.
    """
    stations = [Station(id=1, mile=100, price=4.0), Station(id=2, mile=400, price=3.0)]
    result = plan(stations, route_miles=900)
    assert [(s.station.id, s.gallons, s.cost) for s in result.stops] == [(2, 40.0, 120.0)]


def test_several_stops_fill_up_when_nothing_cheaper_in_range() -> None:
    """1,400 miles, full tank. A@450 $3.00, B@800 $3.50, C@1000 $2.50.

    A: 50 miles left. Nothing cheaper within 500 (B dearer, C at 1000 > 950): fill up,
       buy 450 miles = 45 gal = $135. Continue to the cheapest in range, B.
    B: 150 miles left. C is cheaper and 200 away: buy 50 miles = 5 gal = $17.50.
    C: 0 left. Finish 400 away: buy 40 gal = $100.
    Total 90 gal ((1400 - 500) / 10), $252.50.
    """
    stations = [
        Station(id=1, mile=450, price=3.0),
        Station(id=2, mile=800, price=3.5),
        Station(id=3, mile=1000, price=2.5),
    ]
    result = plan(stations, route_miles=1400)
    assert [(s.station.id, s.gallons) for s in result.stops] == [(1, 45.0), (2, 5.0), (3, 40.0)]
    assert result.total_gallons == pytest.approx(90.0)
    assert result.total_cost == pytest.approx(252.5)


def test_gap_longer_than_tank_range_raises_clear_error() -> None:
    """Station at mile 300, finish at 1,200: from mile 300 the truck reaches only mile 800."""
    with pytest.raises(NoStationInRangeError) as error:
        plan([Station(id=1, mile=300, price=3.0)], route_miles=1200)
    assert error.value.mile == 300
    assert error.value.next_mile == 1200


def test_first_station_beyond_starting_fuel_raises() -> None:
    """Start with 20 gallons (200 miles); the only station is at mile 250."""
    with pytest.raises(NoStationInRangeError) as error:
        plan([Station(id=1, mile=250, price=3.0)], route_miles=600, start_fuel_gallons=20)
    assert error.value.mile == 0


def test_empty_tank_buys_at_station_on_start() -> None:
    """Empty tank, station at mile 0 ($3), 300-mile trip: buy 30 gal = $90 there."""
    result = plan([Station(id=1, mile=0, price=3.0)], route_miles=300, start_fuel_gallons=0)
    assert [(s.station.id, s.gallons, s.cost) for s in result.stops] == [(1, 30.0, 90.0)]


def test_starting_fuel_is_costed_when_price_given() -> None:
    """Full tank charged at $3.20: 50 gal = $160 on top of nothing bought (short trip)."""
    result = plan([], route_miles=100, start_fuel_price=3.2)
    assert result.start_fuel_cost == pytest.approx(160.0)
    assert result.total_cost == pytest.approx(160.0)
    assert result.total_gallons == 50.0


def test_stations_behind_start_or_past_finish_are_ignored() -> None:
    stations = [Station(id=1, mile=-5, price=1.0), Station(id=2, mile=150, price=1.0)]
    assert plan(stations, route_miles=100).stops == []


def brute_force_cost(stations: list[Station], route_miles: int, tank: int, start: int) -> float:
    """Exact minimum cost by dynamic programming over whole miles of fuel.

    State: (station index, fuel in miles on arrival). At each station buy any whole
    number of miles of fuel, then drive to the next station. Independent of the greedy.
    """
    points = sorted(stations, key=lambda s: s.mile)
    miles = [int(s.mile) for s in points]  # whole miles by construction
    best = {start - miles[0]: 0.0} if start >= miles[0] else {}
    for i, station in enumerate(points):
        nxt = miles[i + 1] if i + 1 < len(points) else route_miles
        leg = nxt - miles[i]
        new: dict[int, float] = {}
        for fuel, cost in best.items():
            for buy in range(0, tank - fuel + 1):
                left = fuel + buy - leg
                if left >= 0:
                    total = cost + buy / MPG * station.price
                    new[left] = min(new.get(left, float("inf")), total)
        best = new
    return min(best.values()) if best else float("inf")


@pytest.mark.parametrize("seed", range(200))
def test_greedy_matches_brute_force_on_random_routes(seed: int) -> None:
    """Small random instances (tank 10 miles): greedy cost equals the exact optimum.

    136 of the 200 seeds are feasible; the rest must raise NoStationInRangeError.
    """
    rng = random.Random(seed)
    route = rng.randint(15, 40)
    miles = sorted(rng.sample(range(1, route), rng.randint(3, 10)))
    stations = [
        Station(id=i, mile=m, price=rng.choice([2.5, 3.0, 3.25, 3.5, 4.0]))
        for i, m in enumerate(miles)
    ]
    expected = brute_force_cost(stations, route, tank=10, start=10)
    try:
        result = plan_fuel_stops(
            stations, route, tank_range_miles=10, mpg=MPG, start_fuel_gallons=1.0
        )
    except NoStationInRangeError:
        assert expected == float("inf")
        return
    assert result.total_cost == pytest.approx(expected)


@pytest.mark.parametrize("start_fuel", [-1.0, FULL + 1])
def test_starting_fuel_outside_the_tank_is_rejected(start_fuel: float) -> None:
    with pytest.raises(ValueError, match="start_fuel_gallons"):
        plan([], 100, start_fuel_gallons=start_fuel)
