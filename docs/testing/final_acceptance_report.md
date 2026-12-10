# Final acceptance report

**Disposition: NOT ACCEPTED. Implementation verified keyless. External verification blocked.** Only the owner can accept.

| Field | Value |
|---|---|
| Code build | `6a22f02` on `feat/t12-functional-workspace`, not pushed. Commits after it change documentation only |
| Date | 2026-12-09, autonomous completion round |
| Environment | macOS 15, Apple M1, Python 3.13, PostgreSQL 16.15 in Docker on loopback, Google Chrome |
| Modes | scripted mock, loopback HTTP stand-in, loopback model stand-in, synthetic RAG reference application. No external model or application traffic |
| Results | pytest 701 passed, 0 failed, 0 skipped, 92% coverage of `evalops/` (lines and branches). Browser 25 passed. TypeScript check and production build, Ruff, mypy (37 files), documentation check, `uv lock --check`, `alembic check` at `0014_t08_pairwise` all clean. pip-audit (71 packages) and npm audit: no known vulnerability. Demo and the five CI gate steps behaved as expected |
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
| A08 | Exit codes 0, 10, 20, 30 and replay | CLI processes, demo | `test_t03_cli.py`, `scripts/demo.py` | PASS | The 2026-12-09 GitHub Actions run of `1ef0503` passed, see the last section. Earlier builds were not run on GitHub |
| A09 | Reports agree, screens handle states | Browser journeys, plus a visual audit of every page wide and narrow | `web/e2e` (27 tests incl. `visual.spec.ts`) | PASS (keyless), BLOCKED (owner UAT) | Chrome only. Screenshots reviewed by the assistant, not by the owner |
| A10 | Local trace hierarchy, outage changes nothing | Fault injection | `test_t04_telemetry.py` | PASS | No new external export |
| A11 | Refused destinations never connect, typed errors | Transport doubles and loopback | `test_http_target.py`, `test_t05_*` | PASS | No real application |
| A12 | Pinned prompt and model, normalized usage and errors | Stand-in written from provider documentation, one owner-approved live pilot | `test_llm_gateway.py`, `test_t06_*`, [live checklist](t06_live_verification_checklist.md) | PASS (keyless), PARTIAL (live pilot: 12 requests, contract met, open items) | Balance change unexplained, no serving provider for one model, 1 to 2 micro-USD cost differences, owner has not accepted |
| A13 | Flaky, consistent and infrastructure cases told apart; Wilson, McNemar, Holm and seeded bootstrap match known values; assumptions reported; replayable | Hand-derived oracles and stored-report replay | `test_research_oracles.py`, `test_t07_t11_methods.py`, `test_t07_t11_workflow.py` | PASS (mock) | Method choice awaits owner approval. No sample-size planning |
| A14 | Typed advisory judge, authenticated append-only review, blind labels, held-out split, swapped pairs, agreement matches oracle | Role, blinding, immutability, agreement and pairwise tests; browser | `test_t08_methods.py`, `test_t08_workflow.py`, calibration tests, `analysis.spec.ts` | PASS (mechanism), BLOCKED (human evidence) | Scripted judge and synthetic labels only. No approved rubric or thresholds. The judge configuration freeze (ADR-20) was added after this build, see the section at the end |
| A15 | Injected faults map to the right stage; partial or conflicting traces abstain | Synthetic RAG application end to end | diagnosis test: 5 of 5 attributions correct, 2 abstentions, 0 wrong | PASS (synthetic) | Rules and faults were written by the same author, so the score shows rule behavior, not diagnostic accuracy on real systems |
| A16 | No ingestion without policy and consent; limit enforced; expiry removes content; only reviewed items reach a draft | Policy, privacy, expiry, erasure and trigger tests; browser | `test_t10_erasure.py`, feedback tests, `analysis.spec.ts` | PASS (mechanism), BLOCKED (real policy) | Pattern-based redaction. Erasure does not reach exports, backups or provider copies |
| A17 | Incompatible or unknown-cost runs excluded with reason; dominance and ties match fixtures; core works without an assistant | Oracle and API tests | pareto tests | PARTIAL | Assistant not built. No real cohort |
| A18 | Secrets absent, least privilege, audit, approvals | Direct requests as each role, every API operation enumerated for credential and role checks, secret scans | `test_t12_workspace.py`, `test_security_surface.py`, workflow tests, scans below | PASS for tested boundaries | No penetration test |
| A19 | End-to-end with oracles, replay, failure injection, measurements | Black-box audit and performance script | `tests/system`, [performance](../delivery/performance_report.md) | BLOCKED | Real pilot rows open. No benchmark |
| A20 | Clean setup, keyless demo, documents match the build | Empty volume plus fresh clone | section below | PASS (keyless) | Same machine |
| A21 | Fixture evidence labelled, never release eligible | Views and gate tests | gate and browser tests | PASS (fixtures), BLOCKED (pilot) | |

## Commands and environment of the clean verification

On a fresh clone of `6a22f02`, with newly generated secrets and a separate Compose project whose volume was created empty and removed afterwards:

```
uv sync --locked --no-install-project        uv lock --check
alembic upgrade head | current | check       python scripts/check_docs.py
ruff check .                                 mypy
pytest -p no:cacheprovider --junitxml=... --cov=evalops
(cd web && npm ci && npm run typecheck && npm run build && npx playwright test && npm audit)
python scripts/demo.py                       python scripts/ci_audit.py <dir>
python scripts/ci_release_gate.py setup | gate pass | telemetry | gate critical-regression --expect 10
                                  | gate missing-required-evidence --expect 20   (--out gate-evidence)
```

