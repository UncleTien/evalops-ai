"""End-to-end mock experiments on PostgreSQL. Every expected number below was computed by hand from the fixture
(tokens = ceil(chars/4), cost = ceil(in*0.5) + ceil(out*1.5) micro-USD, worst case per attempt = 110) and does not
come from the runner, the ledger or the scenario code."""

import pytest

from evalops.evaluation import Result
from evalops.worker import Worker
from tests.t02_helpers import WORST, check_ledger

pytestmark = pytest.mark.postgres


def scn(default="correct", **cases):
    def script(spec):
        return [{"kind": k} for k in ([spec] if isinstance(spec, str) else spec)]
    return {"default": script(default), "cases": {cid: [script(spec)] for cid, spec in cases.items()}}


def grid(report):
    return {(c["case_id"], c["repeat_index"], r["metric"]): (r["status"], r["score"], r["numerator"], r["denominator"])
            for c in report["cases"] for r in c["evaluation"]}


def agg(report, metric, repeat=0):
    return next(a for a in report["aggregates"] if a["metric"] == metric and a["repeat_index"] == repeat)


def test_mixed_correct_and_incorrect_outputs_match_the_hand_computed_oracle(env):
    created = env.create(env.body(scn(**{"qa-b": "incorrect", "qa-c": "invalid_json", "ext-b": "schema_violation"})))
    exp = created["id"]
    claim = env.run(exp)
    assert claim.fence == 1
    report = env.report(exp)
    assert env.job(exp) == {"state": "COMPLETED", "fence": 1, "completion": "COMPLETE", "terminal_reason": "all_items_settled"}
    assert set(env.item_states(exp).values()) == {"SETTLED"}
    expected = {
        ("qa-a", "exact-match"): ("PASS", 1, 1, 1), ("qa-a", "normalized-exact-match"): ("PASS", 1, 1, 1),
        ("qa-b", "exact-match"): ("FAIL", 0, 0, 1), ("qa-b", "normalized-exact-match"): ("FAIL", 0, 0, 1),
        ("qa-c", "exact-match"): ("FAIL", 0, 0, 1), ("qa-c", "normalized-exact-match"): ("FAIL", 0, 0, 1),
        ("qa-d", "exact-match"): ("PASS", 1, 1, 1), ("qa-d", "normalized-exact-match"): ("PASS", 1, 1, 1),
        ("ext-a", "schema-validity"): ("PASS", 1, 1, 1), ("ext-a", "field-accuracy"): ("PASS", 1, 2, 2),
        ("ext-b", "schema-validity"): ("FAIL", 0, 0, 1),   # extra property violates additionalProperties=false
        ("ext-b", "field-accuracy"): ("PASS", 1, 2, 2),    # both scored fields match, the extra one is not scored
    }
    got = grid(report)
    for (case, metric), value in expected.items():
        assert got[(case, 0, metric)] == value, (case, metric)
    for case in ("qa-a", "qa-b", "qa-c", "qa-d"):
        assert got[(case, 0, "schema-validity")][0] == got[(case, 0, "field-accuracy")][0] == "N/A"
    for case in ("ext-a", "ext-b"):
        assert got[(case, 0, "exact-match")][0] == got[(case, 0, "normalized-exact-match")][0] == "N/A"
    em = agg(report, "exact-match")
    assert (em["planned"], em["eligible"], em["valid"], em["mean"], em["quality_pass_rate"], em["coverage"]) == (6, 4, 4, 0.5, 0.5, 1.0)
    assert em["counts"] == {"PASS": 2, "FAIL": 2, "N/A": 2}
    assert (agg(report, "schema-validity")["mean"], agg(report, "field-accuracy")["mean"]) == (0.5, 1.0)
    # Simulated spend 6 + 8 + 5 + 6 + 15 + 22 = 62. Nothing is held. Actual billed cost is zero.
    budget = report["budget"]
    assert (budget["simulated_spent_micro"], budget["reserved_micro"], budget["held_unknown_micro"]) == (62, 0, 0)
    assert budget["available_micro"] == 10_000 - 62 and budget["actual_billed_micro"] == 0
    assert budget["ledger_consistent"] is True and budget["cost_class"] == "simulated"
    check_ledger(env, exp)


