"""T04.1: destination authorization, provenance, read-back verification, payload policy and evaluator timing.

Everything here runs against local stubs and httpx transports. It proves our requests, our comparison logic and our
failure handling. It does not prove behavior of an actual Langfuse environment (that is the separate controlled run)."""

import json
import logging
import time
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from sqlalchemy import event

from evalops import telemetry_export as tx
from evalops.evaluation import evaluate
from evalops.worker import Worker
from tests.t04_helpers import StubLangfuse, trace_id
from tests.test_t04_telemetry import CORRECT, by, config, export_status, mock_sink, observations, run

pytestmark = pytest.mark.postgres
KEYS = {"EVALOPS_LANGFUSE_PUBLIC_KEY": "pk-lf-contract-public", "EVALOPS_LANGFUSE_SECRET_KEY": "sk-lf-contract-secret"}
ORIGIN = "https://cloud.example.org"
T0 = datetime(2030, 1, 1, tzinfo=UTC)


def env_for(base, approved=None, project="proj-1", **extra):
    values = {**KEYS, "EVALOPS_LANGFUSE_BASE_URL": base, **extra}
    if approved is not None:
        values["EVALOPS_TELEMETRY_APPROVED_DESTINATION"] = approved
    if project:
        values["EVALOPS_LANGFUSE_PROJECT_ID"] = project
    return values


