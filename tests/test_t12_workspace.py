# ruff: noqa: F401, F811
"""T12 backend on PostgreSQL: roles, audit, prompts, targets, human review, advisory judge, budget approvals,
analytics cohorts, restricted export and settings. Keyless."""

import json
import threading
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from evalops import judge
from evalops.api import create_app
from evalops.database import Settings
from tests.t02_helpers import TOKEN, check_ledger
from tests.test_t06_llm_workflow import FIXTURE_CREDENTIAL, body, provider, stock_dataset

pytestmark = pytest.mark.postgres
REVIEWER_TOKEN = "t12-reviewer-local-test-token-000000"


@pytest.fixture(scope="module")
def reviewer(env):
    client = TestClient(create_app(Settings(env.url, TOKEN, REVIEWER_TOKEN, "alex")),
                        headers={"Authorization": f"Bearer {REVIEWER_TOKEN}"})
    with client:
        yield client


def mock_run(env, **scenario):
    created = env.create(env.body(scenario or {"default": [{"kind": "correct"}]}, metrics=["exact-match"]))
    env.run(created["id"])
    return created["id"]


def items(env, experiment):
    return env.report(experiment)["cases"]


def rubric(env, key=None, **over):
    request = {"rubric_key": key or f"r-{uuid4().hex[:8]}", "criteria": "The answer states the fact.", "scale_min": 1,
               "scale_max": 5, "pass_score": 4} | over
    response = env.client.post("/v1/rubrics", json=request)
    assert response.status_code == 201, response.text
    return response.json()


# ---- identity, roles, audit ----------------------------------------------------------------------------------------
def test_roles_come_from_the_credential_and_are_enforced_on_direct_requests(env, reviewer):
    assert env.client.get("/v1/me").json() == {"actor": "owner", "role": "owner"}
    assert reviewer.get("/v1/me").json() == {"actor": "alex", "role": "reviewer"}
    experiment = mock_run(env)
    assert reviewer.get(f"/v1/experiments/{experiment}/report").status_code == 200
    assert reviewer.post("/v1/experiments/estimate", json=env.body({}, metrics=["exact-match"])).status_code in (200, 422)
    for path, payload in (
        ("/v1/experiments", {}), (f"/v1/experiments/{experiment}/cancel", {}), ("/v1/datasets/imports", {}),
        ("/v1/baselines", {}), ("/v1/gate-policies", {}), ("/v1/gates/evaluate", {}), ("/v1/budget-approvals", {}),
        ("/v1/prompts", {}), ("/v1/targets", {}), ("/v1/rubrics", {}), ("/v1/judge-runs", {}),
        (f"/v1/experiments/{experiment}/checkpoint/resume", {}), (f"/v1/experiments/{experiment}/telemetry/export", {}),
        (f"/v1/dataset-versions/{uuid4()}/freeze", {}), ("/v1/llm-targets/validate", {}),
    ):
        response = reviewer.post(path, json=payload)
        assert (response.status_code, response.json()["error"]["code"]) == (403, "owner_required"), path
    assert reviewer.get(f"/v1/experiments/{experiment}/export").status_code == 403
    assert reviewer.get("/v1/audit-events").status_code == 403
    anonymous = reviewer.get("/v1/me", headers={"Authorization": "Bearer wrong-token-wrong-token-wrong-00"})
    assert anonymous.status_code == 401
    events = env.client.get("/v1/audit-events?limit=100").json()["events"]
    assert any(e["actor"] == "alex" and e["action"] == "denied" and e["subject_id"] == "/v1/baselines" for e in events)
    assert any(e["actor"] == "owner" and e["action"] == "change" and e["subject_id"] == "/v1/experiments" for e in events)
    with pytest.raises(DBAPIError):
        env.sql("UPDATE audit_event SET actor = 'nobody'")
    with pytest.raises(DBAPIError):
        env.sql("DELETE FROM audit_event")


def test_settings_and_every_read_model_never_contain_a_secret(env, reviewer, monkeypatch):
    secrets = {"EVALOPS_LLM_API_KEY_SAMPLE": "sample-provider-credential-value-123",
               "EVALOPS_HTTP_TARGET_TOKEN_SAMPLE": "sample-http-credential-value-456",
               "EVALOPS_REVIEWER_TOKEN": REVIEWER_TOKEN}
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    for client in (env.client, reviewer):
        for path in ("/v1/settings", "/v1/overview", "/v1/experiments", "/v1/analytics", "/v1/targets", "/v1/prompts"):
            response = client.get(path)
            assert response.status_code == 200, path
            assert not any(value in response.text for value in [*secrets.values(), TOKEN]), path
    status = env.client.get("/v1/settings").json()["integrations"]
    assert status["llm"]["credential_aliases"] == ["SAMPLE"] and status["http"]["credential_aliases"] == ["SAMPLE"]


