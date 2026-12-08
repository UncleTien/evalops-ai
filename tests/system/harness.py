"""Black-box harness for the system audit: real API and worker processes, reached only over HTTP, the CLI and SQL reads.

Nothing here imports the application. Expected values are derived in the tests.
"""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[2]
OWNER = "system-audit-owner-token-0000000000000"
REVIEWER = "system-audit-reviewer-token-00000000000"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class System:
    def __init__(self, database_url: str, logs: Path, extra_env: dict | None = None):
        self.url = database_url
        self.logs = logs
        self.env = {**os.environ, "EVALOPS_DATABASE_URL": database_url, "EVALOPS_OPERATOR_TOKEN": OWNER,
                    "EVALOPS_REVIEWER_TOKEN": REVIEWER, "EVALOPS_REVIEWER_NAME": "auditor", **(extra_env or {})}
        self.python(["-m", "alembic", "upgrade", "head"], check=True)
        self.port = free_port()
        self.api = self.spawn("api", ["-m", "uvicorn", "evalops.api:create_app", "--factory", "--host", "127.0.0.1",
                                      "--port", str(self.port)])
        self.worker = None
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=30,
                                   headers={"Authorization": f"Bearer {OWNER}"})
        self.engine = create_engine(database_url, hide_parameters=True)
        self._wait_for_api()
        self.start_worker()

    def python(self, args: list[str], *, check: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, *args], cwd=ROOT, env=self.env, capture_output=True, text=True,
                              timeout=180, check=check)

    def cli(self, *args: str) -> tuple[int, dict]:
        done = self.python(["-m", "evalops.cli", *args])
        return done.returncode, json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}

    def spawn(self, name: str, args: list[str]) -> subprocess.Popen:
        log = open(self.logs / f"{name}-{uuid4().hex[:6]}.log", "w")  # noqa: SIM115 - closed with the process
        return subprocess.Popen([sys.executable, *args], cwd=ROOT, env=self.env, stdout=log, stderr=subprocess.STDOUT)

    def start_worker(self) -> None:
        self.worker = self.spawn("worker", ["-m", "evalops.worker"])

    def kill_worker(self) -> None:
        self.worker.kill()  # SIGKILL: no chance to clean up
        self.worker.wait(timeout=10)

    def _wait_for_api(self) -> None:
        for _ in range(200):
            try:
                if self.client.get("/v1/me").status_code == 200:
                    return
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError("the API did not start")

    def close(self) -> None:
        self.client.close()
        self.engine.dispose()
        for process in (self.worker, self.api):
            if process and process.poll() is None:
                process.terminate()
                process.wait(timeout=15)

    def sql(self, query: str, **params) -> list:
        with self.engine.connect() as connection:
            return connection.execute(text(query), params).fetchall()

    def dataset(self, key: str, cases: list[dict]) -> dict:
        imported = self.client.post("/v1/datasets/imports", json={
            "dataset_key": key, "title": f"system audit {key}", "format": "json", "content": json.dumps(cases),
            "mode": "commit"})
        assert imported.status_code == 201, imported.text
        version = imported.json()["version"]
        frozen = self.client.post(f"/v1/dataset-versions/{version['id']}/freeze",
                                  json={"expected_checksum": version["checksum"]})
        assert frozen.status_code == 200, frozen.text
        return self.client.get(f"/v1/dataset-versions/{version['id']}").json()

    def create(self, request: dict, key: str | None = None) -> httpx.Response:
        return self.client.post("/v1/experiments", json=request, headers={"Idempotency-Key": key or uuid4().hex})

    def wait(self, experiment_id: str, states=("COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED", "PAUSED"),
             timeout: float = 90) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            report = self.client.get(f"/v1/experiments/{experiment_id}/report?limit=100").json()
            if report["job"]["state"] in states:
                return report
            time.sleep(0.2)
        raise AssertionError(f"experiment {experiment_id} did not reach {states}")

    def ledger_is_consistent(self, experiment_id: str) -> None:
        """Account equals the sum of its events, nothing left reserved, never oversubscribed. SQL only."""
        cap, reserved, spent, held, overrun = self.sql(
            "SELECT cap_micro, reserved_micro, spent_micro, held_micro, overrun_micro FROM budget_account "
            "WHERE experiment_id = :e", e=experiment_id)[0]
        sums = self.sql("SELECT coalesce(sum(d_reserved),0), coalesce(sum(d_spent),0), coalesce(sum(d_held),0), "
                        "coalesce(sum(d_overrun),0) FROM budget_event WHERE experiment_id = :e", e=experiment_id)[0]
        assert (reserved, spent, held, overrun) == tuple(sums)
        assert reserved == 0 and reserved + spent + held <= cap