# ---- destination-specific authorization ------------------------------------------------------------------
@pytest.mark.parametrize("values,code", [
    (env_for(ORIGIN), "destination_not_approved"),                                           # no approval at all
    (env_for(ORIGIN, EVALOPS_TELEMETRY_EGRESS_APPROVED="true"), "destination_not_approved"),  # the old global flag is not authorization
    (env_for(ORIGIN, approved="https://other.example.org"), "destination_not_approved"),
    (env_for(ORIGIN, approved="https://cloud.example.org:8443"), "destination_not_approved"),
    (env_for(ORIGIN, approved="http://cloud.example.org"), "destination_not_approved"),
    (env_for(ORIGIN, approved="https://evil.cloud.example.org"), "destination_not_approved"),
    (env_for(ORIGIN, approved=ORIGIN + "/"), "destination_not_approved"),                      # exact origin only
    (env_for(ORIGIN, approved=ORIGIN, project=None), "project_id_required"),
    (env_for("http://cloud.example.org", approved="http://cloud.example.org"), "insecure_transport_refused"),
    (env_for("https://user:pw@cloud.example.org", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for(ORIGIN + "/api/public", approved=ORIGIN), "invalid_langfuse_url"),               # path components are refused
    (env_for(ORIGIN + "?x=1", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for(ORIGIN + "#frag", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for("https://cloud.example.org.", approved="https://cloud.example.org."), "invalid_langfuse_url"),
    (env_for("https://cloud.example.org@evil.com", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for("https://cloud.example.org:abc", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for("ftp://cloud.example.org", approved=ORIGIN), "invalid_langfuse_url"),
    (env_for("http://localhost.evil.com", approved="http://localhost.evil.com"), "insecure_transport_refused"),
    (env_for("http://127.0.0.1.evil.com", approved="http://127.0.0.1.evil.com"), "insecure_transport_refused"),
    (env_for(ORIGIN, approved=ORIGIN, EVALOPS_TELEMETRY_READBACK_REQUESTS="many"), "invalid_readback_limits"),
])
def test_destination_authorization_rules(values, code):
    with pytest.raises(tx.ConfigError) as caught:
        tx.load_config(values)
    assert caught.value.code == code


def test_an_exactly_approved_destination_is_accepted_and_normalized():
    loaded = tx.load_config(env_for("https://Cloud.Example.org", approved=ORIGIN, EVALOPS_TELEMETRY_READBACK_REQUESTS="99",
                                    EVALOPS_TELEMETRY_READBACK_INTERVAL_S="999"))
    assert loaded.destination == ORIGIN and loaded.base_url == ORIGIN and loaded.project_id == "proj-1"
    assert loaded.max_read_requests == 10 and loaded.poll_interval_s == 30.0  # polling can only be bounded, never unbounded
    assert tx.load_config(env_for("http://127.0.0.1:3000")).destination == "http://127.0.0.1:3000"  # loopback stub needs no approval


def test_credentials_are_never_sent_to_a_destination_other_than_the_configured_one():
    seen = []
    forged = tx.ExportConfig("https://evil.example", "pk-lf-a", "sk-lf-b", "p", destination="https://cloud.example.org")
    sink = tx.OtlpJsonSink(forged, httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200))))
    with pytest.raises(tx.SinkError) as caught:
        sink.send({"resourceSpans": []})
    assert caught.value.error_class == "destination_mismatch" and not seen
    assert sink.observations("a" * 32, T0, T0) == (None, False)  # read-back is guarded as well
    assert not seen


def test_redirects_are_never_followed_and_credentials_do_not_travel_with_them(env):
    exp = run(env, metrics=["exact-match"])
    with StubLangfuse() as elsewhere, StubLangfuse(default=(307, {})) as origin:
        origin.default = (307, {})
        cfg = tx.load_config(env_for(origin.url))
        result = tx.export_pending(env.sessions, UUID(exp), tx.OtlpJsonSink(cfg), cfg, now=T0)
        assert result["failed_terminal"] == 30 and result["submitted"] == 0 and not elsewhere.requests
        assert env.sql("SELECT DISTINCT error_class FROM telemetry_export WHERE experiment_id = :e", e=exp) == [("rejected",)]
        assert tx.OtlpJsonSink(cfg).observations(trace_id(exp), T0, T0)[0] is None and not elsewhere.requests


def test_secrets_stay_out_of_results_logs_and_database_rows(env, caplog):
    exp = run(env, metrics=["exact-match"])
    with StubLangfuse() as stub:
        cfg = tx.load_config(env_for(stub.url))
        sink = tx.OtlpJsonSink(cfg)
        with caplog.at_level(logging.DEBUG):
            result = tx.export_pending(env.sessions, UUID(exp), sink, cfg, now=T0)
            readback = tx.confirm(env.sessions, UUID(exp), sink, cfg, sleep=lambda s: None)
        with env.sessions() as session:
            info = tx.status(session, UUID(exp), cfg)
        rows = json.dumps(env.sql("SELECT * FROM telemetry_export WHERE experiment_id = :e", e=exp), default=str)
        everything = json.dumps([result, readback, info, repr(cfg), rows], default=str) + caplog.text
        for secret in KEYS.values():
            assert secret not in everything
        assert all("pk-lf" not in line and "sk-lf" not in line for line in everything.splitlines())
        assert all(r["headers"].get("Authorization", "").startswith("Basic ") for r in stub.requests)


# ---- provenance and historical links ---------------------------------------------------------------------
def test_destination_provenance_is_stored_and_links_survive_a_configuration_change(env):
    exp = run(env, metrics=["exact-match"])
    with StubLangfuse() as first, StubLangfuse() as second:
        old = tx.load_config(env_for(first.url, project="proj-old"))
        assert tx.export_pending(env.sessions, UUID(exp), tx.OtlpJsonSink(old), old, now=T0)["submitted"] == 30
        row = env.sql("SELECT destination, project_id, trace_id, submitted_at, status FROM telemetry_export WHERE experiment_id = :e LIMIT 1", e=exp)[0]
        assert row == (first.url, "proj-old", trace_id(exp), T0, "SUBMITTED")
        new = tx.load_config(env_for(second.url, project="proj-new"))
        with env.sessions() as session:
            info = tx.status(session, UUID(exp), new)
        assert info["langfuse_url"] == f"{first.url}/project/proj-old/traces/{trace_id(exp)}"  # where the data actually went
        assert info["export"]["destinations"] == [{"destination": first.url, "project_id": "proj-old", "observations": 30}]
        assert info["export"]["destination_matches_config"] is False and info["langfuse_url_verified"] is False
        # the new destination cannot confirm data that was delivered somewhere else, and receives nothing
        result = tx.confirm(env.sessions, UUID(exp), tx.OtlpJsonSink(new), new, sleep=lambda s: None)
        assert result["read_back"] == "nothing_to_confirm" and not second.requests
        assert tx.export_pending(env.sessions, UUID(exp), tx.OtlpJsonSink(new), new, now=T0)["batches"] == 0 and not second.requests


# ---- read-back verification --------------------------------------------------------------------------------
def remote_view(env, exp, project="proj-1", only=None, **overrides):
    """What a faithful Langfuse would return. Built independently from the local rows with the documented v2 shape."""
    kinds = {"experiment": "SPAN", "job": "SPAN", "work_item": "SPAN", "attempt": "SPAN", "evaluation": "EVALUATOR", "event": "EVENT"}
    out = []
    for oid, parent, kind, name, level in env.sql("SELECT observation_id, parent_observation_id, kind, name, level FROM observation "
                                                  "WHERE experiment_id = :e ORDER BY seq", e=exp):
        out.append({"id": oid, "traceId": trace_id(exp), "projectId": project, "type": kinds[kind], "name": name,
                    "parentObservationId": parent, "level": level, "metadata": {"experiment_id": str(exp)}})
    out = [o for o in out if only is None or o["id"] in only]
    for key, edit in overrides.items():
        for o in out:
            if o["id"] == key:
                o.update(edit)
    return out


def v2_sink(handler_data, **kw):
    kw.setdefault("project_id", "proj-1")
    """handler_data: list of pages (each a list) returned in order, then the last page repeats."""
    pages, calls = list(handler_data), []

    def handler(request):
        if request.method != "GET":
            return httpx.Response(200, json={})
        calls.append(request)
        page = pages[min(len(calls) - 1, len(pages) - 1)]
        return httpx.Response(200, json=page if isinstance(page, dict) else {"data": page, "meta": {"cursor": None}})
    sink = mock_sink(handler, **kw)
    return sink, calls


def exported(env, **kw):
    exp = run(env, metrics=["exact-match"])
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), config(project_id="proj-1"), now=T0)
    return exp


