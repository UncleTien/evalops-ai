# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

[AGENTS.md](AGENTS.md) is the authoritative process document (written in Vietnamese). Read it first. Key points are summarized here; docs and commit/worklog conventions follow it.

## Project state and process

EvalOps AI is a solo LLM evaluation / observability / release-reliability project that is **doc-driven and task-gated**. T01 (dataset registry plus deterministic evaluation API) is DONE. T02 (mock runner, job queue, budget ledger) is implemented and awaits user acceptance. T03–T14 are NOT_STARTED and each needs its own explicit user authorization.

- When resuming, read [handoff.md](handoff.md) (current state), [docs/TASK_PLAN.md](docs/TASK_PLAN.md), the latest [worklog.md](worklog.md) entry (append-only; fix history with correction entries), [docs/DECISIONS.md](docs/DECISIONS.md), then `docs/requirements/task-XX.md` and `docs/designs/task-XX.md` for the active task. Report any mismatch between files, Git and docs before continuing.
- Finishing a task means updating docs (handoff, worklog, task status, ADR/BRD/design/README as relevant), setting `WAITING_CONFIRMATION`, and stopping. Only the user marks DONE. Never claim Human Review, benchmarks or tests that were not actually run.
- Requires explicit approval: paid API calls (state estimate and worst case first), stack or architecture changes (write an ADR), official dataset freeze, baseline promotion, deploy, destructive actions, starting the next task.
- The reference project (abhishekharis/ai-evalops) is studied for principles only. Do not copy its source, UI, schema, data or tests.
- Git: branch `feat/tXX-description` from synced `main`, Conventional Commits in English, no force-push or history rewrite, remote stays Private. Inspect staged content for secrets before committing. `main` holds only accepted milestones.

## Commands

Python 3.13, uv and Docker (Compose v2) are required.

```sh
uv sync --locked --no-install-project            # install into .venv
.venv/bin/python scripts/gen_env.py              # one-time: writes an ignored .env with random secrets
docker compose up -d postgres                    # PostgreSQL 16.15 (digest-pinned) on 127.0.0.1:55433, named volume evalops_pgdata
set -a; . ./.env; set +a                         # EVALOPS_DATABASE_URL, EVALOPS_OPERATOR_TOKEN (>=32 chars)
.venv/bin/python -m alembic upgrade head         # head is 0002_t02
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
.venv/bin/python -m evalops.worker               # the single background worker

.venv/bin/python -m pytest -m 'not postgres' -q  # no database needed
export EVALOPS_TEST_DATABASE_URL=$(.venv/bin/python scripts/new_test_db.py)   # fresh empty evalops_test_* DB for the T01 suite
.venv/bin/python -m pytest -q                    # full suite. T02 tests create and drop their own evalops_test_t02_* databases
.venv/bin/python -m pytest tests/test_t02_runner.py::test_name -q   # single test
```

Never run `docker compose down -v`: it deletes the dev data volume. The postgres-marked T01 tests need a **fresh, empty database whose name starts with `evalops_test`**, and a new one for each full run. No lint or formatter is configured.

## Architecture (T01 and T02)

The `evalops/` package layers upward. T01 modules:

- [datasets.py](evalops/datasets.py) is side-effect-free. It holds the Pydantic contracts (`Contract` is `extra="forbid"` and strict), JSON/JSONL/CSV import parsing, and the case schemas for the two task types (`qa` and `extraction`). It builds manifests, canonicalized with RFC 8785 and hashed with SHA-256 (`rfc8785-sha256-v1`). Extraction cases carry inline JSON Schema (Draft 2020-12), checked with `jsonschema`. Hard limits are 500 rows, 1,000,000 bytes, depth 32 and 16,000 characters per text.
- [database.py](evalops/database.py) has `Settings` (loaded from env) and the SQLAlchemy models. [migrations/versions/0001_t01.py](migrations/versions/0001_t01.py) is the only migration. It enforces freeze immutability at the DB boundary as well as in the application.
- [evaluation.py](evalops/evaluation.py) scores already-captured outputs. It never runs a target. Metrics: `exact-match`, `normalized-exact-match` (QA) and `schema-validity`, `field-accuracy` (extraction). Statuses are PASS/FAIL/MISSING/TARGET_ERROR/EVALUATOR_ERROR/N/A. It returns per-case results plus coverage and a macro mean.
- [api.py](evalops/api.py) is a FastAPI app factory (`create_app`) under `/v1` with Bearer operator-token auth and a body-size-bounded route class. Datasets are imported as drafts (preview or commit), then frozen. Freezing takes an `expected_checksum`. A mismatch returns 409 and a retry with the same checksum is idempotent. Evaluation accepts only frozen versions of the engine-verification suite. Error handlers return structured `code` plus issue location.

T02 modules (mock execution, keyless, USD 0 actual cost):

- [execution.py](evalops/execution.py) models: immutable `Experiment` manifest, `Job` (state, fence, lease), `WorkItem`, `Attempt`, `BudgetAccount`, `BudgetEvent` ledger, `MockProviderReceipt`. [migrations/versions/0002_t02.py](migrations/versions/0002_t02.py) adds triggers for state transitions, immutability, append-only history and "account changes only through ledger events", plus a CHECK against oversubscription.
- [budget.py](evalops/budget.py) integer micro-USD pricing and ledger operations (`reserve`, `settle`, `release`, `hold`, `resolve_hold`). Unknown or ambiguous cost is held at the full reservation, never zero.
- [targets.py](evalops/targets.py) target contract and the deterministic `ScriptedMock` (no network). [experiments.py](evalops/experiments.py) builds manifests, creates experiments idempotently, cancels and builds the evidence report. [worker.py](evalops/worker.py) claims jobs with fenced leases, reserves budget with the dispatch intent, settles atomically and recovers only provably unsent work. Lock order is job, then work item or attempt, then budget account.
- The runner reuses the T01 `evaluate` and `aggregate`. Do not add a second scoring path. Mock outputs are `mock-simulated` evidence, never model quality.

Distinguish the **Engine Verification Suite** (original fixtures in `tests/fixtures`, with an oracle used to verify the engine) from **EvalBench** (official model-quality benchmark, not yet created). Never present oracle results as model quality.

The larger planned design (worker with DB queue and fenced leases, budget reservations, mock and HTTP and model target adapters, Langfuse export, baseline approval and JSON gates) lives in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Most of it is PROPOSED and unimplemented. Check [docs/DECISIONS.md](docs/DECISIONS.md) for what is APPROVED before treating it as fixed.
