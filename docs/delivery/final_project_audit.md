# Final project audit

Audit of the repository on branch `feat/t12-functional-workspace`, 2026-12-08, updated on 2026-12-09 by the pre-acceptance verification and the completion round, code build `6a22f02`. Statuses here use DONE, PARTIAL, MISSING, BROKEN, BLOCKED and NEEDS_REVIEW to describe what exists. Task statuses with their own rules are in the [task plan](../TASK_PLAN.md): only the owner marks a task DONE.

## Architecture overview

A Python modular monolith (FastAPI, Pydantic, SQLAlchemy, Alembic) over PostgreSQL 16, one background worker with fenced leases, and a React and TypeScript workspace served by the API. No message broker, cache or second service. Diagrams: [architecture](architecture.md). Tables: [database design](database.md).

## Modules and audit status

| Module | Code | Audit status | Notes |
|---|---|---|---|
| Dataset registry and freeze | `datasets.py`, `database.py` | DONE | T01 accepted |
| Deterministic evaluators | `evaluation.py` | DONE | Four metrics, two task types |
| Experiment runner, ledger, recovery | `experiments.py`, `worker.py`, `budget.py`, `execution.py` | DONE | T02 accepted |
| Baselines, comparison, gates, CLI, CI | `release.py`, `regression.py`, `gates.py`, `cli.py` | DONE | T03 accepted. CI not yet run for this branch |
| Local traces and export | `telemetry.py`, `instrument.py`, `telemetry_export.py` | DONE | T04 accepted |
| HTTP application adapter | `http_target.py` | DONE | T05 accepted, stand-ins only |
| Model gateway | `llm_gateway.py` | BLOCKED | Keyless complete. Real provider behavior unverified |
| Workspace, roles, approvals, reviews, advisory judge | `workspace_api.py`, `approvals.py`, `judge.py`, `web/` | NEEDS_REVIEW, pilot BLOCKED | Owner acceptance test not done |
| Stability and paired uncertainty (T07) | `stats.py`, `research.py` | NEEDS_REVIEW | Methods (ADR-07) not approved by the owner |
| Judge and human evaluation (T08) | `calibration.py`, `pairwise.py`, `pairwise_service.py` | NEEDS_REVIEW, evidence BLOCKED | Scripted judge and synthetic labels only |
| Trace-aware diagnosis (T09) | `diagnosis.py`, `examples/rag_reference/` | NEEDS_REVIEW | Synthetic application only |
| Governed online feedback (T10) | `feedback.py`, `erasure.py` | NEEDS_REVIEW, policy BLOCKED | Erasure semantics (ADR-18) and retention policy not approved |
| Trade-off report (T11) | `pareto.py` | NEEDS_REVIEW | No real cohort. Optional assistant not built |
| Packaged deployment | none | MISSING | Needs a packaging decision, see [deployment](deployment.md) |

Nothing is known to be BROKEN: that statement is limited to what the [acceptance report](../testing/final_acceptance_report.md) tested.

## Task status

| Task | Before this round | After this round | Why not further |
|---|---|---|---|
| T00 to T05 | DONE | DONE | Unchanged |
| T06 | BLOCKED | BLOCKED | Pilot dataset, budget and live run not approved |
| T07 | NOT_STARTED | WAITING_CONFIRMATION | Owner approval of methods and acceptance |
| T08 | NOT_STARTED | BLOCKED | Needs an approved rubric, human labels and thresholds |
| T09 | NOT_STARTED | WAITING_CONFIRMATION | Owner acceptance |
| T10 | NOT_STARTED | BLOCKED | Needs an approved purpose, consent, retention and cost policy |
| T11 | NOT_STARTED | BLOCKED | No real comparable cohort. Assistant needs separate approval |
| T12 | BLOCKED | BLOCKED | Real pilot |
| T13 | BLOCKED | BLOCKED | Real pilot rows, independent human review |
| T14 | BLOCKED | BLOCKED | Depends on accepted T13 |

## Defects found and fixed in this round

| Severity | Defect | Found by | Covered by |
|---|---|---|---|
| Major | A reviewer owing blind labels could still read another judge run over the same outputs | Self-review | `test_t07_t11_workflow.py` calibration test |
| Major | Expired feedback kept the reviewer-written answer, which can contain user data | Self-review | expiry test |
| Minor | Calibration and diagnosis reports failed to replay after more labels or records arrived | Self-review | replay assertions |
| Minor | Judge rationales were stored without scrubbing (required by T08) | Requirement comparison | rationale test |
| Minor | T10 lacked the separate online receipt and sampling metadata | Requirement comparison | feedback test, migration `0012` |
| Minor | Label events and human reviews could not be exported | Requirement comparison | calibration and export tests |
| Minor | An unredacted consent reference could identify a person after expiry | Self-review | expiry test |
| Minor | Stage records accepted timestamps without a time zone | Self-review | diagnosis test |

The review in this round was done by the same assistant that wrote the code. **It is not an independent review.** Earlier rounds used separate AI reviewer agents. No human or third party has reviewed the code.

## Pre-acceptance verification (2026-12-09)

