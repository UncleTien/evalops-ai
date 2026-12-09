"""Hand-derived oracles for the T07, T08, T09 and T11 methods. Every expected number was computed by hand or from the
textbook definition written next to it, not from the code under test."""

import math

import pytest

from evalops import calibration, diagnosis, pareto, stats


# ---- T07 -------------------------------------------------------------------------------------------------------------
def test_wilson_interval_matches_the_textbook_values():
    # p=0.8, n=10, z=1.96: centre (0.8+0.19207)/1.38415=0.71673, half 1.96*sqrt(0.016+0.009604)/1.38415=0.22659
    low, high = stats.wilson(8, 10)
    assert low == pytest.approx(0.4902, abs=5e-4) and high == pytest.approx(0.9433, abs=5e-4)
    assert stats.wilson(0, 10)[0] == pytest.approx(0) and stats.wilson(10, 10)[1] == pytest.approx(1)
    assert stats.wilson(0, 0) is None


@pytest.mark.parametrize(("b", "c", "p"), [
    (0, 0, 1.0),                       # no discordance
    (0, 5, 2 / 32),                    # 2 * C(5,0)/2^5
    (1, 5, 2 * (1 + 6) / 64),          # 2 * (C(6,0)+C(6,1))/2^6
    (3, 3, 1.0),                       # capped at one
    (10, 2, 2 * (1 + 12 + 66) / 4096),
])
def test_exact_mcnemar(b, c, p):
    assert stats.mcnemar_exact(b, c) == pytest.approx(p)
    assert stats.mcnemar_exact(c, b) == pytest.approx(p)


def test_holm_adjustment_is_step_down_and_monotone():
    # sorted 0.01, 0.02, 0.04 -> 3*0.01=0.03, max(0.03, 2*0.02=0.04)=0.04, max(0.04, 1*0.04)=0.04
    assert stats.holm({"c": 0.04, "a": 0.01, "b": 0.02}) == pytest.approx({"a": 0.03, "b": 0.04, "c": 0.04})
    assert stats.holm({"a": 0.9, "b": 0.8}) == {"b": 1.0, "a": 1.0}


def test_bootstrap_is_seeded_degenerate_data_gives_a_point_and_clusters_move_together():
    constant = [[0.5]] * 6
    assert stats.bootstrap_mean_ci(constant, seed=1, resamples=200) == (0.5, 0.5)
    data = [[0.0], [1.0], [0.0], [1.0], [1.0], [0.0], [1.0]]
    first = stats.bootstrap_mean_ci(data, seed=7, resamples=500)
    assert first == stats.bootstrap_mean_ci(data, seed=7, resamples=500)
    assert 0 <= first[0] <= 4 / 7 <= first[1] <= 1
    assert stats.bootstrap_mean_ci([[1.0, 1.0, 1.0]], seed=1, resamples=100) is None  # one independent unit
    # Two clusters, one all zero and one all one: only means 0, 0.5 and 1 are possible.
    low, high = stats.bootstrap_mean_ci([[0.0, 0.0], [1.0, 1.0]], seed=3, resamples=400)
    assert (low, high) == (0.0, 1.0)


def evidence(repeats, outcomes):
    """outcomes: case -> list of statuses per repeat."""
    return {"controls": {"repeats": repeats}, "results": [
        {"case_id": case, "repeat_index": i, "metric": "exact-match", "status": status,
         "score": {"PASS": 1.0, "FAIL": 0.0}.get(status)}
        for case, statuses in outcomes.items() for i, status in enumerate(statuses)]}


def test_stability_separates_quality_flakiness_from_infrastructure_errors():
    result = stats.stability(evidence(3, {
        "steady": ["PASS", "PASS", "PASS"], "broken": ["FAIL", "FAIL", "FAIL"], "flaky": ["PASS", "FAIL", "PASS"],
        "flaky-and-infra": ["PASS", "FAIL", "TARGET_ERROR"], "infra": ["PASS", "TARGET_ERROR", "MISSING"]}), "exact-match")
    kinds = {c["case_id"]: c["classification"] for c in result["cases"]}
    assert kinds == {"steady": "consistent_pass", "broken": "consistent_fail", "flaky": "quality_flaky",
                     "flaky-and-infra": "quality_flaky", "infra": "incomplete"}
    # Cases with at least two valid repeats: steady, broken, flaky, flaky-and-infra. Two of them are flaky.
    assert (result["flaky_rate"], result["flaky_denominator"]) == (0.5, 4)
    # Complete cases: steady, broken, flaky. One passes every planned repeat.
    assert (result["all_pass_rate"], result["all_pass_denominator"]) == (pytest.approx(1 / 3), 3)
    assert result["cases_with_operational_errors"] == 2
    assert result["repeat_coverage"] == pytest.approx(12 / 15)
    flaky = next(c for c in result["cases"] if c["case_id"] == "flaky")
    assert flaky["score_variance"] == pytest.approx(1 / 3)  # sample variance of 1, 0, 1
    assert stats.stability(evidence(1, {"a": ["PASS"]}), "exact-match")["limitations"] == [
        "single_repeat_cannot_show_flakiness"]


