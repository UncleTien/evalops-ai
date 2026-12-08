"""T06 gateway contract: spec, authorization, request body, response normalization, cost resolution and egress.

Expected values are written from the documented provider shapes and hand-computed prices, not from the code.
"""

import json
import socket

import httpx
import pytest
from pydantic import ValidationError

from evalops import budget, http_target, llm_gateway
from evalops.datasets import Case
from evalops.http_target import HttpTargetError
from evalops.llm_gateway import LlmTarget, LlmTargetSpec, build_body, input_upper_bound, parse_completion, resolve_cost
from evalops.targets import TargetRequest, Usage

HTTPS = "https://openrouter.example.test/api/v1/chat/completions"
FIXTURE_CREDENTIAL = "fixture-llm-credential-0002"
PRICING = {"version": "p1", "source": "https://example.test/pricing", "verified_on": "2026-12-07",
           "input_usd_per_million_tokens": "0.5", "output_usd_per_million_tokens": "1.5"}


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_ENDPOINTS", HTTPS)
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_MODELS", "vendor/model-a")
    monkeypatch.setenv("EVALOPS_LLM_API_KEY_FIXTURE", FIXTURE_CREDENTIAL)


def spec(**values):
    return LlmTargetSpec(**({"model": "vendor/model-a", "endpoint": HTTPS, "credential_alias": "FIXTURE",
                             "pricing": PRICING} | values))


def request(**values):
    fields = dict(attempt_id="a1", case_id="c", repeat_index=0, attempt_no=1, prompt="Question?", max_input_tokens=200,
                  max_output_tokens=40, attempt_timeout_ms=1000, system_prompt=None)
    return TargetRequest(**(fields | values))


CASE = Case(id="c", task_type="qa", input="Question?", expected={"answers": ["yes"]}, split="test", source_family="f")