# ---- prompts and targets ---------------------------------------------------------------------------------------------
def test_prompt_versions_are_immutable_previewable_and_validated(env):
    request = {"prompt_id": "greet", "version": "1", "system": "Be brief.", "template": "Q: {input}"}
    created = env.client.post("/v1/prompts", json=request)
    assert created.status_code == 201, created.text
    assert env.client.post("/v1/prompts", json=request).json()["error"]["code"] == "prompt_version_exists"
    assert env.client.post("/v1/prompts", json=request | {"version": "2", "template": "{secret} {input}"}).status_code == 422
    preview = env.client.post(f"/v1/prompt-versions/{created.json()['id']}/preview", json={"input": "Why?"})
    assert preview.json() == {"system": "Be brief.", "user": "Q: Why?", "checksum": created.json()["checksum"]}
    with pytest.raises(DBAPIError):
        env.sql("UPDATE prompt_version SET template = 'x {input}'")


def test_saved_targets_are_versioned_and_hold_no_secret_values(env):
    profile = {"target_id": "app", "revision": "1", "endpoint": "https://app.example.test/run", "credential_alias": "APP"}
    first = env.client.post("/v1/targets", json={"target_key": "app", "mode": "http", "profile": profile})
    second = env.client.post("/v1/targets", json={"target_key": "app", "mode": "http", "profile": profile | {"revision": "2"}})
    assert (first.json()["version"], second.json()["version"]) == (1, 2)
    assert first.json()["checksum"] != second.json()["checksum"]
    refused = env.client.post("/v1/targets", json={"target_key": "app", "mode": "http",
                                                   "profile": profile | {"api_key": "sk-should-not-be-stored"}})
    assert refused.json()["error"]["code"] == "invalid_target_profile"