def test_paired_comparison_uses_strict_majority_and_excludes_incomplete_pairs():
    base = evidence(3, {"a": ["PASS", "PASS", "FAIL"], "b": ["PASS"] * 3, "c": ["FAIL"] * 3, "d": ["PASS"] * 3,
                        "e": ["FAIL", "FAIL", "PASS"], "f": ["PASS"] * 3})
    cand = evidence(3, {"a": ["FAIL", "FAIL", "PASS"], "b": ["PASS"] * 3, "c": ["PASS"] * 3, "d": ["FAIL"] * 3,
                        "e": ["PASS"] * 3, "f": ["PASS", "PASS", "TARGET_ERROR"]})
    result = stats.paired(base, cand, "exact-match", families={}, cluster="case", seed=1, resamples=300)
    # a: pass->fail, b: pass->pass, c: fail->pass, d: pass->fail, e: fail->pass, f: incomplete.
    assert (result["n_pairs"], result["b_pass_to_fail"], result["c_fail_to_pass"]) == (5, 2, 2)
    assert result["excluded_case_ids"] == ["f"] and result["pair_coverage"] == pytest.approx(5 / 6)
    assert result["effect"] == 0 and result["mcnemar_p"] == 1.0
    # mean score difference per case: a -1/3, b 0, c +1, d -1, e +2/3 -> sum 1/3, mean 1/15
    assert result["mean_score_difference"] == pytest.approx(1 / 15)
    assert result["bootstrap_ci95"][0] < 1 / 15 < result["bootstrap_ci95"][1]
    assert "incomplete_pairs_excluded" in result["limitations"]
    grouped = stats.paired(base, cand, "exact-match", families={k: "one" for k in "abcde"}, cluster="source_family",
                           seed=1, resamples=300)
    assert grouped["n_clusters"] == 1 and grouped["bootstrap_ci95"] is None
    assert "too_few_independent_units_for_an_interval" in grouped["limitations"]


# ---- T08 -------------------------------------------------------------------------------------------------------------
def test_agreement_measures_match_a_hand_worked_table():
    # 10 pairs on labels 1..3. Table (rows rater A, columns rater B):
    #     1  2  3
    # 1   3  1  0
    # 2   0  2  1
    # 3   0  0  3
    pairs = [(1, 1)] * 3 + [(1, 2)] + [(2, 2)] * 2 + [(2, 3)] + [(3, 3)] * 3
    assert calibration.confusion(pairs, [1, 2, 3]) == [[3, 1, 0], [0, 2, 1], [0, 0, 3]]
    assert calibration.exact_agreement(pairs) == pytest.approx(0.8)
    # marginals rows (4,3,3) columns (3,3,4): pe = (4*3+3*3+3*4)/100 = 0.33, kappa = (0.8-0.33)/0.67
    assert calibration.cohen_kappa(pairs, [1, 2, 3]) == pytest.approx(0.47 / 0.67)
    # linear weights 1, 0.5, 0: po = (8 + 0.5*2)/10 = 0.9
    # pe = [4*(3*1+3*0.5+4*0) + 3*(3*0.5+3*1+4*0.5) + 3*(3*0+3*0.5+4*1)]/100 = (18+19.5+16.5)/100 = 0.54
    assert calibration.cohen_kappa(pairs, [1, 2, 3], weighted=True) == pytest.approx((0.9 - 0.54) / 0.46)
    assert calibration.mean_absolute_error(pairs) == pytest.approx(0.2)


def test_undefined_agreement_is_unavailable_not_zero_or_one():
    assert calibration.cohen_kappa([(2, 2)] * 5, [1, 2, 3]) is None  # chance agreement is one
    assert calibration.spearman([(1, 2), (1, 3)]) is None  # constant ranks
    assert calibration.agreement([], 1, 5, planned=4)["exact_agreement"] is None
    assert calibration.agreement([], 1, 5, planned=4)["coverage"] == 0


def test_spearman_uses_midranks():
    assert calibration.spearman([(1, 10), (2, 20), (3, 30)]) == pytest.approx(1)
    assert calibration.spearman([(1, 30), (2, 20), (3, 10)]) == pytest.approx(-1)
    # x ranks (1.5, 1.5, 3), y ranks (1, 2, 3): r = 1.5 / sqrt(1.5 * 2)
    assert calibration.spearman([(1, 1), (1, 2), (2, 3)]) == pytest.approx(1.5 / math.sqrt(3))


def test_split_keeps_a_source_family_together_and_blind_order_depends_on_the_reviewer():
    assert len({calibration.split_of("family-x", 5, 40) for _ in range(3)}) == 1
    splits = [calibration.split_of(f"family-{i}", 5, 40) for i in range(500)]
    assert 150 < splits.count("held_out") < 250
    assert {calibration.split_of("f", 1, 0), calibration.split_of("g", 1, 100)} == {"calibration", "held_out"}
    items = [f"item-{i}" for i in range(20)]
    assert sorted(calibration.blind_order(items, 1, "a")) == sorted(items)
    assert calibration.blind_order(items, 1, "a") != calibration.blind_order(items, 1, "b")