def test_report_carries_the_evidence_t03_needs(env):
    created = env.create(env.body(scn(), metrics=["exact-match"]))
    exp = created["id"]
    env.run(exp)
    report = env.report(exp)
    assert report["manifest_checksum"] == created["manifest_checksum"]
    assert report["dataset"]["checksum"] == env.version["checksum"] and report["dataset"]["version"] == 1
    assert report["evaluator"] == {"version": "1", "scoring_spec_version": "1", "metrics": ["exact-match"]}
    assert report["evidence_class"] == "mock-simulated" and report["job"]["completion"] == "COMPLETE"
    case = next(c for c in report["cases"] if c["case_id"] == "qa-a")
    attempt = case["attempts"][0]
    assert attempt["attempt_no"] == 1 and attempt["state"] == "SETTLED" and attempt["target_status"] == "OK"
    assert attempt["output"] == "Paris" and attempt["output_provenance"] == "simulated-mock"
    assert attempt["usage"] == {"input_tokens": 5, "output_tokens": 2, "provenance": "simulated"}
    assert (attempt["latency_ms"], attempt["latency_provenance"]) == (20, "simulated")
    assert (attempt["reserved_micro"], attempt["cost_micro"], attempt["cost_usd"]) == (WORST, 6, "0.000006")
    assert attempt["cost_provenance"] == "SIMULATED" and case["final_attempt_id"] == attempt["attempt_id"]
    assert case["evaluation"][0]["version"] == "1" and case["evaluation"][0]["suite"] == "engine-verification"
    page = env.client.get(f"/v1/experiments/{exp}/cases?limit=2&offset=4").json()
    assert [c["case_id"] for c in page["cases"]] == ["qa-c", "qa-d"]
    ledger = env.client.get(f"/v1/experiments/{exp}/budget").json()
    assert [e["kind"] for e in ledger["events"] if e["attempt_id"] == attempt["attempt_id"]] == ["RESERVE", "SETTLE"]


def test_target_failures_missing_usage_and_retry_accounting(env):
    created = env.create(env.body(scn(**{
        "qa-a": ["timeout"],                          # both attempts time out
        "qa-b": ["execution_error"],                  # not retryable
        "qa-c": ["provider_error", "correct"],        # retry succeeds
        "qa-d": ["rate_limit", "correct"],            # explicit zero-usage rejection, then success
        "ext-a": ["missing_usage"],                   # output observed, usage not reported
    }), max_attempts=2))
    exp = created["id"]
    env.run(exp)
    report = env.report(exp)
    cases = {c["case_id"]: c for c in report["cases"]}
    got = grid(report)

    a = cases["qa-a"]["attempts"]
    assert [(x["state"], x["error_class"], x["target_status"], x["cost_provenance"]) for x in a] == [
        ("AMBIGUOUS", "timeout", "TIMEOUT", "UNKNOWN")] * 2
    assert all(x["latency_ms"] == 1000 and x["cost_micro"] is None for x in a)
    assert got[("qa-a", 0, "exact-match")][0] == "TARGET_ERROR"

    b = cases["qa-b"]["attempts"]
    assert len(b) == 1 and b[0]["error_class"] == "execution_error" and b[0]["cost_provenance"] == "UNKNOWN"
    assert got[("qa-b", 0, "exact-match")][0] == "TARGET_ERROR"

    c = cases["qa-c"]["attempts"]
    assert [(x["attempt_no"], x["error_class"], x["cost_provenance"], x["cost_micro"]) for x in c] == [
        (1, "provider_error", "UNKNOWN", None), (2, None, "SIMULATED", 5)]
    assert got[("qa-c", 0, "exact-match")] == ("PASS", 1, 1, 1)

    d = cases["qa-d"]["attempts"]
    assert [(x["error_class"], x["cost_micro"], x["cost_provenance"]) for x in d] == [("rate_limit", 0, "SIMULATED"),
                                                                                        (None, 6, "SIMULATED")]
    assert got[("qa-d", 0, "exact-match")][0] == "PASS"

    e = cases["ext-a"]["attempts"][0]
    assert e["output"] and e["usage"] is None and e["cost_micro"] is None and e["cost_provenance"] == "UNKNOWN"
    assert got[("ext-a", 0, "schema-validity")][0] == "PASS"  # observed output is still scored

    # Spend: 5 + 0 + 6 + ext-b 14 = 25. Holds: timeout x2 + execution_error + provider_error + missing_usage = 5 x 110.
    budget = report["budget"]
    assert budget["simulated_spent_micro"] == 25 and budget["held_unknown_micro"] == 550
    assert budget["reserved_micro"] == 0 and budget["held_unknown_usd"] == "0.00055"
    em = agg(report, "exact-match")
    assert (em["eligible"], em["valid"], em["coverage"], em["mean"]) == (4, 2, 0.5, 1.0)
    assert em["counts"] == {"TARGET_ERROR": 2, "PASS": 2, "N/A": 2}
    check_ledger(env, exp)


