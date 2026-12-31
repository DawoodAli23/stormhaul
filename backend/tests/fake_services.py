"""Offline stand-ins for the routing, weather and address services.

Replies have the same shape as the real ones, so the code under test runs unchanged.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from planner.errors import UpstreamError
from planner.geo import Point, distance_miles

HOUR = 3600
Weather = Callable[[float, float, datetime], dict[str, float]]


def calm(lat: float, lon: float, moment: datetime) -> dict[str, float]:
    return {}


def encode_polyline6(points: list[Point]) -> str:
    out, previous = [], (0, 0)
    for lat, lon in points:
        current = (round(lat * 1e6), round(lon * 1e6))
        for now, before in zip(current, previous, strict=True):
            value = now - before
            value = ~(value << 1) if value < 0 else value << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        previous = current
    return "".join(out)


def curve_through(start: Point, end: Point, via: Point | None, steps: int = 120) -> list[Point]:
    """A smooth road from start to end that bends toward ``via``."""
    if via is None:
        via = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    points = []
    for i in range(steps + 1):
        t = i / steps
        lat, lon = (
            (2 * t - 1) * (t - 1) * a + 4 * t * (1 - t) * v + t * (2 * t - 1) * b
            for a, v, b in zip(start, via, end, strict=True)
        )
        points.append((lat, lon))
    return points


class FakeServices:
    def __init__(self, weather: Weather = calm, mph: float = 60):
        self.weather = weather
        self.mph = mph
        self.calls: list[str] = []
        self.valhalla_error: Exception | None = None

    def __call__(self, method: str, url: str, *, service: str, params=None, json=None):
        self.calls.append(url)
        if url.endswith("/route"):
            if self.valhalla_error:
                raise self.valhalla_error
            return self._valhalla(json)
        if "/route/v1/driving/" in url:
            return self._osrm(url)
        if url.endswith("/v1/forecast"):
            return self._forecast(params)
        return self._photon(params["q"])

    def _valhalla(self, body: dict) -> dict:
        stops = [(stop["lat"], stop["lon"]) for stop in body["locations"]]
        if _length(stops) * 1.609344 > 1500:
            raise UpstreamError("Path distance exceeds the max distance limit")
        via = stops[1] if len(stops) == 3 else None
        points = curve_through(stops[0], stops[-1], via)
        half = len(points) // 2
        roads = ("I 80", "I 76") if via is None else ("US 30", "I 70")
        maneuvers = []
        for road, first, last in ((roads[0], 0, half), (roads[1], half, len(points) - 1)):
            miles = _length(points[first : last + 1])
            maneuvers.append(
                {
                    "begin_shape_index": first,
                    "end_shape_index": last,
                    "length": miles,
                    "time": miles / self.mph * HOUR,
                    "street_names": [road + " West"],
                }
            )
        return {"trip": {"legs": [{"shape": encode_polyline6(points), "maneuvers": maneuvers}]}}

    def _osrm(self, url: str) -> dict:
        stops = [
            tuple(reversed([float(value) for value in pair.split(",")]))
            for pair in url.rsplit("/", 1)[1].split(";")
        ]
        points = curve_through(stops[0], stops[-1], stops[1] if len(stops) == 3 else None)
        miles = _length(points)
        step = {
            "geometry": encode_polyline6(points),
            "distance": miles * 1609.344,
            "duration": miles / 75 * HOUR,
            "name": "",
            "ref": "I 40",
        }
        return {"routes": [{"legs": [{"steps": [step]}]}]}

    def _forecast(self, params: dict):
        lats = [float(value) for value in str(params["latitude"]).split(",")]
        lons = [float(value) for value in str(params["longitude"]).split(",")]
        first = date.fromisoformat(params.get("start_date", datetime.now(UTC).date().isoformat()))
        last = date.fromisoformat(params.get("end_date", first.isoformat()))
        start = datetime(first.year, first.month, first.day, tzinfo=UTC)
        times = [start + timedelta(hours=h) for h in range(((last - first).days + 1) * 24)]
        names = params["hourly"].split(",")
        results = []
        for lat, lon in zip(lats, lons, strict=True):
            rows = [self.weather(lat, lon, moment) for moment in times]
            hourly = {name: [row.get(name, 0.0) for row in rows] for name in names}
            hourly["time"] = [int(moment.timestamp()) for moment in times]
            results.append({"timezone": "America/Chicago", "hourly": hourly})
        return results if len(results) > 1 else results[0]

    def _photon(self, query: str) -> dict:
        def feature(name, state, country, lat, lon):
            return {
                "properties": {"name": name, "state": state, "countrycode": country},
                "geometry": {"coordinates": [lon, lat]},
            }

        known = [
            feature("Chicago", "Illinois", "US", 41.8756, -87.6244),
            feature("Denver", "Colorado", "US", 39.7392, -104.9849),
            feature("Dallas", "Texas", "US", 32.7763, -96.7969),
            feature("Houston", "Texas", "US", 29.7589, -95.3677),
            feature("Havana", "La Habana", "CU", 23.1353, -82.359),
        ]
        wanted = query.lower()
        return {"features": [f for f in known if wanted in f["properties"]["name"].lower()]}


def _length(points: list[Point]) -> float:
    return math.fsum(distance_miles(a, b) for a, b in zip(points, points[1:], strict=False))
