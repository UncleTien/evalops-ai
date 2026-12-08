"""Keyless demo: PASS, FAIL and INCONCLUSIVE release gates through the real CLI, on a new throw-away database.

    python scripts/demo.py                 run the three gates and print the verdicts
    python scripts/demo.py --serve         then start the API, the worker and the web workspace to browse the evidence

Needs the local PostgreSQL settings (EVALOPS_DATABASE_URL) in the environment. No model, no key, no external request.
Everything here is mock evidence. It shows how the machinery behaves and says nothing about any model.
"""

import argparse
import os
import secrets
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("EVALOPS_LLM_", "EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_", "EVALOPS_HTTP_TARGET_")


def run(args: list[str], env: dict, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, **kw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="artifacts/demo")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not os.environ.get("EVALOPS_DATABASE_URL"):
        print("Set EVALOPS_DATABASE_URL first (see the README: `set -a; . ./.env; set +a`).")
        return 30
    base = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE)}
    url = run(["scripts/new_test_db.py"], base, capture_output=True, text=True, check=True).stdout.strip()
    env = base | {"EVALOPS_DATABASE_URL": url, "EVALOPS_OPERATOR_TOKEN": secrets.token_urlsafe(40),
                  "EVALOPS_REVIEWER_TOKEN": secrets.token_urlsafe(40)}
    out = ROOT / args.out / url.rsplit("_", 1)[-1]
    run(["-m", "alembic", "upgrade", "head"], env, check=True, capture_output=True)
    gate = ["scripts/ci_release_gate.py"]
    run([*gate, "setup", "--out", str(out)], env, check=True)
    results = {}
    for name, expected in (("pass", 0), ("critical-regression", 10), ("missing-required-evidence", 20)):
        results[name] = run([*gate, "gate", name, "--out", str(out), "--expect", str(expected)], env).returncode
    run([*gate, "telemetry", "--out", str(out)], env, check=True)
    ok = all(code == 0 for code in results.values())
    print("\nDemo " + ("reproduced PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20)." if ok else f"FAILED: {results}"))
    print(f"Reports (JSON and HTML): {out}")
    if not ok:
        return 1
    if not args.serve:
        return 0
    if not (ROOT / "web" / "dist" / "index.html").exists():
        print("Build the interface first: cd web && npm ci && npm run build")
        return 30
    print(f"\nOpen http://127.0.0.1:{args.port}/ and sign in with one of these one-time local tokens:")
    print(f"  owner    {env['EVALOPS_OPERATOR_TOKEN']}\n  reviewer {env['EVALOPS_REVIEWER_TOKEN']}\nStop with Ctrl+C.")
    worker = subprocess.Popen([sys.executable, "-m", "evalops.worker"], cwd=ROOT, env=env)
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "evalops.api:create_app", "--factory", "--host", "127.0.0.1",
                            "--port", str(args.port), "--log-level", "warning"], cwd=ROOT, env=env)
    try:
        api.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for process in (api, worker):
            process.send_signal(signal.SIGTERM)
    return 0


if __name__ == "__main__":
    sys.exit(main())