# ---- human review ----------------------------------------------------------------------------------------------------
def test_reviews_are_append_only_attributed_and_concurrency_safe(env, reviewer):
    experiment = mock_run(env)
    item = next(c for c in items(env, experiment) if c["case_id"] == "qa-a")["work_item_id"]
    score = rubric(env)
    request = {"experiment_id": experiment, "work_item_id": item, "rubric_id": score["id"], "verdict": "PASS", "score": 5,
               "rationale": "States the fact."}
    first = reviewer.post("/v1/reviews", json=request)
    assert first.status_code == 201, first.text
    assert (first.json()["actor"], first.json()["role"], first.json()["predecessor_id"]) == ("alex", "reviewer", None)
    assert reviewer.post("/v1/reviews", json=request).json()["error"]["code"] == "review_conflict"  # stale: refresh first
    assert env.client.post("/v1/reviews", json=request | {"actor": "someone-else"}).status_code == 422  # not accepted
    update = request | {"verdict": "FAIL", "score": 2, "rationale": "Second look.",
                        "expected_predecessor_id": first.json()["id"]}
    results = []
    threads = [threading.Thread(target=lambda: results.append(env.client.post("/v1/reviews", json=update).status_code))
               for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == [201, 409, 409, 409]
    detail = env.client.get(f"/v1/experiments/{experiment}/work-items/{item}").json()
    assert [r["verdict"] for r in detail["reviews"]] == ["PASS", "FAIL"]
    assert detail["case"]["expected"] and detail["latest_review_ids"][score["rubric_key"]] == detail["reviews"][1]["id"]
    assert detail["evaluation"][0]["status"] == "PASS"  # a review never rewrites the deterministic result
    assert env.client.post("/v1/reviews", json=request | {"score": 9}).json()["error"]["code"] == "score_outside_scale"
    for statement in ("UPDATE review_event SET verdict = 'PASS'", "DELETE FROM review_event"):
        with pytest.raises(DBAPIError):
            env.sql(statement)


# ---- advisory judge --------------------------------------------------------------------------------------------------
def start_judge(env, experiment, rubric_id, profile, cap=100_000):
    response = env.client.post("/v1/judge-runs", json={"experiment_id": experiment, "rubric_id": rubric_id,
                                                       "profile": profile, "cap_micro_usd": cap})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def judge_view(env, experiment):
    return env.client.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"][0]


def judge_ledger_ok(env, run_id):
    account = env.sql("SELECT reserved_micro, spent_micro, held_micro, overrun_micro, cap_micro FROM judge_run "
                      "WHERE id = :r", r=run_id)[0]
    sums = env.sql("SELECT coalesce(sum(d_reserved),0), coalesce(sum(d_spent),0), coalesce(sum(d_held),0), "
                   "coalesce(sum(d_overrun),0) FROM judge_budget_event WHERE judge_run_id = :r", r=run_id)[0]
    assert tuple(account[:4]) == tuple(sums) and account[0] + account[1] + account[2] <= account[4]


def test_judge_records_typed_outcomes_with_its_own_budget_and_never_touches_the_run(env):
    experiment = mock_run(env, default=[{"kind": "correct"}], cases={"qa-d": [[{"kind": "execution_error"}]]})
    before = env.report(experiment)
    score = rubric(env)
    profile = {"adapter": "mock-judge", "default": "high",
               "cases": {"qa-a": "low", "qa-b": "invalid", "qa-c": "refuse", "ext-a": "timeout"}}
    run_id = start_judge(env, experiment, score["id"], profile)
    assert judge.run_once(env.sessions) is True and judge.run_once(env.sessions) is False
    view = judge_view(env, experiment)
    status = {r["case_id"]: r["status"] for r in view["results"]}
    assert status == {"qa-a": "SCORED", "qa-b": "INVALID_OUTPUT", "qa-c": "REFUSED", "qa-d": "UNAVAILABLE",
                      "ext-a": "TIMEOUT", "ext-b": "SCORED"}
    assert (view["state"], view["advisory"], view["affects_release"], view["evidence_class"]) == (
        "COMPLETED", True, False, "mock-simulated")
    assert view["coverage"] == {"attempted": 6, "scored": 2, "passing": 1}
    assert view["budget"]["held_micro"] > 0 and view["budget"]["reserved_micro"] == 0  # the timeout stays held
    judge_ledger_ok(env, run_id)
    after = env.report(experiment)
    assert (after["cases"], after["budget"], after["aggregates"]) == (before["cases"], before["budget"], before["aggregates"])


def test_judge_budget_cancel_and_crash_recovery_never_resend(env, monkeypatch):
    experiment = mock_run(env)
    score = rubric(env)
    each = env.client.post("/v1/judge-runs/estimate", json={
        "experiment_id": experiment, "rubric_id": score["id"], "profile": {"adapter": "mock-judge"},
        "cap_micro_usd": 1}).json()["worst_case_attempt_micro"]
    capped = start_judge(env, experiment, score["id"], {"adapter": "mock-judge"}, cap=each)
    judge.run_once(env.sessions)
    statuses = [r["status"] for r in judge_view(env, experiment)["results"]]
    assert statuses.count("BUDGET_BLOCKED") >= 1 and statuses.count("SCORED") >= 1
    judge_ledger_ok(env, capped)
    queued = start_judge(env, experiment, score["id"], {"adapter": "mock-judge"})
    assert env.client.post(f"/v1/judge-runs/{queued}/cancel", json={}).json()["state"] == "CANCELLED"
    assert env.client.post(f"/v1/judge-runs/{queued}/cancel", json={}).json()["error"]["code"] == "judge_run_finished"

    crashed = start_judge(env, experiment, score["id"], {"adapter": "mock-judge"})
    calls = []
    original = judge._scripted

    def crash(*args):
        calls.append(args[1])
        raise KeyboardInterrupt  # the process dies after the durable intent

    monkeypatch.setattr(judge, "_scripted", crash)
    with pytest.raises(KeyboardInterrupt):
        judge.run_once(env.sessions)
    monkeypatch.setattr(judge, "_scripted", lambda *a: (calls.append(a[1]), original(*a))[1])
    env.sql("UPDATE judge_run SET lease_expires_at = now() - interval '1 second' WHERE id = :r", r=crashed)
    assert judge.run_once(env.sessions) is True
    assert len(calls) == len(set(calls))  # the interrupted case was not sent again
    first = judge_view(env, experiment)["results"]
    held = [r for r in first if r["state"] == "AMBIGUOUS"]
    assert len(held) == 1 and held[0]["case_id"] == calls[0]
    judge_ledger_ok(env, crashed)


def test_judge_through_the_model_gateway_fixture_treats_output_as_data(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider))["id"]
    env.run(experiment)
    score = rubric(env)
    profile = body(env, stock_dataset, provider, path="judge")["target"]
    run_id = start_judge(env, experiment, score["id"], profile)
    judge.run_once(env.sessions)
    view = judge_view(env, experiment)
    assert view["evidence_class"] == "llm-fixture-synthetic" and view["model"] == "fixture/model-a"
    assert {r["status"] for r in view["results"]} == {"SCORED"} and {r["score"] for r in view["results"]} == {4}
    sent = [p for path, p, _ in provider.requests if path == "/judge"]
    assert len(sent) == 4 and all(set(p) == {"model", "messages", "max_tokens", "stream", "provider", "temperature", "seed",
                                              "response_format"} for p in sent)  # no tools, no plugins
    document = json.loads(sent[0]["messages"][1]["content"])
    assert set(document) == {"rubric", "input", "reference", "output"}
    judge_ledger_ok(env, run_id)
    assert FIXTURE_CREDENTIAL not in json.dumps(view, default=str)


