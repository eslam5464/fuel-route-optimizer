"""Choose where to buy fuel along a route, and how much, to minimize cost.

Pure Python, no Django: easy to unit test and to reason about.

Model:
    * The route is a line from mile 0 (start) to `route_miles` (finish).
    * Stations sit on that line at a mile marker, each with a price per gallon.
    * The tank holds `tank_range_miles` worth of fuel; the truck burns 1 gallon per
      `mpg` miles.
    * We cannot buy at the start (there is no station there), only at stations.

Algorithm (the classic greedy for the "gas station problem"):
    Standing at a station, look at everything reachable on a full tank.

    1. If a cheaper station is reachable, drive to the *first* cheaper one and buy
       only enough fuel to get there (often nothing).
    2. Otherwise this is the cheapest place within reach: fill the tank, then drive
       to the cheapest station in range.

    The finish counts as a station with price 0, so rule 1 makes the truck buy
    exactly enough to arrive with an empty tank. At the start we cannot buy, so we
    look only as far as the starting fuel goes and drive to the first station.

Why it is optimal:
    Every mile must be driven on fuel bought somewhere before it. Rule 1: any gallon
    bought here beyond what reaches a cheaper station could be bought there instead,
    for less. Rule 2: no station within one tank is cheaper, so the fuel for the next
    full tank of miles is cheapest here; filling up is never worse.

Complexity:
    Sorting is O(K log K) for K stations. Each step scans the stations within one
    tank range, so the loop is O(K * W), W = stations per 500 miles (a few hundred at
    most on a 10-mile corridor). Measured under 1 ms for New York to Los Angeles.
"""

from collections.abc import Sequence
from dataclasses import dataclass

# Fuel is tracked in miles of range; this tolerance absorbs float rounding.
_EPSILON = 1e-9


@dataclass(frozen=True)
class Station:
    """A fuel station projected onto the route.

    Attributes:
        id: Station ID, used to look the station up again after planning.
        mile: Distance from the start along the route, in miles.
        price: Price per gallon in USD.
    """

    id: int
    mile: float
    price: float


@dataclass(frozen=True)
class FuelStop:
    """A purchase at one station.

    Attributes:
        station: Where to buy.
        gallons: How much to buy.
        cost: gallons * price, in USD.
    """

    station: Station
    gallons: float
    cost: float


@dataclass(frozen=True)
class FuelPlan:
    """The result of planning: stops in driving order and totals.

    Attributes:
        stops: Purchases in the order they happen.
        total_gallons: Gallons bought at stops, plus the starting fuel when it is costed.
        total_cost: Cost of those gallons, in USD.
        start_fuel_gallons: Fuel in the tank at departure.
        start_fuel_cost: What the starting fuel was charged (0 when not costed).
    """

    stops: list[FuelStop]
    total_gallons: float
    total_cost: float
    start_fuel_gallons: float
    start_fuel_cost: float


class NoStationInRangeError(Exception):
    """The truck cannot reach the next station or the finish.

    Attributes:
        mile: Where the truck is stuck, in miles from the start.
        next_mile: Mile of the next station (or the finish).
        reachable_miles: How far the truck can drive from `mile`.
    """

    def __init__(self, mile: float, next_mile: float, reachable_miles: float) -> None:
        self.mile = mile
        self.next_mile = next_mile
        self.reachable_miles = reachable_miles
        super().__init__(
            f"No fuel station reachable after mile {mile:.1f}: the next station or the "
            f"finish is at mile {next_mile:.1f}, but the truck can only reach mile "
            f"{mile + reachable_miles:.1f}."
        )


def plan_fuel_stops(
    stations: Sequence[Station],
    route_miles: float,
    *,
    tank_range_miles: float,
    mpg: float,
    start_fuel_gallons: float,
    start_fuel_price: float | None = None,
) -> FuelPlan:
    """Return the cheapest set of fuel stops for the route.

    Args:
        stations: Stations near the route, in any order. Stations before mile 0 or at
            or after the finish are ignored.
        route_miles: Route length in miles.
        tank_range_miles: Miles the truck can drive on a full tank.
        mpg: Miles per gallon.
        start_fuel_gallons: Fuel in the tank at departure, from 0 to a full tank.
        start_fuel_price: Price to charge the starting fuel at, or None to treat
            it as free (setting COST_START_FUEL).

    Returns:
        The stops in driving order with gallons and cost, and the totals.

    Raises:
        ValueError: If start_fuel_gallons is negative or more than a full tank.
        NoStationInRangeError: If some stretch is longer than the truck can drive.
    """
    capacity_gallons = tank_range_miles / mpg
    if not 0 <= start_fuel_gallons <= capacity_gallons + _EPSILON:
        raise ValueError("start_fuel_gallons must be between 0 and the tank capacity")

    # Only stations on the trip matter; the finish is a free "station" at the end.
    ahead = sorted((s for s in stations if 0 <= s.mile < route_miles), key=lambda s: s.mile)
    nodes = [*ahead, Station(id=-1, mile=route_miles, price=0.0)]
    finish_index = len(nodes) - 1

    stops: list[FuelStop] = []
    fuel = start_fuel_gallons * mpg  # current range, in miles
    here: Station | None = None  # None = the start, where we cannot buy
    next_index = 0  # first node ahead of the truck

    while True:
        here_mile = here.mile if here else 0.0
        here_price = here.price if here else float("inf")
        # At a station we may fill up, so we look a full tank ahead.
        horizon = here_mile + (tank_range_miles if here else fuel)
        end = next_index
        while end < len(nodes) and nodes[end].mile <= horizon + _EPSILON:
            end += 1
        reachable = range(next_index, end)
        if not reachable:
            raise NoStationInRangeError(
                mile=here_mile,
                next_mile=nodes[next_index].mile,
                reachable_miles=horizon - here_mile,
            )

        cheaper = next((i for i in reachable if nodes[i].price < here_price), None)
        if cheaper is not None:
            # Rule 1: buy only enough to reach the first cheaper station (or the finish).
            target = cheaper
            buy_miles = max(0.0, (nodes[target].mile - here_mile) - fuel)
        else:
            # Rule 2: cheapest place in range. Fill up, continue from the cheapest next one.
            target = min(reachable, key=lambda i: (nodes[i].price, -nodes[i].mile))
            buy_miles = tank_range_miles - fuel

        if here is not None and buy_miles > _EPSILON:
            gallons = buy_miles / mpg
            stops.append(FuelStop(station=here, gallons=gallons, cost=gallons * here.price))
            fuel += buy_miles

        fuel = max(0.0, fuel - (nodes[target].mile - here_mile))
        if target == finish_index:
            break
        here = nodes[target]
        next_index = target + 1

    costed = start_fuel_price is not None
    start_cost = start_fuel_gallons * start_fuel_price if start_fuel_price is not None else 0.0
    return FuelPlan(
        stops=stops,
        total_gallons=sum(s.gallons for s in stops) + (start_fuel_gallons if costed else 0.0),
        total_cost=sum(s.cost for s in stops) + start_cost,
        start_fuel_gallons=start_fuel_gallons,
        start_fuel_cost=start_cost,
    )
