"""Measure what local trace evidence costs. Runs the same scripted experiment with telemetry on and off against a fresh
database and reports end-to-end wall time (the locked transactions are part of it). Local, keyless, small sample: the
numbers are an indication on this machine, not a performance claim.

    python scripts/bench_telemetry.py [runs]
"""

import json
import os
import statistics
import sys
import time
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evalops.database import add_version  # noqa: E402
from evalops.datasets import DatasetImport, prepare_import  # noqa: E402
from evalops.experiments import ExperimentRequest, create_experiment  # noqa: E402
from evalops.telemetry import Recorder  # noqa: E402
from evalops.worker import Worker  # noqa: E402


def main(runs: int) -> None:
    base = make_url(os.environ["EVALOPS_DATABASE_URL"])
    name = f"evalops_test_bench_{uuid4().hex[:8]}"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    os.environ["EVALOPS_DATABASE_URL"] = url
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    engine = create_engine(url, pool_size=10)
    sessions = sessionmaker(engine)
    content = (ROOT / "tests/fixtures/t03_cases.json").read_text()
    with sessions() as session, session.begin():
        prepared = prepare_import(DatasetImport(dataset_key="bench", title="b", format="json", mode="commit", content=content))
        row = add_version(session, "bench", prepared)
        row.state, row.frozen_at = "FROZEN", text("now()")
        session.flush()
        version = str(row.id)
    results = {"on": [], "off": []}
    for round_ in range(runs):
        for mode in ("off", "on"):
            body = ExperimentRequest.model_validate({
                "name": "bench", "dataset_version_id": version, "metrics": ["exact-match", "schema-validity"],
                "target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario": {"default": [{"kind": "correct"}]}},
                "execution": {"max_input_tokens": 100, "max_output_tokens": 40, "repeats": 3, "concurrency": 4}, "budget": {"cap_micro_usd": 50_000}})
            with sessions() as session, session.begin():
                experiment, _ = create_experiment(session, body, f"bench-{mode}-{round_}-{uuid4().hex[:6]}")
                exp = experiment.id
            worker = Worker(sessions, recorder=Recorder(enabled=(mode == "on")))
            started = time.perf_counter()
            claim = worker.claim(only=exp)
            worker.run_claim(claim)
            results[mode].append(time.perf_counter() - started)
    print(json.dumps({"runs_per_mode": runs, "items_per_run": 18,
                      "seconds_telemetry_off": {"median": round(statistics.median(results["off"]), 3), "all": [round(x, 3) for x in results["off"]]},
                      "seconds_telemetry_on": {"median": round(statistics.median(results["on"]), 3), "all": [round(x, 3) for x in results["on"]]},
                      "overhead_ratio_of_medians": round(statistics.median(results["on"]) / statistics.median(results["off"]), 3)}, indent=2))
    engine.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
