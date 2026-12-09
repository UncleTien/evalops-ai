"""Pure comparability checks and case-level paired comparison over immutable evidence snapshots.

No database, no clock, no randomness. The same two snapshots always give the same comparison. Per-metric
aggregates reuse the T01 `aggregate`. Statistics beyond counts and deltas (T07) are out of scope.
"""

from typing import cast

from evalops.evaluation import (
    Metric,
    Result,
    aggregate,
)

EVIDENCE_VERSION = "1"
VALID = ("PASS", "FAIL")
OPERATIONAL = ("TARGET_ERROR", "EVALUATOR_ERROR", "MISSING")

# Must be identical for a comparison to mean anything. Differences make the pair incomparable.
CONTROLLED = {
    "evidence_version": lambda e: e["evidence_version"],
    "suite": lambda e: e["suite"],
    "evidence_class": lambda e: e["evidence_class"],
    "target_mode": lambda e: e["mode"],
    "dataset_identity": lambda e: [e["dataset"]["dataset_key"], e["dataset"]["checksum"]],
    "case_set": lambda e: [[c["case_id"], c["content_digest"]] for c in e["cases"]],
    "scoring_spec_version": lambda e: e["scoring"]["spec_version"],
    "evaluator_version": lambda e: e["scoring"]["evaluator_version"],
    "repeats": lambda e: e["controls"]["repeats"],
    "max_input_tokens": lambda e: e["controls"]["max_input_tokens"],
    "max_output_tokens": lambda e: e["controls"]["max_output_tokens"],
}
# Declared treatment axes. They may differ only when the policy lists them as allowed.
AXES = {
    "target": lambda e: e["axes"]["target"],
    "prompt": lambda e: e["axes"]["prompt"],
}
# Operational settings. Differences are reported, never blocking.
INFORMATIONAL = ("max_attempts", "attempt_timeout_ms", "concurrency", "lease_ttl_seconds", "cap_micro",
                 "price_table_digest")


def compatibility(base: dict, cand: dict, allowed_axes: list[str]) -> dict:
    checks = []
    for name, getter in CONTROLLED.items():
        expected, actual = getter(base), getter(cand)
        checks.append({"id": name, "kind": "controlled", "ok": expected == actual,
                       "expected": expected if name != "case_set" else f"{len(expected)} cases",
                       "actual": actual if name != "case_set" else f"{len(actual)} cases"})
    checks.append({"id": "single_repeat", "kind": "controlled", "ok": base["controls"]["repeats"] == 1,
                   "expected": 1, "actual": base["controls"]["repeats"]})
    changed = []
    for name, getter in AXES.items():
        same = getter(base) == getter(cand)
        if not same:
            changed.append(name)
        checks.append({"id": f"axis_{name}", "kind": "axis", "ok": same or name in allowed_axes,
                       "expected": "unchanged" if name not in allowed_axes else "may change",
                       "actual": "unchanged" if same else "changed"})
    informational = [
        {"id": key, "baseline": base["operational"][key], "candidate": cand["operational"][key]}
        for key in INFORMATIONAL if base["operational"][key] != cand["operational"][key]
    ]
    failed = [check["id"] for check in checks if not check["ok"]]
    return {"compatible": not failed, "failed_checks": failed, "checks": checks,
            "changed_axes": changed, "informational_differences": informational}


def _results(evidence: dict, metric: str) -> dict[str, dict]:
    return {r["case_id"]: r for r in evidence["results"] if r["metric"] == metric}


def _aggregate(evidence: dict, metric: str) -> dict | None:
    rows = [r for r in evidence["results"] if r["metric"] == metric]
    if not rows:
        return None
    parsed = [Result.model_validate({k: v for k, v in r.items() if k not in ("repeat_index", "item_state")})
              for r in rows]
    return aggregate(cast(Metric, metric), parsed).model_dump(mode="json")


