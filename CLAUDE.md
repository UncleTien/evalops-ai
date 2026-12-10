# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

[AGENTS.md](AGENTS.md) is the authoritative process document (written in Vietnamese). Read it first. Key points are summarized here; docs and commit/worklog conventions follow it.

## Project state and process

EvalOps AI is a solo LLM evaluation / observability / release-reliability project that is **doc-driven and task-gated**. T01 to T03 are DONE (dataset registry and deterministic evaluation, mock runner with job queue and budget ledger, baseline registry with regression engine and release gates plus CI). T04 (observability) is accepted on main, with separate keyless and controlled Langfuse JP evidence. T05 (External HTTP Target) is DONE and merged. T06 (LLM gateway) is implemented keyless and BLOCKED on owner approval of a live pilot. T12–T14 (P0 delivery) are implemented keyless on their feature branch and BLOCKED on the same pilot. T07–T11 were implemented keyless under the owner's completion authorization and are not accepted (see the task plan). `main` holds only accepted milestones, so read it as the accepted state and read the feature branch for development state. See the [handoff](handoff.md) for active work and the [README](README.md) for the verified product snapshot.

- When resuming, read [handoff.md](handoff.md) (current state), [docs/TASK_PLAN.md](docs/TASK_PLAN.md), the latest [worklog.md](worklog.md) entry (append-only; fix history with correction entries), [docs/DECISIONS.md](docs/DECISIONS.md), then `docs/requirements/task-XX.md` and `docs/designs/task-XX.md` for the active task. Report any mismatch between files, Git and docs before continuing.
- Finishing a task means updating docs (handoff, worklog, task status, ADR/BRD/design/README as relevant), setting `WAITING_CONFIRMATION`, and stopping. Only the user marks DONE. Never claim Human Review, benchmarks or tests that were not actually run.
- Requires explicit approval: paid API calls (state estimate and worst case first), stack or architecture changes (write an ADR), official dataset freeze, baseline promotion, deploy, destructive actions, starting the next task.
- Use [the research index](docs/research/references.md) for sources and attribution. Reference implementations are for technical research only. Do not copy their code, UI, schema, data, or tests. Follow the README presentation guidance in AGENTS.md.
- Git: branch `feat/tXX-description` from synced `main`, Conventional Commits in English, no force-push or history rewrite, the remote is Public since 2026-12-10 (owner decision, see the worklog), so never commit secrets, personal data or unreviewed content. Inspect staged content for secrets before committing. `main` holds only accepted milestones.

## Commands

Python 3.13, uv and Docker (Compose v2) are required.

```sh
uv sync --locked --no-install-project            # install into .venv
.venv/bin/python scripts/gen_env.py              # one-time: writes an ignored .env with random secrets
docker compose up -d postgres                    # PostgreSQL 16.15 (digest-pinned) on 127.0.0.1:55433, named volume evalops_pgdata
set -a; . ./.env; set +a                         # EVALOPS_DATABASE_URL, EVALOPS_OPERATOR_TOKEN (>=32 chars)
.venv/bin/python -m alembic upgrade head         # migrate to the checked-out branch head
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
.venv/bin/python -m evalops.worker               # the single background worker

.venv/bin/python -m pytest -m 'not postgres' -q  # no database needed
export EVALOPS_TEST_DATABASE_URL=$(.venv/bin/python scripts/new_test_db.py)   # fresh empty evalops_test_* DB for the T01 suite
.venv/bin/python -m pytest -q                    # full suite. T02 tests create and drop their own evalops_test_t02_* databases
.venv/bin/python -m pytest tests/test_t02_runner.py::test_name -q   # single test
```

Never run `docker compose down -v`: it deletes the dev data volume. The postgres-marked T01 tests need a **fresh, empty database whose name starts with `evalops_test`**, and a new one for each full run. Ruff is the linter (`.venv/bin/ruff check .`), no formatter is enforced.

## Architecture (T01 to T03)

The `evalops/` package layers upward. T01 modules:

- [datasets.py](evalops/datasets.py) is side-effect-free. It holds the Pydantic contracts (`Contract` is `extra="forbid"` and strict), JSON/JSONL/CSV import parsing, and the case schemas for the two task types (`qa` and `extraction`). It builds manifests, canonicalized with RFC 8785 and hashed with SHA-256 (`rfc8785-sha256-v1`). Extraction cases carry inline JSON Schema (Draft 2020-12), checked with `jsonschema`. Hard limits are 500 rows, 1,000,000 bytes, depth 32 and 16,000 characters per text.
- [database.py](evalops/database.py) has `Settings` (loaded from env) and the SQLAlchemy models. [migrations/versions/0001_t01.py](migrations/versions/0001_t01.py) introduced the registry. It enforces freeze immutability at the DB boundary as well as in the application.
- [evaluation.py](evalops/evaluation.py) scores already-captured outputs. It never runs a target. Metrics: `exact-match`, `normalized-exact-match` (QA) and `schema-validity`, `field-accuracy` (extraction). Statuses are PASS/FAIL/MISSING/TARGET_ERROR/EVALUATOR_ERROR/N/A. It returns per-case results plus coverage and a macro mean.
- [api.py](evalops/api.py) is a FastAPI app factory (`create_app`) under `/v1` with Bearer operator-token auth and a body-size-bounded route class. Datasets are imported as drafts (preview or commit), then frozen. Freezing takes an `expected_checksum`. A mismatch returns 409 and a retry with the same checksum is idempotent. Evaluation accepts only frozen versions of the engine-verification suite. Error handlers return structured `code` plus issue location.

