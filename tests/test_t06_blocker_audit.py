# ruff: noqa: F401, F811
"""T06 audit: a paused experiment must never be stuck once its money is final.

Reproduced defect (before the fix): a truncated, filtered or tool-call response is settled from its usage, the
checkpoint blocks on `operational_failure`, reconciliation refuses with `not_held`, so no audited action could ever
resume the run. The same happened for a failure before dispatch and for a settled response without a returned model.
"""

import pytest

from tests.t02_helpers import check_ledger
from tests.test_t06_checkpoint import checkpoint, resume, run_once, staged
from tests.test_t06_llm_workflow import RESERVATION, attempts, provider, stock_dataset

pytestmark = pytest.mark.postgres


def acknowledge(env, experiment, attempt, reason="reviewed the provider response", confirm="acknowledge-attempt"):
    return env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt}/acknowledge",
                           json={"reason": reason, "confirm": confirm})


def ledger_events(env, experiment):
    return env.sql("SELECT count(*) FROM budget_event WHERE experiment_id = :e", e=experiment)[0][0]


def only_attempt(env, experiment):
    [attempt] = attempts(env.report(experiment))
    return attempt


@pytest.mark.parametrize(("path", "error", "cost", "blockers"), [
    ("truncated", "llm_output_truncated", 65, ["operational_failure"]),
    ("filtered", "llm_content_filtered", 5, ["operational_failure"]),
    ("toolcall", "llm_unexpected_tool_call", 10, ["operational_failure"]),
    ("empty", "llm_empty_output", 5, ["operational_failure"]),
])
def test_settled_but_rejected_output_is_resumable_only_after_an_audited_acknowledgement(
        env, stock_dataset, provider, path, error, cost, blockers):
    experiment = staged(env, stock_dataset, provider, path=path)
    run_once(env, experiment)
    attempt = only_attempt(env, experiment)
    assert (attempt["state"], attempt["error_class"], attempt["cost_provenance"], attempt["cost_micro"]) == (
        "SETTLED", error, "COMPUTED", cost)
    assert checkpoint(env, experiment)["blockers"] == blockers
    assert resume(env, experiment, additional=3).json()["error"]["code"] == "resume_blocked_operational_failure"
    # Reconciliation is for open money only and still refuses a settled attempt.
    refused = env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt['attempt_id']}/reconcile",
                              json={"reason": "reviewed"})
    assert refused.json()["error"]["code"] == "not_held"
    before = (env.account(experiment), ledger_events(env, experiment))
    done = acknowledge(env, experiment, attempt["attempt_id"])
    assert done.status_code == 200, done.text
    assert done.json()["attempt"]["reconciliation"]["resolution"] == "ACKNOWLEDGED"
    assert done.json()["attempt"]["reconciliation"]["actor"] == "owner"
    assert (env.account(experiment), ledger_events(env, experiment)) == before  # no money moved
    assert only_attempt(env, experiment)["error_class"] == error  # the outcome is unchanged
    assert checkpoint(env, experiment)["blockers"] == []
    assert resume(env, experiment, additional=3).status_code == 202
    check_ledger(env, experiment)


def test_a_settled_response_without_a_returned_model_is_not_a_dead_end(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="no-model")
    run_once(env, experiment)
    assert checkpoint(env, experiment)["blockers"] == ["response_evidence_missing"]
    assert acknowledge(env, experiment, only_attempt(env, experiment)["attempt_id"]).status_code == 200
    assert checkpoint(env, experiment)["blockers"] == []


def test_a_failure_before_dispatch_releases_money_and_needs_an_acknowledgement(env, stock_dataset, provider, monkeypatch):
    experiment = staged(env, stock_dataset, provider)
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_MODELS", "fixture/model-b")  # authorization revoked before dispatch
    run_once(env, experiment)
    assert provider.requests == []
    attempt = only_attempt(env, experiment)
    assert (attempt["state"], attempt["error_class"], attempt["cost_provenance"]) == ("SETTLED", "llm_model_not_approved", "NONE")
    assert env.account(experiment) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": 0}
    assert checkpoint(env, experiment)["blockers"] == ["operational_failure"]
    assert acknowledge(env, experiment, attempt["attempt_id"]).status_code == 200
    assert checkpoint(env, experiment)["blockers"] == []


def test_a_timeout_after_dispatch_is_held_and_only_reconciliation_closes_it(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="delayed", attempt_timeout_ms=200)
    run_once(env, experiment)
    attempt = only_attempt(env, experiment)
    assert (attempt["state"], attempt["cost_provenance"]) == ("AMBIGUOUS", "UNKNOWN")
    assert env.account(experiment)["held"] == RESERVATION
    assert acknowledge(env, experiment, attempt["attempt_id"]).json()["error"]["code"] == "attempt_is_held_use_reconcile"
    assert env.account(experiment)["held"] == RESERVATION
    assert env.client.post(f"/v1/experiments/{experiment}/attempts/{attempt['attempt_id']}/reconcile",
                           json={"actual_micro_usd": 7, "reason": "provider log"}).status_code == 200
    assert checkpoint(env, experiment)["blockers"] == []
    check_ledger(env, experiment)


def test_acknowledgement_is_confirmed_idempotent_and_narrow(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="truncated")
    run_once(env, experiment)
    attempt = only_attempt(env, experiment)["attempt_id"]
    assert acknowledge(env, experiment, attempt, confirm="yes").json()["error"]["code"] == "confirmation_required"
    assert acknowledge(env, experiment, attempt).status_code == 200
    assert acknowledge(env, experiment, attempt).status_code == 200  # identical request, same record
    assert acknowledge(env, experiment, attempt, reason="another reason").json()["error"]["code"] == "already_reconciled"
    healthy = staged(env, stock_dataset, provider, path="ok")
    run_once(env, healthy)
    assert acknowledge(env, healthy, only_attempt(env, healthy)["attempt_id"]).json()["error"]["code"] == "nothing_to_acknowledge"
    assert acknowledge(env, healthy, attempt).status_code == 404  # another experiment's attempt


def test_acknowledgement_cannot_clear_an_overrun(env, stock_dataset, provider):
    experiment = staged(env, stock_dataset, provider, path="over-cost")
    run_once(env, experiment)
    attempt = only_attempt(env, experiment)["attempt_id"]
    assert acknowledge(env, experiment, attempt).json()["error"]["code"] == "nothing_to_acknowledge"
    assert checkpoint(env, experiment)["blockers"] == ["overrun"]
