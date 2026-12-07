"""T02 units: scripted mock, pricing and money formatting. No database, no network."""

import json
import socket
from pathlib import Path

import pytest

from evalops import budget
from evalops.datasets import Case
from evalops.targets import Scenario, ScriptedMock, TargetRequest, select_step

CASES = {c["id"]: Case.model_validate(c) for c in json.loads(
    (Path(__file__).parent / "fixtures/t02_cases.json").read_text())}


def request(case_id, repeat=0, attempt=1, prompt=None, max_in=100, max_out=40):
    return TargetRequest(attempt_id="a", case_id=case_id, repeat_index=repeat, attempt_no=attempt,
                         prompt=prompt or CASES[case_id].input, max_input_tokens=max_in, max_output_tokens=max_out,
                         attempt_timeout_ms=1000)


def scenario(kind, **kw):
    return Scenario.model_validate({"default": [{"kind": kind, **kw}]})


# Expected values below were computed by hand: tokens = ceil(chars / 4), cost = ceil(in*0.5) + ceil(out*1.5) micro-USD.
@pytest.mark.parametrize("case_id,kind,output,tokens", [
    ("qa-a", "correct", "Paris", (5, 2)),
    ("qa-b", "incorrect", "__wrong__", (5, 3)),
    ("qa-c", "invalid_json", "{broken", (4, 2)),
    ("ext-a", "correct", '{"quantity": 2, "note": "fresh"}', (6, 8)),
    ("ext-b", "schema_violation", '{"quantity": 1, "note": null, "__unexpected__": 1}', (3, 13)),
])
def test_scripted_outputs_and_usage(case_id, kind, output, tokens):
    response = ScriptedMock(scenario(kind)).respond(request(case_id), CASES[case_id])
    assert (response.outcome, response.output) == ("OK", output)
    assert (response.usage.input_tokens, response.usage.output_tokens) == tokens
    assert response.simulated is True and response.usage.provenance == "simulated"


def test_incorrect_extraction_changes_the_first_scored_path():
    response = ScriptedMock(scenario("incorrect")).respond(request("ext-a"), CASES["ext-a"])
    assert json.loads(response.output) == {"quantity": "__wrong__", "note": "fresh"}


@pytest.mark.parametrize("kind,outcome,error,usage", [
    ("timeout", "TIMEOUT", "timeout", None),
    ("execution_error", "ERROR", "execution_error", None),
    ("provider_error", "ERROR", "provider_error", None),
    ("rate_limit", "ERROR", "rate_limit", (0, 0)),
])
def test_failure_scenarios(kind, outcome, error, usage):
    response = ScriptedMock(scenario(kind)).respond(request("qa-a"), CASES["qa-a"])
    assert (response.outcome, response.error_class, response.output) == (outcome, error, None)
    actual = None if response.usage is None else (response.usage.input_tokens, response.usage.output_tokens)
    assert actual == usage


def test_missing_usage_keeps_output_but_reports_no_usage():
    response = ScriptedMock(scenario("missing_usage")).respond(request("qa-a"), CASES["qa-a"])
    assert response.output == "Paris" and response.usage is None


def test_timeout_latency_is_the_configured_attempt_timeout():
    assert ScriptedMock(scenario("timeout")).respond(request("qa-a"), CASES["qa-a"]).latency_ms == 1000


def test_deterministic_and_script_selection_by_repeat_and_attempt():
    scripted = Scenario.model_validate({
        "default": [{"kind": "correct"}],
        "cases": {"qa-a": [[{"kind": "rate_limit"}, {"kind": "correct"}], [{"kind": "incorrect"}]]},
    })
    assert select_step(scripted, "qa-a", 0, 1).kind == "rate_limit"
    assert select_step(scripted, "qa-a", 0, 2).kind == "correct"
    assert select_step(scripted, "qa-a", 0, 9).kind == "correct"  # last step repeats
    assert select_step(scripted, "qa-a", 1, 1).kind == "incorrect"
    assert select_step(scripted, "qa-a", 5, 1).kind == "incorrect"  # last repeat script repeats
    assert select_step(scripted, "qa-b", 0, 1).kind == "correct"
    mock = ScriptedMock(scripted)
    first = [mock.respond(request("qa-a", 0, 2), CASES["qa-a"]) for _ in range(3)]
    assert first[0] == first[1] == first[2]


def test_output_and_input_are_capped_by_the_execution_bounds():
    long_prompt = "x" * 4000
    response = ScriptedMock(scenario("fixed", output="y" * 4000)).respond(
        request("qa-a", prompt=long_prompt, max_in=100, max_out=40), CASES["qa-a"])
    assert response.usage.input_tokens == 100 and response.usage.output_tokens == 40
    assert len(response.output) == 160


def test_no_network_is_touched(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    for kind in ("correct", "timeout", "rate_limit", "missing_usage"):
        ScriptedMock(scenario(kind)).respond(request("qa-a"), CASES["qa-a"])


def test_pricing_rounds_up_in_integer_micro_usd():
    table = budget.PRICE_TABLES["mock-price-v1"]
    assert budget.cost_micro(table, 5, 2) == 6       # 2.5 -> 3 and 3.0 -> 3
    assert budget.cost_micro(table, 7, 1) == 6       # 3.5 -> 4 and 1.5 -> 2
    assert budget.cost_micro(table, 0, 0) == 0
    assert budget.worst_case_attempt_micro(table, 100, 40) == 110
    assert budget.worst_case_attempt_micro(table, 0, 0) == 1  # a reservation is never zero


def test_usd_strings_are_exact_decimals():
    assert budget.usd(1) == "0.000001"
    assert budget.usd(110) == "0.00011"
    assert budget.usd(1_234_567) == "1.234567"
    assert budget.usd(0) == "0"
    assert budget.usd(None) is None
    assert sum(budget.cost_micro(budget.PRICE_TABLES["mock-price-v1"], 1, 0) for _ in range(10)) == 10  # no float drift