def test_a_faithful_remote_confirms_everything_and_the_link_becomes_verified(env):
    exp = exported(env)
    cfg = config(project_id="proj-1")
    sink, calls = v2_sink([remote_view(env, exp)], max_read_requests=3)
    result = tx.confirm(env.sessions, UUID(exp), sink, cfg, sleep=lambda s: None)
    assert (result["confirmed"], result["missing"], result["mismatched"], result["polls"], result["requests"]) == (30, 0, {}, 1, 1)
    request = calls[0]
    assert request.url.path == "/api/public/v2/observations"
    params = dict(request.url.params)
    assert params["traceId"] == trace_id(exp) and params["fields"] == "core,basic,metadata" and params["limit"] == "1000"
    assert "fromStartTime" in params and "toStartTime" in params and "Basic" in request.headers["authorization"]
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), cfg)
    assert info["export"]["overall"] == "CONFIRMED" and info["langfuse_url_verified"] is True and info["langfuse_url"]
    assert env.sql("SELECT count(*) FROM telemetry_export WHERE experiment_id = :e AND confirmed_at IS NOT NULL", e=exp)[0][0] == 30


def test_missing_remote_observations_are_partial_not_confirmed(env):
    exp = exported(env)
    some = {r["id"] for r in remote_view(env, exp)[:20]}
    cfg = config(project_id="proj-1", max_read_requests=4)
    sink, calls = v2_sink([remote_view(env, exp, only=some)], max_read_requests=4)
    result = tx.confirm(env.sessions, UUID(exp), sink, cfg, sleep=lambda s: None)
    assert (result["confirmed"], result["missing"], result["requests"]) == (20, 10, 4)  # polled to its limit, then stopped
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), config(project_id="proj-1"))
    assert info["export"]["overall"] == "PARTIAL" and info["langfuse_url_verified"] is False and len(calls) == 4


