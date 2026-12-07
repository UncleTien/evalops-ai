"""T03 baseline registry, gate reports and API contracts on PostgreSQL. Expected verdicts come from the hand-made
scenarios (all outputs correct is the baseline, each candidate differs in one named, scripted way)."""

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.exc import DBAPIError

from tests.t02_helpers import threads

pytestmark = pytest.mark.postgres
CASES = json.loads((Path(__file__).parent / "fixtures/t03_cases.json").read_text())
ALL = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
CORRECT = {"default": [{"kind": "correct"}]}
POLICY = {
    "policy_key": "fixture-basic", "version": 1, "kind": "fixture", "description": "Fixture thresholds for tests only",
    "required_metrics": ["exact-match", "schema-validity"],
    "compatibility": {"allowed_changed_axes": ["target"]},
    "rules": [
        {"id": "pass-rate", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 0.75},
        {"id": "schema", "type": "min_quality_pass_rate", "metric": "schema-validity", "threshold": 1.0},
        {"id": "no-regress", "type": "max_regressed_cases", "metric": "exact-match", "max": 0},
        {"id": "critical", "type": "no_critical_regression"},
        {"id": "coverage", "type": "min_coverage", "metric": "exact-match", "threshold": 1.0},
        {"id": "errors", "type": "max_error_rate", "metric": "exact-match", "error": "any", "threshold": 0.0},
    ],
}


@pytest.fixture(scope="module")
def t03(env):
    imported = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t03-fixture", "title": "T03", "format": "json", "content": json.dumps(CASES), "mode": "commit"}).json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{imported['id']}/freeze", json={"expected_checksum": imported["checksum"]}).json()
    registered = env.client.post("/v1/gate-policies", json=POLICY)
    assert registered.status_code == 201, registered.text
    env.t03_version = frozen
    return frozen


def run(env, t03, scenario=CORRECT, metrics=ALL, **execution):
    created = env.create(env.body(scenario, metrics=metrics, version_id=t03["id"], **execution))
    env.run(created["id"])
    return created["id"]


def approve(env, exp, scope="main", predecessor=None, purpose="test-fixture-setup", confirm="approve-baseline"):
    return env.client.post("/v1/baselines", json={
        "scope_key": scope, "experiment_id": exp, "actor": "test-operator", "reason": "fixture baseline for tests",
        "purpose": purpose, "expected_predecessor_id": predecessor, "confirm": confirm})


def evaluate(env, scope, candidate, version=1, key="fixture-basic"):
    return env.client.post("/v1/gates/evaluate", json={"scope_key": scope, "candidate_experiment_id": candidate,
                                                      "policy_key": key, "policy_version": version})


def test_a_green_run_never_approves_itself(env, t03):
    exp = run(env, t03)
    assert env.job(exp)["state"] == "COMPLETED"
    assert env.sql("SELECT count(*) FROM baseline_approval WHERE experiment_id = :id", id=exp)[0][0] == 0
    assert env.client.get("/v1/baselines/none-yet").status_code == 404
    assert approve(env, exp, scope="needs-confirm", confirm="yes").json()["error"]["code"] == "confirmation_required"
    assert env.sql("SELECT count(*) FROM baseline_approval WHERE scope_key = 'needs-confirm'")[0][0] == 0


def test_approval_pins_the_experiment_actor_and_evidence(env, t03):
    exp = run(env, t03)
    response = approve(env, exp, scope="pin")
    assert response.status_code == 201, response.text
    data = response.json()
    manifest_checksum = env.client.get(f"/v1/experiments/{exp}").json()["manifest_checksum"]
    assert (data["revision"], data["purpose"], data["actor"], data["predecessor_id"]) == (1, "test-fixture-setup", "test-operator", None)
    assert data["manifest_checksum"] == manifest_checksum and data["superseded"] is False
    full = env.client.get(f"/v1/baseline-approvals/{data['approval_id']}").json()
    assert full["evidence"]["manifest_checksum"] == manifest_checksum and full["evidence"]["dataset"]["checksum"] == t03["checksum"]
    assert len(full["evidence"]["results"]) == 24  # 6 cases x 4 metrics, N/A rows included


