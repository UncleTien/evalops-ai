# Handoff

- **Checkpoint** — T00 DONE, explicitly accepted in the T01 authorization. **T01 WAITING_CONFIRMATION** after pre-acceptance audit. T02–T14 NOT_STARTED.
- **Implemented** — Local Git, uv environment, PostgreSQL dataset registry, atomic JSON/JSONL/CSV import, version/freeze protections, scoring API and original Engine Verification Suite.
- **Evidence** — 74 passed on a new real PostgreSQL 16.9 test database with Python 3.13.11. Dev migration remains `0001_t01 (head)`. Internal technical review corrected decimal schema validation, malformed stored-manifest handling and excess history loading. [Audit](docs/testing/t01_pre_acceptance_audit.md) · [Acceptance](docs/testing/acceptance_criteria.md#t01-execution-evidence)
- **Local state** — Socket-only local PostgreSQL, port 55432, database `evalops_dev`; cluster runtime under temporary local storage. Check the current local path from the session report. GitHub repository verified Private. Initial snapshot workflow uses `feat/t01-dataset-evaluation`, with `main` reserved for acceptance. Verify current local SHA and remote refs with Git at session start.
- **Known limits** — Private operator and bounded fixture imports, inline schemas, no separate serialized-manifest cap. DDL-capable database roles remain trusted. Official EvalBench and live provider approvals are separate. Paid inference USD 0.
- **Next action** — Await T01 acceptance. T02 requires its own authorization. [Git workflow](AGENTS.md#git-và-github) · [Task Plan](docs/TASK_PLAN.md)
