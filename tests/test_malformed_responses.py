"""A hostile or broken endpoint may put any JSON value in any field. The adapters may only answer with their typed
contract error: anything else would escape the worker as a crash."""

import copy
import json

import pytest

from evalops.http_target import HttpTargetError, HttpTargetSpec, _normalize
from evalops.llm_gateway import LlmTargetSpec, parse_completion

WRONG = [None, True, 0, -1, 1.5, 10**30, "", "x", [], [1], {}, {"a": 1}]
CHAT = {"id": "gen-1", "model": "fixture/model-a", "provider": "Fixture",
        "choices": [{"finish_reason": "stop", "native_finish_reason": "stop", "message": {"content": "answer"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0.00001}}
APPLICATION = {"output": "answer", "usage": {"input_tokens": 3, "output_tokens": 2}}

LLM = LlmTargetSpec(model="fixture/model-a", credential_alias="FIXTURE", pricing={
    "version": "v1", "source": "https://example.org/prices", "verified_on": "2026-01-01",
    "input_usd_per_million_tokens": "1", "output_usd_per_million_tokens": "2"})
HTTP = HttpTargetSpec(adapter="external-http", adapter_version="1", target_id="app", revision="1",
                      endpoint="https://example.org/answer", idempotency_header=True, budget_mode="evaluation-only")


def paths(value, prefix=()):
    yield prefix
    children = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, child in children:
        yield from paths(child, (*prefix, key))


def mutations(document):
    for path in paths(document):
        for wrong in WRONG:
            if not path:
                yield path, wrong, wrong
                continue
            changed = copy.deepcopy(document)
            node = changed
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = wrong
            yield path, wrong, changed


def test_every_wrong_type_in_a_completion_is_a_value_error_or_a_normal_result():
    for path, wrong, document in mutations(CHAT):
        try:
            output, _, _, error = parse_completion(LLM, json.dumps(document).encode(), "fixture-credential")
        except ValueError:
            continue
        except Exception as crash:  # noqa: BLE001 - the point of the test
            pytest.fail(f"{path} = {wrong!r} raised {type(crash).__name__}")
        assert error is not None or (isinstance(output, str) and output), (path, wrong)


def test_every_wrong_type_in_an_application_response_is_a_typed_error_or_a_normal_result():
    for path, wrong, document in mutations(APPLICATION):
        try:
            output, _ = _normalize(HTTP, bytearray(json.dumps(document).encode()), None, "qa")
        except HttpTargetError:
            continue
        except Exception as crash:  # noqa: BLE001
            pytest.fail(f"{path} = {wrong!r} raised {type(crash).__name__}")
        assert isinstance(output, str), (path, wrong)


@pytest.mark.parametrize("body", [b"", b"\xff\xfe", b"{", b"[" * 5000, b'{"choices": NaN}', b"null"])
def test_bytes_that_are_not_a_json_object_are_a_value_error(body):
    with pytest.raises(ValueError):
        parse_completion(LLM, body, "fixture-credential")
    with pytest.raises(HttpTargetError):
        _normalize(HTTP, bytearray(body), None, "qa")
