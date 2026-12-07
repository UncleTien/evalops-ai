"""Helpers for T02 PostgreSQL tests. Expected values live in the tests, never here."""

import json
import os
import threading
from pathlib import Path
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from evalops.api import create_app
from evalops.database import Settings
from evalops.worker import SimulatedCrash, Worker

TOKEN = "t02-verification-local-test-token-0000"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
CASES = json.loads((Path(__file__).parent / "fixtures/t02_cases.json").read_text())
ALL_METRICS = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
EXEC_SMALL = {"max_input_tokens": 100, "max_output_tokens": 40}  # worst case per attempt: 110 micro-USD
WORST = 110


class Env:
    def __init__(self, url: str):
        self.url = url
        self.config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        self._old = os.environ.get("EVALOPS_DATABASE_URL")
        os.environ["EVALOPS_DATABASE_URL"] = url
        command.upgrade(self.config, "head")
        self.engine = create_engine(url, pool_size=30, max_overflow=30, hide_parameters=True)
        self.sessions = sessionmaker(self.engine)
        self.app = create_app(Settings(url, TOKEN))
        self.client = TestClient(self.app, headers=HEADERS)
        self.client.__enter__()
        self.version = self._dataset()

    def close(self):
        self.client.__exit__(None, None, None)
        self.engine.dispose()
        if self._old is None:
            os.environ.pop("EVALOPS_DATABASE_URL", None)
        else:
            os.environ["EVALOPS_DATABASE_URL"] = self._old

    def _dataset(self) -> dict:
        response = self.client.post("/v1/datasets/imports", json={
            "dataset_key": "t02-fixture", "title": "T02 controlled fixture", "format": "json",
            "content": json.dumps(CASES), "mode": "commit"})
        assert response.status_code == 201, response.text
        record = response.json()["version"]
        frozen = self.client.post(f"/v1/dataset-versions/{record['id']}/freeze",
                                  json={"expected_checksum": record["checksum"]})
        assert frozen.status_code == 200, frozen.text
        return frozen.json()

    # ---- request helpers ------------------------------------------------------------------------------
    def body(self, scenario: dict, *, metrics=None, cap=10_000, receipt_lookup=True, version_id=None, **execution):
        return {
            "name": "t02 verification", "dataset_version_id": version_id or self.version["id"],
            "metrics": metrics or ALL_METRICS,
            "target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario": scenario,
                       "receipt_lookup": receipt_lookup},
            "execution": {**EXEC_SMALL, **execution}, "budget": {"cap_micro_usd": cap},
        }

    def create(self, body: dict, key: str | None = None) -> dict:
        response = self.client.post("/v1/experiments", json=body, headers={"Idempotency-Key": key or uuid4().hex})
        assert response.status_code == 202, response.text
        return response.json()

    def worker(self, fault=None, **kw) -> Worker:
        return Worker(self.sessions, fault=fault, **kw)

    def run(self, experiment_id, worker: Worker | None = None):
        worker = worker or self.worker()
        claim = worker.claim(only=UUID(str(experiment_id)))
        assert claim is not None
        worker.run_claim(claim)
        return claim

    def crash_at(self, experiment_id, point: str, *, nth: int = 1, worker_id: str = "doomed") -> None:
        """Run a worker that dies (SimulatedCrash) the nth time it reaches `point`."""
        seen = {"n": 0}

        def fault(name, ctx):
            if name == point:
                seen["n"] += 1
                if seen["n"] == nth:
                    raise SimulatedCrash(point)
        worker = Worker(self.sessions, worker_id=worker_id, fault=fault)
        claim = worker.claim(only=UUID(str(experiment_id)))
        assert claim is not None
        try:
            worker.run_claim(claim)
        except SimulatedCrash:
            return
        raise AssertionError(f"fault point {point} was never reached")

    def expire_lease(self, experiment_id) -> None:
        self.sql("UPDATE job SET lease_expires_at = now() - interval '1 second' WHERE experiment_id = :id",
                 id=experiment_id)

    def sql(self, query: str, **params):
        with self.engine.begin() as connection:
            result = connection.execute(text(query), params)
            return result.fetchall() if result.returns_rows else None

    def report(self, experiment_id) -> dict:
        response = self.client.get(f"/v1/experiments/{experiment_id}/report?limit=100")
        assert response.status_code == 200, response.text
        return response.json()

    def item_states(self, experiment_id) -> dict:
        return dict(self.sql("SELECT case_id || '/' || repeat_index, state FROM work_item WHERE experiment_id = :id",
                             id=experiment_id))

    def job(self, experiment_id) -> dict:
        row = self.sql("SELECT state, fence, completion, terminal_reason FROM job WHERE experiment_id = :id",
                       id=experiment_id)[0]
        return dict(zip(("state", "fence", "completion", "terminal_reason"), row))

    def account(self, experiment_id) -> dict:
        row = self.sql("SELECT cap_micro, reserved_micro, spent_micro, held_micro FROM budget_account "
                       "WHERE experiment_id = :id", id=experiment_id)[0]
        return dict(zip(("cap", "reserved", "spent", "held"), row))


