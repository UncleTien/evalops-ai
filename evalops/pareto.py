"""T11 pure dominance over comparable runs. Maximize quality, minimize cost and latency. No composite score.

A run with an unknown objective is excluded with its reason, never imputed. Ties do not dominate each other.
"""

import math

METHOD_VERSION = "pareto-v2"
OBJECTIVES = ("quality", "cost_micro", "latency_p95_ms")


def percentile_rank(values: list[float], p: float) -> float | None:
    """Ordered rank ceil(p x n), as defined in the metric registry."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def dominates(a: dict, b: dict) -> bool:
    at_least = a["quality"] >= b["quality"] and a["cost_micro"] <= b["cost_micro"] and a["latency_p95_ms"] <= b["latency_p95_ms"]
    strictly = a["quality"] > b["quality"] or a["cost_micro"] < b["cost_micro"] or a["latency_p95_ms"] < b["latency_p95_ms"]
    return at_least and strictly


def explain(winner: dict, loser: dict) -> dict:
    """Why one run dominates another, and whether the quality part of that could be sampling noise."""
    better = [name for name in OBJECTIVES if winner[name] != loser[name]]
    mine, other = winner.get("pass_rate_wilson95"), loser.get("pass_rate_wilson95")
    return {"by": winner["id"], "better_on": better, "equal_on": [n for n in OBJECTIVES if n not in better],
            "quality_intervals_overlap": bool(mine and other and mine[0] <= other[1] and other[0] <= mine[1])}


def frontier(points: list[dict]) -> dict:
    usable, excluded = [], []
    for point in points:
        missing = [name for name in OBJECTIVES if point.get(name) is None]
        if point.get("excluded_reason") or missing:
            excluded.append({"id": point["id"], "reason": point.get("excluded_reason") or "unknown_" + "_".join(missing)})
        else:
            usable.append(point)
    result = []
    for point in usable:
        winners = sorted((other for other in usable if other["id"] != point["id"] and dominates(other, point)),
                         key=lambda p: p["id"])
        result.append(point | {"on_frontier": not winners, "dominated_by": [w["id"] for w in winners],
                               "dominance": [explain(w, point) for w in winners]})
    return {"points": result, "excluded": excluded,
            "frontier": sorted(p["id"] for p in result if p["on_frontier"]),
            "limitations": ([] if len(result) >= 2 else ["fewer_than_two_comparable_runs"])}