def _classify(b: dict, c: dict) -> str:
    bs, cs = b["status"], c["status"]
    if bs == "N/A" and cs == "N/A":
        return "not_applicable"
    if bs in VALID and cs in VALID:
        if bs == "PASS" and cs == "FAIL":
            return "regressed"
        if bs == "FAIL" and cs == "PASS":
            return "recovered"
        return "still_pass" if bs == "PASS" else "still_fail"
    if bs in VALID and cs in OPERATIONAL:
        return "operational_regression"
    return "incomparable"  # baseline evidence is not a valid measurement


def compare_metric(base: dict, cand: dict, metric: str) -> dict:
    if not any(r["metric"] == metric for r in cand["results"]) or not any(r["metric"] == metric for r in base["results"]):
        return {"metric": metric, "run_in_candidate": any(r["metric"] == metric for r in cand["results"]),
                "run_in_baseline": any(r["metric"] == metric for r in base["results"]), "comparable": False}
    critical = {c["case_id"] for c in base["cases"] if c["critical"]}
    b_rows, c_rows = _results(base, metric), _results(cand, metric)
    pairs, counts = [], {k: 0 for k in ("regressed", "recovered", "still_pass", "still_fail", "operational_regression",
                                        "incomparable", "not_applicable", "score_improved", "score_worsened",
                                        "unmatched")}
    for case in base["cases"]:
        cid = case["case_id"]
        if cid not in b_rows or cid not in c_rows:
            counts["unmatched"] += 1
            pairs.append({"case_id": cid, "critical": cid in critical, "classification": "unmatched"})
            continue
        b, c = b_rows[cid], c_rows[cid]
        kind = _classify(b, c)
        counts[kind] += 1
        delta = None
        if b["status"] in VALID and c["status"] in VALID and b["score"] is not None and c["score"] is not None:
            delta = round(c["score"] - b["score"], 12)
            if kind in ("still_pass", "still_fail"):
                counts["score_improved"] += delta > 0
                counts["score_worsened"] += delta < 0
        pairs.append({"case_id": cid, "critical": cid in critical, "classification": kind,
                      "baseline_status": b["status"], "candidate_status": c["status"],
                      "baseline_score": b["score"], "candidate_score": c["score"], "score_delta": delta,
                      "candidate_reason": c["reason"]})
    eligible = [p for p in pairs if p["classification"] not in ("not_applicable", "unmatched")]
    valid_pairs = [p for p in eligible if p["classification"] in ("regressed", "recovered", "still_pass", "still_fail")]
    n = len(valid_pairs)
    # Both sides ran this metric, so neither aggregate is empty.
    b_agg, c_agg = cast(dict, _aggregate(base, metric)), cast(dict, _aggregate(cand, metric))
    paired_delta = (counts["recovered"] - counts["regressed"]) / n if n else None
    return {
        "metric": metric, "run_in_candidate": True, "run_in_baseline": True, "comparable": True,
        "baseline": b_agg, "candidate": c_agg, "counts": counts, "n_valid_pairs": n, "eligible_pairs": len(eligible),
        "pair_coverage": n / len(eligible) if eligible else None, "paired_delta": paired_delta,
        "mean_delta": (c_agg["mean"] - b_agg["mean"]) if b_agg["mean"] is not None and c_agg["mean"] is not None else None,
        "coverage": {"baseline": b_agg["coverage"], "candidate": c_agg["coverage"],
                     "change": (c_agg["coverage"] - b_agg["coverage"])
                     if b_agg["coverage"] is not None and c_agg["coverage"] is not None else None},
        "case_ids": {k: [p["case_id"] for p in pairs if p["classification"] == k] for k in (
            "regressed", "recovered", "still_fail", "operational_regression", "incomparable")},
        "critical": {
            "regressed": [p["case_id"] for p in pairs if p["critical"] and p["classification"] == "regressed"],
            "operational": [p["case_id"] for p in pairs if p["critical"] and p["classification"] == "operational_regression"],
            "persistent_failures": [p["case_id"] for p in pairs if p["critical"] and p["classification"] == "still_fail"],
        },
        "pairs": pairs,
    }


def compare(base: dict, cand: dict, metrics: list[str]) -> dict:
    return {"metrics": {m: compare_metric(base, cand, m) for m in metrics}}
