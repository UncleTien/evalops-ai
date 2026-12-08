# ruff: noqa: F401, F811
"""Persistent staged-execution checkpoint on PostgreSQL with the loopback provider fixture. No live request."""

import threading
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import DBAPIError

from evalops.worker import Worker
from tests.t02_helpers import HEADERS, check_ledger
from tests.test_t06_llm_workflow import (
    ANSWERS,
    RESERVATION,
    attempts,
    body,
    cases,
    provider,
    status,
    stock_dataset,
)

pytestmark = pytest.mark.postgres
CONFIRM = "resume-checkpoint"


def staged(env, dataset, provider, **kw):
    kw.setdefault("dispatch_limit", 1)
    return env.create(body(env, dataset, provider, **kw))["id"]


def run_once(env, experiment, worker=None):
    worker = worker or env.worker()
    claim = worker.claim(only=UUID(experiment))
    if claim is not None:
        worker.run_claim(claim)
    return claim


def resume(env, experiment, *, additional=5, dispatched=1, key=None, actor="owner", reason="stage 1 reviewed", **over):
    request = {"actor": actor, "reason": reason, "additional_dispatches": additional,
               "expected_dispatched": dispatched, "confirm": CONFIRM} | over
    return env.client.post(f"/v1/experiments/{experiment}/checkpoint/resume", json=request,
                           headers={"Idempotency-Key": key or uuid4().hex})


def pending(env, experiment):
    return env.sql("SELECT count(*) FROM work_item WHERE experiment_id = :e AND state = 'PENDING'", e=experiment)[0][0]


def checkpoint(env, experiment):
    return env.client.get(f"/v1/experiments/{experiment}/checkpoint").json()


def open_spans(env, experiment):
    return env.sql("SELECT count(*) FROM observation WHERE experiment_id = :e AND end_time IS NULL", e=experiment)[0][0]


def test_first_request_pauses_persistently_and_pending_cases_are_not_failures(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    before = env.client.get(f"/v1/experiments/{experiment}").json()["manifest_checksum"]
    assert run_once(env, experiment) is not None
    assert len(provider.requests) == 1
    job = env.job(experiment)
    assert (job["state"], job["completion"], job["terminal_reason"]) == ("PAUSED", None, None)
    assert env.sql("SELECT lease_owner, lease_expires_at FROM job WHERE experiment_id = :e", e=experiment) == [(None, None)]
    assert pending(env, experiment) == 3
    assert sorted(env.item_states(experiment).values()) == ["PENDING"] * 3 + ["SETTLED"]
    view = checkpoint(env, experiment)
    assert (view["state"], view["dispatch_limit"], view["allowance"], view["dispatched"], view["pending_cases"],
            view["blockers"], view["resumes"]) == ("PAUSED", 1, 1, 1, 3, [], 0)
    report = env.report(experiment)
    assert report["job"]["state"] == "PAUSED" and report["checkpoint"]["state"] == "PAUSED"
    assert report["progress"]["by_state"]["PENDING"] == 3
    manifest = env.client.get(f"/v1/experiments/{experiment}").json()
    assert manifest["manifest_checksum"] == before and manifest["manifest"]["execution"]["dispatch_limit"] == 1
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 12, "held": 0}
    check_ledger(env, experiment)
    assert open_spans(env, experiment) == 1  # only the experiment trace stays open across the pause


