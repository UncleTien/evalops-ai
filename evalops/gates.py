"""Versioned JSON gate policies and the deterministic gate reducer. Pure: evidence plus policy in, report out.

Verdict rule (ADR-03): any known violation gives FAIL. Otherwise any required input that is missing gives
INCONCLUSIVE. Otherwise PASS. An empty policy is invalid. No model or network is ever consulted.
"""

from decimal import Decimal
from typing import (
    Annotated,
    Any,
    Literal,
    cast,
)

from pydantic import Field, model_validator

from evalops.datasets import Contract, Key, digest
from evalops.evaluation import Metric
from evalops.regression import compare, compatibility

GATE_VERSION = "1"
EXIT_CODES = {"PASS": 0, "FAIL": 10, "INCONCLUSIVE": 20}
EXIT_ERROR = 30
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Axis = Literal["target", "prompt"]


class _Rule(Contract):
    id: Key


class MinQualityPassRate(_Rule):
    type: Literal["min_quality_pass_rate"]
    metric: Metric
    threshold: Unit


class MaxRegressedCases(_Rule):
    type: Literal["max_regressed_cases"]
    metric: Metric
    max: int = Field(ge=0, le=100_000)


class MaxRegressionRate(_Rule):
    type: Literal["max_regression_rate"]
    metric: Metric
    max: Unit


class MaxScoreDrop(_Rule):
    type: Literal["max_score_drop"]
    metric: Metric
    max_drop: Unit


class MinCoverage(_Rule):
    type: Literal["min_coverage"]
    metric: Metric
    threshold: Unit


class MaxCoverageDrop(_Rule):
    type: Literal["max_coverage_drop"]
    metric: Metric
    max_drop: Unit


class NoCriticalRegression(_Rule):
    type: Literal["no_critical_regression"]
    metric: Metric | Literal["*"] = "*"
    include_operational: bool = True


class MaxErrorRate(_Rule):
    type: Literal["max_error_rate"]
    metric: Metric
    error: Literal["target", "evaluator", "missing", "any"]
    threshold: Unit


class MaxSimulatedCost(_Rule):
    type: Literal["max_simulated_cost_micro"]
    max: int = Field(ge=0, le=10_000_000_000)


Rule = Annotated[
    MinQualityPassRate | MaxRegressedCases | MaxRegressionRate | MaxScoreDrop | MinCoverage | MaxCoverageDrop
    | NoCriticalRegression | MaxErrorRate | MaxSimulatedCost, Field(discriminator="type")]


class Compatibility(Contract):
    allowed_changed_axes: list[Axis] = Field(default_factory=list, max_length=2)


class GatePolicy(Contract):
    schema_version: Literal["1"] = "1"
    policy_key: Key
    version: int = Field(ge=1, le=10_000)
    kind: Literal["fixture", "release"]
    description: str = Field(min_length=1, max_length=500)
    approved_by: str | None = Field(default=None, min_length=1, max_length=120)
    required_metrics: list[Metric] = Field(min_length=1, max_length=4)
    compatibility: Compatibility = Field(default_factory=Compatibility)
    rules: list[Rule] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_policy(self) -> "GatePolicy":
        ids = [rule.id for rule in self.rules]
        if len(set(ids)) != len(ids):
            raise ValueError("Rule ids must be unique")
        if len(set(self.required_metrics)) != len(self.required_metrics):
            raise ValueError("Required metrics must be unique")
        for rule in self.rules:
            metric = getattr(rule, "metric", None)
            if metric not in (None, "*") and metric not in self.required_metrics:
                raise ValueError(f"Rule {rule.id} uses a metric that is not required by the policy")
        if self.kind == "release" and not self.approved_by:
            raise ValueError("A release policy needs the name of the user who approved its thresholds")
        if self.kind == "fixture" and self.approved_by:
            raise ValueError("A fixture policy is test data and cannot carry a release approval")
        return self


def policy_checksum(policy: GatePolicy) -> str:
    return digest(policy.model_dump(mode="json"))


def _d(value: float | None) -> Decimal | None:
    """Exact decimal view of a float rounded to 12 places, so boundary comparisons do not depend on binary error."""
    return None if value is None else Decimal(repr(round(value, 12)))


def _out(rule, status: str, reason: str, expected: dict, actual: dict) -> dict:
    return {"rule_id": rule.id, "type": rule.type, "metric": getattr(rule, "metric", None), "status": status,
            "reason_code": reason, "expected": expected, "actual": actual}


def _unavailable(rule, reason: str, expected: dict, actual: dict | None = None) -> dict:
    return _out(rule, "INCONCLUSIVE", reason, expected, actual or {})


