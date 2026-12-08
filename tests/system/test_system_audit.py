"""T13 system audit, black box. Test IDs (SYS-nn) are referenced by docs/testing/t13_acceptance_matrix.md.

Oracles are written here from the published rules (Unicode NFC, case folding, whitespace collapsing, JSON Schema,
type-strict field comparison) and from hand-chosen outputs. The application evaluator is never imported.
"""

import hashlib
import json
import subprocess
import sys
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import jsonschema
import pytest
import rfc8785

from tests.system.harness import OWNER, REVIEWER, ROOT, System, free_port

pytestmark = pytest.mark.postgres

SCHEMA = {"type": "object", "required": ["name", "count"], "additionalProperties": False,
          "properties": {"name": {"type": "string"}, "count": {"type": "integer"}}}


def qa(case_id, answer, critical=False):
    return {"id": case_id, "task_type": "qa", "input": f"question {case_id}", "split": "test", "source_family": case_id,
            "critical": critical, "expected": {"answers": [answer]}}


def extraction(case_id, name, count):
    return {"id": case_id, "task_type": "extraction", "input": f"extract {case_id}", "split": "test",
            "source_family": case_id,
            "expected": {"value": {"name": name, "count": count}, "paths": ["/name", "/count"], "schema": SCHEMA}}


CASES = [qa("q-exact", "Blue Sky", critical=True), qa("q-case", "Blue Sky"), qa("q-space", "Blue Sky"),
         qa("q-unicode", "caf\u00e9"), qa("q-wrong", "Blue Sky"), extraction("x-good", "bolt", 3),
         extraction("x-type", "bolt", 3), extraction("x-extra", "bolt", 3), extraction("x-broken", "bolt", 3)]
# Hand-chosen target outputs that separate the metrics from each other.
OUTPUTS = {
    "q-exact": "Blue Sky", "q-case": "blue sky", "q-space": "  Blue   Sky ", "q-unicode": "cafe\u0301",
    "q-wrong": "Red Sky", "x-good": '{"name": "bolt", "count": 3}', "x-type": '{"name": "bolt", "count": "3"}',
    "x-extra": '{"name": "bolt", "count": 3, "more": 1}', "x-broken": "{not json",
}
# Expected (exact, normalized) for QA and (schema, field share) for extraction, written by hand.
BY_HAND = {
    "q-exact": (1, 1), "q-case": (0, 1), "q-space": (0, 1), "q-unicode": (0, 1), "q-wrong": (0, 0),
    "x-good": (1, 1.0), "x-type": (0, 0.5), "x-extra": (0, 1.0), "x-broken": (0, None),
}


def normal(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", unicodedata.normalize("NFC", value).casefold()).split())


def oracle(case: dict, output: str) -> dict:
    if case["task_type"] == "qa":
        answers = case["expected"]["answers"]
        return {"exact-match": float(output in answers),
                "normalized-exact-match": float(normal(output) in [normal(a) for a in answers])}
    try:
        value = json.loads(output)
    except ValueError:
        return {"schema-validity": 0.0, "field-accuracy": None}
    valid = jsonschema.Draft202012Validator(case["expected"]["schema"]).is_valid(value)
    expected = case["expected"]["value"]
    hits = sum(1 for key in ("name", "count")
               if type(value.get(key)) is type(expected[key]) and value.get(key) == expected[key])
    return {"schema-validity": float(valid), "field-accuracy": hits / 2}


METRICS = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]


@pytest.fixture
def own_database():
    """A separate empty database, for tests that run their own server or change the schema."""
    done = subprocess.run([sys.executable, "scripts/new_test_db.py"], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture(scope="module")
def system(fresh_database_url, tmp_path_factory):
    instance = System(fresh_database_url, tmp_path_factory.mktemp("logs"))
    yield instance
    instance.close()


@pytest.fixture(scope="module")
def dataset(system):
    return system.dataset("audit-set", CASES)


def request(dataset, outputs=None, *, name="audit run", cap=100_000, metrics=METRICS, **execution):
    scripted = {"default": [{"kind": "correct"}],
                "cases": {case_id: [[{"kind": "fixed", "output": text}]] for case_id, text in (outputs or {}).items()}}
    return {"name": name, "dataset_version_id": dataset["id"], "metrics": metrics,
            "target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario": scripted},
            "execution": {"max_input_tokens": 100, "max_output_tokens": 40, **execution},
            "budget": {"cap_micro_usd": cap}}


