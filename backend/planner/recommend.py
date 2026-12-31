"""Risk totals for a route, and the brief's four-step preference order."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .risk import RiskLevel


@dataclass(frozen=True)
class RouteScore:
    miles_by_level: dict[RiskLevel, float]
    average_risk: float
    seconds: float

    @classmethod
    def from_checkpoints(
        cls, levels: Sequence[RiskLevel], miles: Sequence[float], seconds: float
    ) -> RouteScore:
        """``miles[i]`` is the length of road that checkpoint ``i`` stands for."""
        totals = dict.fromkeys(RiskLevel, 0.0)
        for level, length in zip(levels, miles, strict=True):
            totals[level] += length
        distance = sum(miles)
        average = sum(level * length for level, length in totals.items()) / distance
        return cls(totals, average, seconds)

    @property
    def worst_level(self) -> RiskLevel:
        return max(level for level, miles in self.miles_by_level.items() if miles > 0)

    @property
    def is_drivable(self) -> bool:
        return self.miles_by_level[RiskLevel.NO_TRAVEL] == 0

    @property
    def sort_key(self) -> tuple[float, ...]:
        """Lower is better, compared left to right.

        No-travel miles come first because a closed stretch rules a route out.
        Rounding stops a meaningless difference from outranking travel time.
        """
        return (
            round(self.miles_by_level[RiskLevel.NO_TRAVEL]),
            round(self.miles_by_level[RiskLevel.SEVERE]),
            round(self.miles_by_level[RiskLevel.HIGH]),
            round(self.average_risk, 2),
            self.seconds,
        )


def rank(scores: Sequence[RouteScore]) -> list[int]:
    """Indexes of the routes, best first."""
    return sorted(range(len(scores)), key=lambda index: scores[index].sort_key)


def explain(scores: Sequence[RouteScore], order: Sequence[int]) -> str:
    """Say in plain words which rule decided it.

    The comparison is with the quickest route when the pick is slower than it,
    because "why not the faster one?" is what a driver will ask. Otherwise it is
    with the runner-up.
    """
    best = scores[order[0]]
    if not best.is_drivable:
        return (
            "Every route crosses a no-travel stretch at this departure time. "
            "Leave at a different time or carry a lighter load."
        )
    if len(order) == 1:
        return "This is the only route available."

    quickest = min(scores, key=lambda score: score.seconds)
    if best.seconds > quickest.seconds:
        saving = _duration(best.seconds - quickest.seconds)
        rival, rival_name, but = quickest, "the quickest route", f", which is {saving} shorter"
    else:
        rival, rival_name, but = scores[order[1]], "the next best route", ""

    *miles, average, _ = zip(best.sort_key, rival.sort_key, strict=True)
    for name, (mine, theirs) in zip(("no-travel", "severe", "high-risk"), miles, strict=True):
        if mine != theirs:
            start = f"Has {mine:,} miles of" if mine else "Avoids"
            return f"{start} {name} weather, against {theirs:,} miles on {rival_name}{but}."
    if average[0] != average[1]:
        return (
            f"Lowest average risk: {average[0]:.2f} out of 4, "
            f"against {average[1]:.2f} on {rival_name}{but}."
        )
    return (
        "Weather risk is the same as the next best route, "
        f"and this one is {_duration(rival.seconds - best.seconds)} quicker."
    )


def _duration(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
