"""Independent oracles for the T07, T09 and T11 methods: definitions checked by exhaustive enumeration or by the
defining equation, never by re-running the formula under test. Pure, no database."""

import math
import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from itertools import combinations, product

import pytest

from evalops import diagnosis, pareto, stats


def test_wilson_bounds_are_the_roots_of_the_score_equation():
    # The Wilson interval is the set of p with (p_hat - p)^2 <= z^2 p(1-p)/n. Check the defining property itself.
    z = stats.Z95
    for n in range(1, 41):
        for k in range(n + 1):
            low, high = stats.wilson(k, n)
            inside = lambda p: (k / n - p) ** 2 <= z * z * p * (1 - p) / n  # noqa: B023, E731
            for bound in (low, high):
                assert (k / n - bound) ** 2 == pytest.approx(z * z * bound * (1 - bound) / n, abs=1e-12)
            assert inside((low + high) / 2) and 0 <= low <= k / n + 1e-12 and k / n - 1e-12 <= high <= 1
            assert low <= 1e-12 or not inside(low - 1e-6)
            assert high >= 1 - 1e-12 or not inside(high + 1e-6)


def test_mcnemar_equals_enumeration_of_every_discordant_sequence():
    for n in range(1, 13):
        counts = [sum(sequence) for sequence in product((0, 1), repeat=n)]  # all 2^n equally likely under the null
        for b in range(n + 1):
            extreme = sum(1 for k in counts if abs(2 * k - n) >= abs(2 * b - n))
            assert stats.mcnemar_exact(b, n - b) == pytest.approx(float(Fraction(extreme, 2 ** n)))


def test_holm_adjusted_values_reproduce_the_step_down_procedure_at_every_level():
    generator = random.Random(11)  # noqa: S311
    for _ in range(300):
        p = {f"m{i}": generator.choice((generator.random(), generator.random() / 20, 0.01)) for i in range(5)}
        adjusted = stats.holm(p)
        for alpha in (0.005, 0.01, 0.025, 0.05, 0.1, 0.5, 0.999):
            rejected = set()
            for index, name in enumerate(sorted(p, key=p.get)):  # Holm 1979: stop at the first non-rejection
                if p[name] > alpha / (len(p) - index):
                    break
                rejected.add(name)
            assert {name for name, value in adjusted.items() if value <= alpha} == rejected


@pytest.mark.parametrize("clusters", [
    [[1.0], [0.0], [0.0], [-1.0], [1.0]],
    [[1.0, 1.0, 0.0], [0.0], [-1.0, -1.0], [0.5], [0.0, 1.0]],  # unequal clusters: a ratio of sums, not a mean of means
])
def test_seeded_bootstrap_percentiles_agree_with_the_exact_resampling_distribution(clusters):
    exact = sorted(sum(map(sum, draw)) / sum(map(len, draw)) for draw in product(clusters, repeat=len(clusters)))
    low, high = stats.bootstrap_mean_ci(clusters, seed=5, resamples=20_000)
    for value, level in ((low, 0.025), (high, 0.975)):
        # The estimate must lie between the exact quantiles one percentage point either side of the level.
        assert exact[int((level - 0.01) * len(exact))] <= value <= exact[int((level + 0.01) * len(exact))]


def rows(outcomes):
    return {"controls": {"repeats": len(next(iter(outcomes.values())))}, "results": [
        {"case_id": case, "metric": "m", "status": status, "score": {"PASS": 1.0, "FAIL": 0.0}.get(status)}
        for case, statuses in outcomes.items() for status in statuses]}


def test_every_three_repeat_pattern_gets_the_defined_classification_and_decision():
    statuses = ("PASS", "FAIL", "TARGET_ERROR", "MISSING", "EVALUATOR_ERROR")
    for pattern in product(statuses, repeat=3):
        case = stats.stability(rows({"x": pattern}), "m")["cases"][0]
        passes, fails = pattern.count("PASS"), pattern.count("FAIL")
        expected = ("quality_flaky" if passes and fails else "incomplete" if passes + fails < 3
                    else "consistent_pass" if passes == 3 else "consistent_fail")
        assert (case["classification"], case["operational_errors"]) == (expected, 3 - passes - fails), pattern
        paired = stats.paired(rows({"x": pattern}), rows({"x": ("PASS",) * 3}), "m", families={}, cluster="case",
                              seed=1, resamples=100)
        if passes + fails < 3:  # an unscored repeat is never guessed
            assert (paired["n_pairs"], paired["excluded_case_ids"], paired["mcnemar_p"]) == (0, ["x"], None)
            assert paired["effect"] is None and paired["bootstrap_ci95"] is None
        else:
            assert (paired["n_pairs"], paired["c_fail_to_pass"]) == (1, int(passes < 2))