def test_eventual_consistency_is_handled_with_bounded_polling(env):
    exp = exported(env)
    full = remote_view(env, exp)
    sink, calls = v2_sink([[], full[:10], full], max_read_requests=5)
    slept = []
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1", max_read_requests=5), sleep=slept.append)
    assert result["confirmed"] == 30 and result["polls"] == 3 and slept == [3.0, 3.0]
    never, calls = v2_sink([[]], max_read_requests=3)
    env.sql("UPDATE telemetry_export SET status = 'SUBMITTED', confirmed_at = NULL WHERE experiment_id = :e", e=exp)
    result = tx.confirm(env.sessions, UUID(exp), never, config(project_id="proj-1", max_read_requests=3), sleep=lambda s: None)
    assert result["confirmed"] == 0 and result["missing"] == 30 and result["requests"] == 3 and len(calls) == 3


def test_pagination_cursor_is_followed_within_a_page_limit(env):
    exp = exported(env)
    full = remote_view(env, exp)
    sink, calls = v2_sink([{"data": full[:15], "meta": {"cursor": "c1"}}, {"data": full[15:], "meta": {"cursor": None}}])
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1"), sleep=lambda s: None)
    assert result["confirmed"] == 30 and len(calls) == 2 and dict(calls[1].url.params)["cursor"] == "c1"


@pytest.mark.parametrize("field,edit,reason", [
    ("parent", {"parentObservationId": "f" * 16}, "parent_mismatch"), ("type", {"type": "GENERATION"}, "type_mismatch"),
    ("name", {"name": "renamed"}, "name_mismatch"), ("level", {"level": "ERROR"}, "level_mismatch"),
    ("trace", {"traceId": "e" * 32}, "trace_mismatch"), ("project", {"projectId": "someone-else"}, "project_mismatch"),
    ("meta", {"metadata": {"experiment_id": "other"}}, "metadata_mismatch")])
def test_a_remote_that_disagrees_is_a_mismatch_never_a_confirmation(env, field, edit, reason):
    exp = exported(env)
    target = by(observations(env, exp), kind="attempt")[0]["id"]
    sink, _ = v2_sink([remote_view(env, exp, **{target: edit})], max_read_requests=1)
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1"), sleep=lambda s: None)
    assert result["confirmed"] == 29 and result["mismatched"] == {reason: 1}
    assert env.sql("SELECT status, readback_detail FROM telemetry_export WHERE experiment_id = :e AND observation_id = :o", e=exp, o=target) == [("MISMATCH", reason)]
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), config(project_id="proj-1"))
    assert info["export"]["overall"] == "MISMATCH" and info["langfuse_url"] is None and info["langfuse_url_verified"] is False


@pytest.mark.parametrize("answer", [httpx.Response(503, json={}), httpx.Response(401, json={}), httpx.Response(200, content=b"<html>"),
                                    httpx.Response(200, json=[1]), httpx.Response(200, json={"data": "x"})])
def test_read_back_failures_change_nothing(env, answer):
    exp = exported(env)
    sink = mock_sink(lambda r: answer, project_id="proj-1", max_read_requests=2)
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1", max_read_requests=2), sleep=lambda s: None)
    assert result["read_back"] == "unavailable" and result["confirmed"] == 0
    assert export_status(env, exp) == {"SUBMITTED": 30}


def test_overall_export_status_vocabulary(env):
    exp = run(env, metrics=["exact-match"])
    cfg = config(project_id="proj-1")
    with env.sessions() as session:
        assert tx.status(session, UUID(exp), cfg)["export"]["overall"] == "NOT_EXPORTED"
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(401, json={})), cfg, now=T0)
    with env.sessions() as session:
        assert tx.status(session, UUID(exp), cfg)["export"]["overall"] == "FAILED"
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), cfg, now=T0, requeue_failed=True)
    with env.sessions() as session:
        assert tx.status(session, UUID(exp), cfg)["export"]["overall"] == "SUBMITTED"


