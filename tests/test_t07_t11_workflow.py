# ruff: noqa: F811
"""T07-T11 on PostgreSQL through the public API: stored analyses and replay, stage diagnosis against the synthetic
reference application, blind calibration, governed feedback, trade-offs, roles and immutability. Keyless, loopback only.

Expected values are derived by hand from the scripted outputs in each test.
"""

import json
import re
import threading
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from evalops import judge
from evalops.api import create_app
from evalops.database import Settings
from examples.rag_reference.app import ReferenceApp
from tests.t02_helpers import TOKEN

pytestmark = pytest.mark.postgres
REVIEWER_TOKEN = "t07-reviewer-local-test-token-000000"
RAG = __import__("pathlib").Path(__file__).parents[1] / "examples/rag_reference"
CORRECT, WRONG = [{"kind": "correct"}], [{"kind": "incorrect"}]


@pytest.fixture(scope="module")
def reviewer(env):
    client = TestClient(create_app(Settings(env.url, TOKEN, REVIEWER_TOKEN, "alex")),
                        headers={"Authorization": f"Bearer {REVIEWER_TOKEN}"})
    with client:
        yield client


def post(client, path, body, status=201):
    response = client.post(path, json=body)
    assert response.status_code == status, f"{path}: {response.status_code} {response.text}"
    return response.json()


def code_get(client, path):
    response = client.get(path)
    return response.status_code, response.json().get("error", {}).get("code")


def code(client, path, body):
    response = client.post(path, json=body)
    return response.status_code, response.json().get("error", {}).get("code")


def qa_run(env, cases=None, **execution):
    created = env.create(env.body({"default": CORRECT, "cases": cases or {}}, metrics=["exact-match"], **execution))
    env.run(created["id"])
    return created["id"]


def untouched(env):
    return env.sql("SELECT (SELECT count(*) FROM experiment), (SELECT count(*) FROM attempt), "
                   "(SELECT count(*) FROM budget_event), (SELECT count(*) FROM gate_report), "
                   "(SELECT count(*) FROM baseline_approval), "
                   "(SELECT count(*) FROM dataset_version WHERE state = 'FROZEN')")[0]


# ---- T07 ------------------------------------------------------------------------------------------------------------
def test_stability_and_paired_reports_are_stored_replayable_and_change_nothing(env, reviewer):
    # Three planned repeats. qa-a fails every repeat in the candidate, qa-b fails once (majority still passes).
    base = qa_run(env, repeats=3)
    cand = qa_run(env, cases={"qa-a": [WRONG, WRONG, WRONG], "qa-b": [WRONG, CORRECT, CORRECT]}, repeats=3)
    before = untouched(env)
    stability = post(env.client, "/v1/analyses/stability", {"experiment_id": cand, "metric": "exact-match"})
    result = stability["result"]
    assert result["evidence_class"] == "mock-simulated"
    by_case = {c["case_id"]: c["classification"] for c in result["cases"]}
    assert (by_case["qa-a"], by_case["qa-b"], by_case["qa-c"]) == ("consistent_fail", "quality_flaky", "consistent_pass")

    body = {"baseline_experiment_id": base, "candidate_experiment_id": cand, "metrics": ["exact-match"],
            "primary_metric": "exact-match", "cluster": "case", "seed": 7, "resamples": 500,
            "allowed_axes": ["target"]}
    first, second = (post(env.client, "/v1/analyses/paired", body) for _ in range(2))
    assert first["digest"] == second["digest"]  # same evidence, same seed
    metric = first["result"]["metrics"]["exact-match"]
    assert (metric["b_pass_to_fail"], metric["c_fail_to_pass"], metric["role"]) == (1, 0, "primary")
    assert metric["mcnemar_p"] == 1.0 and metric["holm_adjusted_p"] == 1.0  # one discordant pair proves nothing
    assert untouched(env) == before

    replay = post(reviewer, f"/v1/analyses/{first['id']}/replay", {}, status=200)
    assert replay["identical"] is True
    assert reviewer.get(f"/v1/analyses/{first['id']}").json()["digest"] == first["digest"]
    assert code(reviewer, "/v1/analyses/paired", body) == (403, "owner_required")
    assert reviewer.get(f"/v1/analyses/{first['id']}/export").status_code == 403
    exported = env.client.get(f"/v1/analyses/{first['id']}/export")
    assert exported.status_code == 200 and "attachment" in exported.headers["content-disposition"]
    assert env.sql("SELECT count(*) FROM audit_event WHERE action = 'export_analysis'")[0][0] == 1
    for statement in ("UPDATE analysis_report SET digest = repeat('0', 64)", "DELETE FROM analysis_report",
                      "TRUNCATE analysis_report"):
        with pytest.raises(DBAPIError):
            env.sql(statement)