def test_an_even_number_of_repeats_needs_a_strict_majority():
    half = rows({"x": ("PASS", "PASS", "FAIL", "FAIL")})
    assert stats.paired(half, half, "m", families={}, cluster="case", seed=1, resamples=100)["baseline_pass_rate"] == 0


# ---- T09 -------------------------------------------------------------------------------------------------------------
def test_no_combination_of_stage_records_yields_an_attribution_from_inadequate_evidence():
    choices = (None, "ok", "empty", "error", "missed_evidence", "dropped_evidence", "conflict")
    for combination in product(choices, repeat=len(diagnosis.STAGES)):
        observed = dict(zip(diagnosis.STAGES, combination, strict=True))
        records = [{"stage": stage, "status": status, "evidence_pointer": f"{stage}:{status}"}
                   for stage, value in observed.items() if value
                   for status in (("ok", "error") if value == "conflict" else (value,))]
        for outcome in ("wrong_output", "target_error"):
            result = diagnosis.attribute(records, outcome=outcome)
            assert result == diagnosis.attribute(records[::-1], outcome=outcome)  # arrival order is irrelevant
            if "conflict" in combination or not records:
                assert result["status"] == "abstain", observed
            if result["status"] != "attributed":
                assert result["stage"] is None
                continue
            index = diagnosis.STAGES.index(result["stage"])
            earlier = [s for s in diagnosis.STAGES[:index] if s in diagnosis.REQUIRED]
            assert all(observed[s] == "ok" for s in earlier), observed  # never past a gap or an earlier problem
            if result["reason"] == "wrong_output_despite_context":
                assert outcome == "wrong_output" and all(observed[s] == "ok" for s in diagnosis.REQUIRED)
                assert observed["tool"] in (None, "ok")
            else:
                assert observed[result["stage"]] == result["reason"] != "ok"


# ---- T11 -------------------------------------------------------------------------------------------------------------
def test_frontier_matches_brute_force_on_random_points_with_ties():
    generator = random.Random(3)  # noqa: S311
    for _ in range(200):
        points = [{"id": str(i), "quality": generator.choice((0.5, 0.75, 1.0)), "cost_micro": generator.randint(0, 3),
                   "latency_p95_ms": generator.choice((10, 20, None))} for i in range(7)]
        result = pareto.frontier(points)
        usable = [p for p in points if p["latency_p95_ms"] is not None]
        worse_is_negative = {p["id"]: (p["quality"], -p["cost_micro"], -p["latency_p95_ms"]) for p in usable}
        dominated = {b for a, b in combinations(worse_is_negative, 2) for a, b in ((a, b), (b, a))
                     if worse_is_negative[a] != worse_is_negative[b]
                     and all(x >= y for x, y in zip(worse_is_negative[a], worse_is_negative[b], strict=True))}
        assert set(result["frontier"]) == set(worse_is_negative) - dominated
        assert {e["id"] for e in result["excluded"]} == {p["id"] for p in points} - set(worse_is_negative)


def test_p95_is_the_smallest_value_covering_95_percent():
    for n in range(1, 61):
        values = [float(v) for v in random.Random(n).sample(range(1000), n)]  # noqa: S311
        expected = min(v for v in values if sum(x <= v for x in values) * 100 >= 95 * n)
        assert pareto.percentile_rank(values, 0.95) == expected
    assert pareto.percentile_rank([], 0.95) is None and not math.isnan(pareto.percentile_rank([1.0], 0.95))


def test_a_conflict_cites_both_sides():
    records = [{"stage": "retrieval", "status": status, "evidence_pointer": f"log:{status}"} for status in ("ok", "empty")]
    assert diagnosis.attribute(records, outcome="wrong_output")["evidence"] == ["log:empty", "log:ok"]


T0 = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(("change", "foreign", "reason"), [
    ({}, set(), "empty"),
    ({"trace_id": "other"}, set(), "mixed_trace_ids"),
    ({}, {"t1"}, "trace_id_shared_with_another_attempt"),
    ({"observed_at": T0 - timedelta(minutes=6)}, set(), "outside_attempt_window"),
    ({"observed_at": T0 + timedelta(minutes=6, seconds=1)}, set(), "outside_attempt_window"),
    ({"observed_at": T0 - timedelta(minutes=4)}, set(), "empty"),  # inside the allowed clock skew
])
def test_records_from_another_execution_or_timeline_never_support_a_diagnosis(change, foreign, reason):
    base = {"status": "ok", "evidence_pointer": "p", "trace_id": "t1", "observed_at": T0}
    records = [base | {"stage": "retrieval", "status": "empty"}, base | {"stage": "context"} | change]
    result = diagnosis.attribute(records, outcome="wrong_output", window=(T0, T0 + timedelta(minutes=1)),
                                 foreign_traces=foreign)
    assert result["reason"] == reason and (result["status"] == "attributed") == (reason == "empty")
