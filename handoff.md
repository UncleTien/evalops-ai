# Handoff

- **Checkpoint** — T00 to T03 DONE. **T04 DONE** and **P0-A ACCEPTED**. **T05 DONE**. T06 BLOCKED (PENDING_USER_ACTION). T07 WAITING_CONFIRMATION. T08 BLOCKED. T09 WAITING_CONFIRMATION. T10 BLOCKED. T11 BLOCKED. T12 BLOCKED, T13 BLOCKED, T14 BLOCKED. All on `feat/t12-functional-workspace` (local, not pushed). Overall: **PARTIALLY COMPLETE, external verification blocked**.
- **Evidence** — Code `6a22f02`: 701 tests, 25 browser tests, Ruff, mypy, audits, keyless, fresh clone with an empty database. Gitleaks 8.24.3 offline: 0 findings. [Final acceptance report](docs/testing/final_acceptance_report.md) · [Project audit](docs/delivery/final_project_audit.md). No actual inference. GitHub Actions not run for this branch.
- **User action open** — Review the workspace (UAT). Decide: pilot approval; ADR-07 methods; ADR-18 erasure semantics; ADR-19 pairwise method, rubric, thresholds and reviewers; feedback data policy; push permission. Keep keys local.
- **Local environment** — The development database is still at `0012_t10_receipt` and was not touched. Back it up, then run `alembic upgrade head` before using this branch on it. `.env` was not changed; a second reviewer needs `EVALOPS_ADDITIONAL_REVIEWERS`.
- **Rules** — Manual merge gate in AGENTS.md. No GitHub branch protection (Free plan). Repository Private, default branch `main`.
- **Next action** — Wait for the owner. No live inference, push, merge, dataset freeze or deployment without written authorization.
