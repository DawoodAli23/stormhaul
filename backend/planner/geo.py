"""Small geometry helpers. Coordinates are (lat, lon) in degrees, distances in miles."""

from __future__ import annotations

import math
from collections.abc import Sequence

Point = tuple[float, float]

EARTH_RADIUS_MILES = 3958.7613
MILES_PER_DEGREE_LAT = 69.0


def distance_miles(a: Point, b: Point) -> float:
    """Great-circle (haversine) distance."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(min(1.0, h)))


def bearing(a: Point, b: Point) -> float:
    """Direction of travel from ``a`` to ``b``: 0 is north, 90 is east."""
    east = (b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.degrees(math.atan2(east, b[0] - a[0])) % 360


def miles_per_degree_lon(lat: float) -> float:
    return MILES_PER_DEGREE_LAT * max(0.05, math.cos(math.radians(lat)))


def decode_polyline6(encoded: str) -> list[Point]:
    """Decode a precision-6 polyline, the format both routing providers return."""
    points: list[Point] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e6, lon / 1e6))
    return points


def offset_point(start: Point, end: Point, along: float, sideways: float) -> Point:
    """A point ``along`` the straight line, pushed sideways by a share of its length.

    Positive ``sideways`` is to the left of the direction of travel.
    """
    lat = start[0] + (end[0] - start[0]) * along
    lon = start[1] + (end[1] - start[1]) * along
    lon_scale = miles_per_degree_lon(lat)
    east = (end[1] - start[1]) * lon_scale
    north = (end[0] - start[0]) * MILES_PER_DEGREE_LAT
    return (
        lat + east * sideways / MILES_PER_DEGREE_LAT,
        lon - north * sideways / lon_scale,
    )


def simplify(points: Sequence[Point], tolerance_miles: float) -> list[Point]:
    """Douglas-Peucker line simplification, iterative so long routes cannot overflow the stack."""
    if len(points) < 3:
        return list(points)
    lon_scale = miles_per_degree_lon(points[len(points) // 2][0])
    flat = [(lon * lon_scale, lat * MILES_PER_DEGREE_LAT) for lat, lon in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = flat[first], flat[last]
        dx, dy = x2 - x1, y2 - y1
        length_sq = dx * dx + dy * dy
        worst, worst_index = tolerance_miles * tolerance_miles, -1
        for i in range(first + 1, last):
            x, y = flat[i]
            t = 0.0
            if length_sq:
                t = min(1.0, max(0.0, ((x - x1) * dx + (y - y1) * dy) / length_sq))
            off_x, off_y = x - (x1 + t * dx), y - (y1 + t * dy)
            separation = off_x * off_x + off_y * off_y
            if separation > worst:
                worst, worst_index = separation, i
        if worst_index > 0:
            keep[worst_index] = True
            stack.append((first, worst_index))
            stack.append((worst_index, last))
    return [point for point, kept in zip(points, keep, strict=True) if kept]
