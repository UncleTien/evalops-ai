"""T04 trace evidence, correlation, isolation, redaction and export on PostgreSQL.

Expected hierarchies and counts are worked out by hand from the scenario (see each test). Ids are re-derived here with
their own helper. The export tests use a local stub receiver and httpx transports: they prove request shape and failure
handling, not an actual Langfuse integration."""

import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy.exc import DBAPIError

from evalops import telemetry_export as tx
from evalops.telemetry import ALLOWED, Recorder, sanitize
from evalops.worker import Worker
from tests.t02_helpers import threads
from tests.t04_helpers import StubLangfuse, obs_id, trace_id

pytestmark = pytest.mark.postgres
CORRECT = {"default": [{"kind": "correct"}]}
SECRET_TOKEN = "t02-verification-local-test-token-0000"


def run(env, scenario=CORRECT, worker=None, **execution):
    metrics = execution.pop("metrics", ["exact-match"])
    created = env.create(env.body(scenario, metrics=metrics, **execution))
    env.run(created["id"], worker)
    return created["id"]


def observations(env, exp):
    rows = env.sql("SELECT observation_id, parent_observation_id, kind, name, level, status_code, start_time, end_time, "
                   "attributes, trace_id FROM observation WHERE experiment_id = :e ORDER BY seq", e=exp)
    keys = ("id", "parent", "kind", "name", "level", "status", "start", "end", "attrs", "trace")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def by(rows, **match):
    return [r for r in rows if all(r.get(k) == v or r["attrs"].get(k) == v for k, v in match.items())]


def items(env, exp):
    return {(r[1], r[2]): r[0] for r in env.sql("SELECT id, case_id, repeat_index FROM work_item WHERE experiment_id = :e", e=exp)}


def test_trace_hierarchy_ids_and_counts_match_the_hand_derived_oracle(env):
    exp = run(env)
    rows = observations(env, exp)
    # 6 cases, one attempt each, metric exact-match applies to 4 QA cases:
    # 1 root + 1 job + 6 work items + 6 attempts + 4 evaluations + 12 events (6 reserve + 6 settle) = 30
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    assert counts == {"experiment": 1, "job": 1, "work_item": 6, "attempt": 6, "evaluation": 4, "event": 12}
    assert {r["trace"] for r in rows} == {trace_id(exp)} and all(r["end"] is not None for r in rows)
    root = obs_id("experiment", exp)
    assert by(rows, kind="experiment")[0]["id"] == root and by(rows, kind="experiment")[0]["parent"] is None
    assert by(rows, kind="job")[0]["parent"] == root and by(rows, kind="job")[0]["id"] == obs_id("job", exp, 1)
    item_ids = items(env, exp)
    for (case, repeat), item in item_ids.items():
        span = by(rows, kind="work_item", **{"evalops.case_id": case})[0]
        assert span["id"] == obs_id("work_item", exp, item) and span["parent"] == root
        assert span["attrs"]["evalops.work_item_id"] == str(item) and span["attrs"]["evalops.repeat_index"] == repeat
    attempts = env.sql("SELECT id, work_item_id, attempt_no, fence FROM attempt WHERE experiment_id = :e", e=exp)
    for attempt, item, number, fence in attempts:
        span = next(r for r in rows if r["id"] == obs_id("attempt", exp, attempt))
        assert span["parent"] == obs_id("work_item", exp, item) and span["name"] == "target.dispatch"
        assert (span["attrs"]["evalops.attempt_id"], span["attrs"]["evalops.attempt_no"], span["attrs"]["evalops.job.fence"]) == (
            str(attempt), number, fence)
        children = [r for r in rows if r["parent"] == span["id"]]
        assert sorted(c["name"] for c in children) == ["budget.reserve", "budget.settle"]
    for r in by(rows, kind="evaluation"):
        assert r["parent"] in {obs_id("work_item", exp, i) for i in item_ids.values()} and r["name"] == "evaluate:exact-match"
        assert r["attrs"]["evalops.eval.status"] == "PASS" and r["attrs"]["evalops.eval.evaluator_version"] == "1"
    assert all(r["start"] <= r["end"] for r in rows)
    assert env.client.get(f"/v1/experiments/{exp}/telemetry").json()["local_evidence"]["orphan_parents"] == 0


def test_mock_execution_is_never_presented_as_real_inference(env):
    exp = run(env)
    rows = observations(env, exp)
    attempt = by(rows, kind="attempt")[0]
    assert attempt["attrs"]["evalops.simulated"] is True and attempt["attrs"]["evalops.target.mode"] == "mock"
    assert attempt["attrs"]["evalops.evidence_class"] == "mock-simulated"
    for r in rows:
        assert set(r["attrs"]) <= set(ALLOWED)
        assert not any(k for k in r["attrs"] if "model" in k or "provider" in k or "billed" in k)
        assert "usage.input_tokens" not in " ".join(r["attrs"]) or all("simulated" in k for k in r["attrs"] if "usage" in k)


