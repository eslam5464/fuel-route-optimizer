# Fuel Route Optimizer

[![CI](https://github.com/eslam5464/fuel-route-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/eslam5464/fuel-route-optimizer/actions/workflows/ci.yml)
[![Coverage](https://raw.githubusercontent.com/eslam5464/fuel-route-optimizer/python-coverage-comment-action-data/badge.svg)](https://github.com/eslam5464/fuel-route-optimizer/tree/python-coverage-comment-action-data)
[![security: bandit](https://img.shields.io/badge/security-bandit-yellow.svg)](https://github.com/PyCQA/bandit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)](.python-version)
[![Django 6.1](https://img.shields.io/badge/django-6.1-0C4B33.svg)](pyproject.toml)

A Django REST API that takes a start and a finish in the USA and returns:

- the driving route (GeoJSON) and a map page that draws it,
- the cheapest places to buy fuel along the route for a truck with a **500-mile range**,
- how many gallons to buy at each stop, and the **total fuel cost at 10 MPG**.

A typical request makes **one** external API call (the route). Repeated trips make **zero**.

```
GET /api/v1/route/?start=New York, NY&finish=Los Angeles, CA
```

Stack: Python 3.14, Django 6.1.4, Django REST Framework 3.18.3, numpy and scipy, uv.

---

## Quick start

### Docker (one command)

```bash
docker compose up --build
```

Open http://localhost:8000/map/ or call http://localhost:8000/api/v1/route/?start=Chicago,%20IL&finish=Houston,%20TX.
The image builds the station database while it builds, fully offline, so the container is ready as soon as it starts.

### Local (uv)

```bash
uv sync
cp .env.example .env              # optional: add ORS_API_KEY
uv run python manage.py migrate
uv run python manage.py load_places      # US Census places, about 5 s
uv run python manage.py load_stations    # fuel CSV, geocoded offline, about 3 s
uv run python manage.py runserver
```

### Routing provider and API key

| `ORS_API_KEY` | Provider | Notes |
|---|---|---|
| set | [OpenRouteService](https://openrouteservice.org/dev/#/signup) on `api.heigit.org` | Truck profile (`driving-hgv`), also geocodes free-text addresses. Free Standard plan: 2,000 routes and 3,000 geocodes a day. |
| empty | Public [OSRM](https://project-osrm.org/) server | No signup at all. Car profile. Accepts `City, ST` and `lat,lon`, not street addresses. |

The reviewer can run everything with no key. All settings are environment variables; see [.env.example](.env.example).

---

## API

`GET /api/v1/route/?start=...&finish=...` or `POST /api/v1/route/` with `{"start": "...", "finish": "..."}`.

`start` and `finish` accept:

| Form | Example | External calls |
|---|---|---|
| City and state | `Chicago, IL`, `chicago, illinois`, `Chicago, IL, USA` | 0 (local lookup) |
| Coordinates | `41.8781,-87.6298` | 0 |
| Free-text address | `350 5th Ave, New York` | 1, cached (needs `ORS_API_KEY`) |

Response (shortened):

```json
{
  "start":  {"query": "New York, NY", "display_name": "New York city, NY", "lat": 40.662712, "lon": -73.938677, "resolved_by": "local"},
  "finish": {"query": "Los Angeles, CA", "display_name": "Los Angeles city, CA", "lat": 34.019394, "lon": -118.410825, "resolved_by": "local"},
  "route": {"distance_miles": 2793.0, "geometry": {"type": "LineString", "coordinates": [[-73.93872, 40.6631], "..."]}},
  "fuel_stops": [
    {"stop_number": 1, "station_id": 72781, "name": "SHEETZ #774", "address": "I-70 & SR-83", "city": "New Concord", "state": "OH",
     "lat": 39.993658, "lon": -81.738064, "mile_marker": 470.0, "off_route_miles": 1.0,
     "price_per_gallon": 3.059, "gallons": 6.39, "cost": 19.56}
  ],
  "summary": {"total_gallons": 229.3, "total_cost": 676.22, "number_of_stops": 10, "mpg": 10.0,
              "tank_range_miles": 500.0, "start_fuel_gallons": 50.0, "start_fuel_costed": false,
              "start_fuel_cost": 0.0, "corridor_miles": 10.0, "stations_considered": 410},
  "meta": {"provider": "openrouteservice", "external_calls": 1, "route_cache_hit": false,
           "timings_ms": {"geocode": 3.99, "routing": 479.31, "station_search": 7.97, "optimize": 1.15, "total": 495.68}}
}
```

Errors return `{"error": "<code>", "detail": "<message>"}`:

| Status | `error` | When |
|---|---|---|
| 400 | (field errors) | `start` or `finish` missing, too long, or the same place |
| 400 | `location_not_found` | Not found, or outside the USA |
| 400 | `geocoding_unavailable` | Street address given but no `ORS_API_KEY` |
| 422 | `no_station_in_range` | A stretch of the route is longer than the tank range with no station in the corridor |
| 502 | `routing_failed` | The routing provider failed or found no route |

**Place autocomplete:** `GET /api/v1/places/?q=chi` suggests up to 8 US places whose name starts with `q`, from the local Census table: **0 external calls**, about 2 ms (an index on the place key; browsers cache answers for an hour). Add `, ST` or a state name to filter (`springfield, il`). Incorporated cities rank first, then CDPs, then county subdivisions, larger places first; the Census data has no population, so land area stands in for it. Each `display_name` is a `City, ST` that the route API resolves locally, so a picked suggestion costs no geocoding call either.

```json
{"results": [{"display_name": "Chicago, IL", "lat": 41.837045, "lon": -87.684939},
             {"display_name": "Chino Valley, AZ", "lat": 34.73989, "lon": -112.40606}, "..."]}
```

**Map page:** `GET /map/?start=...&finish=...` draws the route, start, finish and numbered stops with Leaflet and OpenStreetMap tiles. The Start and Finish fields suggest places as you type, using the autocomplete endpoint. The page calls the same API; map tiles load in the browser and are not routing calls.

**Postman:** import [postman/fuel-route-optimizer.postman_collection.json](postman/fuel-route-optimizer.postman_collection.json). It has three routes (one needs no stop), a POST with coordinates, two error cases and an autocomplete request, each with test assertions.

---

## How it works

```
request ─▶ RouteView (validate) ─▶ planner.plan_trip
                                      1. geocoding.resolve_location   local first, 0 calls
                                      2. providers.route (cached)     1 call
                                      3. station_index.stations_along KD-tree corridor search
                                      4. optimizer.plan_fuel_stops    greedy, pure function
                                   ◀─ serializers.trip_to_dict ◀─┘
```

| Layer | File | Responsibility |
|---|---|---|
| HTTP | [routing/views.py](routing/views.py) | Validate input, call the planner, map errors to status codes. No logic. |
| Contract | [routing/serializers.py](routing/serializers.py) | Request validation and the declared response shape. |
| Orchestration | [routing/services/planner.py](routing/services/planner.py) | Order of phases, route cache, external-call count, timings. |
| Geocoding | [routing/services/geocoding.py](routing/services/geocoding.py) | `lat,lon` / `City, ST` locally, else provider geocoder. |
| Autocomplete | [routing/services/place_search.py](routing/services/place_search.py) | Ranked place suggestions from the local Census table. |
| Providers | [routing/services/providers.py](routing/services/providers.py) | ORS and OSRM behind one interface, polyline decoding. |
| Spatial search | [routing/services/station_index.py](routing/services/station_index.py) | In-memory KD-tree of stations, corridor search. |
| Optimizer | [routing/services/optimizer.py](routing/services/optimizer.py) | Where and how much to buy. No Django imports. |
| Data load | [routing/management/commands/](routing/management/commands/) | `load_places`, `load_stations`. |

### 1. Geocoding the fuel stations (offline, once)

The CSV has 8,151 rows with name, highway/exit text, city, state and price, but **no coordinates**. Stations are never geocoded during a request; `load_stations` does it once and stores latitude and longitude in the database.

Options compared:

| Option | Speed for 3,893 city/state pairs | Accuracy | Limits |
|---|---|---|---|
| **US Census Gazetteer** (chosen) | about 1 s, offline | City centroid | None: public-domain download |
| Nominatim batch | about 65 min (1 request/s policy) | City, sometimes better | Usage policy discourages bulk use |
| ORS geocoder batch | 2 days | City or exit | 3,000/day free |

The loader matches each station's city against the 2025 Census Gazetteer (incorporated places plus county subdivisions such as New England towns and townships), after normalizing names: `Mc Calla` = `McCalla`, `Winston Salem` = `Winston-Salem`, `St.` = `Saint`, `Cañon City` = `Canon City`, Census suffixes like `town` or `CDP` removed. The 129 city names still missing (mostly unincorporated communities) were looked up once on Nominatim and committed to [data/geocode_cache.json](data/geocode_cache.json), so every later run, including the Docker build, is offline and gives the same result.

Load report:

```
Rows read:                  8151
Dropped, not in the USA:    620     (Canadian provinces in the file)
Merged duplicate OPIS IDs:  905     (same truck stop listed more than once; lowest price kept)
Dropped, not geocodable:    5
Geocoded via Nominatim:     166
Stations loaded:            6621
```

### 2. Routing: one external call

The route request is the only call in a normal request. Start and finish usually resolve locally from the same Census table, so they cost nothing. Routes are cached by the resolved coordinates (`Chicago, IL` and `chicago, illinois` share an entry), so a repeated trip costs zero calls. Free-text addresses use the ORS geocoder, also cached. The worst case is 3 calls (geocode, geocode, route). The response reports the real count in `meta.external_calls`.

The provider returns an encoded polyline. It is decoded, then simplified with Douglas-Peucker on the sphere at a 0.02-mile (about 30 m) tolerance before caching. For New York to Los Angeles that is 19,745 points down to 2,839 with ORS, and 35,367 down to 3,330 with OSRM, in about 70 ms. Both the map and the station search use the simplified line.

### 3. Stations along the route

All stations are loaded once per process into numpy arrays and a `scipy.spatial.KDTree` built on 3D unit-sphere vectors, so straight-line distance in the tree maps exactly to great-circle distance. Per request:

1. Resample the route to one point per mile (about 2,800 points for New York to Los Angeles).
2. Ball query on the station tree around each point with the corridor radius (default 10 miles). This never scans all stations.
3. Build a KD-tree of the route points and find the nearest one for each candidate: that gives the station's **mile marker** and its **off-route distance**.

Cost: O(P log N + K log P) for P route points, N stations and K candidates. Measured: about 8 ms for New York to Los Angeles (410 candidates).

### 4. Choosing stops: greedy, provably cheapest

The classic algorithm for the gas station problem with linear fuel use. Standing at a station:

1. If a **cheaper** station is reachable on a full tank, buy only enough fuel to reach the **first** such station (often nothing).
2. Otherwise this is the cheapest place within reach: **fill the tank**, then drive to the cheapest station in range.

The finish counts as a station with price 0, so the truck buys exactly enough to arrive empty. If no station or finish is reachable from some point, the API returns `422 no_station_in_range` with the mile where it happens. The optimizer is a pure function, unit tested with hand-worked examples in [tests/test_optimizer.py](tests/test_optimizer.py).

Cost: sorting O(K log K), then O(K · W) where W is the number of stations within one tank range. Measured under 1 ms for New York to Los Angeles.

### Assumptions (all are settings)

| Setting | Default | Meaning |
|---|---|---|
| `TANK_RANGE_MILES` | 500 | Range on a full tank |
| `MILES_PER_GALLON` | 10 | Fuel use |
| `START_FUEL_FRACTION` | 1.0 | The truck leaves with a full tank |
| `COST_START_FUEL` | false | Fuel already in the tank is not charged. When true, it is charged at the first station's price. |
| `CORRIDOR_MILES` | 10 | Maximum distance from the route for a station |
| `ORS_PROFILE` | driving-hgv | ORS truck routing |

Other assumptions:

- "Best" means cheapest total fuel cost. The plan is cost-optimal, so it can include small top-ups (New York to Los Angeles has 10 stops with ORS, 15 with OSRM). Fewer stops would cost more.
- A station's position is its city centroid, and its mile marker is the closest point on the route.
- The short detour to an off-route station is not counted as extra fuel.
- Where a truck stop appears several times with different prices, the lowest price is used.

---

## Performance (measured)

Measured on 2026-12-03 with [scripts/benchmark.py](scripts/benchmark.py) against the Docker image (gunicorn, 2 workers, file cache), on a Windows 11 laptop with Docker Desktop. Each provider ran in a freshly created container, so the first request of each route is cold (not cached). "Warm" is the median and 95th percentile of 20 repeats. All times are end to end from the client.

With OpenRouteService (`ORS_API_KEY` set, truck profile):

| Route | Miles | Stops | Fuel cost | External calls (cold) | Cold | Warm p50 | Warm p95 | Response size |
|---|---|---|---|---|---|---|---|---|
| New York, NY to Los Angeles, CA | 2,793 | 10 | $676.22 | 1 | 636 ms | 25 ms | 28 ms | 62 KB |
| Chicago, IL to Houston, TX | 1,092 | 5 | $170.37 | 1 | 216 ms | 15 ms | 17 ms | 21 KB |
| Dallas, TX to Austin, TX | 198 | 0 | $0.00 | 1 | 242 ms | 11 ms | 12 ms | 5 KB |

With the keyless OSRM fallback (car profile):

| Route | Miles | Stops | Fuel cost | External calls (cold) | Cold | Warm p50 | Warm p95 | Response size |
|---|---|---|---|---|---|---|---|---|
| New York, NY to Los Angeles, CA | 2,810 | 15 | $698.74 | 1 | 806 ms | 30 ms | 87 ms | 74 KB |
| Chicago, IL to Houston, TX | 1,083 | 5 | $167.84 | 1 | 392 ms | 16 ms | 17 ms | 21 KB |
| Dallas, TX to Austin, TX | 196 | 0 | $0.00 | 1 | 85 ms | 11 ms | 11 ms | 5 KB |

The two providers return different roads, so the stops and the cost differ too.

Server-side phases of the cold New York to Los Angeles request with ORS: geocoding 4 ms, routing call 479 ms, station search 8 ms, optimizer 1 ms. The external routing call is over 95% of a cold request; everything this service does itself takes under 20 ms. Warm requests make 0 external calls.

---

## Development and quality

```bash
uv run pytest                          # 316 tests, no network, coverage report
uv run pytest --cov-fail-under=90      # full run with the CI coverage gate
uv run pre-commit run --all-files      # ruff, mypy, bandit and file checks
uv run pre-commit install              # once: run those checks before each commit
uv run python scripts/benchmark.py --base-url http://localhost:8000
```

**Tests and coverage.** 316 tests run offline in about 4 s with the routing provider mocked. They cover the optimizer (hand-worked cases, plus 200 random routes checked against a brute-force search), the geometry helpers, the corridor search, city-name matching, the data loaders and the Nominatim fallback, geocoding and the call budget, place autocomplete, the providers, the planner and its route cache, the startup warm-up, and the API end to end. Coverage is measured on every run over `routing/` and `config/` with branch coverage: **99%** today. The terminal lists every measured file with its missing lines, and `htmlcov/index.html` has the line-by-line report. Migrations and the unused `config/asgi.py` are excluded. The gate fails a full run below 90%; a single test file never fails on coverage.

**Security.** [bandit](https://github.com/PyCQA/bandit) scans the app, config and scripts (tests and migrations excluded) and reports no issues. Keys come only from the environment, the map builds its DOM with `textContent` only, and the Docker image runs as a non-root user.

**Pre-commit.** Each commit runs file checks (whitespace, end of file, YAML/TOML/JSON, large files, merge markers), ruff lint and format, mypy and bandit, all with the versions pinned in `uv.lock`.

**CI.** [GitHub Actions](.github/workflows/ci.yml) runs on every push to `main` and every pull request:

| Job | What it runs |
|---|---|
| Lint, types, security | All pre-commit hooks on every file |
| Tests + coverage | `pytest --cov-fail-under=90`, then updates the coverage badge (pushes to `main`) or comments coverage (pull requests) |

`data/us_places.csv` was built from the Census downloads by [scripts/build_us_places.py](scripts/build_us_places.py).

## Known limits and next steps

- **Station positions are city centroids**, not exact exits. The 10-mile corridor absorbs most of the error; exact exit coordinates would make mile markers precise.
- **The optimizer minimizes cost only.** A per-stop penalty (driver time) would need a dynamic-programming optimizer instead of the greedy one.
- **Prices are a static file.** A real system would refresh them and rebuild the index (the index reloads on restart).
- **In-memory index.** Fine for about 7,000 stations. For much larger or frequently changing data, PostGIS `ST_DWithin` on a geography column is the natural next step.
- **The OSRM fallback** uses a public demo server with no uptime guarantee and a car profile. Use ORS (or a self-hosted OSRM) in production.
- **ORS limits:** routes longer than 6,000 km are rejected (the API returns 502 with ORS's message), and the free plan allows 40 routes a minute.
- **Cache:** local memory by default, a file cache in Docker. Use Redis (`CACHE_URL`) when running more than one machine.

## Data sources

- Fuel prices: the assessment's CSV ([data/fuel-prices-for-be-assessment.csv](data/fuel-prices-for-be-assessment.csv)).
- Places: US Census Bureau, 2025 Gazetteer Files (public domain).
- Missing cities: © OpenStreetMap contributors via Nominatim (ODbL), cached once.
- Map tiles: © OpenStreetMap contributors.