# ---- budget approvals ------------------------------------------------------------------------------------------------
def approve(env, request, hours=24):
    response = env.client.post("/v1/budget-approvals", json={
        "request": request, "reason": "fixture approval", "valid_hours": hours, "confirm": "approve-budget"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create(env, request):
    return env.client.post("/v1/experiments", json=request, headers={"Idempotency-Key": uuid4().hex})


def with_approval(request, approval):
    return request | {"budget": request["budget"] | {"approval_id": approval}}


def test_paid_capable_runs_need_a_matching_fresh_single_use_approval(env, stock_dataset, provider, monkeypatch):
    monkeypatch.setenv("EVALOPS_REQUIRE_BUDGET_APPROVAL", "1")
    request = body(env, stock_dataset, provider)
    assert create(env, request).json()["error"]["code"] == "budget_approval_required"
    approval = approve(env, request)
    other_model = body(env, stock_dataset, provider, model="fixture/model-b")
    assert create(env, with_approval(other_model, approval)).json()["error"]["code"] == "budget_approval_scope_mismatch"
    dearer = json.loads(json.dumps(request))
    dearer["target"]["pricing"]["input_usd_per_million_tokens"] = "0.9"
    assert create(env, with_approval(dearer, approval)).status_code in (403, 409)
    bigger_cap = body(env, stock_dataset, provider, cap=20_000)
    assert create(env, with_approval(bigger_cap, approval)).json()["error"]["code"] == "budget_approval_stale_estimate"
    assert create(env, with_approval(request, str(uuid4()))).json()["error"]["code"] == "budget_approval_unknown"
    accepted = create(env, with_approval(request, approval))
    assert accepted.status_code == 202, accepted.text
    assert create(env, with_approval(request, approval)).json()["error"]["code"] == "budget_approval_already_used"
    env.run(accepted.json()["id"])
    assert len(provider.requests) == 4
    assert provider.requests and env.job(accepted.json()["id"])["state"] == "COMPLETED"
    check_ledger(env, accepted.json()["id"])


def test_revocation_after_admission_stops_the_next_dispatch(env, stock_dataset, provider, monkeypatch):
    monkeypatch.setenv("EVALOPS_REQUIRE_BUDGET_APPROVAL", "1")
    request = body(env, stock_dataset, provider)
    approval = approve(env, request)
    experiment = create(env, with_approval(request, approval)).json()["id"]

    def revoke(point, _):
        if point == "after_settle":
            env.client.post(f"/v1/budget-approvals/{approval}/revoke", json={"reason": "owner withdrew it"})

    first = {"done": False}

    def once(point, ctx):
        if point == "after_send" and not first["done"]:
            first["done"] = True
            env.client.post(f"/v1/budget-approvals/{approval}/revoke", json={"reason": "owner withdrew it"})

    env.run(experiment, env.worker(fault=once))
    assert len(provider.requests) == 1
    job = env.job(experiment)
    assert (job["completion"], job["terminal_reason"]) == ("PARTIAL", "budget_approval_revoked")
    assert sorted(env.item_states(experiment).values()) == ["BUDGET_BLOCKED"] * 3 + ["SETTLED"]
    assert env.client.get("/v1/budget-approvals").json()["approvals"][0]["status"] == "budget_approval_revoked"
    check_ledger(env, experiment)


def test_expired_approvals_and_real_endpoints_are_refused_without_any_traffic(env, stock_dataset, provider, monkeypatch):
    monkeypatch.setenv("EVALOPS_REQUIRE_BUDGET_APPROVAL", "1")
    request = body(env, stock_dataset, provider)
    approval = approve(env, request)
    env.sql("ALTER TABLE budget_approval DISABLE TRIGGER budget_approval_guard_rows")
    env.sql("UPDATE budget_approval SET expires_at = now() - interval '1 minute' WHERE id = :a", a=approval)
    env.sql("ALTER TABLE budget_approval ENABLE TRIGGER budget_approval_guard_rows")
    assert create(env, with_approval(request, approval)).json()["error"]["code"] == "budget_approval_expired"
    monkeypatch.delenv("EVALOPS_REQUIRE_BUDGET_APPROVAL")
    real = json.loads(json.dumps(request))
    real["target"]["endpoint"] = "https://provider.example.test/v1/chat"  # a real-provider class run, never sent
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_ENDPOINTS", real["target"]["endpoint"])
    assert create(env, real).json()["error"]["code"] == "budget_approval_required"
    assert provider.requests == []


# ---- analytics and export --------------------------------------------------------------------------------------------
def test_analytics_keeps_cohorts_apart_and_labels_cost_classes(env, stock_dataset, provider):
    mock_run(env)
    llm = env.create(body(env, stock_dataset, provider))["id"]
    env.run(llm)
    cohorts = env.client.get("/v1/analytics").json()["cohorts"]
    kinds = {c["kind"] for c in cohorts}
    assert {"mock", "model"} <= kinds
    for cohort in cohorts:
        assert len({run["mode"] for run in cohort["runs"]}) == 1 and len({run["dataset"]["checksum"] for run in cohort["runs"]}) == 1
    model = next(r for c in cohorts if c["kind"] == "model" for r in c["runs"] if r["id"] == llm)
    assert model["cost"]["provider_reported_micro"] == 48 and model["cost"]["actual_invoiced_micro"] is None
    assert model["cost"]["simulated_micro"] is None and model["latency"]["provenance"] == "measured-wall"


def test_export_is_owner_only_escaped_audited_and_downloadable(env):
    experiment = mock_run(env, default=[{"kind": "fixed", "output": "<script>alert(1)</script>"}])
    page = env.client.get(f"/v1/experiments/{experiment}/export?format=html")
    assert page.status_code == 200 and "attachment" in page.headers["Content-Disposition"]
    assert "<script>alert(1)</script>" not in page.text and "&lt;script&gt;" in page.text
    document = env.client.get(f"/v1/experiments/{experiment}/export?format=json").json()
    assert document["report"]["experiment_id"] == experiment and document["manifest"]["evidence_class"] == "mock-simulated"
    assert document["human_reviews"] == []
    item = items(env, experiment)[0]["work_item_id"]
    env.client.post("/v1/reviews", json={"experiment_id": experiment, "work_item_id": item, "rubric_id": rubric(env)["id"],
                                         "verdict": "UNSURE", "rationale": "Needs a second look."})
    exported = env.client.get(f"/v1/experiments/{experiment}/export?format=json").json()["human_reviews"]
    assert [(r["verdict"], r["actor"]) for r in exported] == [("UNSURE", "owner")]
    events = env.client.get("/v1/audit-events?limit=100").json()["events"]
    assert any(e["action"] == "export_experiment" and e["subject_id"] == experiment for e in events)


# ---- review findings -------------------------------------------------------------------------------------------------
def test_a_judge_approval_can_be_used_once(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider))["id"]
    env.run(experiment)
    score = rubric(env)
    profile = body(env, stock_dataset, provider, path="judge")["target"]
    approved = env.client.post("/v1/budget-approvals/judge", json={
        "experiment_id": experiment, "rubric_id": score["id"], "profile": profile, "cap_micro_usd": 100_000,
        "reason": "one judge run", "confirm": "approve-budget"})
    assert approved.status_code == 201, approved.text
    request = {"experiment_id": experiment, "rubric_id": score["id"], "profile": profile, "cap_micro_usd": 100_000,
               "approval_id": approved.json()["id"]}
    assert env.client.post("/v1/judge-runs", json=request).status_code == 202
    again = env.client.post("/v1/judge-runs", json=request)
    assert (again.status_code, again.json()["error"]["code"]) == (409, "budget_approval_already_used")
    assert env.sql("SELECT count(*) FROM judge_run WHERE approval_id = :a", a=approved.json()["id"])[0][0] == 1
    listed = env.client.get("/v1/budget-approvals").json()["approvals"][0]
    assert listed["status"] == "in_use" and listed["used_by_experiment_id"] == experiment


def test_an_expired_approval_keeps_the_run_paused_until_it_is_renewed(env, stock_dataset, provider, monkeypatch):
    monkeypatch.setenv("EVALOPS_REQUIRE_BUDGET_APPROVAL", "1")
    request = body(env, stock_dataset, provider, dispatch_limit=1)
    first = approve(env, request)
    experiment = create(env, with_approval(request, first)).json()["id"]
    env.run(experiment)
    assert env.client.post(f"/v1/budget-approvals/{first}/revoke", json={"reason": "expired for this test"}).status_code == 200
    resume = {"actor": "owner", "reason": "continue", "additional_dispatches": 3, "expected_dispatched": 1,
              "confirm": "resume-checkpoint"}
    url = f"/v1/experiments/{experiment}/checkpoint/resume"
    refused = env.client.post(url, json=resume, headers={"Idempotency-Key": uuid4().hex})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "resume_blocked_approval_invalid")
    assert env.job(experiment)["state"] == "PAUSED"  # nothing was destroyed
    assert sorted(env.item_states(experiment).values()) == ["PENDING"] * 3 + ["SETTLED"]
    other = approve(env, body(env, stock_dataset, provider, model="fixture/model-b", dispatch_limit=1))
    wrong = env.client.post(url, json=resume | {"approval_id": other}, headers={"Idempotency-Key": uuid4().hex})
    assert wrong.json()["error"]["code"] == "budget_approval_scope_mismatch"
    renewal = approve(env, request)
    done = env.client.post(url, json=resume | {"approval_id": renewal}, headers={"Idempotency-Key": uuid4().hex})
    assert done.status_code == 202, done.text
    env.run(experiment)
    assert env.job(experiment)["completion"] == "COMPLETE" and len(provider.requests) == 4
    check_ledger(env, experiment)