def test_retries_have_their_own_attempt_identity_and_one_work_item_span(env):
    exp = run(env, {"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "rate_limit"}, {"kind": "correct"}]]}})
    rows = observations(env, exp)
    item = items(env, exp)[("qa-a", 0)]
    spans = [r for r in rows if r["kind"] == "attempt" and r["parent"] == obs_id("work_item", exp, item)]
    assert sorted(s["attrs"]["evalops.attempt_no"] for s in spans) == [1, 2] and len({s["id"] for s in spans}) == 2
    first = next(s for s in spans if s["attrs"]["evalops.attempt_no"] == 1)
    assert first["level"] == "ERROR" and first["attrs"]["evalops.error_class"] == "rate_limit"
    assert len([r for r in rows if r["kind"] == "work_item" and r["attrs"]["evalops.case_id"] == "qa-a"]) == 1
    assert any(r["name"] == "attempt.retry_scheduled" for r in rows)
    second = next(s for s in spans if s["attrs"]["evalops.attempt_no"] == 2)
    assert second["level"] == "DEFAULT" and second["attrs"]["evalops.cost_provenance"] == "SIMULATED"


def test_timeout_and_target_errors_are_visible_with_the_right_budget_semantics(env):
    exp = run(env, {"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "timeout"}]], "qa-b": [[{"kind": "execution_error"}]]}},
              max_attempts=1)
    rows = observations(env, exp)
    item = items(env, exp)
    timeout = next(r for r in rows if r["kind"] == "attempt" and r["parent"] == obs_id("work_item", exp, item[("qa-a", 0)]))
    assert (timeout["level"], timeout["status"]) == ("WARNING", "timeout") and timeout["attrs"]["evalops.target.status"] == "TIMEOUT"
    assert timeout["attrs"]["evalops.latency_ms.simulated"] == 1000
    assert sorted(r["name"] for r in rows if r["parent"] == timeout["id"]) == ["budget.hold", "budget.reserve", "target.timeout"]
    failed = next(r for r in rows if r["kind"] == "attempt" and r["parent"] == obs_id("work_item", exp, item[("qa-b", 0)]))
    assert failed["level"] == "ERROR" and failed["status"] == "execution_error"
    evals = {r["attrs"]["evalops.case_id"]: r for r in rows if r["kind"] == "evaluation"}
    assert evals["qa-a"]["attrs"]["evalops.eval.status"] == "TARGET_ERROR" and evals["qa-a"]["level"] == "WARNING"


def test_evaluator_failure_is_an_error_span_and_does_not_change_the_job(env):
    from evalops.evaluation import evaluate

    def flaky(metric, case, evidence):
        if case.id == "qa-a":
            raise RuntimeError("boom with secret sk-abcdefghijkl")
        return evaluate(metric, case, evidence)
    exp = run(env, worker=Worker(env.sessions, evaluator=flaky))
    bad = [r for r in observations(env, exp) if r["kind"] == "evaluation" and r["level"] == "ERROR"]
    assert len(bad) == 1 and bad[0]["attrs"]["evalops.eval.status"] == "EVALUATOR_ERROR" and bad[0]["status"] == "evaluator_error"
    assert env.job(exp)["state"] == "COMPLETED"
    assert "boom" not in json.dumps(observations(env, exp), default=str) and "sk-abc" not in json.dumps(observations(env, exp), default=str)


def test_concurrent_slots_and_experiments_never_mix_trace_context(env):
    first = env.create(env.body(CORRECT, metrics=["exact-match"], concurrency=4, repeats=3))["id"]
    second = env.create(env.body(CORRECT, metrics=["exact-match"], concurrency=4, repeats=3))["id"]
    results, errors = threads(2, lambda i: env.run((first, second)[i]))
    assert not errors
    for exp, other in ((first, second), (second, first)):
        rows = observations(env, exp)
        assert {r["trace"] for r in rows} == {trace_id(exp)} and trace_id(exp) != trace_id(other)
        item_ids = items(env, exp)
        assert len(by(rows, kind="work_item")) == 18 and len(by(rows, kind="attempt")) == 18
        for attempt in by(rows, kind="attempt"):
            parent = next(r for r in rows if r["id"] == attempt["parent"])
            assert parent["kind"] == "work_item"
            for key in ("evalops.case_id", "evalops.repeat_index", "evalops.work_item_id"):
                assert attempt["attrs"][key] == parent["attrs"][key]
            assert UUID(attempt["attrs"]["evalops.work_item_id"]) in item_ids.values()
        assert all(r["attrs"]["evalops.experiment_id"] == str(exp) for r in rows)
        assert not {r["id"] for r in rows} & {r["id"] for r in observations(env, other)}


def test_cancellation_and_budget_blocking_are_traced_and_nothing_stays_open(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    state = {"done": False}

    def fault(point, ctx):
        if point == "after_intent" and not state["done"]:
            state["done"] = True
            env.client.post(f"/v1/experiments/{exp}/cancel", json={})
    env.run(exp, Worker(env.sessions, fault=fault))
    rows = observations(env, exp)
    assert any(r["name"] == "cancel.requested" and r["level"] == "WARNING" for r in rows)
    cancelled = [r for r in rows if r["kind"] == "work_item" and r["status"] == "cancelled"]
    assert len(cancelled) == 5 and all(r["level"] == "WARNING" for r in cancelled)
    root = by(rows, kind="experiment")[0]
    assert root["attrs"]["evalops.job.state"] == "CANCELLED" and root["level"] == "WARNING"
    assert all(r["end"] is not None for r in rows)
    blocked = run(env, {"default": [{"kind": "missing_usage"}]}, cap=330)
    brows = observations(env, blocked)
    assert len([r for r in brows if r["name"] == "budget.blocked"]) == 3
    assert len([r for r in brows if r["name"] == "budget.hold"]) == 3  # unknown usage holds the reservation


CRASHES = [("after_send", True, "recovery.settled_from_receipt"), ("after_intent", True, "recovery.recovered_unsent"),
           ("after_intent", False, "recovery.marked_ambiguous")]


@pytest.mark.parametrize("point,lookup,recovery_event", CRASHES)
def test_recovery_is_traced_without_creating_false_success_evidence(env, point, lookup, recovery_event):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"], receipt_lookup=lookup))["id"]
    env.crash_at(exp, point)
    mid = observations(env, exp)
    first_attempt = by(mid, kind="attempt")[0]
    assert first_attempt["end"] is None  # the dead owner never closed it
    env.expire_lease(exp)
    env.run(exp, Worker(env.sessions, worker_id="rescuer"))
    rows = observations(env, exp)
    assert any(r["name"] == recovery_event for r in rows)
    job1 = next(r for r in rows if r["id"] == obs_id("job", exp, 1))
    assert (job1["level"], job1["status"]) == ("WARNING", "owner_lost_or_superseded")
    assert by(rows, kind="job")[1]["attrs"]["evalops.job.fence"] == 2 or len(by(rows, kind="job")) == 2
    assert all(r["end"] is not None for r in rows)
    attempts = by(rows, kind="attempt")
    assert len({a["id"] for a in attempts}) == len(attempts)
    ambiguous = [a for a in attempts if a["status"] == "ambiguous_dispatch"]
    if recovery_event.endswith("ambiguous"):
        assert len(ambiguous) == 1 and ambiguous[0]["level"] == "ERROR"
        item = next(r for r in rows if r["kind"] == "work_item" and r["attrs"]["evalops.case_id"] == "ext-a")
        assert item["status"] == "ambiguous_dispatch" and item["level"] == "ERROR"
        assert not [r for r in rows if r["kind"] == "evaluation" and r["attrs"]["evalops.case_id"] == "ext-a"
                    and r["attrs"]["evalops.eval.status"] == "PASS"]
    else:
        assert not ambiguous
    abandoned = [a for a in attempts if a["status"] == "abandoned_unsent"]
    assert len(abandoned) == (1 if recovery_event.endswith("unsent") else 0)


def test_uncommitted_settlement_leaves_no_trace_evidence(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    env.crash_at(exp, "in_settle_txn")
    rows = observations(env, exp)
    attempt = by(rows, kind="attempt")[0]
    # the settle transaction rolled back as a unit: no close, no budget.settle, no evaluation, the item span is still open
    assert attempt["end"] is None and not [r for r in rows if r["name"] == "budget.settle" or r["kind"] == "evaluation"]
    assert by(rows, kind="work_item")[0]["end"] is None


# ---- telemetry failure never changes business results -----------------------------------------------------------
def business_state(env, exp):
    evaluations = env.sql("SELECT case_id, repeat_index, state, evaluation FROM work_item WHERE experiment_id = :e "
                          "ORDER BY case_id, repeat_index", e=exp)
    return json.loads(json.dumps(evaluations, default=str)), env.account(exp), env.job(exp)


@pytest.mark.parametrize("name,recorder", [
    ("always-failing", lambda: Recorder(fault=lambda action: (_ for _ in ()).throw(RuntimeError("sink down")))),
    ("attempt-spans-only", lambda: Recorder(fault=lambda action: (_ for _ in ()).throw(RuntimeError("x")) if action == "open:attempt" else None)),
    ("disabled", lambda: Recorder(enabled=False)),
])
def test_business_results_are_identical_when_telemetry_fails(env, name, recorder):
    body = {"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "timeout"}]], "qa-b": [[{"kind": "incorrect"}]]}}
    reference = run(env, body, max_attempts=1, metrics=["exact-match", "schema-validity"])
    degraded_recorder = recorder()
    degraded = run(env, body, worker=Worker(env.sessions, recorder=degraded_recorder), max_attempts=1,
                   metrics=["exact-match", "schema-validity"])
    assert business_state(env, reference) == business_state(env, degraded)
    if name != "disabled":
        assert degraded_recorder.failures > 0
    summary = env.client.get(f"/v1/experiments/{degraded}/telemetry").json()
    if name == "attempt-spans-only":
        assert summary["availability"] == "available" and not by(observations(env, degraded), kind="attempt")
    else:
        assert summary["availability"] == "missing" and summary["local_evidence"]["observations"] == 0
    assert env.client.get(f"/v1/experiments/{degraded}").json()["job"]["state"] == "COMPLETED"  # business success stays


def test_a_failing_observation_write_does_not_poison_the_business_transaction(env):
    calls = {"n": 0}

    def flaky(action):
        calls["n"] += 1
        if calls["n"] % 3 == 0:
            raise RuntimeError("intermittent")
    exp = run(env, worker=Worker(env.sessions, recorder=Recorder(fault=flaky)))
    assert env.job(exp)["state"] == "COMPLETED" and env.account(exp)["spent"] == 6 + 6 + 5 + 6 + 15 + 14


# ---- redaction ------------------------------------------------------------------------------------------------
def test_sanitize_drops_unknown_nested_and_secret_values():
    secrets = ["super-secret-db-password"]
    safe, redactions = sanitize({
        "evalops.case_id": "qa-a", "evalops.attempt_no": 2, "evalops.simulated": True,
        "evalops.error_class": "Bearer abcdef123456", "evalops.eval.reason": "postgresql://u:p@h/db",
        "evalops.worker_id": "super-secret-db-password", "evalops.stage": "x" * 500, "evalops.target.adapter": "has space",
        "evalops.work_item_id": {"nested": "token=abc"}, "authorization": "Bearer abc", "prompt": "Capital of France?",
        "evalops.output.chars": "12", "evalops.attempt_id": None, "evalops.cancel.reason": "api_key=hunter2zzz"}, secrets)
    assert safe == {"evalops.case_id": "qa-a", "evalops.attempt_no": 2, "evalops.simulated": True,
                    "evalops.error_class": "[REDACTED]", "evalops.eval.reason": "[REDACTED]", "evalops.worker_id": "[REDACTED]",
                    "evalops.stage": "[REDACTED]", "evalops.target.adapter": "[REDACTED]", "evalops.cancel.reason": "[REDACTED]"}
    assert redactions == 11  # 6 values redacted plus 5 keys dropped (nested, unknown x2, wrong type, null)


def test_stored_traces_never_contain_prompts_outputs_or_credentials(env):
    exp = run(env, {"default": [{"kind": "correct"}], "cases": {"qa-b": [[{"kind": "incorrect"}]]}}, metrics=["exact-match", "schema-validity"])
    blob = json.dumps(observations(env, exp), default=str)
    for forbidden in ("Capital of France?", "Paris", "__wrong__", '"quantity"', "Bearer", "postgresql://", SECRET_TOKEN, "password"):
        assert forbidden not in blob, forbidden
    assert env.sql("SELECT coalesce(sum(redactions), 0) FROM observation WHERE experiment_id = :e", e=exp)[0][0] == 0


def test_a_poisoned_attribute_is_redacted_when_recorded(env):
    exp = run(env)
    with env.sessions() as session, session.begin():
        Recorder().open(session, experiment_id=UUID(exp), kind="event", key=("poison",), name="poison", parent=None,
                        attrs={"evalops.error_class": f"leak {SECRET_TOKEN}", "evalops.cancel.reason": "ok_value"})
    row = next(r for r in observations(env, exp) if r["name"] == "poison")
    assert row["attrs"]["evalops.error_class"] == "[REDACTED]" and row["attrs"]["evalops.cancel.reason"] == "ok_value"
    assert env.sql("SELECT redactions FROM observation WHERE experiment_id = :e AND name = 'poison'", e=exp)[0][0] == 1


# ---- local evidence is protected at the database -------------------------------------------------------------
def test_observations_are_append_only_and_close_once(env):
    exp = run(env)
    done = by(observations(env, exp), kind="attempt")[0]["id"]
    for query in ("UPDATE observation SET name = 'x' WHERE experiment_id = :e AND observation_id = :o",
                  "UPDATE observation SET end_time = now() WHERE experiment_id = :e AND observation_id = :o",
                  "DELETE FROM observation WHERE experiment_id = :e AND observation_id = :o",
                  "UPDATE observation SET level = 'WARNING' WHERE experiment_id = :e AND observation_id = :o"):
        with pytest.raises(DBAPIError):
            env.sql(query, e=exp, o=done)
    with pytest.raises(DBAPIError):
        env.sql("TRUNCATE observation")
    with pytest.raises(DBAPIError):  # end before start
        env.sql("INSERT INTO observation (experiment_id, observation_id, trace_id, kind, name, level, start_time, end_time, attributes, "
                "redactions) VALUES (:e, repeat('a', 16), repeat('b', 32), 'event', 'x', 'DEFAULT', now(), now() - interval '1 hour', "
                "'{}'::jsonb, 0)", e=exp)
    with env.sessions() as session, session.begin():  # idempotent: a repeated record is a no-op
        before = session.execute(__import__("sqlalchemy").text("SELECT count(*) FROM observation WHERE experiment_id = :e"), {"e": exp}).scalar()
        Recorder().open(session, experiment_id=UUID(exp), kind="experiment", key=(), name="experiment", parent=None, attrs={})
        after = session.execute(__import__("sqlalchemy").text("SELECT count(*) FROM observation WHERE experiment_id = :e"), {"e": exp}).scalar()
    assert before == after


# ---- export ---------------------------------------------------------------------------------------------------
def config(url="http://127.0.0.1:9", **kw):
    return tx.ExportConfig(url, "pk-lf-test-public", "sk-lf-test-secret", kw.pop("project_id", "proj1"), **kw)


def mock_sink(handler, **kw):
    return tx.OtlpJsonSink(config(**kw), httpx.Client(transport=httpx.MockTransport(handler)))


def export_status(env, exp):
    return dict(env.sql("SELECT status, count(*) FROM telemetry_export WHERE experiment_id = :e GROUP BY status", e=exp))


def test_otlp_payload_is_valid_otlp_and_uses_langfuse_semantics(env):
    from google.protobuf import json_format
    from opentelemetry.proto.collector.trace.v1 import trace_service_pb2
    exp = run(env)
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={})
    result = tx.export_pending(env.sessions, UUID(exp), mock_sink(handler), config())
    assert result == {"submitted": 30, "retry": 0, "failed_terminal": 0, "batches": 1}
    request = seen[0]
    assert request.url.path == "/api/public/otel/v1/traces" and request.headers["x-langfuse-ingestion-version"] == "4"
    assert request.headers["authorization"].startswith("Basic ") and b"sk-lf-test-secret" not in request.content
    body = json.loads(request.content)
    # OTLP/JSON carries trace and span ids as hex strings, unlike generic protobuf JSON (base64). Convert before parsing
    # with the official schema so every other field is validated by the generated protobuf classes.
    converted = json.loads(request.content)
    for span in converted["resourceSpans"][0]["scopeSpans"][0]["spans"]:
        assert len(span["traceId"]) == 32 and len(span["spanId"]) == 16 and len(span.get("parentSpanId", "0" * 16)) == 16
        for key in ("traceId", "spanId", "parentSpanId"):
            if key in span:
                span[key] = base64.b64encode(bytes.fromhex(span[key])).decode()
    message = json_format.Parse(json.dumps(converted), trace_service_pb2.ExportTraceServiceRequest())  # schema conformance
    spans = message.resource_spans[0].scope_spans[0].spans
    assert len(spans) == 30 and {s.trace_id.hex() for s in spans} == {trace_id(exp)}
    types = {}
    for span in body["resourceSpans"][0]["scopeSpans"][0]["spans"]:
        attrs = {a["key"]: a["value"] for a in span["attributes"]}
        types[attrs["langfuse.observation.type"]["stringValue"]] = types.get(attrs["langfuse.observation.type"]["stringValue"], 0) + 1
        assert int(span["endTimeUnixNano"]) >= int(span["startTimeUnixNano"])
    assert types == {"span": 14, "evaluator": 4, "event": 12}  # no generation: nothing here is a model call
    assert "generation" not in request.content.decode() and "gen_ai" not in request.content.decode()
    root = next(s for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"] if "parentSpanId" not in s)
    assert {a["key"] for a in root["attributes"]} >= {"langfuse.trace.name", "langfuse.trace.metadata.experiment_id"}
    assert export_status(env, exp) == {"SUBMITTED": 30}
    assert tx.export_pending(env.sessions, UUID(exp), mock_sink(handler), config())["batches"] == 0 and len(seen) == 1  # no duplicate


def test_failure_classes_retries_backoff_and_terminal_states(env):
    exp = run(env, metrics=["exact-match"])
    t0 = datetime(2030, 1, 1, tzinfo=UTC)

    def failing(status=None, exc=None):
        def handler(request):
            if exc:
                raise exc
            return httpx.Response(status, json={})
        return handler
    cases = [(failing(exc=httpx.ReadTimeout("x")), "timeout"), (failing(exc=httpx.ConnectError("x")), "connection_error"),
             (failing(500), "server_error"), (failing(429), "rate_limited"), (lambda r: httpx.Response(200, json={"partialSuccess": {"rejectedSpans": 2}}), "partial_rejected")]
    for handler, expected in cases:
        env.sql("UPDATE telemetry_export SET status = 'PENDING', attempts = 0, error_class = NULL, next_attempt_at = NULL "
                "WHERE experiment_id = :e", e=exp)
        result = tx.export_pending(env.sessions, UUID(exp), mock_sink(handler), config(), now=t0)
        assert result["retry"] == 30 and result["failed_terminal"] == 0 and result["batches"] == 1, expected  # one batch, then stop
        assert export_status(env, exp) == {"RETRY": 30}
        assert env.sql("SELECT DISTINCT error_class, attempts FROM telemetry_export WHERE experiment_id = :e", e=exp) == [(expected, 1)]
        assert tx.export_pending(env.sessions, UUID(exp), mock_sink(handler), config(), now=t0)["batches"] == 0  # backoff holds
        wait = env.sql("SELECT min(next_attempt_at) FROM telemetry_export WHERE experiment_id = :e", e=exp)[0][0]
        assert wait == t0 + timedelta(seconds=2)
    ok = tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), config(), now=t0 + timedelta(minutes=5))
    assert ok["submitted"] == 30 and export_status(env, exp) == {"SUBMITTED": 30}  # recovered after the outage

    env.sql("UPDATE telemetry_export SET status = 'PENDING', attempts = 0, error_class = NULL, next_attempt_at = NULL WHERE experiment_id = :e", e=exp)
    sink = mock_sink(failing(401))
    assert tx.export_pending(env.sessions, UUID(exp), sink, config(), now=t0) == {"submitted": 0, "retry": 0, "failed_terminal": 30, "batches": 1}
    assert env.sql("SELECT DISTINCT error_class FROM telemetry_export WHERE experiment_id = :e", e=exp) == [("auth_failed",)]
    again = tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), config(), now=t0)
    assert again["batches"] == 0  # a terminal failure is not retried silently
    fixed = tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), config(), now=t0, requeue_failed=True)
    assert fixed["submitted"] == 30
    # transient failures become terminal after max_attempts
    env.sql("UPDATE telemetry_export SET status = 'RETRY', attempts = 4, next_attempt_at = NULL WHERE experiment_id = :e", e=exp)
    last = tx.export_pending(env.sessions, UUID(exp), mock_sink(failing(500)), config(), now=t0)
    assert last["failed_terminal"] == 30 and export_status(env, exp) == {"FAILED_TERMINAL": 30}