def test_only_finished_complete_experiments_can_be_baselines(env, t03):
    queued = env.create(env.body(CORRECT, version_id=t03["id"]))["id"]
    assert approve(env, queued, scope="bad").json()["error"]["code"] == "experiment_not_finished"
    env.client.post(f"/v1/experiments/{queued}/cancel", json={})
    assert approve(env, queued, scope="bad").json()["error"]["code"] == "baseline_evidence_incomplete"
    partial = run(env, t03, {"default": [{"kind": "missing_usage"}]}, cap=330)  # budget exhaustion: PARTIAL
    assert env.job(partial)["completion"] == "PARTIAL"
    assert approve(env, partial, scope="bad").json()["error"]["code"] == "baseline_evidence_incomplete"
    unknown = run(env, t03, {"default": [{"kind": "missing_usage"}]})  # complete, but cost holds are unreconciled
    assert approve(env, unknown, scope="bad").json()["error"]["code"] == "baseline_has_unreconciled_cost"
    assert env.sql("SELECT count(*) FROM baseline_approval WHERE scope_key = 'bad'")[0][0] == 0
    assert approve(env, str(uuid4()), scope="bad").status_code == 404


def test_predecessor_history_and_supersession_keep_old_verdicts(env, t03):
    base1, base2, cand = run(env, t03), run(env, t03), run(env, t03)
    first = approve(env, base1, scope="hist").json()
    assert approve(env, base2, scope="hist").json()["error"]["code"] == "predecessor_conflict"  # needs the predecessor
    report = evaluate(env, "hist", cand)
    assert report.status_code == 201 and report.json()["verdict"] == "PASS"
    second = approve(env, base2, scope="hist", predecessor=first["approval_id"])
    assert second.status_code == 201 and second.json()["revision"] == 2 and second.json()["predecessor_id"] == first["approval_id"]
    assert approve(env, base2, scope="hist", predecessor=first["approval_id"]).json()["error"]["code"] == "predecessor_conflict"
    history = env.client.get("/v1/baselines/hist").json()
    assert [h["revision"] for h in history["history"]] == [1, 2]
    assert [h["superseded"] for h in history["history"]] == [True, False]
    assert history["current_approval_id"] == second.json()["approval_id"]
    old = env.client.get(f"/v1/gate-reports/{report.json()['report_id']}").json()
    assert old["verdict"] == "PASS" and old["baseline_superseded"] is True and old["baseline"]["approval_id"] == first["approval_id"]
    again = evaluate(env, "hist", cand)  # the new baseline gives its own, new report
    assert again.status_code == 201 and again.json()["report_id"] != old["report_id"]


def test_concurrent_promotions_have_exactly_one_winner(env, t03):
    experiments = [run(env, t03) for _ in range(6)]
    results, errors = threads(6, lambda i: approve(env, experiments[i], scope="race"))
    assert not errors
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409, 409, 409, 409, 409]
    assert {r.json()["error"]["code"] for r in results if r.status_code == 409} == {"predecessor_conflict"}
    assert env.sql("SELECT count(*), max(revision) FROM baseline_approval WHERE scope_key = 'race'")[0] == (1, 1)


def _rejected(env, query, **params):
    with pytest.raises(DBAPIError):
        env.sql(query, **params)


def test_registry_rows_are_append_only_at_the_database(env, t03):
    exp = run(env, t03)
    approval = approve(env, exp, scope="immutable").json()["approval_id"]
    cand = run(env, t03)
    report = evaluate(env, "immutable", cand).json()["report_id"]
    _rejected(env, "UPDATE baseline_approval SET actor = 'x' WHERE id = :id", id=approval)
    _rejected(env, "DELETE FROM baseline_approval WHERE id = :id", id=approval)
    _rejected(env, "TRUNCATE baseline_approval CASCADE")
    _rejected(env, "UPDATE gate_report SET verdict = 'PASS' WHERE id = :id", id=report)
    _rejected(env, "DELETE FROM gate_report WHERE id = :id", id=report)
    _rejected(env, "UPDATE gate_policy SET kind = 'release' WHERE policy_key = 'fixture-basic'")
    _rejected(env, "DELETE FROM gate_policy WHERE policy_key = 'fixture-basic'")