def completion(**over):
    document = {"id": "gen-1", "model": "vendor/model-a", "choices": [{
        "finish_reason": "stop", "message": {"role": "assistant", "content": "yes"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 3}}
    return json.dumps(document | over).encode()


@pytest.mark.parametrize("values", [
    {"model": "Vendor/Model"}, {"model": "nomodel"}, {"model": "vendor/model a"}, {"temperature": 2.5}, {"temperature": -1},
    {"seed": -1}, {"credential_alias": "lower"}, {"endpoint": "http://example.test/x"}, {"endpoint": HTTPS + "?x=1"},
    {"provider": "other"}, {"response_format": "json_schema"}, {"unknown": 1},
    {"pricing": PRICING | {"input_usd_per_million_tokens": "-1"}}, {"pricing": PRICING | {"source": "http://x.test/p"}},
    {"pricing": PRICING | {"verified_on": "yesterday"}},
])
def test_spec_rejects_unsupported_or_malformed_options(values):
    with pytest.raises(ValidationError):
        spec(**values)


def test_price_snapshot_converts_to_exact_integer_micro_units():
    assert spec().pricing.micro_per_mtok() == (500_000, 1_500_000)
    assert spec(pricing=PRICING | {"input_usd_per_million_tokens": "0.000001"}).pricing.micro_per_mtok()[0] == 1


@pytest.mark.parametrize(("env", "code"), [
    ({"EVALOPS_LLM_APPROVED_ENDPOINTS": "https://other.example.test/x"}, "llm_destination_denied"),
    ({"EVALOPS_LLM_APPROVED_MODELS": "vendor/model-b"}, "llm_model_not_approved"),
    ({"EVALOPS_LLM_API_KEY_FIXTURE": "short"}, "llm_credential_unavailable"),
    ({"EVALOPS_LLM_API_KEY_FIXTURE": "has space in it"}, "llm_credential_unavailable"),
])
def test_authorization_is_exact_and_fails_closed(monkeypatch, env, code):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(HttpTargetError, match=code):
        llm_gateway.authorize_llm(spec())


def test_loopback_http_needs_the_separate_fixture_flag(monkeypatch):
    local = "http://127.0.0.1:9000/chat"
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_ENDPOINTS", local)
    with pytest.raises(HttpTargetError, match="llm_destination_denied"):
        llm_gateway.authorize_llm(spec(endpoint=local))
    monkeypatch.setenv("EVALOPS_LLM_ALLOW_LOOPBACK", "1")
    llm_gateway.authorize_llm(spec(endpoint=local))


def test_request_body_contains_only_documented_fields_with_fixed_routing():
    data = json.loads(build_body(spec(temperature=0.2, seed=3, response_format="json_object"), request(system_prompt="Be brief.")))
    assert data == {
        "model": "vendor/model-a", "max_tokens": 40, "stream": False, "temperature": 0.2, "seed": 3,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Question?"}],
        "provider": {"allow_fallbacks": False, "require_parameters": True, "data_collection": "deny",
                     "max_price": {"prompt": 0.5, "completion": 1.5}},
    }
    minimal = json.loads(build_body(spec(zdr=True), request()))
    assert set(minimal) == {"model", "messages", "max_tokens", "stream", "provider"}
    assert minimal["provider"]["zdr"] is True


def test_input_bound_is_bytes_plus_framing_and_oversized_prompts_never_dispatch():
    assert input_upper_bound(None, "héllo") == 6 + 16 + 16  # 6 UTF-8 bytes, one message, plus request framing
    assert input_upper_bound("sys", "q") == 3 + 16 + 1 + 16 + 16
    with pytest.raises(HttpTargetError, match="llm_input_too_large"):
        build_body(spec(), request(prompt="x" * 200))


def test_runtime_secrets_in_prompts_are_refused(monkeypatch):
    monkeypatch.setenv("EVALOPS_OPERATOR_TOKEN", "operator-secret-value-123")
    for values in ({"prompt": "leak operator-secret-value-123"}, {"system_prompt": f"key {FIXTURE_CREDENTIAL}"}):
        with pytest.raises(HttpTargetError, match="llm_request_contract"):
            build_body(spec(), request(**values))


def test_completion_normalization_records_requested_and_returned_models_and_reported_cost():
    output, usage, meta, error = parse_completion(spec(), completion(model="vendor/model-a-2026-01", usage={
        "prompt_tokens": 10, "completion_tokens": 3, "cost": 0.0000125}), FIXTURE_CREDENTIAL)
    assert (output, error) == ("yes", None)
    assert usage == Usage(input_tokens=10, output_tokens=3, provenance="reported")
    assert meta["requested_model"] == "vendor/model-a" and meta["returned_model"] == "vendor/model-a-2026-01"
    assert meta["reported_cost_micro"] == 13  # 12.5 rounds up, never down
    assert meta["finish_reason"] == "stop" and meta["generation_id"] == "gen-1"


@pytest.mark.parametrize(("finish", "error"), [("length", "llm_output_truncated"), ("content_filter", "llm_content_filtered"),
                                              ("error", "llm_provider_error"), ("tool_calls", "llm_unexpected_tool_call")])
def test_incomplete_finish_reasons_are_operational_errors_that_keep_usage(finish, error):
    document = json.loads(completion())
    document["choices"][0]["finish_reason"] = finish
    output, usage, _, code = parse_completion(spec(), json.dumps(document).encode(), FIXTURE_CREDENTIAL)
    assert (output, code) == (None, error) and usage.output_tokens == 3


def test_http_success_with_empty_or_error_body_is_not_a_correct_answer():
    for content in ("", "   ", None):
        document = json.loads(completion())
        document["choices"][0]["message"]["content"] = content
        assert parse_completion(spec(), json.dumps(document).encode(), FIXTURE_CREDENTIAL)[3] == "llm_empty_output"
    output, usage, _, code = parse_completion(spec(), b'{"error": {"code": 502, "message": "x"}}', FIXTURE_CREDENTIAL)
    assert (output, usage, code) == (None, None, "llm_provider_error")


@pytest.mark.parametrize("document", [
    b"[]", b"not json", b'{"choices": []}', b'{"choices": [{"finish_reason": "stop"}, {"finish_reason": "stop"}]}',
    b'{"choices": [{"finish_reason": "weird", "message": {"content": "x"}}]}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": 5}}]}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": true, "completion_tokens": 1}}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": -1, "completion_tokens": 1}}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": 1}}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": "NaN"}}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": -1}}',
    b'{"choices": [{"finish_reason": "stop", "message": {"content": "x"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": [1]}}',
])
def test_malformed_documents_are_rejected(document):
    with pytest.raises(ValueError):
        parse_completion(spec(), document, FIXTURE_CREDENTIAL)


def test_credential_and_unsafe_metadata_never_enter_the_result():
    with pytest.raises(ValueError):
        parse_completion(spec(), completion(choices=[{"finish_reason": "stop", "message": {"content": f"k {FIXTURE_CREDENTIAL}"}}]), FIXTURE_CREDENTIAL)
    _, _, meta, _ = parse_completion(spec(), completion(id="gen id with spaces", model="x" * 300), FIXTURE_CREDENTIAL)
    assert meta["generation_id"] is None and meta["returned_model"] is None


def test_cost_resolution_prefers_reported_keeps_the_difference_and_never_invents_cost():
    table = budget.PriceTable("p1", 500_000, 1_500_000, synthetic=False)
    usage = Usage(input_tokens=10, output_tokens=3, provenance="reported")
    assert resolve_cost({"reported_cost_micro": 12}, usage, table) == (
        12, "REPORTED", {"computed_micro": 10, "reported_micro": 12, "difference_micro": 2})
    assert resolve_cost({}, usage, table) == (10, "COMPUTED", {"computed_micro": 10, "reported_micro": None})
    assert resolve_cost({}, None, table) is None
    assert resolve_cost({"reported_cost_micro": 5}, None, table) is None  # a cost without usage is not trusted alone
    assert resolve_cost({"rejected_before_processing": True}, None, table) is None  # no evidence of zero cost


# ---- transport -------------------------------------------------------------------------------------------------
REAL_CLIENT = httpx.AsyncClient


def mock_http(monkeypatch, handler):
    real = REAL_CLIENT

    def client(*args, **kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return real(*args, **kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(llm_gateway.httpx, "AsyncClient", client)


def public(monkeypatch, address="93.184.216.34"):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))])


