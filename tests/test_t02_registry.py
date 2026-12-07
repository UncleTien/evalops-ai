"""T02 experiment registry, API contracts, migration and database-level guards on PostgreSQL."""

import json
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.t02_helpers import ALL_METRICS, CASES, HEADERS, WORST, check_ledger, threads

pytestmark = pytest.mark.postgres
CORRECT = {"default": [{"kind": "correct"}]}


def test_migration_head_tables_guards_and_downgrade_roundtrip(env):
    assert env.sql("SELECT version_num FROM alembic_version")[0][0] == ScriptDirectory.from_config(env.config).get_current_head()
    tables = {r[0] for r in env.sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert {"experiment", "job", "work_item", "attempt", "budget_account", "budget_event",
            "mock_provider_receipt"} <= tables
    triggers = {r[0] for r in env.sql("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")}
    assert {"experiment_guard_rows", "job_guard_rows", "work_item_guard_rows", "attempt_guard_rows",
            "budget_event_apply", "budget_account_guard_rows"} <= triggers
    # T01 data survives a T02 downgrade and upgrade (T01 tables are untouched by 0002).
    before = env.sql("SELECT count(*) FROM dataset_version")[0][0]
    leftover = env.sql("SELECT count(*) FROM experiment")[0][0]
    assert leftover == 0, "this test must run first in a fresh database"
    command.downgrade(env.config, "0001_t01")
    assert env.sql("SELECT to_regclass('experiment')")[0][0] is None
    assert env.sql("SELECT count(*) FROM dataset_version")[0][0] == before
    command.upgrade(env.config, "head")
    assert env.sql("SELECT version_num FROM alembic_version")[0][0] == ScriptDirectory.from_config(env.config).get_current_head()


def test_estimate_is_an_upper_bound_not_a_charge(env):
    response = env.client.post("/v1/experiments/estimate", json=env.body(CORRECT, cap=1_000, repeats=2, max_attempts=3))
    assert response.status_code == 200, response.text
    data = response.json()
    # 6 cases x 2 repeats = 12 items, 3 attempts each, 110 per attempt = 3960. A 1000 cap funds 9 attempts.
    assert data["work_items"] == 12 and data["worst_case_attempt_micro"] == WORST
    assert data["worst_case_total_micro"] == 3960 and data["worst_case_total_usd"] == "0.00396"
    assert data["fully_funded"] is False and data["min_attempts_funded"] == 9
    assert data["actual_billed_micro"] == 0 and data["cost_class"] == "estimated-upper-bound"


def test_create_returns_202_with_pinned_manifest_and_work_items(env):
    body = env.body(CORRECT, repeats=2)
    response = env.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": "create-pin-0001"})
    assert response.status_code == 202 and response.headers["Location"].endswith(response.json()["id"])
    data = response.json()
    manifest = data["manifest"]
    assert manifest["evidence_class"] == "mock-simulated" and manifest["provenance"]["inference"] == "none"
    assert manifest["dataset"]["checksum"] == env.version["checksum"]
    assert manifest["dataset"]["case_count"] == 6 and len(manifest["dataset"]["case_digests"]) == 6
    assert manifest["scoring"] == {"spec_version": "1", "evaluator_version": "1", "metrics": ALL_METRICS}
    assert manifest["target"]["mode"] == "mock" and manifest["target"]["capabilities"]["network"] is False
    assert manifest["prompt"]["digest"] and manifest["budget"]["price_table"]["synthetic"] is True
    assert data["job"]["state"] == "QUEUED" and data["progress"]["total"] == 12
    assert data["budget"]["cap_micro"] == 10_000 and data["budget"]["actual_billed_micro"] == 0
    assert env.sql("SELECT count(*) FROM work_item WHERE experiment_id = :id", id=data["id"])[0][0] == 12
    fetched = env.client.get(f"/v1/experiments/{data['id']}").json()
    assert fetched["manifest_checksum"] == data["manifest_checksum"]


def test_same_request_new_key_gives_the_same_manifest_checksum(env):
    body = env.body({"default": [{"kind": "incorrect"}]}, cap=7_000)
    first, second = env.create(body), env.create(body)
    assert first["id"] != second["id"]
    assert first["manifest_checksum"] == second["manifest_checksum"]
    changed = env.create(env.body({"default": [{"kind": "incorrect"}]}, cap=7_001))
    assert changed["manifest_checksum"] != first["manifest_checksum"]


def test_idempotent_replay_and_changed_body_conflict(env):
    body = env.body(CORRECT, cap=9_000)
    key = "idem-replay-0001"
    first = env.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": key})
    again = env.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": key})
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["id"] == first.json()["id"] and again.json()["idempotent_replay"] is True
    changed = env.client.post("/v1/experiments", json=env.body(CORRECT, cap=9_001), headers={"Idempotency-Key": key})
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "idempotency_conflict"
    assert env.sql("SELECT count(*) FROM experiment WHERE idempotency_key = :k", k=key)[0][0] == 1


def test_concurrent_duplicate_create_yields_one_experiment(env):
    body, key = env.body(CORRECT, cap=8_000), "idem-concurrent-001"

    def post(_):
        return env.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": key})
    results, errors = threads(8, post)
    assert not errors
    assert sorted(r.status_code for r in results) == [200] * 7 + [202]
    assert len({r.json()["id"] for r in results}) == 1
    assert env.sql("SELECT count(*) FROM experiment WHERE idempotency_key = :k", k=key)[0][0] == 1


def test_create_rejects_unfrozen_unknown_and_unaffordable(env):
    draft = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t02-draft", "title": "draft", "format": "json", "content": json.dumps(CASES), "mode": "commit"})
    draft_id = draft.json()["version"]["id"]
    response = env.client.post("/v1/experiments", json=env.body(CORRECT, version_id=draft_id),
                               headers={"Idempotency-Key": "reject-draft-0001"})
    assert (response.status_code, response.json()["error"]["code"]) == (409, "freeze_required")
    response = env.client.post("/v1/experiments", json=env.body(CORRECT, version_id=str(uuid4())),
                               headers={"Idempotency-Key": "reject-unknown-001"})
    assert (response.status_code, response.json()["error"]["code"]) == (404, "version_not_found")
    response = env.client.post("/v1/experiments", json=env.body(CORRECT, cap=WORST - 1),
                               headers={"Idempotency-Key": "reject-budget-0001"})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "budget_below_one_attempt")
    assert env.sql("SELECT count(*) FROM experiment WHERE idempotency_key LIKE 'reject-%'")[0][0] == 0


