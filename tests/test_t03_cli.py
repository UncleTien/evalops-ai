"""The real CLI, against a real database, in subprocesses: exit codes 0/10/20/30 and the CI harness script."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.postgres
ROOT = Path(__file__).resolve().parents[1]


def run(env_url, *args, script=None):
    environment = {**os.environ, "EVALOPS_DATABASE_URL": env_url, "EVALOPS_OPERATOR_TOKEN": "cli-test-token-with-at-least-32-chars!!"}
    command = [sys.executable, str(ROOT / script), *args] if script else [sys.executable, "-m", "evalops.cli", *args]
    done = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, timeout=600)
    return done


@pytest.fixture(scope="module")
def cli_env(fresh_database_url):
    from alembic import command
    from alembic.config import Config
    old = os.environ.get("EVALOPS_DATABASE_URL")
    os.environ["EVALOPS_DATABASE_URL"] = fresh_database_url
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    yield fresh_database_url
    if old is None:
        os.environ.pop("EVALOPS_DATABASE_URL", None)
    else:
        os.environ["EVALOPS_DATABASE_URL"] = old


def test_ci_harness_proves_pass_fail_and_inconclusive_with_real_exit_codes(cli_env, tmp_path):
    out = tmp_path / "evidence"
    assert run(cli_env, "setup", "--out", str(out), script="scripts/ci_release_gate.py").returncode == 0
    gate = lambda name, *extra: run(cli_env, "gate", name, "--out", str(out), *extra, script="scripts/ci_release_gate.py")
    passed = gate("pass")
    assert passed.returncode == 0, passed.stdout + passed.stderr  # only PASS is a successful release gate
    assert gate("critical-regression").returncode == 10
    assert gate("missing-required-evidence").returncode == 20
    assert gate("critical-regression", "--expect", "10").returncode == 0
    assert gate("critical-regression", "--expect", "0").returncode == 1  # the harness itself fails on a wrong expectation
    reports = {n: json.loads((out / f"gate-{n}.json").read_text()) for n in ("pass", "critical-regression", "missing-required-evidence")}
    assert [r["verdict"] for r in reports.values()] == ["PASS", "FAIL", "INCONCLUSIVE"]
    assert reports["critical-regression"]["comparison"]["metrics"]["exact-match"]["critical"]["regressed"] == ["qa-a"]
    assert reports["pass"]["baseline"]["purpose"] == "test-fixture-setup" and reports["pass"]["release_eligible"] is False
    html = (out / "gate-critical-regression.html").read_text()
    assert "Gate verdict: FAIL" in html and "<td>qa-a</td>" in html
    # JSON and HTML agree on every rule outcome
    for rule in reports["critical-regression"]["rules"]:
        assert f"<td>{rule['rule_id']}</td>" in html
    for path in out.glob("replay-*.json"):
        assert json.loads(path.read_text())["identical"] is True


def test_cli_error_exit_codes(cli_env, tmp_path):
    for args in (["gate", "evaluate"], ["bogus"], []):
        assert run(cli_env, *args).returncode == 30
    bad = tmp_path / "policy.json"
    bad.write_text(json.dumps({"policy_key": "x", "version": 1, "kind": "fixture", "description": "d", "required_metrics": ["exact-match"], "rules": []}))
    done = run(cli_env, "policy", "register", "--file", str(bad))
    assert done.returncode == 30 and json.loads(done.stdout)["error"]["code"] == "invalid_policy"
    done = run(cli_env, "policy", "register", "--file", str(tmp_path / "missing.json"))
    assert done.returncode == 30 and json.loads(done.stdout)["error"]["code"] == "unreadable_json_file"
    unset = subprocess.run([sys.executable, "-m", "evalops.cli", "gate", "replay", "--report", "x"], cwd=ROOT,
                           env={k: v for k, v in os.environ.items() if not k.startswith("EVALOPS_")}, capture_output=True, text=True)
    assert unset.returncode == 30 and json.loads(unset.stdout)["error"]["code"] == "invalid_environment"
    done = run(cli_env, "baseline", "approve", "--scope", "s", "--experiment", "00000000-0000-0000-0000-000000000000",
               "--actor", "a", "--reason", "reason", "--purpose", "test-fixture-setup", "--confirm", "nope")
    assert done.returncode == 30 and json.loads(done.stdout)["error"]["code"] == "confirmation_required"
    done = run(cli_env, "gate", "evaluate", "--scope", "none", "--candidate", "00000000-0000-0000-0000-000000000000",
               "--policy-key", "ci-fixture", "--policy-version", "1")
    assert done.returncode == 30 and json.loads(done.stdout)["error"]["code"] == "experiment_not_found"  # a typo is an error, not INCONCLUSIVE
    done = run(cli_env, "gate", "evaluate", "--scope", "none", "--candidate", "00000000-0000-0000-0000-000000000000",
               "--policy-key", "ci-fixture", "--policy-version", "99")
    assert done.returncode == 30 and json.loads(done.stdout)["error"]["code"] == "policy_not_found"