def test_unknown_usage_is_never_treated_as_zero_and_blocks_later_dispatch(env):
    # 330 funds exactly three worst-case reservations. Unknown usage keeps each 110 held, so the rest cannot dispatch.
    created = env.create(env.body(scn("missing_usage"), cap=330))
    exp = created["id"]
    env.run(exp)
    states = env.item_states(exp)
    assert [states[k] for k in ("ext-a/0", "ext-b/0", "qa-a/0")] == ["SETTLED"] * 3
    assert [states[k] for k in ("qa-b/0", "qa-c/0", "qa-d/0")] == ["BUDGET_BLOCKED"] * 3
    assert env.job(exp) == {"state": "COMPLETED", "fence": 1, "completion": "PARTIAL", "terminal_reason": "budget_exhausted"}
    assert env.account(exp) == {"cap": 330, "reserved": 0, "spent": 0, "held": 330}
    # The three blocked items were never sent: no attempt and no provider receipt exists for them.
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp)[0][0] == 3
    assert env.sql("SELECT count(*) FROM mock_provider_receipt r JOIN attempt a ON a.id = r.attempt_id "
                   "WHERE a.experiment_id = :id", id=exp)[0][0] == 3
    report = env.report(exp)
    got = grid(report)
    assert got[("qa-a", 0, "exact-match")][0] == "PASS"
    assert all(got[(c, 0, "exact-match")][0] == "MISSING" for c in ("qa-b", "qa-c", "qa-d"))
    em = agg(report, "exact-match")
    assert (em["planned"], em["eligible"], em["valid"], em["coverage"], em["mean"]) == (6, 4, 1, 0.25, 1.0)
    assert report["budget"]["available_micro"] == 0
    assert report["budget"]["unreconciled_holds"] == 3  # completion alone must not hide unresolved cost
    check_ledger(env, exp)


def test_budget_never_exceeded_by_retries(env):
    # ext-a: two timeouts hold 220 of 250. A third attempt cannot be reserved: 30 available < 110.
    created = env.create(env.body(scn("timeout"), cap=250, max_attempts=3))
    exp = created["id"]
    env.run(exp)
    account = env.account(exp)
    assert account == {"cap": 250, "reserved": 0, "spent": 0, "held": 220}
    attempts = env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp)[0][0]
    assert attempts == 2
    # The third attempt of the first item is refused, so every item ends BUDGET_BLOCKED with MISSING evidence.
    assert set(env.item_states(exp).values()) == {"BUDGET_BLOCKED"}
    assert env.job(exp)["terminal_reason"] == "budget_exhausted"
    check_ledger(env, exp)