def test_create_validates_contract_and_auth(env):
    key = {"Idempotency-Key": "contract-check-001"}
    bad = env.body(CORRECT)
    bad["unexpected"] = 1
    assert env.client.post("/v1/experiments", json=bad, headers=key).status_code == 422
    bad = env.body(CORRECT, metrics=["exact-match", "exact-match"])
    assert env.client.post("/v1/experiments", json=bad, headers=key).status_code == 422
    bad = env.body(CORRECT)
    bad["target"]["adapter"] = "http"
    assert env.client.post("/v1/experiments", json=bad, headers=key).status_code == 422
    bad = env.body(CORRECT, metrics=["exact-match"], concurrency=9)
    assert env.client.post("/v1/experiments", json=bad, headers=key).status_code == 422
    assert env.client.post("/v1/experiments", json=env.body(CORRECT)).status_code == 422  # key required
    anonymous = env.client.post("/v1/experiments", json=env.body(CORRECT), headers={"Authorization": "Bearer nope"})
    assert anonymous.status_code == 401
    assert env.client.get(f"/v1/experiments/{uuid4()}").status_code == 404


def test_metric_must_apply_to_some_case(env):
    qa_only = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t02-qa-only", "title": "qa", "format": "json", "mode": "commit",
        "content": json.dumps([c for c in CASES if c["task_type"] == "qa"])}).json()["version"]
    env.client.post(f"/v1/dataset-versions/{qa_only['id']}/freeze", json={"expected_checksum": qa_only["checksum"]})
    response = env.client.post("/v1/experiments", json=env.body(CORRECT, metrics=["schema-validity"], version_id=qa_only["id"]),
                               headers={"Idempotency-Key": "metric-na-000001"})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "metric_without_applicable_cases")


def test_cancel_before_start_is_terminal_and_idempotent(env):
    created = env.create(env.body(CORRECT))
    first = env.client.post(f"/v1/experiments/{created['id']}/cancel", json={})
    assert first.status_code == 200 and first.json()["job"]["state"] == "CANCELLED"
    assert set(env.item_states(created["id"]).values()) == {"CANCELLED"}
    again = env.client.post(f"/v1/experiments/{created['id']}/cancel", json={})
    assert again.json()["job"]["state"] == "CANCELLED"
    assert env.worker().claim(only=created["id"]) is None  # never claimable again
    report = env.report(created["id"])
    assert report["job"]["completion"] == "PARTIAL" and report["budget"]["simulated_spent_micro"] == 0
    assert {r["status"] for c in report["cases"] for r in c["evaluation"]} <= {"MISSING", "N/A"}
    check_ledger(env, created["id"])


# ---- database-boundary guards (direct SQL, bypassing the application) ---------------------------------------
def _rejected(env, query, **params):
    with pytest.raises(DBAPIError) as caught:
        env.sql(query, **params)
    assert getattr(caught.value.orig, "sqlstate", None) in ("23514", "23503", "23505", "P0001")


def test_experiment_manifest_is_immutable_at_the_database(env):
    created = env.create(env.body(CORRECT))
    _rejected(env, "UPDATE experiment SET manifest = '{}'::jsonb WHERE id = :id", id=created["id"])
    _rejected(env, "UPDATE experiment SET request_digest = repeat('0', 64) WHERE id = :id", id=created["id"])
    _rejected(env, "DELETE FROM experiment WHERE id = :id", id=created["id"])
    _rejected(env, "TRUNCATE experiment CASCADE")


