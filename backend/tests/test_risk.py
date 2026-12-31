"""Every row of the brief's risk table, on both sides of every boundary."""

import pytest

from planner.risk import RiskLevel, assess, heat_score

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel


def level(wind=0.0, rain=0.0, snow=0.0, load=10_000):
    return assess(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=load).level


@pytest.mark.parametrize(
    ("wind", "expected"),
    [
        (0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH), (44.9, HIGH),
        (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (90, NO_TRAVEL),
    ],
)  # fmt: skip
def test_wind(wind, expected):
    assert level(wind=wind) == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0.09, LOW), (0.10, MODERATE), (0.24, MODERATE), (0.25, HIGH), (0.49, HIGH),
        (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL),
    ],
)  # fmt: skip
def test_rain(rain, expected):
    assert level(rain=rain) == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0.4, LOW), (0.5, MODERATE), (0.9, MODERATE), (1.0, HIGH), (1.9, HIGH),
        (2.0, SEVERE), (3.0, SEVERE), (3.1, NO_TRAVEL),
    ],
)  # fmt: skip
def test_snow(snow, expected):
    assert level(snow=snow) == expected


@pytest.mark.parametrize(
    ("wind", "load", "expected"),
    [
        (55, 1, NO_TRAVEL),
        (45, 30_000, SEVERE),
        (45, 30_001, NO_TRAVEL),
        (54, 80_000, NO_TRAVEL),
        (35, 40_000, HIGH),
        (35, 40_001, SEVERE),
        (44, 80_000, SEVERE),
        (34, 80_000, MODERATE),
    ],
)
def test_load_rules(wind, load, expected):
    assert level(wind=wind, load=load) == expected


def test_worst_condition_sets_the_level_and_the_reason():
    result = assess(wind_mph=28, rain_in_hr=0.6, snow_in_hr=0, load_lb=10_000)
    assert result.level == SEVERE
    assert result.reasons == ("Rain 0.60 in/hr",)


def test_reason_mentions_the_load_only_when_it_raised_the_level():
    heavy = assess(wind_mph=38, rain_in_hr=0, snow_in_hr=0, load_lb=42_000)
    light = assess(wind_mph=38, rain_in_hr=0, snow_in_hr=0, load_lb=20_000)
    assert heavy.reasons == ("Wind 38 mph with a 42,000 lb load",)
    assert light.reasons == ("Wind 38 mph",)


def test_heatmap_score_always_agrees_with_the_level():
    for wind in range(0, 70, 3):
        for rain in (0, 0.1, 0.3, 0.7, 1.0, 1.2):
            for snow in (0, 0.7, 2.5, 3.0, 3.5):
                for load in (20_000, 35_000, 45_000):
                    reading = {
                        "wind_mph": wind, "rain_in_hr": rain, "snow_in_hr": snow, "load_lb": load,
                    }  # fmt: skip
                    assert int(heat_score(**reading)) == assess(**reading).level