def test_paired_refuses_incompatible_or_unfinished_runs(env):
    one = qa_run(env)
    two = qa_run(env, repeats=2)
    queued = env.create(env.body({"default": CORRECT}, metrics=["exact-match"]))["id"]
    body = {"baseline_experiment_id": one, "candidate_experiment_id": two, "metrics": ["exact-match"],
            "primary_metric": "exact-match", "allowed_axes": ["target"]}
    status, error = code(env.client, "/v1/analyses/paired", body)
    assert status == 409 and error.startswith("incompatible_")
    assert code(env.client, "/v1/analyses/paired", body | {"candidate_experiment_id": queued})[0] == 409
    assert code(env.client, "/v1/analyses/stability",
                {"experiment_id": one, "metric": "field-accuracy"}) == (422, "metric_not_run")
    assert code(env.client, "/v1/analyses/paired", body | {"resamples": 10**9})[0] == 422


# ---- T11 ------------------------------------------------------------------------------------------------------------
def test_pareto_excludes_unfinished_incompatible_and_incomplete_runs(env):
    good = qa_run(env)
    worse = qa_run(env, cases={"qa-a": [WRONG]})
    other_cohort = env.create(env.body({"default": CORRECT}, metrics=["exact-match", "normalized-exact-match"]))["id"]
    env.run(other_cohort)
    queued = env.create(env.body({"default": CORRECT}, metrics=["exact-match"]))["id"]
    result = post(env.client, "/v1/analyses/pareto", {
        "experiment_ids": [good, worse, other_cohort, queued], "quality_metric": "exact-match"})["result"]
    points = {p["id"]: p for p in result["points"]}
    assert (points[good]["quality"], points[worse]["quality"]) == (1.0, 0.75)  # 4 QA cases, one wrong
    assert points[good]["cost_provenance"] == "simulated" and points[good]["latency_provenance"] == "simulated"
    assert good in result["frontier"]
    reasons = {e["id"]: e["reason"] for e in result["excluded"]}
    assert reasons == {other_cohort: "incompatible_cohort", queued: "incomplete_run"}
    assert code(env.client, "/v1/analyses/pareto",
                {"experiment_ids": [good, good], "quality_metric": "exact-match"}) == (422, "duplicate_experiment")


def test_a_stored_pareto_report_is_explained_with_resolvable_citations_and_nothing_changes(env, reviewer):
    good = qa_run(env)
    worse = qa_run(env, cases={"qa-a": [WRONG]})
    report = post(env.client, "/v1/analyses/pareto", {"experiment_ids": [good, worse], "quality_metric": "exact-match"})
    path = f"/v1/analyses/{report['id']}/explain"
    stored = reviewer.get(f"/v1/analyses/{report['id']}").json()["result"]
    before = env.client.get("/v1/analyses?kind=pareto").json()["total"]
    for client in (env.client, reviewer):
        for query in ("", "?topic=frontier", "?topic=excluded", f"?topic=dominance&run_id={worse}"):
            answer = client.get(path + query).json()
            assert answer["generated_by"] == "deterministic-template" and answer["report_id"] == report["id"]
            for statement in answer["statements"]:
                assert statement["citations"]
                for cite in statement["citations"]:
                    node = stored
                    for token in cite["path"].split("/")[1:]:
                        node = node[int(token)] if isinstance(node, list) else node[token]
                    assert node == cite["value"]
    dominance = reviewer.get(path + f"?topic=dominance&run_id={worse}").json()["statements"][0]["text"]
    assert dominance.startswith(f"Run {good} dominates run {worse}")
    # Read-only: no write verb exists on the path, errors are explicit, and no report was created by asking.
    assert [env.client.request(m, path).status_code for m in ("POST", "PUT", "PATCH", "DELETE")] == [405] * 4
    assert code_get(reviewer, path + "?topic=ranking")[0] == 422
    assert code_get(reviewer, path + "?topic=dominance") == (422, "run_id_required")
    assert code_get(reviewer, path + "?topic=dominance&run_id=nope") == (422, "run_not_in_report")
    assert code_get(reviewer, f"/v1/analyses/{uuid4()}/explain")[0] == 404
    other = post(env.client, "/v1/analyses/stability", {"experiment_id": good, "metric": "exact-match"})
    assert code_get(reviewer, f"/v1/analyses/{other['id']}/explain") == (422, "explanation_not_supported")
    assert env.client.get("/v1/analyses?kind=pareto").json()["total"] == before


