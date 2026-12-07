"""T05 transport contracts using a controlled loopback fixture and isolated mocks."""

import asyncio
import json
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from pydantic import ValidationError

from evalops import http_target
from evalops.datasets import Case
from evalops.http_target import HttpTarget, HttpTargetError, HttpTargetSpec, authorize_target, validate_target
from evalops.targets import TargetRequest

HTTPS_ENDPOINT = "https://app.example.test:8443/eval/complete"
LOOPBACK_ENDPOINT = "http://127.0.0.1:6543/inference"
APPROVED_ENDPOINTS = "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS"
ALLOW_LOOPBACK = "EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK"
TEST_CREDENTIAL_ENDPOINTS = "EVALOPS_HTTP_TARGET_TOKEN_ENDPOINTS_TEST_APP"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.delenv(APPROVED_ENDPOINTS, raising=False)
    monkeypatch.delenv(ALLOW_LOOPBACK, raising=False)
    monkeypatch.delenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", raising=False)
    monkeypatch.delenv(TEST_CREDENTIAL_ENDPOINTS, raising=False)


def profile(endpoint=LOOPBACK_ENDPOINT, **values):
    return HttpTargetSpec(target_id="my-app", revision="v1", endpoint=endpoint, **values)


def request_and_case(*, task_type="qa", **overrides):
    fields = dict(attempt_id="attempt_1", case_id="fixture", repeat_index=0, attempt_no=1,
                  prompt="fixture prompt", max_input_tokens=70, max_output_tokens=15, attempt_timeout_ms=1000)
    expected = {"answers": ["yes"]} if task_type == "qa" else {
        "value": {"label": "yes"}, "schema": {"type": "object"}, "paths": ["/label"],
    }
    return TargetRequest(**(fields | overrides)), Case(
        id="fixture", task_type=task_type, input="fixture question", expected=expected,
        split="test", source_family="fixture",
    )


def allow(monkeypatch, endpoint):
    monkeypatch.setenv(APPROVED_ENDPOINTS, endpoint)
    monkeypatch.setenv(ALLOW_LOOPBACK, "1")