class RawBody(httpx.AsyncByteStream):
    def __init__(self, content):
        self.content = content

    async def __aiter__(self):
        yield self.content


def reply(content, status=200, headers=None):
    return httpx.Response(status, stream=RawBody(content), headers={"Content-Type": "application/json"} | (headers or {}))


def test_https_request_is_pinned_to_the_checked_address_with_original_host_and_bearer(monkeypatch):
    public(monkeypatch)
    seen = []

    def handler(req):
        seen.append(req)
        return reply(completion())

    mock_http(monkeypatch, handler)
    result = LlmTarget(spec()).send(request(), CASE)
    [sent] = seen
    assert (result.outcome, result.output, result.dispatch_started, result.http_status_class) == ("OK", "yes", True, "2xx")
    assert sent.url.host == "93.184.216.34" and sent.headers["Host"] == "openrouter.example.test"
    assert sent.headers["Authorization"] == f"Bearer {FIXTURE_CREDENTIAL}" and sent.headers["Accept-Encoding"] == "identity"
    assert "Idempotency-Key" not in sent.headers  # the provider documents no idempotency support
    assert result.simulated is False and result.usage.provenance == "reported"


@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "64:ff9b::7f00:1", "::ffff:93.184.216.34"])
def test_non_public_resolution_is_refused_without_dispatch(monkeypatch, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **kw: [(family, socket.SOCK_STREAM, 6, "", (address, p))])
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    result = LlmTarget(spec()).send(request(), CASE)
    assert (result.error_class, result.dispatch_started) == ("llm_destination_denied", False)


