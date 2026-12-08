# EvalOps AI

**Reproducible LLM evaluation and release checks**

EvalOps AI is an independently designed and implemented AI engineering project for deciding whether a candidate AI system is ready to replace an approved baseline. It ties each release decision to a frozen dataset, versioned metrics, case-level results, and a versioned policy so reviewers can see exactly what changed and reproduce the verdict.

The Core Engine runs end to end with scripted targets and synthetic fixtures. It includes local traces and a verified controlled export to Langfuse Cloud Japan. The accepted HTTP target extends the same workflow through an approved localhost fixture, without model credentials or inference spend.

## What it does

| Capability | What you can do today |
|---|---|
| Versioned datasets | Preview and import JSON, JSONL, or CSV. Freeze a dataset after checking its canonical SHA-256 checksum. PostgreSQL guards protect frozen snapshots from ordinary writes. |
| Deterministic scoring | Score QA with exact and normalized match. Score structured extraction with JSON Schema validity and field accuracy. Inspect per-case outcomes, coverage, and aggregate scores. |
| Repeatable experiments | Run a scripted target against a frozen dataset with configurable repeats and a simulated budget. Inspect outputs, attempts, job state, usage, and ledger events. |
| Controlled HTTP target | Evaluate a versioned JSON-over-HTTP target through the same worker and scorers. Local fixture tests cover authenticated requests, timeouts, malformed responses, cancellation, recovery, and app-revision comparison. |
| Baseline approval and regression | Explicitly approve a compatible completed experiment as a baseline. Compare candidates by case and investigate regressions, recoveries, and missing evidence. |
| Release checks | Apply a versioned JSON policy, export a verdict and its evidence as JSON or HTML, and replay a stored decision. |
| Trace evidence | Every experiment records a local trace (job claims, cases, attempts, budget and recovery events, evaluator results) in PostgreSQL. A controlled metadata-only export to Langfuse Cloud Japan confirmed one synthetic trace and all 38 observations. |

## Architecture

```mermaid
flowchart LR
    Operator["Operator or CI"] --> Interface["FastAPI or CLI"]
    Interface --> DB[("PostgreSQL")]
    DB <-->|"Claim jobs and store results"| Worker["Background worker"]
    Worker --> Mock["Scripted mock target"]
    Worker --> HTTP["Approved HTTP target"]
    Worker --> Scoring["Deterministic scoring"]
    DB --> Release["Baseline comparison and release gate"]
    Release --> Report["JSON and HTML evidence"]
```

The core is a Python 3.13 modular monolith. FastAPI and Pydantic define the HTTP contracts. SQLAlchemy and Alembic manage PostgreSQL persistence and schema changes. One background worker claims jobs from PostgreSQL. The CLI and HTTP API use the same dataset, experiment, and release services. Local setup and CI use a digest-pinned PostgreSQL 16.15 image and a locked Python environment. See the [architecture](docs/ARCHITECTURE.md) and [technology decisions](docs/DECISIONS.md) for the broader design.

### Reliability engineering

- **Reproducible inputs.** Frozen dataset snapshots use RFC 8785 canonical JSON and SHA-256. The experiment manifest records the dataset, evaluator, target, and execution configuration used for a run.
- **Bounded execution.** Idempotency keys prevent duplicate experiment creation. Worker leases and fencing protect state transitions when a lease expires or work is reclaimed.
- **Transactional accounting.** The worker reserves budget before dispatch and records settlement, release, or holds in an append-only ledger using integer micro-USD. An uncertain attempt retains its reservation until reconciliation.
- **Conservative recovery.** Crash recovery resumes work only when evidence establishes it is safe. Ambiguous dispatches remain visible for operator reconciliation.

[Dataset design](docs/designs/task-01.md) · [Worker and ledger design](docs/designs/task-02.md) · [Recovery tests](tests/test_t02_recovery.py)

## From experiment to release decision

1. Import and freeze an evaluation dataset.
2. Estimate the worst-case cost, set a cap, and submit an experiment. The worker dispatches the selected scripted or approved HTTP target and records evidence for each case.
3. Explicitly approve a completed baseline, then compare a candidate on matching inputs and metrics. The comparison checks compatibility before classifying case-level changes.
4. Evaluate the candidate against a versioned policy. The report records the observed values, thresholds, reasons, and missing evidence. Replay recomputes the decision from the recorded inputs.

### Evaluation methodology