def mock_http(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def client(*args, **kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return real_client(*args, **kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(http_target.httpx, "AsyncClient", client)


@pytest.mark.parametrize("endpoint", [
    "http://app.example.test/inference",
    "https://127.0.0.1/inference",
    "http://127.0.0.1/inference",
    "http://localhost:6543/inference",
    "https://app.example.test/inference?x=1",
    "https://app.example.test/inference#complete",
    "https://user@app.example.test/inference",
    "https://app.example.test/eval/%69nference",
    "https://app.example.test/eval/../inference",
    "https://app.example.test//inference",
    "https://app.example.test:00080/inference",
])
def test_profile_requires_canonical_contract(endpoint):
    with pytest.raises(ValidationError):
        profile(endpoint)


def test_profile_strict_and_uses_credential_alias():
    assert profile(credential_alias="TEST_APP").model_dump()["credential_alias"] == "TEST_APP"
    for values in ({"idempotency_header": "true"}, {"output_field": "usage"},
                   {"credential_alias": "unset ME"}, {"credential_alias": "ENDPOINTS_TEST_APP"},
                   {"bearer_token": "test-only"}):
        with pytest.raises(ValidationError):
            profile(**values)


def test_authorization_is_exact_and_fixture_permission_is_explicit(monkeypatch):
    spec = profile()
    monkeypatch.setenv(APPROVED_ENDPOINTS, spec.endpoint)
    with pytest.raises(HttpTargetError, match="http_destination_denied"):
        authorize_target(spec)
    allow(monkeypatch, spec.endpoint)
    authorize_target(spec)
    monkeypatch.setenv(APPROVED_ENDPOINTS, spec.endpoint + "-other")
    with pytest.raises(HttpTargetError, match="http_destination_denied"):
        authorize_target(spec)
    monkeypatch.setenv(APPROVED_ENDPOINTS, HTTPS_ENDPOINT)
    with pytest.raises(HttpTargetError, match="http_destination_denied"):
        authorize_target(profile(HTTPS_ENDPOINT, budget_mode="fixture-accounted"))


def test_validation_never_posts_and_dispatch_checks_current_credential(monkeypatch):
    spec = profile(credential_alias="TEST_APP")
    allow(monkeypatch, spec.endpoint)
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    with pytest.raises(HttpTargetError, match="http_credential_unavailable"):
        validate_target(spec)
    monkeypatch.setenv(TEST_CREDENTIAL_ENDPOINTS, spec.endpoint)
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", "abcdefg")
    with pytest.raises(HttpTargetError, match="http_credential_unavailable"):
        validate_target(spec)
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", "local-fixture-value")
    assert validate_target(spec) is None
    monkeypatch.delenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP")
    result = HttpTarget(spec).send(*request_and_case())
    assert (result.outcome, result.error_class, result.http_status_class) == ("ERROR", "http_credential_unavailable", None)


def test_runtime_credential_is_scoped_to_the_exact_endpoint(monkeypatch):
    first = HTTPS_ENDPOINT + "-limited"
    spec = profile(HTTPS_ENDPOINT, credential_alias="TEST_APP")
    allow(monkeypatch, f"{first},{spec.endpoint}")
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", "local-fixture-value")
    monkeypatch.setenv(TEST_CREDENTIAL_ENDPOINTS, first)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: pytest.fail("unexpected DNS"))
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    with pytest.raises(HttpTargetError, match="http_credential_unavailable"):
        validate_target(spec)
    assert HttpTarget(spec).send(*request_and_case()).error_class == "http_credential_unavailable"


def public_resolution(host, port, *args, **kwargs):
    assert (host, port) == ("app.example.test", 8443)
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def test_https_pins_resolved_address_and_sets_original_host_and_sni(monkeypatch):
    spec = profile(HTTPS_ENDPOINT, credential_alias="TEST_APP", idempotency_header=True, request_field="question",
                   output_field="answer")
    allow(monkeypatch, spec.endpoint)
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", "local-fixture-value")
    monkeypatch.setenv(TEST_CREDENTIAL_ENDPOINTS, spec.endpoint)
    monkeypatch.setattr(socket, "getaddrinfo", public_resolution)

    def handle(request):
        assert request.url == httpx.URL("https://93.184.216.34:8443/eval/complete")
        assert request.headers["host"] == "app.example.test:8443"
        assert request.extensions["sni_hostname"] == "app.example.test"
        assert request.headers["authorization"] == "Bearer local-fixture-value"
        assert request.headers["idempotency-key"] == "attempt_1"
        assert request.headers["accept-encoding"] == "identity"
        assert request.method == "POST"
        assert json.loads(request.content) == {"question": "fixture prompt"}
        return httpx.Response(200, json={"answer": {"label": "yes"}, "usage": {"input_tokens": 4, "output_tokens": 2}})

    mock_http(monkeypatch, handle)
    target = HttpTarget(spec)
    response = target.send(*request_and_case(task_type="extraction"))
    assert response.outcome == "OK" and response.http_status_class == "2xx"
    assert response.dispatch_started is True
    assert json.loads(response.output) == {"label": "yes"}
    assert response.usage.model_dump() == {"input_tokens": 4, "output_tokens": 2, "provenance": "reported"}
    assert response.simulated is False
    assert target.lookup_receipt("attempt_1") is None


def test_mixed_resolution_denies_validation_and_dispatch(monkeypatch):
    spec = profile(HTTPS_ENDPOINT)
    allow(monkeypatch, spec.endpoint)
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *args, **kwargs: [
        *public_resolution(host, port), (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("fd00::1", port, 0, 0)),
    ])
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    with pytest.raises(HttpTargetError, match="http_destination_denied"):
        validate_target(spec)
    assert HttpTarget(spec).send(*request_and_case()).error_class == "http_destination_denied"


def test_tls_failure_normalizes_error_without_provider_details(monkeypatch):
    allow(monkeypatch, HTTPS_ENDPOINT)
    monkeypatch.setattr(socket, "getaddrinfo", public_resolution)

    def handle(request):
        raise httpx.ConnectError("untrusted TLS details", request=request) from ssl.SSLCertVerificationError()

    mock_http(monkeypatch, handle)
    result = HttpTarget(profile(HTTPS_ENDPOINT)).send(*request_and_case())
    assert (result.outcome, result.error_class, result.http_status_class) == ("ERROR", "http_tls_error", None)
    assert "untrusted" not in result.model_dump_json()


def test_runtime_credential_echo_is_never_returned(monkeypatch):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    marker = "local-sensitive-fixture-value"
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_TOKEN_TEST_APP", marker)
    monkeypatch.setenv(TEST_CREDENTIAL_ENDPOINTS, LOOPBACK_ENDPOINT)
    mock_http(monkeypatch, lambda _: httpx.Response(200, json={"output": {"echo": marker}}))
    result = HttpTarget(profile(credential_alias="TEST_APP")).send(*request_and_case(task_type="extraction"))
    assert (result.outcome, result.error_class, result.http_status_class) == ("ERROR", "http_response_contract", "2xx")
    assert marker not in result.model_dump_json()


def test_other_runtime_secret_echo_is_never_returned(monkeypatch):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    marker = "controlled-operator-fixture-marker"
    monkeypatch.setenv("EVALOPS_OPERATOR_TOKEN", marker)
    mock_http(monkeypatch, lambda _: httpx.Response(200, json={"output": marker}))
    result = HttpTarget(profile()).send(*request_and_case())
    assert (result.outcome, result.error_class, result.http_status_class) == ("ERROR", "http_response_contract", "2xx")
    assert marker not in result.model_dump_json()


def test_structured_response_checks_decoded_values_and_keys_for_runtime_secrets(monkeypatch):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    marker = 'fixture-"operator-secret'
    monkeypatch.setenv("EVALOPS_OPERATOR_TOKEN", marker)
    response = {"output": {"label": [{marker: "value"}]}}
    mock_http(monkeypatch, lambda _: httpx.Response(200, json=response))
    result = HttpTarget(profile()).send(*request_and_case(task_type="extraction"))
    assert (result.outcome, result.error_class, result.output) == ("ERROR", "http_response_contract", None)


def test_rendered_prompt_with_runtime_secret_is_rejected_before_dns(monkeypatch):
    allow(monkeypatch, HTTPS_ENDPOINT)
    marker = "fixture-operator-secret"
    monkeypatch.setenv("EVALOPS_OPERATOR_TOKEN", marker)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: pytest.fail("unexpected DNS"))
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    result = HttpTarget(profile(HTTPS_ENDPOINT)).send(*request_and_case(prompt=f"fixture prompt with {marker}"))
    assert (result.outcome, result.error_class, result.dispatch_started) == ("ERROR", "http_request_contract", False)


