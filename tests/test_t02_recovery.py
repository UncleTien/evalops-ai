"""Queue, lease, fencing, failure injection and concurrency on real PostgreSQL connections.

Every crash is a SimulatedCrash raised at a named point inside the worker: nothing after that point runs, open
transactions roll back and no cleanup executes, like a killed process. Expected spend is hand computed:
all six cases answered correctly cost 6 + 6 + 5 + 6 + 15 + 14 = 52 simulated micro-USD, ext-a (the first item
processed) costs 15, so a run that loses ext-a spends 37 and holds 110.
"""

import threading
import time
from uuid import UUID

import pytest

from evalops.database import DatasetVersion
from evalops.execution import Experiment
from evalops.experiments import load_cases
from evalops.worker import Claim, SimulatedCrash, StaleWorker, Worker
from tests.t02_helpers import WORST, check_ledger, threads

pytestmark = pytest.mark.postgres
CORRECT = {"default": [{"kind": "correct"}]}
FULL, WITHOUT_EXT_A = 52, 37


def context(env, exp):
    with env.sessions() as session:
        experiment = session.get(Experiment, UUID(str(exp)))
        version = session.get(DatasetVersion, experiment.dataset_version_id)
        return experiment.manifest, {case.id: case for case in load_cases(version)}


def count(env, query, **params):
    return env.sql(query, **params)[0][0]


def receipts(env, exp):
    return count(env, "SELECT count(*) FROM mock_provider_receipt r JOIN attempt a ON a.id = r.attempt_id "
                      "WHERE a.experiment_id = :id", id=str(exp))


def attempts(env, exp, state=None):
    if state:
        return count(env, "SELECT count(*) FROM attempt WHERE experiment_id = :id AND state = :s", id=str(exp), s=state)
    return count(env, "SELECT count(*) FROM attempt WHERE experiment_id = :id", id=str(exp))


def drain(env):
    """Tests share a database. Leave no claimable job behind."""
    while env.worker().run_once():
        pass


# ---- claims and leases --------------------------------------------------------------------------------------
def test_concurrent_claims_give_a_job_to_exactly_one_worker(env):
    drain(env)
    exp = env.create(env.body(CORRECT))["id"]

    def claim(index):
        return Worker(env.sessions, worker_id=f"claimer-{index}").claim(only=UUID(exp))
    results, errors = threads(12, claim)
    assert not errors
    winners = [r for r in results if r is not None]
    assert len(winners) == 1 and winners[0].fence == 1
    assert env.job(exp)["state"] == "RUNNING" and env.job(exp)["fence"] == 1
    env.expire_lease(exp)
    env.run(exp)
    assert env.job(exp)["state"] == "COMPLETED"


def test_each_queued_job_goes_to_a_distinct_worker(env):
    drain(env)
    created = {env.create(env.body(CORRECT))["id"] for _ in range(4)}

    def claim(index):
        return Worker(env.sessions, worker_id=f"multi-{index}").claim()
    results, errors = threads(10, claim)
    assert not errors
    winners = [r for r in results if r is not None]
    assert {str(w.experiment_id) for w in winners} == created and len(winners) == 4
    for exp in created:
        env.expire_lease(exp)
        env.run(exp)
        check_ledger(env, exp)


def test_live_lease_blocks_a_second_claim_and_expiry_allows_takeover(env):
    exp = env.create(env.body(CORRECT))["id"]
    a, b = Worker(env.sessions, worker_id="A"), Worker(env.sessions, worker_id="B")
    first = a.claim(only=UUID(exp))
    assert first.fence == 1 and b.claim(only=UUID(exp)) is None
    assert a.heartbeat(first) is True
    env.expire_lease(exp)
    second = b.claim(only=UUID(exp))
    assert second.fence == 2 and env.job(exp)["state"] == "RUNNING"
    # The old owner is fenced out of every write path.
    assert a.heartbeat(first) is False
    manifest, cases = context(env, exp)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :id LIMIT 1", id=exp)[0][0]
    with pytest.raises(StaleWorker):
        a._admit(first, manifest, cases, item)
    with pytest.raises(StaleWorker):
        a.finalize(first, manifest, cases)
    assert env.job(exp)["state"] == "RUNNING" and attempts(env, exp) == 0
    assert b.heartbeat(second) is True
    b.run_claim(second)
    assert env.job(exp) == {"state": "COMPLETED", "fence": 2, "completion": "COMPLETE", "terminal_reason": "all_items_settled"}
    check_ledger(env, exp)


