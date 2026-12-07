import json
from pathlib import Path

import pytest

from evalops.datasets import Case
from evalops.evaluation import Evidence, aggregate, evaluate

FIXTURES = Path(__file__).parent / "fixtures"
CASES = {row["id"]: row for row in json.loads((FIXTURES / "cases.json").read_text())}
ORACLE = json.loads((FIXTURES / "oracle.json").read_text())


@pytest.mark.parametrize("case_id,metric,output,status,score,denominator", ORACLE)
def test_hand_calculated_oracle(case_id, metric, output, status, score, denominator):
    case = Case.model_validate(CASES[case_id])
    result = evaluate(metric, case, Evidence(output=output))
    assert (result.status, result.score, result.denominator) == (status, score, denominator)
    assert result.metric == metric and result.version == "1"


def test_aggregation_separates_valid_missing_errors_and_na():
    qa = Case.model_validate(CASES["qa-city"])
    extraction = Case.model_validate(CASES["extract-order"])
    results = [
        evaluate("exact-match", qa, Evidence(output="Hà Nội")),
        evaluate("exact-match", qa.model_copy(update={"id": "wrong"}), Evidence(output="Paris")),
        evaluate("exact-match", qa.model_copy(update={"id": "missing"}), Evidence()),
        evaluate("exact-match", qa.model_copy(update={"id": "error"}), Evidence(status="TARGET_ERROR")),
        evaluate("exact-match", extraction, Evidence(output="{}")),
    ]
    report = aggregate("exact-match", results)
    assert (report.mean, report.quality_pass_rate, report.coverage) == (0.5, 0.5, 0.5)
    assert (report.planned, report.eligible, report.valid) == (5, 4, 2)
    assert report.counts == {"PASS": 1, "FAIL": 1, "MISSING": 1, "TARGET_ERROR": 1, "N/A": 1}
    assert aggregate("exact-match", []).coverage is None


def test_invalid_reference_is_evaluator_error_and_not_in_mean():
    case = Case.model_construct(id="broken", task_type="qa", expected=[])
    result = evaluate("exact-match", case, Evidence(output="text"))
    report = aggregate("exact-match", [result])
    assert result.status == "EVALUATOR_ERROR"
    assert report.mean is None and report.coverage == 0


def test_field_aggregate_is_case_macro():
    extraction = Case.model_validate(CASES["extract-order"])
    first = evaluate("field-accuracy", extraction, Evidence(output='{"quantity":0,"note":null}'))
    second_row = {**CASES["extract-order"], "id": "second", "expected": {**CASES["extract-order"]["expected"], "paths": ["/quantity"]}}
    second = evaluate("field-accuracy", Case.model_validate(second_row), Evidence(output='{"quantity":1}'))
    assert aggregate("field-accuracy", [first, second]).mean == 0.75


def test_explicit_empty_answer_remains_a_valid_reference():
    case = Case.model_validate({**CASES["qa-city"], "expected": {"answers": [""]}})
    assert evaluate("exact-match", case, Evidence(output="")).score == 1
    assert evaluate("exact-match", case, Evidence()).status == "MISSING"


def test_normalized_match_respects_canonical_equivalence_before_casefold():
    case = Case.model_validate({**CASES["qa-city"], "expected": {"answers": ["\u03b1\u0345\u0301"]}})
    equivalent = "\u03b1\u0301\u0345"
    assert evaluate("normalized-exact-match", case, Evidence(output=equivalent)).score == 1


@pytest.mark.parametrize("number, expected", [
    ("0.3", ("PASS", 1, 1)),
    ("0.05", ("FAIL", 0, 1)),
])
def test_schema_decimal_multiple_of_with_nested_dialect(number, expected):
    row = CASES["extract-order"]
    spec = {
        "value": {"amount": 0.2},
        "schema": {"type": "object", "properties": {"amount": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "number", "multipleOf": 0.1,
        }}},
        "paths": ["/amount"],
    }
    case = Case.model_validate({**row, "expected": spec})
    score = evaluate("schema-validity", case, Evidence(output='{"amount":' + number + '}'))
    assert (score.status, score.numerator, score.denominator) == expected


@pytest.mark.parametrize("output,correct", [
    ('{"details":{"labels":[1.0,true],"a/b":null}}', 2),
    ('{"details":{"a/b":null,"labels":[true,1]}}', 1),
    ('{"details":{"labels":[1,true]}}', 1),
    ('{"details":{"labels":[1,true],"a/b":""}}', 1),
])
def test_nested_order_type_and_pointer_oracle(output, correct):
    spec = {
        "value": {"details": {"labels": [1, True], "a/b": None}},
        "schema": {"type": "object"},
        "paths": ["/details/labels", "/details/a~1b"],
    }
    case = Case.model_validate({**CASES["extract-order"], "expected": spec})
    result = evaluate("field-accuracy", case, Evidence(output=output))
    assert (result.numerator, result.denominator, result.score) == (correct, 2, correct / 2)


def test_invalid_json_has_different_schema_and_field_coverage():
    case = Case.model_validate(CASES["extract-order"])
    evidence = Evidence(output="{broken")
    schema = evaluate("schema-validity", case, evidence)
    fields = evaluate("field-accuracy", case, evidence)
    assert (schema.status, schema.numerator, schema.denominator, schema.score) == ("FAIL", 0, 1, 0)
    assert (fields.status, fields.numerator, fields.denominator, fields.score, fields.reason) == (
        "MISSING", None, 2, None, "invalid_json",
    )
    assert aggregate("schema-validity", [schema]).coverage == 1
    report = aggregate("field-accuracy", [fields])
    assert (report.eligible, report.valid, report.coverage, report.mean) == (1, 0, 0, None)


def test_all_na_cohort_and_mixed_evaluator_error():
    qa = Case.model_validate(CASES["qa-city"])
    extraction = Case.model_validate(CASES["extract-order"])
    na = evaluate("schema-validity", qa, Evidence())
    assert (na.status, na.denominator) == ("N/A", 0)
    empty = aggregate("schema-validity", [na])
    assert (empty.eligible, empty.valid, empty.coverage, empty.mean, empty.quality_pass_rate) == (0, 0, None, None, None)
    valid = evaluate("schema-validity", extraction, Evidence(output='{"quantity":1,"note":null}'))
    error = evaluate(
        "schema-validity", extraction.model_copy(update={"id": "other"}), Evidence(status="EVALUATOR_ERROR"),
    )
    mixed = aggregate("schema-validity", [na, valid, error])
    assert (mixed.planned, mixed.eligible, mixed.valid, mixed.coverage, mixed.mean) == (3, 2, 1, 0.5, 1)
    assert mixed.counts == {"N/A": 1, "PASS": 1, "EVALUATOR_ERROR": 1}
