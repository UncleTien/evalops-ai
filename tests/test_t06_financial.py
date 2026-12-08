# ruff: noqa: F401, F811
"""ADR-14 financial accounting: full provider liability, overrun versus breach, reconciliation and gates.

The oracle below is a separate model of the accounting rules written from the ADR. It does not call production code.
"""

import json
import threading
from uuid import UUID

import pytest
from sqlalchemy.exc import DBAPIError

from evalops.worker import StaleWorker
from tests.t02_helpers import check_ledger
from tests.test_t06_llm_workflow import (  # fixtures are re-exported for this module
    RESERVATION,
    attempts,
    body,
    cases,
    provider,
    run,
    status,
    stock_dataset,
)

pytestmark = pytest.mark.postgres
CAP = 10_000


def oracle(actuals, *, reservation=RESERVATION, cap=CAP):
    """Expected account for items processed one at a time. A recorded overrun halts further admission."""
    spent = held = overrun = requests = 0
    for actual in actuals:
        requests += 1
        if actual is None:
            held += reservation
        else:
            spent += min(actual, reservation)
            overrun += max(0, actual - reservation)
        if overrun:
            break
    liability = spent + held + overrun
    return {"spent": spent, "held": held, "overrun": overrun, "liability": liability, "requests": requests,
            "breach": liability > cap, "halted": overrun > 0}


def overrun_of(env, experiment):
    return env.sql("SELECT overrun_micro FROM budget_account WHERE experiment_id = :e", e=experiment)[0][0]


@pytest.mark.parametrize(("path", "actuals"), [
    ("ok", [12] * 4),                          # below the reservation
    ("eq-res", [160] * 4),                     # exactly the reservation: no overrun
    ("over-last", [12, 12, 12, 200]),          # above the reservation, far below the cap
    ("over-cost", [1_000_000] * 4),            # above the experiment cap
    ("no-usage", [None] * 4),                  # unknown cost
])
def test_account_matches_the_independent_oracle(env, stock_dataset, provider, path, actuals):
    experiment, report = run(env, stock_dataset, provider, path=path)
    expected = oracle(actuals)
    assert env.account(experiment["id"]) == {"cap": CAP, "reserved": 0, "spent": expected["spent"],
                                              "held": expected["held"]}
    assert overrun_of(env, experiment["id"]) == expected["overrun"]
    assert len(provider.requests) == expected["requests"]
    budget = report["budget"]
    assert (budget["overrun_micro"], budget["liability_micro"], budget["budget_breach"], budget["reservation_overrun"],
            budget["dispatch_halted"]) == (expected["overrun"], expected["liability"], expected["breach"],
                                           expected["halted"], expected["halted"])
    assert budget["cap_micro"] == CAP and budget["ledger_consistent"] is True
    if expected["halted"]:
        assert report["job"]["completion"] == ("PARTIAL" if expected["requests"] < 4 else "COMPLETE")
    check_ledger(env, experiment["id"])


def test_overrun_keeps_the_full_actual_cost_and_distinguishes_overrun_from_breach(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="over-last")
    last = [a for a in attempts(report) if a["cost_micro"] == 200]
    assert len(last) == 1
    assert last[0]["cost_provenance"] == "REPORTED" and last[0]["response_meta"]["cost"]["overrun_micro"] == 40
    assert report["job"]["completion"] == "COMPLETE"                    # the last request was already admitted
    assert report["budget"]["reservation_overrun"] is True and report["budget"]["budget_breach"] is False
    assert report["llm_summary"]["spent_micro"] == 236 and report["llm_summary"]["overrun_micro"] == 40
    check_ledger(env, experiment["id"])
    over_cap, over_report = run(env, stock_dataset, provider, path="over-cost")
    only = attempts(over_report)
    assert len(only) == 1 and only[0]["cost_micro"] == 1_000_000
    assert over_report["budget"]["budget_breach"] is True and over_report["budget"]["liability_micro"] == 1_000_000
    assert sorted(env.item_states(over_cap["id"]).values()) == ["BUDGET_BLOCKED"] * 3 + ["SETTLED"]
    check_ledger(env, over_cap["id"])


