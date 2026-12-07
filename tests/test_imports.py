import csv
import io
import json
from pathlib import Path

import pytest

from evalops.datasets import DatasetImport, prepare_import

CASES = json.loads((Path(__file__).parent / "fixtures/cases.json").read_text())


def request_for(content, format="json", **changes):
    return DatasetImport(
        dataset_key="engine-fixture", title="Controlled fixture",
        format=format, content=content, **changes,
    )


def test_all_formats_and_case_order_produce_same_manifest():
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["id", "task_type", "input", "split", "source_family", "expected", "metadata"])
    writer.writeheader()
    for row in CASES:
        writer.writerow({**row, "expected": json.dumps(row["expected"]), "metadata": json.dumps(row["metadata"])})
    inputs = [
        request_for(json.dumps(CASES)),
        request_for("\n".join(json.dumps(row, sort_keys=True) for row in reversed(CASES)), "jsonl"),
        request_for(buf.getvalue(), "csv"),
    ]
    results = [prepare_import(item) for item in inputs]
    assert all(not result.errors for result in results)
    assert results[0].manifest == results[1].manifest == results[2].manifest
    assert results[0].checksum == results[1].checksum == results[2].checksum
    assert len(results[0].checksum) == 64


@pytest.mark.parametrize("rows,code", [
    ([], "empty_dataset"),
    ([{"id": "missing"}], "invalid_case"),
    ([{**CASES[0], "id": ""}], "invalid_case"),
    ([{**CASES[0], "task_type": "unrecognized"}], "invalid_case"),
    ([{**CASES[0], "expected": {"answers": []}}], "invalid_case"),
    ([{**CASES[1], "expected": {**CASES[1]["expected"], "value": {"quantity": "1", "note": None}}}], "invalid_case"),
    ([CASES[0], CASES[0]], "duplicate_id"),
    ([CASES[0], {**CASES[0], "id": "new"}], "duplicate_content"),
    ([CASES[0], {**CASES[1], "source_family": "cities"}], "split_overlap"),
    ([{**CASES[0], "review_status": "HUMAN_APPROVED"}], "invalid_case"),
])
def test_invalid_dataset_has_safe_row_issues(rows, code):
    result = prepare_import(request_for(json.dumps(rows)))
    assert code in {issue.code for issue in result.errors}
    assert result.checksum is None


def test_preserves_whitespace_unicode_null_and_metadata_in_checksum():
    base = prepare_import(request_for(json.dumps(CASES), metadata={"label": None}))
    modified = [
        request_for(json.dumps(CASES)),
        request_for(json.dumps([{**CASES[0], "input": CASES[0]["input"] + " "}, CASES[1]]), metadata={"label": None}),
        request_for(json.dumps([{**CASES[0], "input": "Tên thành phố?"}, CASES[1]]), metadata={"label": None}),
        request_for(json.dumps([{**CASES[0], "metadata": {}}, CASES[1]]), metadata={"label": None}),
    ]
    assert all(prepare_import(item).checksum != base.checksum for item in modified)


def test_jsonl_reports_physical_line_and_redacts_sensitive_text():
    text = json.dumps(CASES[0]) + "\n\nsecret broken json\n"
    result = prepare_import(request_for(text, "jsonl"))
    assert result.errors[0].row == 3
    assert "secret" not in result.errors[0].model_dump_json()


def test_duplicate_json_keys_and_csv_headers_fail():
    for req in [request_for('[{"id":"a","id":"b"}]'), request_for("id,id\na,b", "csv")]:
        assert prepare_import(req).errors


def test_near_duplicates_warn_without_dropping_rows():
    a = {**CASES[0], "input": "one two three four five six seven eight nine ten"}
    b = {**a, "id": "new", "input": a["input"] + " eleven"}
    result = prepare_import(request_for(json.dumps([a, b])))
    assert result.warnings[0].code == "near_duplicate"
    assert len(result.manifest["cases"]) == 2


def test_remote_or_dynamic_schema_refs_are_rejected_without_resolution():
    row = {**CASES[1], "expected": {**CASES[1]["expected"], "schema": {"$ref": "https://example.invalid/schema"}}}
    result = prepare_import(request_for(json.dumps([row])))
    assert result.errors[0].code == "invalid_case"


@pytest.mark.parametrize("metadata", [
    {"value": 1e20},
    {"value": -1e20},
    {"value": 9007199254740992},
])
def test_rejects_numbers_that_cannot_round_trip_as_safe_json_integers(metadata):
    with pytest.raises(ValueError, match="interoperable"):
        request_for(json.dumps(CASES), metadata=metadata)


@pytest.mark.parametrize("format", ["json", "jsonl", "csv"])
def test_row_limit_is_enforced_at_501(format):
    rows = [{**CASES[0], "id": f"case-{i}", "input": f"Question {i}"} for i in range(501)]
    if format == "json":
        content = json.dumps(rows)
    elif format == "jsonl":
        content = "\n".join(json.dumps(row) for row in rows)
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({**row, "expected": json.dumps(row["expected"]), "metadata": "{}"} for row in rows)
        content = buffer.getvalue()
    result = prepare_import(request_for(content, format))
    assert result.checksum is None
    assert result.errors[-1].code == "too_many_rows"
    assert result.errors[-1].row == (502 if format == "csv" else 501)


def test_content_limit_counts_utf8_bytes():
    request = request_for("ấ" * 333_334)
    assert prepare_import(request).errors[0].code == "content_too_large"


def test_near_duplicate_candidates_cross_split_and_source_families():
    a = {**CASES[0], "input": "one two three four five six seven eight nine ten"}
    b = {**a, "id": "other", "split": "dev", "source_family": "other", "input": a["input"] + " eleven"}
    result = prepare_import(request_for(json.dumps([a, b])))
    assert result.warnings[0].code == "near_duplicate"
    assert not result.errors


def test_decimal_schema_accepts_valid_ground_truth():
    row = {**CASES[1], "expected": {
        "value": {"amount": 0.3},
        "schema": {"properties": {"amount": {"multipleOf": 0.1}}},
        "paths": ["/amount"],
    }}
    assert not prepare_import(request_for(json.dumps([row]))).errors


@pytest.mark.parametrize("constraint", [{"type": "decimal"}, {"multipleOf": 0}])
def test_invalid_schema_is_a_row_error(constraint):
    row = {**CASES[1], "expected": {**CASES[1]["expected"], "schema": constraint}}
    result = prepare_import(request_for(json.dumps([row])))
    assert result.checksum is None
    assert (result.errors[0].code, result.errors[0].row) == ("invalid_case", 1)
