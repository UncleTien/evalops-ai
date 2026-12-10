# CI/CD design

**Status** — T03 implements the Platform CI and the keyless AI Evaluation Gate. Later stages are proposals tied to the tasks that create real build artifacts. The user authorized GitHub Actions in the T03 message (ADR-11).

Two different things are called CI/CD here and must not be mixed up.

| Pipeline | Question it answers | Subject |
|---|---|---|
| Platform CI/CD | Is the EvalOps AI source code correct and secure? | This repository |
| AI Evaluation CI/CD | May this AI candidate be released? | An AI application, judged by EvalOps AI as the gate |

## Platform CI (T03, implemented)

| Workflow | Jobs | Notes |
|---|---|---|
| `ci.yml` | Ruff lint, mypy type check, locked install, ephemeral PostgreSQL service, migrations, `alembic check`, lock check, full pytest with JUnit and coverage, summary | A skipped test fails the job, so required PostgreSQL tests cannot be silently skipped. A missing database fails `wait_for_db.py`. |
| `ci.yml`, job `browser` | Web build and the Playwright journeys against their own throw-away API, worker, stand-ins and database | Uses the Chrome of the runner image. Added 2026-12-09 and not yet run on GitHub. |
| `security.yml` | gitleaks secret scan over full history, `pip-audit` on the locked runtime dependencies | The audit script reports CLEAN, VULNERABLE or SCANNER_ERROR. A scanner error never counts as clean. |
| `evaluation-gate.yml` | Real EvalOps CLI: load fixture, register policy, run baseline, explicit fixture approval, run candidates, gate, replay | See below. |

Common controls: triggers are `push` on `feat/**`, `fix/**`, `docs/**`, `pull_request` to `main` and `workflow_dispatch`. No `pull_request_target`, no schedule, no repository secrets (only the built-in `GITHUB_TOKEN` for the scanner). Workflow permissions are `contents: read`. Every third-party action is pinned to a commit SHA with the version in a comment. `persist-credentials: false` on checkout. Concurrency cancels superseded runs of the same ref. Timeouts are 10 to 20 minutes. Artifacts are kept 7 days. PostgreSQL is `postgres:16.15-alpine` pinned by index digest, with throwaway credentials that exist only inside the job. The operator token is generated per run and masked. Nothing calls a model or a paid service. `tests/test_t03_workflows.py` checks these properties statically. Static checks prove configuration, not that a run passed.

Security follow-up (T04): every pinned SHA was compared with the upstream tag ref and matches (checkout v7.0.1, upload-artifact v7.0.2, setup-uv v10.4.2, gitleaks-action v3.0.0). The gitleaks action uploads a SARIF artifact with a one-year default retention that cannot be shortened, so `GITLEAKS_ENABLE_UPLOAD_ARTIFACT` is now `false` and findings stay in the job log. Three earlier SARIF artifacts from clean scans (no findings) exist with that retention and were not deleted. The dependency audit now covers runtime and dev dependencies (66 packages). The gitleaks action is under the GITLEAKS-ACTION end-user licence, free for personal accounts, a licence is needed for organizations. The evaluation-gate workflow also runs a keyless telemetry smoke test and no workflow needs Langfuse credentials.

Not verified or not covered (earlier note, now resolved above): the gitleaks action's SARIF retention. Branch protection cannot be enabled on this account plan (see below). No Windows or macOS runner and no matrix, because the supported runtime is one Linux container stack.

## AI Evaluation Gate (T03, implemented)

`scripts/ci_release_gate.py` drives the CLI only, so the CI path and the operator path are the same code.

1. Load `tests/fixtures/t03_cases.json` as a frozen version.
2. Register `ci/gate-policy.fixture.json` (a **fixture** policy, never a user-approved release policy).
3. Run the baseline experiment on the scripted mock and approve it explicitly with purpose `test-fixture-setup`. This is test setup, not a human release approval.
4. Candidate scenarios: `pass` must exit 0 and the workflow step fails otherwise. `critical-regression` must exit 10 and `missing-required-evidence` must exit 20, checked with `--expect`, which succeeds only on that exact code, so normal CI does not always fail while blocking verdicts are still proven.
5. Every report is replayed from stored evidence. Artifacts (JSON, HTML, experiment summaries) are scanned for the token and database URL before upload.

Exit codes: 0 PASS, 10 FAIL, 20 INCONCLUSIVE, 30 invalid configuration, rejected comparison or system error. Only 0 is a successful release gate. A PASS under a fixture policy on mock evidence has `release_eligible: false` with explicit blockers.

## Branch protection (recommended, not enabled)

**User decision (T04):** the repository stays Private, GitHub Pro is not purchased and the manual merge gate in AGENTS.md replaces enforced branch protection. No GitHub-enforced protection exists. *Update 2026-12-10: the owner made the repository public. GitHub now offers branch protection for it, but none is configured; the manual merge gate still applies.*


GitHub returned 403 ("Upgrade to GitHub Pro or make this repository public") for branch protection and rulesets on this private repository, so protection could not be enabled or verified. Recommended once the plan allows: require a pull request, require the checks `Tests (PostgreSQL 16.15)`, `Secret scan (gitleaks)`, `Dependency audit (pip-audit)` and `Keyless mock release gate`, require an up-to-date branch, block force pushes and deletion, and keep the maintainer able to merge (no "include administrators" lockout for a solo project). Until then acceptance relies on the documented workflow: no merge to `main` before the user accepts.

## Delivery roadmap

| Stage | Adds | Condition |
|---|---|---|
| T03 | Platform CI, security checks, keyless gate | done |
| T04 | Observability integration verification (isolated Langfuse sandbox) | needs its own approval and credentials policy |
| P0-B | Frontend lint, type check, build, tests and backend/frontend integration | only when the frontend exists |
| T13 | Full-system CI verification and independent audit evidence | after P0-B |
| T14 | Reproducible packaging and an approved release workflow | needs real build artifacts and user approval for any publishing |

No deploy, image publish, package publish or GitHub Release is automated. No placeholder workflow that always passes is added. The repository was Private; the owner made it Public on 2026-12-10.

## Cost control

Linux runners only, one job per workflow, cached uv dependencies, superseded runs cancelled, 7 day artifact retention, no schedules. One push consumed roughly 5 billable job-minutes in the first run (about 1.2 CI, 0.8 gate, 0.3 security, each rounded up per job). Private repositories on the free GitHub plan include a monthly allowance of Actions minutes. This was not confirmed for this account because the billing API was not accessible.
