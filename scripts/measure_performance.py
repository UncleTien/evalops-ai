"""Descriptive performance measurement on a throw-away database: no thresholds, no model, no external traffic.

Usage: with the local PostgreSQL settings loaded, `python scripts/measure_performance.py --out artifacts/performance.json`
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.system.harness import System  # noqa: E402
from tests.system.test_system_audit import SlowApp, qa  # noqa: E402


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def usage(pid: int) -> tuple[int, float]:
    out = subprocess.run(["ps", "-o", "rss=,time=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
    if len(out) != 2:
        return 0, 0.0
    parts = [float(p) for p in out[1].replace("-", ":").split(":")]
    return int(out[0]), sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


class Sampler(threading.Thread):
    def __init__(self, pids: dict[str, int]):
        super().__init__(daemon=True)
        self.pids, self.stop = pids, threading.Event()
        self.start_cpu = {name: usage(pid)[1] for name, pid in pids.items()}
        self.peak = dict.fromkeys(pids, 0)

    def run(self) -> None:
        while not self.stop.wait(0.1):
            for name, pid in self.pids.items():
                self.peak[name] = max(self.peak[name], usage(pid)[0])

    def finish(self) -> dict:
        self.stop.set()
        self.join()
        return {name: {"peak_rss_mib": round(self.peak[name] / 1024, 1),
                       "cpu_seconds": round(usage(pid)[1] - self.start_cpu[name], 2)} for name, pid in self.pids.items()}


def run_workload(system: System, dataset: dict, target: dict, items: int, concurrency: int, repeat: int) -> dict:
    body = {"name": f"perf {target['adapter']} c{concurrency} r{repeat}", "dataset_version_id": dataset["id"],
            "metrics": ["exact-match"], "target": target,
            "execution": {"max_input_tokens": 100, "max_output_tokens": 40, "concurrency": concurrency,
                          "attempt_timeout_ms": 5000, "lease_ttl_seconds": 30},
            "budget": {"cap_micro_usd": 1_000_000}}
    sampler = Sampler({"worker": system.worker.pid, "api": system.api.pid})
    sampler.start()
    experiment = system.create(body).json()["id"]
    report = system.wait(experiment, timeout=600)
    resources = sampler.finish()
    created, started, finished = system.sql(
        "SELECT created_at, started_at, finished_at FROM job WHERE experiment_id = :e", e=experiment)[0]
    latencies = [row[0] for row in system.sql("SELECT latency_ms FROM attempt WHERE experiment_id = :e", e=experiment)]
    duration = (finished - started).total_seconds()
    assert report["job"]["completion"] == "COMPLETE"
    system.ledger_is_consistent(experiment)
    return {"experiment": experiment, "items": items, "queue_wait_s": round((started - created).total_seconds(), 3),
            "run_s": round(duration, 3), "items_per_s": round(items / duration, 1),
            "ms_per_item": round(duration * 1000 / items * concurrency, 1),
            "attempt_latency_ms_p50": percentile(latencies, 0.5), "attempt_latency_ms_p95": percentile(latencies, 0.95),
            "resources": resources}


def time_calls(call, count: int = 40) -> dict:
    samples = []
    for _ in range(count):
        begin = time.perf_counter()
        response = call()
        samples.append((time.perf_counter() - begin) * 1000)
        assert response.status_code < 400, response.text
    return {"n": count, "p50_ms": round(percentile(samples, 0.5), 1), "p95_ms": round(percentile(samples, 0.95), 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="artifacts/performance.json")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    url = subprocess.run([sys.executable, "scripts/new_test_db.py"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout.strip()
    app = SlowApp(delay=0.02)
    os.environ.pop("EVALOPS_LANGFUSE_BASE_URL", None)
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("EVALOPS_LLM_", "EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_"))}
    os.environ.clear()
    os.environ.update(keep)
    logs = Path(tempfile.mkdtemp())
    system = System(url, logs, {"EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK": "1", "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS": app.url})
    try:
        size = lambda: system.sql("SELECT pg_database_size(current_database())")[0][0]  # noqa: E731
        empty = size()
        large = system.dataset("perf-200", [qa(f"m{i:03d}", "Blue Sky") for i in range(200)])
        small = system.dataset("perf-50", [qa(f"h{i:03d}", "Blue Sky") for i in range(50)])
        mock = {"adapter": "scripted-mock", "adapter_version": "1", "scenario": {"default": [{"kind": "correct"}]}}
        http = {"adapter": "external-http", "adapter_version": "1", "target_id": "perf", "revision": "1",
                "endpoint": app.url, "budget_mode": "fixture-accounted"}
        workloads = []
        for label, target, dataset, items in (("mock", mock, large, 200), ("http-fixture-20ms", http, small, 50)):
            for concurrency in (1, 4):
                runs = [run_workload(system, dataset, target, items, concurrency, r) for r in range(args.repeats)]
                workloads.append({
                    "target": label, "items": items, "concurrency": concurrency, "repeats": args.repeats,
                    "median_items_per_s": statistics.median(r["items_per_s"] for r in runs),
                    "median_run_s": statistics.median(r["run_s"] for r in runs),
                    "median_queue_wait_s": statistics.median(r["queue_wait_s"] for r in runs),
                    "worker_peak_rss_mib": max(r["resources"]["worker"]["peak_rss_mib"] for r in runs),
                    "api_peak_rss_mib": max(r["resources"]["api"]["peak_rss_mib"] for r in runs),
                    "worker_cpu_s_median": statistics.median(r["resources"]["worker"]["cpu_seconds"] for r in runs),
                    "runs": runs,
                })
        last = workloads[0]["runs"][-1]["experiment"]
        api = {
            "report_100_cases": time_calls(lambda: system.client.get(f"/v1/experiments/{last}/report?limit=100")),
            "experiment_list": time_calls(lambda: system.client.get("/v1/experiments?limit=20")),
            "cases_filtered": time_calls(lambda: system.client.get(f"/v1/experiments/{last}/cases?status=PASS&limit=15")),
            "analytics": time_calls(lambda: system.client.get("/v1/analytics"), 10),
        }
        # The largest dataset the contract allows, then the reads and analyses that grow with it.
        begin = time.perf_counter()
        biggest = system.dataset("perf-500", [qa(f"l{i:03d}", "Blue Sky") for i in range(500)])
        import_s = time.perf_counter() - begin
        two = [run_workload(system, biggest, mock, 500, 4, r)["experiment"] for r in range(2)]
        paired = {"baseline_experiment_id": two[0], "candidate_experiment_id": two[1], "metrics": ["exact-match"],
                  "primary_metric": "exact-match", "cluster": "case"}
        large_size = {
            "cases": 500, "import_and_freeze_s": round(import_s, 3),
            "export_json": time_calls(lambda: system.client.get(f"/v1/experiments/{two[0]}/export?format=json"), 5),
            "export_html": time_calls(lambda: system.client.get(f"/v1/experiments/{two[0]}/export?format=html"), 5),
            "stability": time_calls(lambda: system.client.post(
                "/v1/analyses/stability", json={"experiment_id": two[0], "metric": "exact-match"}), 5),
            "paired_2000_resamples": time_calls(lambda: system.client.post("/v1/analyses/paired", json=paired), 5),
            "paired_20000_resamples": time_calls(lambda: system.client.post(
                "/v1/analyses/paired", json=paired | {"resamples": 20_000}), 3),
            "pareto_2_runs": time_calls(lambda: system.client.post(
                "/v1/analyses/pareto", json={"experiment_ids": two, "quality_metric": "exact-match"}), 5),
        }
        result = {
            "kind": "descriptive-measurement", "thresholds": None,
            "build": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
            "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "environment": {"os": platform.platform(), "machine": platform.machine(), "cpus": os.cpu_count(),
                            "python": platform.python_version(),
                            "postgres": system.sql("SHOW server_version")[0][0], "postgres_location": "local Docker"},
            "database": {"empty_bytes": empty, "after_bytes": size(),
                         "attempts": system.sql("SELECT count(*) FROM attempt")[0][0],
                         "observations": system.sql("SELECT count(*) FROM observation")[0][0],
                         "budget_events": system.sql("SELECT count(*) FROM budget_event")[0][0]},
            "workloads": workloads, "api_latency": api, "large_dataset": large_size,
        }
        out = ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1, default=str))
        for w in workloads:
            print(f"{w['target']:<18} c={w['concurrency']} n={w['items']} median {w['median_items_per_s']} items/s, "
                  f"run {w['median_run_s']} s, queue {w['median_queue_wait_s']} s, worker peak {w['worker_peak_rss_mib']} MiB")
        print("api", json.dumps(api))
        print("large", json.dumps(large_size))
        print("db", json.dumps(result["database"]))
        print("written", out)
    finally:
        system.close()
        app.server.shutdown()


if __name__ == "__main__":
    main()
