"""Pure T03 logic: compatibility, case pairing, gate rules, reducer and policy validation. No database.

Evidence snapshots are written by hand here (not produced by the production builder) and every expected verdict,
count and reason was worked out on paper from the scenario description in the test."""

import copy

import pytest
from pydantic import ValidationError

from evalops.gates import GatePolicy, evaluate_gate, policy_checksum, reduce_verdict, report_digest
from evalops.regression import compatibility

CASES = ["qa-a", "qa-b", "qa-c", "qa-d"]  # qa-a is the critical case
META = {"approval_id": "a", "scope_key": "s", "purpose": "test-fixture-setup", "actor": "t", "approved_at": "x"}


def evidence(statuses: dict, *, metric="exact-match", extra_metrics=(), job="COMPLETED", cost=None, **override):
    """statuses maps case -> status or (status, score). Missing case means no result row for that case."""
    results = []
    for case in CASES:
        if case not in statuses:
            continue
        value = statuses[case]
        status, score = value if isinstance(value, tuple) else (value, 1.0 if value == "PASS" else 0.0 if value == "FAIL" else None)
        results.append({"case_id": case, "repeat_index": 0, "item_state": "SETTLED", "metric": metric, "status": status,
                        "score": score, "numerator": None if score is None else int(score), "denominator": 1,
                        "reason": "scored" if score is not None else status.lower(), "failed_paths": [],
                        "suite": "engine-verification", "version": "1"})
    ev = {
        "evidence_version": "1", "experiment_id": "e", "manifest_checksum": "m" * 64, "suite": "engine-verification",
        "evidence_class": "mock-simulated", "mode": "mock", "job": {"state": job, "completion": "COMPLETE", "terminal_reason": "x"},
        "dataset": {"dataset_key": "d", "version": 1, "checksum": "c" * 64},
        "cases": [{"case_id": c, "content_digest": f"digest-{c}", "critical": c == "qa-a"} for c in CASES],
        "scoring": {"spec_version": "1", "evaluator_version": "1", "metrics": [metric, *extra_metrics]},
        "controls": {"repeats": 1, "max_input_tokens": 100, "max_output_tokens": 40},
        "axes": {"target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario_digest": "s1"}, "prompt": {"digest": "p1"}},
        "operational": {"max_attempts": 2, "attempt_timeout_ms": 1000, "concurrency": 1, "lease_ttl_seconds": 30,
                        "cap_micro": 10_000, "price_table_digest": "pt"},
        "results": results, "evidence_digest": "d" * 64,
        "cost": cost or {"simulated_spent_micro": 0, "held_unknown_micro": 0, "unreconciled_holds": 0, "actual_billed_micro": 0},
    }
    ev.update(override)
    return ev


def policy(rules=None, **kw):
    body = {"policy_key": "fx", "version": 1, "kind": "fixture", "description": "hand-made fixture policy",
            "required_metrics": ["exact-match"], "rules": rules if rules is not None else [
                {"id": "min-pass", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 0.75},
                {"id": "no-regress", "type": "max_regressed_cases", "metric": "exact-match", "max": 0},
                {"id": "critical", "type": "no_critical_regression"},
                {"id": "coverage", "type": "min_coverage", "metric": "exact-match", "threshold": 1.0},
                {"id": "errors", "type": "max_error_rate", "metric": "exact-match", "error": "any", "threshold": 0.0}]}
    body.update(kw)
    return GatePolicy.model_validate(body)


BASE = {c: "PASS" for c in CASES}


def gate(candidate, pol=None, baseline=None):
    return evaluate_gate(baseline or evidence(BASE), candidate, pol or policy(), baseline_meta=META)


def outcome(report, rule_id):
    return next(r for r in report["rules"] if r["rule_id"] == rule_id)


def test_identical_candidate_passes_with_exit_zero():
    report = gate(evidence(BASE))
    assert (report["verdict"], report["exit_code"]) == ("PASS", 0)
    assert {r["status"] for r in report["rules"]} == {"PASS"} and report["reasons"] == ["all_rules_passed"]
    counts = report["comparison"]["metrics"]["exact-match"]["counts"]
    assert counts["still_pass"] == 4 and counts["regressed"] == 0


