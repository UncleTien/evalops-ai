# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

[AGENTS.md](AGENTS.md) is the authoritative process document (written in Vietnamese). Read it first. Key points are summarized here; docs and commit/worklog conventions follow it.

## Project state and process

EvalOps AI is a solo LLM evaluation / observability / release-reliability project that is **doc-driven and task-gated**. Only T01 (dataset registry plus deterministic evaluation API) has code. T02–T14 are NOT_STARTED and each needs its own explicit user authorization.

- When resuming, read [handoff.md](handoff.md) (current state), [docs/TASK_PLAN.md](docs/TASK_PLAN.md), the latest [worklog.md](worklog.md) entry (append-only; fix history with correction entries), [docs/DECISIONS.md](docs/DECISIONS.md), then `docs/requirements/task-XX.md` and `docs/designs/task-XX.md` for the active task. Report any mismatch between files, Git and docs before continuing.
- Finishing a task means updating docs (handoff, worklog, task status, ADR/BRD/design/README as relevant), setting `WAITING_CONFIRMATION`, and stopping. Only the user marks DONE. Never claim Human Review, benchmarks or tests that were not actually run.
- Requires explicit approval: paid API calls (state estimate and worst case first), stack or architecture changes (write an ADR), official dataset freeze, baseline promotion, deploy, destructive actions, starting the next task.
- The reference project (abhishekharis/ai-evalops) is studied for principles only. Do not copy its source, UI, schema, data or tests.
- Git: branch `feat/tXX-description` from synced `main`, Conventional Commits in English, no force-push or history rewrite, remote stays Private. Inspect staged content for secrets before committing. `main` holds only accepted milestones.

## Commands

Python 3.13 and uv are required, along with a local PostgreSQL.

```sh
uv sync --locked --no-install-project            # install into .venv
set -a; . ./.env; set +a                         # needs EVALOPS_DATABASE_URL, EVALOPS_OPERATOR_TOKEN (>=32 chars)
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000

.venv/bin/python -m pytest -m 'not postgres' -q  # no database needed
EVALOPS_TEST_DATABASE_URL=postgresql+psycopg:///evalops_test_xxx .venv/bin/python -m pytest -q
.venv/bin/python -m pytest tests/test_evaluation.py::test_name -q   # single test
```

The postgres-marked tests need a **fresh, empty database whose name starts with `evalops_test`**. The module fixture asserts this, then runs migrations including a downgrade. Create a new database for each full run. No lint or formatter is configured.

## Architecture (as implemented in T01)

The `evalops/` package has four modules that layer upward:

- [datasets.py](evalops/datasets.py) is side-effect-free. It holds the Pydantic contracts (`Contract` is `extra="forbid"` and strict), JSON/JSONL/CSV import parsing, and the case schemas for the two task types (`qa` and `extraction`). It builds manifests, canonicalized with RFC 8785 and hashed with SHA-256 (`rfc8785-sha256-v1`). Extraction cases carry inline JSON Schema (Draft 2020-12), checked with `jsonschema`. Hard limits are 500 rows, 1,000,000 bytes, depth 32 and 16,000 characters per text.
- [database.py](evalops/database.py) has `Settings` (loaded from env) and the SQLAlchemy models. [migrations/versions/0001_t01.py](migrations/versions/0001_t01.py) is the only migration. It enforces freeze immutability at the DB boundary as well as in the application.
- [evaluation.py](evalops/evaluation.py) scores already-captured outputs. It never runs a target. Metrics: `exact-match`, `normalized-exact-match` (QA) and `schema-validity`, `field-accuracy` (extraction). Statuses are PASS/FAIL/MISSING/TARGET_ERROR/EVALUATOR_ERROR/N/A. It returns per-case results plus coverage and a macro mean.
- [api.py](evalops/api.py) is a FastAPI app factory (`create_app`) under `/v1` with Bearer operator-token auth and a body-size-bounded route class. Datasets are imported as drafts (preview or commit), then frozen. Freezing takes an `expected_checksum`. A mismatch returns 409 and a retry with the same checksum is idempotent. Evaluation accepts only frozen versions of the engine-verification suite. Error handlers return structured `code` plus issue location.

Distinguish the **Engine Verification Suite** (original fixtures in `tests/fixtures`, with an oracle used to verify the engine) from **EvalBench** (official model-quality benchmark, not yet created). Never present oracle results as model quality.

The larger planned design (worker with DB queue and fenced leases, budget reservations, mock and HTTP and model target adapters, Langfuse export, baseline approval and JSON gates) lives in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Most of it is PROPOSED and unimplemented. Check [docs/DECISIONS.md](docs/DECISIONS.md) for what is APPROVED before treating it as fixed.