def test_restart_lease_expiry_and_competing_workers_cannot_bypass_the_pause(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    env.expire_lease(experiment)  # no lease exists, so nothing can be taken over
    for name in ("restarted-1", "restarted-2"):
        assert env.worker(worker_id=name).claim(only=UUID(experiment)) is None
    claimed = []
    barrier = threading.Barrier(4)

    def race(i):
        barrier.wait(timeout=10)
        claimed.append(env.worker(worker_id=f"racer-{i}").claim(only=UUID(experiment)))

    threads = [threading.Thread(target=race, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert claimed == [None] * 4
    assert env.job(experiment)["state"] == "PAUSED" and len(provider.requests) == 1


def test_database_refuses_a_second_attempt_even_if_the_worker_were_bypassed(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :e AND state = 'PENDING' LIMIT 1", e=experiment)[0][0]
    insert = ("INSERT INTO attempt (id, work_item_id, experiment_id, attempt_no, fence, reserved_micro, request_digest, state) "
              "VALUES (:id, :w, :e, 1, 1, 160, :d, 'INTENT')")
    with pytest.raises(DBAPIError, match="dispatch checkpoint"):
        env.sql(insert, id=uuid4(), w=item, e=experiment, d="0" * 64)
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :e", e=experiment)[0][0] == 1
    # concurrent inserts for an experiment that still has one slot: exactly one wins
    other = staged(env, stock_dataset, provider)
    items = [row[0] for row in env.sql("SELECT id FROM work_item WHERE experiment_id = :e LIMIT 3", e=other)]
    outcomes = []
    barrier = threading.Barrier(3)

    def insert_one(i):
        barrier.wait(timeout=10)
        try:
            env.sql(insert, id=uuid4(), w=items[i], e=other, d="1" * 64)
            outcomes.append("ok")
        except DBAPIError:
            outcomes.append("refused")

    threads = [threading.Thread(target=insert_one, args=(i,)) for i in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(outcomes) == ["ok", "refused", "refused"]


def test_crash_recovery_and_lease_expiry_pause_instead_of_resending(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    env.crash_at(experiment, "after_intent")  # the worker dies holding the only allowed attempt
    env.expire_lease(experiment)
    run_once(env, experiment, env.worker(worker_id="recovery"))
    assert len(provider.requests) == 0  # nothing is resent
    assert env.job(experiment)["state"] == "PAUSED" and pending(env, experiment) == 3
    view = checkpoint(env, experiment)
    assert view["dispatched"] == 1 and view["blockers"] == ["unreconciled_holds", "operational_failure"]
    assert env.account(experiment)["held"] == RESERVATION
    blocked = resume(env, experiment)
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (409, "resume_blocked_unreconciled_holds")
    check_ledger(env, experiment)


def test_valid_resume_runs_exactly_the_remaining_cases_and_the_total_never_exceeds_the_limit(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    first = resume(env, experiment, additional=1, reason="reviewed the first response")
    assert first.status_code == 202, first.text
    assert first.json()["job"]["state"] == "QUEUED" and first.json()["checkpoint"]["allowance"] == 2
    run_once(env, experiment)
    assert len(provider.requests) == 2 and env.job(experiment)["state"] == "PAUSED"  # paused again at the new allowance
    assert pending(env, experiment) == 2
    second = resume(env, experiment, additional=2, dispatched=2, actor="owner-2", reason="second stage reviewed")
    assert second.status_code == 202, second.text
    run_once(env, experiment)
    assert len(provider.requests) == 4
    assert sorted(p["messages"][-1]["content"] for _, p, _ in provider.requests) == sorted(ANSWERS)  # each case once
    job = env.job(experiment)
    assert (job["state"], job["completion"]) == ("COMPLETED", "COMPLETE")
    view = checkpoint(env, experiment)
    assert (view["dispatched"], view["allowance"], view["resumes"], view["state"]) == (4, 4, 2, "COMPLETED")
    assert [(a["resume_no"], a["actor"], a["dispatched_at_resume"], a["allowance_before"], a["allowance_after"])
            for a in view["audit"]] == [(1, "owner", 1, 1, 2), (2, "owner-2", 2, 2, 4)]
    assert open_spans(env, experiment) == 0
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 48, "held": 0}
    check_ledger(env, experiment)


def test_duplicate_conflicting_and_racing_resumes_raise_the_allowance_once(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    key = uuid4().hex
    first = resume(env, experiment, additional=1, key=key)
    assert first.status_code == 202
    again = resume(env, experiment, additional=1, key=key)
    assert again.status_code == 200 and again.json()["created"] is False and again.json()["checkpoint"]["allowance"] == 2
    assert resume(env, experiment, additional=2, key=key).json()["error"]["code"] == "idempotency_conflict"
    assert resume(env, experiment, additional=1).json()["error"]["code"] == "not_paused"  # a fresh key cannot add again
    assert env.sql("SELECT allowance, resumes FROM dispatch_checkpoint WHERE experiment_id = :e", e=experiment) == [(2, 1)]
    run_once(env, experiment)
    results = []
    barrier = threading.Barrier(4)

    def race():
        barrier.wait(timeout=10)
        results.append(resume(env, experiment, additional=1, dispatched=2).status_code)

    threads = [threading.Thread(target=race) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == [202, 409, 409, 409]
    assert env.sql("SELECT allowance, resumes FROM dispatch_checkpoint WHERE experiment_id = :e", e=experiment) == [(3, 2)]


def test_invalid_or_unauthorized_resume_is_rejected_and_changes_nothing(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    assert resume(env, experiment).json()["error"]["code"] == "not_paused"  # nothing has run yet
    run_once(env, experiment)
    url = f"/v1/experiments/{experiment}/checkpoint/resume"
    good = {"actor": "owner", "reason": "reviewed", "additional_dispatches": 1, "expected_dispatched": 1, "confirm": CONFIRM}
    key = {"Idempotency-Key": uuid4().hex}
    anonymous = env.client.post(url, json=good, headers={**key, "Authorization": "Bearer wrong-token-value-0000000000"})
    assert anonymous.status_code == 401
    assert env.client.post(url, json=good | {"confirm": "yes"}, headers=key).json()["error"]["code"] == "confirmation_required"
    assert env.client.post(url, json=good | {"additional_dispatches": 4}, headers=key).json()["error"]["code"] == "additional_exceeds_pending"
    assert env.client.post(url, json=good | {"expected_dispatched": 0}, headers=key).json()["error"]["code"] == "checkpoint_state_changed"
    assert env.client.post(url, json=good | {"additional_dispatches": 0}, headers=key).status_code == 422
    assert env.client.post(url, json=good | {"reason": ""}, headers=key).status_code == 422
    assert env.client.post(url, json=good).status_code == 422  # the idempotency key is required
    plain = env.create(body(env, stock_dataset, provider))["id"]  # an experiment without a checkpoint
    assert resume(env, plain).json()["error"]["code"] == "no_checkpoint"
    assert env.sql("SELECT allowance, resumes FROM dispatch_checkpoint WHERE experiment_id = :e", e=experiment) == [(1, 0)]
    assert len(provider.requests) == 1


def test_cancelling_a_paused_experiment_cancels_pending_cases_and_blocks_resume_and_baselines(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    paused_baseline = env.client.post("/v1/baselines", json={
        "scope_key": "t06-paused", "experiment_id": experiment, "actor": "fixture-operator", "reason": "paused run",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert (paused_baseline.status_code, paused_baseline.json()["error"]["code"]) == (409, "experiment_not_finished")
    cancelled = env.client.post(f"/v1/experiments/{experiment}/cancel", json={})
    assert cancelled.status_code == 200 and cancelled.json()["job"]["state"] == "CANCELLED"
    job = env.job(experiment)
    assert (job["state"], job["completion"], job["terminal_reason"]) == ("CANCELLED", "PARTIAL", "cancelled_while_paused")
    assert sorted(env.item_states(experiment).values()) == ["CANCELLED"] * 3 + ["SETTLED"]
    assert open_spans(env, experiment) == 0
    assert resume(env, experiment).json()["error"]["code"] == "experiment_cancelled"
    cancelled_baseline = env.client.post("/v1/baselines", json={
        "scope_key": "t06-paused", "experiment_id": experiment, "actor": "fixture-operator", "reason": "cancelled run",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert (cancelled_baseline.status_code, cancelled_baseline.json()["error"]["code"]) == (409, "baseline_evidence_incomplete")
    assert env.account(experiment)["reserved"] == 0
    check_ledger(env, experiment)
    assert env.client.post(f"/v1/experiments/{experiment}/cancel", json={}).status_code in (200, 409)


def test_resume_is_refused_after_an_overrun(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="over-cost")
    run_once(env, experiment)
    view = checkpoint(env, experiment)
    assert view["state"] == "PAUSED" and view["blockers"] == ["overrun"]
    refused = resume(env, experiment)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "resume_blocked_overrun")
    assert len(provider.requests) == 1 and env.job(experiment)["state"] == "PAUSED"
    check_ledger(env, experiment)


def test_resume_is_blocked_by_unresolved_operational_issues_until_the_owner_reconciles(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="bad-gateway")
    run_once(env, experiment)
    assert checkpoint(env, experiment)["blockers"] == ["unreconciled_holds", "operational_failure"]
    assert resume(env, experiment).json()["error"]["code"] == "resume_blocked_unreconciled_holds"
    attempt = attempts(env.report(experiment))[0]["attempt_id"]
    assert env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt}/reconcile",
                           json={"reason": "provider log shows no charge"}).status_code == 200
    assert checkpoint(env, experiment)["blockers"] == []  # the owner has reviewed and reconciled it
    assert len(provider.requests) == 1


def test_a_returned_model_that_differs_from_the_request_blocks_resume(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="wrong-model")
    run_once(env, experiment)
    assert checkpoint(env, experiment)["blockers"] == ["model_mismatch"]
    assert resume(env, experiment).json()["error"]["code"] == "resume_blocked_model_mismatch"


def test_a_wrong_answer_is_an_evaluation_result_not_a_blocker(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="wrong-first")
    run_once(env, experiment)
    report = env.report(experiment)
    assert status(cases(report)["c-ext"], "field-accuracy") == "FAIL"  # scored as an evaluation failure
    assert checkpoint(env, experiment)["blockers"] == []
    done = resume(env, experiment, additional=3)
    assert done.status_code == 202, done.text


def test_checkpoint_rows_are_append_only_and_the_limit_is_immutable(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider)
    run_once(env, experiment)
    assert resume(env, experiment, additional=1).status_code == 202
    for statement in (
        "UPDATE dispatch_checkpoint SET dispatch_limit = 9 WHERE experiment_id = :e",
        "UPDATE dispatch_checkpoint SET allowance = 1 WHERE experiment_id = :e",
        "UPDATE dispatch_checkpoint SET allowance = allowance + 5 WHERE experiment_id = :e",   # no audited resume
        "DELETE FROM dispatch_checkpoint WHERE experiment_id = :e",
        "UPDATE checkpoint_resume SET actor = 'someone' WHERE experiment_id = :e",
        "DELETE FROM checkpoint_resume WHERE experiment_id = :e",
    ):
        with pytest.raises(DBAPIError):
            env.sql(statement, e=experiment)
    assert env.sql("SELECT allowance, resumes FROM dispatch_checkpoint WHERE experiment_id = :e", e=experiment) == [(2, 1)]


def test_checkpoint_works_for_mock_targets_and_leaves_unstaged_experiments_untouched(env):
    mock = env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"])
    mock["execution"]["dispatch_limit"] = 2
    created = env.create(mock)
    manifest = env.client.get(f"/v1/experiments/{created['id']}").json()["manifest"]
    assert manifest["execution"]["dispatch_limit"] == 2
    env.run(created["id"])
    assert env.job(created["id"])["state"] == "PAUSED"
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :e", e=created["id"])[0][0] == 2
    plain = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))
    env.run(plain["id"])
    assert env.job(plain["id"])["state"] == "COMPLETED"
    assert "dispatch_limit" not in env.client.get(f"/v1/experiments/{plain['id']}").json()["manifest"]["execution"]
    assert env.client.get(f"/v1/experiments/{plain['id']}/checkpoint").status_code == 404
    assert "checkpoint" not in env.report(plain["id"])


@pytest.mark.parametrize(("requested", "returned", "ok"), [
    ("openai/gpt-4o-mini", "openai/gpt-4o-mini", True), ("openai/gpt-4o-mini", "openai/gpt-4o-mini-2024-07-18", True),
    ("mistralai/mistral-nemo", "mistralai/mistral-nemo-2407", True), ("openai/gpt-4o", "openai/gpt-4o-mini-2024-07-18", False),
    ("openai/gpt-4", "openai/gpt-4-turbo", False), ("a/b", None, False), ("a/b", "a/b-extra", False),
])
def test_model_match_accepts_dated_snapshots_only(requested, returned, ok):
    from evalops.experiments import _model_ok
    assert _model_ok(requested, returned) is ok


def test_an_old_create_request_still_replays_after_the_checkpoint_field_was_added(env):
    request = env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"])
    first = env.client.post("/v1/experiments", json=request, headers={"Idempotency-Key": "t06-replay-old-digest"})
    assert first.status_code == 202
    again = env.client.post("/v1/experiments", json=request, headers={"Idempotency-Key": "t06-replay-old-digest"})
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    from evalops.experiments import ExperimentRequest, digest
    stored = env.sql("SELECT request_digest FROM experiment WHERE id = :e", e=first.json()["id"])[0][0]
    legacy = ExperimentRequest.model_validate(request).model_dump(mode="json")
    legacy["execution"].pop("dispatch_limit")  # a request digest as computed before these fields existed
    legacy["budget"].pop("approval_id")
    assert stored == digest(legacy)