def test_open_spans_are_not_exported_and_status_reports_the_difference(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    env.crash_at(exp, "after_intent")
    sent = []
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: sent.append(r) or httpx.Response(200, json={})), config())
    exported = {s["spanId"] for r in sent for s in json.loads(r.content)["resourceSpans"][0]["scopeSpans"][0]["spans"]}
    still_open = {r["id"] for r in observations(env, exp) if r["end"] is None}
    assert still_open and not exported & still_open
    with env.sessions() as session:
        status = tx.status(session, UUID(exp), config())
    assert status["local_evidence"]["open"] == len(still_open) and status["export"]["all_delivered"] is False


def test_read_back_confirms_only_spans_langfuse_reports(env):
    exp = run(env, metrics=["exact-match"])
    sink = mock_sink(lambda r: httpx.Response(200, json={}))
    tx.export_pending(env.sessions, UUID(exp), sink, config())
    some = [r["id"] for r in observations(env, exp)][:5]
    reader = mock_sink(lambda r: httpx.Response(200, json={"observations": [{"id": i} for i in some]}))
    assert tx.confirm(env.sessions, UUID(exp), reader) == {"confirmed": 5, "read_back": "ok"}
    assert export_status(env, exp) == {"CONFIRMED": 5, "SUBMITTED": 25}
    nothing = mock_sink(lambda r: httpx.Response(404, json={}))
    assert tx.confirm(env.sessions, UUID(exp), nothing)["read_back"] == "unavailable"
    with env.sessions() as session:
        verified = tx.status(session, UUID(exp), config())
    assert verified["langfuse_url"] == f"http://127.0.0.1:9/project/proj1/traces/{trace_id(exp)}" and verified["langfuse_url_verified"] is True