def test_pass_under_a_fixture_policy_is_never_release_eligible():
    report = gate(evidence(BASE))
    assert report["release_eligible"] is False
    assert set(report["release_blockers"]) == {"fixture_policy_not_user_approved", "baseline_is_test_fixture_setup",
                                               "mock_evidence_is_not_model_quality"}


def test_noncritical_regression_fails_with_exit_ten_and_names_the_case():
    report = gate(evidence({**BASE, "qa-b": "FAIL"}))
    assert (report["verdict"], report["exit_code"]) == ("FAIL", 10)
    assert outcome(report, "no-regress")["status"] == "FAIL" and outcome(report, "no-regress")["actual"]["case_ids"] == ["qa-b"]
    assert outcome(report, "min-pass")["status"] == "PASS"       # 3/4 = 0.75 meets the inclusive minimum
    assert outcome(report, "critical")["status"] == "PASS"
    assert report["comparison"]["metrics"]["exact-match"]["paired_delta"] == -0.25


def test_critical_regression_is_reported_with_its_case_id():
    report = gate(evidence({**BASE, "qa-a": "FAIL"}))
    assert report["verdict"] == "FAIL"
    critical = outcome(report, "critical")
    assert critical["status"] == "FAIL" and critical["actual"]["critical_regressed"] == ["exact-match:qa-a"]


def test_pass_to_error_is_operational_not_quality_regression():
    report = gate(evidence({**BASE, "qa-b": "TARGET_ERROR"}))
    data = report["comparison"]["metrics"]["exact-match"]
    assert data["counts"]["operational_regression"] == 1 and data["counts"]["regressed"] == 0
    assert outcome(report, "no-regress")["status"] == "PASS"
    assert outcome(report, "coverage")["status"] == "FAIL" and outcome(report, "coverage")["actual"]["coverage"] == 0.75
    assert outcome(report, "errors")["actual"]["error_rate"] == 0.25 and report["verdict"] == "FAIL"
    assert data["candidate"]["quality_pass_rate"] == 1.0  # quality and operational denominators stay separate


def test_critical_operational_degradation_fails_unless_excluded():
    candidate = evidence({**BASE, "qa-a": "TARGET_ERROR"})
    assert outcome(gate(candidate), "critical")["status"] == "FAIL"
    lenient = policy([{"id": "critical", "type": "no_critical_regression", "include_operational": False}])
    assert outcome(gate(candidate, lenient), "critical")["status"] == "PASS"


def test_missing_required_metric_is_inconclusive_with_exit_twenty():
    candidate = evidence({}, metric="schema-validity")  # candidate never ran exact-match
    report = gate(candidate)
    assert (report["verdict"], report["exit_code"]) == ("INCONCLUSIVE", 20)
    assert outcome(report, "required-evidence")["actual"]["metrics_not_run"] == ["exact-match"]
    assert outcome(report, "min-pass")["reason_code"] == "metric_not_run"


def test_known_failure_wins_over_missing_evidence():
    baseline = evidence(BASE, extra_metrics=["schema-validity"])
    two = policy(rules=[{"id": "min-pass", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 1.0},
                        {"id": "schema", "type": "min_quality_pass_rate", "metric": "schema-validity", "threshold": 1.0}],
                 required_metrics=["exact-match", "schema-validity"])
    candidate = evidence({**BASE, "qa-d": "FAIL"})  # schema-validity not run
    report = gate(candidate, two, baseline)
    assert report["verdict"] == "FAIL"
    assert outcome(report, "schema")["status"] == "INCONCLUSIVE" and outcome(report, "required-evidence")["status"] == "INCONCLUSIVE"


def test_candidate_job_not_completed_is_missing_evidence():
    ok_rules = policy([{"id": "lenient", "type": "max_regressed_cases", "metric": "exact-match", "max": 4}])
    report = gate(evidence(BASE, job="CANCELLED"), ok_rules)
    assert report["verdict"] == "INCONCLUSIVE" and outcome(report, "required-evidence")["actual"]["candidate_job_state"] == "CANCELLED"


