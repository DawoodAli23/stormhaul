from itertools import combinations, pairwise

import pytest

from planner.errors import PlannerError, UpstreamError
from planner.geo import bearing, decode_polyline6, distance_miles, simplify
from planner.routing import MAX_OVERLAP, Route, Stretch, _road_name, overlap, route_options

from .fake_services import encode_polyline6

CHICAGO, DENVER = (41.8756, -87.6244), (39.7392, -104.9849)
NEW_YORK, LOS_ANGELES = (40.7128, -74.006), (34.0522, -118.2437)


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["I 80 West"], "I 80"),
        (["South Interstate 45"], "I 45"),
        (["Stemmons Freeway", "I 35E North"], "I 35E"),
        (["Lake Shore Drive"], "Lake Shore Drive"),
        ([], ""),
    ],
)
def test_road_names_are_short(names, expected):
    assert _road_name(names) == expected


def test_bearing():
    assert bearing((40, -90), (41, -90)) == 0
    assert bearing((40, -90), (40, -91)) == pytest.approx(270)


def test_polyline_round_trip():
    points = [(41.8756, -87.6244), (41.5, -88.123456), (-3.2, 10.0)]
    assert decode_polyline6(encode_polyline6(points)) == points


def test_position_follows_the_speed_of_each_stretch():
    """30 miles at 60 mph then 30 miles at 30 mph: mile 45 is reached after an hour."""
    degree = distance_miles((0, 0), (0, 1))
    points = [(0.0, i * 10 / degree) for i in range(7)]
    route = Route(
        [
            Stretch(points[:4], seconds=1800, miles=30, road="I 1"),
            Stretch(points[3:], seconds=3600, miles=30, road="I 2"),
        ],
        profile="truck",
    )
    assert route.miles == pytest.approx(60)
    assert route.seconds == pytest.approx(5400)
    point, seconds = route.at_mile(45)
    assert seconds == pytest.approx(3600)
    assert point[1] * degree == pytest.approx(45)
    assert route.at_mile(999)[1] == pytest.approx(5400)


def test_three_distinct_truck_routes_quickest_first(services):
    routes = route_options(CHICAGO, DENVER, load_lb=40_000)
    assert [route.profile for route in routes] == ["truck"] * 3
    assert [r.seconds for r in routes] == sorted(r.seconds for r in routes)
    for a, b in combinations(routes, 2):
        assert overlap(a, b) <= MAX_OVERLAP
    assert routes[0].main_roads == ["I 80", "I 76"]


def test_detours_over_the_server_limit_are_joined_from_two_halves(services):
    """The direct trip fits in one request, but the way through a side point does not."""
    near_limit = (39.7392, -105.1)
    routes = route_options(CHICAGO, near_limit, load_lb=40_000)
    assert [route.profile for route in routes] == ["truck"] * 3
    for route in routes:
        gaps = [distance_miles(a, b) for a, b in pairwise(route.points)]
        assert max(gaps) < 15  # no jump where the halves meet


def test_long_trips_use_osrm_at_truck_speed(services):
    routes = route_options(NEW_YORK, LOS_ANGELES, load_lb=40_000)
    assert len(routes) == 3
    assert {route.profile for route in routes} == {"car"}
    for route in routes:
        assert route.miles / (route.seconds / 3600) == pytest.approx(65, rel=0.01)


def test_falls_back_when_truck_routing_is_down(services):
    services.valhalla_error = UpstreamError("down")
    assert {r.profile for r in route_options(CHICAGO, DENVER, load_lb=1)} == {"car"}


def test_same_place_is_refused(services):
    with pytest.raises(PlannerError, match="too close"):
        route_options(CHICAGO, CHICAGO, load_lb=1)


def test_simplify_keeps_corners_and_drops_straight_points():
    line = [(0, 0), (0, 0.5), (0, 1), (0.5, 1), (1, 1)]
    assert simplify(line, tolerance_miles=0.1) == [(0, 0), (0, 1), (1, 1)]