def test_requests_already_in_flight_each_record_their_full_overrun(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="over-slow", concurrency=4)
    assert len(provider.requests) == 4  # all four were admitted before the first one settled
    assert env.account(experiment["id"]) == {"cap": CAP, "reserved": 0, "spent": 640, "held": 0}
    assert overrun_of(env, experiment["id"]) == 4 * (1_000_000 - RESERVATION)
    assert report["budget"]["liability_micro"] == 4_000_000 and report["budget"]["budget_breach"] is True
    assert report["job"]["completion"] == "COMPLETE"
    check_ledger(env, experiment["id"])


def test_reconciliation_records_overrun_once_and_is_idempotent(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="delayed", attempt_timeout_ms=200)
    ids = [a["attempt_id"] for a in attempts(report)]
    url = f"/v1/experiments/{experiment['id']}/attempts/{ids[0]}/reconcile"
    request = {"actual_micro_usd": 200, "reason": "provider activity log shows 200"}
    first = env.client.post(url, json=request)
    assert first.status_code == 200, first.text
    assert env.account(experiment["id"]) == {"cap": CAP, "reserved": 0, "spent": 160, "held": 480}
    assert overrun_of(env, experiment["id"]) == 40
    events = env.sql("SELECT count(*) FROM budget_event WHERE experiment_id = :e", e=experiment["id"])[0][0]
    again = env.client.post(url, json=request)  # the identical request is a no-op
    assert again.status_code == 200 and again.json()["attempt"]["reconciliation"] == first.json()["attempt"]["reconciliation"]
    assert env.sql("SELECT count(*) FROM budget_event WHERE experiment_id = :e", e=experiment["id"])[0][0] == events
    assert env.client.post(url, json=request | {"actual_micro_usd": 201}).status_code == 409
    assert env.client.post(url, json=request | {"reason": "another reason"}).status_code == 409
    # Racing identical requests on a second held attempt record the excess exactly once.
    other = f"/v1/experiments/{experiment['id']}/attempts/{ids[1]}/reconcile"
    results = []
    threads = [threading.Thread(target=lambda: results.append(env.client.post(other, json=request).status_code))
               for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert results == [200] * 4
    assert overrun_of(env, experiment["id"]) == 80
    assert env.sql("SELECT count(*) FROM budget_event WHERE kind = 'OVERRUN' AND experiment_id = :e",
                   e=experiment["id"])[0][0] == 2
    check_ledger(env, experiment["id"])


def test_reconciling_a_hold_below_its_amount_still_returns_the_difference(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="delayed", attempt_timeout_ms=200)
    first = attempts(report)[0]["attempt_id"]
    assert env.client.post(f"/v1/experiments/{experiment['id']}/attempts/{first}/reconcile",
                           json={"actual_micro_usd": 50, "reason": "log shows 50"}).status_code == 200
    assert env.account(experiment["id"]) == {"cap": CAP, "reserved": 0, "spent": 50, "held": 480}
    assert overrun_of(env, experiment["id"]) == 0
    check_ledger(env, experiment["id"])


def test_cancellation_after_an_overrun_keeps_the_liability_and_cancels_the_rest(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider, path="over-cost"))["id"]

    def cancel(point, _):
        if point == "after_send":
            assert env.client.post(f"/v1/experiments/{experiment}/cancel", json={}).status_code == 200

    env.run(experiment, env.worker(fault=cancel))
    assert env.job(experiment)["state"] == "CANCELLED" and len(provider.requests) == 1
    assert env.account(experiment) == {"cap": CAP, "reserved": 0, "spent": 160, "held": 0}
    assert overrun_of(env, experiment) == 1_000_000 - 160
    check_ledger(env, experiment)