def test_an_expired_but_unclaimed_lease_is_still_not_writable(env):
    exp = env.create(env.body(CORRECT))["id"]
    a = Worker(env.sessions, worker_id="A")
    claim = a.claim(only=UUID(exp))
    env.expire_lease(exp)
    manifest, cases = context(env, exp)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :id LIMIT 1", id=exp)[0][0]
    with pytest.raises(StaleWorker):
        a._admit(claim, manifest, cases, item)
    assert a.heartbeat(claim) is False
    env.run(exp)
    assert env.job(exp)["fence"] == 2 and env.job(exp)["state"] == "COMPLETED"


def test_a_send_that_could_outlive_the_lease_is_refused_and_released(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]

    def shorten(point, ctx):
        if point == "after_intent":
            env.sql("UPDATE job SET lease_expires_at = now() + interval '200 milliseconds' WHERE experiment_id = :id", id=exp)
    with pytest.raises(StaleWorker):
        env.run(exp, Worker(env.sessions, worker_id="slow", fault=shorten))
    assert receipts(env, exp) == 0  # nothing was sent
    assert attempts(env, exp, "ABANDONED_UNSENT") == 1 and env.account(exp)["reserved"] == 0
    check_ledger(env, exp)
    env.expire_lease(exp)
    env.run(exp)
    assert env.job(exp)["state"] == "COMPLETED" and env.account(exp)["spent"] == FULL
    check_ledger(env, exp)


# ---- failure injection -----------------------------------------------------------------------------------------
CRASHES = [
    # point, receipt_lookup, job state, attempts, abandoned, receipts, spent, held, ext-a state
    ("after_claim", True, "COMPLETED", 6, 0, 6, FULL, 0, "SETTLED"),
    ("before_intent", False, "COMPLETED", 6, 0, 6, FULL, 0, "SETTLED"),
    ("after_intent", True, "COMPLETED", 7, 1, 6, FULL, 0, "SETTLED"),            # proven unsent: released, redone
    ("after_intent", False, "INTERRUPTED", 6, 0, 5, WITHOUT_EXT_A, WORST, "AMBIGUOUS"),  # no proof: hold, no resend
    ("after_send", True, "COMPLETED", 6, 0, 6, FULL, 0, "SETTLED"),               # outcome on record: settled once
    ("after_send", False, "INTERRUPTED", 6, 0, 6, WITHOUT_EXT_A, WORST, "AMBIGUOUS"),
    ("in_settle_txn", True, "COMPLETED", 6, 0, 6, FULL, 0, "SETTLED"),
    ("in_settle_txn", False, "INTERRUPTED", 6, 0, 6, WITHOUT_EXT_A, WORST, "AMBIGUOUS"),
    ("after_settle", False, "COMPLETED", 6, 0, 6, FULL, 0, "SETTLED"),
]


@pytest.mark.parametrize("point,lookup,job_state,n_attempts,n_abandoned,n_receipts,spent,held,ext_a", CRASHES)
def test_worker_crash_recovery(env, point, lookup, job_state, n_attempts, n_abandoned, n_receipts, spent, held, ext_a):
    exp = env.create(env.body(CORRECT, receipt_lookup=lookup))["id"]
    env.crash_at(exp, point)
    mid = env.job(exp)
    assert mid["state"] == "RUNNING" and mid["fence"] == 1  # the dead worker never finished or released anything
    if point == "after_intent":
        assert env.account(exp)["reserved"] == WORST and attempts(env, exp, "INTENT") == 1  # reservation is durable
        assert receipts(env, exp) == 0
    if point == "after_send":
        assert attempts(env, exp, "INTENT") == 1 and receipts(env, exp) == 1  # sent, never persisted
    if point == "in_settle_txn":
        # The transaction rolled back as a unit: the ledger shows only the reservation, the item is still in flight.
        assert env.sql("SELECT kind FROM budget_event WHERE experiment_id = :id", id=exp) == [("RESERVE",)]
        assert attempts(env, exp, "INTENT") == 1 and env.item_states(exp)["ext-a/0"] == "IN_FLIGHT"
    assert env.worker().claim(only=UUID(exp)) is None  # lease still valid: nobody else may touch it yet
    env.expire_lease(exp)
    env.run(exp, Worker(env.sessions, worker_id="rescuer"))
    assert env.job(exp)["state"] == job_state and env.job(exp)["fence"] == 2
    assert attempts(env, exp) == n_attempts and attempts(env, exp, "ABANDONED_UNSENT") == n_abandoned
    assert receipts(env, exp) == n_receipts
    assert env.account(exp) == {"cap": 10_000, "reserved": 0, "spent": spent, "held": held}
    assert env.item_states(exp)["ext-a/0"] == ext_a
    # No work item was dispatched twice: at most one non-abandoned attempt per item.
    assert count(env, "SELECT coalesce(max(c), 0) FROM (SELECT count(*) c FROM attempt WHERE experiment_id = :id "
                      "AND state <> 'ABANDONED_UNSENT' GROUP BY work_item_id) t", id=exp) <= 1
    if job_state == "INTERRUPTED":
        assert env.job(exp)["terminal_reason"] == "ambiguous_dispatch" and env.job(exp)["completion"] == "PARTIAL"
    check_ledger(env, exp)