def test_experiment_requires_a_frozen_dataset_with_the_pinned_checksum(env):
    draft = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t02-guard-draft", "title": "d", "format": "json", "content": json.dumps(CASES),
        "mode": "commit"}).json()["version"]
    manifest = json.dumps({"dataset": {"checksum": draft["checksum"]}})
    _rejected(env, "INSERT INTO experiment (id, idempotency_key, request_digest, manifest, manifest_checksum, "
                   "dataset_version_id) VALUES (gen_random_uuid(), 'sql-draft', repeat('a',64), CAST(:m AS jsonb), "
                   "repeat('b',64), :v)", m=manifest, v=draft["id"])
    wrong = json.dumps({"dataset": {"checksum": "0" * 64}})
    _rejected(env, "INSERT INTO experiment (id, idempotency_key, request_digest, manifest, manifest_checksum, "
                   "dataset_version_id) VALUES (gen_random_uuid(), 'sql-wrong', repeat('a',64), CAST(:m AS jsonb), "
                   "repeat('b',64), :v)", m=wrong, v=env.version["id"])


def test_job_transitions_and_terminal_immutability(env):
    created = env.create(env.body(CORRECT))
    exp = created["id"]
    _rejected(env, "UPDATE job SET state = 'COMPLETED', finished_at = now() WHERE experiment_id = :id", id=exp)
    _rejected(env, "UPDATE job SET state = 'RUNNING', fence = 5 WHERE experiment_id = :id", id=exp)  # fence jump
    env.client.post(f"/v1/experiments/{exp}/cancel", json={})
    _rejected(env, "UPDATE job SET state = 'RUNNING', fence = 1 WHERE experiment_id = :id", id=exp)
    _rejected(env, "UPDATE job SET terminal_reason = 'edited' WHERE experiment_id = :id", id=exp)
    _rejected(env, "DELETE FROM job WHERE experiment_id = :id", id=exp)


def test_ledger_and_account_cannot_be_edited_directly(env):
    created = env.create(env.body(CORRECT, cap=500))
    exp = created["id"]
    _rejected(env, "UPDATE budget_account SET spent_micro = 1 WHERE experiment_id = :id", id=exp)
    _rejected(env, "UPDATE budget_account SET cap_micro = 10 WHERE experiment_id = :id", id=exp)
    _rejected(env, "DELETE FROM budget_account WHERE experiment_id = :id", id=exp)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :id LIMIT 1", id=exp)[0][0]
    env.sql("INSERT INTO attempt (id, work_item_id, experiment_id, attempt_no, state, fence, reserved_micro, "
            "request_digest) VALUES (gen_random_uuid(), :w, :e, 1, 'INTENT', 0, 100, repeat('c', 64))", w=item, e=exp)
    attempt = env.sql("SELECT id FROM attempt WHERE experiment_id = :id", id=exp)[0][0]
    # The database refuses to oversubscribe even if application code is wrong.
    _rejected(env, "INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, d_held, provenance) "
                   "VALUES (:e, :a, 'RESERVE', 501, 0, 0, 'NONE')", e=exp, a=attempt)
    env.sql("INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, d_held, provenance) "
            "VALUES (:e, :a, 'RESERVE', 100, 0, 0, 'NONE')", e=exp, a=attempt)
    assert env.account(exp)["reserved"] == 100
    _rejected(env, "UPDATE budget_event SET d_reserved = 1 WHERE experiment_id = :id", id=exp)
    _rejected(env, "DELETE FROM budget_event WHERE experiment_id = :id", id=exp)
    # Malformed event shapes are refused: a SETTLE may not spend more than it frees.
    _rejected(env, "INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, d_held, provenance) "
                   "VALUES (:e, :a, 'SETTLE', -100, 101, 0, 'SIMULATED')", e=exp, a=attempt)
    # A rolled-back transaction leaves neither the event nor the balance behind.
    with env.engine.connect() as connection:
        trans = connection.begin()
        connection.execute(text("INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, "
                                "d_held, provenance) VALUES (:e, :a, 'RELEASE', -100, 0, 0, 'NONE')"), {"e": exp, "a": attempt})
        trans.rollback()
    assert env.account(exp)["reserved"] == 100


def test_work_item_identity_and_attempt_history_are_protected(env):
    created = env.create(env.body(CORRECT))
    exp = created["id"]
    _rejected(env, "UPDATE work_item SET case_id = 'other' WHERE experiment_id = :id", id=exp)
    _rejected(env, "UPDATE work_item SET state = 'SETTLED' WHERE experiment_id = :id", id=exp)  # PENDING -> SETTLED illegal
    _rejected(env, "DELETE FROM work_item WHERE experiment_id = :id", id=exp)
    _rejected(env, "INSERT INTO work_item (id, experiment_id, case_id, repeat_index, stage, state) "
                   "SELECT gen_random_uuid(), experiment_id, case_id, repeat_index, stage, 'PENDING' "
                   "FROM work_item WHERE experiment_id = :id LIMIT 1", id=exp)  # duplicate logical key