There were no tables before migration and the clone was clean afterwards. The Python steps of CI (documentation check, Ruff, mypy, migrations, lockfile, full suite) were also run on `6a22f02` in a `python:3.13-slim` Linux container on arm64: 701 passed. GitHub runs x86_64, and the web build and browser tests were not repeated on Linux. **GitHub Actions has not run for this branch**, including the new browser job.

A backup and restore drill from an earlier round (`pg_dump -Fc`, `pg_restore`) was not repeated, and performance was not measured again on this build.

## Security checks

| Check | Result |
|---|---|
| pip-audit, npm audit | no known vulnerability |
| Gitleaks 8.24.3, offline, full history of 81 commits at `6a22f02` | 0 findings |
| Gitleaks 8.24.3, offline, the 44 commits not on the remote branch it was compared with | 0 findings |

The first scan attempt of this round read only part of the repository (a file permission error in the container), so its result was discarded. Both rows above come from a rescan of a readable clone. A planted control string was last shown to be detected at `9df782c`.

## Secret-scan findings

Before `9df782c` the scan reported 2 findings in the push range and 3 in full history. All three are rule `generic-api-key` on made-up test text. None is a credential. Each literal is already changed in later commits and exists only in history.

| Fingerprint | What it is | Published |
|---|---|---|
| `eb6d87a20d230725ae565f322f96a476af19fc13:tests/test_t07_t11_workflow.py:generic-api-key:362` | invented string testing redaction | no |
| `7cabbf3264a7220718dab9955a61a26b0c1c5d82:web/e2e/analysis.spec.ts:generic-api-key:127` | a rubric key | no |
| `5d5db751bff83ff11755d13b70cac5958bf2269d:tests/test_t06_pilot_rehearsal.py:generic-api-key:120` | a dataset key | yes, on `origin/feat/t06-real-llm-gateway` |

With the owner's approval of 2026-12-09, exactly these three fingerprints were added to `.gitleaksignore` in commit `9df782c`. No path, rule or pattern exclusion was added, scanning was not otherwise changed and history was not rewritten. The two older entries for commit `e1679f7` are unchanged. The [T06 acceptance summary](t06_acceptance_summary.md) says that the file holds only those two entries and that none was added for `5d5db75`: that was true for the T06 round and is superseded here.

## Pre-push readiness

- Nothing was pushed, merged, released or deployed.
- Expected workflows on push: CI (jobs for tests and browser journeys), Evaluation gate, Security.
- Unverified on GitHub: x86_64 Linux, the runner's Node and Chrome versions, job durations within the 20-minute limit, and the Secrets job.
- *Update, 2026-12-09:* the branch was pushed with the owner's permission and these workflows ran on `1ef0503`. See [GitHub Actions verification](#github-actions-verification-of-1ef0503-2026-12-09). The three bullets above record the state before that push.

## Open items

- **Critical:** none known.
- **Major:** none known open in code. External verification (real provider, real application, human review) is missing.
- **Minor:** an unexpected programming error still stops the worker process and no supervisor is provided; items marked PARTIAL or BLOCKED above; see [limitations](../delivery/limitations.md).

## Owner decisions pending

Pilot approval; ADR-07 methods; ADR-18 erasure semantics (product and legal); ADR-19 pairwise method, rubrics and thresholds, and people to label; ADR-20 freeze rules (exploratory runs allowed, exposure rule, owner-only held-out reports, no cap on configurations per held-out set); T10 privacy and retention policy; T11 [assistant scope](../designs/task-11.md); push permission; acceptance testing of the workspace.

## External verification blocked

Real model inference and billing, a real external application, real human labels, independent review. GitHub Actions ran for `1ef0503` (see the last section); its secret scan covered 20 of the 49 pushed commits.

## T08 judge configuration freeze (2026-12-09, ADR-20)

Code build `3a2191d` (commits `6954a81`, `3a2191d`) on `feat/t12-functional-workspace`, not pushed. The build and results table above describe `6a22f02` and are unchanged.

| Check | Result |
|---|---|
| Fresh clone, empty database, new secrets | pytest 715 passed, 0 failed, 0 skipped, 92% coverage of `evalops/`. Browser 25 passed. TypeScript check, build, Ruff, mypy (38 files), documentation check, `uv lock --check`, `alembic check` at `0015_t08_judge_config`, demo and the five gate steps clean. pip-audit and npm audit: no known vulnerability |
| New tests | `test_t08_judge_config.py` (13 tests) and a `0015` rollback test on an isolated database. Existing assertions were not weakened. One existing erasure fixture now asks for `held_out_percent: 0`, because it tests erasure and its random case could land in the held-out split |
| First clean browser run | Failed: the setup test of `targets.spec.ts` timed out after 60 seconds, 11 passed and 13 did not run. It followed two overlapping verification runs that I had stopped. A second clean run passed 25 of 25. The cause was not isolated, so intermittent slowness cannot be excluded |
| Not run on this build | GitHub Actions ran later on `1ef0503`, a documentation-only successor, see the last section. Any external request except package and image downloads and advisory queries |

**Secret scan of the freeze commits (2026-12-09).**

| Item | Result |
|---|---|
| Tool and mode | Gitleaks 8.24.3, offline with the network disabled, run on a read-only clone of HEAD `8192821` |
| Repository history | 0 findings. 85 commits reported as scanned |
| Range `3a2191d..8192821` | 0 findings (1 commit) |
| Commit count | The repository graph holds 86 commits and the scanner reported 85. The cause of the difference has not been established, so this record does not claim that all 86 commits were scanned and does not treat the difference as harmless |
| `.gitleaksignore` | Unchanged in the range. No new ignore fingerprint was introduced |