def test_database_refuses_invalid_approvals_even_with_direct_sql(env, t03):
    done, cand = run(env, t03), run(env, t03, {"default": [{"kind": "incorrect"}]})  # distinct manifest
    queued = env.create(env.body(CORRECT, version_id=t03["id"]))["id"]
    approve(env, done, scope="sqlguard")
    evidence = env.client.get(f"/v1/baseline-approvals/{env.sql('SELECT id FROM baseline_approval WHERE scope_key = :s', s='sqlguard')[0][0]}").json()["evidence"]
    insert = ("INSERT INTO baseline_approval (id, scope_key, revision, predecessor_id, experiment_id, manifest_checksum, "
              "evidence, evidence_digest, purpose, actor, reason) VALUES (gen_random_uuid(), :s, :r, :p, :e, :m, "
              "CAST(:ev AS jsonb), repeat('a', 64), 'release-baseline', 'a', 'r')")
    ev = json.dumps(evidence)
    manifest = env.client.get(f"/v1/experiments/{queued}").json()["manifest_checksum"]
    _rejected(env, insert, s="sqlguard2", r=1, p=None, e=queued, m=manifest, ev=json.dumps({"manifest_checksum": manifest}))  # not finished
    cand_manifest = env.client.get(f"/v1/experiments/{cand}").json()["manifest_checksum"]
    _rejected(env, insert, s="sqlguard3", r=1, p=None, e=cand, m=cand_manifest, ev=ev)  # evidence for another manifest
    _rejected(env, insert, s="sqlguard", r=1, p=None, e=cand, m=cand_manifest, ev=json.dumps({"manifest_checksum": cand_manifest}))  # scope already has a first approval
    first = env.sql("SELECT id FROM baseline_approval WHERE scope_key = 'sqlguard'")[0][0]
    _rejected(env, insert, s="sqlguard", r=3, p=first, e=cand, m=cand_manifest, ev=json.dumps({"manifest_checksum": cand_manifest}))  # skips a revision


def test_policy_registry_is_versioned_and_idempotent(env, t03):
    assert env.client.post("/v1/gate-policies", json=POLICY).status_code == 200
    changed = {**POLICY, "rules": [{"id": "x", "type": "min_coverage", "metric": "exact-match", "threshold": 0.5}]}
    assert env.client.post("/v1/gate-policies", json=changed).json()["error"]["code"] == "policy_version_conflict"
    assert env.client.post("/v1/gate-policies", json={**changed, "version": 2}).status_code == 201
    assert env.client.post("/v1/gate-policies", json={**POLICY, "rules": []}).status_code == 422
    assert env.client.post("/v1/gate-policies", json={**POLICY, "kind": "release"}).status_code == 422
    stored = env.client.get("/v1/gate-policies/fixture-basic/1").json()
    assert stored["policy"] == json.loads(json.dumps(stored["policy"])) and len(stored["checksum"]) == 64
    assert env.client.get("/v1/gate-policies/fixture-basic/99").status_code == 404