def test_dispatch_fence_runs_after_dns_and_propagates_caller_error(monkeypatch):
    allow(monkeypatch, HTTPS_ENDPOINT)
    resolved = []

    def resolve(*args, **kwargs):
        resolved.append(True)
        return public_resolution(*args, **kwargs)

    def fence():
        assert resolved == [True]
        raise TimeoutError("own fence exception")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    with pytest.raises(TimeoutError, match="own fence exception"):
        HttpTarget(profile(HTTPS_ENDPOINT), before_post=fence).send(*request_and_case())


@pytest.mark.parametrize(("code", "content", "headers", "error", "status"), [
    (307, b"", {"Location": "/other"}, "http_redirect", "3xx"),
    (503, b"", {}, "http_status_error", "5xx"),
    (200, b'{"output":"yes"}', {"Content-Type": "text/plain"}, "http_response_contract", "2xx"),
    (200, b'{"output":"yes"}', {"Content-Encoding": "gzip"}, "http_response_encoding", "2xx"),
    (200, b"not json", {}, "http_response_contract", "2xx"),
    (200, b'{"output": ["yes"]}', {}, "http_response_contract", "2xx"),
    (200, b'{"output": {"label": "yes"}}', {}, "http_response_contract", "2xx"),
    (200, b'{"output":"yes","usage":{"input_tokens":true,"output_tokens":2}}', {}, "http_response_contract", "2xx"),
])
def test_http_and_contract_failures_are_normalized(monkeypatch, code, content, headers, error, status):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    requests = []

    class RawBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield content

    def handle(request):
        requests.append(request)
        return httpx.Response(code, headers={"Content-Type": "application/json; charset=UTF-8"} | headers, stream=RawBody())

    mock_http(monkeypatch, handle)
    result = HttpTarget(profile()).send(*request_and_case())
    assert len(requests) == 1
    assert (result.outcome, result.error_class, result.http_status_class, result.output) == ("ERROR", error, status, None)