**Acceptance states, kept apart.**

| State | Now |
|---|---|
| Configuration freeze implemented | Yes |
| Configuration freeze tested | Yes, synthetic fixtures and the scripted judge only |
| Judge independently validated | No |
| Human rubric approved | No |
| Human labels available | No |

The freeze orders the work. It does not show that any judge is accurate or unbiased. T08 stays BLOCKED.

## GitHub Actions verification of `1ef0503` (2026-12-09)

This section records the first GitHub Actions run of this branch. It is separate from the local verification above. The branch was pushed with the owner's written permission. The evidence below comes from the run, job and step logs read afterwards through the API. Nothing was rerun.

**Workflows.** All three correspond to commit `1ef0503`, ran on `push`, as attempt 1, completed successfully, and had no failed, skipped, cancelled or retried job.

| Workflow | Run | Result |
|---|---|---|
| Security | 48230115314 | success |
| CI | 48230115344 | success |
| Evaluation gate | 48230115299 | success |

**Jobs.** All on `ubuntu-latest`, image Ubuntu 26.04.

| Job | Duration |
|---|---|
| Dependency audit (pip-audit) | 20 s |
| Secret scan (gitleaks) | 7 s |
| Tests (PostgreSQL 16.15) | 5 min 38 s |
| Browser journeys (Chrome) | 1 min 39 s |
| Keyless mock release gate | 44 s |

**Tests and coverage.**

| Metric | Result |
|---|---|
| Backend pytest | 715 passed, 0 failed, 0 errors, 0 skipped, 292.9 s |
| Playwright | 25 passed, 0 failed, 0 skipped, 0 did not run, about 1.2 min, no retry and no flaky report |
| Combined line and branch coverage | 92%, from the terminal table of `--cov=evalops` (6,592 statements, 1,768 branches) |
| Line coverage | 92.8%, from the CI summary |
| Migration head | `0015_t08_judge_config` on PostgreSQL 16.15 |

The two coverage figures measure the same `evalops` package in different ways: the terminal figure combines lines and branches, the summary figure counts lines only. They do not contradict each other.

**Static checks and audits, all successful in CI.** Documentation consistency, Ruff, mypy (38 files, no issues), TypeScript `tsc --noEmit`, Vite production build, `alembic check` (no new upgrade operations), `uv lock --check`, npm audit (0 vulnerabilities) and pip-audit (71 packages, 0 reported vulnerabilities). These are automated dependency and style checks. They are not a security certification or an independent security review.

**Evaluation gate.** The run confirmed the three expected outcomes: PASS with exit 0 (`all_rules_passed`), FAIL with exit 10 (`no-regressions:above_maximum`, `critical_regression`) and INCONCLUSIVE with exit 20 (`evidence_missing`, `metric_not_run`). This shows the gate returns the expected outcomes on its fixtures. It does not show that the gate rules never changed or that they were validated independently against earlier versions.

**Architecture.** The runner image is Ubuntu 26.04. Linux x86_64 is inferred from toolchain and container identifiers in the logs: `cpython-3.13.18-linux-x86_64-gnu`, a uv tool path containing `x86_64`, a cache key containing `x86_64-unknown-linux-gnu`, the Gitleaks cache `linux-x64` and PostgreSQL `x86_64-pc-linux-musl`. Direct `uname -m` confirmation was not recorded, so the architecture is not directly verified.

**Secret scan, with a scope limit.** GitHub Actions Gitleaks 8.24.3 completed successfully with zero findings over a 20-commit first-parent scan range. The action ran `--no-merges --first-parent caa7f1b^..1ef0503`. **The CI secret scan did not cover all 49 newly pushed commits.** It did not scan the whole repository history. `.gitleaksignore` was present during the scan.

- The earlier local offline scan reported zero findings over 85 scanned commits. It is separate from the GitHub Actions evidence and is not part of it.
- The repository graph held 86 commits at `8192821` and the scanner reported 85. The reason has not been established. One commit in the graph is a merge commit, so exclusion of merge commits may explain the difference; this is an unverified hypothesis.
- The 29 pushed commits older than `caa7f1b` were not covered by the CI scan. A local full-history scan on 2026-12-09 (gitleaks 8.24.3 offline in its container, `git` mode, 88 commits, 2.67 MB) reported no leaks and covers them, as local evidence only.

**Warnings and open limitations.**
- The Gitleaks action logged Node deprecation warnings `DEP0040` and `DEP0169`. They did not fail the workflow.
- The slow local browser run (a setup test timed out once) was never explained. The GitHub browser job passed without retries.
- The CI runner architecture was not confirmed with `uname -m`. The local development machine reports `arm64` (checked 2026-12-09), which says nothing about the runner.

**What this does and does not establish.** The workflows passed for commit `1ef0503`, a documentation-only successor of the verified code build `3a2191d`. No real provider, real application, human label or independent review is involved. No task changed status because of this run: T06 to T14 stay BLOCKED or WAITING_CONFIRMATION as listed in the handoff, and nothing is production ready.

## T06 live pilot evidence (2026-12-09)

The owner approved and ran the two-stage pilot of the [pilot plan](llm_pilot_plan.md) against OpenRouter in a separate disposable database. 12 requests (6 each for `mistralai/mistral-nemo` and `openai/gpt-4o-mini`) all settled with no retry, error, hold, overrun or budget breach. The returned model equalled the requested model in 12 of 12 attempts and all applicable metrics passed on the six synthetic cases. The ledger recorded 72 micro-USD.