def _check(rule, comparison: dict, candidate: dict) -> dict:
    if rule.type == "max_simulated_cost_micro":
        cost = candidate["cost"]
        spent = cost["simulated_spent_micro"]
        expected = {"max_simulated_cost_micro": rule.max}
        actual = {"simulated_spent_micro": spent, "unreconciled_holds": cost["unreconciled_holds"],
                  "held_unknown_micro": cost["held_unknown_micro"]}
        if spent > rule.max:
            return _out(rule, "FAIL", "above_maximum", expected, actual)  # known violation wins over unknown cost
        if cost["unreconciled_holds"] or cost["actual_billed_micro"] is None:
            return _out(rule, "INCONCLUSIVE", "cost_unknown", expected, actual)
        return _out(rule, "PASS", "within_threshold", expected, actual)
    if rule.type == "no_critical_regression":
        metrics = list(comparison["metrics"]) if rule.metric == "*" else [rule.metric]
        regressed, operational, missing = [], [], []
        for name in metrics:
            data = comparison["metrics"].get(name)
            if data is None or not data["comparable"]:
                missing.append(name)
                continue
            regressed += [f"{name}:{cid}" for cid in data["critical"]["regressed"]]
            operational += [f"{name}:{cid}" for cid in data["critical"]["operational"]]
        expected = {"critical_regressions": 0, "include_operational": rule.include_operational}
        actual = {"critical_regressed": regressed, "critical_operational": operational, "metrics_not_comparable": missing}
        if regressed or (rule.include_operational and operational):
            return _out(rule, "FAIL", "critical_regression", expected, actual)
        if missing:
            return _out(rule, "INCONCLUSIVE", "metric_not_run", expected, actual)
        return _out(rule, "PASS", "no_critical_regression", expected, actual)

    data = comparison["metrics"][rule.metric]
    if not data["comparable"]:
        return _unavailable(rule, "metric_not_run", {"metric": rule.metric},
                            {"run_in_candidate": data["run_in_candidate"], "run_in_baseline": data["run_in_baseline"]})
    cand, base = data["candidate"], data["baseline"]

    def ordered(actual_value, threshold, expected, actual, *, minimum: bool) -> dict:
        if actual_value is None:
            return _unavailable(rule, "evidence_unavailable", expected, actual)
        value = cast(Decimal, _d(actual_value))
        ok = value >= Decimal(repr(threshold)) if minimum else value <= Decimal(repr(threshold))
        return _out(rule, "PASS" if ok else "FAIL", "within_threshold" if ok else ("below_minimum" if minimum else "above_maximum"),
                    expected, actual)

    if rule.type == "min_quality_pass_rate":
        return ordered(cand["quality_pass_rate"], rule.threshold, {"min_quality_pass_rate": rule.threshold},
                       {"quality_pass_rate": cand["quality_pass_rate"], "valid": cand["valid"]}, minimum=True)
    if rule.type == "min_coverage":
        return ordered(cand["coverage"], rule.threshold, {"min_coverage": rule.threshold},
                       {"coverage": cand["coverage"], "valid": cand["valid"], "eligible": cand["eligible"]}, minimum=True)
    if rule.type == "max_regressed_cases":
        regressed = data["counts"]["regressed"]
        ok = regressed <= rule.max
        return _out(rule, "PASS" if ok else "FAIL", "within_threshold" if ok else "above_maximum",
                    {"max_regressed_cases": rule.max},
                    {"regressed_cases": regressed, "case_ids": data["case_ids"]["regressed"]})
    if rule.type == "max_regression_rate":
        n = data["n_valid_pairs"]
        rate = data["counts"]["regressed"] / n if n else None
        return ordered(rate, rule.max, {"max_regression_rate": rule.max},
                       {"regression_rate": rate, "regressed": data["counts"]["regressed"], "valid_pairs": n}, minimum=False)
    if rule.type == "max_score_drop":
        drop = base["mean"] - cand["mean"] if base["mean"] is not None and cand["mean"] is not None else None
        return ordered(drop, rule.max_drop, {"max_score_drop": rule.max_drop},
                       {"score_drop": drop, "baseline_mean": base["mean"], "candidate_mean": cand["mean"]}, minimum=False)
    if rule.type == "max_coverage_drop":
        drop = base["coverage"] - cand["coverage"] if base["coverage"] is not None and cand["coverage"] is not None else None
        return ordered(drop, rule.max_drop, {"max_coverage_drop": rule.max_drop},
                       {"coverage_drop": drop, "baseline_coverage": base["coverage"],
                        "candidate_coverage": cand["coverage"]}, minimum=False)
    if rule.type == "max_error_rate":
        counts, eligible = cand["counts"], cand["eligible"]
        names = {"target": ["TARGET_ERROR"], "evaluator": ["EVALUATOR_ERROR"], "missing": ["MISSING"],
                 "any": ["TARGET_ERROR", "EVALUATOR_ERROR", "MISSING"]}[rule.error]
        errors = sum(counts.get(name, 0) for name in names)
        rate = errors / eligible if eligible else None
        return ordered(rate, rule.threshold, {"max_error_rate": rule.threshold, "error": rule.error},
                       {"error_rate": rate, "errors": errors, "eligible": eligible}, minimum=False)
    raise AssertionError(rule.type)  # pragma: no cover


