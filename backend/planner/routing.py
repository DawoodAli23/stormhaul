"""Three distinct route options from public routing APIs.

Valhalla is the first choice because it has a real truck profile. Its public
server refuses trips over 1,500 km, so longer trips use OSRM with speeds capped
at a truck's pace.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import accumulate, pairwise

from django.conf import settings
from django.core.cache import cache

from .errors import PlannerError, UpstreamError
from .geo import (
    MILES_PER_DEGREE_LAT,
    Point,
    decode_polyline6,
    distance_miles,
    miles_per_degree_lon,
    offset_point,
)
from .http import fetch_json

ROUTE_COUNT = 3
VALHALLA_MAX_MILES = 930  # the public server refuses more than 1,500 km
EMPTY_TRUCK_LB = 35_000  # typical tractor and trailer
LB_PER_METRIC_TON = 2204.62
TRUCK_MAX_MPH = 65.0

# (share of the way along, sideways share of trip length) for extra via points.
# Each pair is requested together: one to the left of the trip, one to the right.
VIA_OFFSETS = (
    ((0.5, 0.15), (0.5, -0.15)),
    ((0.5, 0.28), (0.5, -0.28)),
    ((0.35, 0.2), (0.65, -0.2)),
)
MAX_OVERLAP = 0.75  # routes sharing more road than this are not a real choice
MAX_DETOUR = 1.6  # times the quickest route
CACHE_SECONDS = 6 * 3600


@dataclass(frozen=True)
class Stretch:
    """A run of road at one average speed, as reported by the provider."""

    points: list[Point]
    seconds: float
    miles: float
    road: str = ""


class Route:
    """A drivable path that knows where the truck is at any mile."""

    def __init__(self, stretches: Iterable[Stretch], profile: str):
        self.profile = profile
        self.points: list[Point] = []
        self._miles: list[float] = []
        self._seconds: list[float] = []
        road_miles: dict[str, float] = {}

        for stretch in stretches:
            points = stretch.points
            if len(points) < 2:
                continue
            if not self.points:
                self.points.append(points[0])
                self._miles.append(0.0)
                self._seconds.append(0.0)
            steps = [distance_miles(a, b) for a, b in pairwise(points)]
            length = sum(steps)
            if not length:
                continue
            start_mile, start_second = self._miles[-1], self._seconds[-1]
            for point, travelled in zip(points[1:], accumulate(steps), strict=True):
                self.points.append(point)
                self._miles.append(start_mile + travelled)
                self._seconds.append(start_second + stretch.seconds * travelled / length)
            if stretch.road:
                road_miles[stretch.road] = road_miles.get(stretch.road, 0.0) + length

        if len(self.points) < 2:
            raise PlannerError("The origin and destination are too close together to plan a route.")
        longest = sorted(road_miles, key=road_miles.__getitem__, reverse=True)[:2]
        self.main_roads = [road for road in road_miles if road in longest]  # in driving order

    @property
    def miles(self) -> float:
        return self._miles[-1]

    @property
    def seconds(self) -> float:
        return self._seconds[-1]

    def at_mile(self, mile: float) -> tuple[Point, float]:
        """The position at a mile marker and the seconds of driving needed to reach it."""
        mile = min(max(mile, 0.0), self.miles)
        after = min(bisect_right(self._miles, mile), len(self._miles) - 1)
        before = after - 1
        span = self._miles[after] - self._miles[before]
        share = (mile - self._miles[before]) / span if span else 0.0
        (lat1, lon1), (lat2, lon2) = self.points[before], self.points[after]
        seconds = self._seconds[before] + share * (self._seconds[after] - self._seconds[before])
        return (lat1 + share * (lat2 - lat1), lon1 + share * (lon2 - lon1)), seconds

    def every(self, miles: float) -> list[Point]:
        return [self.at_mile(i * miles)[0] for i in range(int(self.miles // miles) + 1)]


def _road_name(names: Iterable[str]) -> str:
    """Prefer a highway number such as I 80 over a local name."""
    names = [name.strip() for name in names if name and name.strip()]
    numbered = [name for name in names if any(ch.isdigit() for ch in name)]
    name = (numbered or names or [""])[0]
    for direction in (" Expr", " North", " South", " East", " West"):
        name = name.removesuffix(direction)
    return name


def valhalla_routes(
    start: Point, end: Point, load_lb: float, via: Point | None = None
) -> list[Route]:
    locations: list[dict] = [{"lat": start[0], "lon": start[1]}]
    if via:
        # Snapping to a primary road or better avoids a pointless detour down a side street.
        locations.append(
            {
                "lat": via[0],
                "lon": via[1],
                "type": "through",
                "search_filter": {"min_road_class": "primary"},
                "search_cutoff": 60_000,
            }
        )
    locations.append({"lat": end[0], "lon": end[1]})
    body = {
        "locations": locations,
        "costing": "truck",
        "costing_options": {
            "truck": {"weight": round((load_lb + EMPTY_TRUCK_LB) / LB_PER_METRIC_TON, 1)}
        },
        "units": "miles",
        "directions_type": "maneuvers",
    }
    if not via:
        body["alternates"] = ROUTE_COUNT - 1
    data = fetch_json("POST", f"{settings.VALHALLA_URL}/route", json=body, service="truck router")
    trips = [data["trip"], *(option["trip"] for option in data.get("alternates", []))]
    return [Route(_valhalla_stretches(trip), profile="truck") for trip in trips]


def _valhalla_stretches(trip: dict) -> Iterable[Stretch]:
    for leg in trip["legs"]:
        shape = decode_polyline6(leg["shape"])
        for step in leg["maneuvers"]:
            yield Stretch(
                points=shape[step["begin_shape_index"] : step["end_shape_index"] + 1],
                seconds=step["time"],
                miles=step["length"],
                road=_road_name(step.get("street_names", [])),
            )


def osrm_routes(start: Point, end: Point, load_lb: float, via: Point | None = None) -> list[Route]:
    stops = [start, via, end] if via else [start, end]
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in stops)
    params = {"overview": "false", "geometries": "polyline6", "steps": "true"}
    if via:
        params["continue_straight"] = "true"
    else:
        params["alternatives"] = str(ROUTE_COUNT)
    data = fetch_json(
        "GET", f"{settings.OSRM_URL}/route/v1/driving/{path}", params=params, service="router"
    )
    return [
        Route(_osrm_stretches(option), profile="car") for option in data["routes"][:ROUTE_COUNT]
    ]


def _osrm_stretches(option: dict) -> Iterable[Stretch]:
    for leg in option["legs"]:
        for step in leg["steps"]:
            miles = step["distance"] / 1609.344
            yield Stretch(
                points=decode_polyline6(step["geometry"]),
                seconds=max(step["duration"], miles / TRUCK_MAX_MPH * 3600),
                miles=miles,
                road=_road_name([*step.get("ref", "").split(";"), step.get("name", "")]),
            )


def overlap(route: Route, other: Route, near_miles: float = 1.5) -> float:
    """Share of ``route`` that runs along ``other``, from 0 to 1."""
    lon_scale = miles_per_degree_lon(route.points[0][0])

    def cell(point: Point) -> tuple[int, int]:
        return (
            round(point[0] * MILES_PER_DEGREE_LAT / near_miles),
            round(point[1] * lon_scale / near_miles),
        )

    spacing = max(0.25, min(1.0, route.miles / 200))
    covered = {
        (row + dy, col + dx)
        for row, col in map(cell, other.every(spacing))
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
    }
    samples = route.every(spacing)
    return sum(cell(point) in covered for point in samples) / len(samples)


def pick_distinct(candidates: Iterable[Route], chosen: list[Route]) -> list[Route]:
    """Add candidates that are a real alternative to every route already chosen."""
    for candidate in candidates:
        if len(chosen) == ROUTE_COUNT:
            break
        quickest = min((route.seconds for route in chosen), default=candidate.seconds)
        if candidate.seconds > quickest * MAX_DETOUR:
            continue
        if all(overlap(candidate, route) <= MAX_OVERLAP for route in chosen):
            chosen.append(candidate)
    return chosen


Provider = Callable[..., list[Route]]


def _options_from(provider: Provider, start: Point, end: Point, load_lb: float) -> list[Route]:
    first = provider(start, end, load_lb)
    chosen = pick_distinct(first, [])
    spares = [route for route in first if route not in chosen]

    def detour(offset: tuple[float, float]) -> list[Route]:
        try:
            return provider(start, end, load_lb, via=offset_point(start, end, *offset))
        except UpstreamError:
            return []  # The via point may be in a lake or over a border.

    with ThreadPoolExecutor(max_workers=2) as pool:
        for pair in VIA_OFFSETS:
            if len(chosen) == ROUTE_COUNT:
                return chosen
            detours = [route for found in pool.map(detour, pair) for route in found]
            detours.sort(key=lambda route: route.seconds)
            pick_distinct(detours, chosen)
            spares += [route for route in detours if route not in chosen]

    # Where the road network offers few choices, accept the least similar spares.
    for spare in sorted(spares, key=lambda r: max(overlap(r, other) for other in chosen)):
        if len(chosen) == ROUTE_COUNT:
            break
        if all(overlap(spare, route) < 0.97 for route in chosen):
            chosen.append(spare)
    return chosen


def route_options(start: Point, end: Point, load_lb: float) -> list[Route]:
    """Up to three clearly different routes, quickest first."""
    if distance_miles(start, end) < 1:
        raise PlannerError("The origin and destination are too close together to plan a route.")
    key = f"routes:{start}:{end}:{load_lb}".replace(" ", "")
    options = cache.get(key)
    if options is None:
        options = sorted(_find_options(start, end, load_lb), key=lambda route: route.seconds)
        cache.set(key, options, timeout=CACHE_SECONDS)
    return options


def _find_options(start: Point, end: Point, load_lb: float) -> list[Route]:
    truck_options: list[Route] = []
    if distance_miles(start, end) <= VALHALLA_MAX_MILES:
        try:
            truck_options = _options_from(valhalla_routes, start, end, load_lb)
        except UpstreamError:
            truck_options = []
        if len(truck_options) == ROUTE_COUNT:
            return truck_options
    # Never mix the two: their travel times are not comparable.
    try:
        car_options = _options_from(osrm_routes, start, end, load_lb)
    except UpstreamError:
        if truck_options:
            return truck_options
        raise
    return car_options if len(car_options) > len(truck_options) else truck_options