Not established: the account balance fell by 0.000017869 USD against 0.000072 USD in the ledger (unexplained); mistral-nemo reported no serving provider; reported and computed cost differed by 1 to 2 micro-USD on 8 of 12 attempts; the optional gate and replay step was not run. Six synthetic cases say nothing about model quality. Per-item results are in the [live verification checklist](t06_live_verification_checklist.md). This does not accept T06, which stays BLOCKED until the owner records a written decision.

## GitHub Actions verification of `fa9ac5e` (2026-12-09)

The branch was pushed with the owner's permission (`c5e9a8c..fa9ac5e`, two documentation commits: `a6e53ed` and `fa9ac5e`). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs |
|---|---|---|---|---|
| CI | 48234205094 | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) |
| Security | 48234205096 | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) |
| Evaluation gate | 48234205164 | push | 1 | Keyless mock release gate |

All three runs concluded `success` on head `fa9ac5e`. Every job succeeded, none was skipped, cancelled or retried, and no step was skipped.

**What this does and does not establish.** The two commits change documentation only, so the result shows that they did not break the build or the gates. The test counts of this run were not read and no new code evidence is claimed. The CI Gitleaks scan covers the pushed commit range only. The full-history scan remains the local one of 2026-12-09. No task changed status.

## Autonomous QA baseline on `512a941` (2026-12-10)

A fresh clone of `512a941` with newly generated secrets, a separate Compose project, an empty volume and port 55499, run locally (not on GitHub). The development and pilot databases were not used.

| Check | Result |
|---|---|
| pytest | 715 passed, 0 failed, 0 errors, 0 skipped, 341.7 s, 92% coverage of `evalops` |
| Browser (Playwright, Chrome) | 25 passed, 1.2 min, no retry |
| Ruff, mypy (38 files), `tsc`, Vite build, documentation check, `uv lock --check` | clean |
| `alembic upgrade head` on an empty database | `0015_t08_judge_config`, `alembic check`: no new operations |
| Keyless demo and release gate | PASS (0), FAIL (10) and INCONCLUSIVE (20) as expected |
| pip-audit, npm audit | no known vulnerabilities |

The same clone was not re-run after the documentation corrections and the new migration test below. The non-database subset (344 tests) was re-run on the working tree before them and passed.

**Added.** [`tests/test_t08_migration_legacy_runs.py`](../../tests/test_t08_migration_legacy_runs.py) upgrades `0014 → 0015` over existing judge runs (one finished with settled opinions, one queued) on an isolated throw-away database. The runs and attempts are unchanged, they read as exploratory with no configuration, the queued one can still be cancelled, and the database still refuses to alter or delete them. This is the upgrade path the development database will take, tested on synthetic data and not on the development database itself. It passed together with the related migration, judge configuration and documentation tests (30 passed).

**Documentation defects found and corrected.** After the owner-approved T06 pilot of 2026-12-09, several pages still said that no real provider had ever been called (README, task plan, T06 requirements, T06 acceptance summary, pilot plan header, limitations, project report, portfolio, technical report, T13 matrix note, acceptance criteria note, handoff). They now state the pilot and its open items. No status changed.

**Not done in this round.** An independent numerical cross-check of the statistical methods against scipy and statsmodels was not run: installing those packages into a temporary environment was refused by the permission policy, and it was not retried. The existing oracles (defining equations and exhaustive enumeration) remain the evidence for T07. The development database was not migrated. No paid request was made.


## Autonomous QA round 2 on `f71b2f7` (2026-12-10)

Same method as above: a fresh clone, new secrets, a separate Compose project, an empty volume, local only (not on GitHub). All 22 steps of the verification script exited 0.

| Check | Result |
|---|---|
| pytest | 718 passed, 0 failed, 0 errors, 0 skipped, 342.6 s, 92% coverage of `evalops` |
| Browser (Playwright, Chrome) | 27 passed, 1.0 min, no retry |
| Ruff, mypy, `tsc`, build, documentation check, lock check, `alembic check` at `0015_t08_judge_config` | clean |
| Release gate exit codes | 0, 10 and 20 as expected |
| pip-audit, npm audit | no known vulnerabilities |

**Added in this round.**
- `web/e2e/visual.spec.ts`: opens all 14 navigation pages and one experiment detail page at 1280 and 390 px wide. It checks that each renders content, does not overflow sideways, raises no script error and gives every button, link, input and image a name. A second test opens an unknown route and an unknown experiment. The assistant also looked at the screenshots of the overview, the quality gates, the calibration page, the experiment detail at 390 px and the two error states. No layout defect was found. Cosmetic note: at 390 px the metrics and recent-runs tables are cut at the right edge and scroll inside their card.
- `tests/test_security_surface.py`: the test enumerates every `/v1` operation the API publishes (it requires more than 60) and each refuses a missing, wrong, wrong-scheme or bare token with 401. A manual probe of all 94 published operations, before the test was written, found the same. The set of operations a reviewer may write is pinned to the 11 human-judgement and read-only operations, and any other write returns 403. Changing a role rule makes the test fail (checked by temporarily adding `/v1/baselines` to the reviewer rule, then reverting).
- A product fix: a missing record (404) no longer offers a useless Retry button.