# ---- T09 ------------------------------------------------------------------------------------------------------------
@pytest.fixture
def rag(monkeypatch):
    app = ReferenceApp()
    url = f"http://127.0.0.1:{app.server_port}/answer"
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS", url)
    thread = threading.Thread(target=app.serve_forever, daemon=True)
    thread.start()
    try:
        yield app, url
    finally:
        app.shutdown()
        app.server_close()
        thread.join(timeout=5)


def test_diagnosis_matches_injected_faults_and_abstains_when_the_trace_is_inadequate(env, reviewer, rag):
    app, url = rag
    imported = post(env.client, "/v1/datasets/imports", {
        "dataset_key": "t09-rag", "title": "Synthetic RAG reference", "format": "json",
        "content": (RAG / "cases.json").read_text(), "mode": "commit"})["version"]
    post(env.client, f"/v1/dataset-versions/{imported['id']}/freeze", {"expected_checksum": imported["checksum"]}, 200)
    request = env.body({}, metrics=["exact-match"], version_id=imported["id"])
    request["target"] = {"adapter": "external-http", "adapter_version": "1", "target_id": "rag-reference",
                         "revision": "1", "endpoint": url, "idempotency_header": True,
                         "budget_mode": "fixture-accounted"}
    experiment = env.create(request)["id"]
    env.run(experiment)
    labels = json.loads((RAG / "labels.json").read_text())

    # Without stage records every failure is an abstention, never a guess.
    blind = post(env.client, "/v1/analyses/diagnosis", {"experiment_id": experiment, "labels": labels})["result"]
    assert (blind["summary"]["applicable"], blind["summary"]["attributed"]) == (7, 0)
    assert {c["trace_aware"]["reason"] for c in blind["cases"] if c["trace_aware"]["status"] == "abstain"} == {
        "no_trace_evidence"}

    records = app.records
    path = f"/v1/experiments/{experiment}/stage-evidence"
    assert code(reviewer, path, {"records": records}) == (403, "owner_required")
    assert code(env.client, path, {"records": [records[0] | {"app_identity": "rag-reference@2"}]}) == (
        409, "app_identity_mismatch")
    assert code(env.client, path, {"records": [records[0] | {"attempt_id": str(uuid4())}]}) == (
        409, "attempt_not_in_experiment")
    assert code(env.client, f"/v1/experiments/{qa_run(env)}/stage-evidence", {"records": records[:1]}) == (
        409, "stage_evidence_needs_an_application_target")
    assert post(env.client, path, {"records": records})["stored"] == len(records)
    assert post(env.client, path, {"records": records}) == {"stored": 0, "duplicates": len(records)}

    report = post(env.client, "/v1/analyses/diagnosis", {"experiment_id": experiment, "labels": labels})
    assert code(env.client, path, {"records": [records[0] | {"observed_at": "2026-01-01T00:00:00"}]})[0] == 422
    result = report["result"]
    stages = {c["case_id"]: (c["trace_aware"]["status"], c["trace_aware"]["stage"] or c["trace_aware"]["reason"])
              for c in result["cases"]}
    assert stages == {
        "rag-01": ("not_applicable", "no_failure"), "rag-02": ("attributed", "retrieval"),
        "rag-03": ("attributed", "context"), "rag-04": ("attributed", "generation"),
        "rag-05": ("attributed", "parser"), "rag-06": ("attributed", "tool"),
        "rag-07": ("abstain", "partial_trace"), "rag-08": ("abstain", "conflicting_evidence"),
        "rag-09": ("not_applicable", "no_failure"), "rag-10": ("not_applicable", "no_failure")}
    summary = result["summary"]
    assert (summary["attributed"], summary["abstained"], summary["correct"], summary["wrong"]) == (5, 2, 5, [])
    # The labels are used for scoring only: without them the attributions are the same.
    unlabelled = post(env.client, "/v1/analyses/diagnosis", {"experiment_id": experiment})["result"]
    assert unlabelled["cases"] == result["cases"]
    assert post(env.client, f"/v1/analyses/{report['id']}/replay", {}, 200)["identical"] is True
    with pytest.raises(DBAPIError):
        env.sql("DELETE FROM stage_evidence")


