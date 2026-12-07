"""Static policy for the GitHub workflows. This validates configuration only. It does not prove a run succeeded."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[1] / ".github/workflows").glob("*.yml"))


def load(path):
    data = yaml.safe_load(path.read_text())
    data["on"] = data.pop(True, data.get("on"))  # YAML parses a bare `on` as boolean True
    return data


def steps(workflow):
    for job in workflow["jobs"].values():
        yield from job["steps"]


def test_the_expected_workflows_exist():
    assert {w.name for w in WORKFLOWS} == {"ci.yml", "security.yml", "evaluation-gate.yml"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_actions_are_pinned_to_commit_shas(path):
    for step in steps(load(path)):
        if "uses" in step:
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_least_privilege_and_safe_triggers(path):
    workflow = load(path)
    assert workflow["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())
    triggers = set(workflow["on"])
    assert triggers == {"push", "pull_request", "workflow_dispatch"}  # no schedule, no pull_request_target
    assert workflow["concurrency"]["cancel-in-progress"] is True
    text = path.read_text()
    assert "pull_request_target" not in text
    assert set(re.findall(r"\$\{\{\s*secrets\.(\w+)", text)) <= {"GITHUB_TOKEN"}
    for job in workflow["jobs"].values():
        assert job["timeout-minutes"] <= 20
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout"):
                assert step["with"]["persist-credentials"] is False
            if step.get("uses", "").startswith("actions/upload-artifact"):
                assert step["with"]["retention-days"] <= 7


@pytest.mark.parametrize("name", ["ci.yml", "evaluation-gate.yml"])
def test_database_is_an_ephemeral_digest_pinned_service(name):
    workflow = load(next(w for w in WORKFLOWS if w.name == name))
    for job in workflow["jobs"].values():
        service = job["services"]["postgres"]
        assert re.fullmatch(r"postgres:16\.15-alpine@sha256:[0-9a-f]{64}", service["image"])
        assert "pg_isready" in service["options"]
        assert "127.0.0.1" in job["env"]["EVALOPS_DATABASE_URL"]


def test_ci_runs_every_required_check_without_skips_or_paid_services():
    text = (WORKFLOWS[0].parent / "ci.yml").read_text()
    for needle in ("uv sync --locked", "alembic upgrade head", "alembic check", "ruff check", "uv lock --check",
                   "--junitxml", "--cov=evalops", "scripts/ci_summary.py", "wait_for_db.py", "scripts/check_docs.py"):
        assert needle in text, needle
    assert "continue-on-error" not in text and "|| true" not in text
    for path in WORKFLOWS:
        assert not re.search(r"OPENROUTER|OPENAI|ANTHROPIC|API_KEY", path.read_text(), re.I)


def test_security_workflow_has_no_long_retention_artifact_and_no_write_permission():
    text = (WORKFLOWS[0].parent / "security.yml").read_text()
    assert 'GITLEAKS_ENABLE_UPLOAD_ARTIFACT: "false"' in text and "write" not in text.replace("write-all", "")


def test_gate_workflow_runs_the_keyless_telemetry_smoke_test():
    text = (WORKFLOWS[0].parent / "evaluation-gate.yml").read_text()
    assert "ci_release_gate.py telemetry" in text and "EVALOPS_LANGFUSE" not in text and "langfuse" not in text.lower().replace("telemetry", "")


def test_gate_workflow_uses_the_real_cli_and_distinguishes_all_verdicts():
    text = (WORKFLOWS[0].parent / "evaluation-gate.yml").read_text()
    assert "ci_release_gate.py gate pass" in text and "--expect 10" in text and "--expect 20" in text
    assert "|| true" not in text and "continue-on-error" not in text