def test_stream_cap_stops_reading_and_oversized_request_never_dispatches(monkeypatch):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    monkeypatch.setattr(http_target, "MAX_REQUEST_BYTES", 64)
    monkeypatch.setattr(http_target, "MAX_RESPONSE_BYTES", 20)
    requests = []

    class Oversized(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 16
            yield b"x" * 15
            pytest.fail("stream must stop at the byte cap")

    def handle(request):
        requests.append(request)
        return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=Oversized())

    mock_http(monkeypatch, handle)
    target = HttpTarget(profile())
    assert target.send(*request_and_case(prompt="x" * 100)).error_class == "http_request_too_large"
    assert not requests
    result = target.send(*request_and_case())
    assert (result.error_class, result.http_status_class) == ("http_response_too_large", "2xx")
    assert len(requests) == 1


def test_deadline_includes_blocked_dns_without_dispatch(monkeypatch):
    allow(monkeypatch, HTTPS_ENDPOINT)
    resolving = threading.Event()
    release = threading.Event()

    def resolver(*args, **kwargs):
        resolving.set()
        release.wait(2)
        return public_resolution(*args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    start = time.monotonic()
    try:
        result = HttpTarget(profile(HTTPS_ENDPOINT)).send(*request_and_case(attempt_timeout_ms=100))
        assert (result.outcome, result.error_class) == ("TIMEOUT", "timeout")
        assert result.dispatch_started is False
        assert resolving.is_set() and time.monotonic() - start < 1
    finally:
        release.set()


def test_deadline_cancels_stream_despite_intermittent_bytes(monkeypatch):
    allow(monkeypatch, LOOPBACK_ENDPOINT)
    closed = []

    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(20):
                await asyncio.sleep(0.015)
                yield b" "

        async def aclose(self):
            closed.append(True)

    mock_http(monkeypatch, lambda _: httpx.Response(200, headers={"Content-Type": "application/json"}, stream=SlowBody()))
    response = HttpTarget(profile()).send(*request_and_case(attempt_timeout_ms=100))
    assert (response.outcome, response.error_class, response.http_status_class) == ("TIMEOUT", "timeout", "2xx")
    assert response.dispatch_started is True
    assert response.latency_ms >= 80
    assert closed == [True]


def test_real_loopback_fixture_and_simulated_accounting(monkeypatch):
    requests = []

    class LocalApp(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers["Host"], payload))
            response = b'{"output": "yes", "usage": {"input_tokens": 4, "output_tokens": 2}}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, format, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), LocalApp) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host = f"127.0.0.1:{server.server_port}"
            endpoint = f"http://{host}/inference"
            allow(monkeypatch, endpoint)
            spec = profile(endpoint, budget_mode="fixture-accounted")
            validate_target(spec)
            assert not requests
            response = HttpTarget(spec).send(*request_and_case())
            assert requests == [("/inference", host, {"input": "fixture prompt"})]
            assert response.output == "yes" and response.simulated is False
            assert response.usage.provenance == "simulated"
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("address", [
    "64:ff9b::7f00:1", "2002:7f00:1::", "::ffff:93.184.216.34", "::127.0.0.1", "100.64.0.1", "169.254.169.254",
    "198.18.0.1", "fe80::1", "2001:db8::1", "224.0.0.1", "10.0.0.1", "127.0.0.1", "::1",
])
def test_every_non_public_or_translated_address_is_denied_without_dispatch(monkeypatch, address):
    allow(monkeypatch, HTTPS_ENDPOINT)
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [
        (family, socket.SOCK_STREAM, 6, "", (address, port))])
    mock_http(monkeypatch, lambda _: pytest.fail("unexpected dispatch"))
    result = HttpTarget(profile(HTTPS_ENDPOINT)).send(*request_and_case())
    assert (result.error_class, result.dispatch_started) == ("http_destination_denied", False)