def test_passing_candidate_report_replays_and_matches_the_html_view(env, t03):
    base, cand = run(env, t03), run(env, t03)
    approve(env, base, scope="pass")
    response = evaluate(env, "pass", cand)
    assert response.status_code == 201
    report = response.json()
    assert (report["verdict"], report["exit_code"], report["release_eligible"]) == ("PASS", 0, False)
    assert report["policy"] == {"policy_key": "fixture-basic", "version": 1, "kind": "fixture", "approved_by": None}
    assert report["baseline"]["purpose"] == "test-fixture-setup" and report["candidate"]["experiment_id"] == cand
    assert [r["rule_id"] for r in report["rules"]][0] == "required-evidence"
    em = report["comparison"]["metrics"]["exact-match"]
    assert (em["n_valid_pairs"], em["counts"]["still_pass"], em["pair_coverage"]) == (4, 4, 1.0)
    again = evaluate(env, "pass", cand)
    assert again.status_code == 200 and again.json()["report_id"] == report["report_id"]  # idempotent
    replay = env.client.post(f"/v1/gate-reports/{report['report_id']}/replay", json={}).json()
    assert replay["identical"] and replay["candidate_evidence_unchanged"] and replay["baseline_evidence_intact"]
    assert replay["recorded_verdict"] == replay["replayed_verdict"] == "PASS"
    html = env.client.get(f"/v1/gate-reports/{report['report_id']}/view").text
    assert "Gate verdict: PASS" in html and "trace (candidate)" in html and "export not configured" in html
    assert "no Langfuse link" in html and "https://" not in html  # T04: local evidence only, never a made-up link
    for case in ("qa-a", "qa-b", "qa-c", "qa-d"):
        assert f"<td>{case}</td>" in html
    shown = re.findall(r"<td>(PASS|FAIL|INCONCLUSIVE)</td>", html)
    assert len(shown) >= len(report["rules"]) and set(shown) == {"PASS"}
    assert env.client.post("/v1/comparisons", json={"scope_key": "pass", "candidate_experiment_id": cand,
                                                    "policy_key": "fixture-basic", "policy_version": 1}).json()["rejected"] is False


