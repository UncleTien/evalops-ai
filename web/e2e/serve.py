"""Start a throw-away API and worker for the browser tests: fresh database, local tokens, no external traffic.

Needs EVALOPS_DATABASE_URL of the local PostgreSQL in the environment. Only a new `evalops_test_*` database is used.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
OWNER = "e2e-owner-token-local-only-0000000000"
REVIEWER = "e2e-reviewer-token-local-only-00000000"
SECOND_REVIEWER = "e2e-second-reviewer-token-local-only-0"


def main() -> None:
    url = subprocess.run([PYTHON, "scripts/new_test_db.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    # A keyless environment: nothing configured for providers, telemetry destinations or HTTP targets.
    environment = {k: v for k, v in os.environ.items()
                   if not k.startswith(("EVALOPS_LLM_", "EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_", "EVALOPS_HTTP_TARGET_"))}
    environment.update(EVALOPS_DATABASE_URL=url, EVALOPS_OPERATOR_TOKEN=OWNER, EVALOPS_REVIEWER_TOKEN=REVIEWER,
                       EVALOPS_REVIEWER_NAME="alex", EVALOPS_ADDITIONAL_REVIEWERS=f"sam={SECOND_REVIEWER}")
    # Loopback fixtures for both external target kinds. Budget approval is forced on so the whole path is exercised.
    fixture = "http://127.0.0.1:8766"
    environment.update(
        EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK="1", EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS=f"{fixture}/app/v1,{fixture}/app/v2,http://127.0.0.1:8767/answer",
        EVALOPS_LLM_ALLOW_LOOPBACK="1", EVALOPS_LLM_APPROVED_ENDPOINTS=f"{fixture}/chat/completions",
        EVALOPS_LLM_APPROVED_MODELS="fixture/model-a,fixture/model-b",
        EVALOPS_LLM_API_KEY_FIXTURE="e2e-fixture-credential-not-real", EVALOPS_REQUIRE_BUDGET_APPROVAL="1")
    Path(ROOT / "web" / "test-results").mkdir(exist_ok=True)
    (ROOT / "web" / "test-results" / "database-url").write_text(url)
    subprocess.run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=environment, check=True, capture_output=True)
    stand_ins = subprocess.Popen([PYTHON, "web/e2e/fixture.py"], cwd=ROOT, env=environment)
    stages = ROOT / "web" / "test-results" / "rag-stages.jsonl"
    stages.unlink(missing_ok=True)
    rag = subprocess.Popen([PYTHON, "-m", "examples.rag_reference.app", "--port", "8767", "--log", str(stages)],
                           cwd=ROOT, env=environment, stdout=subprocess.DEVNULL)
    worker = subprocess.Popen([PYTHON, "-m", "evalops.worker"], cwd=ROOT, env=environment)
    api = subprocess.Popen([PYTHON, "-m", "uvicorn", "evalops.api:create_app", "--factory", "--host", "127.0.0.1",
                            "--port", os.environ.get("E2E_PORT", "8765"), "--log-level", "warning"], cwd=ROOT, env=environment)

    def stop(*_) -> None:
        for process in (api, worker, stand_ins, rag):
            process.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    api.wait()
    worker.terminate()
    stand_ins.terminate()
    rag.terminate()


if __name__ == "__main__":
    main()