def test_evaluator_failure_is_recorded_not_fatal(env):
    from evalops.evaluation import evaluate

    def flaky(metric, case, evidence):
        if case.id == "qa-a" and metric == "exact-match":
            raise RuntimeError("boom")
        return evaluate(metric, case, evidence)
    created = env.create(env.body(scn(), metrics=["exact-match"]))
    exp = created["id"]
    env.run(exp, Worker(env.sessions, evaluator=flaky))
    got = grid(env.report(exp))
    assert got[("qa-a", 0, "exact-match")][0] == "EVALUATOR_ERROR"
    assert got[("qa-b", 0, "exact-match")][0] == "PASS"
    assert env.job(exp)["state"] == "COMPLETED"
    assert env.account(exp)["spent"] == 6 + 6 + 5 + 6 + 15 + 14  # outputs were still paid for (simulated)
    check_ledger(env, exp)


def test_repeat_index_changes_outcome_reproducibly(env):
    body = env.body({"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "correct"}], [{"kind": "incorrect"}]]}},
                    metrics=["exact-match"], repeats=2)
    first, second = env.create(body), env.create(body)
    for created in (first, second):
        env.run(created["id"])
    r1, r2 = env.report(first["id"]), env.report(second["id"])
    assert (agg(r1, "exact-match", 0)["mean"], agg(r1, "exact-match", 1)["mean"]) == (1.0, 0.75)
    assert env.item_states(first["id"]) == env.item_states(second["id"])

    def trace(report):
        return sorted((c["case_id"], c["repeat_index"], a["attempt_no"], a["output"], a["cost_micro"], a["latency_ms"],
                       a["request_digest"]) for c in report["cases"] for a in c["attempts"])
    assert trace(r1) == trace(r2) and len(trace(r1)) == 12
    assert first["manifest_checksum"] == second["manifest_checksum"]
    check_ledger(env, first["id"])


def test_concurrent_slots_respect_the_budget_and_finish_each_item_once(env):
    created = env.create(env.body(scn("missing_usage"), cap=330, concurrency=4, repeats=2))
    exp = created["id"]
    env.run(exp)
    assert env.account(exp) == {"cap": 330, "reserved": 0, "spent": 0, "held": 330}
    counts = {}
    for state in env.item_states(exp).values():
        counts[state] = counts.get(state, 0) + 1
    assert counts == {"SETTLED": 3, "BUDGET_BLOCKED": 9}
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp)[0][0] == 3
    check_ledger(env, exp)


def test_four_slots_complete_a_funded_run(env):
    created = env.create(env.body(scn(), metrics=["exact-match"], concurrency=4, repeats=3))
    exp = created["id"]
    env.run(exp)
    assert env.job(exp)["state"] == "COMPLETED" and env.job(exp)["completion"] == "COMPLETE"
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp)[0][0] == 18
    assert env.account(exp)["spent"] == 3 * (6 + 6 + 5 + 6 + 15 + 14)
    check_ledger(env, exp)