**Safe local probes that found nothing to fix.** Against a local API on a throw-away database: every operation needed a credential, the page sets a strict Content-Security-Policy (`default-src 'self'`, `frame-ancestors 'none'`), `nosniff` and no-referrer, no cross-origin access is granted (a foreign-origin preflight returned 405 with no allow-origin header), and malformed identifiers, SQL-like strings, out-of-range paging, extra fields, wrong types and invalid JSON all returned 422 with a typed code. The request limit is about 6 MB (413, already tested). Observation, not a defect: API responses carry no `Cache-Control: no-store`.

**Limits.** No penetration test, no accessibility audit beyond control names and focus tests, no mobile browser other than a narrow Chrome window, no Safari or Firefox, and the screenshots were reviewed by the assistant only. The development database was not migrated, no paid request was made, and nothing was pushed.

## GitHub Actions verification of `49def11` (2026-12-10)

The branch was pushed with the owner's permission (`fa9ac5e..49def11`, seven commits: documentation corrections, a migration test, a whole-API authentication test, a browser visual audit, one small interface fix and the QA records). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48455081952](https://github.com/UncleTien/evalops-ai/actions/runs/48455081952) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48455081956](https://github.com/UncleTien/evalops-ai/actions/runs/48455081956) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48455082272](https://github.com/UncleTien/evalops-ai/actions/runs/48455082272) | push | 1 | Keyless mock release gate | success |

Every job succeeded. None was failed, skipped, cancelled or rerun, and no step was unsuccessful.

**Read from the job logs.** pytest 718 passed in 246.7 s (the summary line shows no failed, error or skipped count), statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.2 min. npm audit found 0 vulnerabilities. The release gate gave exit 10 (FAIL) and exit 20 (INCONCLUSIVE) where expected.

**Limits of this evidence.**
- The pip-audit and Gitleaks results were confirmed from the job conclusions only. Their logs were not read line by line.
- The totals of 718 and 27 include tests that existed before this push. This push added three Python tests and two browser tests.
- The local fresh-clone baseline (718 passed, 27 browser tests) ran on `f71b2f7` and was not rerun on `49def11`. The later commits are documentation only.
- The runs show that the checks pass on GitHub runners. They are not an acceptance, a production-readiness statement or a release approval. No task changed status: T06 to T14 stay BLOCKED or WAITING_CONFIRMATION as in the handoff.

## GitHub Actions verification of `3e8b02c` (2026-12-10)

The branch was pushed with the owner's permission (`49def11..3e8b02c`, three documentation-only commits: the CI record for `49def11`, the owner acceptance readiness page, and the recording of the pilot budget approval IDs). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48458142933](https://github.com/UncleTien/evalops-ai/actions/runs/48458142933) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48458143049](https://github.com/UncleTien/evalops-ai/actions/runs/48458143049) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48458142987](https://github.com/UncleTien/evalops-ai/actions/runs/48458142987) | push | 1 | Keyless mock release gate | success |

Every job succeeded, none was skipped, cancelled or rerun, and no step in any job was unsuccessful.

**Read from the job logs.** pytest 718 passed in 242.3 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.**
- Only the result lines of the logs were read, not each log line by line.
- The commits change documentation only, so the run shows that they did not break the build or the gates. It adds no new code evidence. The 718 and 27 totals are the same as for `49def11`.
- The CI Gitleaks scan covers the pushed commit range only. The full-history scan remains the local one of 2026-12-09.
- The local fresh-clone baseline is still the one on `f71b2f7`.
- The runs are not an acceptance, a production-readiness statement or a release approval. No task changed status.

## GitHub Actions verification of `85ecf86` (2026-12-10)

The branch was pushed with the owner's permission (`3e8b02c..85ecf86`, one documentation-only commit: the record of the CI results of `3e8b02c`). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48459399739](https://github.com/UncleTien/evalops-ai/actions/runs/48459399739) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48459399895](https://github.com/UncleTien/evalops-ai/actions/runs/48459399895) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48459399743](https://github.com/UncleTien/evalops-ai/actions/runs/48459399743) | push | 1 | Keyless mock release gate | success |

Every job succeeded, none was skipped, cancelled or rerun, and no step in any job was unsuccessful.

**Read from the job logs.** pytest 718 passed in 271.1 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.6 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so the run shows that it did not break the build or the gates and adds no new code evidence. The totals of 718 and 27 are unchanged. The CI Gitleaks scan covers the pushed range only, and the local fresh-clone baseline is still the one on `f71b2f7`. The run is not an acceptance, a production-readiness statement or a release approval. No task changed status.

**About this chain of records.** Each record of a CI result is itself a commit that needs its own CI run. This entry is the last one planned. The CI results of the commit that carries it are not recorded.

## GitHub Actions verification of `e1d094d` (2026-12-10)

The branch was pushed with the owner's permission in two steps: `85ecf86..05b23d0` (the record of the CI results of `85ecf86`) and `05b23d0..e1d094d` (the read-only check of the pilot budget approval IDs). Both commits change documentation only. Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48461812836](https://github.com/UncleTien/evalops-ai/actions/runs/48461812836) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48461812890](https://github.com/UncleTien/evalops-ai/actions/runs/48461812890) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48461812887](https://github.com/UncleTien/evalops-ai/actions/runs/48461812887) | push | 1 | Keyless mock release gate | success |

