# Handoff

- **Checkpoint** — T00, T01, T02 DONE. **T03 WAITING_CONFIRMATION** on `feat/t03-regression-quality-gates-ci` (not merged). T04–T14 NOT_STARTED and need their own authorization.
- **Implemented** — Append-only baseline approvals, pure compatibility and case-level comparison, versioned JSON gate policies and reducer, replayable gate reports, CLI exit codes 0/10/20/30, thin HTML view, ruff, coverage, and GitHub Actions CI, Security and Evaluation-gate workflows ([CI/CD design](docs/designs/ci_cd_design.md), ADR-11).
- **Evidence** — Local 231 passed, 0 skipped on PostgreSQL 16.15. GitHub Actions executed and passed on `429572a` (CI 47747398529, Security 47747398581, Evaluation gate 47747398630). [Acceptance](docs/testing/acceptance_criteria.md#t03-execution-evidence) · [Review](docs/testing/t03_technical_review.md)
- **Environment** — Compose PostgreSQL pinned `postgres:16.15-alpine@sha256:7218…` (ADR-10). `.env` from `scripts/gen_env.py`. Never `docker compose down -v`. Uncommitted-work rules are in AGENTS.md.
- **User actions open** — GitHub default branch is still `feat/t01-dataset-evaluation` (Settings > Branches > Default branch > `main`). Branch protection needs GitHub Pro or a public repo, so it is not enabled.
- **Known limits** — Mock evidence only, so `release_eligible` is always false. Release-policy `approved_by` is self-declared. One repeat for gates. Internal review only. No exactly-once claim for real providers.
- **Next action** — User review of T03. Do not start T04 without authorization.