def test_ambiguous_hold_can_be_reconciled_after_interruption(env):
    exp = env.create(env.body(CORRECT, receipt_lookup=False))["id"]
    env.crash_at(exp, "after_send")
    env.expire_lease(exp)
    env.run(exp)
    attempt = env.sql("SELECT id FROM attempt WHERE experiment_id = :id AND state = 'AMBIGUOUS'", id=exp)[0][0]
    assert env.account(exp)["held"] == WORST
    response = env.client.post(f"/v1/experiments/{exp}/attempts/{attempt}/reconcile",
                               json={"actual_micro_usd": 15, "reason": "authoritative receipt found"})
    assert response.status_code == 200, response.text
    assert env.account(exp) == {"cap": 10_000, "reserved": 0, "spent": FULL, "held": 0}
    assert env.job(exp)["state"] == "INTERRUPTED"  # terminal state is never rewritten
    check_ledger(env, exp)


def test_crash_on_a_later_item_leaves_earlier_work_untouched(env):
    exp = env.create(env.body(CORRECT))["id"]
    env.crash_at(exp, "after_intent", nth=4)  # ext-a, ext-b and qa-a are settled, qa-b is reserved but unsent
    assert sorted(env.item_states(exp).items())[:6] == [
        ("ext-a/0", "SETTLED"), ("ext-b/0", "SETTLED"), ("qa-a/0", "SETTLED"), ("qa-b/0", "IN_FLIGHT"),
        ("qa-c/0", "PENDING"), ("qa-d/0", "PENDING")]
    env.expire_lease(exp)
    env.run(exp)
    assert env.job(exp)["state"] == "COMPLETED" and attempts(env, exp) == 7
    assert env.account(exp)["spent"] == FULL and receipts(env, exp) == 6
    check_ledger(env, exp)


def test_late_response_from_a_stale_worker_cannot_double_settle(env):
    exp = env.create(env.body(CORRECT))["id"]
    rescued = {}

    def takeover(point, ctx):
        if point == "after_send" and not rescued:
            rescued["done"] = True  # the provider answered, then the lease expired and another worker took over
            env.expire_lease(exp)
            env.run(exp, Worker(env.sessions, worker_id="B"))
    with pytest.raises(StaleWorker):
        env.run(exp, Worker(env.sessions, worker_id="A", fault=takeover))
    assert env.job(exp) == {"state": "COMPLETED", "fence": 2, "completion": "COMPLETE", "terminal_reason": "all_items_settled"}
    assert attempts(env, exp) == 6 and receipts(env, exp) == 6
    assert env.account(exp) == {"cap": 10_000, "reserved": 0, "spent": FULL, "held": 0}
    first = env.sql("SELECT a.fence, a.state FROM attempt a JOIN work_item w ON w.id = a.work_item_id "
                    "WHERE a.experiment_id = :id AND w.case_id = 'ext-a'", id=exp)
    assert first == [(1, "SETTLED")]  # A's attempt, settled once by B's recovery
    check_ledger(env, exp)


def test_stale_worker_cannot_send_after_recovery_proved_the_attempt_unsent(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]

    def takeover(point, ctx):
        if point == "after_intent" and "done" not in takeover.__dict__:
            takeover.done = True
            env.expire_lease(exp)
            claim = Worker(env.sessions, worker_id="B").claim(only=UUID(exp))
            b = Worker(env.sessions, worker_id="B")
            manifest, cases = context(env, exp)
            b.recover(claim, manifest, cases)  # proves ext-a unsent (no receipt) and releases it
    with pytest.raises(StaleWorker):
        env.run(exp, Worker(env.sessions, worker_id="A", fault=takeover))
    assert receipts(env, exp) == 0  # A's late send was refused by the provider's idempotency check
    assert attempts(env, exp, "ABANDONED_UNSENT") == 1 and env.account(exp)["reserved"] == 0
    check_ledger(env, exp)