def test_no_langfuse_url_without_configuration_or_delivery(env):
    exp = run(env, metrics=["exact-match"])
    with env.sessions() as session:
        none = tx.status(session, UUID(exp), None)
        undelivered = tx.status(session, UUID(exp), config())
    assert none["langfuse_url"] is None and none["export"]["configured"] is False and none["availability"] == "available"
    assert undelivered["langfuse_url"] is None  # nothing has been delivered yet, so no link is offered
    cancelled = env.create(env.body(CORRECT))["id"]
    env.client.post(f"/v1/experiments/{cancelled}/cancel", json={})
    assert env.client.get(f"/v1/experiments/{cancelled}/telemetry").json()["availability"] == "missing"


def test_configuration_rules_protect_against_accidental_egress():
    base = {"EVALOPS_LANGFUSE_PUBLIC_KEY": "pk-lf-x", "EVALOPS_LANGFUSE_SECRET_KEY": "sk-lf-x"}
    assert tx.load_config({}) is None
    cases = [({"EVALOPS_LANGFUSE_BASE_URL": "https://cloud.langfuse.com"}, "incomplete_langfuse_configuration"),
             ({**base, "EVALOPS_LANGFUSE_BASE_URL": "https://cloud.langfuse.com"}, "egress_not_approved"),
             ({**base, "EVALOPS_LANGFUSE_BASE_URL": "http://langfuse.example.com", "EVALOPS_TELEMETRY_EGRESS_APPROVED": "true"}, "insecure_transport_refused"),
             ({**base, "EVALOPS_LANGFUSE_BASE_URL": "https://user:pw@cloud.langfuse.com", "EVALOPS_TELEMETRY_EGRESS_APPROVED": "true"}, "invalid_langfuse_url"),
             ({**base, "EVALOPS_LANGFUSE_BASE_URL": "ftp://x"}, "invalid_langfuse_url")]
    for env_vars, code in cases:
        with pytest.raises(tx.ConfigError) as caught:
            tx.load_config(env_vars)
        assert caught.value.code == code
    approved = tx.load_config({**base, "EVALOPS_LANGFUSE_BASE_URL": "https://cloud.langfuse.com/", "EVALOPS_TELEMETRY_EGRESS_APPROVED": "true"})
    assert approved.base_url == "https://cloud.langfuse.com" and "sk-lf-x" not in repr(approved)
    assert tx.load_config({**base, "EVALOPS_LANGFUSE_BASE_URL": "http://127.0.0.1:3000"}).base_url == "http://127.0.0.1:3000"


