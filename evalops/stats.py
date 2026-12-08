"""T07 pure statistics over immutable evidence snapshots. No database, clock or ambient randomness.

Methods follow docs/evaluation/evaluation_protocol.md: Wilson interval, exact conditional McNemar, seeded paired
bootstrap over cases or source clusters, Holm adjustment, and per-case stability over planned repeats. Everything is
descriptive support for a human decision. No function here returns a release verdict.
"""

import math
import random
from statistics import fmean, variance

METHOD_VERSION = "stats-v1"
VALID = ("PASS", "FAIL")
Z95 = 1.959963984540054
MIN_PAIRS_FOR_INTERVAL = 5


def wilson(successes: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact conditional test on the discordant pairs against Binomial(b+c, 0.5)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def holm(p_values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(p_values.items(), key=lambda kv: (kv[1], kv[0]))
    adjusted, running = {}, 0.0
    for index, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - index) * p))
        adjusted[name] = running
    return adjusted


def bootstrap_mean_ci(clusters: list[list[float]], *, seed: int, resamples: int, alpha: float = 0.05) -> tuple[float, float] | None:
    """Percentile interval of the mean difference. Whole clusters are resampled so dependent cases stay together."""
    if len(clusters) < 2:
        return None
    generator = random.Random(seed)  # noqa: S311 - reproducible analysis, not security
    count = len(clusters)
    means = []
    for _ in range(resamples):
        total = size = 0.0
        for _ in range(count):
            chosen = clusters[int(generator.random() * count)]
            total += sum(chosen)
            size += len(chosen)
        means.append(total / size)
    means.sort()
    low = means[max(0, math.floor(alpha / 2 * resamples))]
    high = means[min(resamples - 1, math.ceil((1 - alpha / 2) * resamples) - 1)]
    return low, high


def _by_case(evidence: dict, metric: str) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in evidence["results"]:
        if row["metric"] == metric and row["status"] != "N/A":
            grouped.setdefault(row["case_id"], []).append(row)
    return grouped


def stability(evidence: dict, metric: str) -> dict:
    """Quality flakiness and infrastructure instability are kept apart. Missing repeats are never guessed."""
    planned = evidence["controls"]["repeats"]
    cases = []
    for case_id, rows in sorted(_by_case(evidence, metric).items()):
        valid = [r for r in rows if r["status"] in VALID]
        passes = sum(1 for r in valid if r["status"] == "PASS")
        infra = len(rows) - len(valid)
        if passes and passes < len(valid):
            kind = "quality_flaky"
        elif len(valid) < planned:
            kind = "incomplete"
        elif passes == planned:
            kind = "consistent_pass"
        else:
            kind = "consistent_fail"
        scores = [r["score"] for r in valid if r["score"] is not None]
        cases.append({
            "case_id": case_id, "classification": kind, "planned": planned, "valid": len(valid), "passes": passes,
            "operational_errors": infra, "pass_rate": passes / len(valid) if valid else None,
            "score_variance": variance(scores) if len(scores) >= 2 else None,
        })
    repeated = [c for c in cases if c["valid"] >= 2]
    complete = [c for c in cases if c["valid"] == planned]
    return {
        "metric": metric, "planned_repeats": planned, "cases": cases, "n_cases": len(cases),
        "flaky_rate": sum(c["classification"] == "quality_flaky" for c in repeated) / len(repeated) if repeated else None,
        "flaky_denominator": len(repeated),
        "all_pass_rate": sum(c["passes"] == planned for c in complete) / len(complete) if complete else None,
        "all_pass_denominator": len(complete),
        "cases_with_operational_errors": sum(1 for c in cases if c["operational_errors"]),
        "repeat_coverage": sum(c["valid"] for c in cases) / (planned * len(cases)) if cases else None,
        "limitations": ([] if planned >= 2 else ["single_repeat_cannot_show_flakiness"]),
    }


def _decision(rows: list[dict], planned: int) -> tuple[bool, float] | None:
    """Strict majority over planned repeats, only once every planned repeat is scored."""
    valid = [r for r in rows if r["status"] in VALID]
    if len(valid) != planned:
        return None
    return sum(r["status"] == "PASS" for r in valid) * 2 > planned, fmean(r["score"] for r in valid)


def paired(baseline: dict, candidate: dict, metric: str, *, families: dict[str, str], cluster: str, seed: int,
           resamples: int) -> dict:
    planned = baseline["controls"]["repeats"]
    b_rows, c_rows = _by_case(baseline, metric), _by_case(candidate, metric)
    eligible = sorted(set(b_rows) | set(c_rows))
    pairs, excluded = [], []
    for case_id in eligible:
        before = _decision(b_rows.get(case_id, []), planned)
        after = _decision(c_rows.get(case_id, []), planned)
        if before is None or after is None:
            excluded.append(case_id)
            continue
        pairs.append((case_id, before, after))
    n = len(pairs)
    b = sum(1 for _, x, y in pairs if x[0] and not y[0])
    c = sum(1 for _, x, y in pairs if not x[0] and y[0])
    clusters: dict[str, list[float]] = {}
    for case_id, before, after in pairs:
        key = families.get(case_id, case_id) if cluster == "source_family" else case_id
        clusters.setdefault(key, []).append(after[1] - before[1])
    interval = (bootstrap_mean_ci(list(clusters.values()), seed=seed, resamples=resamples)
                if len(clusters) >= MIN_PAIRS_FOR_INTERVAL else None)
    limitations = []
    if len(clusters) < MIN_PAIRS_FOR_INTERVAL:
        limitations.append("too_few_independent_units_for_an_interval")
    if b + c == 0:
        limitations.append("no_discordant_pairs")
    if excluded:
        limitations.append("incomplete_pairs_excluded")
    if cluster == "case" and len({families.get(k, k) for k, *_ in pairs}) < n:
        limitations.append("cases_share_source_families_independence_doubtful")
    passes_before = sum(1 for _, x, _ in pairs if x[0])
    passes_after = sum(1 for _, _, y in pairs if y[0])
    return {
        "metric": metric, "eligible_pairs": len(eligible), "n_pairs": n, "excluded_case_ids": excluded,
        "pair_coverage": n / len(eligible) if eligible else None, "b_pass_to_fail": b, "c_fail_to_pass": c,
        "effect": (c - b) / n if n else None,
        "mean_score_difference": fmean(y[1] - x[1] for _, x, y in pairs) if n else None,
        "bootstrap_ci95": list(interval) if interval else None, "n_clusters": len(clusters),
        "mcnemar_p": mcnemar_exact(b, c) if n else None,
        "baseline_pass_rate": passes_before / n if n else None, "baseline_wilson95": list(wilson(passes_before, n) or []) or None,
        "candidate_pass_rate": passes_after / n if n else None, "candidate_wilson95": list(wilson(passes_after, n) or []) or None,
        "limitations": limitations,
    }