Quality scores are reported alongside coverage. Missing evidence, target errors, evaluator errors, and inapplicable cases remain distinct. For example, malformed JSON fails schema validity, while its field accuracy is unavailable. Original fixtures with independently calculated expected outcomes check both the scoring rules and those distinctions. The fixtures verify the engine. They do not measure the quality of a live model. [Metric definitions](docs/evaluation/metrics_definition.md) · [Fixture provenance](tests/fixtures/README.md)

### Release quality gates

Policies can check pass rate, coverage, error rate, score drops, case regressions, and simulated cost. A gate can return **PASS** (`0`), **FAIL** (`10`), or **INCONCLUSIVE** (`20`). Configuration or execution errors return `30`. CI treats only `0` as success. A passing fixture policy demonstrates that the gate works and still returns `release_eligible: false`. [Release gate design](docs/designs/task-03.md) · [Example fixture policy](ci/gate-policy.fixture.json)

## Getting started

You need Python 3.13, [uv](https://docs.astral.sh/uv/), and Docker Compose v2.

```sh
uv sync --locked --no-install-project
test -f .env || .venv/bin/python scripts/gen_env.py
docker compose up -d postgres
docker compose ps
```

Wait for PostgreSQL to report healthy. The first-run script creates a Git-ignored `.env` with a local password and operator token. Load it before running migrations and starting the API.

```sh
set -a
. ./.env
set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
```

For experiments submitted through the API, start the worker in another terminal with the same environment.

```sh
set -a
. ./.env
set +a
.venv/bin/python -m evalops.worker
```

PostgreSQL binds to loopback on port 55433. `docker compose stop postgres` stops it while retaining the development volume.

### API and CLI

Use the [local OpenAPI explorer](http://127.0.0.1:8000/docs) for request schemas. Requests under `/v1` use `Authorization: Bearer <operator-token>`.

| Operation | API | CLI |
|---|---|---|
| Import and freeze a dataset | `POST /v1/datasets/imports`, `POST /v1/dataset-versions/{id}/freeze` | `dataset load` |
| Estimate, submit, and inspect an experiment | `POST /v1/experiments/estimate`, `POST /v1/experiments`, `GET /v1/experiments/{id}/report` | `experiment run` runs a scripted experiment locally |
| Register a policy and approve a baseline | `POST /v1/gate-policies`, `POST /v1/baselines` | `policy register`, `baseline approve` |
| Evaluate and replay a gate | `POST /v1/gates/evaluate`, `POST /v1/gate-reports/{id}/replay` | `gate evaluate`, `gate replay` |

Run `.venv/bin/python -m evalops.cli --help` for command details. The CLI talks directly to PostgreSQL.

### Keyless demo

With PostgreSQL running and `.env` loaded, use a fresh test database and a separate output directory. The example migrates that database. The harness then loads an original fixture and records a baseline approval for test setup. The CLI runs the mock worker inside the demo.

```sh
(
  set -e
  demo_db="$(.venv/bin/python scripts/new_test_db.py)"
  export EVALOPS_DATABASE_URL="$demo_db"
  .venv/bin/python -m alembic upgrade head
  mkdir -p .local
  out="$(mktemp -d .local/evalops-demo.XXXXXX)"
  .venv/bin/python scripts/ci_release_gate.py setup --out "$out"
  .venv/bin/python scripts/ci_release_gate.py gate pass --out "$out" --expect 0
  .venv/bin/python scripts/ci_release_gate.py gate critical-regression --out "$out" --expect 10
  .venv/bin/python scripts/ci_release_gate.py gate missing-required-evidence --out "$out" --expect 20
  printf 'Reports: %s\n' "$out"
)
```

Open `gate-critical-regression.html` to see the failing rule and affected case. The harness also writes JSON reports and replay results for all three verdicts. Reported costs are simulated.

### Controlled HTTP targets

The T05 target profile pins the adapter and app versions, approved endpoint, JSON field mapping and optional credential alias. Set exact approved endpoints in the operator environment and bind any runtime Bearer credential to its own endpoint list. HTTP on a loopback literal requires the separate fixture flag. The preflight route checks configuration and resolution before dispatch. It makes no application request.

Send the profile to `POST /v1/targets/{target_id}/validate`, then include it as `target` in an existing experiment request. The runner sends at most one JSON POST per case and repeat. Unknown usage and cost remain separate from scoring outcomes. The synthetic localhost evidence remains ineligible for release, and its traces stay local. [Contract, configuration and verification](docs/designs/task-05.md#t05-v1-contract-and-implementation-plan)

### Model gateway (keyless implementation)

The T06 gateway runs a model target through the same worker, scorers and ledger. It pins a versioned prompt snapshot, an operator price snapshot and the requested model. It sends one request per case with fallback and retry disabled, then records the returned model, finish reason, usage and cost with their provenance (provider-reported, computed or unknown). An unknown or ambiguous cost is held at the full reservation, and a provider cost above a reservation is recorded in full as an overrun that halts further dispatch and blocks a gate PASS. Only the OpenRouter adapter exists, and only loopback fixtures have exercised it. **No live provider request has been made.** A persistent dispatch checkpoint can pause an experiment after its first request and continue only through an audited resume. A live pilot needs separate approval ([plan](docs/testing/llm_pilot_plan.md), [research](docs/research/openrouter_evaluation.md)).

### Trace evidence

Each experiment has one trace stored in PostgreSQL in the same transaction as the result it describes, so a crash or rollback cannot leave evidence of work that did not commit. Identifiers derive from business ids, so concurrent cases cannot mix, retries keep their own identity and a repeated write is a no-op. A telemetry failure never changes a score, ledger entry, or job state. Traces carry metadata only (allowlisted keys, secret scan). They contain no prompts, outputs, exception messages, headers, or URLs, and scripted runs are labelled simulated rather than shown as model generations.

Inspect a trace with `GET /v1/experiments/{id}/telemetry` or `python -m evalops.cli telemetry show --experiment <id>`. The experiment and gate reports include a `telemetry` block. Nothing leaves the machine by default. Exporting to Langfuse is explicit (`telemetry export`), needs your own project keys and `EVALOPS_TELEMETRY_APPROVED_DESTINATION` for any non-loopback host, and reports `SUBMITTED` (endpoint answered 2xx) separately from `CONFIRMED` (read back). See the [Langfuse evaluation](docs/research/langfuse_evaluation.md), [telemetry design](docs/designs/task-04.md) and the status of the real integration in the [acceptance record](docs/testing/acceptance_criteria.md).

## Testing and CI

GitHub Actions separates [application tests](.github/workflows/ci.yml), [security checks](.github/workflows/security.yml), and the [keyless evaluation gate](.github/workflows/evaluation-gate.yml). Application CI runs Ruff, validates migrations and the lockfile, and tests against PostgreSQL. Security CI runs Gitleaks and pip-audit. Evaluation CI verifies that a critical regression and missing required evidence block a release and uploads the generated reports.

The accepted Core Engine recorded **353 passing tests** and **88.6% statement coverage** on PostgreSQL. The [verified T04 branch CI run](https://github.com/UncleTien/evalops-ai/actions/runs/47782628725) covers the final isolation and gate regression checks.

With the local database settings loaded from `.env`, run the suite against a fresh test database. Pytest strips inherited Langfuse and HTTP target settings before test collection and confines its default HTTPX transports to loopback. The approved cloud integration runs separately through the operator CLI.

```sh
.venv/bin/ruff check .
EVALOPS_TEST_DATABASE_URL="$(.venv/bin/python scripts/new_test_db.py)" \
  .venv/bin/python -m pytest -q
```

For the database-free subset, use `.venv/bin/python -m pytest -m 'not postgres' -q`. See the [verification record](worklog.md#t03--user-acceptance-and-github-finalization) and [CI design](docs/designs/ci_cd_design.md).

## Current limitations

Verified HTTP evidence comes from synthetic localhost applications. The suite exercises TLS hostname, pinned egress and DNS decisions with controlled test doubles. Model gateway behavior is verified against loopback fixtures written from the documented provider contract, not against a live provider. Real external AI application quality, live provider pricing and cost units, production throughput and automated deployment remain outside the current evidence.

## Roadmap

- **Observability:** Local traces and the export adapter are verified with keyless tests. Cloud verification covers one metadata-only synthetic run in the dedicated Japan project. Real-inference overhead and provider-metered usage remain unmeasured. See the [controlled integration record](docs/testing/langfuse_integration_plan.md#t042-execution-record).
- **Model gateway:** implemented and tested against local fixtures. No actual model inference has run, and the live pilot is awaiting owner approval ([evidence summary](docs/testing/t06_acceptance_summary.md)).
- **Planned:** a web workspace, human review, and an approved real-inference pilot. See the [project scope](docs/PROJECT_SCOPE.md) and [task plan](docs/TASK_PLAN.md).

Implementation and evidence are documented in the [evaluation protocol](docs/evaluation/evaluation_protocol.md) and [acceptance criteria](docs/testing/acceptance_criteria.md). Technical research and citations are recorded in the [sources index](docs/research/references.md). See [repository workflow](AGENTS.md#git-và-github) for development conventions.
