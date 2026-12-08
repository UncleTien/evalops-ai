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


def main() -> None:
    url = subprocess.run([PYTHON, "scripts/new_test_db.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    # A keyless environment: nothing configured for providers, telemetry destinations or HTTP targets.
    environment = {k: v for k, v in os.environ.items()
                   if not k.startswith(("EVALOPS_LLM_", "EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_", "EVALOPS_HTTP_TARGET_"))}
    environment.update(EVALOPS_DATABASE_URL=url, EVALOPS_OPERATOR_TOKEN=OWNER, EVALOPS_REVIEWER_TOKEN=REVIEWER,
                       EVALOPS_REVIEWER_NAME="alex")
    Path(ROOT / "web" / "test-results").mkdir(exist_ok=True)
    (ROOT / "web" / "test-results" / "database-url").write_text(url)
    subprocess.run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=environment, check=True, capture_output=True)
    worker = subprocess.Popen([PYTHON, "-m", "evalops.worker"], cwd=ROOT, env=environment)
    api = subprocess.Popen([PYTHON, "-m", "uvicorn", "evalops.api:create_app", "--factory", "--host", "127.0.0.1",
                            "--port", os.environ.get("E2E_PORT", "8765"), "--log-level", "warning"], cwd=ROOT, env=environment)

    def stop(*_) -> None:
        for process in (api, worker):
            process.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    api.wait()
    worker.terminate()


if __name__ == "__main__":
    main()