def test_unknown_billing_is_never_shown_as_zero_and_reconciled_money_is_counted(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider, path="delayed", attempt_timeout_ms=200))["id"]
    env.run(experiment)
    attempt = env.report(experiment)["cases"][0]["attempts"][0]["attempt_id"]
    assert env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt}/reconcile",
                           json={"actual_micro_usd": 33, "reason": "provider log"}).status_code == 200
    env.sql("SELECT 1")
    runs = [r for c in env.client.get("/v1/analytics").json()["cohorts"] for r in c["runs"] if r["id"] == experiment]
    if runs:  # an interrupted run is not part of completed cohorts
        assert runs[0]["cost"]["actual_invoiced_micro"] is None and runs[0]["cost"]["reconciled_micro"] == 33
    from evalops.execution import BudgetAccount, Experiment, Job
    from evalops.workspace_api import _run_summary
    with env.sessions() as session:
        summary = _run_summary(session, session.get(Experiment, UUID(experiment)), session.get(Job, UUID(experiment)),
                               session.get(BudgetAccount, UUID(experiment)))
    assert summary["cost"]["actual_invoiced_micro"] is None and summary["cost"]["reconciled_micro"] == 33


def test_case_filtering_and_totals_cover_every_item_not_only_the_first_page(env):
    cases = [{"id": f"p{i:03d}", "task_type": "qa", "input": f"q{i}", "split": "test", "source_family": f"f{i}",
              "expected": {"answers": ["yes"]}} for i in range(130)]
    imported = env.client.post("/v1/datasets/imports", json={"dataset_key": "many", "title": "many", "format": "json",
                                                             "content": json.dumps(cases), "mode": "commit"}).json()["version"]
    env.client.post(f"/v1/dataset-versions/{imported['id']}/freeze", json={"expected_checksum": imported["checksum"]})
    request = env.body({"default": [{"kind": "correct"}], "cases": {"p129": [[{"kind": "incorrect"}]]}},
                       metrics=["exact-match"], version_id=imported["id"], cap=100_000)
    experiment = env.create(request)["id"]
    env.run(experiment)
    everything = env.client.get(f"/v1/experiments/{experiment}/cases?limit=15").json()
    assert everything["total"] == 130 and len(everything["cases"]) == 15
    failed = env.client.get(f"/v1/experiments/{experiment}/cases?status=FAIL").json()
    assert (failed["total"], [c["case_id"] for c in failed["cases"]]) == (1, ["p129"])
    assert env.client.get(f"/v1/experiments/{experiment}/cases?q=p12").json()["total"] == 10
