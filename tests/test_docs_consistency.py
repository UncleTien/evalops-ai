"""The documentation checker: it passes on the repository and fails on each invariant it claims to protect."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts/check_docs.py")
check_docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_docs)

PLAN = """Intro. T00 is DONE following acceptance. T01 is IN_PROGRESS. T02–T03 remain NOT_STARTED.

| Task ID | Task Name | Objective | Dependencies | Plan | Priority | Status |
|---|---|---|---|---|---|---|
| T00 | a | b | — | [x](TASK_PLAN.md) | Init | DONE |
| T01 | a | b | T00 | [x](TASK_PLAN.md) | P0 | IN_PROGRESS |
| T02 | a | b | T01 | [x](TASK_PLAN.md) | P0 | NOT_STARTED |
| T03 | a | b | T02 | [x](TASK_PLAN.md) | P0 | NOT_STARTED |
"""


def make(tmp_path, plan=PLAN, handoff="T00 DONE. **T01 IN_PROGRESS**. T02 onward NOT_STARTED.", worklog="T00 acceptance recorded.\n",
         readme="# Product\n"):
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs/TASK_PLAN.md").write_text(plan)
    (tmp_path / "handoff.md").write_text(handoff)
    (tmp_path / "worklog.md").write_text(worklog)
    (tmp_path / "README.md").write_text(readme)
    return tmp_path


def test_the_repository_is_consistent():
    assert check_docs.check(ROOT) == []


def test_a_consistent_set_passes(tmp_path):
    assert check_docs.check(make(tmp_path)) == []


def test_table_versus_prose_and_handoff_mismatches_are_found(tmp_path):
    plan = PLAN.replace("| T01 | a | b | T00 | [x](TASK_PLAN.md) | P0 | IN_PROGRESS |", "| T01 | a | b | T00 | [x](TASK_PLAN.md) | P0 | DONE |")
    problems = check_docs.check(make(tmp_path, plan=plan, worklog="T00 accepted. T01 accepted.\n"))
    assert any("TASK_PLAN intro says T01 is IN_PROGRESS" in p for p in problems)
    assert any("handoff.md says T01 is IN_PROGRESS" in p for p in problems)


def test_done_needs_acceptance_evidence_and_done_dependencies(tmp_path):
    plan = PLAN.replace("| T02 | a | b | T01 | [x](TASK_PLAN.md) | P0 | NOT_STARTED |", "| T02 | a | b | T01 | [x](TASK_PLAN.md) | P0 | DONE |")
    problems = check_docs.check(make(tmp_path, plan=plan, handoff="", worklog="T00 acceptance.\n"))
    assert any("T02 is DONE but worklog.md has no acceptance entry" in p for p in problems)
    assert any("T02 is DONE but its dependency T01 is IN_PROGRESS" in p for p in problems)


def test_unknown_status_is_rejected(tmp_path):
    problems = check_docs.check(make(tmp_path, plan=PLAN.replace("| T03 | a | b | T02 | [x](TASK_PLAN.md) | P0 | NOT_STARTED |",
                                                                 "| T03 | a | b | T02 | [x](TASK_PLAN.md) | P0 | FINISHED |")))
    assert any("unknown status FINISHED" in p for p in problems)


def test_readme_rules_and_broken_links(tmp_path):
    readme = "See [x](docs/missing.md) and [ok](docs/TASK_PLAN.md#top). Built in /Users/someone/project with ai-evalops.\n"
    problems = check_docs.check(make(tmp_path, readme=readme))
    assert any("broken link docs/missing.md" in p for p in problems)
    assert not any("TASK_PLAN.md#top" in p for p in problems)
    assert sum("forbidden pattern" in p for p in problems) == 2
