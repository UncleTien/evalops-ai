"""T06 gateway: API, worker, PostgreSQL and a loopback provider fixture with an authored contract and oracle.

The fixture is written from the provider's documented response shapes. It never reads the implementation.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID

import pytest

from evalops.telemetry_export import ExportConfig, preflight
from evalops.worker import StaleWorker
from tests.t02_helpers import check_ledger

pytestmark = pytest.mark.postgres

CASES = [
    {"id": "c-ext", "task_type": "extraction", "input": "Item: lamp, qty 3.", "split": "test", "source_family": "stock",
     "expected": {"value": {"item": "lamp", "qty": 3}, "paths": ["/item", "/qty"],
                  "schema": {"type": "object", "required": ["item", "qty"], "additionalProperties": False,
                             "properties": {"item": {"type": "string"}, "qty": {"type": "integer"}}}}},
    {"id": "c-qa1", "task_type": "qa", "input": "Which planet is red?", "split": "test", "source_family": "stock",
     "critical": True, "expected": {"answers": ["mars"]}},
    {"id": "c-qa2", "task_type": "qa", "input": "Capital of France?", "split": "test", "source_family": "stock",
     "expected": {"answers": ["paris"]}},
    {"id": "c-qa3", "task_type": "qa", "input": "Largest ocean?", "split": "test", "source_family": "stock",
     "expected": {"answers": ["pacific"]}},
]
ANSWERS = {  # keyed by the user message the template renders: "Q: <input>"
    "Q: Item: lamp, qty 3.": '{"item": "lamp", "qty": 3}', "Q: Which planet is red?": "mars",
    "Q: Capital of France?": "paris", "Q: Largest ocean?": "pacific",
}
FIXTURE_CREDENTIAL = "fixture-llm-credential-0001"
MODELS = "fixture/model-a,fixture/model-b"
METRICS = ["exact-match", "schema-validity", "field-accuracy"]
PATHS = ("ok", "ok2", "no-cost", "no-usage", "truncated", "auth", "rate", "bad-gateway", "body-error", "malformed",
         "over-cost", "leak", "delayed", "redirect", "eq-res", "over-last", "ok2-over-last", "over-slow", "wrong-model", "wrong-first", "no-provider", "filtered", "toolcall", "no-model", "empty", "judge")
# Prices: 0.5 and 1.5 USD per million tokens. Reservation = ceil(200*0.5) + ceil(40*1.5) = 100 + 60 = 160 micro-USD.
# Usage (10, 3) computes to ceil(5.0) + ceil(4.5) = 10. A reported cost of 0.000012 USD is 12 micro-USD.
RESERVATION = 160


def completion(content, *, usage=(10, 3), cost=None, finish="stop", model="fixture/model-a-2026-01", host="FixtureHost"):
    document = {"id": "gen-fixture-1", "model": model, "provider": host,
                "choices": [{"finish_reason": finish, "native_finish_reason": "stop",
                             "message": {"role": "assistant", "content": content}}]}
    if host is None:
        del document["provider"]
    if usage is not None:
        document["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": sum(usage)}
        if cost is not None:
            document["usage"]["cost"] = cost
    return document


class ProviderFixture:
    def __init__(self):
        self.requests = []
        self.release = threading.Event()
        app = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                app.requests.append((self.path, payload, self.headers.get("Authorization")))
                if self.headers.get("Authorization") != f"Bearer {FIXTURE_CREDENTIAL}":
                    return self.reply(401, {"error": {"code": 401, "message": "No auth"}})
                if self.path == "/judge":
                    return self.reply(200, completion('{"score": 4, "rationale": "fixture opinion", "evidence": ["output"]}',
                                                      usage=(30, 12), cost=0.000033))
                user = payload["messages"][-1]["content"]
                answer = ANSWERS[user]
                name = self.path.strip("/")
                if name in ("ok2", "ok2-over-last") and user == "Q: Which planet is red?":
                    answer = "venus"
                responses = {
                    "ok": lambda: completion(answer, cost=0.000012),
                    "ok2": lambda: completion(answer, cost=0.000012, model="fixture/model-b"),
                    "no-cost": lambda: completion(answer),
                    "no-usage": lambda: completion(answer, usage=None),
                    "truncated": lambda: completion(answer[:2], usage=(10, 40), finish="length"),
                    "over-cost": lambda: completion(answer, cost=1.0),
                    "eq-res": lambda: completion(answer, cost=0.00016),
                    "over-last": lambda: completion(answer, cost=0.0002 if user == "Q: Largest ocean?" else 0.000012),
                    "ok2-over-last": lambda: completion(answer, model="fixture/model-b",
                                                        cost=0.0002 if user == "Q: Largest ocean?" else 0.000012),
                    "over-slow": lambda: completion(answer, cost=1.0),
                    "no-provider": lambda: completion(answer, cost=0.000012, host=None),
                    "filtered": lambda: completion("", usage=(10, 0), finish="content_filter"),
                    "toolcall": lambda: completion("", usage=(10, 3), finish="tool_calls"),
                    "empty": lambda: completion("", usage=(10, 0)),
                    "no-model": lambda: completion(answer, cost=0.000012, model=None),
                    "wrong-model": lambda: completion(answer, cost=0.000012, model="other/model-z"),
                    "wrong-first": lambda: completion('{"item": "lamp", "qty": 5}' if user == "Q: Item: lamp, qty 3." else answer,
                                                      cost=0.000012),
                    "leak": lambda: completion(f"the key is {FIXTURE_CREDENTIAL}"),
                    "malformed": lambda: {"id": "gen-x", "choices": []},
                    "body-error": lambda: {"error": {"code": 502, "message": "upstream private diagnostic"}},
                }
                if name == "auth":
                    return self.reply(401, {"error": {"code": 401, "message": "private diagnostic"}})
                if name == "rate":
                    return self.reply(429, {"error": {"code": 429, "message": "private diagnostic"}})
                if name == "bad-gateway":
                    return self.reply(502, {"error": {"code": 502, "message": "private diagnostic"}})
                if name == "redirect":
                    return self.reply(302, {}, location=app.url("/ok"))
                if name == "over-slow":
                    time.sleep(0.4)  # keeps every request in flight until all were admitted
                if name == "delayed":
                    app.release.wait(timeout=5)
                    return None
                return self.reply(200, responses[name]())

            def reply(self, status, payload, *, location=None):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                if location:
                    self.send_header("Location", location)
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}{path}"


@pytest.fixture
def provider(monkeypatch):
    app = ProviderFixture()
    monkeypatch.setenv("EVALOPS_LLM_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_ENDPOINTS", ",".join(app.url(f"/{p}") for p in PATHS))
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_MODELS", MODELS)
    monkeypatch.setenv("EVALOPS_LLM_API_KEY_FIXTURE", FIXTURE_CREDENTIAL)
    app.thread.start()
    try:
        yield app
    finally:
        app.release.set()
        app.server.shutdown()
        app.server.server_close()
        app.thread.join(timeout=2)


@pytest.fixture(scope="module")
def stock_dataset(env):
    imported = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t06-stock", "title": "T06 provider fixture", "format": "json",
        "content": json.dumps(CASES), "mode": "commit"})
    assert imported.status_code == 201, imported.text
    version = imported.json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{version['id']}/freeze", json={"expected_checksum": version["checksum"]})
    assert frozen.status_code == 200, frozen.text
    return frozen.json()["id"]


def body(env, dataset, provider, *, path="ok", model="fixture/model-a", cap=10_000, prompt=None, **execution):
    request = env.body({}, metrics=METRICS, version_id=dataset, cap=cap, max_input_tokens=200, max_output_tokens=40,
                       **execution)
    request.pop("prompt_template", None)
    request["prompt"] = prompt or {"prompt_id": "stock-qa", "version": "1", "system": "Answer tersely.",
                                   "template": "Q: {input}"}
    request["target"] = {
        "adapter": "llm-gateway", "adapter_version": "1", "provider": "openrouter", "model": model,
        "endpoint": provider.url(f"/{path}"), "credential_alias": "FIXTURE", "temperature": 0, "seed": 7,
        "pricing": {"version": "fixture-price-1", "source": "https://example.test/pricing", "verified_on": "2026-12-07",
                    "input_usd_per_million_tokens": "0.5", "output_usd_per_million_tokens": "1.5"},
    }
    return request


def cases(report):
    return {row["case_id"]: row for row in report["cases"]}


def status(case, metric):
    return next(r["status"] for r in case["evaluation"] if r["metric"] == metric)


def attempts(report):
    return [a for row in report["cases"] for a in row["attempts"]]


def run(env, dataset, provider, **kw):
    experiment = env.create(body(env, dataset, provider, **kw))
    env.run(experiment["id"])
    return experiment, env.report(experiment["id"])


def test_successful_run_uses_reported_cost_and_exact_request_contract(env, stock_dataset, provider):
    request = body(env, stock_dataset, provider)
    assert env.client.post("/v1/llm-targets/validate", json=request["target"]).json()["valid"] is True
    assert provider.requests == []  # validation sends nothing to the provider
    estimate = env.client.post("/v1/experiments/estimate", json=request).json()
    assert (estimate["worst_case_attempt_micro"], estimate["worst_case_total_micro"]) == (RESERVATION, 640)
    assert estimate["actual_billed_micro"] is None and estimate["pricing_snapshot"]["verified_on"] == "2026-12-07"
    experiment, report = run(env, stock_dataset, provider)
    assert report["evidence_class"] == "llm-fixture-synthetic" and report["job"]["completion"] == "COMPLETE"
    by_case = cases(report)
    assert [status(by_case[c], "exact-match") for c in ("c-qa1", "c-qa2", "c-qa3")] == ["PASS"] * 3
    assert status(by_case["c-ext"], "schema-validity") == "PASS" and status(by_case["c-ext"], "field-accuracy") == "PASS"
    for attempt in attempts(report):
        assert (attempt["target_status"], attempt["cost_provenance"], attempt["cost_micro"]) == ("OK", "REPORTED", 12)
        assert attempt["response_meta"]["requested_model"] == "fixture/model-a"
        assert attempt["response_meta"]["returned_model"] == "fixture/model-a-2026-01"
        assert attempt["response_meta"]["finish_reason"] == "stop"
        assert (attempt["response_meta"]["serving_provider"], attempt["response_meta"]["provider_identity"]) == (
            "FixtureHost", "reported")
        assert attempt["response_meta"]["requested_routing"] == {
            "allow_fallbacks": False, "require_parameters": True, "data_collection": "deny",
            "max_price": {"prompt": 0.5, "completion": 1.5}}
        assert attempt["response_meta"]["cost"] == {"computed_micro": 10, "reported_micro": 12, "difference_micro": 2}
        assert attempt["usage"] == {"input_tokens": 10, "output_tokens": 3, "provenance": "reported"}
    assert (report["budget"]["spent_reported_micro"], report["budget"]["spent_micro"]) == (48, 48)
    assert report["budget"]["actual_billed_micro"] is None and report["budget"]["cost_class"] == "provider-metered"
    summary = report["llm_summary"]
    assert (summary["input_tokens"], summary["output_tokens"], summary["cases_evaluated"]) == (40, 12, 4)
    assert (summary["cost_per_evaluated_case_micro"], summary["cost_mismatch_attempts"]) == (12, 4)
    assert summary["returned_models"] == ["fixture/model-a-2026-01"] and summary["operational_error_rate"] == 0
    assert env.account(experiment["id"]) == {"cap": 10_000, "reserved": 0, "spent": 48, "held": 0}
    check_ledger(env, experiment["id"])
    # The wire request: only documented fields, fixed routing, no fallback, no streaming, key only as Bearer.
    assert len(provider.requests) == 4
    for path, payload, auth in provider.requests:
        assert (path, auth) == ("/ok", f"Bearer {FIXTURE_CREDENTIAL}")
        assert set(payload) == {"model", "messages", "max_tokens", "stream", "provider", "temperature", "seed"}
        assert payload["model"] == "fixture/model-a" and payload["max_tokens"] == 40 and payload["stream"] is False
        assert payload["provider"] == {"allow_fallbacks": False, "require_parameters": True, "data_collection": "deny",
                                       "max_price": {"prompt": 0.5, "completion": 1.5}}
        assert [m["role"] for m in payload["messages"]] == ["system", "user"]
        assert payload["messages"][0]["content"] == "Answer tersely."
        assert (payload["temperature"], payload["seed"]) == (0, 7)
    manifest = env.client.get(f"/v1/experiments/{experiment['id']}").json()["manifest"]
    assert manifest["prompt"]["prompt_id"] == "stock-qa" and len(manifest["prompt"]["digest"]) == 64
    assert manifest["budget"]["pricing_snapshot"]["version"] == "fixture-price-1"
    assert manifest["target"]["capabilities"]["provider_fallback"] == "disabled"
    assert FIXTURE_CREDENTIAL not in json.dumps([report, manifest, env.client.get(f"/v1/experiments/{experiment['id']}/telemetry").json()])


def test_computed_cost_when_provider_reports_none(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="no-cost")
    assert {(a["cost_provenance"], a["cost_micro"]) for a in attempts(report)} == {("COMPUTED", 10)}
    assert (report["budget"]["spent_computed_micro"], report["budget"]["spent_reported_micro"]) == (40, 0)
    check_ledger(env, experiment["id"])


@pytest.mark.parametrize(("path", "error", "held"), [
    ("no-usage", None, 640), ("bad-gateway", "llm_provider_error", 640), ("body-error", "llm_provider_error", 640),
    ("malformed", "llm_response_contract", 640), ("leak", "llm_response_contract", 640),
])
def test_unknown_or_unbounded_cost_is_held_never_zero(env, stock_dataset, provider, path, error, held):
    experiment, report = run(env, stock_dataset, provider, path=path)
    assert env.account(experiment["id"]) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": held}
    for attempt in attempts(report):
        assert attempt["cost_provenance"] == "UNKNOWN" and attempt["cost_micro"] is None
        assert attempt["error_class"] == error
    assert report["budget"]["unreconciled_holds"] == 4
    assert report["llm_summary"]["cost_per_evaluated_case_micro"] is None
    assert FIXTURE_CREDENTIAL not in json.dumps(report) and "private diagnostic" not in json.dumps(report)
    check_ledger(env, experiment["id"])


def test_truncated_output_is_an_operational_error_with_billed_usage(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="truncated")
    for attempt in attempts(report):
        assert (attempt["target_status"], attempt["error_class"], attempt["output"]) == ("ERROR", "llm_output_truncated", None)
        assert (attempt["cost_provenance"], attempt["cost_micro"]) == ("COMPUTED", 65)  # 5 + 60
    assert status(cases(report)["c-qa1"], "exact-match") == "TARGET_ERROR"
    assert report["llm_summary"]["operational_error_rate"] == 1
    assert env.account(experiment["id"])["spent"] == 260
    check_ledger(env, experiment["id"])


@pytest.mark.parametrize(("path", "error"), [("auth", "llm_auth_failed"), ("rate", "llm_rate_limited")])
def test_provider_rejections_are_typed_never_retried_and_held_until_reconciled(env, stock_dataset, provider, path, error):
    experiment, report = run(env, stock_dataset, provider, path=path, max_attempts=3)
    assert len(provider.requests) == 4  # one POST per case: no automatic retry
    for attempt in attempts(report):
        assert (attempt["error_class"], attempt["cost_provenance"], attempt["cost_micro"]) == (error, "UNKNOWN", None)
    # No billing rule is documented for these statuses, so no zero cost is assumed.
    assert env.account(experiment["id"]) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": 640}
    first = attempts(report)[0]["attempt_id"]
    released = env.client.post(f"/v1/experiments/{experiment['id']}/attempts/{first}/reconcile",
                               json={"reason": "provider activity log shows no charge"})
    assert released.status_code == 200, released.text
    assert env.account(experiment["id"]) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": 480}
    check_ledger(env, experiment["id"])


def test_timeout_is_ambiguous_and_hold_stays_until_reconciled(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="delayed", attempt_timeout_ms=200)
    assert {(a["state"], a["error_class"], a["cost_provenance"]) for a in attempts(report)} == {
        ("AMBIGUOUS", "timeout", "UNKNOWN")}
    assert env.account(experiment["id"])["held"] == 640
    attempt = attempts(report)[0]
    reconciled = env.client.post(f"/v1/experiments/{experiment['id']}/attempts/{attempt['attempt_id']}/reconcile",
                                 json={"actual_micro_usd": 12, "reason": "provider activity log"})
    assert reconciled.status_code == 200, reconciled.text
    assert env.account(experiment["id"]) == {"cap": 10_000, "reserved": 0, "spent": 12, "held": 480}
    assert env.sql("SELECT provenance FROM budget_event WHERE kind = 'HOLD_SETTLE' AND experiment_id = :e",
                   e=experiment["id"]) == [("RECONCILED",)]
    check_ledger(env, experiment["id"])


def test_redirect_is_not_followed(env, stock_dataset, provider):
    _, report = run(env, stock_dataset, provider, path="redirect")
    assert {a["error_class"] for a in attempts(report)} == {"llm_redirect"}
    assert {path for path, *_ in provider.requests} == {"/redirect"}


def test_cap_below_one_reservation_is_refused_and_exhaustion_blocks_without_dispatch(env, stock_dataset, provider):
    refused = env.client.post("/v1/experiments", json=body(env, stock_dataset, provider, cap=RESERVATION - 1),
                              headers={"Idempotency-Key": "t06-too-small"})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "budget_below_one_attempt"
    assert provider.requests == []
    # One reservation fits. After it settles at 12 the remaining 148 cannot cover another worst case of 160.
    experiment, report = run(env, stock_dataset, provider, cap=RESERVATION)
    assert report["job"]["completion"] == "PARTIAL" and len(provider.requests) == 1
    assert sorted(env.item_states(experiment["id"]).values()) == ["BUDGET_BLOCKED"] * 3 + ["SETTLED"]
    assert env.account(experiment["id"]) == {"cap": 160, "reserved": 0, "spent": 12, "held": 0}
    check_ledger(env, experiment["id"])


def test_concurrent_admission_never_oversubscribes_a_tight_cap(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, cap=2 * RESERVATION + 10, concurrency=4)
    assert report["job"]["completion"] == "COMPLETE" and len(provider.requests) == 4
    assert env.account(experiment["id"]) == {"cap": 330, "reserved": 0, "spent": 48, "held": 0}
    check_ledger(env, experiment["id"])


@pytest.mark.parametrize(("cancel_at", "posts", "first_state", "spent"), [
    ("after_intent", 0, "CANCELLED", 0), ("after_send", 1, "SETTLED", 12),
])
def test_cancel_before_post_releases_and_admitted_post_settles_once(env, stock_dataset, provider, cancel_at, posts,
                                                                     first_state, spent):
    experiment = env.create(body(env, stock_dataset, provider))["id"]

    def cancel(point, _):
        if point == cancel_at:
            assert env.client.post(f"/v1/experiments/{experiment}/cancel", json={}).status_code == 200

    env.run(experiment, env.worker(fault=cancel))
    assert env.job(experiment)["state"] == "CANCELLED" and len(provider.requests) == posts
    assert env.item_states(experiment)["c-ext/0"] == first_state
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": spent, "held": 0}
    check_ledger(env, experiment)


def test_stale_dispatch_is_held_and_never_resent(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider))["id"]

    def transfer(point, _):
        if point == "after_send":
            env.expire_lease(experiment)
            env.run(experiment, env.worker(worker_id="recovery-worker"))

    stale = env.worker(worker_id="stale-llm-worker", fault=transfer)
    claim = stale.claim(only=UUID(experiment))
    with pytest.raises(StaleWorker):
        stale.run_claim(claim)
    assert [p["messages"][-1]["content"] for _, p, _ in provider.requests] == list(ANSWERS)  # each prompt sent once
    first = cases(env.report(experiment))["c-ext"]
    assert (first["state"], first["attempts"][0]["state"], first["attempts"][0]["cost_provenance"]) == (
        "AMBIGUOUS", "AMBIGUOUS", "UNKNOWN")
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 36, "held": RESERVATION}
    check_ledger(env, experiment)


def test_destination_model_and_credential_are_authorized_before_anything_is_sent(env, stock_dataset, provider, monkeypatch):
    request = body(env, stock_dataset, provider)
    for mutate, status_code, code in (
        (lambda r: r["target"].update(model="fixture/other"), 403, "llm_model_not_approved"),
        (lambda r: r["target"].update(endpoint=provider.url("/elsewhere")), 403, "llm_destination_denied"),
        (lambda r: r["target"].update(credential_alias="MISSING"), 422, "llm_credential_unavailable"),
    ):
        changed = json.loads(json.dumps(request))
        mutate(changed)
        response = env.client.post("/v1/experiments", json=changed, headers={"Idempotency-Key": f"auth-{code}"})
        assert (response.status_code, response.json()["error"]["code"]) == (status_code, code)
    monkeypatch.delenv("EVALOPS_LLM_ALLOW_LOOPBACK")
    assert env.client.post("/v1/llm-targets/validate", json=request["target"]).json()["error"]["code"] == "llm_destination_denied"
    assert provider.requests == []


@pytest.mark.parametrize(("mutation", "code"), [
    (lambda r: r["prompt"].update(template="Q: {input} {secret}"), 422),
    (lambda r: r.update(prompt_template="Other: {input}"), 422),
    (lambda r: r.pop("prompt"), 422),
])
def test_prompt_contract_rejects_unknown_variables_conflicts_and_missing_prompt(env, stock_dataset, provider, mutation, code):
    request = body(env, stock_dataset, provider)
    mutation(request)
    request.setdefault("prompt_template", "{input}") if "prompt" not in request else None
    assert env.client.post("/v1/experiments/estimate", json=request).status_code == code
    assert provider.requests == []


def test_prompt_needing_context_fails_when_a_case_has_none_and_system_needs_a_model_target(env, stock_dataset, provider):
    request = body(env, stock_dataset, provider, prompt={"prompt_id": "ctx", "version": "1", "template": "{context} {input}"})
    created = env.client.post("/v1/experiments", json=request, headers={"Idempotency-Key": "t06-context-missing"})
    assert (created.status_code, created.json()["error"]["code"]) == (422, "prompt_missing_context")
    mock = env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"])
    mock["prompt"] = {"prompt_id": "p", "version": "1", "system": "s", "template": "{input}"}
    assert env.client.post("/v1/experiments/estimate", json=mock).status_code == 422


def test_prompt_version_and_system_change_the_snapshot_checksum(env, stock_dataset, provider):
    digests = set()
    for version, system in (("1", "Answer tersely."), ("2", "Answer tersely."), ("1", "Answer fully.")):
        prompt = {"prompt_id": "stock-qa", "version": version, "system": system, "template": "Q: {input}"}
        experiment = env.create(body(env, stock_dataset, provider, prompt=prompt))
        digests.add(env.client.get(f"/v1/experiments/{experiment['id']}").json()["manifest"]["prompt"]["digest"])
    assert len(digests) == 3


def test_model_comparison_is_compatible_but_never_release_eligible(env, stock_dataset, provider):
    baseline, _ = run(env, stock_dataset, provider, path="ok", model="fixture/model-a")
    candidate, report = run(env, stock_dataset, provider, path="ok2", model="fixture/model-b")
    assert status(cases(report)["c-qa1"], "exact-match") == "FAIL"
    assert env.client.post("/v1/baselines", json={
        "scope_key": "t06-llm", "experiment_id": baseline["id"], "actor": "fixture-operator", "reason": "release attempt",
        "purpose": "release-baseline", "confirm": "approve-baseline"}).status_code == 409
    approved = env.client.post("/v1/baselines", json={
        "scope_key": "t06-llm", "experiment_id": baseline["id"], "actor": "fixture-operator", "reason": "fixture baseline",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert approved.status_code == 201, approved.text
    assert env.client.post("/v1/gate-policies", json={
        "policy_key": "t06-llm", "version": 1, "kind": "fixture", "description": "model comparison fixture",
        "required_metrics": ["exact-match"], "compatibility": {"allowed_changed_axes": ["target"]},
        "rules": [{"id": "critical", "type": "no_critical_regression"}]}).status_code == 201
    gate = env.client.post("/v1/gates/evaluate", json={
        "baseline_approval_id": approved.json()["approval_id"], "candidate_experiment_id": candidate["id"],
        "policy_key": "t06-llm", "policy_version": 1})
    assert gate.status_code == 201, gate.text
    result = gate.json()
    assert (result["verdict"], result["exit_code"], result["release_eligible"]) == ("FAIL", 10, False)
    replay = env.client.post(f"/v1/gate-reports/{result['report_id']}/replay", json={})
    assert replay.json()["identical"] is True


def test_telemetry_is_local_metadata_only(env, stock_dataset, provider):
    experiment, _ = run(env, stock_dataset, provider)
    telemetry = env.client.get(f"/v1/experiments/{experiment['id']}/telemetry")
    text = telemetry.text
    assert FIXTURE_CREDENTIAL not in text and "Which planet is red?" not in text and "Answer tersely." not in text
    attempts_seen = [o["attributes"] for o in telemetry.json()["observations"] if o["attributes"].get("evalops.cost_micro.reported")]
    assert len(attempts_seen) == 4
    assert all(a["evalops.target.model"] == "fixture/model-a" and a["evalops.target.mode"] == "llm" for a in attempts_seen)
    plan = preflight(env.sessions, UUID(experiment["id"]), ExportConfig(provider.url(""), "fixture-public", "fixture-private"))
    assert plan["violations"] == ["llm_target_telemetry_local_only"]


def test_serving_provider_is_recorded_only_when_the_response_states_it(env, stock_dataset, provider):
    _, stated = run(env, stock_dataset, provider, path="ok")
    assert stated["llm_summary"]["serving_providers"] == ["FixtureHost"]
    assert stated["llm_summary"]["provider_identity_unavailable"] == 0
    _, silent = run(env, stock_dataset, provider, path="no-provider")
    for attempt in attempts(silent):
        meta = attempt["response_meta"]
        assert (meta["serving_provider"], meta["provider_identity"]) == (None, "unavailable")
        assert meta["requested_model"] == "fixture/model-a" and meta["returned_model"] == "fixture/model-a-2026-01"
    assert silent["llm_summary"]["serving_providers"] == [] and silent["llm_summary"]["provider_identity_unavailable"] == 4
