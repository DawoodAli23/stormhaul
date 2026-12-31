"""Hourly forecasts from Open-Meteo, read at a truck's arrival time."""

from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache

from .errors import PlannerError
from .geo import Point
from .http import fetch_json

FORECAST_DAYS = 14
LOCATIONS_PER_REQUEST = 100
MAX_LOCATIONS = 400  # keeps one plan inside the free per-minute limit
CELL_SIZES = (0.1, 0.2, 0.3, 0.5)  # degrees; about 7 miles at the finest
CACHE_SECONDS = 30 * 60
HOUR = 3600
SERVICE = "weather service"
VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
)

Cell = tuple[float, float]


@dataclass(frozen=True)
class Reading:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float
    temperature_f: float


@dataclass(frozen=True)
class Forecast:
    """Hourly values for one place. ``start`` is the epoch second of the first value."""

    timezone: str
    start: int
    hourly: dict[str, list[float | None]]

    def at(self, moment: datetime) -> Reading:
        """The weather at ``moment``.

        Wind and temperature are instantaneous, so they are interpolated between
        hours. Rain and snow are totals for the hour *ending* at each timestamp,
        so a 2:20 PM arrival uses the 3 PM value.
        """
        position = (moment.timestamp() - self.start) / HOUR
        before = int(position // 1)
        share = position - before
        after = before + (share > 0)

        def value(name: str, index: int) -> float:
            values = self.hourly[name]
            if not 0 <= index < len(values) or values[index] is None:
                raise PlannerError("The forecast does not reach the end of this trip.")
            return float(values[index])

        def between(name: str) -> float:
            low = value(name, before)
            return low + share * (value(name, after) - low)

        return Reading(
            wind_mph=between("wind_speed_10m"),
            gust_mph=between("wind_gusts_10m"),
            rain_in_hr=value("rain", after) + value("showers", after),
            snow_in_hr=value("snowfall", after),
            temperature_f=between("temperature_2m"),
        )


class ForecastSet:
    """Forecasts for many places, looked up by nearest cell."""

    def __init__(self, size: float, forecasts: dict[Cell, Forecast]):
        self._size = size
        self._forecasts = forecasts

    def near(self, point: Point) -> Forecast:
        return self._forecasts[_cell(point, self._size)]


def _cell(point: Point, size: float) -> Cell:
    return round(round(point[0] / size) * size, 3), round(round(point[1] / size) * size, 3)


def forecasts_for(points: Iterable[Point], start: datetime, end: datetime) -> ForecastSet:
    """Fetch every forecast needed for ``points`` between two moments.

    Nearby points share a cell. Long trips use larger cells so the request count
    stays within the free tier.
    """
    points = list(points)
    for size in CELL_SIZES:
        cells = {_cell(point, size) for point in points}
        if len(cells) <= MAX_LOCATIONS:
            break

    # A day either side covers every time zone along the route.
    first_day = (start.astimezone(UTC) - timedelta(days=1)).date().isoformat()
    last_day = (end.astimezone(UTC) + timedelta(days=1)).date().isoformat()

    def cache_key(cell: Cell) -> str:
        return f"forecast:{cell[0]}:{cell[1]}:{first_day}:{last_day}"

    cached = cache.get_many([cache_key(cell) for cell in cells])
    found = {cell: cached[cache_key(cell)] for cell in cells if cache_key(cell) in cached}
    missing = sorted(cells - found.keys())
    batches = [
        missing[i : i + LOCATIONS_PER_REQUEST]
        for i in range(0, len(missing), LOCATIONS_PER_REQUEST)
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for batch, forecasts in zip(
            batches, pool.map(lambda b: _fetch(b, first_day, last_day), batches), strict=True
        ):
            found.update(zip(batch, forecasts, strict=True))
            cache.set_many({cache_key(cell): found[cell] for cell in batch}, timeout=CACHE_SECONDS)
    return ForecastSet(size, found)


def _fetch(cells: list[Cell], first_day: str, last_day: str) -> list[Forecast]:
    data = fetch_json(
        "GET",
        f"{settings.OPEN_METEO_URL}/v1/forecast",
        params={
            "latitude": ",".join(str(lat) for lat, _ in cells),
            "longitude": ",".join(str(lon) for _, lon in cells),
            "hourly": ",".join(VARIABLES),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timeformat": "unixtime",
            "timezone": "auto",
            "start_date": first_day,
            "end_date": last_day,
        },
        service=SERVICE,
    )
    results = data if isinstance(data, list) else [data]
    return [
        Forecast(
            timezone=result["timezone"],
            start=result["hourly"]["time"][0],
            hourly={name: result["hourly"][name] for name in VARIABLES},
        )
        for result in results
    ]


def timezone_at(point: Point) -> ZoneInfo:
    """The local time zone, so a departure time means the time at the origin."""
    lat, lon = _cell(point, 0.1)
    key = f"timezone:{lat}:{lon}"
    name = cache.get(key)
    if name is None:
        data = fetch_json(
            "GET",
            f"{settings.OPEN_METEO_URL}/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "timezone": "auto",
                "hourly": "temperature_2m",
                "forecast_days": 1,
            },
            service=SERVICE,
        )
        name = data["timezone"]
        cache.set(key, name, timeout=None)
    return ZoneInfo(name)
