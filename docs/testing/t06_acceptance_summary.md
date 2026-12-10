# T06 acceptance summary (T06 to T06.4)

**Status: T06 is BLOCKED (PENDING_USER_ACTION). It is not accepted.** This page was written before any live request and its rows below describe keyless evidence. One owner-approved live pilot ran on 2026-12-09 (12 requests, 72 micro-USD recorded); its results and open items are in the [live verification checklist](t06_live_verification_checklist.md). This page collects the evidence for the owner's decision and claims no acceptance.

## Evidence labels

| Label | Meaning |
|---|---|
| **VERIFIED_LOCAL** | Checked on our own code, database, repository or CI. No provider is involved in what is claimed. |
| **VERIFIED_FIXTURE** | Checked against a loopback server or transport double written from the documented provider shapes. It shows how our code handles those shapes. It is not evidence about the real provider. |
| **DOCUMENTED** | Taken from provider documentation or public catalog metadata. Not tested by a request. |
| **NOT_RUN** | Not done. |

## Decisions

| ADR | Subject | Owner position | Evidence |
|---|---|---|---|
| ADR-13 | Provider gateway, prompt and price snapshots, cost provenance | Implementation accepted technically (2026-12-08). T06 not accepted | [Decisions](../DECISIONS.md), [design](../designs/task-06.md) |
| ADR-14 | Provider liability above a reservation, overrun and breach | Approved, then implementation accepted technically | [Design and notes](../designs/adr-14-budget-breach-proposal.md) |
| ADR-15 | Persistent dispatch checkpoint | Implementation accepted technically | [Design](../designs/dispatch-checkpoint.md) |

## Evidence

