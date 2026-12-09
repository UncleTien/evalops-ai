"""Deterministic evaluation of already-captured evidence. No target execution."""

from statistics import fmean
from typing import (
    Any,
    Literal,
    cast,
)

from pydantic import Field, JsonValue

from evalops.datasets import (
    MAX_CONTENT_BYTES,
    MISSING,
    AnswerKey,
    Case,
    Contract,
    ExtractionKey,
    at_pointer,
    inline_schema_validator,
    normalize,
    parse_json,
)

Metric = Literal["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
Status = Literal["PASS", "FAIL", "MISSING", "TARGET_ERROR", "EVALUATOR_ERROR", "N/A"]
VERSION = "1"
METRIC_TASK = {
    "exact-match": "qa", "normalized-exact-match": "qa",
    "schema-validity": "extraction", "field-accuracy": "extraction",
}


class Evidence(Contract):
    status: Literal["OBSERVED", "MISSING", "TARGET_ERROR", "EVALUATOR_ERROR"] = "OBSERVED"
    output: str | None = Field(default=None, max_length=MAX_CONTENT_BYTES)


class Result(Contract):
    suite: Literal["engine-verification"] = "engine-verification"
    case_id: str
    metric: Metric
    version: Literal["1"] = "1"
    status: Status
    score: float | None = None
    numerator: int | None = None
    denominator: int
    reason: str
    failed_paths: list[str] = Field(default_factory=list)


class Aggregate(Contract):
    suite: Literal["engine-verification"] = "engine-verification"
    metric: Metric
    version: Literal["1"] = "1"
    planned: int
    eligible: int
    valid: int
    mean: float | None
    quality_pass_rate: float | None
    coverage: float | None
    counts: dict[Status, int]


def _equal(left: JsonValue | object, right: JsonValue | object) -> bool:
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_equal(a, b) for a, b in zip(left, right, strict=True))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_equal(value, right[key]) for key, value in left.items())
    return left == right


def evaluate(metric: Metric, case: Case, evidence: Evidence) -> Result:
    if metric not in METRIC_TASK:
        raise ValueError("Unknown metric")
    identity: dict[str, Any] = {"case_id": case.id, "metric": metric}
    if case.task_type != METRIC_TASK[metric]:
        return Result(**identity, status="N/A", denominator=0, reason="inapplicable")
    expected = case.expected
    if (case.task_type == "qa" and not isinstance(expected, AnswerKey)) or (
        case.task_type == "extraction" and not isinstance(expected, ExtractionKey)
    ):
        return Result(**identity, status="EVALUATOR_ERROR", denominator=0, reason="invalid_reference")
    key = cast(Any, expected)  # the check above matched the key type to the task, and the metric to the task
    denominator = len(key.paths) if metric == "field-accuracy" else 1
    if evidence.status != "OBSERVED" or evidence.output is None:
        status = evidence.status if evidence.status != "OBSERVED" else "MISSING"
        return Result(**identity, status=status, denominator=denominator, reason=status.lower())
    output = evidence.output
    failed_paths = []
    reason = "scored"
    if metric == "exact-match":
        numerator = int(output in key.answers)
    elif metric == "normalized-exact-match":
        numerator = int(any(normalize(output) == normalize(alias) for alias in key.answers))
    else:
        try:
            parsed = parse_json(output)
        except ValueError:
            if metric == "field-accuracy":
                return Result(**identity, status="MISSING", denominator=denominator, reason="invalid_json")
            parsed = cast(Any, MISSING)
            reason = "invalid_json"
        if metric == "schema-validity":
            numerator = int(parsed is not MISSING and inline_schema_validator(key.schema_document).is_valid(parsed))
            if parsed is not MISSING and not numerator:
                reason = "schema_violation"
        else:
            failed_paths = [
                path for path in key.paths
                if not _equal(at_pointer(key.value, path), at_pointer(parsed, path))
            ]
            numerator = denominator - len(failed_paths)
    return Result(
        **identity, status="PASS" if numerator == denominator else "FAIL",
        score=numerator / denominator, numerator=numerator, denominator=denominator,
        reason=reason, failed_paths=failed_paths,
    )


def aggregate(metric: Metric, results: list[Result]) -> Aggregate:
    counts: dict[Status, int] = {}
    seen = set()
    for result in results:
        if result.metric != metric or result.version != VERSION or result.case_id in seen:
            raise ValueError("Aggregation requires one result per case and matching metric/version")
        seen.add(result.case_id)
        counts[result.status] = counts.get(result.status, 0) + 1
    scores = [cast(float, result.score) for result in results if result.status in ("PASS", "FAIL")]
    eligible = len(results) - counts.get("N/A", 0)
    valid = len(scores)
    return Aggregate(
        metric=metric, planned=len(results), eligible=eligible, valid=valid,
        mean=fmean(scores) if valid else None,
        quality_pass_rate=counts.get("PASS", 0) / valid if valid else None,
        coverage=valid / eligible if eligible else None, counts=counts,
    )