def test_crash_after_the_request_is_held_recovered_and_reconciled_with_overrun(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider, path="over-last"))["id"]
    env.crash_at(experiment, "after_send")
    assert len(provider.requests) == 1
    env.expire_lease(experiment)
    env.run(experiment, env.worker(worker_id="recovery"))
    assert len(provider.requests) == 4  # the crashed attempt was not resent
    report = env.report(experiment)
    held = [a for a in attempts(report) if a["state"] == "AMBIGUOUS"]
    assert len(held) == 1 and env.account(experiment)["held"] == RESERVATION
    done = env.client.post(f"/v1/experiments/{experiment}/attempts/{held[0]['attempt_id']}/reconcile",
                           json={"actual_micro_usd": 300, "reason": "log shows 300"})
    assert done.status_code == 200, done.text
    assert overrun_of(env, experiment) == 40 + 140
    check_ledger(env, experiment)


def test_late_settlement_by_a_stale_worker_cannot_record_anything(env, stock_dataset, provider):
    experiment = env.create(body(env, stock_dataset, provider, path="over-last"))["id"]

    def transfer(point, _):
        if point == "after_send":
            env.expire_lease(experiment)
            env.run(experiment, env.worker(worker_id="recovery"))

    stale = env.worker(worker_id="stale-financial", fault=transfer)
    claim = stale.claim(only=UUID(experiment))
    with pytest.raises(StaleWorker):
        stale.run_claim(claim)
    assert env.account(experiment)["held"] == RESERVATION
    assert env.sql("SELECT count(*) FROM budget_event WHERE kind = 'OVERRUN' AND experiment_id = :e", e=experiment)[0][0] == 1
    check_ledger(env, experiment)


POLICY = {"policy_key": "t06-money", "version": 1, "kind": "fixture", "description": "budget integrity fixture",
          "required_metrics": ["exact-match"], "compatibility": {"allowed_changed_axes": ["target"]},
          "rules": [{"id": "critical", "type": "no_critical_regression"}]}