# ---- T08 ------------------------------------------------------------------------------------------------------------
def judge_run(env, experiment, rubric_id, cases=None, **extra):
    run = post(env.client, "/v1/judge-runs", {
        "experiment_id": experiment, "rubric_id": rubric_id,
        "profile": {"adapter": "mock-judge", "default": "high", "cases": cases or {}},
        "cap_micro_usd": 100_000, **extra}, 202)
    while judge.run_once(env.sessions):
        pass
    return run["id"]


def test_blind_calibration_hides_judge_opinions_until_the_reviewer_has_labelled(env, reviewer):
    experiment = qa_run(env, cases={"qa-a": [WRONG]})
    rubric = post(env.client, "/v1/rubrics", {"rubric_key": "calib", "criteria": "States the fact.", "scale_min": 1,
                                              "scale_max": 5, "pass_score": 4})
    run = judge_run(env, experiment, rubric["id"], {"qa-a": "low"})
    study = post(env.client, "/v1/calibration-studies", {"name": "first study", "judge_run_id": run,
                                                         "held_out_percent": 0})
    assert study["items"] == 6 and study["splits"] == {"calibration": 6, "held_out": 0}  # 4 QA and 2 extraction
    other = judge_run(env, experiment, rubric["id"], {"qa-a": "low"})  # same outputs, so hidden as well
    visible = reviewer.get(f"/v1/experiments/{experiment}/judge-runs").json()
    assert visible == {"runs": [], "hidden_until_labelled": 2}
    assert len(env.client.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"]) == 2
    assert other != run
    report_body = {"study_id": study["id"], "split": "all"}
    early = post(env.client, "/v1/analyses/calibration", report_body)
    assert reviewer.get(f"/v1/analyses/{early['id']}").json()["error"]["code"] == "label_before_reading_judge_results"
    assert code(reviewer, f"/v1/analyses/{early['id']}/replay", {})[0] == 403
    assert early["id"] not in {r["id"] for r in reviewer.get("/v1/analyses").json()["reports"]}

    assignment = reviewer.get(f"/v1/calibration-studies/{study['id']}/assignment").json()
    assert assignment["remaining"] == 6
    assert all(set(item) == {"work_item_id", "input", "reference", "output"} for item in assignment["items"])
    cases = {c["work_item_id"]: c["case_id"] for c in env.report(experiment)["cases"]}
    labels = f"/v1/calibration-studies/{study['id']}/labels"
    first = assignment["items"][0]["work_item_id"]
    assert code(reviewer, labels, {"work_item_id": first, "score": 9}) == (422, "score_outside_scale")
    assert code(reviewer, labels, {"work_item_id": first, "score": 3, "reviewer": "owner"})[0] == 422
    judge_scores = {r["work_item_id"]: r["score"]
                    for r in next(x for x in env.client.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"]
                                  if x["id"] == run)["results"]}
    # The reviewer agrees on the five other answers and gives the wrong one a score the judge did not give.
    for item in assignment["items"]:
        item_id = item["work_item_id"]
        score = judge_scores[item_id] if cases[item_id] != "qa-a" else judge_scores[item_id] + 1
        post(reviewer, labels, {"work_item_id": item_id, "score": score})
    assert code(reviewer, labels, {"work_item_id": first, "score": 3}) == (409, "already_labelled")
    assert len(reviewer.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"]) == 2
    # The report made before any label still replays: it is pinned to the labels that existed then.
    assert post(env.client, f"/v1/analyses/{early['id']}/replay", {}, 200)["identical"] is True

    final = post(env.client, "/v1/analyses/calibration", report_body)
    seen = reviewer.get(f"/v1/analyses/{final['id']}").json()["result"]
    alex = seen["reviewers"]["alex"]
    assert alex["exact_agreement"] == pytest.approx(5 / 6) and alex["disagreements"] == ["qa-a"]
    assert seen["between_reviewers"] is None and "advisory" in seen["claim"]
    assert alex["blinding_enforced"] is True
    assert len(seen["label_events"]) == 6 and {e["reviewer"] for e in seen["label_events"]} == {"alex"}
    for statement in ("UPDATE calibration_label SET score = 1", "DELETE FROM calibration_study"):
        with pytest.raises(DBAPIError):
            env.sql(statement)

    # Test-retest and verbosity sensitivity are comparisons of two judge runs over the same outputs.
    padded = judge_run(env, experiment, rubric["id"], {"qa-a": "low"}, perturbation="verbose")
    consistency = post(env.client, "/v1/analyses/judge-consistency",
                       {"first_run_id": run, "second_run_id": padded})["result"]
    assert consistency["varied"] == ["perturbation"] and consistency["exact_agreement"] == 1.0
    assert code(env.client, "/v1/analyses/judge-consistency",
                {"first_run_id": run, "second_run_id": str(uuid4())})[0] == 404


# ---- T10 ------------------------------------------------------------------------------------------------------------
def policy(env, **over):
    body = {"name": f"p-{uuid4().hex[:8]}", "purpose": "Collect consented answers for review.", "sample_percent": 100,
            "retention_days": 30, "daily_limit": 50} | over
    return post(env.client, "/v1/feedback/policies", body)


def submission(policy_id, **over):
    return {"policy_id": policy_id, "source_ref": uuid4().hex, "consent_ref": "consent-form-7",
            "rights_confirmed": True, "input": "Which room is the archive?", "output": "Room four."} | over


def test_feedback_is_consented_redacted_bounded_and_never_ground_truth_by_itself(env, reviewer, monkeypatch):
    monkeypatch.setenv("EVALOPS_OPERATOR_TOKEN", TOKEN)  # the running process's own secrets are always refused
    active = policy(env, daily_limit=3)
    items = "/v1/feedback/items"
    assert code(reviewer, "/v1/feedback/policies", {})[0] == 403
    assert code(reviewer, items, submission(active["id"])) == (403, "owner_required")
    assert code(env.client, items, submission(active["id"], consent_ref=" ")) == (403, "consent_and_rights_required")
    assert code(env.client, items, submission(active["id"], rights_confirmed=False))[0] == 403
    leaked = "password: hunter2hunter2"
    assert code(env.client, items, submission(active["id"], output=leaked)) == (422, "credential_in_content")
    assert code(env.client, items, submission(active["id"], output=f"token {TOKEN}"))[0] == 422

    request = submission(active["id"], input="Mail jo.doe@example.org or ring +44 20 7946 0958 about room four.")
    stored = post(env.client, items, request)
    assert stored["stored"] is True and stored["redactions"] == 2
    row = env.sql("SELECT input FROM feedback_item WHERE id = :i", i=stored["id"])[0][0]
    assert row == "Mail [email] or ring [phone] about room four."
    assert post(env.client, items, request) == {"stored": False, "reason": "duplicate"}
    none = policy(env, sample_percent=0)
    assert post(env.client, items, submission(none["id"])) == {"stored": False, "reason": "not_sampled"}
    received = {p["id"]: p["received"] for p in env.client.get("/v1/feedback/policies").json()["policies"]}
    assert received[none["id"]] == {"sampled": 0, "not_sampled": 1}
    assert received[active["id"]] == {"sampled": 1, "not_sampled": 0}  # the duplicate is not counted twice
    with pytest.raises(DBAPIError):
        env.sql("DELETE FROM feedback_receipt")

    second = post(env.client, items, submission(active["id"], input="Which floor holds the atlas?"))
    post(env.client, items, submission(active["id"], input="Who holds the key?"))
    assert code(env.client, items, submission(active["id"])) == (429, "daily_limit_reached")

    decision = f"/v1/feedback/items/{stored['id']}/decision"
    assert code(reviewer, decision, {"decision": "APPROVE", "reason": "looks right"}) == (422, "ground_truth_required")
    proposal = {"item_ids": [stored["id"]], "dataset_key": "feedback-candidates", "title": "Reviewed feedback",
                "confirm": "create-draft"}
    assert code(env.client, "/v1/feedback/proposals", proposal) == (409, "only_approved_items_can_be_proposed")
    approved = post(reviewer, decision, {"decision": "APPROVE", "expected_answer": "Room 4", "reason": "checked"}, 200)
    assert (approved["status"], approved["decided_by"], approved["output"]) == ("APPROVED", "alex", "Room four.")
    assert code(reviewer, decision, {"decision": "REJECT", "reason": "again"}) == (409, "item_already_decided")
    assert code(reviewer, "/v1/feedback/proposals", proposal) == (403, "owner_required")
    assert code(env.client, "/v1/feedback/proposals", proposal | {"confirm": "yes"})[0] == 422

    frozen_before = env.sql("SELECT count(*) FROM dataset_version WHERE state = 'FROZEN'")[0][0]
    draft = post(env.client, "/v1/feedback/proposals", proposal)
    assert (draft["state"], draft["cases"]) == ("DRAFT", 1)
    manifest = env.client.get(f"/v1/dataset-versions/{draft['version_id']}").json()["manifest"]
    assert manifest["cases"][0]["expected"] == {"answers": ["Room 4"]}  # the reviewer's truth, not the model output
    assert env.sql("SELECT count(*) FROM dataset_version WHERE state = 'FROZEN'")[0][0] == frozen_before
    post(reviewer, f"{items}/{second['id']}/decision", {"decision": "REJECT", "reason": "off topic"}, 200)

    for statement in ("UPDATE feedback_item SET output = 'rewritten' WHERE output IS NOT NULL",
                      "UPDATE feedback_item SET status = 'APPROVED' WHERE status = 'REJECTED'",
                      "DELETE FROM feedback_item", "TRUNCATE feedback_item"):
        with pytest.raises(DBAPIError):
            env.sql(statement)

    newer = policy(env, name=active["name"])
    assert newer["version"] == 2
    assert code(env.client, items, submission(active["id"])) == (409, "policy_superseded")


def test_expired_feedback_loses_its_content_and_cannot_be_used(env):
    active = policy(env, retention_days=1)
    stored = post(env.client, "/v1/feedback/items", submission(active["id"]))
    assert code(env.client, "/v1/feedback/items",
                submission(active["id"], consent_ref="jo@example.org")) == (422, "consent_ref_must_be_opaque")
    post(env.client, f"/v1/feedback/items/{stored['id']}/decision",
         {"decision": "APPROVE", "expected_answer": "Room 4", "reason": "checked"}, 200)
    env.sql("ALTER TABLE feedback_item DISABLE TRIGGER feedback_item_guard_rows")
    env.sql("UPDATE feedback_item SET expires_at = :t WHERE id = :i", t=datetime(2020, 1, 1, tzinfo=UTC), i=stored["id"])
    env.sql("ALTER TABLE feedback_item ENABLE TRIGGER feedback_item_guard_rows")
    env.worker().purge_feedback()  # the worker enforces retention without anyone reading the queue
    row = env.sql("SELECT status, input, output, context, expected_answer, consent_ref FROM feedback_item "
                  "WHERE id = :i", i=stored["id"])[0]
    assert tuple(row) == ("EXPIRED", None, None, None, None, "consent-form-7")
    assert code(env.client, f"/v1/feedback/items/{stored['id']}/decision",
                {"decision": "REJECT", "reason": "late"}) == (409, "item_already_decided")


def test_a_judge_rationale_is_scrubbed_before_it_is_stored():
    assert judge.safe_rationale("Ask sam@example.org") == "Ask [email]"
    planted = "=".join(("api_key", "x" * 12))  # assembled so the repository holds nothing that looks like a key
    assert judge.safe_rationale(planted) == "[withheld: credential-like content]"


def test_every_route_needs_a_credential_and_the_reviewer_can_write_only_judgements(env, reviewer):
    """Swept from the published schema, so a new route cannot silently escape the central rule."""
    routes = [(method.upper(), re.sub(r"\{[^}]+\}", str(uuid4()), path))
              for path, methods in env.client.app.openapi()["paths"].items() for method in methods
              if path.startswith("/v1")]
    assert len(routes) > 60
    anonymous = TestClient(env.client.app)
    for method, path in routes:
        assert anonymous.request(method, path).status_code == 401, (method, path)
        assert method in ("GET", "POST"), (method, path)
    writable = sorted({path for method, path in routes if method == "POST"
                       and reviewer.post(path, json={}).status_code != 403})
    allowed = re.compile(r"^/v1/(reviews|calibration-studies/[^/]+/labels|feedback/items/[^/]+/decision|comparisons"
                         r"|pair-studies/[^/]+/(labels|adjudications)"
                         r"|experiments/estimate|judge-runs/estimate|prompt-versions/[^/]+/preview"
                         r"|gate-reports/[^/]+/replay|analyses/[^/]+/replay)$")
    assert writable and all(allowed.match(path) for path in writable), writable
    for method, path in routes:
        if method == "GET" and (path.endswith("/export") or path == "/v1/audit-events"):
            assert reviewer.get(path).status_code == 403, path