def test_partial_delivery_has_no_link_and_is_reported_partial(env):
    exp = run(env, metrics=["exact-match"])
    answers = iter([httpx.Response(200, json={}), httpx.Response(500, json={})])
    cfg = config(project_id="proj-1", batch_size=10)
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: next(answers), batch_size=10), cfg, now=T0)
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), cfg)
    assert info["export"]["overall"] == "PARTIAL" and info["langfuse_url"] is None


# ---- payload data policy -------------------------------------------------------------------------------------
def test_preflight_passes_clean_evidence_and_reports_the_plan(env):
    exp = run(env, metrics=["exact-match"])
    plan = tx.preflight(env.sessions, UUID(exp), config(project_id="proj-1", batch_size=20))
    assert plan["observations"] == 30 and plan["post_requests"] == 2 and plan["violations"] == [] and plan["trace_id"] == trace_id(exp)
    assert plan["destination"] == "http://127.0.0.1:9" and plan["project_id"] == "proj-1" and plan["payload_bytes"] > 1000


@pytest.mark.parametrize("name,violation", [("Capital of France?", "dataset_or_output_text_in_payload"), ("Paris", "dataset_or_output_text_in_payload"),
                                            ("password=hunter2hunter2", "credential_pattern_in_payload")])
def test_leaking_text_blocks_the_export_before_anything_is_sent(env, name, violation):
    exp = run(env, metrics=["exact-match"])
    env.sql("INSERT INTO observation (experiment_id, observation_id, trace_id, kind, name, level, start_time, end_time, attributes, redactions) "
            "VALUES (:e, 'aaaaaaaaaaaaaaaa', :t, 'event', :n, 'DEFAULT', now(), now(), '{}'::jsonb, 0)", e=exp, t=trace_id(exp), n=name)
    sent = []
    result = tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: sent.append(r) or httpx.Response(200)), config(), now=T0)
    assert result["refused"] == [violation] and result["submitted"] == 0 and not sent
    assert tx.preflight(env.sessions, UUID(exp), config())["violations"] == [violation]


# ---- evaluator timing and persistence overhead -------------------------------------------------------------
def test_evaluator_spans_measure_the_real_evaluator_not_the_insert(env):
    def slow(metric, case, evidence):
        time.sleep(0.05)
        return evaluate(metric, case, evidence)
    exp = run(env, worker=Worker(env.sessions, evaluator=slow))
    rows = observations(env, exp)
    item_span = {r["attrs"]["evalops.work_item_id"]: r for r in rows if r["kind"] == "work_item"}
    for span in by(rows, kind="evaluation"):
        parent = next(r for r in rows if r["id"] == span["parent"])
        assert (span["end"] - span["start"]).total_seconds() >= 0.05
        assert span["attrs"]["evalops.duration_ms.wall"] >= 50 and span["attrs"]["evalops.duration_us.wall"] >= 50_000
        assert parent["start"] <= span["start"] <= span["end"] <= parent["end"] and span["attrs"]["evalops.work_item_id"] in item_span
    attempt = by(rows, kind="attempt")[0]
    assert "evalops.latency_ms.simulated" in attempt["attrs"] and "evalops.latency_ms.simulated" not in by(rows, kind="evaluation")[0]["attrs"]


def test_observation_writes_are_one_insert_per_observation(env):
    statements = []
    engine = env.engine

    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO OBSERVATION"):
            statements.append(1)
    event.listen(engine, "before_cursor_execute", count)
    try:
        exp = run(env, metrics=["exact-match"])
    finally:
        event.remove(engine, "before_cursor_execute", count)
    total = env.sql("SELECT count(*) FROM observation WHERE experiment_id = :e", e=exp)[0][0]
    assert len(statements) == total == 30  # no redundant writes inside the locked transactions


