"""Lightweight documentation consistency check. Fast, no database, no network, no hardcoded counts or statuses.

Invariants (derived from the files themselves):
1. Every status in the TASK_PLAN table is an allowed status.
2. Statuses stated in prose (TASK_PLAN intro, handoff.md) agree with the table.
3. A DONE task has acceptance evidence in worklog.md and all its dependencies are DONE.
4. README.md contains no absolute local paths and does not feature the study reference repository.
5. Relative Markdown links in the product and process documents resolve to existing files.

    python scripts/check_docs.py [repo_root]        exit 0 consistent, 1 inconsistent
"""

import re
import sys
from pathlib import Path

ALLOWED = {"PROPOSED", "NOT_STARTED", "READY", "IN_PROGRESS", "BLOCKED", "WAITING_CONFIRMATION", "DONE"}
STATUS = "|".join(sorted(ALLOWED, key=len, reverse=True))
ROW = re.compile(r"^\| (T\d\d) \|(.*)\| (\w+) \|\s*$")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FORBIDDEN_README = [r"/Users/", r"/private/", r"/home/\w+", r"[A-Za-z]:\\\\", r"ai-evalops", r"abhishekharis"]


def read(root: Path, name: str) -> str:
    path = root / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def task_table(plan: str) -> dict[str, dict]:
    tasks = {}
    for line in plan.splitlines():
        match = ROW.match(line)
        if match:
            tasks[match[1]] = {"status": match[3], "deps": re.findall(r"T\d\d", line.split("|")[4]) if line.count("|") > 6 else []}
    return tasks


def expand(first: str, last: str) -> list[str]:
    return [f"T{n:02d}" for n in range(int(first[1:]), int(last[1:]) + 1)]


def stated_statuses(text: str) -> list[tuple[str, str]]:
    """(task, status) pairs asserted in prose: 'T04 is DONE', 'T00 to T03 DONE', 'T02–T14 remain X', 'T05 onward X'."""
    found = []
    for task, status in re.findall(rf"\b(T\d\d)\b\**\s+(?:is\s+)?\**({STATUS})\b", text):
        found.append((task, status))
    for first, last, status in re.findall(rf"\b(T\d\d)\s*(?:to|–|-)\s*(T\d\d)\b\**\s+(?:remain\s+|are\s+)?\**({STATUS})\b", text):
        found += [(task, status) for task in expand(first, last)]
    for first, status in re.findall(rf"\b(T\d\d) onward\b\**\s+\**({STATUS})\b", text):
        found += [(f"T{n:02d}", status) for n in range(int(first[1:]), 15)]
    return found


def check(root: Path) -> list[str]:
    problems = []
    plan = read(root, "docs/TASK_PLAN.md")
    tasks = task_table(plan)
    if not tasks:
        return ["docs/TASK_PLAN.md: no task table found"]
    for task, info in tasks.items():
        if info["status"] not in ALLOWED:
            problems.append(f"TASK_PLAN: {task} has unknown status {info['status']}")
    intro = plan.split("| Task ID", 1)[0]
    for source, text in (("TASK_PLAN intro", intro), ("handoff.md", read(root, "handoff.md"))):
        for task, status in stated_statuses(text):
            if task in tasks and tasks[task]["status"] != status:
                problems.append(f"{source} says {task} is {status} but the TASK_PLAN table says {tasks[task]['status']}")
    worklog = read(root, "worklog.md")
    for task, info in tasks.items():
        if info["status"] != "DONE":
            continue
        if not any(task in line and re.search("accept", line, re.I) for line in worklog.splitlines()):
            problems.append(f"{task} is DONE but worklog.md has no acceptance entry for it")
        for dep in info["deps"]:
            if dep in tasks and tasks[dep]["status"] != "DONE":
                problems.append(f"{task} is DONE but its dependency {dep} is {tasks[dep]['status']}")
    readme = read(root, "README.md")
    for pattern in FORBIDDEN_README:
        if re.search(pattern, readme):
            problems.append(f"README.md matches forbidden pattern {pattern} (local paths and the study reference stay out of the product page)")
    documents = [root / n for n in ("README.md", "AGENTS.md", "CLAUDE.md", "handoff.md")] + sorted((root / "docs").rglob("*.md"))
    for path in documents:
        if not path.exists():
            continue
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            if not (path.parent / target.split("#")[0]).resolve().exists():
                problems.append(f"{path.relative_to(root)}: broken link {target}")
    return problems


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    problems = check(root)
    for problem in problems:
        print(f"INCONSISTENT: {problem}")
    print("documentation consistent" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