def test_sys01_dataset_lineage_checksum_is_reproducible_and_frozen_content_cannot_change(system, dataset):
    manifest = dataset["manifest"]
    assert hashlib.sha256(rfc8785.dumps(manifest)).hexdigest() == dataset["checksum"]
    assert [c["id"] for c in manifest["cases"]] == sorted(c["id"] for c in CASES)
    again = system.client.post("/v1/datasets/imports", json={
        "dataset_key": "audit-set", "title": "system audit audit-set", "format": "json",
        "content": json.dumps(CASES), "mode": "preview"}).json()
    assert again["checksum"] == dataset["checksum"]
    with pytest.raises(Exception, match="immutable|frozen|Frozen"), system.engine.begin() as connection:
        from sqlalchemy import text
        connection.execute(text("UPDATE dataset_version SET checksum = repeat('0', 64) WHERE id = :i"), {"i": dataset["id"]})


def test_sys02_every_score_and_aggregate_matches_an_independent_oracle(system, dataset):
    created = system.create(request(dataset, OUTPUTS))
    assert created.status_code == 202, created.text
    report = system.wait(created.json()["id"])
    assert report["job"]["completion"] == "COMPLETE"
    by_case = {c["case_id"]: c for c in report["cases"]}
    expected_values = {m: [] for m in METRICS}
    for case in CASES:
        derived = oracle(case, OUTPUTS[case["id"]])
        hand = BY_HAND[case["id"]]
        keys = METRICS[:2] if case["task_type"] == "qa" else METRICS[2:]
        assert (derived[keys[0]], derived[keys[1]]) == hand, f"oracle disagrees with the hand table for {case['id']}"
        results = {r["metric"]: r for r in by_case[case["id"]]["evaluation"]}
        for metric in METRICS:
            if metric not in derived:
                assert results[metric]["status"] == "N/A", (case["id"], metric)
                continue
            want = derived[metric]
            if want is None:
                assert results[metric]["score"] is None and results[metric]["status"] != "PASS", (case["id"], metric)
            else:
                assert results[metric]["score"] == want, (case["id"], metric)
                assert results[metric]["status"] == ("PASS" if want == 1 else "FAIL"), (case["id"], metric)
                expected_values[metric].append(want)
    for aggregate in report["aggregates"]:
        values = expected_values[aggregate["metric"]]
        assert aggregate["mean"] == pytest.approx(sum(values) / len(values)), aggregate["metric"]
        assert aggregate["coverage"] == pytest.approx(len(values) / aggregate["eligible"]), aggregate["metric"]
    system.ledger_is_consistent(created.json()["id"])