# ---- external telemetry does not change business state -----------------------------------------------------------
def test_exporting_changes_neither_business_state_nor_the_gate(env):
    from tests.test_t03_release import POLICY, approve
    from tests.test_t03_release import evaluate as gate
    env.client.post("/v1/gate-policies", json=POLICY)
    cases = (__import__("pathlib").Path(__file__).parent / "fixtures/t03_cases.json").read_text()
    imported = env.client.post("/v1/datasets/imports", json={"dataset_key": "t041-gate", "title": "t", "format": "json", "content": cases,
                                                              "mode": "commit"}).json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{imported['id']}/freeze", json={"expected_checksum": imported["checksum"]}).json()
    metrics = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
    base = env.create(env.body(CORRECT, metrics=metrics, version_id=frozen["id"]))["id"]
    env.run(base)
    cand = env.create(env.body(CORRECT, metrics=metrics, version_id=frozen["id"]))["id"]
    env.run(cand)
    assert approve(env, base, scope="t041").status_code == 201
    before = gate(env, "t041", cand).json()
    assert before["telemetry"]["candidate"]["export"]["overall"] == "NOT_EXPORTED"
    snapshot = lambda e: json.loads(json.dumps([env.sql("SELECT case_id, state, evaluation FROM work_item WHERE experiment_id = :e ORDER BY 1", e=e),
                                                 env.account(e), env.job(e)], default=str))
    state = (snapshot(base), snapshot(cand))
    with StubLangfuse() as stub:
        cfg = tx.load_config(env_for(stub.url))
        for exp in (base, cand):
            sink = tx.OtlpJsonSink(cfg)
            expected = remote_view(env, exp)
            sent = tx.export_pending(env.sessions, UUID(exp), sink, cfg, now=T0)
            assert sent["submitted"] == len(expected) > 0
            stub.script.append((200, {"data": expected, "meta": {"cursor": None}}))
            read_back = tx.confirm(env.sessions, UUID(exp), sink, cfg, sleep=lambda s: None)
            assert read_back["confirmed"] == len(expected)
    after = gate(env, "t041", cand).json()
    replay = env.client.post(f"/v1/gate-reports/{before['report_id']}/replay", json={}).json()
    assert (snapshot(base), snapshot(cand)) == state
    assert after["telemetry"]["candidate"]["export"]["overall"] == "CONFIRMED"
    assert after["report_id"] == before["report_id"] and after["report_digest"] == before["report_digest"] and after["verdict"] == "PASS"
    assert replay["identical"] and replay["candidate_evidence_unchanged"] and replay["baseline_evidence_intact"]
    assert before["release_eligible"] is after["release_eligible"] is False


def test_the_planned_synthetic_experiment_has_the_hand_derived_observation_count(env):
    """Integration plan fixture: 38 observations. 1 experiment + 1 job + 6 case spans + 7 attempts (qa-b retries) + 6 evaluations +
    17 events (7 reserve, 9 settle/hold/timeout/error, 1 retry)."""
    scenario = {"default": [{"kind": "correct"}], "cases": {"qa-b": [[{"kind": "timeout"}, {"kind": "correct"}]],
                                                              "qa-c": [[{"kind": "incorrect"}]], "qa-d": [[{"kind": "execution_error"}]],
                                                              "ext-b": [[{"kind": "schema_violation"}]]}}
    exp = run(env, scenario, metrics=["exact-match", "schema-validity"], max_attempts=2)
    rows = observations(env, exp)
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    assert counts == {"experiment": 1, "job": 1, "work_item": 6, "attempt": 7, "evaluation": 6, "event": 17} and len(rows) == 38
    assert sum(1 for r in rows if r["level"] == "ERROR") == 2 and sum(1 for r in rows if r["kind"] == "attempt" and r["status"] == "timeout") == 1


