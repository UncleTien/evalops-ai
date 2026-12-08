# Final acceptance report

**Disposition: NOT ACCEPTED. Implementation verified keyless. External verification blocked.** Only the owner can accept.

| Field | Value |
|---|---|
| Code build | `b29552b` on `feat/t12-functional-workspace`, not pushed. Later commits change documentation only |
| Date | 2026-12-08 |
| Environment | macOS 15, Apple M1, Python 3.13, PostgreSQL 16.15 in Docker on loopback, Google Chrome |
| Modes | scripted mock, loopback HTTP stand-in, loopback model stand-in, synthetic RAG reference application. No external model or application traffic |
| Results | pytest 652 passed, 0 failed, 0 skipped, 91% statement coverage. Browser 23 passed. Ruff clean. `alembic check` clean at `0012_t10_receipt`. pip-audit 66 packages, 0 vulnerable. npm audit 0. Demo PASS, FAIL, INCONCLUSIVE |
| Reviewer | The implementing assistant. No independent human or third-party review |

Result values: PASS (observed in the stated mode), PARTIAL, BLOCKED (needs an owner action or real access), NOT_RUN.

## Criteria

| ID | Expected behavior | Test method | Evidence | Result | Limitation |
|---|---|---|---|---|---|
| A01 | Equivalent imports, row errors, reproducible frozen hash | Unit and PostgreSQL tests, black-box audit | `test_imports.py`, `test_postgres.py`, `tests/system` | PASS | Small fixtures |
| A02 | Scores match independent oracles | Hand-written expected values | `test_evaluation.py`, `tests/system` | PASS | Two task types |
| A03 | Every failure kind recorded with provenance; repeat disagreement visible | Scripted mock scenarios | `test_t02_*`, stability test | PASS | Mock evidence |
| A04 | Idempotent creation, cancel, no resend after crash | Concurrency and killed-process tests | `test_t02_recovery.py`, `tests/system` | PASS | One worker by design |
| A05 | Cap respected, holds, one settlement, judge counted | SQL ledger invariants independent of the code | `test_t06_financial.py`, `test_t12_workspace.py` | PASS (simulated money) | No real charge observed |
| A06 | Explicit baseline approval with history | API and browser | `test_t03_*`, `web/e2e` | PASS | |
| A07 | Case classes visible, incompatible pairs rejected | API and browser | `test_t03_*`, `targets.spec.ts` | PASS | Comparisons not stored |
| A08 | Exit codes 0, 10, 20, 30 and replay | CLI processes, demo | `test_t03_cli.py`, `scripts/demo.py` | PASS | GitHub Actions not run for this branch |
| A09 | Reports agree, screens handle states | Browser journeys | `web/e2e` (23 tests) | PASS (keyless), BLOCKED (real pilot) | Chrome only |
| A10 | Local trace hierarchy, outage changes nothing | Fault injection | `test_t04_telemetry.py` | PASS | No new external export |
| A11 | Refused destinations never connect, typed errors | Transport doubles and loopback | `test_http_target.py`, `test_t05_*` | PASS | No real application |
| A12 | Pinned prompt and model, normalized usage and errors | Stand-in written from provider documentation | `test_llm_gateway.py`, `test_t06_*` | PASS (keyless), BLOCKED (real contract) | Billing, routing and privacy unverified |
| A13 | Flaky, consistent and infrastructure cases told apart; Wilson, McNemar, Holm and seeded bootstrap match known values; assumptions reported; replayable | Hand-derived oracles and stored-report replay | `test_t07_t11_methods.py`, `test_t07_t11_workflow.py` | PASS (mock) | Method choice awaits owner approval. No sample-size planning |
| A14 | Typed advisory judge, authenticated append-only review, blind labels, held-out split, agreement matches oracle | Role, blinding, immutability and agreement tests; browser | same files, `test_t12_workspace.py`, `analysis.spec.ts` | PARTIAL | No pairwise swap or self-preference study, no adjudication, no real human labels or judge model. Owner labels are marked as not blind |
| A15 | Injected faults map to the right stage; partial or conflicting traces abstain | Synthetic RAG application end to end | diagnosis test: 5 of 5 attributions correct, 2 abstentions, 0 wrong | PASS (synthetic) | Rules and faults were written by the same author, so the score shows rule behavior, not diagnostic accuracy on real systems |
| A16 | No ingestion without policy and consent; limit enforced; expiry removes content; only reviewed items reach a draft | Policy, privacy, expiry and trigger tests; browser | feedback tests, `analysis.spec.ts` | PASS (mechanism), BLOCKED (real policy) | Pattern-based redaction. A promoted dataset copy does not expire |
| A17 | Incompatible or unknown-cost runs excluded with reason; dominance and ties match fixtures; core works without an assistant | Oracle and API tests | pareto tests | PARTIAL | Assistant not built. No real cohort |
| A18 | Secrets absent, least privilege, audit, approvals | Direct requests as each role, secret scans | `test_t12_workspace.py`, workflow tests, scans below | PASS for tested boundaries | No penetration test |
| A19 | End-to-end with oracles, replay, failure injection, measurements | Black-box audit and performance script | `tests/system`, [performance](../delivery/performance_report.md) | BLOCKED | Real pilot rows open. No benchmark |
| A20 | Clean setup, keyless demo, documents match the build | Empty volume plus fresh clone | section below | PASS (keyless) | Same machine |
| A21 | Fixture evidence labelled, never release eligible | Views and gate tests | gate and browser tests | PASS (fixtures), BLOCKED (pilot) | |

## Database from an empty state

A separate Compose project with its own container, volume and port was started from nothing (no tables), migrated to head, and used for the full test suite, the demo, both sign-ins and the browser tests on a fresh clone. The development volume was not touched, and the temporary volume was removed afterwards. Done first on `05fe2c4` and repeated on `caa7f1b` (documentation on top of `b29552b`): head `0012_t10_receipt`, `alembic check` clean, web build, 652 tests, Ruff, documentation check, demo and 23 browser tests all succeeded from zero tables.

A backup and restore drill on the temporary database (`pg_dump -Fc`, `pg_restore`) kept the revision, 12 experiments, 101 attempts, 203 ledger events and 61 triggers.

## Security checks

| Check | Result |
|---|---|
| pip-audit (all locked packages) | 66 audited, 0 vulnerable |
| npm audit | 0 |
| Values of local secrets in tracked files or any commit | none of 5 found |
| Credential patterns in tracked files and added lines of all commits | none |
| gitleaks 8.30.1, full history, offline | 2 findings, both test identifiers (false positives). See the [audit](../delivery/final_project_audit.md) |

## Open items

- **Critical:** none known.
- **Major:** none known in code. External verification (real provider, real application, human review) is missing.
- **Minor:** secret-scan false positive that may fail CI on first push; items listed as PARTIAL above; no Python type checking.
