"""The brief's order: severe miles, high miles, average risk, then travel time."""

from planner.recommend import RouteScore, explain, rank
from planner.risk import RiskLevel


def score(hours=10.0, **miles):
    totals = {level: float(miles.get(level.name.lower(), 0)) for level in RiskLevel}
    distance = sum(totals.values())
    average = sum(level * length for level, length in totals.items()) / distance
    return RouteScore(totals, average, hours * 3600)


def test_fewest_severe_miles_beats_everything_after_it():
    severe = score(low=490, severe=10, hours=8)
    high = score(low=300, high=200, hours=12)
    assert rank([severe, high]) == [1, 0]
    assert explain([severe, high], [1, 0]).startswith(
        "Avoids severe weather, against 10 miles on the quickest route, which is 4 h 0 min shorter."
    )


def test_fewest_high_miles_comes_second():
    more = score(low=450, severe=10, high=40, hours=8)
    fewer = score(low=300, severe=10, high=20, moderate=170, hours=12)
    assert rank([more, fewer]) == [1, 0]
    assert explain([more, fewer], [1, 0]).startswith(
        "Has 20 miles of high-risk weather, against 40 miles"
    )


def test_lowest_average_risk_comes_third():
    windy = score(low=250, moderate=250, hours=8)
    calm = score(low=450, moderate=50, hours=9)
    assert rank([windy, calm]) == [1, 0]
    assert explain([windy, calm], [1, 0]).startswith("Lowest average risk: 0.10")


def test_travel_time_breaks_a_tie():
    slow, quick = score(low=500, hours=9.25), score(low=520, hours=8)
    assert rank([slow, quick]) == [1, 0]
    assert "1 h 15 min quicker" in explain([slow, quick], [1, 0])


def test_no_travel_miles_rule_a_route_out_first():
    closed, severe = score(low=495, no_travel=5), score(low=300, severe=200)
    assert rank([closed, severe]) == [1, 0]


def test_says_not_to_travel_when_every_route_is_closed():
    closed = [score(low=495, no_travel=5), score(low=480, no_travel=20)]
    order = rank(closed)
    assert order == [0, 1]
    assert explain(closed, order).startswith("Every route crosses a no-travel stretch")


def test_average_is_weighted_by_distance_not_by_checkpoint():
    result = RouteScore.from_checkpoints([RiskLevel.LOW, RiskLevel.HIGH], miles=[90, 10], seconds=1)
    assert result.average_risk == 0.2