def test_cancel_then_crash_is_finished_by_the_next_owner(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]

    def cancel_and_die(point, ctx):
        if point == "after_intent":
            env.client.post(f"/v1/experiments/{exp}/cancel", json={})
            raise SimulatedCrash(point)
    with pytest.raises(SimulatedCrash):
        env.run(exp, Worker(env.sessions, worker_id="doomed", fault=cancel_and_die))
    assert env.job(exp)["state"] == "CANCEL_REQUESTED"
    env.expire_lease(exp)
    env.run(exp)
    assert env.job(exp)["state"] == "CANCELLED" and set(env.item_states(exp).values()) == {"CANCELLED"}
    assert attempts(env, exp, "ABANDONED_UNSENT") == 1 and receipts(env, exp) == 0
    assert env.account(exp) == {"cap": 10_000, "reserved": 0, "spent": 0, "held": 0}
    check_ledger(env, exp)


# ---- duplicate dispatch and concurrent reservation -----------------------------------------------------
def test_racing_admissions_of_one_item_dispatch_it_once(env):
    exp = env.create(env.body(CORRECT))["id"]
    worker = Worker(env.sessions, worker_id="racer")
    claim = worker.claim(only=UUID(exp))
    manifest, cases = context(env, exp)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :id AND case_id = 'qa-a'", id=exp)[0][0]
    results, errors = threads(10, lambda _: worker._admit(claim, manifest, cases, item))
    assert not errors
    assert sum(1 for r in results if isinstance(r, tuple)) == 1 and sum(1 for r in results if r == "done") == 9
    assert attempts(env, exp) == 1 and env.account(exp)["reserved"] == WORST
    check_ledger(env, exp)
    env.expire_lease(exp)
    env.run(exp)


def test_racing_settlements_of_one_attempt_apply_once(env):
    exp = env.create(env.body(CORRECT, metrics=["exact-match"]))["id"]
    worker = Worker(env.sessions, worker_id="settler")
    claim = worker.claim(only=UUID(exp))
    manifest, cases = context(env, exp)
    item = env.sql("SELECT id FROM work_item WHERE experiment_id = :id AND case_id = 'qa-a'", id=exp)[0][0]
    attempt_id, request = worker._admit(claim, manifest, cases, item)
    response = worker._target(manifest).send(request, cases["qa-a"])
    results, errors = threads(8, lambda _: worker._settle(claim, manifest, cases, item, attempt_id, response))
    assert sum(1 for r in results if r == "done") == 1
    assert len(errors) == 7 and all(isinstance(e, StaleWorker) for e in errors)
    assert env.account(exp)["spent"] == 6 and env.account(exp)["reserved"] == 0
    check_ledger(env, exp)
    env.expire_lease(exp)
    env.run(exp)


def test_concurrent_reservations_cannot_oversubscribe_the_budget(env):
    exp = env.create(env.body(CORRECT, cap=330, repeats=2))["id"]  # 12 items, funds exactly 3 reservations
    worker = Worker(env.sessions, worker_id="reserver")
    claim = worker.claim(only=UUID(exp))
    manifest, cases = context(env, exp)
    ids = [r[0] for r in env.sql("SELECT id FROM work_item WHERE experiment_id = :id ORDER BY case_id, repeat_index LIMIT 8",
                                 id=exp)]
    results, errors = threads(8, lambda i: worker._admit(claim, manifest, cases, ids[i]))
    assert not errors
    assert sum(1 for r in results if isinstance(r, tuple)) == 3 and sum(1 for r in results if r == "wait") == 5  # funds exist but are reserved by in-flight work
    assert env.account(exp) == {"cap": 330, "reserved": 330, "spent": 0, "held": 0}
    assert attempts(env, exp, "INTENT") == 3
    check_ledger(env, exp)
    env.expire_lease(exp)
    env.run(exp)  # recovery proves the three unsent attempts unsent, releases them and finishes the job
    assert env.job(exp)["state"] == "COMPLETED"
    check_ledger(env, exp)