@pytest.mark.parametrize(("status", "error", "rejected"), [
    (400, "llm_invalid_request", False), (401, "llm_auth_failed", False), (402, "llm_insufficient_credits", False),
    (403, "llm_forbidden", False), (404, "llm_invalid_request", False), (429, "llm_rate_limited", False),
    (408, "llm_provider_timeout", False), (500, "llm_provider_error", False), (502, "llm_provider_error", False),
    (503, "llm_provider_error", False), (302, "llm_redirect", False),
])
def test_http_statuses_are_typed_and_none_is_assumed_cost_free(monkeypatch, status, error, rejected):
    public(monkeypatch)
    mock_http(monkeypatch, lambda _: reply(b'{"error": {"code": 1, "message": "private detail"}}', status,
                                           {"Location": "/x"} if status == 302 else None))
    result = LlmTarget(spec()).send(request(), CASE)
    assert (result.outcome, result.error_class, result.output, result.usage) == ("ERROR", error, None, None)
    assert bool(result.meta.get("rejected_before_processing")) is rejected
    assert result.dispatch_started is True


@pytest.mark.parametrize(("content", "headers", "error"), [
    (b"x" * (128 * 1024 + 1), None, "llm_response_too_large"),
    (completion(), {"Content-Type": "text/plain"}, "llm_response_contract"),
    (completion(), {"Content-Encoding": "gzip"}, "llm_response_encoding"),
    (b"not json", None, "llm_response_contract"),
])
def test_response_bounds_and_content_contract(monkeypatch, content, headers, error):
    public(monkeypatch)
    mock_http(monkeypatch, lambda _: reply(content, 200, headers))
    result = LlmTarget(spec()).send(request(), CASE)
    assert (result.outcome, result.error_class, result.usage) == ("ERROR", error, None)


def test_timeout_and_tls_failures_are_typed(monkeypatch):
    public(monkeypatch)

    def slow(_):
        raise httpx.ReadTimeout("slow")

    mock_http(monkeypatch, slow)
    assert LlmTarget(spec()).send(request(), CASE).outcome == "TIMEOUT"

    def tls(_):
        error = httpx.ConnectError("tls")
        error.__cause__ = __import__("ssl").SSLCertVerificationError("bad certificate")
        raise error

    mock_http(monkeypatch, tls)
    assert LlmTarget(spec()).send(request(), CASE).error_class == "llm_tls_error"


def test_before_post_fence_runs_after_dns_and_its_error_propagates(monkeypatch):
    public(monkeypatch)
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))

    def fence():
        raise TimeoutError("own fence")

    with pytest.raises(TimeoutError, match="own fence"):
        LlmTarget(spec(), before_post=fence).send(request(), CASE)


def test_shared_egress_helpers_are_the_t05_ones():
    assert llm_gateway._resolve is http_target._resolve and llm_gateway._read_body is http_target._read_body


def test_a_secret_echoed_in_provider_metadata_is_dropped():
    _, _, meta, _ = parse_completion(spec(), completion(id=FIXTURE_CREDENTIAL, model="vendor/model-a"), FIXTURE_CREDENTIAL)
    assert meta["generation_id"] is None and meta["returned_model"] == "vendor/model-a"


def test_prompt_rendering_is_single_pass():
    from evalops.experiments import render_prompt
    case = Case(id="c", task_type="qa", input="literal {context} text", context="CTX", expected={"answers": ["x"]},
                split="test", source_family="f")
    assert render_prompt("{context} | {input}", case) == "CTX | literal {context} text"


@pytest.mark.parametrize(("provider_field", "expected", "state"), [
    ("DeepInfra", "DeepInfra", "reported"), (None, None, "unavailable"), ("bad host name", None, "unavailable"),
    ({"name": "x"}, None, "unavailable"), (5, None, "unavailable"),
])
def test_serving_provider_is_the_response_value_or_unavailable_never_inferred(provider_field, expected, state):
    document = json.loads(completion())
    if provider_field is not None:
        document["provider"] = provider_field
    _, _, meta, _ = parse_completion(spec(), json.dumps(document).encode(), FIXTURE_CREDENTIAL)
    assert (meta["serving_provider"], meta["provider_identity"]) == (expected, state)
    assert meta["requested_model"] == "vendor/model-a"  # the request is kept apart from the response


def test_a_secret_echoed_as_the_provider_name_is_dropped():
    document = json.loads(completion())
    document["provider"] = FIXTURE_CREDENTIAL
    assert parse_completion(spec(), json.dumps(document).encode(), FIXTURE_CREDENTIAL)[2]["provider_identity"] == "unavailable"