# ---- regressions for the T04.1 review ------------------------------------------------------------------------
@pytest.mark.parametrize("project", ["x" * 81, "has/slash", "has?query", "has space", "über", "a#b"])
def test_project_ids_are_validated_before_anything_is_sent(project):
    with pytest.raises(tx.ConfigError) as caught:
        tx.load_config(env_for(ORIGIN, approved=ORIGIN, project=project))
    assert caught.value.code == "invalid_langfuse_project_or_destination"
    assert tx.load_config(env_for(ORIGIN, approved=ORIGIN, project="x" * 80)).project_id == "x" * 80


def test_ipv6_loopback_and_port_zero_are_handled_without_raw_exceptions():
    assert tx.load_config(env_for("http://[::1]:3000")).destination == "http://[::1]:3000"
    assert tx.load_config(env_for("http://127.0.0.1:0")).destination == "http://127.0.0.1:0"
    with pytest.raises(tx.ConfigError):
        tx.load_config(env_for("http://[::1"))  # malformed bracket is a ConfigError, not a traceback


def test_a_loopback_destination_without_a_project_id_does_not_mismatch_on_the_remote_project(env):
    exp = run(env, metrics=["exact-match"])
    cfg = config(project_id=None)
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(200, json={})), cfg, now=T0)
    sink, _ = v2_sink([remote_view(env, exp, project="whatever-the-server-says")], project_id=None, max_read_requests=2)
    result = tx.confirm(env.sessions, UUID(exp), sink, cfg, sleep=lambda s: None)
    assert result["confirmed"] == 30 and result["mismatched"] == {}


def test_a_remote_row_without_a_trace_or_with_a_duplicate_id_is_not_confirmed(env):
    exp = exported(env)
    rows = remote_view(env, exp)
    victim = rows[3]["id"]
    rows[3].pop("traceId")
    rows.append({**rows[5], "name": "forged duplicate"})
    sink, _ = v2_sink([rows], max_read_requests=1)
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1", max_read_requests=1), sleep=lambda s: None)
    assert result["mismatched"] == {"trace_mismatch": 1, "duplicate_remote_id": 1} and result["confirmed"] == 28
    assert env.sql("SELECT readback_detail FROM telemetry_export WHERE experiment_id = :e AND observation_id = :o", e=exp, o=victim) == [("trace_mismatch",)]


def test_the_read_back_request_budget_is_exact_even_with_pagination_and_failures(env):
    exp = exported(env)
    full = remote_view(env, exp)
    endless = [{"data": full[i:i + 1], "meta": {"cursor": f"c{i}"}} for i in range(30)]  # a cursor that never ends
    sink, calls = v2_sink(endless, max_read_requests=4)
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1", max_read_requests=4), sleep=lambda s: None)
    assert len(calls) == 4 and result["requests"] == 4 and result["truncated"] is True and result["confirmed"] <= 4
    broken = mock_sink(lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("x")), project_id="proj-1")
    tx.confirm(env.sessions, UUID(exp), broken, config(project_id="proj-1", max_read_requests=3), sleep=lambda s: None)
    assert broken.read_requests == 1  # a failed request is counted, and a first failure stops the read-back


def test_confirm_cannot_overwrite_rows_that_moved_to_another_destination(env):
    exp = exported(env)
    env.sql("UPDATE telemetry_export SET destination = 'http://127.0.0.1:1' WHERE experiment_id = :e", e=exp)
    sink, _ = v2_sink([remote_view(env, exp)], max_read_requests=1)
    result = tx.confirm(env.sessions, UUID(exp), sink, config(project_id="proj-1", max_read_requests=1), sleep=lambda s: None)
    assert result["read_back"] == "nothing_to_confirm" and export_status(env, exp) == {"SUBMITTED": 30}