# ---- T09 -------------------------------------------------------------------------------------------------------------
def stages(**status):
    return [{"stage": name, "status": value, "evidence_pointer": f"log:{name}"} for name, value in status.items()]


OK = {"retrieval": "ok", "context": "ok", "generation": "ok", "parser": "ok"}


@pytest.mark.parametrize(("records", "outcome", "status", "stage", "reason"), [
    (stages(**OK | {"retrieval": "missed_evidence"}), "wrong_output", "attributed", "retrieval", "missed_evidence"),
    (stages(**OK | {"context": "dropped_evidence"}), "wrong_output", "attributed", "context", "dropped_evidence"),
    (stages(**OK), "wrong_output", "attributed", "generation", "wrong_output_despite_context"),
    (stages(**OK | {"parser": "error"}), "wrong_output", "attributed", "parser", "error"),
    (stages(**OK | {"tool": "error"}), "target_error", "attributed", "tool", "error"),
    (stages(generation="error"), "target_error", "abstain", None, "earlier_stage_unobserved"),
    (stages(retrieval="ok", context="ok"), "wrong_output", "abstain", None, "partial_trace"),
    ([], "wrong_output", "abstain", None, "no_trace_evidence"),
    (stages(**OK) + stages(retrieval="empty"), "wrong_output", "abstain", None, "conflicting_evidence"),
    (stages(**OK), "target_error", "abstain", None, "no_stage_explains_the_outcome"),
    (stages(**OK), "no_failure", "not_applicable", None, "no_failure"),
])
def test_attribution_rules_abstain_instead_of_guessing(records, outcome, status, stage, reason):
    result = diagnosis.attribute(records, outcome=outcome)
    assert (result["status"], result["stage"], result["reason"]) == (status, stage, reason)


def test_precision_counts_only_verified_attributions():
    attributions = {"a": {"status": "attributed", "stage": "retrieval"}, "b": {"status": "attributed", "stage": "parser"},
                    "c": {"status": "abstain", "stage": None}, "d": {"status": "not_applicable", "stage": None},
                    "e": {"status": "attributed", "stage": "context"}}
    result = diagnosis.score_against_labels(attributions, {"a": "retrieval", "b": "generation", "c": "context"})
    assert (result["applicable"], result["attributed"], result["abstained"]) == (4, 3, 1)
    assert (result["verified_attributions"], result["correct"], result["attribution_precision"]) == (2, 1, 0.5)
    assert result["diagnostic_coverage"] == 0.75 and result["wrong"] == ["b"]


# ---- T11 -------------------------------------------------------------------------------------------------------------
def point(name, quality, cost, latency, **extra):
    return {"id": name, "quality": quality, "cost_micro": cost, "latency_p95_ms": latency} | extra


def test_frontier_handles_ties_dominance_and_unknowns():
    result = pareto.frontier([
        point("best-quality", 0.9, 100, 500), point("cheap", 0.6, 10, 400), point("dominated", 0.6, 20, 450),
        point("tie-a", 0.8, 50, 300), point("tie-b", 0.8, 50, 300), point("unknown-cost", 1.0, None, 100),
        point("other", 1.0, 1, 1, excluded_reason="incomplete_run")])
    assert result["frontier"] == ["best-quality", "cheap", "tie-a", "tie-b"]
    dominated = next(p for p in result["points"] if p["id"] == "dominated")
    assert dominated["dominated_by"] == ["cheap"]  # the ties cost more, so they do not dominate it
    assert {e["id"]: e["reason"] for e in result["excluded"]} == {"unknown-cost": "unknown_cost_micro",
                                                                  "other": "incomplete_run"}
    assert pareto.frontier([point("only", 1, 1, 1)])["limitations"] == ["fewer_than_two_comparable_runs"]


def test_latency_percentile_is_the_ordered_rank():
    assert pareto.percentile_rank([5, 1, 3, 2, 4], 0.5) == 3
    assert pareto.percentile_rank(list(range(1, 21)), 0.95) == 19
    assert pareto.percentile_rank([], 0.95) is None


def test_dominance_says_where_the_winner_is_better_and_when_quality_is_uncertain():
    result = pareto.frontier([
        point("winner", 0.9, 10, 400) | {"pass_rate_wilson95": [0.6, 0.98]},
        point("close", 0.8, 10, 500) | {"pass_rate_wilson95": [0.5, 0.94]},
        point("far", 0.2, 30, 900) | {"pass_rate_wilson95": [0.05, 0.4]},
    ])
    points = {p["id"]: p for p in result["points"]}
    assert points["winner"]["dominance"] == []
    assert points["close"]["dominance"] == [{"by": "winner", "better_on": ["quality", "latency_p95_ms"],
                                             "equal_on": ["cost_micro"], "quality_intervals_overlap": True}]
    far = {d["by"]: d for d in points["far"]["dominance"]}
    assert far["winner"]["quality_intervals_overlap"] is False and far["winner"]["equal_on"] == []
