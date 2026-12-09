"""Versioned dataset contracts and side-effect-free import preparation."""

import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from collections.abc import Iterator
from fractions import Fraction
from typing import (
    Annotated,
    Any,
    Literal,
    cast,
)

import rfc8785
from jsonschema import Draft202012Validator, validators
from jsonschema.exceptions import SchemaError
from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, model_validator

MAX_CONTENT_BYTES = 1_000_000
MAX_ROWS = 500
MAX_DEPTH = 32
MAX_TEXT = 16_000
SUITE = "engine-verification"
MANIFEST_FORMAT = "rfc8785-sha256-v1"
SCORING_SPEC_VERSION = "1"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
Key = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")]
Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
MISSING = object()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def normalize(text: str) -> str:
    canonical = unicodedata.normalize("NFC", text)
    return " ".join(unicodedata.normalize("NFC", canonical.casefold()).split())


def json_tree(value: JsonValue, depth: int = 0) -> None:
    """Reject values outside the shared wire, canonicalization and PostgreSQL domain."""
    if depth > MAX_DEPTH:
        raise ValueError("JSON exceeds the nesting limit")
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("JSON strings cannot contain NUL")
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise ValueError("JSON contains an invalid Unicode scalar") from None
    elif type(value) is float and not math.isfinite(value):
        raise ValueError("JSON numbers must be finite")
    elif (type(value) is int or (type(value) is float and value.is_integer())) and abs(value) > 2**53 - 1:
        raise ValueError("JSON integers must be interoperable IEEE-754 integers")
    elif isinstance(value, list):
        for item in value:
            json_tree(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            json_tree(key, depth + 1)
            json_tree(item, depth + 1)


def _unique_object(items: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    obj: dict[str, JsonValue] = {}
    for key, value in items:
        if key in obj:
            raise ValueError("Duplicate JSON object member")
        obj[key] = value
    return obj


def parse_json(text: str) -> JsonValue:
    try:
        value = json.loads(text, object_pairs_hook=_unique_object)
        json_tree(value)
    except (ValueError, RecursionError):
        raise ValueError("Invalid or unsupported JSON") from None
    return value


def digest(value: Any) -> str:
    return hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def at_pointer(value: JsonValue, pointer: str) -> JsonValue | object:
    for escaped in pointer.split("/")[1:]:
        key = escaped.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]{0,6}", key) and int(key) < len(value):
            value = value[int(key)]
        else:
            return MISSING
    return value


def _multiple_of(validator, divisor, instance, schema):
    if validator.is_type(instance, "number") and Fraction(str(instance)) % Fraction(str(divisor)):
        yield SchemaValidationError("Number is not a multiple of the schema divisor")


_InlineValidator = validators.extend(Draft202012Validator, {"multipleOf": _multiple_of})


def _inline_schema(schema: dict | bool) -> dict | bool:
    if not isinstance(schema, dict):
        return schema
    if schema.keys() & {"$ref", "$dynamicRef", "pattern", "patternProperties"}:
        raise ValueError("Schema references and regex keywords are unsupported in T01")
    if "$schema" in schema and schema["$schema"] != DIALECT:
        raise ValueError("The schema dialect must be Draft 2020-12")
    # Work on a validation-only copy. Retaining a dialect marker at a nested
    # schema makes jsonschema select the stock validator instead of the extension.
    projected = {key: value for key, value in schema.items() if key != "$schema"}
    for name in ("properties", "$defs", "dependentSchemas"):
        if name in schema:
            projected[name] = {key: _inline_schema(child) for key, child in schema[name].items()}
    for name in ("prefixItems", "anyOf", "allOf", "oneOf"):
        if name in schema:
            projected[name] = [_inline_schema(child) for child in schema[name]]
    for name in (
        "additionalProperties", "items", "contains", "if", "then", "else", "not",
        "propertyNames", "unevaluatedItems", "unevaluatedProperties", "contentSchema",
    ):
        if name in schema:
            projected[name] = _inline_schema(schema[name])
    return projected


def inline_schema_validator(schema):
    return _InlineValidator(_inline_schema(schema))


class AnswerKey(Contract):
    answers: list[Annotated[str, Field(max_length=MAX_TEXT)]] = Field(min_length=1, max_length=50)


class ExtractionKey(Contract):
    value: dict[str, JsonValue]
    schema_document: dict[str, JsonValue] = Field(alias="schema")
    paths: list[Text] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_reference(self) -> "ExtractionKey":
        if len(set(self.paths)) != len(self.paths):
            raise ValueError("Field paths must be unique")
        for pointer in self.paths:
            if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
                raise ValueError("Field paths must be JSON Pointers")
            if at_pointer(self.value, pointer) is MISSING:
                raise ValueError("Every scored path needs an expected value")
        try:
            Draft202012Validator.check_schema(self.schema_document)
        except SchemaError:
            raise ValueError("Invalid Draft 2020-12 schema") from None
        if not inline_schema_validator(self.schema_document).is_valid(self.value):
            raise ValueError("Ground truth violates its schema")
        return self


class Case(Contract):
    id: Key
    task_type: Literal["qa", "extraction"]
    input: Text
    context: Text | None = None
    expected: AnswerKey | ExtractionKey
    split: Literal["dev", "test"]
    source_family: Key
    critical: bool = False
    difficulty: Literal["easy", "medium", "hard"] | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_task(self) -> "Case":
        if isinstance(self.expected, AnswerKey) != (self.task_type == "qa"):
            raise ValueError("Ground Truth does not match task type")
        if not self.input.strip():
            raise ValueError("Input must contain a non-whitespace character")
        json_tree(self.model_dump(mode="json", by_alias=True))
        return self


class DatasetImport(Contract):
    dataset_key: Key
    title: Annotated[str, Field(min_length=1, max_length=250)]
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    format: Literal["json", "jsonl", "csv"]
    content: str = Field(max_length=MAX_CONTENT_BYTES)
    mode: Literal["preview", "commit"] = "preview"

    @model_validator(mode="after")
    def validate_metadata(self) -> "DatasetImport":
        if not self.title.strip():
            raise ValueError("Title must contain a non-whitespace character")
        json_tree(self.title)
        json_tree(self.metadata)
        return self


class Issue(Contract):
    code: str
    row: int | None = None
    field: str | None = None
    related_row: int | None = None


class PreparedImport(Contract):
    errors: list[Issue] = Field(default_factory=list)
    warnings: list[Issue] = Field(default_factory=list)
    manifest: dict[str, JsonValue] | None = None
    checksum: str | None = None


def _decode_csv(text: str) -> Iterator[tuple[int, JsonValue | Issue]]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    required = {"id", "task_type", "input", "expected", "split", "source_family"}
    optional = {"context", "critical", "difficulty", "metadata"}
    headers = next(reader, [])
    if not required <= set(headers) or set(headers) - required - optional or len(headers) != len(set(headers)):
        yield 1, Issue(code="invalid_csv_header", row=1)
        return
    while True:
        row = reader.line_num + 1
        cells = next(reader, None)
        if cells is None:
            break
        if len(cells) != len(headers):
            yield row, Issue(code="invalid_csv_row", row=row)
            continue
        values: dict[str, Any] = dict(zip(headers, cells, strict=False))  # width is validated by the caller
        for key in optional & values.keys():
            if values[key] == "":
                del values[key]
        try:
            for key in ("expected", "metadata", "critical"):
                if key in values:
                    values[key] = parse_json(values[key])
        except ValueError:
            yield row, Issue(code="invalid_json_cell", row=row, field=key)
            continue
        yield row, values


def _decode(request: DatasetImport) -> Iterator[tuple[int, JsonValue | Issue]]:
    if request.format == "csv":
        yield from _decode_csv(request.content)
    elif request.format == "jsonl":
        for row, line in enumerate(request.content.split("\n"), start=1):
            if line.strip():
                try:
                    yield row, parse_json(line)
                except ValueError:
                    yield row, Issue(code="invalid_json", row=row)
    else:
        cases = parse_json(request.content)
        if not isinstance(cases, list):
            raise ValueError("A JSON dataset must be an array")
        yield from enumerate(cases, start=1)


def _safe_field(path: tuple) -> str | None:
    # Location tails may include user-supplied extra keys. Expose known fields only.
    return next((name for name in path if isinstance(name, str) and name in Case.model_fields), None)


def prepare_import(request: DatasetImport) -> PreparedImport:
    result = PreparedImport()
    by_id: dict[str, int] = {}
    seen_inputs: dict[str, int] = {}
    families: dict[str, tuple[str, int]] = {}
    near_inputs: list[tuple[str, set[str], int]] = []
    rows: list[dict] = []
    try:
        size = len(request.content.encode("utf-8"))
    except UnicodeError:
        return PreparedImport(errors=[Issue(code="invalid_unicode")])
    if size > MAX_CONTENT_BYTES:
        return PreparedImport(errors=[Issue(code="content_too_large")])
    try:
        for count, (row, raw) in enumerate(_decode(request), start=1):
            if count > MAX_ROWS:
                result.errors.append(Issue(code="too_many_rows", row=row))
                break
            if isinstance(raw, Issue):
                result.errors.append(raw)
                continue
            try:
                case = Case.model_validate(raw)
            except ValidationError as exc:
                fields = dict.fromkeys(_safe_field(error["loc"]) for error in exc.errors(include_input=False))
                result.errors.extend(Issue(code="invalid_case", row=row, field=field) for field in fields)
                continue
            item = case.model_dump(mode="json", by_alias=True)
            content_key = digest([case.task_type, case.input, case.context])
            if case.id in by_id:
                result.errors.append(Issue(code="duplicate_id", row=row, field="id", related_row=by_id[case.id]))
            elif content_key in seen_inputs:
                result.errors.append(Issue(code="duplicate_content", row=row, field="input", related_row=seen_inputs[content_key]))
            split, related = families.setdefault(case.source_family, (case.split, row))
            if split != case.split:
                result.errors.append(Issue(code="split_overlap", row=row, field="source_family", related_row=related))
            by_id.setdefault(case.id, row)
            seen_inputs.setdefault(content_key, row)
            words = set(normalize(case.input).split())
            if len(words) >= 4:
                for task_type, other, other_row in near_inputs:
                    if case.task_type == task_type and len(words & other) / len(words | other) >= 0.9:
                        result.warnings.append(Issue(code="near_duplicate", row=row, field="input", related_row=other_row))
                        break
                near_inputs.append((case.task_type, words, row))
            item["content_digest"] = digest(item)
            rows.append(item)
    except (ValueError, csv.Error):
        result.errors.append(Issue(code="invalid_document"))
    if not rows and not result.errors:
        result.errors.append(Issue(code="empty_dataset"))
    if result.errors:
        return result
    result.manifest = {
        "manifest_format": MANIFEST_FORMAT,
        "suite": SUITE,
        "scoring_spec_version": SCORING_SPEC_VERSION,
        "dataset_key": request.dataset_key,
        "title": request.title,
        "metadata": request.metadata,
        "review_status": "UNREVIEWED",
        "cases": sorted(rows, key=lambda item: cast(dict, item)["id"]),
    }
    result.checksum = digest(result.manifest)
    return result