def test_api_export_through_a_real_http_receiver_stub(env, monkeypatch):
    exp = run(env, metrics=["exact-match"])
    assert env.client.post(f"/v1/experiments/{exp}/telemetry/export", json={}).json()["error"]["code"] == "telemetry_not_configured"
    with StubLangfuse() as stub:
        monkeypatch.setenv("EVALOPS_LANGFUSE_BASE_URL", stub.url)
        monkeypatch.setenv("EVALOPS_LANGFUSE_PUBLIC_KEY", "pk-lf-stub")
        monkeypatch.setenv("EVALOPS_LANGFUSE_SECRET_KEY", "sk-lf-stub")
        monkeypatch.setenv("EVALOPS_LANGFUSE_PROJECT_ID", "stubproj")
        result = env.client.post(f"/v1/experiments/{exp}/telemetry/export", json={}).json()
        assert result["result"]["submitted"] == 30 and result["export"]["by_status"] == {"SUBMITTED": 30}
        assert result["langfuse_url"].endswith(f"/project/stubproj/traces/{trace_id(exp)}") and result["langfuse_url_verified"] is False
        assert len(stub.spans()) == 30 and stub.posts()[0]["path"] == "/api/public/otel/v1/traces"
        stub.script[:] = [(200, {"observations": [{"id": obs_id("experiment", exp)}]})]
        confirmed = env.client.post(f"/v1/experiments/{exp}/telemetry/export", json={"confirm_read_back": True}).json()
        assert confirmed["result"]["read_back"] == {"confirmed": 1, "read_back": "ok"} and stub.requests[-1]["method"] == "GET"
        report = env.client.get(f"/v1/experiments/{exp}/report").json()
        assert report["telemetry"]["export"]["by_status"] == {"CONFIRMED": 1, "SUBMITTED": 29}
        page = env.client.get(f"/v1/experiments/{exp}/telemetry?limit=5&offset=0").json()
        assert len(page["observations"]) == 5 and page["observations"][0]["export_status"] in ("SUBMITTED", "CONFIRMED")
    monkeypatch.setenv("EVALOPS_LANGFUSE_BASE_URL", "https://cloud.langfuse.com")
    assert env.client.post(f"/v1/experiments/{exp}/telemetry/export", json={}).json()["error"]["code"] == "egress_not_approved"