@pytest.mark.parametrize("threshold,expected", [(0.75, "PASS"), (0.7500001, "FAIL"), (0.74, "PASS")])
def test_threshold_boundary_is_inclusive_and_exact(threshold, expected):
    pol = policy([{"id": "min-pass", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": threshold}])
    assert gate(evidence({**BASE, "qa-b": "FAIL"}), pol)["verdict"] == expected


@pytest.mark.parametrize("maximum,expected", [(0.25, "PASS"), (0.2499, "FAIL")])
def test_regression_rate_boundary(maximum, expected):
    pol = policy([{"id": "rate", "type": "max_regression_rate", "metric": "exact-match", "max": maximum}])
    assert gate(evidence({**BASE, "qa-b": "FAIL"}), pol)["verdict"] == expected  # 1 regressed of 4 valid pairs


def test_score_drop_uses_exact_decimal_comparison():
    # baseline mean 0.8, candidate mean 0.7: drop is 0.1 in decimal even though 0.8 - 0.7 != 0.1 in binary floats
    base = evidence({"qa-a": ("PASS", 0.8), "qa-b": ("PASS", 0.8)})
    cand = evidence({"qa-a": ("FAIL", 0.7), "qa-b": ("FAIL", 0.7)})
    boundary = policy([{"id": "drop", "type": "max_score_drop", "metric": "exact-match", "max_drop": 0.1}])
    assert outcome(gate(cand, boundary, base), "drop")["status"] == "PASS"
    tighter = policy([{"id": "drop", "type": "max_score_drop", "metric": "exact-match", "max_drop": 0.09}])
    assert outcome(gate(cand, tighter, base), "drop")["status"] == "FAIL"


def test_coverage_regression_rule_and_report():
    pol = policy([{"id": "cov", "type": "max_coverage_drop", "metric": "exact-match", "max_drop": 0.25}])
    report = gate(evidence({"qa-a": "PASS", "qa-b": "PASS", "qa-c": "PASS", "qa-d": "MISSING"}), pol)
    assert outcome(report, "cov")["status"] == "PASS"  # exactly 0.25 lost
    report = gate(evidence({"qa-a": "PASS", "qa-b": "PASS", "qa-c": "MISSING", "qa-d": "MISSING"}), pol)
    assert outcome(report, "cov")["status"] == "FAIL"
    assert report["comparison"]["metrics"]["exact-match"]["coverage"] == {"baseline": 1.0, "candidate": 0.5, "change": -0.5}


def test_classification_of_every_pair_state():
    base = evidence({"qa-a": "FAIL", "qa-b": "FAIL", "qa-c": "PASS", "qa-d": "MISSING"})
    cand = evidence({"qa-a": "FAIL", "qa-b": "PASS", "qa-c": "TARGET_ERROR", "qa-d": "PASS"})
    data = gate(cand, policy([{"id": "x", "type": "max_regressed_cases", "metric": "exact-match", "max": 9}]), base)["comparison"]["metrics"]["exact-match"]
    kinds = {p["case_id"]: p["classification"] for p in data["pairs"]}
    assert kinds == {"qa-a": "still_fail", "qa-b": "recovered", "qa-c": "operational_regression", "qa-d": "incomparable"}
    assert data["critical"]["persistent_failures"] == ["qa-a"] and data["n_valid_pairs"] == 2
    assert data["paired_delta"] == 0.5 and data["case_ids"]["recovered"] == ["qa-b"]


def test_score_movement_without_status_change_is_counted():
    base = evidence({"qa-a": ("FAIL", 0.5), "qa-b": ("FAIL", 0.5)})
    cand = evidence({"qa-a": ("FAIL", 0.75), "qa-b": ("FAIL", 0.25)})
    counts = gate(cand, policy([{"id": "x", "type": "max_regressed_cases", "metric": "exact-match", "max": 9}]), base)["comparison"]["metrics"]["exact-match"]["counts"]
    assert (counts["score_improved"], counts["score_worsened"], counts["still_fail"]) == (1, 1, 2)


def test_cost_rule_known_violation_beats_unknown_cost():
    pol = policy([{"id": "cost", "type": "max_simulated_cost_micro", "max": 100}])
    base_cost = {"simulated_spent_micro": 100, "held_unknown_micro": 0, "unreconciled_holds": 0, "actual_billed_micro": 0}
    assert gate(evidence(BASE, cost=base_cost), pol)["verdict"] == "PASS"
    unknown = {**base_cost, "held_unknown_micro": 110, "unreconciled_holds": 1}
    assert gate(evidence(BASE, cost=unknown), pol)["verdict"] == "INCONCLUSIVE"
    over = {**unknown, "simulated_spent_micro": 101}
    assert gate(evidence(BASE, cost=over), pol)["verdict"] == "FAIL"


# ---- compatibility ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("field,change", [
    ("dataset", {"dataset": {"dataset_key": "d", "version": 1, "checksum": "e" * 64}}),
    ("cases", {"cases": [{"case_id": c, "content_digest": f"changed-{c}", "critical": False} for c in CASES]}),
    ("scoring", {"scoring": {"spec_version": "2", "evaluator_version": "1", "metrics": ["exact-match"]}}),
    ("evaluator", {"scoring": {"spec_version": "1", "evaluator_version": "2", "metrics": ["exact-match"]}}),
    ("mode", {"mode": "http"}),
    ("class", {"evidence_class": "real-pilot"}),
    ("repeats", {"controls": {"repeats": 2, "max_input_tokens": 100, "max_output_tokens": 40}}),
    ("tokens", {"controls": {"repeats": 1, "max_input_tokens": 100, "max_output_tokens": 41}}),
])
def test_controlled_differences_reject_the_comparison(field, change):
    report = gate(evidence(BASE, **change))
    assert report["rejected"] is True and report["verdict"] is None and report["exit_code"] == 30
    assert report["compatibility"]["compatible"] is False and report["rules"] == []


def test_declared_axis_changes_are_allowed_only_when_the_policy_lists_them():
    changed = evidence(BASE, axes={"target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario_digest": "s2"},
                                   "prompt": {"digest": "p2"}})
    strict = gate(changed)
    assert strict["rejected"] and set(strict["compatibility"]["failed_checks"]) == {"axis_target", "axis_prompt"}
    both = gate(changed, policy(compatibility={"allowed_changed_axes": ["target", "prompt"]}))
    assert not both["rejected"] and both["compatibility"]["changed_axes"] == ["target", "prompt"]
    one = gate(changed, policy(compatibility={"allowed_changed_axes": ["target"]}))
    assert one["compatibility"]["failed_checks"] == ["axis_prompt"]