def approve(env, experiment, scope):
    response = env.client.post("/v1/baselines", json={
        "scope_key": scope, "experiment_id": experiment, "actor": "fixture-operator", "reason": "fixture baseline",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert response.status_code == 201, response.text
    return response.json()["approval_id"]


def gate(env, approval, candidate):
    assert env.client.post("/v1/gate-policies", json=POLICY).status_code in (200, 201, 409)
    response = env.client.post("/v1/gates/evaluate", json={
        "baseline_approval_id": approval, "candidate_experiment_id": candidate, "policy_key": "t06-money",
        "policy_version": 1})
    assert response.status_code == 201, response.text
    result = response.json()
    replay = env.client.post(f"/v1/gate-reports/{result['report_id']}/replay", json={}).json()
    assert replay["identical"] is True and replay["replayed_digest"] == result["report_digest"]
    return result


def test_gate_is_inconclusive_on_overrun_but_never_hides_a_failure(env, stock_dataset, provider):
    baseline, _ = run(env, stock_dataset, provider, path="ok")
    approval = approve(env, baseline["id"], "t06-money")
    clean, _ = run(env, stock_dataset, provider, path="ok")
    assert gate(env, approval, clean["id"])["verdict"] == "PASS"
    overrun, _ = run(env, stock_dataset, provider, path="over-last")  # same answers, one overrun, run completed
    result = gate(env, approval, overrun["id"])
    assert (result["verdict"], result["exit_code"], result["release_eligible"]) == ("INCONCLUSIVE", 20, False)
    failing, failing_report = run(env, stock_dataset, provider, path="ok2-over-last", model="fixture/model-b")
    assert status(cases(failing_report)["c-qa1"], "exact-match") == "FAIL"
    result = gate(env, approval, failing["id"])
    assert (result["verdict"], result["exit_code"]) == ("FAIL", 10)  # the known failure keeps precedence
    report = env.client.get(f"/v1/gate-reports/{result['report_id']}").json()
    rules = {rule["rule_id"]: rule["status"] for rule in (report.get("report") or report)["rules"]}
    assert rules["critical"] == "FAIL" and rules["budget-integrity"] == "INCONCLUSIVE"
    refused = env.client.post("/v1/baselines", json={
        "scope_key": "t06-money-2", "experiment_id": overrun["id"], "actor": "fixture-operator", "reason": "fixture baseline",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "baseline_has_budget_breach")


def test_historical_mock_experiments_report_zero_overrun_and_unchanged_evidence(env):
    created = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))
    env.run(created["id"])
    report = env.report(created["id"])
    assert (report["budget"]["overrun_micro"], report["budget"]["budget_breach"]) == (0, False)
    evidence = env.client.get(f"/v1/experiments/{created['id']}/evidence")
    if evidence.status_code == 200:  # snapshots of non-provider runs carry no new keys
        assert "overrun_micro" not in evidence.json()["cost"]


def test_database_rejects_a_second_overrun_negative_values_and_direct_account_changes(env, stock_dataset, provider):
    experiment, report = run(env, stock_dataset, provider, path="over-cost")
    attempt = attempts(report)[0]["attempt_id"]
    for statement in (
        "INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, d_held, d_overrun, provenance) "
        "VALUES (:e, :a, 'OVERRUN', 0, 0, 0, 5, 'REPORTED')",       # one overrun per attempt
        "INSERT INTO budget_event (experiment_id, attempt_id, kind, d_reserved, d_spent, d_held, d_overrun, provenance) "
        "VALUES (:e, :a, 'HOLD_RELEASE', 0, 0, 0, -5, 'NONE')",     # wrong shape
        "UPDATE budget_account SET overrun_micro = 0 WHERE experiment_id = :e",   # only ledger events change it
    ):
        with pytest.raises(DBAPIError):
            env.sql(statement, e=experiment["id"], a=attempt)
    assert overrun_of(env, experiment["id"]) == 1_000_000 - 160
    check_ledger(env, experiment["id"])


def test_api_report_shows_liability_cap_overrun_and_breach_state(env, stock_dataset, provider):
    experiment, _ = run(env, stock_dataset, provider, path="over-cost")
    view = env.client.get(f"/v1/experiments/{experiment['id']}").json()["budget"]
    assert {key: view[key] for key in ("cap_micro", "overrun_micro", "liability_micro", "budget_breach",
                                       "reservation_overrun", "dispatch_halted")} == {
        "cap_micro": CAP, "overrun_micro": 999_840, "liability_micro": 1_000_000, "budget_breach": True,
        "reservation_overrun": True, "dispatch_halted": True}
    events = env.client.get(f"/v1/experiments/{experiment['id']}/budget").json()["events"]
    assert sum(event["d_overrun_micro"] for event in events) == 999_840  # audit rows add up to the total
    assert view["overrun_usd"] == "0.99984" and view["liability_usd"] == "1"
    assert "pilot" not in json.dumps(view)


def test_a_legacy_interim_hold_still_reconciles_into_a_recorded_overrun(env, stock_dataset, provider):
    """Before 0007 an overrun was only a flag in response_meta on a held attempt. No such row exists in any
    inspected database, so this rebuilds one in a throw-away test database (triggers off only for the rewrite)."""
    experiment, report = run(env, stock_dataset, provider, path="no-usage")
    first = attempts(report)[0]["attempt_id"]
    legacy = '{"requested_model": "fixture/model-a", "cost": {"exceeds_reservation": true, "overrun_micro": 0, "reported_micro": 1000000}}'
    env.sql("ALTER TABLE attempt DISABLE TRIGGER attempt_guard_rows")
    try:
        env.sql("UPDATE attempt SET response_meta = CAST(:m AS jsonb) WHERE id = :a", m=legacy, a=first)
    finally:
        env.sql("ALTER TABLE attempt ENABLE TRIGGER attempt_guard_rows")
    assert overrun_of(env, experiment["id"]) == 0 and env.report(experiment["id"])["budget"]["budget_breach"] is False
    done = env.client.post(f"/v1/experiments/{experiment['id']}/attempts/{first}/reconcile",
                           json={"actual_micro_usd": 1_000_000, "reason": "log shows 1 USD"})
    assert done.status_code == 200, done.text
    assert overrun_of(env, experiment["id"]) == 1_000_000 - RESERVATION
    assert env.report(experiment["id"])["budget"]["budget_breach"] is True
    check_ledger(env, experiment["id"])