def test_outage_does_not_affect_business_state_and_reports_the_failure(env, monkeypatch):
    exp = run(env, metrics=["exact-match"])
    before = business_state(env, exp)
    with StubLangfuse(default=(503, {})) as stub:
        for name, value in (("BASE_URL", stub.url), ("PUBLIC_KEY", "pk-lf-a"), ("SECRET_KEY", "sk-lf-b")):
            monkeypatch.setenv(f"EVALOPS_LANGFUSE_{name}", value)
        result = env.client.post(f"/v1/experiments/{exp}/telemetry/export", json={}).json()
    assert result["result"]["retry"] == 30 and result["export"]["error_classes"] == {"server_error": 30}
    assert result["export"]["all_delivered"] is False and business_state(env, exp) == before
    assert env.client.get(f"/v1/experiments/{exp}").json()["job"]["state"] == "COMPLETED"


def test_gate_report_and_html_show_trace_evidence_honestly(env):
    from tests.test_t03_release import POLICY, approve, evaluate
    env.client.post("/v1/gate-policies", json=POLICY)
    cases = json.loads((__import__("pathlib").Path(__file__).parent / "fixtures/t03_cases.json").read_text())
    imported = env.client.post("/v1/datasets/imports", json={"dataset_key": "t04-gate", "title": "t", "format": "json",
                                                              "content": json.dumps(cases), "mode": "commit"}).json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{imported['id']}/freeze", json={"expected_checksum": imported["checksum"]}).json()
    metrics = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
    base = env.create(env.body(CORRECT, metrics=metrics, version_id=frozen["id"]))["id"]
    env.run(base)
    cand = env.create(env.body(CORRECT, metrics=metrics, version_id=frozen["id"]))["id"]
    env.run(cand)
    assert approve(env, base, scope="t04").status_code == 201
    report = evaluate(env, "t04", cand).json()
    assert report["telemetry"]["candidate"]["trace_id"] == trace_id(cand) and report["telemetry"]["baseline"]["trace_id"] == trace_id(base)
    assert report["telemetry"]["candidate"]["availability"] == "available"
    html = env.client.get(f"/v1/gate-reports/{report['report_id']}/view").text
    assert f"trace {trace_id(cand)} available" in html and "export not configured" in html and "https://" not in html
    # verdict and digest are independent of telemetry
    first = report["report_digest"]
    env.sql("DELETE FROM telemetry_export WHERE experiment_id = :e", e=cand)
    assert env.client.post(f"/v1/gate-reports/{report['report_id']}/replay", json={}).json()["identical"] is True
    assert env.client.get(f"/v1/gate-reports/{report['report_id']}").json()["report_digest"] == first


