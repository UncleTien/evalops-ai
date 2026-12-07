"""Shared target contract and the keyless scripted mock adapter."""

import json
from typing import Literal, Protocol

from pydantic import Field

from evalops.datasets import AnswerKey, Case, Contract, ExtractionKey, Key, digest

ADAPTER = "scripted-mock"
ADAPTER_VERSION = "1"
StepKind = Literal[
    "correct", "incorrect", "fixed", "invalid_json", "schema_violation", "missing_usage",
    "timeout", "execution_error", "provider_error", "rate_limit",
]
RETRYABLE = {"timeout", "provider_error", "rate_limit"}
WRONG = "__wrong__"


class Usage(Contract):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    provenance: Literal["simulated", "reported"] = "simulated"


class TargetRequest(Contract):
    attempt_id: str
    case_id: str
    repeat_index: int
    attempt_no: int
    prompt: str
    max_input_tokens: int
    max_output_tokens: int
    attempt_timeout_ms: int
    system_prompt: str | None = None


class TargetResponse(Contract):
    outcome: Literal["OK", "ERROR", "TIMEOUT"]
    output: str | None = None
    error_class: str | None = None
    usage: Usage | None = None
    latency_ms: int = 0
    simulated: bool = True
    http_status_class: Literal["2xx", "3xx", "4xx", "5xx", "other"] | None = None
    dispatch_started: bool | None = None
    meta: dict | None = None


class Step(Contract):
    kind: StepKind
    output: str | None = Field(default=None, max_length=16_000)
    latency_ms: int = Field(default=20, ge=0, le=600_000)


class Scenario(Contract):
    """default and per-case scripts. A script is an attempt sequence. Cases list one script per repeat index."""

    default: list[Step] = Field(min_length=1, max_length=10)
    cases: dict[Key, list[list[Step]]] = Field(default_factory=dict, max_length=500)


class Target(Protocol):
    def send(self, request: TargetRequest, case: Case) -> TargetResponse: ...

    def lookup_receipt(self, attempt_id: str) -> TargetResponse | None: ...


def capabilities(receipt_lookup: bool) -> dict:
    return {"network": False, "mode": "mock", "reports_usage": True, "receipt_lookup": receipt_lookup,
            "returns_simulated_output": True}


def select_step(scenario: Scenario, case_id: str, repeat_index: int, attempt_no: int) -> Step:
    scripts = scenario.cases.get(case_id)
    script = scripts[min(repeat_index, len(scripts) - 1)] if scripts else scenario.default
    return script[min(attempt_no - 1, len(script) - 1)]


def _set_pointer(value, pointer: str, new):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    cursor = value
    for part in parts[:-1]:
        cursor = cursor[int(part)] if isinstance(cursor, list) else cursor[part]
    last = parts[-1]
    if isinstance(cursor, list):
        cursor[int(last)] = new
    else:
        cursor[last] = new


def _reference_output(case: Case) -> str:
    if isinstance(case.expected, AnswerKey):
        return case.expected.answers[0]
    return json.dumps(case.expected.value, ensure_ascii=False)


def _wrong_output(case: Case) -> str:
    if isinstance(case.expected, ExtractionKey):
        value = json.loads(json.dumps(case.expected.value))
        _set_pointer(value, case.expected.paths[0], WRONG)
        return json.dumps(value, ensure_ascii=False)
    return WRONG


def _violating_output(case: Case) -> str:
    if isinstance(case.expected, ExtractionKey):
        value = json.loads(json.dumps(case.expected.value))
        value["__unexpected__"] = 1
        return json.dumps(value, ensure_ascii=False)
    return "{}"


def _tokens(text: str) -> int:
    return max(1, -(-len(text) // 4))


class ScriptedMock:
    """Deterministic. The same scenario, case, repeat and attempt number always give the same response."""

    def __init__(self, scenario: Scenario, receipt_writer=None, receipt_reader=None):
        self.scenario = scenario
        self._write = receipt_writer
        self._read = receipt_reader

    def respond(self, request: TargetRequest, case: Case) -> TargetResponse:
        step = select_step(self.scenario, request.case_id, request.repeat_index, request.attempt_no)
        usage_in = min(_tokens(request.prompt), request.max_input_tokens)
        if step.kind == "timeout":
            return TargetResponse(outcome="TIMEOUT", error_class="timeout", latency_ms=request.attempt_timeout_ms)
        if step.kind == "rate_limit":  # rejected before processing: usage is explicitly zero
            return TargetResponse(outcome="ERROR", error_class="rate_limit", latency_ms=step.latency_ms,
                                  usage=Usage(input_tokens=0, output_tokens=0))
        if step.kind in ("provider_error", "execution_error"):  # usage not reported
            return TargetResponse(outcome="ERROR", error_class=step.kind, latency_ms=step.latency_ms)
        output = {
            "correct": lambda: _reference_output(case), "incorrect": lambda: _wrong_output(case),
            "fixed": lambda: step.output or "", "invalid_json": lambda: "{broken",
            "schema_violation": lambda: _violating_output(case), "missing_usage": lambda: _reference_output(case),
        }[step.kind]()
        output = output[: request.max_output_tokens * 4]
        usage = None if step.kind == "missing_usage" else Usage(
            input_tokens=usage_in, output_tokens=min(_tokens(output), request.max_output_tokens))
        return TargetResponse(outcome="OK", output=output, usage=usage, latency_ms=step.latency_ms)

    def send(self, request: TargetRequest, case: Case) -> TargetResponse:
        response = self.respond(request, case)
        if self._write is not None:
            # The simulated provider records the request before answering.
            self._write(request.attempt_id, response.model_dump(mode="json"))
        return response

    def lookup_receipt(self, attempt_id: str) -> TargetResponse | None:
        stored = self._read(attempt_id) if self._read else None
        return TargetResponse.model_validate(stored) if stored is not None else None


def scenario_digest(scenario: Scenario) -> str:
    return digest(scenario.model_dump(mode="json"))
