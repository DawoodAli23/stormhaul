from datetime import UTC, datetime, timedelta

import pytest

from planner.errors import PlannerError
from planner.weather import VARIABLES, Forecast, forecasts_for

START = datetime(2027, 1, 1, tzinfo=UTC)


def forecast(**values):
    hourly = {name: [0.0] * 4 for name in VARIABLES} | values
    return Forecast(timezone="UTC", start=int(START.timestamp()), hourly=hourly)


def test_wind_is_interpolated_between_hours():
    reading = forecast(wind_speed_10m=[10, 20, 40, 0]).at(START + timedelta(minutes=90))
    assert reading.wind_mph == pytest.approx(30)


def test_rain_uses_the_hour_that_contains_the_arrival():
    """The value stamped 02:00 is the total from 01:00 to 02:00."""
    rainy = forecast(rain=[0, 0, 0.4, 0], showers=[0, 0, 0.1, 0])
    assert rainy.at(START + timedelta(minutes=80)).rain_in_hr == pytest.approx(0.5)
    assert rainy.at(START + timedelta(minutes=125)).rain_in_hr == 0


def test_missing_forecast_is_an_error_never_low_risk():
    with pytest.raises(PlannerError, match="does not reach"):
        forecast().at(START + timedelta(hours=9))
    with pytest.raises(PlannerError, match="does not reach"):
        forecast(snowfall=[0, None, 0, 0]).at(START + timedelta(hours=1))


def test_nearby_points_share_a_request_and_results_are_cached(services):
    points = [(41.0 + i / 1000, -90.0) for i in range(20)]
    for _ in range(2):
        found = forecasts_for(points, START, START + timedelta(hours=5))
    assert len(services.calls) == 1
    assert found.near(points[0]).timezone == "America/Chicago"


def test_long_trips_stay_inside_the_free_limit(services):
    points = [(30 + i * 0.011, -120 + i * 0.05) for i in range(900)]
    forecasts_for(points, START, START + timedelta(hours=5))
    assert len(services.calls) <= 4