def test_payload_policy_catches_escaped_nested_and_short_text_without_blocking_common_words(env):
    cases = [{"id": "esc-a", "task_type": "qa", "input": 'Say "hi"\nthere', "expected": {"answers": ["NY"]}, "split": "test", "source_family": "z"},
             {"id": "esc-b", "task_type": "extraction", "input": "list items please", "split": "dev", "source_family": "y",
              "expected": {"value": {"items": ["alpha-secret-item"], "note": None}, "schema": {"type": "object", "properties": {
                  "items": {"type": "array"}, "note": {"type": ["string", "null"]}}, "required": ["items", "note"]},
                           "paths": ["/note"]}}]
    imported = env.client.post("/v1/datasets/imports", json={"dataset_key": "t041-policy", "title": "p", "format": "json", "mode": "commit",
                                                              "content": json.dumps(cases)}).json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{imported['id']}/freeze", json={"expected_checksum": imported["checksum"]}).json()
    insert = ("INSERT INTO observation (experiment_id, observation_id, trace_id, kind, name, level, start_time, end_time, attributes, "
              "redactions) VALUES (:e, 'f0f0f0f0f0f0f0f0', :t, 'event', :n, 'DEFAULT', now(), now(), '{}'::jsonb, 0)")
    # observations are append-only, so every probe gets its own experiment. Texts under 3 characters ("NY") are a documented
    # residual risk: they cannot be told apart from ids and enums, and span names are length-limited and charset-restricted anyway.
    probes = (('Say "hi"\nthere', True), ("alpha-secret-item", True), ("NY", False), ("error", False), ("NYC and new york", False),
              ("target.dispatch", False))
    for name, leaks in probes:
        exp = env.create(env.body(CORRECT, metrics=["exact-match"], version_id=frozen["id"]))["id"]
        env.run(exp)
        env.sql(insert, e=exp, t=trace_id(exp), n=name)
        found = tx.preflight(env.sessions, UUID(exp), config())["violations"]
        assert (found == ["dataset_or_output_text_in_payload"]) is leaks, (name, found)


def test_spans_never_start_before_their_parent_on_the_blocked_and_cancelled_paths(env):
    blocked = run(env, {"default": [{"kind": "missing_usage"}]}, cap=330)
    rows = observations(env, blocked)
    for span in by(rows, kind="evaluation"):
        parent = next(r for r in rows if r["id"] == span["parent"])
        assert parent["start"] <= span["start"] <= span["end"] <= parent["end"]
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    state = {"done": False}

    def cancel(point, ctx):
        if point == "after_intent" and not state["done"]:
            state["done"] = True
            env.client.post(f"/v1/experiments/{exp}/cancel", json={})
    env.run(exp, Worker(env.sessions, fault=cancel))
    rows = observations(env, exp)
    cancelled = [r for r in by(rows, kind="evaluation") if r["status"] == "missing"]
    assert cancelled
    for span in cancelled:
        parent = next(r for r in rows if r["id"] == span["parent"])
        assert parent["start"] <= span["start"] <= span["end"] <= parent["end"]


def test_retrying_is_a_distinct_overall_status_and_empty_destinations_are_not_a_match(env):
    exp = run(env, metrics=["exact-match"])
    cfg = config(project_id="proj-1")
    tx.export_pending(env.sessions, UUID(exp), mock_sink(lambda r: httpx.Response(503, json={})), cfg, now=T0)
    with env.sessions() as session:
        info = tx.status(session, UUID(exp), cfg)
    assert info["export"]["overall"] == "RETRYING" and info["export"]["destination_matches_config"] is None


def test_legacy_rows_survive_the_provenance_migration(env):
    from alembic import command
    exp = run(env, metrics=["exact-match"])
    try:
        command.downgrade(env.config, "0004_t04")
        env.sql("INSERT INTO telemetry_export (experiment_id, observation_id, status, attempts) "
                "SELECT experiment_id, observation_id, 'SUBMITTED', 1 FROM observation WHERE experiment_id = :e", e=exp)
        command.upgrade(env.config, "head")
        row = env.sql("SELECT destination, trace_id, submitted_at IS NOT NULL FROM telemetry_export WHERE experiment_id = :e LIMIT 1", e=exp)[0]
        assert row == ("legacy-unknown", trace_id(exp), True)
    finally:
        command.upgrade(env.config, "head")
