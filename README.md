# EvalOps AI

**Reproducible LLM evaluation and release checks**

EvalOps AI is an independently designed and implemented AI engineering project for deciding whether a candidate AI system is ready to replace an approved baseline. It ties each release decision to a frozen dataset, versioned metrics, case-level results and a versioned policy, so a reviewer can see exactly what changed and replay the verdict.

> **Evidence level.** Everything verified so far is keyless: scripted mocks, original fixtures and loopback stand-ins. The model gateway made one owner-approved live pilot on 2026-12-09 (12 requests to two models on six synthetic cases, 72 micro-USD recorded in the ledger; see the [live verification checklist](docs/testing/t06_live_verification_checklist.md)). It says nothing about model quality. No real external application has been evaluated and no benchmark has been run. The owner has not yet decided on accepting the pilot.

![Quality gate report showing a FAIL verdict with its rule results, digest and replay](docs/images/quality-gate.png)

*A fixture release gate in the web workspace. Mock evidence only.*

## What it does

| Capability | What you can do |
|---|---|
| Datasets | Preview and import JSON, JSONL or CSV, check the canonical checksum, freeze an immutable version. |
| Targets and prompts | Scripted mock, an approved HTTP application, or a model through a provider gateway, with versioned prompt snapshots and secret references only. |
| Experiments | Estimate the worst case, set a cap, run, cancel, pause after N dispatches and resume with an audit record. |
| Evidence | Per case: input, expected, output, evaluator results, attempts, usage, cost provenance and a local trace. |
| Budget | Reservation before every send, append-only ledger, holds for unknown cost, explicit overruns, owner approvals for real spend. |
| Review | Append-only human reviews with conflict detection, blind pairwise comparison with adjudication, and an advisory judge with its own budget. None changes results or gates. |
| Studies | Repeat stability and paired uncertainty, blind judge calibration, trace-based stage diagnosis with abstention, consented feedback with expiry and audited erasure, quality, cost and latency trade-offs. Stored and replayable, never changing a gate. |
| Release | Explicit baseline approval, compatibility check, case-level comparison, versioned JSON gate policies, PASS / FAIL / INCONCLUSIVE, replay, JSON and HTML export. |
| Operation | Owner and reviewer roles enforced by the server, audit trail, CLI with stable exit codes for CI. |

![Case evidence with input, expected answer, output, cost provenance and human reviews](docs/images/case-evidence.png)

## Architecture

```mermaid
flowchart LR
    Browser["Web workspace"] --> API["FastAPI"]
    CI["CLI and CI"] --> Services["Domain services"]
    API --> Services
    Services --> DB[("PostgreSQL")]
    DB <-->|"fenced leases"| Worker["Worker"]
    Worker --> Targets["Mock · HTTP application · model gateway"]
    Worker --> Scoring["Deterministic evaluators · advisory judge"]
    DB --> Release["Baseline comparison and release gate"]
```

Python 3.13 (FastAPI, Pydantic, SQLAlchemy, Alembic), PostgreSQL 16, React with TypeScript and Vite. Data flow and deployment diagrams: [architecture](docs/delivery/architecture.md).

### Reliability engineering

- **Reproducible identity.** RFC 8785 canonical JSON and SHA-256 for datasets, manifests, policies and reports.
- **No duplicate sends.** Intent is committed before dispatch. A crashed or stale worker never resends. The attempt stays held until reconciled.
- **Money-safe accounting.** Integer micro-USD, database-enforced ledger, unknown cost is never zero, a cost above a reservation is recorded in full and halts dispatch.
- **Deny-by-default egress.** Exact approved endpoints and models, pinned DNS, TLS identity checks, no redirects.
- **Replayable releases.** Gates are pure functions over stored snapshots. The CLI and the API reproduce the same digest.

## Quick start

You need Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 or newer, and Docker Compose v2.