def test_sys03_duplicate_and_concurrent_submissions_create_one_experiment(system, dataset):
    body, key = request(dataset, name="idempotent"), uuid4().hex
    results = []

    def submit():
        results.append(system.create(body, key))

    threads = [threading.Thread(target=submit) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert {r.status_code for r in results} <= {200, 202}
    assert len({r.json()["id"] for r in results}) == 1
    assert system.create(body | {"name": "different"}, key).status_code == 409
    system.wait(results[0].json()["id"])


def test_sys04_budget_cap_saturation_blocks_before_dispatch(system, dataset):
    # Worst case per attempt at 100/40 tokens is ceil(50) + ceil(60) = 110 micro-USD.
    refused = system.create(request(dataset, cap=109, metrics=["exact-match"]))
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "budget_below_one_attempt"
    created = system.create(request(dataset, cap=110, metrics=["exact-match"])).json()["id"]
    report = system.wait(created)
    sent = system.sql("SELECT count(*) FROM attempt WHERE experiment_id = :e", e=created)[0][0]
    states = [c["state"] for c in report["cases"]]
    assert report["job"]["completion"] == "PARTIAL" and "BUDGET_BLOCKED" in states
    assert sent == states.count("SETTLED") and sent < len(CASES)
    system.ledger_is_consistent(created)


def gate_policy(system, key="audit-gate"):
    policy = {"schema_version": "1", "policy_key": key, "version": 1, "kind": "fixture", "description": "audit",
              "required_metrics": ["exact-match", "normalized-exact-match"], "compatibility": {"allowed_changed_axes": ["target"]},
              "rules": [{"id": "critical", "type": "no_critical_regression"}]}
    assert system.client.post("/v1/gate-policies", json=policy).status_code in (200, 201)


def test_sys05_baseline_gate_replay_and_cli_agree_with_pass_fail_and_inconclusive(system, dataset):
    both = ["exact-match", "normalized-exact-match"]

    def run_with(metrics, outputs=None):
        experiment = system.create(request(dataset, outputs, metrics=metrics)).json()["id"]
        system.wait(experiment)
        return experiment

    baseline, same, worse = run_with(both), run_with(both), run_with(both, {"q-exact": "no"})
    partial = run_with(["exact-match"])  # a metric the policy requires was never run
    gate_policy(system)
    code, approved = system.cli("baseline", "approve", "--scope", "audit", "--experiment", baseline, "--actor", "auditor",
                                "--reason", "system audit baseline", "--purpose", "test-fixture-setup",
                                "--confirm", "approve-baseline")
    assert code == 0, approved
    verdicts = {}
    for name, candidate in (("same", same), ("worse", worse), ("partial", partial)):
        code, report = system.cli("gate", "evaluate", "--scope", "audit", "--candidate", candidate,
                                  "--policy-key", "audit-gate", "--policy-version", "1")
        api = system.client.get(f"/v1/gate-reports/{report['report_id']}").json()
        assert (api["verdict"], api["report_digest"]) == (report["verdict"], report["report_digest"])
        replay_code, replay = system.cli("gate", "replay", "--report", report["report_id"])
        assert replay_code == 0 and replay["identical"] is True
        again = system.client.post(f"/v1/gate-reports/{report['report_id']}/replay", json={}).json()
        assert again["replayed_digest"] == replay["replayed_digest"] == report["report_digest"]
        verdicts[name] = (report["verdict"], code, report["release_eligible"])
    assert verdicts == {"same": ("PASS", 0, False), "worse": ("FAIL", 10, False), "partial": ("INCONCLUSIVE", 20, False)}


def test_sys06_cancellation_stops_new_dispatch(system, dataset):
    system.kill_worker()
    experiment = system.create(request(dataset, name="cancel before start", metrics=["exact-match"])).json()["id"]
    assert system.client.post(f"/v1/experiments/{experiment}/cancel", json={}).json()["job"]["state"] == "CANCELLED"
    system.start_worker()
    time.sleep(1)
    assert system.sql("SELECT count(*) FROM attempt WHERE experiment_id = :e", e=experiment)[0][0] == 0
    system.ledger_is_consistent(experiment)


class SlowApp:
    """A loopback application that answers slowly and records every request it receives."""

    def __init__(self, delay: float):
        self.requests: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(payload["input"])
                time.sleep(delay)
                data = json.dumps({"output": "Blue Sky", "usage": {"input_tokens": 4, "output_tokens": 2}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/run"


def test_sys07_a_killed_worker_is_recovered_without_resending_and_money_stays_accounted(own_database, tmp_path):
    app = SlowApp(delay=1.5)
    instance = System(own_database, tmp_path, {"EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK": "1",
                                                     "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS": app.url})
    try:
        data = instance.dataset("crash-set", [qa(f"c{i}", "Blue Sky") for i in range(3)])
        body = {"name": "crash", "dataset_version_id": data["id"], "metrics": ["exact-match"],
                "target": {"adapter": "external-http", "adapter_version": "1", "target_id": "slow", "revision": "1",
                           "endpoint": app.url, "budget_mode": "fixture-accounted"},
                "execution": {"max_input_tokens": 100, "max_output_tokens": 40, "attempt_timeout_ms": 3000,
                              "lease_ttl_seconds": 9},
                "budget": {"cap_micro_usd": 10_000}}
        experiment = instance.create(body).json()["id"]
        deadline = time.time() + 30
        while not app.requests and time.time() < deadline:
            time.sleep(0.05)
        instance.kill_worker()  # the request is in flight and its outcome is unknown to us
        instance.start_worker()
        report = instance.wait(experiment, states=("COMPLETED", "INTERRUPTED", "FAILED"), timeout=90)
        assert sorted(app.requests) == ["question c0", "question c1", "question c2"]  # each case sent exactly once
        states = sorted(c["state"] for c in report["cases"])
        assert states == ["AMBIGUOUS", "SETTLED", "SETTLED"] and report["job"]["state"] == "INTERRUPTED"
        assert report["budget"]["held_unknown_micro"] == 110
        instance.ledger_is_consistent(experiment)
    finally:
        instance.close()
        app.server.shutdown()


def test_sys08_telemetry_outage_is_reported_and_changes_no_result(own_database, tmp_path):
    closed = f"http://127.0.0.1:{free_port()}"  # nothing listens here
    instance = System(own_database, tmp_path, {"EVALOPS_LANGFUSE_BASE_URL": closed,
                                                     "EVALOPS_LANGFUSE_PUBLIC_KEY": "pk-lf-audit-fixture",
                                                     "EVALOPS_LANGFUSE_SECRET_KEY": "sk-lf-audit-fixture"})
    try:
        data = instance.dataset("outage-set", [qa("o1", "Blue Sky"), qa("o2", "Blue Sky")])
        experiment = instance.create(request(data, metrics=["exact-match"])).json()["id"]
        before = instance.wait(experiment)
        exported = instance.client.post(f"/v1/experiments/{experiment}/telemetry/export", json={})
        assert exported.status_code in (200, 202, 502), exported.text
        after = instance.client.get(f"/v1/experiments/{experiment}/report?limit=100").json()
        assert after["telemetry"]["export"]["overall"] in ("RETRYING", "FAILED", "NOT_EXPORTED")
        assert after["telemetry"]["export"]["all_delivered"] is False
        for key in ("job", "aggregates", "cases", "budget"):
            assert after[key] == before[key], key
    finally:
        instance.close()


def test_sys09_security_boundaries_on_the_running_server(system, dataset):
    base = str(system.client.base_url)
    anonymous = httpx.Client(base_url=base, timeout=10)
    assert anonymous.get("/v1/experiments").status_code == 401
    assert anonymous.post("/v1/experiments", json={}).status_code == 401
    reviewer = httpx.Client(base_url=base, headers={"Authorization": f"Bearer {REVIEWER}"}, timeout=10)
    assert reviewer.post("/v1/baselines", json={}).status_code == 403
    assert reviewer.get("/v1/audit-events").status_code == 403
    for method in ("PUT", "PATCH", "DELETE"):
        assert reviewer.request(method, "/v1/baselines").status_code in (403, 405), method
    for path in ("/v1/experiments/", "/v1//experiments", "/V1/experiments"):
        assert anonymous.get(path, follow_redirects=True).status_code in (401, 404), path
    for path in ("/..%2f.env", "/%2e%2e/%2e%2e/.env", "/assets/..%2f..%2f.env", "/.env"):
        response = anonymous.get(path)
        assert response.status_code in (400, 404) and "EVALOPS" not in response.text, path
    huge = system.client.post("/v1/datasets/imports", content=b'{"a":"' + b"x" * 6_500_000 + b'"}',
                              headers={"Content-Type": "application/json"})
    assert huge.status_code == 413
    page = anonymous.get("/")
    if page.status_code == 200:  # the built interface is present
        assert "default-src 'self'" in page.headers["content-security-policy"]
    assert anonymous.get("/v1/me").headers["x-content-type-options"] == "nosniff"


def test_sys10_no_credential_reaches_logs_or_the_database(system):
    logs = "".join(path.read_text(errors="replace") for path in system.logs.glob("*.log"))
    assert logs  # the server did log requests
    for secret in (OWNER, REVIEWER):
        assert secret not in logs
        for table in ("experiment", "attempt", "observation", "audit_event", "budget_event"):
            assert system.sql(f"SELECT count(*) FROM {table} t WHERE to_jsonb(t)::text LIKE :s", s=f"%{secret}%")[0][0] == 0


def test_sys11_schema_matches_the_models_and_an_empty_database_migrates_both_ways(own_database, tmp_path):
    instance = System(own_database, tmp_path)
    try:
        assert instance.python(["-m", "alembic", "check"]).returncode == 0
        instance.kill_worker()
        assert instance.python(["-m", "alembic", "downgrade", "base"]).returncode == 0
        assert instance.sql("SELECT to_regclass('experiment')")[0][0] is None
        assert instance.python(["-m", "alembic", "upgrade", "head"]).returncode == 0
        assert instance.python(["-m", "alembic", "check"]).returncode == 0
    finally:
        instance.close()