def _required_evidence(policy: GatePolicy, comparison: dict, candidate: dict) -> dict:
    missing = [m for m in policy.required_metrics if not comparison["metrics"][m]["comparable"]]
    unavailable = [m for m in policy.required_metrics if comparison["metrics"][m]["comparable"]
                   and not comparison["metrics"][m]["candidate"]["eligible"]]
    unmatched = [m for m in policy.required_metrics if comparison["metrics"][m]["comparable"]
                 and comparison["metrics"][m]["counts"]["unmatched"]]
    state, completion = candidate["job"]["state"], candidate["job"]["completion"]
    # A budget-exhausted run is COMPLETED but PARTIAL: its unfunded cases are not evidence, whatever the other rules say.
    problems = {"metrics_not_run": missing, "metrics_without_eligible_cases": unavailable,
                "metrics_with_cases_lacking_a_result": unmatched,
                "candidate_job_state": None if state == "COMPLETED" else state,
                "candidate_completion": None if completion == "COMPLETE" else completion}
    ok = not missing and not unavailable and not unmatched and state == "COMPLETED" and completion == "COMPLETE"
    return {"rule_id": "required-evidence", "type": "required_evidence", "metric": None,
            "status": "PASS" if ok else "INCONCLUSIVE", "reason_code": "evidence_present" if ok else "evidence_missing",
            "expected": {"required_metrics": policy.required_metrics, "candidate_job_state": "COMPLETED",
                         "candidate_completion": "COMPLETE"},
            "actual": problems}


def reduce_verdict(outcomes: list[dict]) -> str:
    statuses = {o["status"] for o in outcomes}
    if "FAIL" in statuses:
        return "FAIL"
    return "INCONCLUSIVE" if "INCONCLUSIVE" in statuses or not outcomes else "PASS"


def evaluate_gate(baseline: dict, candidate: dict, policy: GatePolicy, *, baseline_meta: dict) -> dict:
    """Pure. Raises ValueError only for policy/evidence mismatches that make a verdict meaningless."""
    compat = compatibility(baseline, candidate, list(policy.compatibility.allowed_changed_axes))
    base_metrics = set(baseline["scoring"]["metrics"])
    if not set(policy.required_metrics) <= base_metrics:
        raise ValueError("policy_requires_metrics_missing_from_baseline")
    base = {"policy_checksum": policy_checksum(policy), "policy": {
        "policy_key": policy.policy_key, "version": policy.version, "kind": policy.kind,
        "approved_by": policy.approved_by}}
    report: dict[str, Any] = {
        "gate_version": GATE_VERSION, "baseline": baseline_meta, "candidate": {
            "experiment_id": candidate["experiment_id"], "manifest_checksum": candidate["manifest_checksum"],
            "evidence_digest": candidate["evidence_digest"], "job": candidate["job"],
            "evidence_class": candidate["evidence_class"]},
        **base, "compatibility": compat,
    }
    if not compat["compatible"]:
        report.update(verdict=None, rejected=True, exit_code=EXIT_ERROR, rules=[], comparison=None, reasons=[
            f"incompatible:{name}" for name in compat["failed_checks"]])
        return report
    metrics = list(dict.fromkeys(policy.required_metrics + [m for m in baseline["scoring"]["metrics"]]))
    comparison = compare(baseline, candidate, metrics)
    outcomes = [_required_evidence(policy, comparison, candidate)]
    outcomes += [_check(rule, comparison, candidate) for rule in policy.rules]
    overrun = candidate["cost"].get("overrun_micro") or 0
    if overrun:  # ADR-14: an unresolved provider overrun can block a PASS but never hides a FAIL
        outcomes.append({"rule_id": "budget-integrity", "type": "budget_integrity", "metric": None,
                         "status": "INCONCLUSIVE", "reason_code": "budget_overrun_recorded",
                         "expected": {"overrun_micro": 0},
                         "actual": {"overrun_micro": overrun, "liability_micro": candidate["cost"].get("liability_micro"),
                                    "budget_breach": candidate["cost"].get("budget_breach")}})
    verdict = reduce_verdict(outcomes)
    release_blockers = []
    if verdict != "PASS":
        release_blockers.append(f"verdict_{verdict.lower()}")
    if policy.kind != "release":
        release_blockers.append("fixture_policy_not_user_approved")
    if baseline_meta["purpose"] != "release-baseline":
        release_blockers.append("baseline_is_test_fixture_setup")
    if candidate["evidence_class"] == "mock-simulated":
        release_blockers.append("mock_evidence_is_not_model_quality")
    if candidate["mode"] in ("http", "llm"):
        release_blockers.append(f"{candidate['mode']}_evidence_not_release_eligible")
    report.update(
        verdict=verdict, rejected=False, exit_code=EXIT_CODES[verdict], rules=outcomes, comparison=comparison,
        release_eligible=not release_blockers, release_blockers=release_blockers,
        reasons=[f"{o['rule_id']}:{o['reason_code']}" for o in outcomes if o["status"] != "PASS"] or ["all_rules_passed"],
        missing_evidence=outcomes[0]["actual"] if outcomes[0]["status"] != "PASS" else {},
    )
    return report


def report_digest(report: dict) -> str:
    return digest(report)