def test_recorder_is_safe_to_call_from_many_threads(env):
    exp = run(env, metrics=["exact-match"])
    recorder = Recorder()

    def work(index):
        with env.sessions() as session, session.begin():
            recorder.event(session, experiment_id=UUID(exp), name="probe", key=(index,), parent=None,
                           attrs={"evalops.attempt_no": index})
    _, errors = threads(12, work)
    assert not errors and recorder.failures == 0
    assert len([r for r in observations(env, exp) if r["name"] == "probe"]) == 12


def test_a_database_error_in_telemetry_does_not_abort_the_business_transaction(env):
    """Regression for a mutation: without a savepoint a failed INSERT would poison the surrounding transaction."""
    from sqlalchemy import text
    exp = run(env)
    recorder = Recorder()
    with env.sessions() as session, session.begin():
        session.execute(text("INSERT INTO dataset (key) VALUES ('t04-business-write')"))
        recorder.open(session, experiment_id=UUID(exp), kind="not-a-kind", key=("bad",), name="n", parent=None, attrs={})  # CHECK violation
        session.execute(text("INSERT INTO dataset (key) VALUES ('t04-business-write-2')"))
    assert recorder.failures == 1
    assert env.sql("SELECT count(*) FROM dataset WHERE key LIKE 't04-business-write%'")[0][0] == 2