```sh
uv sync --locked --no-install-project
test -f .env || .venv/bin/python scripts/gen_env.py
docker compose up -d postgres        # wait until `docker compose ps` shows healthy
(cd web && npm ci && npm run build)
set -a; . ./.env; set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal: `set -a; . ./.env; set +a; .venv/bin/python -m evalops.worker`. Then open <http://127.0.0.1:8000/> and sign in with `EVALOPS_OPERATOR_TOKEN` from your `.env`. Details, migrations and backups: [setup guide](docs/delivery/setup.md).

## Keyless demo

```sh
set -a; . ./.env; set +a
.venv/bin/python scripts/demo.py          # PASS (exit 0), FAIL (exit 10), INCONCLUSIVE (exit 20)
.venv/bin/python scripts/demo.py --serve  # then browse that evidence in the workspace
```

The demo uses a new throw-away database and mock evidence only. [Walk-through](docs/delivery/demo.md).

## Release gates and CI

A gate returns **PASS** (`0`), **FAIL** (`10`) or **INCONCLUSIVE** (`20`). Configuration or execution errors return `30`. CI treats only `0` as success. A known failure wins over missing evidence. Mock, stand-in and application evidence is never marked release eligible. GitHub Actions runs [tests](.github/workflows/ci.yml), [security checks](.github/workflows/security.yml) and the [keyless evaluation gate](.github/workflows/evaluation-gate.yml).

## Verification

```sh
.venv/bin/ruff check .
EVALOPS_TEST_DATABASE_URL="$(.venv/bin/python scripts/new_test_db.py)" .venv/bin/python -m pytest -q
(cd web && npx playwright test)
```

On code build `3a2191d`: 715 tests passed (92% coverage of `evalops/`, including a black-box system audit with an independent scoring oracle) and 25 browser tests passed (the first clean browser run timed out in a setup test and the rerun passed, see the acceptance report), locally, with Ruff and mypy clean. GitHub Actions also passed for commit `1ef0503` (documentation-only successor of that build): 715 backend tests and 25 browser tests, 92% combined line and branch coverage of `evalops/`, and the keyless gate behaved as expected. Its secret scan covered the 20 newest of the 49 pushed commits. All of this is keyless: no real model inference was run, there has been no independent audit, and the later tasks are not accepted. See the [testing guide](docs/delivery/testing.md) and [acceptance report](docs/testing/final_acceptance_report.md). The earlier accepted Core Engine also has a [recorded CI run](https://github.com/UncleTien/evalops-ai/actions/runs/47782628725) and a controlled metadata-only [Langfuse export](docs/testing/langfuse_integration_plan.md#t042-execution-record).

## Status and limitations

| Area | State |
|---|---|
| Engine, HTTP adapter, observability (T01–T05) | Accepted |
| Model gateway (T06) | Accepted by the owner on 2026-12-10. One live pilot run (2026-12-09, 12 requests, synthetic cases) checks the transport and cost pipeline, not model quality. The billing discrepancy is an accepted, unexplained risk |
| Web workspace (T12), system audit (T13), delivery (T14) | Accepted by the owner on 2026-12-10. The owner's UAT and an independent review were waived and not performed |
| Stability and paired uncertainty (T07), trace diagnosis (T09) | Implemented on mock and synthetic evidence, awaiting acceptance |
| Judge and human evaluation (T08), online feedback (T10), trade-offs (T11) | Built and keyless verified, including a frozen judge configuration that must precede held-out evaluation. Not accepted: no approved rubric, thresholds or data policy, no independent judge validation, no human labels, no real cohort. The optional assistant is not built |

Read the [known limitations](docs/delivery/limitations.md) before relying on any result.

## Documentation

[API](docs/delivery/api.md) · [Security](docs/delivery/security.md) · [Technical report](docs/delivery/technical_report.md) · [Performance](docs/delivery/performance_report.md) · [Reproducibility](docs/delivery/reproducibility.md) · [Database](docs/delivery/database.md) · [Deployment](docs/delivery/deployment.md) · [Troubleshooting](docs/delivery/troubleshooting.md) · [Project report](docs/delivery/final_project_report.md) · [Project audit](docs/delivery/final_project_audit.md) · [Portfolio summary](docs/delivery/portfolio.md) · [Task plan](docs/TASK_PLAN.md) · [Decisions](docs/DECISIONS.md) · [Evaluation protocol](docs/evaluation/evaluation_protocol.md) · [Acceptance criteria](docs/testing/acceptance_criteria.md) · [Sources](docs/research/references.md) · [Repository workflow](AGENTS.md#git-và-github)

## License

MIT. See [LICENSE](LICENSE).