| Severity | Finding | Resolution |
|---|---|---|
| Minor | Diagnosis cited only the last record pointer of a stage, so a conflicting trace showed one side, depending on arrival order | Fixed, rules `diag-v2`, tested over every stage combination |
| Minor | The paired view showed the mean-score interval under the pass-rate difference and hid pairs, coverage and exclusions; the stability view hid denominators | Fixed, browser assertions added |
| Minor | Migration 0010 had no recovery procedure for a database with a reused judge approval | Documented with a tested script; the migration is unchanged |
| Limitation | Feedback proposed into a dataset version cannot be erased, even from a draft | Pinned by a test, owner decision needed ([T10](../designs/task-10.md)) |
| Minor, open | A judge run over a dataset that fails its integrity check would stop the worker loop | Not fixed: needs a corrupted database, found by reading only |

Added checks: independent oracles for T07, T09 and T11, and a sweep of every published route for authentication and reviewer permissions. Architecture review covered state transitions, the budget ledger, recovery, leases, idempotency, permissions, blind review, audit, expiry, export and integrity through the existing tests and targeted reading. It was done by the assistant that wrote the code and is not independent.

## Technical debt

- mypy runs with default, not strict, settings and does not cover tests, scripts or migrations.
- `judge.py`, `research.py` and `workspace_api.py` use late imports to avoid import cycles.
- `workspace_api.py` and `worker.py` are large and would benefit from splitting.
- Analytics and analyses recompute from evidence on each request.
- The test client emits a Starlette deprecation warning about `httpx`.

## Completion round (2026-12-09)

| Severity | Finding | Resolution | Commit |
|---|---|---|---|
| Major | A judge run over a corrupted dataset crashed the worker loop (reproduced); other read paths used tampered cases | Every read path checks integrity; the judge run fails with a reason and the worker continues | `f208380` |
| Major | Feedback promoted into a dataset version could not be erased | Audited redaction with tombstones (ADR-18, migration `0013`) | `fe3261a` |
| Minor | Stage records from another execution or timeline were attributed | Abstain, `diag-v3` | `a58807d` |
| Gap | No pairwise comparison, swap, self-preference study or adjudication | Built (ADR-19, migration `0014`) | `a40b0eb` |
| Minor | The 0013 guard split left a T01 schema assertion stale; the full suite had not been run on `fe3261a` | Assertion now names all three triggers | `a40b0eb` |
| Gap | No Python type checking | mypy on the whole package, 224 findings fixed, in CI | `b9da709` |
| Major | A model response with an array or object as `finish_reason` raised `TypeError` out of the adapter and would stop the worker | Typed contract error; mutation tests over both adapters | `853e863` |
| Gap | A dominated run gave no reason | Per-objective explanation, `pareto-v2` | `d369ad4` |
| Gap | Browser tests not in CI | Separate CI job, not yet run on GitHub | `6a22f02` |

Reviewed by the assistant that wrote the changes. Not independent.

## Missing functions

- T08: real labels, rubric anchors and thresholds are owner inputs. Locking the judge configuration before held-out labels are evaluated was added on 2026-12-09 (ADR-20, see the section below).
- T09: standard trace context propagation to the application. Records are joined by the attempt id sent as the idempotency key.
- T10: analysis of sampling bias beyond sampled and not-sampled counts.
- T11: the optional read-only assistant.
- Operations: packaging, TLS, automated backup, a worker supervisor, user accounts, token rotation, rate limiting.

## Dependencies

Python packages are locked in `uv.lock` (71 audited, 0 known vulnerable on 2026-12-09; mypy added as a development dependency). Web dependencies are React, Vite, TypeScript and Playwright, locked in `package-lock.json` (npm audit 0). PostgreSQL image pinned by digest.

## Order of work used

Pure methods with hand-derived oracles → additive migration → services and API with permissions → integration tests → reference application → interface and browser tests → self-review fixes → empty-volume and clean-clone verification → documentation.

## Blocked by something outside the code

1. Real provider pilot: owner approval of dataset, models, budget and stage 1.
2. A permissioned real HTTP application.
3. Human reviewers for calibration, and approved thresholds.
4. A privacy, consent and retention policy before any real feedback.
5. Push permission, so that GitHub Actions can run.
6. Owner acceptance testing.

Secret scan: three Gitleaks false positives in history were allowed by exact fingerprint in `9df782c`, with the owner's approval. Gitleaks 8.24.3 then reported 0 findings locally (full history of 72 commits, push range of 25), and a planted control string was still detected. The Secrets job has not run on GitHub for this branch. Details are in the [acceptance report](../testing/final_acceptance_report.md#secret-scan-findings).

## Judge configuration freeze round (2026-12-09)

| Severity | Finding | Resolution | Commit |
|---|---|---|---|
| Major | Judge run profile, rubric and checksum could be rewritten in the database; a queued run used the prompt of the moment and the worker never checked its checksum | Immutable run identity and settled opinions; the worker validates the frozen snapshot against the running code before sending | `6954a81` |
| Gap | The judge configuration was not frozen before held-out labels were opened; the split could be re-chosen after answers were visible; held-out reports were readable by reviewers and unrecorded | Versioned frozen configurations, frozen split, exposure rule, owner-only held-out reports, audit events (ADR-20, migration `0015`) | `6954a81`, `3a2191d` |
| Limit | Exposure is read from stored calibration reports only; pairwise has no held-out split; near-duplicates, direct database reads and the labellers' own knowledge are outside the control | Documented in the [design](../designs/task-08.md#judge-configuration-freeze-2026-12-09-adr-20) | |