| Area | What was checked | Label | Where |
|---|---|---|---|
| LLM gateway: contract | Versioned profile, exact approved endpoint, model and credential alias, strict options, request body with fixed routing, typed finish reasons and errors, HTTP 200 is not success by itself | VERIFIED_FIXTURE | `tests/test_llm_gateway.py`, `tests/test_t06_llm_workflow.py` |
| Prompt versioning | Immutable snapshot and checksum, unknown variables and missing context refused, secrets in a prompt refused, single-pass rendering | VERIFIED_LOCAL | same tests, [acceptance](acceptance_criteria.md#t06-execution-evidence-keyless) |
| Financial accounting | Reservation, settlement, REPORTED, COMPUTED and RECONCILED provenance, unknown cost held and never zero, no status assumed free, independent SQL ledger checks | VERIFIED_LOCAL for the ledger, VERIFIED_FIXTURE for the provider values it receives | `tests/test_t06_financial.py` |
| Budget overrun | Full liability recorded, overrun distinct from breach, dispatch halted, idempotent audited reconciliation, gate cannot PASS and a FAIL stays FAIL, independent oracle | VERIFIED_LOCAL with VERIFIED_FIXTURE costs | [T06.2 evidence](acceptance_criteria.md#t062-financial-accounting-evidence-adr-14-keyless) |
| Persistent checkpoint | Database trigger at the admission boundary, `PAUSED` state, audited idempotent resume, blockers, cancel while paused, immutability | VERIFIED_LOCAL | [T06.3 evidence](acceptance_criteria.md#t063-staged-execution-evidence-keyless), `tests/test_t06_checkpoint.py` |
| Concurrency and recovery | Concurrent admission under a tight cap, racing claims, inserts, resumes and reconciliations, stale-worker fencing, crash recovery without resend, cancellation | VERIFIED_LOCAL | workflow, financial and checkpoint tests |
| Provider metadata | Requested model, returned model, requested routing and finish reason stored. Serving provider only when the response states it, else `unavailable` | VERIFIED_FIXTURE. Whether the real provider states it is NOT_RUN | [T06.3 evidence](acceptance_criteria.md#t063-staged-execution-evidence-keyless) |
| Security and privacy | DNS pinning, no redirects or proxy, size and time bounds, key only as Bearer and absent from tables, reports and traces, local-only telemetry, export refused for model targets | VERIFIED_FIXTURE for traffic, VERIFIED_LOCAL for storage and export refusal | gateway, workflow and rehearsal tests |
| End-to-end local rehearsal | Two models, two stages, real CLI and API, 6 + 6 dispatches, seventh refused by the database, ledger, privacy, compatible comparison, stop on a contract issue | VERIFIED_FIXTURE | `tests/test_t06_pilot_rehearsal.py` |
| Migration safety | `0006` to `0008` upgrade, rollback on empty data, refusal to downgrade once evidence exists. Development database upgraded additively only | VERIFIED_LOCAL | `tests/test_t06_migrations.py` |
| Legacy holds | No row affected by the earlier interim overrun rule in the development database or leftover test databases (read-only inspection on 2026-12-08) | VERIFIED_LOCAL | [T06.3 evidence](acceptance_criteria.md#t063-staged-execution-evidence-keyless) |
| Regression suite | 576 passed, 0 failed, 0 skipped, one upstream TestClient deprecation warning, 90% coverage, Ruff and `alembic check` clean, head `0008_t06_checkpoint` | VERIFIED_LOCAL | rerun on `545afc3`, 2026-12-08 |
| GitHub Actions | CI 47975577693, Security 47975577665, Evaluation gate 47975577632, all successful on `545afc3`. Keyless | VERIFIED_LOCAL | repository Actions |
| Reviews | Separate read-only reviewer agents at T06, T06.2 and T06.3. Not an external audit. No open Critical or Major finding | VERIFIED_LOCAL | [acceptance](acceptance_criteria.md) |
| Provider contract, routing fields, `max_price` units, cost field and credit unit, failure billing, native tokenization | Provider documentation | DOCUMENTED | [research note](../research/openrouter_evaluation.md) |
| Model availability and price snapshot | Public catalog on 2026-12-07 and 2026-12-08, endpoint listings on 2026-12-07 | DOCUMENTED | [pilot plan](llm_pilot_plan.md), [data](../research/data/openrouter_candidates_2026-12-07.json) |
| Real inference, real usage, real cost, real routing, `data_collection: deny`, real serving provider, account balance effect | Live provider | NOT_RUN | [checklist](t06_live_verification_checklist.md) |

One Security run in this branch's history is red: 47974502781 on `5d5db75`, a gitleaks false positive on a dataset name literal. The literal was renamed and later runs report no leaks. No ignore rule was added for it. `.gitleaksignore` holds only the two earlier fixture fingerprints.

## Remaining limitations

1. **Cross-experiment coordination is an operating procedure.** Queued experiments are independent. A worker on the global queue gives a second experiment its first request without any review of the first. The control is to create the second experiment only after the first one's stage 1 review and to run each with its own `experiment run`. Nothing enforces this.
2. **The local admission budget does not guarantee an external spending limit.** The ledger refuses our own requests. It cannot stop the provider from charging more. The input-token figure is a local heuristic, not a provider bound.
3. **Provider billing, routing and actual usage are not live-verified.** This includes the credit-to-USD relation, whether failed requests are billed, the effect of `max_price` and `data_collection: deny`, and whether the serving provider is reported.
4. **There is no actual LLM inference evidence.** Every provider response so far was written by our fixtures.

Smaller recorded limits: a halted experiment after an overrun has no unhalt path, there is no cross-experiment account cap, a pause takes precedence over the `ambiguous_dispatch` terminal reason, and prompts are inline snapshots without a prompt registry. None is planned inside T06.

## Dataset

**NOT_REVIEWED.** No explicit human approval has been received. The six synthetic cases were imported and frozen once, in the separate pilot database, under the owner's approval of the stage 1 configuration (2026-12-09). They were not HUMAN_REVIEWED or APPROVED as a dataset. They are not EvalBench v1. Files, checksums and the exact import request are in the [review sheet](t06_pilot_dataset_review.md).

## Blockers to acceptance

1. Owner's written approval of the six cases, then import and freeze with the stated checksum, recording who approved and when.
2. The models line in the ignored `.env` still holds placeholders (checked by format only on 2026-12-08).
3. Owner's confirmation of the price snapshot, budget and account readiness, and written approval of stage 1.
4. Live verification: stage 1, review, separately approved stage 2, with the [checklist](t06_live_verification_checklist.md) filled from real observations.
5. The owner's acceptance decision. `main` does not contain T06.

## Correction after the P0 audit

A defect was found after this summary: a paused experiment could become permanently stuck (see the [worklog](../../worklog.md#p0-delivery--phase-a-t06-audit)). It is fixed and covered by `tests/test_t06_blocker_audit.py` (VERIFIED_FIXTURE). The earlier statement that there was no open Major finding was incorrect at the time it was written.