def test_operational_settings_differences_are_informational_only():
    changed = evidence(BASE, operational={"max_attempts": 3, "attempt_timeout_ms": 1000, "concurrency": 4, "lease_ttl_seconds": 30,
                                          "cap_micro": 5_000, "price_table_digest": "pt"})
    report = gate(changed)
    assert report["verdict"] == "PASS"
    assert {d["id"] for d in report["compatibility"]["informational_differences"]} == {"max_attempts", "concurrency", "cap_micro"}


def test_gate_requires_one_repeat():
    both = {"controls": {"repeats": 2, "max_input_tokens": 100, "max_output_tokens": 40}}
    assert compatibility(evidence(BASE, **both), evidence(BASE, **both), [])["failed_checks"] == ["single_repeat"]


def test_policy_must_be_satisfiable_by_the_baseline():
    with pytest.raises(ValueError, match="policy_requires_metrics_missing_from_baseline"):
        gate(evidence(BASE), policy(required_metrics=["schema-validity"], rules=[
            {"id": "x", "type": "min_coverage", "metric": "schema-validity", "threshold": 0.5}]))


# ---- determinism and policy validation -----------------------------------------------------------------------
def test_gate_is_deterministic_and_does_not_mutate_inputs():
    base, cand = evidence(BASE), evidence({**BASE, "qa-c": "FAIL"})
    before = copy.deepcopy((base, cand))
    first, second = gate(cand), gate(cand)
    assert report_digest(first) == report_digest(second) and (base, cand) == before


