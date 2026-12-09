"""T09 versioned attribution rules. Pure: evidence in, an attribution or an explicit abstention out.

An attribution names the earliest pipeline stage whose recorded evidence shows a problem. It is an observation from
the application's own trace, not proof of cause. Missing, partial or contradictory evidence gives an abstention.
"""

RULES_VERSION = "diag-v2"  # v2: evidence lists every record of a stage, not the last one
STAGES = ("retrieval", "context", "generation", "tool", "parser")
REQUIRED = ("retrieval", "context", "generation", "parser")  # tool is optional: not every request calls one
PROBLEM = ("empty", "error", "missed_evidence", "dropped_evidence")


def black_box(item_state: str, results: list[dict]) -> str:
    """What can be said from input, output and scores alone."""
    statuses = {r["status"] for r in results if r["status"] != "N/A"}
    if item_state in ("AMBIGUOUS", "CANCELLED", "BUDGET_BLOCKED", "PENDING"):
        return "not_observed"
    if "TARGET_ERROR" in statuses:
        return "target_error"
    if "FAIL" in statuses:
        return "wrong_output"
    return "no_failure" if statuses == {"PASS"} else "unscored"


def attribute(records: list[dict], *, outcome: str) -> dict:
    """`records` are validated stage records of one attempt. Returns stage attribution or abstention with a reason."""
    if outcome in ("no_failure", "not_observed", "unscored"):
        return {"status": "not_applicable", "stage": None, "reason": outcome, "evidence": []}
    by_stage: dict[str, set[str]] = {}
    pointers: dict[str, set[str]] = {}
    for record in records:
        by_stage.setdefault(record["stage"], set()).add(record["status"])
        pointers.setdefault(record["stage"], set()).add(record["evidence_pointer"])
    every = sorted(set().union(*pointers.values()))
    if not by_stage:
        return {"status": "abstain", "stage": None, "reason": "no_trace_evidence", "evidence": []}
    if any(len(statuses) > 1 for statuses in by_stage.values()):
        return {"status": "abstain", "stage": None, "reason": "conflicting_evidence", "evidence": every}
    status = {stage: next(iter(values)) for stage, values in by_stage.items()}
    for stage in STAGES:
        if status.get(stage) in PROBLEM:
            missing_before = [s for s in REQUIRED if STAGES.index(s) < STAGES.index(stage) and s not in status]
            if missing_before:
                return {"status": "abstain", "stage": None, "reason": "earlier_stage_unobserved", "evidence": sorted(pointers[stage])}
            return {"status": "attributed", "stage": stage, "reason": status[stage], "evidence": sorted(pointers[stage])}
    if any(stage not in status for stage in REQUIRED):
        return {"status": "abstain", "stage": None, "reason": "partial_trace", "evidence": every}
    # Every stage reports success although the output is wrong: the generation is the observed point of failure only if
    # the application states that it had the needed evidence in context.
    if outcome == "wrong_output" and status["context"] == "ok":
        return {"status": "attributed", "stage": "generation", "reason": "wrong_output_despite_context",
                "evidence": sorted(pointers["generation"])}
    return {"status": "abstain", "stage": None, "reason": "no_stage_explains_the_outcome", "evidence": every}


def score_against_labels(attributions: dict[str, dict], labels: dict[str, str]) -> dict:
    """Compare with known injected faults. Labels are never an input to the rules."""
    labelled = {case_id: label for case_id, label in labels.items() if case_id in attributions}
    made = {case_id: a for case_id, a in attributions.items() if a["status"] == "attributed"}
    verified = {case_id: a for case_id, a in made.items() if case_id in labelled}
    correct = sum(1 for case_id, a in verified.items() if a["stage"] == labelled[case_id])
    applicable = {case_id for case_id, a in attributions.items() if a["status"] != "not_applicable"}
    return {
        "applicable": len(applicable), "attributed": len(made), "abstained": len(applicable) - len(made),
        "diagnostic_coverage": len(made) / len(applicable) if applicable else None,
        "verified_attributions": len(verified), "correct": correct,
        "attribution_precision": correct / len(verified) if verified else None,
        "wrong": sorted(case_id for case_id, a in verified.items() if a["stage"] != labelled[case_id]),
    }
