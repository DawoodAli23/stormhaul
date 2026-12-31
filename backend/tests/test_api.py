"""The whole request, with only the outside services replaced."""

from datetime import datetime, timedelta

import pytest

CHICAGO = {"label": "Chicago, Illinois", "lat": 41.8756, "lon": -87.6244}
DENVER = {"label": "Denver, Colorado", "lat": 39.7392, "lon": -104.9849}


def trip(**changes):
    departure = (datetime.now() + timedelta(days=1)).replace(microsecond=0)
    return {
        "origin": CHICAGO,
        "destination": DENVER,
        "departure": departure.isoformat(),
        "load_lb": 42_000,
        "interval_miles": 25,
    } | changes


def post(client, path, body):
    return client.post(path, body, content_type="application/json")


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_checkpoints_follow_the_chosen_interval(client, services, interval):
    plan = post(client, "/api/plans", trip(interval_miles=interval)).json()
    assert len(plan["routes"]) == 3
    for route in plan["routes"]:
        miles = [checkpoint["mile"] for checkpoint in route["checkpoints"]]
        assert miles[:3] == [0, interval, interval * 2]
        assert miles[-1] == route["miles"]
        assert all(0 < b - a <= interval + 0.1 for a, b in zip(miles, miles[1:], strict=False))
        assert sum(route["miles_by_level"]) == pytest.approx(route["miles"], abs=0.5)
        etas = [checkpoint["eta"] for checkpoint in route["checkpoints"]]
        assert etas == sorted(etas)
        assert etas[-1] == route["arrival"]


def test_weather_is_read_at_arrival_time_not_departure(client, services):
    """A storm that starts six hours after departure must only affect later checkpoints."""
    body = trip()
    departs = datetime.fromisoformat(body["departure"]).timestamp() + 6 * 3600  # Chicago to UTC

    def storm(lat, lon, moment):
        return {"wind_speed_10m": 40.0 if moment.timestamp() >= departs + 6 * 3600 else 5.0}

    services.weather = storm
    for route in post(client, "/api/plans", body).json()["routes"]:
        for checkpoint in route["checkpoints"]:
            hours = (datetime.fromisoformat(checkpoint["eta"]).timestamp() - departs) / 3600
            if hours < 4.9:
                assert checkpoint["level"] == 0
            elif hours > 7.1:
                assert checkpoint["level"] == 3  # High wind raised by the 42,000 lb load


def test_recommends_a_longer_route_around_a_storm(client, services):
    services.weather = lambda lat, lon, moment: {
        "wind_speed_10m": 50.0 if abs(lat - 40.8) < 0.45 and -97.5 < lon < -95 else 8.0
    }
    plan = post(client, "/api/plans", trip(load_lb=20_000)).json()
    best = plan["routes"][plan["recommendation"]["route_id"]]
    assert best["rank"] == 1
    assert best["miles_by_level"][3] == 0
    assert best["seconds"] > plan["routes"][0]["seconds"]
    assert plan["routes"][0]["miles_by_level"][3] > 0
    assert len({route["name"] for route in plan["routes"]}) == 3
    assert plan["recommendation"]["reason"].startswith("Avoids severe weather")


def test_advises_against_travel_when_every_route_is_closed(client, services):
    services.weather = lambda lat, lon, moment: {"wind_speed_10m": 60.0}
    plan = post(client, "/api/plans", trip()).json()
    assert plan["recommendation"]["travel_advised"] is False


def test_heatmap_covers_departure_to_48_hours(client, services):
    services.weather = lambda lat, lon, moment: {"wind_speed_10m": 30.0}
    plan = post(client, "/api/plans", trip()).json()
    body = {
        "points": plan["corridor"]["points"],
        "departure": plan["trip"]["departure"],
        "load_lb": 42_000,
    }
    heat = post(client, "/api/corridor", body).json()
    assert len(heat["series"]) == len(plan["corridor"]["points"]) <= 160
    assert {len(place["risk"]) for place in heat["series"]} == {49}
    assert heat["series"][0]["risk"][0] == 1.5


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"departure": "2020-01-01T08:00:00"}, "in the future"),
        ({"departure": (datetime.now() + timedelta(days=20)).isoformat()}, "days ahead"),
        ({"load_lb": 0}, "Load lb"),
        ({"interval_miles": 30}, "Interval miles"),
        ({"destination": CHICAGO}, "too close"),
    ],
)
def test_bad_requests_say_what_to_change(client, services, changes, message):
    response = post(client, "/api/plans", trip(**changes))
    assert response.status_code == 400
    assert message in response.json()["error"]


def test_place_search_stays_in_north_america(client, services):
    assert client.get("/api/places?q=chicago").json() == [
        {"label": "Chicago, Illinois", "lat": 41.8756, "lon": -87.6244}
    ]
    assert client.get("/api/places?q=havana").json() == []
    assert client.get("/api/places?q=ch").json() == []