def test_critical_regression_fails_and_names_the_case(env, t03):
    base, cand = run(env, t03), run(env, t03, {"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "incorrect"}]]}})
    approve(env, base, scope="critical")
    report = evaluate(env, "critical", cand).json()
    assert (report["verdict"], report["exit_code"]) == ("FAIL", 10)
    rules = {r["rule_id"]: r for r in report["rules"]}
    assert rules["critical"]["status"] == "FAIL" and rules["critical"]["actual"]["critical_regressed"] == [
        "exact-match:qa-a", "normalized-exact-match:qa-a"]  # the wildcard rule spans every baseline metric
    assert rules["pass-rate"]["status"] == "PASS" and rules["no-regress"]["actual"]["case_ids"] == ["qa-a"]
    assert report["compatibility"]["changed_axes"] == ["target"]
    html = env.client.get(f"/v1/gate-reports/{report['report_id']}/view").text
    assert "Gate verdict: FAIL" in html and "regressed" in html


def test_missing_required_metric_is_inconclusive_and_missing_baseline_too(env, t03):
    base = run(env, t03)
    approve(env, base, scope="incon")
    candidate = run(env, t03, metrics=["exact-match"])  # schema-validity never ran
    report = evaluate(env, "incon", candidate).json()
    assert (report["verdict"], report["exit_code"], report["persisted"]) == ("INCONCLUSIVE", 20, True)
    assert report["missing_evidence"]["metrics_not_run"] == ["schema-validity"]
    none = evaluate(env, "no-such-scope", candidate)
    assert none.status_code == 200 and none.json()["verdict"] == "INCONCLUSIVE"
    assert none.json()["reasons"] == ["baseline_missing"] and none.json()["persisted"] is False and none.json()["exit_code"] == 20


def test_budget_exhausted_candidate_fails_on_coverage_not_silently_passes(env, t03):
    base = run(env, t03)
    approve(env, base, scope="coverage")
    # cap 330 funds three unknown-usage holds, the other three items are BUDGET_BLOCKED (MISSING evidence)
    partial = run(env, t03, {"default": [{"kind": "missing_usage"}]}, cap=330)
    assert env.job(partial)["completion"] == "PARTIAL"
    report = evaluate(env, "coverage", partial).json()
    rules = {r["rule_id"]: r for r in report["rules"]}
    assert report["verdict"] == "FAIL" and rules["coverage"]["status"] == "FAIL"
    assert rules["coverage"]["actual"]["coverage"] == 0.25  # qa-a only: ext-a and ext-b are N/A, qa-b/c/d blocked
    assert report["comparison"]["metrics"]["exact-match"]["counts"]["operational_regression"] == 3


def test_incompatible_or_unfinished_candidates_are_rejected_not_scored(env, t03):
    base = run(env, t03)
    approve(env, base, scope="compat")
    other = env.create(env.body(CORRECT, version_id=env.version["id"]))["id"]  # the T02 dataset: another cohort
    env.run(other)
    rejected = evaluate(env, "compat", other)
    assert rejected.status_code == 409 and rejected.json()["error"]["code"] == "incompatible_comparison"
    assert {i["field"] for i in rejected.json()["error"]["issues"]} >= {"dataset_identity"}
    assert env.sql("SELECT count(*) FROM gate_report WHERE candidate_experiment_id = :id", id=other)[0][0] == 0
    queued = env.create(env.body(CORRECT, version_id=t03["id"]))["id"]
    assert evaluate(env, "compat", queued).json()["error"]["code"] == "experiment_not_finished"
    assert evaluate(env, "compat", str(uuid4())).status_code == 404
    assert env.client.post("/v1/gates/evaluate", json={"scope_key": "compat", "candidate_experiment_id": base,
                                                       "policy_key": "fixture-basic", "policy_version": 7}).status_code == 404
    prompt_changed = env.create(env.body(CORRECT, version_id=t03["id"]) | {"prompt_template": "Question: {input}"})["id"]
    env.run(prompt_changed)
    assert evaluate(env, "compat", prompt_changed).json()["error"]["issues"] == [
        {"code": "incompatible_comparison", "field": "axis_prompt"}]  # the policy allows only the target axis


def test_gate_requests_and_reports_are_validated_and_free_of_secrets(env, t03):
    assert env.client.post("/v1/gates/evaluate", json={"candidate_experiment_id": str(uuid4()), "policy_key": "p",
                                                       "policy_version": 1}).status_code == 422
    base, cand = run(env, t03), run(env, t03)
    approve(env, base, scope="redact")
    text = json.dumps(evaluate(env, "redact", cand).json())
    html = env.client.get(f"/v1/gate-reports/{evaluate(env, 'redact', cand).json()['report_id']}/view").text
    secrets = [os.environ.get("EVALOPS_OPERATOR_TOKEN", ""), os.environ.get("EVALOPS_POSTGRES_PASSWORD", ""), "Bearer "]
    for secret in filter(None, secrets):
        assert secret not in text and secret not in html
    assert '"output"' not in text  # target output text never enters the gate evidence
    assert env.client.get("/v1/gate-reports/" + str(uuid4())).status_code == 404


def test_concurrent_identical_gate_evaluations_return_one_report(env, t03):
    base, cand = run(env, t03), run(env, t03)
    approve(env, base, scope="idem")
    results, errors = threads(6, lambda _: evaluate(env, "idem", cand))
    assert not errors
    assert sorted(r.status_code for r in results) == [200] * 5 + [201]
    assert len({r.json()["report_id"] for r in results}) == 1


def test_unknown_candidate_is_an_error_even_without_a_baseline(env, t03):
    assert evaluate(env, "no-such-scope", str(uuid4())).status_code == 404


def test_replay_survives_a_software_version_change(env, t03, monkeypatch):
    base, cand = run(env, t03), run(env, t03)
    approve(env, base, scope="upgrade")
    report = evaluate(env, "upgrade", cand).json()
    from evalops import release
    monkeypatch.setattr(release, "SOFTWARE_VERSION", "9.9.9")
    replay = env.client.post(f"/v1/gate-reports/{report['report_id']}/replay", json={}).json()
    assert replay["identical"] and replay["candidate_evidence_unchanged"] and replay["software_version_changed"] is True


def test_lean_policy_does_not_pass_a_partial_candidate_through_the_api(env, t03):
    lean = {**POLICY, "policy_key": "lean", "required_metrics": ["exact-match"], "rules": [
        {"id": "pass-rate", "type": "min_quality_pass_rate", "metric": "exact-match", "threshold": 0.75},
        {"id": "no-regress", "type": "max_regressed_cases", "metric": "exact-match", "max": 0},
        {"id": "critical", "type": "no_critical_regression"}]}
    assert env.client.post("/v1/gate-policies", json=lean).status_code == 201
    base = run(env, t03)
    approve(env, base, scope="lean")
    partial = run(env, t03, {"default": [{"kind": "missing_usage"}]}, cap=330)
    report = evaluate(env, "lean", partial, key="lean").json()
    assert (report["verdict"], report["exit_code"]) == ("INCONCLUSIVE", 20)
