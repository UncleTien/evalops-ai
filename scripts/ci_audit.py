"""Run pip-audit on all locked dependencies (runtime and dev tooling) and classify the outcome honestly.

CLEAN: scanner ran and found nothing. VULNERABLE: confirmed advisories (fails). SCANNER_ERROR: no result (fails,
and is never reported as clean)."""
import json
import subprocess
import sys
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
requirements = out / "requirements.lock.txt"
exported = subprocess.run(["uv", "export", "--frozen", "--no-hashes", "--no-emit-project"],
                          capture_output=True, text=True)
if exported.returncode:
    print("SCANNER_ERROR: could not export the lockfile")
    sys.exit(2)
requirements.write_text(exported.stdout)
done = subprocess.run(["uv", "run", "pip-audit", "-r", str(requirements), "--no-deps", "--disable-pip", "-f", "json",
                       "-o", str(out / "pip-audit.json")], capture_output=True, text=True)
try:
    report = json.loads((out / "pip-audit.json").read_text())
except (OSError, ValueError):
    print(f"SCANNER_ERROR: no parsable report (exit {done.returncode}) {done.stderr[-300:]}")
    sys.exit(2)
vulnerable = [d for d in report.get("dependencies", []) if d.get("vulns")]
skipped = [d for d in report.get("dependencies", []) if "skip_reason" in d]
print(f"audited {len(report.get('dependencies', []))} packages, {len(skipped)} skipped, {len(vulnerable)} vulnerable")
for dep in vulnerable:
    print(f"VULNERABLE {dep['name']} {dep['version']}: {[v['id'] for v in dep['vulns']]}")
if vulnerable:
    sys.exit(1)
if skipped:
    print(f"SCANNER_ERROR: {len(skipped)} packages were not audited: {[d['name'] for d in skipped]}")
    sys.exit(2)
if done.returncode:
    print(f"SCANNER_ERROR: pip-audit exit {done.returncode} without findings")
    sys.exit(2)
print("CLEAN: no known vulnerabilities in the audited packages")
