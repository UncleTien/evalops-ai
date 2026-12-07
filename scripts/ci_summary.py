"""Summarize junit and coverage XML. Fails when anything failed, errored or was skipped: required tests must run.

Writes summary.json and a Markdown summary (also appended to $GITHUB_STEP_SUMMARY when set)."""
import json
import os
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - our own pytest and coverage output, not untrusted input
from pathlib import Path

out = Path(sys.argv[1])
junit = ET.parse(out / "junit.xml").getroot()  # noqa: S314
suite = junit if junit.tag == "testsuite" else junit.find("testsuite")
total = int(suite.get("tests"))
failed, errors, skipped = int(suite.get("failures")), int(suite.get("errors")), int(suite.get("skipped"))
data = {
    "tests": total, "passed": total - failed - errors - skipped, "failed": failed, "errors": errors, "skipped": skipped,
    "duration_seconds": float(suite.get("time")), "postgresql": os.environ.get("PG_VERSION", "unknown"),
    "migration_head": os.environ.get("ALEMBIC_HEAD", "unknown"),
}
coverage = out / "coverage.xml"
if coverage.exists():
    data["line_coverage_percent"] = round(float(ET.parse(coverage).getroot()  # noqa: S314
        .get("line-rate")) * 100, 1)
(out / "summary.json").write_text(json.dumps(data, indent=2) + "\n")
lines = ["## Test report", "", "| metric | value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in data.items()]
text = "\n".join(lines) + "\n"
(out / "summary.md").write_text(text)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as handle:
        handle.write(text)
print(text)
sys.exit(1 if failed or errors or skipped or not total else 0)
