# T13 system acceptance matrix

> This matrix records the audit of build `859020d`, before T07 to T11 existed. Current results are in the [final acceptance report](final_acceptance_report.md). Rows marked BLOCKED for the real pilot predate the owner-approved T06 pilot of 2026-12-09 (see the [live verification checklist](t06_live_verification_checklist.md)); they stay BLOCKED until the owner decides.

**Disposition: NOT ACCEPTED.** Required P0-B evidence is BLOCKED (no real provider pilot and no permissioned real application). Owner acceptance is not recorded for T06, T12, T13 or T14.

| Field | Value |
|---|---|
| Audited code build | `859020d57d8051024a62b33bb7ff24a2b1215d27` (branch `feat/t12-functional-workspace`, not pushed). Later commits change documentation only. Performance and pip-audit were run on `70e4cc2`, before three small interface and reporting fixes. Clean-clone verification was run on `7aee37c`. |
| Environment | macOS 15 on Apple M1, Python 3.13, PostgreSQL 16.15 (Docker, loopback), Google Chrome |
| Modes | scripted mock, loopback HTTP stand-in, loopback model stand-in. No external traffic |
| Datasets and policy | `tests/fixtures/t03_cases.json` `d21bc165e9d5…`, `ci/gate-policy.fixture.json` `801ea46700e2…` (full hashes in [reproducibility](../delivery/reproducibility.md)). The system audit builds its own cases in code |
| Commands | [testing guide](../delivery/testing.md) |
| Run results | pytest 614 passed, 0 failed, 0 skipped, 90% statement coverage (includes the 11 system audit tests). Browser 16 passed. `alembic check` clean at `0010_t12_review`. Ruff clean. pip-audit 66 packages, 0 vulnerable. npm audit 0. Demo PASS/FAIL/INCONCLUSIVE reproduced |
| Reviewer | Separate AI reviewer agents. **No human or third-party review has taken place** |

Verdicts: PASS, FAIL, BLOCKED (needs an owner action or real access), NOT_APPLICABLE (outside this release scope).

