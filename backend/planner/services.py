"""The two use cases: plan a trip, and forecast the corridor around it."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from .errors import PlannerError
from .geo import MILES_PER_DEGREE_LAT, Point, miles_per_degree_lon, simplify
from .recommend import RouteScore, explain, rank
from .risk import RAIN_IN_PER_HR, SNOW_IN_PER_HR, WIND_MPH, RiskLevel, assess, heat_score
from .routing import ROUTE_COUNT, Route, route_options
from .weather import FORECAST_DAYS, Forecast, ForecastSet, forecasts_for, timezone_at

HEATMAP_HOURS = 48
MAX_CORRIDOR_POINTS = 160


@dataclass(frozen=True)
class Checkpoint:
    mile: float
    point: Point
    eta: datetime
    stands_for_miles: float


def checkpoints_along(route: Route, departure: datetime, interval: int) -> list[Checkpoint]:
    """A checkpoint at the start, every ``interval`` miles, and at the destination.

    Each one stands for the road halfway to its neighbours, so the risk miles
    always add up to the length of the route.
    """
    marks = [float(m) for m in range(0, math.ceil(route.miles), interval)] + [route.miles]
    checkpoints = []
    for index, mile in enumerate(marks):
        point, seconds = route.at_mile(mile)
        start = (marks[index - 1] + mile) / 2 if index else 0.0
        end = (mile + marks[index + 1]) / 2 if index + 1 < len(marks) else route.miles
        checkpoints.append(
            Checkpoint(mile, point, departure + timedelta(seconds=seconds), end - start)
        )
    return checkpoints


def corridor_points(routes: Sequence[Route]) -> tuple[list[Point], float]:
    """An even grid covering the land around the routes, and its reach in miles.

    The grid gets coarser until it fits ``MAX_CORRIDOR_POINTS``, so a 200-mile
    trip gets fine detail and a coast-to-coast trip still loads quickly.
    """
    length = max(route.miles for route in routes)
    reach = min(70.0, max(18.0, length * 0.08))
    trail = [point for route in routes for point in route.every(max(1.0, reach / 3))]
    middle_lat = sum(lat for lat, _ in trail) / len(trail)
    lon_scale = miles_per_degree_lon(middle_lat)

    spacing = reach / 2
    while True:
        lat_step, lon_step = spacing / MILES_PER_DEGREE_LAT, spacing / lon_scale
        rings = math.ceil(reach / spacing)
        cells: set[tuple[int, int]] = set()
        for lat, lon in trail:
            row, col = round(lat / lat_step), round(lon / lon_step)
            for dy in range(-rings, rings + 1):
                for dx in range(-rings, rings + 1):
                    north = ((row + dy) * lat_step - lat) * MILES_PER_DEGREE_LAT
                    east = ((col + dx) * lon_step - lon) * lon_scale
                    if math.hypot(north, east) <= max(reach, spacing * 0.75):
                        cells.add((row + dy, col + dx))
        if len(cells) <= MAX_CORRIDOR_POINTS:
            points = [
                (round(row * lat_step, 3), round(col * lon_step, 3)) for row, col in sorted(cells)
            ]
            return points, round(max(reach, spacing), 1)
        spacing *= 1.2


def plan_trip(
    *, origin: dict, destination: dict, departure: datetime, load_lb: int, interval_miles: int
) -> dict[str, Any]:
    start, end = (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"])
    origin_zone = timezone_at(start)
    departs = departure.replace(tzinfo=origin_zone).astimezone(UTC)
    now = datetime.now(UTC)
    if departs < now - timedelta(hours=1):
        raise PlannerError("Choose a departure time in the future. It is local time at the origin.")

    routes = route_options(start, end, load_lb)
    arrival = departs + timedelta(seconds=max(route.seconds for route in routes))
    if arrival > now + timedelta(days=FORECAST_DAYS):
        raise PlannerError(
            f"Forecasts only reach {FORECAST_DAYS} days ahead. Choose an earlier departure."
        )

    plans = [checkpoints_along(route, departs, interval_miles) for route in routes]
    forecasts = forecasts_for(
        [checkpoint.point for plan in plans for checkpoint in plan], departs, arrival
    )
    described = [
        _describe_route(route, plan, forecasts, load_lb)
        for route, plan in zip(routes, plans, strict=True)
    ]
    scores = [score for _, score in described]
    order = rank(scores)
    payload = [body for body, _ in described]
    _make_names_unique(payload)
    for position, index in enumerate(order, start=1):
        payload[index] |= {"id": index, "rank": position}

    points, reach = corridor_points(routes)
    return {
        "trip": {
            "origin": origin,
            "destination": destination,
            "departure": departs.isoformat(),
            "timezone": str(origin_zone),
            "load_lb": load_lb,
            "interval_miles": interval_miles,
        },
        "routes": payload,
        "recommendation": {
            "route_id": order[0],
            "travel_advised": scores[order[0]].is_drivable,
            "reason": explain(scores, order),
        },
        "corridor": {"points": points, "reach_miles": reach},
        "notices": _notices(routes),
    }


def _describe_route(
    route: Route, checkpoints: Sequence[Checkpoint], forecasts: ForecastSet, load_lb: int
) -> tuple[dict[str, Any], RouteScore]:
    levels, details = [], []
    for checkpoint in checkpoints:
        forecast: Forecast = forecasts.near(checkpoint.point)
        weather = forecast.at(checkpoint.eta)
        risk = assess(
            wind_mph=weather.wind_mph,
            rain_in_hr=weather.rain_in_hr,
            snow_in_hr=weather.snow_in_hr,
            load_lb=load_lb,
        )
        levels.append(risk.level)
        details.append(
            {
                "mile": round(checkpoint.mile, 1),
                "lat": round(checkpoint.point[0], 5),
                "lon": round(checkpoint.point[1], 5),
                "eta": checkpoint.eta.isoformat(timespec="seconds"),
                "timezone": forecast.timezone,
                "level": int(risk.level),
                "reasons": risk.reasons,
                "wind_mph": round(weather.wind_mph, 1),
                "gust_mph": round(weather.gust_mph, 1),
                "rain_in_hr": round(weather.rain_in_hr, 2),
                "snow_in_hr": round(weather.snow_in_hr, 2),
                "temperature_f": round(weather.temperature_f),
            }
        )

    score = RouteScore.from_checkpoints(
        levels, [checkpoint.stands_for_miles for checkpoint in checkpoints], route.seconds
    )
    # Detail finer than a screen pixel only slows the map down.
    line = simplify(route.points, tolerance_miles=min(0.1, route.miles / 8000))
    body = {
        "name": " and ".join(route.main_roads) or "Local roads",
        "profile": route.profile,
        "miles": round(route.miles, 1),
        "seconds": round(route.seconds),
        "arrival": checkpoints[-1].eta.isoformat(timespec="seconds"),
        "arrival_timezone": details[-1]["timezone"],
        "miles_by_level": [round(score.miles_by_level[level], 1) for level in RiskLevel],
        "average_risk": round(score.average_risk, 2),
        "worst_level": int(score.worst_level),
        "line": [(round(lon, 5), round(lat, 5)) for lat, lon in line],
        "checkpoints": details,
    }
    return body, score


def _make_names_unique(routes: list[dict[str, Any]]) -> None:
    """Two routes can share their longest highways, so add the distance to tell them apart."""
    names = [route["name"] for route in routes]
    for route in routes:
        if names.count(route["name"]) > 1:
            route["name"] += f" ({route['miles']:,.0f} mi)"


def _notices(routes: Sequence[Route]) -> list[str]:
    notices = []
    if any(route.profile == "car" for route in routes):
        notices.append(
            "Truck routing was not available for this trip, so these routes use car roads "
            "with speeds capped at 65 mph. Check bridge and height limits before driving."
        )
    if len(routes) < ROUTE_COUNT:
        notices.append("The road network has fewer than three separate routes for this trip.")
    return notices


def forecast_corridor(
    *, points: Sequence[Point], departure: datetime, load_lb: int
) -> dict[str, Any]:
    """Hourly weather for each corridor point, from departure to 48 hours later."""
    end = departure + timedelta(hours=HEATMAP_HOURS)
    if end > datetime.now(UTC) + timedelta(days=FORECAST_DAYS + 1):
        raise PlannerError("The forecast does not reach this far ahead.")
    forecasts = forecasts_for(points, departure, end)
    series = []
    for point in points:
        forecast = forecasts.near(point)
        hours = [
            forecast.at(departure + timedelta(hours=hour)) for hour in range(HEATMAP_HOURS + 1)
        ]
        series.append(
            {
                "wind": [round(hour.wind_mph, 1) for hour in hours],
                "rain": [round(hour.rain_in_hr, 3) for hour in hours],
                "snow": [round(hour.snow_in_hr, 3) for hour in hours],
                "risk": [
                    heat_score(
                        wind_mph=hour.wind_mph,
                        rain_in_hr=hour.rain_in_hr,
                        snow_in_hr=hour.snow_in_hr,
                        load_lb=load_lb,
                    )
                    for hour in hours
                ],
            }
        )
    return {
        "start": departure.isoformat(),
        "hours": HEATMAP_HOURS,
        "points": points,
        "series": series,
        "thresholds": {"wind": WIND_MPH, "rain": RAIN_IN_PER_HR, "snow": SNOW_IN_PER_HR},
    }