def check_ledger(env: Env, experiment_id) -> None:
    """Independent invariants, computed in SQL from raw rows. Not derived from production helpers."""
    exp = str(experiment_id)
    acct = env.account(exp)
    sums = env.sql("SELECT coalesce(sum(d_reserved),0), coalesce(sum(d_spent),0), coalesce(sum(d_held),0), "
                   "coalesce(sum(d_overrun),0) FROM budget_event WHERE experiment_id = :id", id=exp)[0]
    overrun = env.sql("SELECT overrun_micro FROM budget_account WHERE experiment_id = :id", id=exp)[0][0]
    assert (acct["reserved"], acct["spent"], acct["held"], overrun) == tuple(sums), "account diverged from ledger"
    assert overrun >= 0
    assert acct["reserved"] + acct["spent"] + acct["held"] <= acct["cap"], "oversubscribed"
    for attempt_id, state, reserved, provenance, cost, reconciliation in env.sql(
            "SELECT id, state, reserved_micro, cost_provenance, cost_micro, reconciliation FROM attempt "
            "WHERE experiment_id = :id", id=exp):
        events = env.sql("SELECT kind, d_reserved, d_spent, d_held, d_overrun FROM budget_event WHERE attempt_id = :a "
                        "ORDER BY id", a=attempt_id)
        kinds = [e[0] for e in events]
        assert kinds[0] == "RESERVE" and events[0][1] == reserved
        net_reserved = sum(e[1] for e in events)
        if state == "INTENT":
            assert kinds == ["RESERVE"] and net_reserved == reserved
            continue
        assert net_reserved == 0, f"reservation leaked for {state} attempt"
        terminal = [k for k in kinds[1:] if k in ("SETTLE", "RELEASE", "HOLD")]
        assert len(terminal) == 1, f"attempt resolved {len(terminal)} times: {kinds}"
        held = sum(e[3] for e in events)
        if state == "ABANDONED_UNSENT":
            assert terminal == ["RELEASE"]
        elif provenance in ("SIMULATED", "REPORTED", "COMPUTED"):
            assert terminal == ["SETTLE"] and sum(e[2] + e[4] for e in events) == cost
            assert sum(1 for k in kinds if k == "OVERRUN") == (1 if cost > reserved else 0)
        else:  # unknown or ambiguous: never zero, held at the full worst case until reconciled
            assert terminal == ["HOLD"]
            assert held == (0 if reconciliation else reserved)
    spent_from_attempts = env.sql(
        "SELECT coalesce(sum(cost_micro),0) + coalesce(sum((reconciliation->>'actual_micro')::bigint),0) "
        "FROM attempt WHERE experiment_id = :id", id=exp)[0][0]
    assert acct["spent"] + overrun == spent_from_attempts, "spend plus overrun does not equal attempt costs"


def threads(count: int, target):
    barrier = threading.Barrier(count)
    results, errors = [None] * count, []

    def run(index):
        try:
            barrier.wait(timeout=20)
            results[index] = target(index)
        except BaseException as error:  # noqa: BLE001
            errors.append(error)
    pool = [threading.Thread(target=run, args=(i,)) for i in range(count)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join(timeout=60)
    return results, errors
