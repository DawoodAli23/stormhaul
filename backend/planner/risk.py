"""Weather risk rules.

This module is the single source of truth for the brief's risk table and load
rules. It has no I/O, so every threshold can be unit tested directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return "No travel" if self is RiskLevel.NO_TRAVEL else self.name.capitalize()


# Lower bound of Moderate, High, Severe and No travel for each condition.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_PER_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_PER_HR = (0.5, 1.0, 2.0, 3.0)

WIND_NO_TRAVEL_LOAD_LB = 30_000  # 45-54 mph becomes No travel above this load
WIND_SEVERE_LOAD_LB = 40_000  # 35-44 mph becomes Severe above this load


@dataclass(frozen=True)
class RiskAssessment:
    level: RiskLevel
    reasons: tuple[str, ...]


def _wind_level(wind_mph: float) -> RiskLevel:
    return RiskLevel(sum(wind_mph >= bound for bound in WIND_MPH))


def _precipitation_level(rate: float, bounds: tuple[float, ...]) -> RiskLevel:
    """Rain and snow reach No travel only *above* the last bound (">1.00", ">3.0")."""
    *inclusive, no_travel = bounds
    if rate > no_travel:
        return RiskLevel.NO_TRAVEL
    return RiskLevel(sum(rate >= bound for bound in inclusive))


def _wind_level_for_load(wind_mph: float, load_lb: float) -> tuple[RiskLevel, bool]:
    """Return the wind level after the load rules, and whether a load rule raised it."""
    base = _wind_level(wind_mph)
    if base is RiskLevel.SEVERE and load_lb > WIND_NO_TRAVEL_LOAD_LB:
        return RiskLevel.NO_TRAVEL, True
    if base is RiskLevel.HIGH and load_lb > WIND_SEVERE_LOAD_LB:
        return RiskLevel.SEVERE, True
    return base, False


def assess(
    *, wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float
) -> RiskAssessment:
    """Classify one place and time. The worst single condition sets the level."""
    wind_level, raised_by_load = _wind_level_for_load(wind_mph, load_lb)
    wind_reason = f"Wind {wind_mph:.0f} mph"
    if raised_by_load:
        wind_reason += f" with a {load_lb:,.0f} lb load"

    findings = (
        (wind_level, wind_reason),
        (_precipitation_level(rain_in_hr, RAIN_IN_PER_HR), f"Rain {rain_in_hr:.2f} in/hr"),
        (_precipitation_level(snow_in_hr, SNOW_IN_PER_HR), f"Snow {snow_in_hr:.1f} in/hr"),
    )
    level = max(finding[0] for finding in findings)
    reasons = tuple(
        reason for found, reason in findings if found == level and level > RiskLevel.LOW
    )
    return RiskAssessment(level=level, reasons=reasons)


def _scale(value: float, bounds: tuple[float, ...]) -> float:
    """Map a reading to 0-4, linearly between bounds, so 1.5 is halfway through Moderate."""
    previous = 0.0
    for index, bound in enumerate(bounds):
        if value < bound:
            return index + (value - previous) / (bound - previous)
        previous = bound
    return float(len(bounds))


def heat_score(*, wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> float:
    """Continuous 0-4 version of :func:`assess`, used only to shade the heatmap.

    The whole-number part always equals the level ``assess`` returns, so the
    heatmap can never disagree with a checkpoint.
    """
    level = assess(
        wind_mph=wind_mph, rain_in_hr=rain_in_hr, snow_in_hr=snow_in_hr, load_lb=load_lb
    ).level
    raw = max(
        _scale(wind_mph, WIND_MPH),
        _scale(rain_in_hr, RAIN_IN_PER_HR),
        _scale(snow_in_hr, SNOW_IN_PER_HR),
    )
    if level is RiskLevel.NO_TRAVEL:
        return 4.0
    return round(min(max(raw, float(level)), level + 0.99), 2)
