# Final acceptance report

**Disposition: NOT ACCEPTED. Implementation verified keyless. External verification blocked.** Only the owner can accept.

| Field | Value |
|---|---|
| Code build | `378d77b` on `feat/t12-functional-workspace`, not pushed. The commit that records these results changes documentation only |
| Date | 2026-12-09, pre-acceptance verification |
| Environment | macOS 15, Apple M1, Python 3.13, PostgreSQL 16.15 in Docker on loopback, Google Chrome |
| Modes | scripted mock, loopback HTTP stand-in, loopback model stand-in, synthetic RAG reference application. No external model or application traffic |
| Results | pytest 666 passed, 0 failed, 0 skipped, 91% coverage. Browser 23 passed. TypeScript check and production build, Ruff, documentation check, `uv lock --check`, `alembic check` at `0012_t10_receipt` all clean. pip-audit and npm audit: no known vulnerability. Demo and the five CI gate steps behaved as expected |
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
| A13 | Flaky, consistent and infrastructure cases told apart; Wilson, McNemar, Holm and seeded bootstrap match known values; assumptions reported; replayable | Hand-derived oracles and stored-report replay | `test_research_oracles.py`, `test_t07_t11_methods.py`, `test_t07_t11_workflow.py` | PASS (mock) | Method choice awaits owner approval. No sample-size planning |
| A14 | Typed advisory judge, authenticated append-only review, blind labels, held-out split, agreement matches oracle | Role, blinding, immutability and agreement tests; browser | same files, `test_t12_workspace.py`, `analysis.spec.ts` | PARTIAL | No pairwise swap or self-preference study, no adjudication, no real human labels or judge model. Owner labels are marked as not blind |
| A15 | Injected faults map to the right stage; partial or conflicting traces abstain | Synthetic RAG application end to end | diagnosis test: 5 of 5 attributions correct, 2 abstentions, 0 wrong | PASS (synthetic) | Rules and faults were written by the same author, so the score shows rule behavior, not diagnostic accuracy on real systems |
| A16 | No ingestion without policy and consent; limit enforced; expiry removes content; only reviewed items reach a draft | Policy, privacy, expiry and trigger tests; browser | feedback tests, `analysis.spec.ts` | PASS (mechanism), BLOCKED (real policy) | Pattern-based redaction. A promoted dataset copy does not expire |
| A17 | Incompatible or unknown-cost runs excluded with reason; dominance and ties match fixtures; core works without an assistant | Oracle and API tests | pareto tests | PARTIAL | Assistant not built. No real cohort |
| A18 | Secrets absent, least privilege, audit, approvals | Direct requests as each role, secret scans | `test_t12_workspace.py`, workflow tests, scans below | PASS for tested boundaries | No penetration test |
| A19 | End-to-end with oracles, replay, failure injection, measurements | Black-box audit and performance script | `tests/system`, [performance](../delivery/performance_report.md) | BLOCKED | Real pilot rows open. No benchmark |
| A20 | Clean setup, keyless demo, documents match the build | Empty volume plus fresh clone | section below | PASS (keyless) | Same machine |
| A21 | Fixture evidence labelled, never release eligible | Views and gate tests | gate and browser tests | PASS (fixtures), BLOCKED (pilot) | |

## Commands and environment of the clean verification

On a fresh clone of `378d77b`, with newly generated secrets and a separate Compose project whose volume was created empty and removed afterwards:

```
uv sync --locked --no-install-project        uv lock --check
alembic upgrade head | current | check       python scripts/check_docs.py
ruff check .                                 pytest -p no:cacheprovider --junitxml=... --cov=evalops
(cd web && npm ci && npm run typecheck && npm run build && npx playwright test && npm audit)
python scripts/demo.py                       python scripts/ci_audit.py <dir>
python scripts/ci_release_gate.py setup | gate pass | telemetry | gate critical-regression --expect 10
                                  | gate missing-required-evidence --expect 20   (--out gate-evidence)
```

There were no tables before migration. The only file left behind in the clone was the untracked `gate-evidence/` output.

The Python steps of CI (documentation check, Ruff, migrations, lockfile, full suite) were also run on `378d77b` in a `python:3.13-slim` Linux container on arm64: 666 passed. GitHub's runner is x86_64, and the web build was not repeated on Linux. **GitHub Actions has not run for this branch.**

A backup and restore drill from the previous round (`pg_dump -Fc`, `pg_restore`) kept revision, rows and triggers; it was not repeated.

## Security checks

| Check | Result |
|---|---|
| pip-audit, npm audit | no known vulnerability |
| Values of local secrets in tracked files or commits | none of 5 found (history on 2026-12-08, the new staged changes on 2026-12-09) |
| Gitleaks 8.24.3 (the version the CI action uses), offline, push range of 23 commits | **2 findings**: the Security job is expected to fail |
| Gitleaks 8.24.3, offline, full history of 70 commits | **3 findings** |

## Secret-scan findings

All three are rule `generic-api-key` on made-up test text. None is a credential. Each literal is already changed in later commits and exists only in history.

| Fingerprint | What it is | Published |
|---|---|---|
| `eb6d87a20d230725ae565f322f96a476af19fc13:tests/test_t07_t11_workflow.py:generic-api-key:362` | invented string testing redaction | no |
| `7cabbf3264a7220718dab9955a61a26b0c1c5d82:web/e2e/analysis.spec.ts:generic-api-key:127` | a rubric key | no |
| `5d5db751bff83ff11755d13b70cac5958bf2269d:tests/test_t06_pilot_rehearsal.py:generic-api-key:120` | a dataset key | yes, on `origin/feat/t06-real-llm-gateway` |

No ignore rule was added, scanning was not changed and history was not rewritten. Owner options: (a) allow exactly these fingerprints in `.gitleaksignore` (two for the push, three for a full-history scan; not tested); (b) publish a new branch of fresh commits that never contain the first two, which loses the detailed history; (c) accept a failing Secrets job.

## Pre-push readiness

- `origin/main` and `origin/feat/t06-real-llm-gateway` are ancestors of the branch: it can be pushed as a new branch without rewriting anything. No upstream is configured, no merge commits.
- Not ready for a green run: the secret scan, as above.
- Expected workflows on push: CI, Evaluation gate, Security. Browser tests are not part of CI.
- Unverified on GitHub: x86_64 Linux, the runner's preinstalled Node version, job duration within the 20-minute limit.
- Push, merge, release and deployment were not performed.

## Open items

- **Critical:** none known.
- **Major:** none known open in code. External verification (real provider, real application, human review) is missing.
- **Minor:** the secret-scan findings; a judge run over a corrupted dataset would stop the worker loop instead of failing the run (found by reading, not reproduced); `gate-evidence/` is not ignored by Git; items listed as PARTIAL above; no Python type checking.

## Owner decisions pending

Pilot approval; ADR-07 methods; T08 rubric, labels, thresholds and the [proposed studies](../designs/task-08.md); T10 privacy policy including [promoted copies](../designs/task-10.md); T11 [assistant scope](../designs/task-11.md); the secret-scan option; push permission; acceptance testing of the workspace.

## External verification blocked

Real model inference and billing, a real external application, real human labels, GitHub Actions for this branch, independent review.