def test_creation_is_atomic_when_the_transaction_fails_midway(env):
    from evalops.experiments import ExperimentRequest, create_experiment
    before = [count(env, f"SELECT count(*) FROM {t}") for t in ("experiment", "job", "work_item", "budget_account")]
    request = ExperimentRequest.model_validate(env.body(CORRECT))
    with pytest.raises(RuntimeError):
        with env.sessions() as session, session.begin():
            experiment, created = create_experiment(session, request, "atomic-create-0001")
            assert created and count(env, "SELECT count(*) FROM experiment") == before[0]  # uncommitted: invisible
            raise RuntimeError("crash before commit")
    after = [count(env, f"SELECT count(*) FROM {t}") for t in ("experiment", "job", "work_item", "budget_account")]
    assert after == before
    assert count(env, "SELECT count(*) FROM experiment WHERE idempotency_key = 'atomic-create-0001'") == 0


# ---- the background loop ---------------------------------------------------------------------------------------
def test_background_worker_loop_runs_a_job_to_completion_with_heartbeats(env):
    drain(env)
    exp = env.create(env.body(CORRECT, lease_ttl_seconds=5))["id"]
    stop = threading.Event()
    worker = Worker(env.sessions, worker_id="loop")
    thread = threading.Thread(target=worker.run_forever, args=(stop, 0.05), daemon=True)
    thread.start()
    deadline = time.time() + 30
    while env.job(exp)["state"] != "COMPLETED" and time.time() < deadline:
        time.sleep(0.05)
    stop.set()
    thread.join(timeout=10)
    assert env.job(exp)["state"] == "COMPLETED" and env.account(exp)["spent"] == FULL
    check_ledger(env, exp)


def test_send_racing_with_recovery_is_settled_not_resent(env):
    """Regression for a review finding: recovery saw no receipt, then the old owner's send landed before the abandon."""
    exp = env.create(env.body(CORRECT))["id"]
    env.crash_at(exp, "after_intent")  # ext-a: reserved, not yet sent
    env.expire_lease(exp)
    attempt = env.sql("SELECT id FROM attempt WHERE experiment_id = :id AND state = 'INTENT'", id=exp)[0][0]
    manifest, cases = context(env, exp)
    state = {"done": False}

    def late_send(point, ctx):
        if point == "recover_before_abandon" and not state["done"]:
            state["done"] = True  # the old owner's request reaches the provider after recovery's lookup
            request = _request(env, exp, attempt, manifest, cases)
            Worker(env.sessions, worker_id="old-A")._target(manifest).send(request, cases["ext-a"])
    env.run(exp, Worker(env.sessions, worker_id="B", fault=late_send))
    assert state["done"]
    assert attempts(env, exp) == 6 and attempts(env, exp, "ABANDONED_UNSENT") == 0 and receipts(env, exp) == 6
    assert env.account(exp) == {"cap": 10_000, "reserved": 0, "spent": FULL, "held": 0}
    check_ledger(env, exp)


def _request(env, exp, attempt, manifest, cases):
    from evalops.targets import TargetRequest
    return TargetRequest(attempt_id=str(attempt), case_id="ext-a", repeat_index=0, attempt_no=1,
                         prompt=cases["ext-a"].input, max_input_tokens=100, max_output_tokens=40, attempt_timeout_ms=1000)


def test_lease_shorter_than_three_attempt_timeouts_is_rejected(env):
    body = env.body(CORRECT, lease_ttl_seconds=5, attempt_timeout_ms=10_000)
    assert env.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": "ttl-too-short-01"}).status_code == 422
    ok = env.body(CORRECT, lease_ttl_seconds=30, attempt_timeout_ms=10_000)
    assert env.client.post("/v1/experiments/estimate", json=ok).status_code == 200


def test_budget_blocking_only_when_the_budget_is_truly_short(env):
    # cap 150, worst case 110: an item may be blocked only once spent + held exceeds 40. Transient in-flight
    # reservations must make it wait instead. One slot is exact: ext-a, ext-b, qa-a and qa-b spend 15+14+6+6 = 41,
    # leaving 109, so qa-c and qa-d are blocked. Two slots may reorder which items run, so only the bound is exact.
    for slots in (1, 2):
        exp = env.create(env.body(CORRECT, cap=150, concurrency=slots), key=f"timing-slots-{slots}-xx")["id"]
        env.run(exp)
        blocked = sorted(k for k, v in env.item_states(exp).items() if v == "BUDGET_BLOCKED")
        spent = env.account(exp)["spent"]
        assert not blocked or spent > 40, (slots, blocked, spent)  # never blocked while 110 was still obtainable
        if slots == 1:
            assert blocked == ["qa-c/0", "qa-d/0"] and spent == 41
        check_ledger(env, exp)