Every job succeeded, none was skipped, cancelled or rerun, and no step in any job was unsuccessful. For the intermediate commit `05b23d0` the same check found CI [48460468633](https://github.com/UncleTien/evalops-ai/actions/runs/48460468633), Security [48460468641](https://github.com/UncleTien/evalops-ai/actions/runs/48460468641) and Evaluation gate [48460468665](https://github.com/UncleTien/evalops-ai/actions/runs/48460468665), all `success` on `push`, attempt 1, with no unsuccessful step.

**Read from the job logs of `e1d094d`.** pytest 718 passed in 201.1 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed. For `05b23d0`: 718 passed, 27 passed, 92%, the same gate exits.

**Limits of this evidence.** Only the result lines of the logs were read. The commits change documentation only, so the runs show that they did not break the build or the gates and add no new code evidence. The totals of 718 and 27 are unchanged. The CI Gitleaks scan covers the pushed range only, and the local fresh-clone baseline is still the one on `f71b2f7`. The runs are not an acceptance, a production-readiness statement or a release approval. No task changed status. The CI results of the commit that carries this entry are not recorded.

## GitHub Actions verification of `be0060d` (2026-12-10)

The branch was pushed with the owner's permission (`e1d094d..be0060d`, one documentation-only commit: the record of the CI results of `e1d094d` and `05b23d0`). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48462924675](https://github.com/UncleTien/evalops-ai/actions/runs/48462924675) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48462924843](https://github.com/UncleTien/evalops-ai/actions/runs/48462924843) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48462924717](https://github.com/UncleTien/evalops-ai/actions/runs/48462924717) | push | 1 | Keyless mock release gate | success |

Every job succeeded, none was skipped, cancelled or rerun, and no step in any job was unsuccessful.

**Read from the job logs.** pytest 718 passed in 229.2 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.3 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so the run shows that it did not break the build or the gates and adds no new code evidence. The totals of 718 and 27 are unchanged. The CI Gitleaks scan covers the pushed range only, and the local fresh-clone baseline is still the one on `f71b2f7`. The run is not an acceptance, a production-readiness statement or a release approval. No task changed status. The CI results of the commit that carries this entry are not recorded.

## GitHub Actions verification of `6524e3a` (2026-12-10)

The branch was pushed with the owner's permission (`12b15d1..6524e3a`, two documentation-only commits: the owner acceptance test script, and the `LICENSE` with the records of the owner's chosen target and licence). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48466016740](https://github.com/UncleTien/evalops-ai/actions/runs/48466016740) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48466016717](https://github.com/UncleTien/evalops-ai/actions/runs/48466016717) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48466016681](https://github.com/UncleTien/evalops-ai/actions/runs/48466016681) | push | 1 | Keyless mock release gate | success |

Every job succeeded, none was skipped, cancelled or rerun, and no step in any job was unsuccessful. The previous push (`12b15d1`) was checked the same way: CI [48464075125](https://github.com/UncleTien/evalops-ai/actions/runs/48464075125), Security [48464075085](https://github.com/UncleTien/evalops-ai/actions/runs/48464075085) and Evaluation gate [48464075066](https://github.com/UncleTien/evalops-ai/actions/runs/48464075066), all `success` on `push`, attempt 1, with no unsuccessful step.

**Read from the job logs of `6524e3a`.** pytest 718 passed in 229.9 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.2 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed. For `12b15d1`: 718 passed, 27 passed, 92%, the same gate exits.

**A gap in the process, stated plainly.** The local Gitleaks scan that is run before each push could not run before this push because the Docker daemon was stopped, and the push went ahead without it. Afterwards a pattern check of the pushed diff (the real OpenRouter key and operator token, key-shaped strings, local paths) found nothing, and the CI Gitleaks job, which scans the pushed range, reported no leaks. The local scan was not rerun.

**Limits of this evidence.** Only the result lines of the logs were read. The commits change documentation and add a licence file, so the runs show that they did not break the build or the gates and add no new code evidence. The totals of 718 and 27 are unchanged. The CI Gitleaks scan covers the pushed range only, and the local fresh-clone baseline is still the one on `f71b2f7`. The runs are not an acceptance, a production-readiness statement or a release approval. No task changed status. The CI results of the commit that carries this entry are not recorded.

## GitHub Actions verification of `61f498d` (2026-12-10)

The branch was pushed with the owner's permission (`6524e3a..61f498d`, one documentation-only commit that records the CI evidence of `6524e3a` and `12b15d1`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48467073082](https://github.com/UncleTien/evalops-ai/actions/runs/48467073082) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48467072984](https://github.com/UncleTien/evalops-ai/actions/runs/48467072984) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48467072990](https://github.com/UncleTien/evalops-ai/actions/runs/48467072990) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. **Not read this time:** the job logs could not be downloaded (HTTP error), so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only, and the last numbers read from logs are those of `6524e3a` above. CI success is not an acceptance and nothing was marked DONE.

## GitHub Actions verification of `885978e` (2026-12-10)

The branch was pushed with the owner's permission (`61f498d..885978e`, one documentation-only commit that records the CI evidence of `61f498d`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48467748885](https://github.com/UncleTien/evalops-ai/actions/runs/48467748885) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48467748812](https://github.com/UncleTien/evalops-ai/actions/runs/48467748812) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48467748701](https://github.com/UncleTien/evalops-ai/actions/runs/48467748701) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. Job logs were not read, so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only. CI success is not an acceptance and nothing was marked DONE.

## GitHub Actions verification of `e86efa1` (2026-12-10)

The branch was pushed with the owner's permission (`885978e..e86efa1`, one documentation-only commit that records the CI evidence of `885978e`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48468536264](https://github.com/UncleTien/evalops-ai/actions/runs/48468536264) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48468536296](https://github.com/UncleTien/evalops-ai/actions/runs/48468536296) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48468536323](https://github.com/UncleTien/evalops-ai/actions/runs/48468536323) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. Job logs were not read, so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only. CI success is not an acceptance and nothing was marked DONE.

## GitHub Actions verification of `e1d6152` (2026-12-10)

The branch was pushed with the owner's permission (`e86efa1..e1d6152`, one documentation-only commit that records the CI evidence of `e86efa1`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48469851218](https://github.com/UncleTien/evalops-ai/actions/runs/48469851218) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48469851356](https://github.com/UncleTien/evalops-ai/actions/runs/48469851356) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48469851394](https://github.com/UncleTien/evalops-ai/actions/runs/48469851394) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. Job logs were not read, so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only. CI success is not an acceptance and nothing was marked DONE.

## GitHub Actions verification of `bb7350b` (2026-12-10)

The branch was pushed with the owner's permission (`e1d6152..bb7350b`, one documentation-only commit that records the CI evidence of `e1d6152`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48471099183](https://github.com/UncleTien/evalops-ai/actions/runs/48471099183) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48471099214](https://github.com/UncleTien/evalops-ai/actions/runs/48471099214) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48471099184](https://github.com/UncleTien/evalops-ai/actions/runs/48471099184) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. Job logs were not read, so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only. CI success is not an acceptance and nothing was marked DONE.

## GitHub Actions verification of `0bff81a` (2026-12-10)

The branch was pushed with the owner's permission (`bb7350b..0bff81a`, one documentation-only commit that records the CI evidence of `bb7350b`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48472561268](https://github.com/UncleTien/evalops-ai/actions/runs/48472561268) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48472561130](https://github.com/UncleTien/evalops-ai/actions/runs/48472561130) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48472561220](https://github.com/UncleTien/evalops-ai/actions/runs/48472561220) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful. Job logs were not read, so no test count, coverage or gate exit code is quoted for this commit. The change is documentation only. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** Each record of CI evidence is itself a commit that needs its own CI run, so the chain cannot close. The owner asked to push this record and stop after checking it. The CI runs of the commit that carries this section are therefore not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `ca075a2` (2026-12-10)

The branch was pushed with the owner's permission (`1270499..ca075a2`, two commits: the MVP status in the handoff, and the T11 deterministic report explainer with its tests, ADR-21 and design note). This is the first push since `6524e3a` that changes code. The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48476948936](https://github.com/UncleTien/evalops-ai/actions/runs/48476948936) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48476949115](https://github.com/UncleTien/evalops-ai/actions/runs/48476949115) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48476949339](https://github.com/UncleTien/evalops-ai/actions/runs/48476949339) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `ca075a2`.** pytest 731 passed in 289.6 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.1 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed. The 731 equals the 718 of `f71b2f7` plus the 13 new tests (12 pure, 1 PostgreSQL), and matches the local run on the same tree.

**Limits of this evidence.** Only the result lines of the logs were read. The browser suite does not exercise the new route (no web file changed). The explainer adds no model-quality evidence. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `857f23f` (2026-12-10)

The branch was pushed with the owner's permission (`969cba7..857f23f`, one documentation-only commit: the T06 billing reconciliation checklist for the owner). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs. The CI runs of `969cba7` (CI 48478145975, Security 48478145932, Evaluation gate 48478145954) were read the same way and also succeeded with the same results.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48479414510](https://github.com/UncleTien/evalops-ai/actions/runs/48479414510) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48479414594](https://github.com/UncleTien/evalops-ai/actions/runs/48479414594) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48479414725](https://github.com/UncleTien/evalops-ai/actions/runs/48479414725) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `857f23f`.** pytest 731 passed in 295.7 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.3 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed. For `969cba7`: 731 passed in 232.7 s, 92%, 27 passed, the same audit and gate results.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so the run shows that it did not break the build or the gates and adds no new code evidence. The T06 billing discrepancy is not touched by it and stays unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `1f68102` (2026-12-10)

The branch was pushed with the owner's permission (`857f23f..1f68102`, one documentation-only commit that records the CI evidence of `857f23f` and `969cba7`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48488470760](https://github.com/UncleTien/evalops-ai/actions/runs/48488470760) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48488470699](https://github.com/UncleTien/evalops-ai/actions/runs/48488470699) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48488470724](https://github.com/UncleTien/evalops-ai/actions/runs/48488470724) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `1f68102`.** pytest 731 passed in 240.3 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.2 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `a09013f` (2026-12-10)

The branch was pushed with the owner's permission (`1f68102..a09013f`, one documentation-only commit that records the CI evidence of `1f68102`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48489358102](https://github.com/UncleTien/evalops-ai/actions/runs/48489358102) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48489358079](https://github.com/UncleTien/evalops-ai/actions/runs/48489358079) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48489358213](https://github.com/UncleTien/evalops-ai/actions/runs/48489358213) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `a09013f`.** pytest 731 passed in 225.4 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `b0b148d` (2026-12-10)

The branch was pushed with the owner's permission (`a09013f..b0b148d`, one documentation-only commit that records the CI evidence of `a09013f`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48490383505](https://github.com/UncleTien/evalops-ai/actions/runs/48490383505) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48490383561](https://github.com/UncleTien/evalops-ai/actions/runs/48490383561) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48490383516](https://github.com/UncleTien/evalops-ai/actions/runs/48490383516) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `b0b148d`.** pytest 731 passed in 207.7 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `49a9d16` (2026-12-10)

The branch was pushed with the owner's permission (`b0b148d..49a9d16`, one documentation-only commit that records the CI evidence of `b0b148d`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48492488020](https://github.com/UncleTien/evalops-ai/actions/runs/48492488020) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48492487984](https://github.com/UncleTien/evalops-ai/actions/runs/48492487984) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48492488087](https://github.com/UncleTien/evalops-ai/actions/runs/48492488087) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `49a9d16`.** pytest 731 passed in 295.5 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.4 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `089ea5e` (2026-12-10)

The branch was pushed with the owner's permission (`49a9d16..089ea5e`, one documentation-only commit that records the CI evidence of `49a9d16`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48493919645](https://github.com/UncleTien/evalops-ai/actions/runs/48493919645) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48493919893](https://github.com/UncleTien/evalops-ai/actions/runs/48493919893) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48493919670](https://github.com/UncleTien/evalops-ai/actions/runs/48493919670) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `089ea5e`.** pytest 731 passed in 290.5 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.4 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `eb685bc` (2026-12-10)

The branch was pushed with the owner's permission (`089ea5e..eb685bc`, one documentation-only commit that records the CI evidence of `089ea5e`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48494929545](https://github.com/UncleTien/evalops-ai/actions/runs/48494929545) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48494929379](https://github.com/UncleTien/evalops-ai/actions/runs/48494929379) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48494929384](https://github.com/UncleTien/evalops-ai/actions/runs/48494929384) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `eb685bc`.** pytest 731 passed in 280.9 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `172c0ee` (2026-12-10)

The branch was pushed with the owner's permission (`eb685bc..172c0ee`, one documentation-only commit that records the CI evidence of `eb685bc`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48496058442](https://github.com/UncleTien/evalops-ai/actions/runs/48496058442) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48496058488](https://github.com/UncleTien/evalops-ai/actions/runs/48496058488) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48496058426](https://github.com/UncleTien/evalops-ai/actions/runs/48496058426) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `172c0ee`.** pytest 731 passed in 260.6 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `548fab2` (2026-12-10)

The branch was pushed with the owner's permission (`172c0ee..548fab2`, one documentation-only commit that records the CI evidence of `172c0ee`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48497390600](https://github.com/UncleTien/evalops-ai/actions/runs/48497390600) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48497390709](https://github.com/UncleTien/evalops-ai/actions/runs/48497390709) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48497390728](https://github.com/UncleTien/evalops-ai/actions/runs/48497390728) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `548fab2`.** pytest 731 passed in 257.2 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.4 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `71d80d2` (2026-12-10)

The branch was pushed with the owner's permission (`548fab2..71d80d2`, one documentation-only commit that records the CI evidence of `548fab2`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48498311761](https://github.com/UncleTien/evalops-ai/actions/runs/48498311761) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48498311591](https://github.com/UncleTien/evalops-ai/actions/runs/48498311591) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48498311672](https://github.com/UncleTien/evalops-ai/actions/runs/48498311672) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `71d80d2`.** pytest 731 passed in 297.5 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.7 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `9dc267e` (2026-12-10)

The branch was pushed with the owner's permission (`71d80d2..9dc267e`, one documentation-only commit that records the CI evidence of `71d80d2`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48499544454](https://github.com/UncleTien/evalops-ai/actions/runs/48499544454) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48499544561](https://github.com/UncleTien/evalops-ai/actions/runs/48499544561) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48499544463](https://github.com/UncleTien/evalops-ai/actions/runs/48499544463) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `9dc267e`.** pytest 731 passed in 281.9 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.6 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `674ea46` (2026-12-10)

The branch was pushed with the owner's permission (`9dc267e..674ea46`, one documentation-only commit that records the CI evidence of `9dc267e`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48502723383](https://github.com/UncleTien/evalops-ai/actions/runs/48502723383) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48502723395](https://github.com/UncleTien/evalops-ai/actions/runs/48502723395) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48502723347](https://github.com/UncleTien/evalops-ai/actions/runs/48502723347) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `674ea46`.** pytest 731 passed in 277.0 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.1 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

## GitHub Actions verification of `8d2c537` (2026-12-10)

The branch was pushed with the owner's permission (`674ea46..8d2c537`, one documentation-only commit that records the CI evidence of `674ea46`). The local secret scan ran before the push (Gitleaks, pushed range only, "no leaks found"). Read through the GitHub API, read only, including the result lines of the job logs.

| Workflow | Run | Event | Attempt | Jobs | Conclusion |
|---|---|---|---|---|---|
| CI | [48504175567](https://github.com/UncleTien/evalops-ai/actions/runs/48504175567) | push | 1 | Tests (PostgreSQL 16.15), Browser journeys (Chrome) | success |
| Security | [48504175324](https://github.com/UncleTien/evalops-ai/actions/runs/48504175324) | push | 1 | Dependency audit (pip-audit), Secret scan (gitleaks) | success |
| Evaluation gate | [48504175423](https://github.com/UncleTien/evalops-ai/actions/runs/48504175423) | push | 1 | Keyless mock release gate | success |

Every job succeeded and no step in any job was unsuccessful.

**Read from the job logs of `8d2c537`.** pytest 731 passed in 292.2 s, statement coverage of `evalops` 92%. Playwright in Chrome 27 passed in 1.5 min. npm audit 0 vulnerabilities. pip-audit "no known vulnerabilities in the audited packages". Gitleaks "no leaks found". The release gate gave PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) as designed.

**Limits of this evidence.** Only the result lines of the logs were read. The commit changes documentation only, so it adds no new code evidence. The T06 billing discrepancy is untouched and unexplained. CI success is not an acceptance and nothing was marked DONE.

**End of the record chain.** The CI runs of the commit that carries this section are not recorded in the repository; they are in the GitHub Actions history.