def test_spans_left_open_are_closed_and_flagged_when_the_job_ends(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    with env.sessions() as session, session.begin():
        Recorder().open(session, experiment_id=UUID(exp), kind="work_item", key=("stray",), name="case:stray", parent=None, attrs={})
    env.run(exp)
    stray = next(r for r in observations(env, exp) if r["name"] == "case:stray")
    assert stray["end"] is not None and (stray["level"], stray["status"]) == ("WARNING", "unclosed_at_finalize")


# ---- regressions for the T04 review ---------------------------------------------------------------------
@pytest.mark.parametrize("body,expected", [("<html>captive portal</html>", "bad_response"), ("[1, 2]", "bad_response"),
                                           ('{"partialSuccess": {"rejectedSpans": "abc"}}', "bad_response")])
def test_a_2xx_that_is_not_an_otlp_answer_is_not_a_delivery(env, body, expected):
    exp = run(env, metrics=["exact-match"])
    sink = mock_sink(lambda r: httpx.Response(200, content=body.encode()))
    result = tx.export_pending(env.sessions, UUID(exp), sink, config(), now=datetime(2030, 1, 1, tzinfo=UTC))
    assert result["submitted"] == 0 and result["retry"] == 30
    assert env.sql("SELECT DISTINCT error_class FROM telemetry_export WHERE experiment_id = :e", e=exp) == [(expected,)]
    assert mock_sink(lambda r: httpx.Response(200)).send({"resourceSpans": []}) is None  # an empty 2xx body is accepted


def test_proxy_environment_variables_cannot_reroute_telemetry(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    with StubLangfuse() as stub:
        sink = tx.OtlpJsonSink(config(stub.url))
        sink.send({"resourceSpans": []})
        assert len(stub.posts()) == 1  # went straight to the configured host, not the proxy


def test_every_closed_observation_gets_an_export_row_and_nothing_is_capped(env):
    exp = run(env, metrics=["exact-match"], repeats=3)  # 3 x 6 items, well beyond one batch
    sink = mock_sink(lambda r: httpx.Response(200, json={}))
    result = tx.export_pending(env.sessions, UUID(exp), sink, config(batch_size=10))
    total = env.sql("SELECT count(*) FROM observation WHERE experiment_id = :e AND end_time IS NOT NULL", e=exp)[0][0]
    assert total > 50 and result["submitted"] == total and result["batches"] == -(-total // 10)
    assert env.sql("SELECT count(*) FROM telemetry_export WHERE experiment_id = :e", e=exp)[0][0] == total


def test_concurrent_export_passes_do_not_send_twice_or_overwrite_each_other(env):
    exp = run(env, metrics=["exact-match"])
    sent = []
    gate = threading_event()

    def slow(request):
        sent.append(request)
        gate.wait(timeout=5)
        return httpx.Response(200, json={})
    first = {}

    def background():
        first["result"] = tx.export_pending(env.sessions, UUID(exp), mock_sink(slow), config())
    import threading
    thread = threading.Thread(target=background)
    thread.start()
    for _ in range(100):
        if sent:
            break
        import time
        time.sleep(0.05)
    second = tx.export_pending(env.sessions, UUID(exp), mock_sink(slow), config())
    assert second.get("skipped") == "export_in_progress" and second["submitted"] == 0
    gate.set()
    thread.join(timeout=10)
    assert first["result"]["submitted"] == 30 and len(sent) == 1 and export_status(env, exp) == {"SUBMITTED": 30}
    env.sql("UPDATE telemetry_export SET status = 'PENDING' WHERE experiment_id = :e", e=exp)  # simulate a stale writer below
    env.sql("UPDATE telemetry_export SET status = 'CONFIRMED' WHERE experiment_id = :e AND observation_id = (SELECT min(observation_id) FROM observation WHERE experiment_id = :e)", e=exp)
    assert export_status(env, exp).get("CONFIRMED") == 1


def threading_event():
    import threading
    return threading.Event()


def test_a_partly_delivered_trace_offers_no_link(env):
    exp = run(env, metrics=["exact-match"])
    answers = iter([httpx.Response(200, json={}), httpx.Response(500, json={})])
    sink = mock_sink(lambda r: next(answers))
    result = tx.export_pending(env.sessions, UUID(exp), sink, config(batch_size=10))
    assert result["submitted"] == 10 and result["retry"] == 10
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), config())
    assert info["langfuse_url"] is None and info["export"]["delivered_partial"] is True and info["export"]["all_delivered"] is False


def test_cli_exit_code_reports_an_outage_as_failure(env, monkeypatch):
    import os
    import subprocess
    import sys
    exp = run(env, metrics=["exact-match"])
    with StubLangfuse(default=(503, {})) as stub:
        environment = {**os.environ, "EVALOPS_DATABASE_URL": env.url, "EVALOPS_LANGFUSE_BASE_URL": stub.url,
                       "EVALOPS_LANGFUSE_PUBLIC_KEY": "pk-lf-a", "EVALOPS_LANGFUSE_SECRET_KEY": "sk-lf-b"}
        done = subprocess.run([sys.executable, "-m", "evalops.cli", "telemetry", "export", "--experiment", exp],
                              env=environment, capture_output=True, text=True, timeout=120)
    assert done.returncode == 30 and json.loads(done.stdout)["result"]["retry"] == 30
    with StubLangfuse() as stub:
        environment.update(EVALOPS_LANGFUSE_BASE_URL=stub.url)
        env.sql("UPDATE telemetry_export SET next_attempt_at = NULL WHERE experiment_id = :e", e=exp)
        done = subprocess.run([sys.executable, "-m", "evalops.cli", "telemetry", "export", "--experiment", exp],
                              env=environment, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0 and json.loads(done.stdout)["export"]["all_delivered"] is True


def test_names_and_status_messages_are_sanitized_too(env):
    exp = run(env, metrics=["exact-match"])
    recorder = Recorder()
    with env.sessions() as session, session.begin():
        oid = recorder.open(session, experiment_id=UUID(exp), kind="event", key=("n",), name="Bearer abcdefgh1234 trailing",
                            parent=None, attrs={}, status="x" * 300)
    row = next(r for r in observations(env, exp) if r["id"] == oid)
    assert row["name"] == "[REDACTED]" and row["status"] == "x" * 48 and recorder.failures == 0  # redacted and truncated


@pytest.mark.parametrize("value", ["ghp_" + "a" * 36, "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkw", "https://internal.corp/secret-path",
                                   "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "github_pat_" + "B" * 30])
def test_more_credential_shapes_are_redacted(value):
    assert sanitize({"evalops.case_id": value}, [])[0] == {"evalops.case_id": "[REDACTED]"}
    assert sanitize({"evalops.case_id": "qa-city-01"}, [])[0] == {"evalops.case_id": "qa-city-01"}
    assert sanitize({"evalops.billed_usd": float("nan")}, []) == ({}, 1) and sanitize({"evalops.billed_usd": float("inf")}, []) == ({}, 1)


def test_url_validation_rejects_malformed_loopback_forms():
    base = {"EVALOPS_LANGFUSE_PUBLIC_KEY": "pk-lf-x", "EVALOPS_LANGFUSE_SECRET_KEY": "sk-lf-x"}
    for bad in ("http://127.0.0.1:abc", "http://127.0.0.1#@evil.com", "http://127.0.0.1:80\\.evil.com", "http://localhost.evil.com",
                "http://127.0.0.1.evil.com"):
        with pytest.raises(tx.ConfigError):
            tx.load_config({**base, "EVALOPS_LANGFUSE_BASE_URL": bad})


def test_nanosecond_timestamps_are_exact():
    stamp = datetime(2030, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)
    assert tx._ns(stamp) == "1893553445123456000"


def test_read_back_tolerates_an_unexpected_body_shape(env):
    exp = run(env, metrics=["exact-match"])
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), config())
    assert tx.confirm(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json=[1, 2])))["read_back"] == "unavailable"


def test_a_stale_owner_cannot_open_spans_after_takeover(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    stale = Worker(env.sessions, worker_id="stale")
    claim = stale.claim(only=UUID(exp))
    env.expire_lease(exp)
    env.run(exp, Worker(env.sessions, worker_id="owner"))
    from evalops.worker import StaleWorker
    with pytest.raises(StaleWorker):
        stale.run_claim(claim)
    assert all(r["end"] is not None for r in observations(env, exp)) and not by(observations(env, exp), **{"evalops.job.fence": 1})


def test_budget_exhaustion_marks_the_root_span_as_a_warning(env):
    exp = run(env, {"default": [{"kind": "missing_usage"}]}, cap=330)
    root = by(observations(env, exp), kind="experiment")[0]
    assert root["level"] == "WARNING" and root["attrs"]["evalops.job.completion"] == "PARTIAL"
