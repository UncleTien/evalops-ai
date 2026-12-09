"""T08 pure measures for blind pairwise preference: side assignment, agreement with uncertainty, position effect,
self-preference and owner-set thresholds. No database, clock or ambient randomness."""

import hashlib
import random
from collections.abc import Callable, Sequence

from evalops import calibration, stats

METHOD_VERSION = "pairwise-v1"
PREFERENCES = ("a", "b", "tie")
CODES = {"a": 0, "b": 1, "tie": 2}
# ASSUMPTION: below this many items an agreement figure is flagged as a small sample. It is a warning, not a threshold.
SMALL_SAMPLE = 30
RESAMPLES = 2000


def swapped_cases(case_ids: Sequence[str], seed: int, reviewer: str) -> set[str]:
    """Half of the cases (rounded up) show candidate B on the left. Stable for a reviewer, different between them."""
    ordered = sorted(case_ids, key=lambda c: hashlib.sha256(f"side:{seed}:{reviewer}:{c}".encode()).hexdigest())
    return set(ordered[::2])


def to_candidate(shown: str, swapped: bool) -> str:
    """Map what the reviewer saw (left, right) to the candidate (a, b). Ties and abstentions pass through."""
    if shown not in ("left", "right"):
        return shown
    return ("b" if shown == "left" else "a") if swapped else ("a" if shown == "left" else "b")


def bootstrap(clusters: list[list], statistic: Callable[[list], float | None], *, seed: int,
              resamples: int = RESAMPLES) -> list[float] | None:
    """Percentile 95% interval, resampling whole source families. Omitted with too few units or if the statistic is
    undefined in more than one resample in twenty."""
    if len(clusters) < stats.MIN_PAIRS_FOR_INTERVAL:
        return None
    generator = random.Random(seed)  # noqa: S311 - reproducible analysis, not security
    values = []
    for _ in range(resamples):
        drawn = [row for _ in clusters for row in clusters[int(generator.random() * len(clusters))]]
        value = statistic(drawn)
        if value is not None:
            values.append(value)
    if len(values) < 0.95 * resamples:
        return None
    values.sort()
    return [values[int(0.025 * len(values))], values[min(len(values) - 1, int(0.975 * len(values)))]]


def _grouped(rows: list[tuple[str, int, int]]) -> list[list[tuple[int, int]]]:
    groups: dict[str, list[tuple[int, int]]] = {}
    for family, first, second in rows:
        groups.setdefault(family, []).append((first, second))
    return [groups[k] for k in sorted(groups)]


def agreement(rows: list[tuple[str, int, int]], labels: list[int], *, weighted: bool, seed: int) -> dict:
    """`rows` are (source family, first rating, second rating) for items both raters judged."""
    pairs = [(a, b) for _, a, b in rows]
    clusters = _grouped(rows)

    def kappa(drawn: list) -> float | None:
        return calibration.cohen_kappa(drawn, labels, weighted=weighted)

    return {
        "n": len(pairs), "independent_units": len(clusters),
        "exact_agreement": calibration.exact_agreement(pairs),
        "exact_agreement_ci95": bootstrap(clusters, calibration.exact_agreement, seed=seed),
        "kappa": kappa(pairs) if pairs else None, "kappa_ci95": bootstrap(clusters, kappa, seed=seed),
        "limitations": [name for name, present in (
            ("small_sample", len(pairs) < SMALL_SAMPLE),
            ("too_few_independent_units_for_an_interval", len(clusters) < stats.MIN_PAIRS_FOR_INTERVAL),
        ) if present],
    }


def position_effect(verdicts: list[tuple[str | None, str | None]]) -> dict:
    """`verdicts` are, per case, the judge's choice (a, b, tie or None if the call failed) with A first and with B first."""
    complete = [(x, y) for x, y in verdicts if x is not None and y is not None]
    first = sum((x == "a") + (y == "b") for x, y in complete)
    second = sum((x == "b") + (y == "a") for x, y in complete)
    decisive = first + second
    calls = 2 * len(complete)
    return {
        "cases": len(verdicts), "complete_pairs": len(complete),
        "swap_consistency": sum(x == y for x, y in complete) / len(complete) if complete else None,
        "tie_rate": (calls - decisive) / calls if calls else None,
        "first_position_share": first / decisive if decisive else None, "decisive_calls": decisive,
        "first_position_wilson95": list(stats.wilson(first, decisive) or []) or None,
        "note": "The two calls of one case are not independent, so the interval is narrower than it should be.",
    }


def self_preference(rows: list[tuple[str, str, str]], own: str, *, seed: int) -> dict:
    """`rows` are (source family, judge choice, human reference) on cases where both exist. `own` is the candidate that
    comes from the judge's model family, as declared by the operator."""
    pairs = [(family, int(judge == own), int(human == own)) for family, judge, human in rows]
    clusters = _grouped(pairs)

    def difference(drawn: list) -> float | None:
        return sum(j - h for j, h in drawn) / len(drawn) if drawn else None

    more = sum(1 for _, j, h in pairs if j and not h)
    less = sum(1 for _, j, h in pairs if h and not j)
    n = len(pairs)
    return {
        "own_candidate": own, "n": n, "independent_units": len(clusters),
        "judge_prefers_own": sum(j for _, j, _ in pairs) / n if n else None,
        "reference_prefers_own": sum(h for _, _, h in pairs) / n if n else None,
        "difference": difference([(j, h) for _, j, h in pairs]),
        "difference_ci95": bootstrap(clusters, difference, seed=seed),
        "mcnemar_p": stats.mcnemar_exact(more, less) if n else None,
        "limitations": ["small_sample"] if n < SMALL_SAMPLE else [],
        "note": "A difference from the human reference on these cases. It does not show why the judge differs.",
    }


def threshold_verdict(thresholds: dict, *, items_with_two_labels: int, exact_agreement: float | None,
                      kappa: float | None) -> dict:
    """Evaluate only what the owner set. Too little evidence is INSUFFICIENT, never a pass or a fail."""
    if not thresholds:
        return {"status": "NO_THRESHOLD_SET", "checks": []}
    needed = thresholds.get("min_items_with_two_labels")
    checks = []
    if needed is not None:
        checks.append({"name": "min_items_with_two_labels", "required": needed, "observed": items_with_two_labels,
                       "met": items_with_two_labels >= needed})
    short = needed is not None and items_with_two_labels < needed
    for name, observed in (("min_exact_agreement", exact_agreement), ("min_kappa", kappa)):
        required = thresholds.get(name)
        if required is not None:
            checks.append({"name": name, "required": required, "observed": observed,
                           "met": None if short or observed is None else observed >= required})
    met = [c["met"] for c in checks]
    status = "INSUFFICIENT" if short or None in met else "MET" if all(met) else "NOT_MET"
    return {"status": status, "checks": checks}