def test_finished_job_is_not_claimed_or_changed_again(env):
    created = env.create(env.body(scn(), metrics=["exact-match"]))
    exp = created["id"]
    env.run(exp)
    before = (env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp), env.account(exp))
    assert env.worker().claim(only=exp) is None
    assert env.worker().claim(only=exp) is None
    after = (env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id", id=exp), env.account(exp))
    assert before == after


def test_cancel_while_work_is_in_flight_settles_it_and_stops_new_dispatch(env):
    created = env.create(env.body(scn(), metrics=["exact-match"]))
    exp = created["id"]
    state = {"cancelled": False}

    def fault(point, ctx):
        if point == "after_intent" and not state["cancelled"]:
            state["cancelled"] = True  # the first attempt already holds its reservation and is about to be sent
            assert env.client.post(f"/v1/experiments/{exp}/cancel", json={}).json()["job"]["state"] == "CANCEL_REQUESTED"
    env.run(exp, Worker(env.sessions, fault=fault))
    states = env.item_states(exp)
    assert sorted(states.values()) == ["CANCELLED"] * 5 + ["SETTLED"]
    assert env.job(exp) == {"state": "CANCELLED", "fence": 1, "completion": "PARTIAL", "terminal_reason": "cancel_requested"}
    # The in-flight attempt was reconciled, not dropped: its cost is recorded and nothing stays reserved.
    assert env.sql("SELECT count(*) FROM attempt WHERE experiment_id = :id AND state = 'SETTLED'", id=exp)[0][0] == 1
    assert env.account(exp)["reserved"] == 0 and env.account(exp)["spent"] > 0
    got = grid(env.report(exp))
    assert sum(1 for k, v in got.items() if v[0] == "MISSING") == 4  # 4 cancelled QA items; ext items are N/A
    check_ledger(env, exp)


def test_cancel_between_items_stops_after_the_current_item(env):
    created = env.create(env.body(scn(), metrics=["exact-match"]))
    exp = created["id"]
    seen = {"n": 0}

    def fault(point, ctx):
        if point == "after_settle":
            seen["n"] += 1
            if seen["n"] == 2:
                env.client.post(f"/v1/experiments/{exp}/cancel", json={})
    env.run(exp, Worker(env.sessions, fault=fault))
    assert sorted(env.item_states(exp).values()) == ["CANCELLED"] * 4 + ["SETTLED"] * 2
    assert env.job(exp)["state"] == "CANCELLED"
    check_ledger(env, exp)


def test_reconcile_a_hold_is_audited_once_and_bounded(env):
    created = env.create(env.body(scn(**{"qa-a": ["timeout"]}), metrics=["exact-match"], max_attempts=1))
    exp = created["id"]
    env.run(exp)
    timed_out = env.sql("SELECT id FROM attempt WHERE experiment_id = :id AND state = 'AMBIGUOUS'", id=exp)[0][0]
    other = env.sql("SELECT id FROM attempt WHERE experiment_id = :id AND state = 'SETTLED' LIMIT 1", id=exp)[0][0]
    url = f"/v1/experiments/{exp}/attempts/{timed_out}/reconcile"
    assert env.account(exp)["held"] == 110
    assert env.client.post(url, json={"actual_micro_usd": 111, "reason": "too much"}).status_code == 409
    assert env.client.post(f"/v1/experiments/{exp}/attempts/{other}/reconcile",
                           json={"actual_micro_usd": 0, "reason": "known cost"}).json()["error"]["code"] == "not_held"
    ok = env.client.post(url, json={"actual_micro_usd": 40, "reason": "provider invoice simulated"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["attempt"]["reconciliation"]["resolution"] == "SETTLED"
    assert ok.json()["budget"]["held_unknown_micro"] == 0
    assert env.client.post(url, json={"actual_micro_usd": 0, "reason": "again"}).json()["error"]["code"] == "already_reconciled"
    assert env.account(exp)["spent"] == 40 + (6 + 5 + 6 + 15 + 14)  # the other five items cost 46, qa-a settled at 40
    check_ledger(env, exp)


def test_reconcile_proven_not_billed_releases_the_hold(env):
    created = env.create(env.body(scn(**{"qa-a": ["timeout"]}), metrics=["exact-match"], max_attempts=1))
    exp = created["id"]
    env.run(exp)
    timed_out = env.sql("SELECT id FROM attempt WHERE experiment_id = :id AND state = 'AMBIGUOUS'", id=exp)[0][0]
    ok = env.client.post(f"/v1/experiments/{exp}/attempts/{timed_out}/reconcile", json={"reason": "provider confirms no charge"})
    assert ok.status_code == 200 and ok.json()["attempt"]["reconciliation"]["resolution"] == "NOT_BILLED"
    assert env.account(exp)["held"] == 0
    check_ledger(env, exp)