def test_reducer_truth_table():
    def o(*statuses):
        return [{"status": s} for s in statuses]
    assert reduce_verdict(o("PASS", "PASS")) == "PASS"
    assert reduce_verdict(o("PASS", "INCONCLUSIVE")) == "INCONCLUSIVE"
    assert reduce_verdict(o("INCONCLUSIVE", "FAIL", "PASS")) == "FAIL"
    assert reduce_verdict([]) == "INCONCLUSIVE"


def test_policy_checksum_changes_with_any_threshold_and_ignores_key_order():
    one = policy()
    other = policy([{"id": "min-pass", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 0.8}])
    assert policy_checksum(one) != policy_checksum(other) and policy_checksum(one) == policy_checksum(policy())


@pytest.mark.parametrize("mutation", [
    {"rules": []},
    {"rules": [{"id": "a", "type": "min_coverage", "metric": "exact-match", "threshold": 1.5}]},
    {"rules": [{"id": "a", "type": "min_coverage", "metric": "exact-match", "threshold": float("nan")}]},
    {"rules": [{"id": "a", "type": "min_coverage", "metric": "exact-match", "threshold": 0.5},
               {"id": "a", "type": "max_regressed_cases", "metric": "exact-match", "max": 0}]},
    {"rules": [{"id": "a", "type": "min_coverage", "metric": "schema-validity", "threshold": 0.5}]},
    {"rules": [{"id": "a", "type": "llm_decides", "metric": "exact-match"}]},
    {"rules": [{"id": "a", "type": "max_regressed_cases", "metric": "exact-match", "max": -1}]},
    {"rules": [{"id": "a", "type": "min_coverage", "metric": "exact-match", "threshold": 0.5, "surprise": 1}]},
    {"kind": "release"},
    {"kind": "fixture", "approved_by": "someone"},
    {"required_metrics": []},
    {"required_metrics": ["exact-match", "exact-match"]},
    {"version": 0},
    {"schema_version": "2"},
    {"unknown_field": 1},
])
def test_invalid_policies_are_rejected(mutation):
    with pytest.raises(ValidationError):
        policy(**mutation)


def test_release_policy_needs_a_named_approver():
    ok = policy(kind="release", approved_by="the-user")
    assert ok.kind == "release" and ok.approved_by == "the-user"


LEAN = [{"id": "pass-rate", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 0.75},
        {"id": "no-regress", "type": "max_regressed_cases", "metric": "exact-match", "max": 0},
        {"id": "critical", "type": "no_critical_regression"}]


def test_partial_candidate_cannot_pass_even_with_a_policy_without_coverage_rules():
    """Regression for a review finding: only the valid cases were scored, so a half-missing run passed."""
    candidate = evidence({"qa-a": "PASS", "qa-b": "MISSING", "qa-c": "MISSING", "qa-d": "MISSING"})
    candidate["job"]["completion"] = "PARTIAL"
    report = gate(candidate, policy(LEAN))
    assert report["verdict"] == "INCONCLUSIVE" and report["missing_evidence"]["candidate_completion"] == "PARTIAL"


def test_a_case_without_any_candidate_result_is_missing_evidence_not_ignored():
    candidate = evidence({"qa-b": "PASS", "qa-c": "PASS", "qa-d": "PASS"})  # the critical qa-a has no row at all
    report = gate(candidate, policy(LEAN))
    assert report["verdict"] == "INCONCLUSIVE"
    assert report["missing_evidence"]["metrics_with_cases_lacking_a_result"] == ["exact-match"]


def test_html_escapes_every_dynamic_value():
    from evalops.report_html import render
    report = gate(evidence(BASE))
    report["baseline"]["actor"] = "<script>alert(1)</script>"
    report["rules"][1]["actual"] = {"x": "<img src=x onerror=alert(1)>"}
    html = render(report)
    assert "<script>" not in html and "<img src=x" not in html and "&lt;script&gt;" in html
