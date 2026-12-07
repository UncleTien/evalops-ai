"""Keyless AI evaluation gate driven through the real EvalOps CLI. No model, network or paid service is used.

    ci_release_gate.py setup  --out DIR                 load fixture, register policy, run and approve the fixture baseline
    ci_release_gate.py gate NAME --out DIR [--expect N] run candidate NAME and evaluate the gate

Without --expect the exit code is the gate's (0 PASS, 10 FAIL, 20 INCONCLUSIVE, 30 error), so only PASS succeeds.
With --expect the script exits 0 only if the gate returned exactly N, which proves a blocking verdict in a harness.
The baseline approval made here is test setup (purpose test-fixture-setup), not a human release approval.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-m", "evalops.cli"]
METRICS = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"]
CORRECT = {"default": [{"kind": "correct"}]}
CANDIDATES = {
    # name: (scenario, metrics, expected exit code)
    "pass": (CORRECT, METRICS, 0),
    "critical-regression": ({"default": [{"kind": "correct"}], "cases": {"qa-a": [[{"kind": "incorrect"}]]}}, METRICS, 10),
    "missing-required-evidence": (CORRECT, ["exact-match"], 20),
}


def cli(*args: str, check: bool = True) -> tuple[int, dict]:
    done = subprocess.run([*CLI, *args], cwd=ROOT, capture_output=True, text=True, timeout=600)
    try:
        data = json.loads(done.stdout) if done.stdout.strip() else {}
    except ValueError:
        data = {"unparsed_stdout": done.stdout[-500:]}
    if check and done.returncode != 0:
        sys.exit(f"cli {' '.join(args[:2])} failed with {done.returncode}: {data}")
    return done.returncode, data


def request(version_id: str, scenario: dict, metrics: list[str]) -> dict:
    return {"name": "ci fixture", "dataset_version_id": version_id, "metrics": metrics,
            "target": {"adapter": "scripted-mock", "adapter_version": "1", "scenario": scenario, "receipt_lookup": True},
            "execution": {"max_input_tokens": 100, "max_output_tokens": 40}, "budget": {"cap_micro_usd": 5000}}


def setup(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    _, dataset = cli("dataset", "load", "--file", str(ROOT / "tests/fixtures/t03_cases.json"), "--key", "ci-fixture")
    cli("policy", "register", "--file", str(ROOT / "ci/gate-policy.fixture.json"))
    body = out / "baseline-request.json"
    body.write_text(json.dumps(request(dataset["dataset_version_id"], CORRECT, METRICS)))
    _, baseline = cli("experiment", "run", "--request", str(body), "--key", "ci-baseline-0001", "--output", str(out / "baseline-experiment.json"))
    assert baseline["state"] == "COMPLETED" and baseline["completion"] == "COMPLETE", baseline
    _, approval = cli("baseline", "approve", "--scope", "ci-main", "--experiment", baseline["experiment_id"],
                      "--actor", "ci-fixture-setup", "--reason", "Fixture baseline created by the CI harness as test setup",
                      "--purpose", "test-fixture-setup", "--confirm", "approve-baseline")
    (out / "state.json").write_text(json.dumps({"dataset_version_id": dataset["dataset_version_id"], "approval": approval}))
    print(f"setup complete: baseline approval {approval['approval_id']} (test-fixture-setup)")


def gate(name: str, out: Path, expect: int | None) -> int:
    state = json.loads((out / "state.json").read_text())
    scenario, metrics, _ = CANDIDATES[name]
    body = out / f"{name}-request.json"
    body.write_text(json.dumps(request(state["dataset_version_id"], scenario, metrics)))
    _, candidate = cli("experiment", "run", "--request", str(body), "--key", f"ci-candidate-{name}", "--output", str(out / f"{name}-experiment.json"))
    code, report = cli("gate", "evaluate", "--scope", "ci-main", "--candidate", candidate["experiment_id"],
                       "--policy-key", "ci-fixture", "--policy-version", "1",
                       "--json-out", str(out / f"gate-{name}.json"), "--html-out", str(out / f"gate-{name}.html"), check=False)
    print(f"{name}: verdict={report.get('verdict')} exit={code} reasons={report.get('reasons')}")
    if report.get("report_id"):
        replay_code, replay = cli("gate", "replay", "--report", report["report_id"], check=False)
        (out / f"replay-{name}.json").write_text(json.dumps(replay, indent=2))
        if replay_code != 0:
            print(f"replay mismatch for {name}: {replay}")
            return 30
    for secret in (os.environ.get("EVALOPS_OPERATOR_TOKEN"), os.environ.get("EVALOPS_DATABASE_URL"), os.environ.get("PGPASSWORD")):
        if secret and any(secret in path.read_text() for path in out.glob("*") if path.is_file()):
            print("artifact leak detected")
            return 30
    if expect is None:
        return code
    if code != expect:
        print(f"expected exit {expect}, got {code}")
        return 1
    print(f"blocking verdict confirmed: exit {code} as expected, release is not eligible")
    return 0


def telemetry_smoke(out: Path) -> int:
    """Local trace evidence must exist for the baseline and the passing candidate, with nothing exported anywhere."""
    problems = []
    for name in ("baseline", "pass"):
        experiment = json.loads((out / f"{name}-experiment.json").read_text())["experiment_id"]
        _, info = cli("telemetry", "show", "--experiment", experiment)
        (out / f"telemetry-{name}.json").write_text(json.dumps(info, indent=2))
        evidence = info["local_evidence"]
        if info["availability"] != "available" or evidence["open"] or evidence["orphan_parents"] or evidence["observations"] < 20:
            problems.append((name, "trace evidence incomplete", evidence))
        if info["export"]["configured"] or info["export"]["by_status"] or info["langfuse_url"]:
            problems.append((name, "export must be off in keyless CI", info["export"]))
        print(f"telemetry {name}: {evidence['observations']} observations, trace {info['trace_id']}, export not configured")
    for secret in (os.environ.get("EVALOPS_OPERATOR_TOKEN"), os.environ.get("EVALOPS_DATABASE_URL")):
        if secret and any(secret in path.read_text() for path in out.glob("telemetry-*.json")):
            problems.append(("artifact", "secret in telemetry summary"))
    if problems:
        print(problems)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["setup", "gate", "telemetry"])
    parser.add_argument("name", nargs="?", choices=sorted(CANDIDATES))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--expect", type=int)
    args = parser.parse_args()
    if args.action == "setup":
        setup(args.out)
        return 0
    if args.action == "telemetry":
        return telemetry_smoke(args.out)
    if not args.name:
        parser.error("gate needs a candidate name")
    return gate(args.name, args.out, args.expect)


if __name__ == "__main__":
    sys.exit(main())