T02 modules (mock execution, keyless, USD 0 actual cost):

- [execution.py](evalops/execution.py) models: immutable `Experiment` manifest, `Job` (state, fence, lease), `WorkItem`, `Attempt`, `BudgetAccount`, `BudgetEvent` ledger, `MockProviderReceipt`. [migrations/versions/0002_t02.py](migrations/versions/0002_t02.py) adds triggers for state transitions, immutability, append-only history and "account changes only through ledger events", plus a CHECK against oversubscription.
- [budget.py](evalops/budget.py) integer micro-USD pricing and ledger operations (`reserve`, `settle`, `release`, `hold`, `resolve_hold`). Unknown or ambiguous cost is held at the full reservation, never zero.
- [targets.py](evalops/targets.py) target contract and the deterministic `ScriptedMock` (no network). [experiments.py](evalops/experiments.py) builds manifests, creates experiments idempotently, cancels and builds the evidence report. [worker.py](evalops/worker.py) claims jobs with fenced leases, reserves budget with the dispatch intent, settles atomically and recovers only provably unsent work. Lock order is job, then work item or attempt, then budget account.
- The runner reuses the T01 `evaluate` and `aggregate`. Do not add a second scoring path. Mock outputs are `mock-simulated` evidence, never model quality.

T03 modules (baselines, comparison, gates, CLI):

- [regression.py](evalops/regression.py) and [gates.py](evalops/gates.py) are pure: compatibility checks, case-level pairing, versioned JSON gate policies and the verdict reducer (any FAIL gives FAIL, else any INCONCLUSIVE gives INCONCLUSIVE, else PASS). [release.py](evalops/release.py) is the shared service for the API and CLI: evidence snapshots, append-only baseline approvals (explicit actor, confirmation phrase and expected predecessor), gate reports and replay. [cli.py](evalops/cli.py) exits 0 PASS, 10 FAIL, 20 INCONCLUSIVE, 30 invalid configuration, rejected comparison or system error. Only 0 is a successful gate.
T04 modules (accepted Core Engine): [telemetry.py](evalops/telemetry.py) and [instrument.py](evalops/instrument.py) record local trace evidence (`observation` table) in the same transaction as the business change, with an allowlist and secret scan and no prompt or output text. [telemetry_export.py](evalops/telemetry_export.py) exports closed observations as OTLP/HTTP JSON with SUBMITTED versus CONFIRMED status and an egress guard. Telemetry failure must never change a business outcome. Nothing is sent anywhere unless `EVALOPS_LANGFUSE_*` is configured and `EVALOPS_TELEMETRY_APPROVED_DESTINATION` equals the exact origin for a non-loopback host. Never put Langfuse keys in chat, Git, CI or logs.
- CI lives in `.github/workflows` (CI, Security, Evaluation gate), see [CI/CD design](docs/designs/ci_cd_design.md). `python scripts/check_docs.py` checks documentation consistency and runs in CI. Ruff is configured (`ruff check .`).

T05/T06 modules: [http_target.py](evalops/http_target.py) is the pinned-egress HTTP adapter (exact approved endpoints, DNS pinning, no redirects). [llm_gateway.py](evalops/llm_gateway.py) builds on it for the OpenRouter chat adapter: prompt snapshots, operator price snapshot, provider-metered cost provenance (REPORTED, COMPUTED, RECONCILED, UNKNOWN), no retry, no fallback. Real-provider requests need separate owner approval. See [pilot plan](docs/testing/llm_pilot_plan.md).

T12 modules: [workspace_api.py](evalops/workspace_api.py) (UI read models, versions, reviews, approvals, export), [approvals.py](evalops/approvals.py), [judge.py](evalops/judge.py) (advisory, own ledger), [workspace_models.py](evalops/workspace_models.py). Web app in `web/` (`npm ci && npm run build`, `npx playwright test` with local Chrome). System audit in `tests/system/`. `scripts/demo.py` is the keyless demo. Migration head `0012_t10_receipt`.

T07–T11 modules: pure methods [stats.py](evalops/stats.py), [calibration.py](evalops/calibration.py), [diagnosis.py](evalops/diagnosis.py), [pareto.py](evalops/pareto.py); services [research.py](evalops/research.py), [feedback.py](evalops/feedback.py), routes [research_api.py](evalops/research_api.py). Studies read finished evidence and never change runs, baselines or gates. Synthetic application in `examples/rag_reference/`.

Distinguish the **Engine Verification Suite** (original fixtures in `tests/fixtures`, with an oracle used to verify the engine) from **EvalBench** (official model-quality benchmark, not yet created). Never present oracle results as model quality.

The [architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md) cover the broader design. Use the README and verification record when describing shipped functionality.

## Documentation rules

- README is the product introduction, not a research diary. It describes what is implemented and evidenced on this branch. It never names the study reference repository (research sources and attribution live in `docs/research`) and never contains local absolute paths.
- Never mark a task DONE. Only the user does, with explicit acceptance recorded in the worklog. Before reporting a task complete, reconcile `docs/TASK_PLAN.md`, `handoff.md`, `worklog.md` and `docs/testing/acceptance_criteria.md`, then run `python scripts/check_docs.py`.
- `main` reflects accepted milestones. A feature branch reflects development state. Do not copy development-state files (handoff, worklog, task status) onto `main` and do not claim unaccepted work in the README on `main`.
- Do not hardcode test counts or statuses where a script can derive them. Quote numbers only with their evidence (a run id or a recorded command).