| AC | Requirement | Test IDs and evidence | Expected | Actual | Verdict | Limitation | Reviewer action |
|---|---|---|---|---|---|---|---|
| A01 | R-01 | DATA-01..03 `tests/test_datasets.py`, `test_postgres.py`; SYS-01 | Equivalent imports, row errors, reproducible frozen hash | As expected, checksum recomputed independently | PASS | Small fixtures | Confirm limits suit your data |
| A02 | R-02 | EVAL-01..02 `test_evaluation.py`; SYS-02 | Scores and aggregates match independent oracles | 9 hand-chosen outputs and an independent re-implementation agree | PASS | Two task types | Review the hand table |
| A03 | R-03 | MOCK-01..03 `test_t02_*`, browser journeys | Every failure kind recorded, provenance visible | As expected | PASS | Repeat disagreement belongs to T07 | None |
| A04 | R-04 | JOB-01..05 `test_t02_*`; SYS-03, SYS-06, SYS-07 | Idempotent creation, cancel stops sends, no resend after a crash | One experiment from six concurrent submits. Killed worker: each case sent once, one hold | PASS | One worker by design | None |
| A05 | R-05 | BUD-01..04 `test_t06_financial.py`, `test_t12_workspace.py`; SYS-04, SYS-07 | Cap respected, holds, one settlement, retries and judge counted | Independent SQL ledger checks pass. Judge has its own ledger | PASS (simulated and stand-in money) | No real charge observed | Real provider preflight: see A21 |
| A06 | R-06 | BASE-01..02 `test_t03_*`; browser | Explicit approval only, history kept | As expected | PASS | Actor text is operator supplied, the access trail records the token identity | None |
| A07 | R-07 | CMP-01..02 `test_t03_*`; browser | Case classes visible, incompatible pairs rejected | Application and model cohorts compared separately, cross-mode refused | PASS | Comparisons are not stored | None |
| A08 | R-08 | GATE-01..02, CI-01 `test_t03_*`; SYS-05; demo | 0, 10, 20, 30 and replay | PASS, FAIL, INCONCLUSIVE with identical API and CLI digests | PASS | CI on GitHub was not run for this unpushed branch | Push and check the workflows |
| A09 (keyless) | R-09 | UI-01, UI-03, UI-04 `web/e2e/workspace.spec.ts`; REP tests | Import to export from the interface, states, parity with CLI | 11 journeys pass. CLI replay matches the interface | PASS | Chrome only. Not every state of every screen is asserted | Try the workspace yourself |
| A09 (UI-02, real) | R-09 | UI-02 | Both target kinds with an approved real pilot | Both kinds pass against stand-ins (`web/e2e/targets.spec.ts`) | BLOCKED | Stand-ins only | Approve the pilot |
| A10 | R-10 | OBS-01..03 `test_t04_*`; SYS-08 | Local hierarchy, export status, results unchanged by outage | As expected. The earlier controlled Langfuse JP evidence stays as accepted in T04 | PASS | No new external export in this audit | None |
| A11 (stand-in) | R-11 | HTTP-01..02, SEC-01 `test_http_target.py`, `test_t05_*`; browser | Refused destinations never connect, typed errors | As expected | PASS | Loopback and transport doubles | None |
| A12 (keyless) | R-12 | MODEL-01..02 `test_llm_gateway.py`, `test_t06_*` | Pinned prompt and model, unsupported options rejected, normalized usage and errors | As expected | PASS | Stand-in written from documentation | None |
| A12 (real contract) | R-12 | Opt-in live check | Real provider behavior | NOT RUN | BLOCKED | Billing, routing, privacy unverified | [Checklist](t06_live_verification_checklist.md) after approval |
| A13 | R-13 | STAB, STAT | Statistics | Not implemented | NOT_APPLICABLE (P1, T07) | | None |
| A14 (B) | R-14 | JUDGE-01, HUMAN-01 `test_t12_workspace.py`; browser | Advisory typed judge outcomes, authenticated append-only review | Scripted and stand-in judge, owner and reviewer chains, concurrency refused | PASS (keyless) | No real judge model, no calibration | Judge a rubric yourself |
| A15–A17 | R-15..17 | P1 and P2 | | Not implemented | NOT_APPLICABLE | | None |
| A18 | R-18 | SEC-01..03, UAT-01; SYS-09, SYS-10 | Secrets absent, least privilege, audit, approvals | As expected for the tested boundaries | PASS for the tested boundaries | No penetration test. UAT by the owner not done | Perform UAT |
| A19 | R-19 | SYS-01..11, PERF-01, BENCH-01 | Integration and UI/CLI end to end, oracles, replay, failure injection, measurements | SYS and PERF done ([performance](../delivery/performance_report.md), descriptive). BENCH-01 not run | BLOCKED | Required real-pilot rows open, no benchmark | Decide after the pilot |
| A20 | R-20 | DEL-01..03 | Clean setup, keyless demo, docs match build, claims traceable | Clean-clone verification recorded below | PASS for keyless delivery, acceptance pending | Database container start from an empty volume not re-verified in the clean room | Follow the setup guide on another machine |
| A21 (fixtures) | R-21 | PROV-01..03 | Independent fixture oracles, mock artifacts labelled, no cross-suite leakage | Evidence class shown on every view. Mock and stand-in never release eligible | PASS | | None |
| A21 (pilot) | R-21 | PILOT-01 | Approved budget, provider, endpoint and recorded real evidence | None | BLOCKED | No approval, no run | Approve data, models, budget and stage 1 |

## Defects found during this audit round, all fixed

| Severity | Defect | Found by | Regression test |
|---|---|---|---|
| Major | A paused run with a settled but rejected output could never be resumed | Reproduction of an audit hypothesis | `test_t06_blocker_audit.py` |
| Major | A judge budget approval could be reused without limit | Reviewer agent | `test_t12_workspace.py` |
| Major | Resume with an expired approval destroyed the pending cases | Reviewer agent | same |
| Major | Unknown external billing shown as zero, reconciled money missing from analytics | Reviewer agent | same |
| Major | Case view silently limited to the first 100 items | Reviewer agent | same |
| Minor | Form controls with unclear accessible names, narrow-screen overflow, wrong trace count | Browser tests | `web/e2e` |

A re-review of the fixes by another reviewer agent found no new Critical or Major defect, and its three actionable minor items were fixed in the audited build. No Critical or Major finding is known to be open. That statement reflects the checks listed here and nothing more.

## Clean-clone verification

On a fresh clone (`7aee37c`) with an empty environment: `uv sync`, secret generation, web build, migration to `0010_t12_review`, API and worker start, both roles signing in, the demo, Ruff, 614 tests, documentation check and 16 browser tests all succeeded. The running local PostgreSQL container was reused, so starting the container from an empty volume was not re-verified.
