# Handoff

- **Checkpoint** — T00 and T01 DONE. **T02 WAITING_CONFIRMATION** on `feat/t02-mock-runner-budget` (not merged). T03–T14 NOT_STARTED and need their own authorization.
- **Implemented** — Immutable experiment manifest, scripted mock target, PostgreSQL job queue with fenced leases and one worker, budget ledger in integer micro-USD, evidence report API, DB-level guards. Reuses the T01 evaluator.
- **Evidence** — 147 passed on a new PostgreSQL 16.15 (Docker) database: 74 T01 and 73 T02, 0 failed, 0 skipped. Internal review fixed two Major findings. [Acceptance](docs/testing/acceptance_criteria.md#t02-execution-evidence) · [Review](docs/testing/t02_technical_review.md)
- **Environment** — Docker Compose PostgreSQL (`docker compose up -d postgres`, port 127.0.0.1:55433, volume `evalops_pgdata`), secrets in ignored `.env` from `scripts/gen_env.py`. The old native cluster data directory under the temporary directory was not touched. Never `docker compose down -v`.
- **Known limits** — Mock receipt dedupe is an assumption about the mock only. No exactly-once claim for real providers. `COMPLETE` does not mean holds are reconciled (see `unreconciled_holds`). Mock prices synthetic. Image is PostgreSQL 16.15, the 16.9 pull stalled. `main` is accepted T01. The GitHub default branch still points at the T01 feature branch until the user changes it.
- **Next action** — User review of T02. Do not start T03 without authorization. Cost: simulated only, USD 0 actual.
