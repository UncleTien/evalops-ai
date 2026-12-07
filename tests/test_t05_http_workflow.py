"""T05 API, worker, PostgreSQL and actual loopback HTTP integration with an authored oracle."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID

import pytest

from evalops.telemetry_export import ExportConfig, preflight
from evalops.worker import StaleWorker
from tests.t02_helpers import check_ledger

pytestmark = pytest.mark.postgres

CASES = [
    {"id": "extract", "task_type": "extraction", "input": "Amber parcel, bay 7.", "split": "test",
     "source_family": "warehouse", "expected": {
         "value": {"bay": 7, "label": "amber"}, "paths": ["/bay", "/label"],
         "schema": {"type": "object", "required": ["bay", "label"], "additionalProperties": False,
                    "properties": {"bay": {"type": "integer"}, "label": {"type": "string"}}}}},
    {"id": "qa-critical", "task_type": "qa", "input": "Which shelf holds spares?", "split": "test",
     "source_family": "warehouse", "critical": True, "expected": {"answers": ["north"]}},
    {"id": "qa-operational", "task_type": "qa", "input": "Which room is open?", "split": "test",
     "source_family": "warehouse", "expected": {"answers": ["studio"]}},
    {"id": "qa-stable", "task_type": "qa", "input": "Which signal means ready?", "split": "test",
     "source_family": "warehouse", "expected": {"answers": ["green"]}},
]
# Standalone application responses keyed by the wire input. The handler never sees a dataset or answer key.
APP_RESPONSES = {
    "Warehouse: Amber parcel, bay 7.": {"bay": 7, "label": "amber"},
    "Warehouse: Which shelf holds spares?": "north",
    "Warehouse: Which room is open?": "studio",
    "Warehouse: Which signal means ready?": "green",
}
AUTH_VALUE = "fixture-only-bearer-value"
PRIVATE_ERROR_DETAIL = "fixture-only-untrusted-diagnostic"
HTTP_METRICS = ["exact-match", "schema-validity", "field-accuracy"]
APPROVED = "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS"
AUTH_ENV = "EVALOPS_HTTP_TARGET_TOKEN_WAREHOUSE"
AUTH_URLS = "EVALOPS_HTTP_TARGET_TOKEN_ENDPOINTS_WAREHOUSE"


class WarehouseFixture:
    def __init__(self):
        self.requests = []
        self.release_delayed_response = threading.Event()
        app = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                auth = self.headers.get("Authorization")
                app.requests.append((self.path, payload, auth, self.headers.get("Idempotency-Key")))
                request = payload.get("question")
                if auth != f"Bearer {AUTH_VALUE}":
                    self.reply(401, {"diagnostic": PRIVATE_ERROR_DETAIL})
                    return
                if request not in APP_RESPONSES or set(payload) != {"question"}:
                    self.reply(400, {"diagnostic": PRIVATE_ERROR_DETAIL})
                    return
                if request == "Warehouse: Amber parcel, bay 7.":
                    match self.path:
                        case "/delayed":
                            app.release_delayed_response.wait(timeout=5)
                        case "/disconnected":
                            self.close_connection = True
                            return
                        case "/client-error":
                            self.reply(401, {"diagnostic": PRIVATE_ERROR_DETAIL})
                            return
                        case "/redirect":
                            self.reply(302, {}, location=app.url("/v1"))
                            return
                        case "/missing-output":
                            self.reply(200, {"diagnostic": PRIVATE_ERROR_DETAIL})
                            return
                if self.path == "/v2" and request == "Warehouse: Which room is open?":
                    self.reply(503, {"diagnostic": PRIVATE_ERROR_DETAIL})
                    return
                output = APP_RESPONSES[request]
                if self.path == "/v2" and request == "Warehouse: Which shelf holds spares?":
                    output = "south"
                if self.path == "/invalid" and request == "Warehouse: Amber parcel, bay 7.":
                    output = ["not an object"]
                if self.path == "/oversized" and request == "Warehouse: Amber parcel, bay 7.":
                    output = "a" * (128 * 1024)
                response = {"answer": output, "diagnostic": PRIVATE_ERROR_DETAIL}
                if self.path != "/no-usage":
                    response["usage"] = {"input_tokens": 4, "output_tokens": 2}
                self.reply(200, response)

            def do_GET(self):
                app.requests.append((self.path, None, self.headers.get("Authorization"), None))
                self.reply(405, {})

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
                    pass  # The timeout case closes before the held response is delivered.

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}{path}"


@pytest.fixture
def warehouse(monkeypatch):
    app = WarehouseFixture()
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK", "1")
    endpoints = ",".join(app.url(p) for p in (
        "/v1", "/v2", "/delayed", "/no-usage", "/invalid", "/client-error", "/disconnected", "/redirect",
        "/missing-output", "/oversized",
    ))
    monkeypatch.setenv(APPROVED, endpoints)
    monkeypatch.setenv(AUTH_URLS, endpoints)
    monkeypatch.setenv(AUTH_ENV, AUTH_VALUE)
    app.thread.start()
    try:
        yield app
    finally:
        app.release_delayed_response.set()
        app.server.shutdown()
        app.server.server_close()
        app.thread.join(timeout=2)


@pytest.fixture(scope="module")
def warehouse_dataset(env):
    imported = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t05-warehouse", "title": "Warehouse HTTP fixture", "format": "json",
        "content": json.dumps(CASES), "mode": "commit",
    })
    assert imported.status_code == 201, imported.text
    version = imported.json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{version['id']}/freeze",
                             json={"expected_checksum": version["checksum"]})
    assert frozen.status_code == 200, frozen.text
    return frozen.json()["id"]


def request_body(env, dataset, warehouse, *, path="/v1", revision="1", budget_mode="fixture-accounted", **execution):
    body = env.body({}, metrics=HTTP_METRICS, version_id=dataset, **execution)
    body["target"] = {
        "adapter": "external-http", "adapter_version": "1", "target_id": "warehouse", "revision": revision,
        "endpoint": warehouse.url(path), "request_field": "question", "output_field": "answer",
        "credential_alias": "WAREHOUSE", "idempotency_header": True, "budget_mode": budget_mode,
    }
    body["prompt_template"] = "Warehouse: {input}"
    return body


def report_cases(report):
    return {row["case_id"]: row for row in report["cases"]}


def quality(case, metric):
    return next((result["status"], result["score"]) for result in case["evaluation"] if result["metric"] == metric)


def test_http_application_revision_runs_with_independent_case_oracle(env, warehouse_dataset, warehouse):
    baseline_body = request_body(env, warehouse_dataset, warehouse)
    validation = env.client.post("/v1/targets/warehouse/validate", json=baseline_body["target"])
    assert validation.status_code == 200, validation.text
    assert validation.json()["valid"] is True
    assert warehouse.requests == []  # Authorization preflight initiates no POST.
    baseline = env.create(baseline_body)
    env.run(baseline["id"])
    control = env.report(baseline["id"])
    assert control["evidence_class"] == "http-fixture-synthetic"
    assert control["job"]["completion"] == "COMPLETE"
    base_cases = report_cases(control)
    assert {case_id: quality(base_cases[case_id], "exact-match") for case_id in base_cases if case_id != "extract"} == {
        "qa-critical": ("PASS", 1.0), "qa-operational": ("PASS", 1.0), "qa-stable": ("PASS", 1.0),
    }
    assert quality(base_cases["extract"], "schema-validity") == ("PASS", 1.0)
    assert quality(base_cases["extract"], "field-accuracy") == ("PASS", 1.0)
    assert json.loads(base_cases["extract"]["attempts"][0]["output"]) == {"bay": 7, "label": "amber"}
    for item in base_cases.values():
        [attempt] = item["attempts"]
        assert (attempt["target_status"], attempt["output_provenance"], attempt["latency_provenance"]) == (
            "OK", "external-http", "measured-wall",
        )
        assert attempt["latency_ms"] >= 0
        assert attempt["cost_provenance"] == "SIMULATED"
    assert control["budget"]["actual_billed_micro"] == 0
    assert control["budget"]["simulated_spent_micro"] == 20  # 4 * ((4 * 0.5) + (2 * 1.5))
    assert env.account(baseline["id"])["held"] == 0
    check_ledger(env, baseline["id"])

    candidate_body = request_body(env, warehouse_dataset, warehouse, path="/v2", revision="2", max_attempts=3)
    candidate = env.create(candidate_body)
    assert candidate["manifest_checksum"] != baseline["manifest_checksum"]
    env.run(candidate["id"])
    result = env.report(candidate["id"])
    cases = report_cases(result)
    assert quality(cases["qa-critical"], "exact-match") == ("FAIL", 0.0)
    assert quality(cases["qa-operational"], "exact-match") == ("TARGET_ERROR", None)
    assert quality(cases["qa-stable"], "exact-match") == ("PASS", 1.0)
    [failure] = cases["qa-operational"]["attempts"]
    assert (failure["target_status"], failure["error_class"], failure["output"], failure["cost_provenance"]) == (
        "ERROR", "http_status_error", None, "UNKNOWN",
    )
    assert result["budget"]["simulated_spent_micro"] == 15
    assert result["budget"]["held_unknown_micro"] == 110
    check_ledger(env, candidate["id"])

    assert [path for path, *_ in warehouse.requests] == ["/v1"] * 4 + ["/v2"] * 4
    all_attempt_ids = [
        item["attempts"][0]["attempt_id"] for report in (control, result) for item in report["cases"]
    ]
    assert [idempotency_key for _, _, _, idempotency_key in warehouse.requests] == all_attempt_ids
    assert all(auth == f"Bearer {AUTH_VALUE}" for _, _, auth, _ in warehouse.requests)
    assert [payload for _, payload, _, _ in warehouse.requests] == [
        {"question": "Warehouse: Amber parcel, bay 7."},
        {"question": "Warehouse: Which shelf holds spares?"},
        {"question": "Warehouse: Which room is open?"},
        {"question": "Warehouse: Which signal means ready?"},
    ] * 2

    policy = env.client.post("/v1/gate-policies", json={
        "policy_key": "t05-warehouse", "version": 1, "kind": "fixture", "description": "Warehouse fixture comparison",
        "required_metrics": ["exact-match"], "compatibility": {"allowed_changed_axes": ["target"]},
        "rules": [{"id": "critical", "type": "no_critical_regression"}],
    })
    assert policy.status_code == 201, policy.text
    approval_body = {
        "scope_key": "warehouse-fixture", "experiment_id": baseline["id"], "actor": "fixture-operator",
        "reason": "Local warehouse fixture baseline", "purpose": "test-fixture-setup", "confirm": "approve-baseline",
    }
    intended_release = env.client.post("/v1/baselines", json={**approval_body, "purpose": "release-baseline"})
    assert intended_release.status_code == 409, intended_release.text
    baseline_response = env.client.post("/v1/baselines", json=approval_body)
    assert baseline_response.status_code == 201, baseline_response.text
    gate_request = {"baseline_approval_id": baseline_response.json()["approval_id"],
                    "candidate_experiment_id": candidate["id"], "policy_key": "t05-warehouse", "policy_version": 1}
    comparison_response = env.client.post("/v1/comparisons", json=gate_request)
    assert comparison_response.status_code == 200, comparison_response.text
    comparison = comparison_response.json()
    assert comparison["compatibility"]["compatible"] is True
    assert comparison["compatibility"]["changed_axes"] == ["target"]
    scores = comparison["comparison"]["metrics"]["exact-match"]
    assert scores["case_ids"]["regressed"] == ["qa-critical"]
    assert scores["case_ids"]["operational_regression"] == ["qa-operational"]
    assert scores["counts"]["still_pass"] == 1
    assert scores["paired_delta"] == -0.5
    assert scores["pair_coverage"] == pytest.approx(2 / 3)
    response = env.client.post("/v1/gates/evaluate", json=gate_request)
    assert response.status_code == 201, response.text
    gate = response.json()
    assert (gate["verdict"], gate["exit_code"], gate["release_eligible"]) == ("FAIL", 10, False)
    replay = env.client.post(f"/v1/gate-reports/{gate['report_id']}/replay", json={})
    assert replay.status_code == 200, replay.text
    assert replay.json()["identical"] is True
    assert replay.json()["replayed_digest"] == gate["report_digest"]
    telemetry = env.client.get(f"/v1/experiments/{candidate['id']}/telemetry")
    assert telemetry.status_code == 200, telemetry.text
    observations = [observation for observation in telemetry.json()["observations"]
                    if observation["attributes"].get("evalops.http.status_class")]
    assert sorted(obs["attributes"]["evalops.http.status_class"] for obs in observations) == ["2xx"] * 3 + ["5xx"]
    assert all(obs["attributes"]["evalops.latency_ms.wall"] >= 0 for obs in observations)
    artifacts = json.dumps([baseline, candidate, result, comparison, gate, telemetry.json()])
    assert AUTH_VALUE not in artifacts and PRIVATE_ERROR_DETAIL not in artifacts
    assert "Warehouse: Amber parcel, bay 7." not in telemetry.text
    delivery_config = ExportConfig(warehouse.url(""), "fixture-public", "fixture-private")
    export_plan = preflight(env.sessions, UUID(candidate["id"]), delivery_config)
    assert export_plan["violations"] == ["http_target_telemetry_local_only"]
    assert export_plan["observations"] == len(telemetry.json()["observations"])
    assert len(warehouse.requests) == 8


@pytest.mark.parametrize(("path", "budget_mode", "usage_reported"), [
    ("/v1", "evaluation-only", True), ("/no-usage", "fixture-accounted", False),
])
def test_http_unknown_cost_is_held_and_quality_is_scored(env, warehouse_dataset, warehouse, path, budget_mode,
                                                        usage_reported):
    experiment = env.create(request_body(env, warehouse_dataset, warehouse, path=path, budget_mode=budget_mode))["id"]
    env.run(experiment)
    report = env.report(experiment)
    assert report["job"]["completion"] == "COMPLETE"
    assert report["budget"]["simulated_spent_micro"] == 0
    if budget_mode == "evaluation-only":
        assert report["budget"]["actual_billed_micro"] is None
    assert report["budget"]["held_unknown_micro"] == 440
    for item in report["cases"]:
        [attempt] = item["attempts"]
        assert (attempt["target_status"], attempt["cost_provenance"], attempt["cost_micro"]) == ("OK", "UNKNOWN", None)
        if usage_reported:
            assert (attempt["usage"]["input_tokens"], attempt["usage"]["output_tokens"]) == (4, 2)
        else:
            assert attempt["usage"] is None
    assert quality(report_cases(report)["qa-critical"], "exact-match") == ("PASS", 1.0)
    check_ledger(env, experiment)
    if budget_mode == "evaluation-only":
        attempt = report["cases"][0]["attempts"][0]["attempt_id"]
        result = env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt}/reconcile",
                                 json={"actual_micro_usd": 1, "reason": "No trusted billing contract"})
        assert result.status_code == 409
        assert result.json()["error"]["code"] == "evaluation_only_reconciliation_unsupported"
        assert env.account(experiment)["held"] == 440


def test_timeout_before_http_dispatch_releases_reservation(env, warehouse_dataset, warehouse, monkeypatch):
    async def stalled_resolution(_):
        await asyncio.sleep(1)

    monkeypatch.setattr("evalops.http_target._resolve", stalled_resolution)
    body = request_body(env, warehouse_dataset, warehouse, attempt_timeout_ms=40)
    experiment = env.create(body)["id"]
    env.run(experiment)
    report = env.report(experiment)
    assert warehouse.requests == []
    for item in report["cases"]:
        [attempt] = item["attempts"]
        assert (attempt["target_status"], attempt["error_class"], attempt["cost_provenance"]) == ("TIMEOUT", "timeout", "NONE")
    assert report["budget"]["held_unknown_micro"] == 0
    assert [event["kind"] for event in report["budget"]["events"]] == ["RESERVE", "RELEASE"] * 4


@pytest.mark.parametrize(("revoked", "status", "error"), [
    ("endpoint", 403, "http_destination_denied"),
    ("credential", 422, "http_credential_unavailable"),
    ("credential-endpoint", 422, "http_credential_unavailable"),
])
def test_worker_rechecks_authorization_after_preflight(env, warehouse_dataset, warehouse, monkeypatch,
                                                      revoked, status, error):
    body = request_body(env, warehouse_dataset, warehouse)
    response = env.client.post("/v1/targets/warehouse/validate", json=body["target"])
    assert response.status_code == 200, response.text
    experiment = env.create(body)["id"]
    if revoked == "endpoint":
        monkeypatch.setenv(APPROVED, warehouse.url("/v2"))
    elif revoked == "credential":
        monkeypatch.delenv(AUTH_ENV)
    else:
        monkeypatch.setenv(AUTH_URLS, warehouse.url("/v2"))
    response = env.client.post("/v1/targets/warehouse/validate", json=body["target"])
    assert response.status_code == status and response.json()["error"]["code"] == error, response.text
    env.run(experiment)
    assert warehouse.requests == []
    report = env.report(experiment)
    events = report["budget"]["events"]
    for item in report["cases"]:
        [attempt] = item["attempts"]
        assert (attempt["state"], attempt["error_class"], attempt["cost_provenance"]) == ("SETTLED", error, "NONE")
        metric = "schema-validity" if item["case_id"] == "extract" else "exact-match"
        assert quality(item, metric) == ("TARGET_ERROR", None)
        assert [event["kind"] for event in events if event["attempt_id"] == attempt["attempt_id"]] == [
            "RESERVE", "RELEASE",
        ]
    assert report["budget"]["ledger_consistent"] is True
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": 0}


@pytest.mark.parametrize(("path", "expected_status", "error_class"), [
    ("/delayed", "TIMEOUT", "timeout"),
    ("/invalid", "ERROR", "http_response_contract"),
    ("/missing-output", "ERROR", "http_response_contract"),
    ("/client-error", "ERROR", "http_status_error"),
    ("/redirect", "ERROR", "http_redirect"),
    ("/oversized", "ERROR", "http_response_too_large"),
    ("/disconnected", "ERROR", "http_transport_error"),
])
def test_http_bad_response_is_typed_and_never_automatically_retried(env, warehouse_dataset, warehouse,
                                                                    path, expected_status, error_class):
    body = request_body(env, warehouse_dataset, warehouse, path=path, attempt_timeout_ms=300, max_attempts=3)
    experiment = env.create(body)["id"]
    env.run(experiment)
    assert [request[0] for request in warehouse.requests] == [path] * 4
    extract = report_cases(env.report(experiment))["extract"]
    [attempt] = extract["attempts"]
    assert (attempt["target_status"], attempt["error_class"], attempt["cost_provenance"]) == (
        expected_status, error_class, "UNKNOWN",
    )
    assert quality(extract, "schema-validity") == ("TARGET_ERROR", None)
    assert env.account(experiment)["held"] == 110
    check_ledger(env, experiment)


@pytest.mark.parametrize(("cancel_at", "posts", "extract_state", "spent"), [
    ("after_intent", 0, "CANCELLED", 0), ("after_send", 1, "SETTLED", 5),
])
def test_http_cancel_blocks_new_posts_and_preserves_dispatched_work(env, warehouse_dataset, warehouse,
                                                                    cancel_at, posts, extract_state, spent):
    experiment = env.create(request_body(env, warehouse_dataset, warehouse))["id"]

    def cancel(point, _):
        if point == cancel_at:
            response = env.client.post(f"/v1/experiments/{experiment}/cancel", json={})
            assert response.status_code == 200, response.text
            assert response.json()["job"]["state"] == "CANCEL_REQUESTED"

    env.run(experiment, env.worker(fault=cancel))
    assert env.job(experiment)["state"] == "CANCELLED"
    assert len(warehouse.requests) == posts
    assert env.item_states(experiment) == {
        "extract/0": extract_state, "qa-critical/0": "CANCELLED", "qa-operational/0": "CANCELLED", "qa-stable/0": "CANCELLED",
    }
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": spent, "held": 0}
    check_ledger(env, experiment)


def test_http_stale_dispatch_is_held_and_fenced_from_late_settlement(env, warehouse_dataset, warehouse):
    experiment = env.create(request_body(env, warehouse_dataset, warehouse))["id"]

    def transfer_after_post(point, _):
        if point == "after_send":
            env.expire_lease(experiment)
            env.run(experiment, env.worker(worker_id="recovery-worker"))

    stale_worker = env.worker(worker_id="stale-http-worker", fault=transfer_after_post)
    claim = stale_worker.claim(only=UUID(experiment))
    assert claim is not None
    with pytest.raises(StaleWorker):
        stale_worker.run_claim(claim)
    assert env.job(experiment)["state"] == "INTERRUPTED"
    assert env.job(experiment)["fence"] == claim.fence + 1
    assert [request[1]["question"] for request in warehouse.requests] == list(APP_RESPONSES)
    extract = report_cases(env.report(experiment))["extract"]
    assert extract["state"] == "AMBIGUOUS"
    [attempt] = extract["attempts"]
    assert (attempt["state"], attempt["error_class"], attempt["cost_provenance"], attempt["output"]) == (
        "AMBIGUOUS", "ambiguous_dispatch", "UNKNOWN", None,
    )
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 15, "held": 110}
    check_ledger(env, experiment)
