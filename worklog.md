# Worklog

Append-only execution history. Corrections are new entries.

## 2026-12-07 ICT · T00 · Documentation initialization

- **Objective and scope** — Inspect new workspace, read reference sources/tests and ecosystem docs, propose architecture, priorities, experiment methodology and tracked tasks. Markdown only.
- **Actions** — Workspace read via `pwd`, `git status --short --branch`, `rg --files`, `ls -la`. Initial directory empty, Git reported no repository. Read attachment and relevant skills. Browser opened repository root and official sources. Shell `git ls-remote` failed DNS in default sandbox, GitHub deep-path web fetch unavailable. Approved network path for `git clone --depth 1 --branch main` into /tmp succeeded. Used `git log -1`, `git ls-tree -r --name-only HEAD`, `git ls-files`, `rg`, `sed` and `cat` for source and license inventory.
- **Reference verification** — main at 8943cfaabc5ea88a9216701841435b680211d248. `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q --noconftest -p no:cacheprovider backend/tests/test_workflow_static.py` gave **9 passed in 0.11s**. Existing environment probe with `python3 -c 'import fastapi,sqlalchemy,pydantic,httpx,jsonschema,cryptography'` stopped on missing FastAPI. Full runtime/E2E/deploy remain UNVERIFIED. No dependencies installed. [Source audit](docs/research/reference_project_analysis.md)
- **Created** — README.md, AGENTS.md, handoff.md, worklog.md, docs BRD/Scope/Task Plan/Architecture/Decisions, four research, four evaluation, two testing files, and 12 requirement plus 12 design files. Existing files modified: none.
- **Decisions** — P0 keyless mock vertical slice, explicitly approved immutable baselines, strict evidence-aware gate, paired methodology for P1, budget reservations and Langfuse trace ownership proposed. No ADR approved.
- **Actual benchmarking and cost** — N/A. T00 is documentation-only and no benchmark data or runs were authorized. 0 model/judge/embedding calls, USD 0 inference cost.
- **Remaining work and status** — T00 WAITING_CONFIRMATION for review/acceptance after document checks. T01–T11 NOT_STARTED. Update only on approval. [Handoff](handoff.md) · [Acceptance](docs/testing/acceptance_criteria.md)

## 2026-12-07 ICT · T00 · Documentation audit checkpoint

- **Objective and scope** — Reconcile document structure, proposed decisions, cross-references and the exact extent of reference evidence.
- **Actions** — Ran a temporary read-only Markdown audit with `python3 evalops-doc-audit.py (temporary local copy)`. Corrected the audit's Markdown header filtering and added missing R-03/A03 mapping to T03 requirements and design. Re-ran all checks. Reviewed scope, ownership, evaluation rules and claims against pinned source and official documentation.
- **Test evidence** — DOC-01 verified 43 Markdown files and all 12 requirement/design pairs. DOC-02 verified 179 internal links and 19 mapped requirements/acceptance criteria with test IDs. DOC-03 verified 14 dependency edges, no cycle and no approved ADR. DOC-04 matched P0 release, metrics and costs to the evaluation protocol and identified E1–E7. DOC-05 checked 17 source entries, verified the reference snapshot and runtime limitations.
- **Additional reference checks** — Ran four independent asserts via `runpy.run_path` on pure `stats.py` and `sampling.py` modules in the temporary clone. All passed. Confirmed Wilson, two aggregate z-test outcomes and mixed pass/error flakiness. See the source audit for input and outcome.
- **Changed during checkpoint** — Added the missing mapping, refined wording and synchronized evidence in handoff, worklog and reference analysis.
- **Benchmark and API usage** — N/A for documentation checks. No benchmark created or run, 0 inference requests, USD 0.
- **Remaining work and status** — WAITING_CONFIRMATION. T01 remains NOT_STARTED pending user acceptance, architecture approval and task authorization.

## 2026-12-07 ICT · T00.1 · Documentation review and scope refinement

- **Authority and scope** — User T00.1 review affirms the named stack/direction, keyless A and functional B, mock-first, independent implementation and benchmark separation. Markdown refinements only. T00 remains WAITING_CONFIRMATION and T01–T14 remain NOT_STARTED.
- **Changes** — Revised BRD, scope, dependencies, scoped ADRs, architecture, evaluation and testing. Added functional workspace design and pairs for T12 B integration/pilot, T13 independent audit and T14 delivery. Existing IDs preserved. Proposed one provider, a bounded HTTP contract, an advisory basic Judge and local sink for keyless A with separate Langfuse proof.
- **Audit method** — Ran `python3 evalops-t001-audit.py (temporary local copy)` using the pre-change file hashes, task/spec/AC tables and Mermaid graph. Updated the audit to read the approval status table separately from the open decision table. Manually reconciled A/B exit gates, missing evidence, queue recovery, UI scope, research claims and final delivery.
- **Actual results** — DOC-01–DOC-06 pass. 50 Markdown files, 15 requirement/design pairs, 202 internal links, 22 requirement/acceptance mappings, 18 dependency edges and no cycles. UI has 15 screen functions. ADR state is six scoped APPROVED rows and three PROPOSED rows. Seven Markdown files created, 38 modified, zero deleted. Original reference analysis and source ledger are byte-identical to T00. Prior 9 static tests and 4 smoke assertions are historical evidence. Reference tests were not repeated.
- **Repository and cost** — Workspace remains outside Git. Existing .DS_Store preserved. No application changes or benchmark runs. USD 0 inference cost.
- **Next gate** — T00 acceptance and explicit authorization for local Git preparation and T01 Engine Verification Suite fixture work. Provider/benchmark approvals remain later gates.

## T01 · Authorization

User acceptance evidence is the T01 authorization message §1, 2026-12-07 ICT. T00 is DONE. The user explicitly authorized local Git initialization, T01 implementation, project-local dependencies, local PostgreSQL, controlled engine fixtures and tests. T02–T14 and official EvalBench remain outside execution authorization. Git `main` was initialized with no commit or remote.

## T01 · Implementation and verification

- **Foundation** — Git `main` initialized locally. Project structure, `.gitignore`, secret-free `.env.example`, `pyproject.toml`, `uv.lock`, app configuration and Alembic added. No commit or remote. `uv sync --python /usr/local/bin/python3 --no-install-project` installed 34 packages into `.venv`. Direct pinned versions include FastAPI 0.165.2, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.9, jsonschema 4.26.0, rfc8785 0.1.4, Uvicorn 0.55.0, pytest 9.2.0 and httpx 0.29.0.
- **Implementation** — Added `evalops/{api,database,datasets,evaluation}.py` and package init. Registry versions store bounded immutable JSONB manifests. Strict adapters support JSON, JSONL and CSV with atomic commits, canonical digests and split/duplicate checks. DB triggers protect version content against ordinary UPDATE/DELETE/TRUNCATE. Operators freeze by expected checksum. Read/evaluate paths verify integrity, and result payloads pin metric and scoring spec versions. Fixtures and automated tests live under `tests/`. Updated README, handoff, task plan, T01 requirements/design, metrics, acceptance evidence and this log.
- **PostgreSQL** — Temporary PostgreSQL 16.9 bundle in a private directory. The initial sandboxed bootstrap failed at shared-memory creation. An approved local process started a cluster listening on a mode-0700 Unix socket only. Created `evalops_dev` and disposable `evalops_test_t01*` databases. `.venv/bin/python -m alembic upgrade head`, `alembic current` and `alembic check` verified dev is at `0001_t01` with no new upgrade operations. Integration suite migrated clean test DB, verified tables/triggers, downgraded to base and upgraded again.
- **Verification commands** — `.venv/bin/python -m pytest tests/test_imports.py tests/test_evaluation.py -q` initially failed collection before implementation. The last unit slice yielded 47 passed. With `EVALOPS_TEST_DATABASE_URL` set to the new isolated database `evalops_test_t01_verify`, `.venv/bin/python -m pytest -q` yielded **60 passed, 1 warning in 0.76s**. Tests comprise 24 import units, 23 metric/aggregation units and 13 PostgreSQL/API tests. 0 failed, skipped or not run. The warning is Starlette's deprecation notice for using httpx with TestClient.
- **Review and corrections** — A separate agent conducted a read-only internal logic review. Fixed large integral floats that did not round-trip safely through JSONB, canonically equivalent Unicode comparisons, approved empty aliases and missing scoring-spec pinning. Added bounds and cross-family near-duplicate tests. An initial real PostgreSQL test found two timezone strings for the same concurrent freeze instant. Normalized API timestamps to UTC and re-ran on a clean database. Checked formulas, exclusions/denominators, provenance, DML guards, rollback, request limits, error redaction and no dataset review claims. This is an internal review, not an external audit.
- **Design boundaries** — Atomic imports allocate new draft versions. Checksum covers canonical content and spec, excluding ID/version sequence/state/timestamps. Inline schemas exclude references and regex. The private single-operator API and trusted database DDL role are local development boundaries. Near-duplicate warnings are heuristic. Test and dev database files are isolated in temporary storage.
- **Cost and status** — No paid API, official benchmark, external deployment or T02 execution. USD 0 inference expense. T01 WAITING_CONFIRMATION.
- **Development-entry smoke** — Started `.venv/bin/python -m uvicorn evalops.api:create_app --factory` on a temporary 127.0.0.1 port. OpenAPI returned 200, registry without the token returned 401, and the authenticated empty dev registry returned 200. Stopped the smoke server. The local PostgreSQL cluster remains available.

## T01 · Pre-acceptance technical audit and Git setup

- **Audit** — Separate internal reviewer inspected the implementation and contract. Reproduced the `multipleOf` decimal discrepancy before correcting shared validation. Added a safe 409 for structurally invalid stored cases and deferred JSONB in the version-history list. No metric-definition or acceptance-criteria changes. [Audit report](docs/testing/t01_pre_acceptance_audit.md)
- **Tests** — Re-ran baseline and final `.venv/bin/python -m pytest -q` with separate fresh `EVALOPS_TEST_DATABASE_URL` databases on the native, socket-only PostgreSQL 16.9 cluster. Baseline 60 passed. Final 74 passed, 0 failed, 0 skipped, 0 not run, one upstream deprecation warning. Original oracles retained. USD 0 paid inference.
- **GitHub** — Created an empty Private repository in the signed-in Codex browser, verified visibility in settings, set verified HTTPS origin and confirmed noninteractive Git read access. No prior Git commits existed, and the complete earlier T00 tree was not recoverable from the available pre-change checksum inventory. The initial snapshot represents current reality on `feat/t01-dataset-evaluation`. T00 is DONE, T01 WAITING_CONFIRMATION and T02 NOT_STARTED. Accepted main will be established after T01 acceptance.
- **Pre-stage security review** — Inspected ignored roots and candidate paths, scanned candidate content for common credential patterns, confirmed .env.example contains only safe defaults/placeholders, and removed unnecessary machine-local Markdown paths. Fixture provenance is independent. No reference source, live datasets, database artifacts, virtual environment or caches are intended for the Git snapshot.

## T01 · User acceptance

- **Acceptance** — The user accepted T01 in the T02 authorization message (2026-12-07 ICT) based on the reported evidence: 74/74 tests passed, PostgreSQL integration verified, the multipleOf validation issue resolved, dataset integrity and coverage/denominator semantics verified, no remaining reported Critical or Major blocker, USD 0 inference cost. T01 is DONE. Limitations are retained. No external independent audit was performed or is claimed.

## T02 · Mock runner, job lifecycle and budget ledger

- **Authorization and Git** — T02 authorized in the same message that accepted T01. Pushed T01 acceptance commit and created `main` at the same SHA from `feat/t01-dataset-evaluation` (no force). No `gh` CLI exists, so the GitHub default branch could not be changed with available tooling. User must set it in repository Settings > Branches. Created `feat/t02-mock-runner-budget`. Pre-push pattern scan of 71 tracked files found no secrets.
- **Docker** — Docker 29.1.2 healthy, other projects' containers (`bc55-*`) and volume untouched, no port conflict. Native dev DB had 0 datasets, nothing to migrate, data directory left as is. `postgres:16.9-alpine` pull stalled at layer download twice, so compose defaults to the locally present `postgres:16-alpine` (16.15). Service on 127.0.0.1:55433, named volume, healthcheck, secrets from ignored `.env`. `alembic upgrade head`, `alembic check` clean. T01 suite on the new server: first run 73 passed 1 failed because a test asserted head `0001_t01`. Updated that assertion to `0002_t02` (a deliberate head change, not an outcome change). Re-run 74 T01 tests passed.
- **Implementation** — Added `evalops/{execution,budget,targets,experiments,worker}.py`, T02 routes in `api.py`, migration `0002_t02`, scripts, compose file, fixtures `tests/fixtures/t02_cases.json` and four T02 test modules.
- **Review** — A separate read-only agent reviewed concurrency and the ledger. Two Major defects reproduced (recovery/send race could resend, lease TTL shorter than attempt timeout looped forever) plus transient-reservation blocking. All fixed with regression tests. Seven mutations of the worker were each detected by the tests. A `git checkout` of worker.py during the mutation run briefly reverted uncommitted fixes. They were restored from a backup and the full suite re-run. Internal review, not external audit.
- **Tests** — `set -a; . ./.env; set +a; export EVALOPS_TEST_DATABASE_URL=$(.venv/bin/python scripts/new_test_db.py); .venv/bin/python -m pytest -q` gave **147 passed**, 0 failed, 0 skipped, 0 not run. Six consecutive T02 runs stable. Real-process smoke: uvicorn and `python -m evalops.worker` completed a six-case experiment, simulated spend 0.000054 USD, actual billed 0.
- **Cost** — USD 0 actual inference. All dollar figures are synthetic mock prices.
- **Status** — T02 WAITING_CONFIRMATION. T03 not started.

## T02 · User acceptance

- **Acceptance** — The user accepted T02 in the T03 authorization message (2026-12-07 ICT) based on 147/147 tests (74 T01, 73 T02), real PostgreSQL concurrency, failure injection, seven detected mutations, resolved Major findings and USD 0 actual inference. T02 is DONE. Limitations are retained: internal review only, not an external audit, and no exactly-once claim for real providers.
- **PostgreSQL decision** — The user accepted 16.15 instead of 16.9. Compose now pins `postgres:16.15-alpine@sha256:721873c3…` (the local image's index digest, verified pullable with amd64 and arm64 entries). The upstream floating tag 16.15-alpine now resolves to a different digest, so the digest is authoritative.

## T03 · Baseline registry, regression engine, release gates and CI/CD

- **Acceptance and Git** — T02 accepted (T03 message). Fast-forward merged `feat/t02-mock-runner-budget` into `main` (`b5271b2`), pushed, verified remote SHA, created `feat/t03-regression-quality-gates-ci`. No force push. The GitHub default branch is still the T01 feature branch. The API allows the change with the available credential, but the T03 message asked to report it, so it was not changed. AGENTS.md now has the uncommitted-work protection rules.
- **PostgreSQL** — 16.15 accepted. Compose pins `postgres:16.15-alpine@sha256:721873c3…` (index digest verified pullable with amd64 and arm64). The upstream floating tag has since moved to another digest. The container was recreated on the same named volume, `alembic current` stayed at head, the dev data (1 experiment) survived and 147 tests passed.
- **Implementation** — `regression.py`, `gates.py` (pure), `release.py`, `release_models.py`, migration `0003_t03`, `report_html.py`, `cli.py`, T03 routes, `scripts/ci_*`, `.github/workflows/{ci,security,evaluation-gate}.yml`, ruff and coverage in `pyproject.toml`, `uv.lock` updated (ruff, pytest-cov, pip-audit, pyyaml). Ruff import-order fixes touched a few T01/T02 files without behavior change. Two `zip()` calls got explicit `strict`. Head assertions in two older tests now read the Alembic script head instead of a literal.
- **GitHub Actions** — Authenticated read-only API calls through the existing Git credential (never printed). Commit `42a7800`: CI 47746317024, Security 47746317043, Evaluation gate 47746317113, all success, 224/224 tests. Branch protection and rulesets return 403 on this plan. Billing API not accessible.
- **Review** — Separate read-only agent. Two Major findings (a partial candidate or a missing case row could pass a lean policy) plus minor ones, all fixed with tests. A mutation removing the completion check was detected. Commit `429572a` re-ran green on all three workflows (231/231). Internal review, not an external audit.
- **Cost** — USD 0 inference. No paid service. First-run Actions use was roughly 5 billable job-minutes per push.
- **Status** — T03 WAITING_CONFIRMATION. T04 not started.

## T03 · User acceptance and GitHub finalization

- **Acceptance** — The user accepted T03 in the T04 message based on 231/231 local and CI tests, 87.6% coverage, PostgreSQL 16.15, executed CI, Security and Evaluation-gate workflows and no Critical or Major blockers. T03 is DONE. Internal review only. No claim of continuous delivery or deployment.
- **Decisions** — Repository stays Private, no GitHub Pro, manual merge gate instead of enforced branch protection, default branch change to `main` authorized.

## README · Project presentation refinement

- **Scope** — Rewrote the public-facing README in English around the independently implemented T01–T03 product, with architecture, API and CLI, a keyless demo, verification, limitations and roadmap. Research documents and attribution are preserved under [docs/research](docs/research/references.md). Updated README conventions in AGENTS and aligned CLAUDE and handoff. No architecture, task status or application code change in this documentation checkpoint.
- **Verification** — In a temporary archive of accepted snapshot `5d638ca`, ran the README gate demo against isolated PostgreSQL databases. PASS, FAIL and INCONCLUSIVE produced gate exit codes 0, 10 and 20, with replay artifacts. The full PostgreSQL suite ran with `pytest -q --cov=evalops --cov-report=term`. Results were 231 passed, 0 failed, 0 skipped, 87.6% statement coverage, 86.9% combined statement/branch coverage, and one upstream TestClient deprecation warning. USD 0 inference. Confirmed the accepted main CI, Security and Evaluation-gate runs succeeded (`47750143382`, `47750143491`, `47750143374`).
- **Checkpoint** — The task plan says T04 DONE while handoff and working tree indicate in-progress implementation, with no recorded T04 acceptance. Retained that discrepancy for T04 review and described observability as in progress in the README. Commit this checkpoint as documentation only on `feat/t04-observability-langfuse`.

## T04 · Observability, trace correlation and Langfuse adapter

- **Git and GitHub** — T03 accepted. Final T03 commit `5d638ca` had CI 47749961798, Security 47749961826 and Evaluation gate 47749961839 all success. Fast-forward merged to `main`, pushed, default branch changed to `main` through the GitHub API (authorized), verified `default_branch=main`, `private=true`. CI also ran on `main`. Created `feat/t04-observability-langfuse`. A user commit `88bfb3c` (README rewrite) is part of this branch. Manual merge gate added to AGENTS.md.
- **Research** — Langfuse docs, PyPI and upstream tags read on 2026-12-07 (see the research note). SDK 5.3.0 evaluated and not adopted: no per-span delivery result. ADR-12 chose OTLP/HTTP JSON. Cloud Hobby recommended for the single integration proof. No account, credential or telemetry was created or sent.
- **Implementation** — `telemetry.py`, `instrument.py`, `telemetry_models.py`, `telemetry_export.py`, migration `0004_t04`, worker, API, CLI, report and gate HTML wiring. `httpx` moved to runtime, `opentelemetry-proto` and `opentelemetry-sdk` added as dev dependencies for schema validation (OTLP/JSON uses hex ids, converted before parsing with the protobuf classes).
- **Review** — Separate read-only agent: six Major and eleven Minor findings, all but three accepted ones fixed with regression tests. Mutation checks listed in the review note. One finding was a real wire-format question that the schema test exposed (hex versus base64 ids), resolved per the OTLP specification.
- **CI follow-up** — Pinned action SHAs compared with upstream tag refs (all match). Gitleaks SARIF artifact upload disabled (three clean-scan SARIF artifacts with one year retention remain and were not deleted). pip-audit now covers 66 locked packages including dev tools, clean. Telemetry smoke test added to the keyless gate.
- **Dev data** — Running the CI harness against the dev database loaded a fixture dataset and a `ci-main` baseline into `evalops_dev`. Harmless test data.
- **Cost** — USD 0 inference. No external service used.
- **Status** — T04 BLOCKED on the user's Langfuse environment decision. P0-A not complete.
- **GitHub Actions** — Commit `d5275c6`: CI 47752879011, Security 47752879072, Evaluation gate 47752879076, all success (283/283 tests, coverage 88.3%). No gitleaks SARIF artifact was produced.
## Documentation synchronization (correction entry)

- **README on the homepage** — The default branch was already `main` (verified through the GitHub API: `default_branch=main`, private). The refreshed README (commit `88bfb3c`) existed only on `feat/t04-observability-langfuse`, so the repository homepage still showed the older README from `main`. Only the README from that commit was brought to `main`, because the same commit also changed handoff and worklog for T04 development state.
- **Task plan error** — The task table on `main` listed T04 as DONE while the prose said IN_PROGRESS and handoff said IN_PROGRESS. T04 has no user acceptance. The mistake came from a scripted status edit made when T03 was accepted (an overly broad regular expression) and was not caught by review. Corrected: T04 is IN_PROGRESS on `main`. The earlier text "T02–T14 remain NOT_STARTED" was also stale and now reads T05–T14.
- **Other fixes** — CLAUDE.md described T02 as awaiting acceptance and omitted T03 modules and Ruff. BRD gained a note that its status column is requirement approval, not implementation. AGENTS.md and CLAUDE.md gained documentation rules. `scripts/check_docs.py` now checks the invariants that failed here and runs in CI and in the test suite.

## Documentation synchronization on the T04 branch (correction entry)

- **Cause of the inconsistency** — On this branch the task table also listed T04 as DONE while the prose and handoff said BLOCKED. The error came from the same scripted status edit as on `main` (a regular expression that matched the wrong row) and survived review. It was corrected here and on `main`. T04 has no user acceptance. Its status on this branch is BLOCKED: implementation and keyless verification are complete, the required actual Langfuse proof (A10) is pending the user's environment decision. `main` shows T04 as IN_PROGRESS because it records only accepted milestones.
- **Synchronization** — `main` received the README, AGENTS.md and CLAUDE.md guidance, the corrected task table and `scripts/check_docs.py` (commits `9293511`, `981bf91`, `dc74a18`, `3a74ba3`). They were brought to this branch with a merge of `main`, after resolving conflicts by keeping the T04 sections of README, handoff and worklog. No T04 source or test changed.

## T04.1 · Pre-integration hardening for the real Langfuse run

- **State check** — Repository clean on `feat/t04-observability-langfuse` (`7af9000` at start), `main` at `3a74ba3`, default branch `main`, private. `.env` has no Langfuse variables, so no external request was possible or made.
- **Research re-check** — Langfuse docs (public API, billable units, API limits, OTLP endpoint) re-read. Important change found: the legacy trace read API is deprecated and read-back must use the Observations API v2. The earlier `/api/public/traces/{id}` read-back code was replaced.
- **Hardening** — Destination-specific authorization replaced the global flag (`EVALOPS_TELEMETRY_APPROVED_DESTINATION`), provenance stored per delivered observation (migration `0005_t041`), read-back with exact request budget and structural comparison, payload preflight, real evaluator timing, `scripts/bench_telemetry.py`. Commits `4255a06`, `13f6f16` and a follow-up for review fixes.
- **Review** — A separate read-only agent found five Major and several Minor defects (project id length crash, migration on legacy rows, loopback project check, payload scan false negatives, read-back request bound). All fixed with tests. A first attempt to fix span ordering broke a database CHECK through autoflush. The new tests caught it and the fix was revised before commit.
- **Not done** — The controlled Langfuse run, UI evidence and P0-A end-to-end verification against Langfuse wait for the user's credentials and confirmation. Plan: `docs/testing/langfuse_integration_plan.md`.
- **Cost** — USD 0 inference, USD 0 external service, 0 telemetry units, 0 external requests.
- **GitHub Actions** — Commit `1f0cb75`: CI 47767236444, Security 47767236464, Evaluation gate 47767236394, all success (352/352 tests, coverage 88.6%, no Langfuse credentials in CI).

## T04.2 · Controlled integration preflight

- **Authorization and state** — The user accepted T04.1 local hardening and approved one metadata-only synthetic run to a dedicated eligible Langfuse Cloud Hobby project, with at most 3 POST and 6 GET requests and USD 0 budgets. Checked clean branch `feat/t04-observability-langfuse` at `81b7b21` and local/tracking `main` at `3a74ba3`. None of the five Langfuse variables was present in the ignored `.env` or process environment. Destination, project identity and available Hobby quota remain UNVERIFIED.
- **Controlled execution** — NOT_RUN. No verification experiment was created. 0 POST, 0 GET, zero submitted units, USD 0 inference and USD 0 external service spend. No remote identities, hierarchy, timestamps, deep link or UI evidence. P0-A actual end-to-end proof remains blocked. No compatibility changes. See the [execution record](docs/testing/langfuse_integration_plan.md#t042-execution-record).
- **Local regression** — Docker PostgreSQL healthy. `alembic current` reported `0005_t041 (head)`, and `alembic check` found no new operations. `ruff check .` and `python scripts/check_docs.py` passed. With a fresh isolated PostgreSQL test database, `pytest -q --cov=evalops --cov-report=json` returned 352 passed, 0 failed, 0 skipped, 88.6% statement and 88.1% combined coverage, plus one upstream TestClient deprecation warning. No Langfuse credentials in CI.
- **Documentation** — Retained prior mock overhead (0.355 s OFF, 0.535 s ON, approximately 50.7% and 10 ms/work item), added the real-inference follow-up in T13, and synchronized the requirements, designs, ADR, architecture, README, handoff, acceptance and plan. T04 remains BLOCKED, T05/T06 remain NOT_STARTED.

## T04.2 · Japan region correction

- **2026-12-07 ICT** — The user confirmed Langfuse Cloud Japan and approved only `https://jp.cloud.langfuse.com`. This supersedes the earlier EU characterization. Both local URL settings already matched JP. The configured project ID and key pair were present and the application loader accepted the settings. A mixed JP/EU origin and authorization failed closed in both directions. Remote project ownership and key scope remain unverified.
- **Read-only PostgreSQL verification** — Reused the existing synthetic experiment and ran the production telemetry preflight. Observed 1 trace, 38 unique closed observations, 1 root, 0 orphan parents, 0 payload policy violations and 1 planned POST. Export remains `NOT_EXPORTED`. No delivery provenance or verified deep link exists.
- **Execution gate** — Verify the dedicated JP project, Hobby plan and at least 117 remaining free units before external integration. Caps remain 3 POST and 6 GET (configured interval 3 seconds), with a 117-unit worst-case estimate and USD 0 budgets. Actual requests were 0 POST and 0 GET, with USD 0 inference and external service cost. T04 remains BLOCKED and P0-A remains unverified against Langfuse. See the [execution record](docs/testing/langfuse_integration_plan.md#t042-execution-record).

## T04.2 · Controlled JP export and read-back

- **2026-12-07 ICT** — The authenticated JP UI matched the configured project ID and showed Hobby Free, with 0 of 50,000 units used. The project identity API authenticated the configured keys and returned only the dedicated EvalOps AI project. That GET counted toward the six-GET execution ceiling.
- **Live evidence** — One metadata-only OTLP POST returned HTTP 200. The Observations v2 API confirmed all 38 observations of the single trace after five GETs. There were no extra, missing or mismatched observations. All 38 had timestamps. The authenticated trace view displayed the matching project, hierarchy, target and evaluator spans, timeout and error. The timeout metadata separated wall duration from simulated latency. No further integration requests were made.
- **Vertical slice** — The business evidence matched before and after export. A separate local-only fixture baseline, with purpose `test-fixture-setup`, exercised the CLI regression report and quality gate for the exported candidate. Its expected blocking result was FAIL (exit 10), with `release_eligible=false` and an identical verdict and report digest on replay. This gate was first computed after export. The local fixture baseline was not exported.
- **Budget** — 1 POST, 5 read-back GETs and 1 project identity GET. Estimated 39 units for the batch. Provider-metered increment was not observed. USD 0 inference and USD 0 external service cost. Published ceilings remain 3 POST, 6 read-back GET and 117 estimated units. [Execution record](docs/testing/langfuse_integration_plan.md#t042-execution-record)
- **Verification and workflow** — Ruff passed. Docker PostgreSQL migration was at `0005_t041` and Alembic found no new operations. The first test launch inherited cloud settings from the operator environment and produced three assertions inconsistent with keyless or local-stub mode. Reran on a fresh Docker PostgreSQL database with Langfuse and destination settings unset. The configuration-only JP commit `5a5e282` passed CI 47776641091, Security 47776641094 and Evaluation gate 47776641113.
- **Final local results** — Keyless `pytest -q --cov=evalops --cov-report=term` on a fresh PostgreSQL test database passed 352/352, with 0 failures, 0 skips and one Starlette TestClient deprecation warning. Statement coverage was 88.6% (2,517 of 2,841). Documentation consistency passed. T04 and verified P0-A are waiting for user acceptance.

## T04 · User acceptance and P0-A closure

- **Owner acceptance** — On 2026-12-07 ICT, the owner accepted the controlled Langfuse JP evidence subject to the requested final checks and authorized T04 DONE and P0-A ACCEPTED after those checks.
- **Final verification** — 353 passed, 0 failed, 0 skipped on a fresh PostgreSQL test environment launched with fake inherited Langfuse settings. Statement coverage 88.6%, combined 88.1%. One upstream TestClient deprecation warning. Ruff, Alembic (head `0005_t041`, no new operations), documentation consistency and the candidate secret scan passed. Pytest removes inherited Langfuse and proxy settings before collecting tests. Default HTTPX transports allow only loopback literals. The subprocess regression reproduced the configuration leak before the fix. The real operator `.env` remained untouched.
- **Gate and usage evidence** — PostgreSQL and the localhost stub confirmed every candidate and fixture baseline observation, then checked identical before/after verdict, digest, results, execution and ledger. Live JP verified business evidence before/after and provided separate post-export gate replay. Live gate before/after is NOT_RUN. The actual billable unit count is NOT_MEASURED. The first-batch 39 units and worst-case 117 units are estimates. This checkpoint made zero additional Langfuse API requests. Inference and external service spend were USD 0.
- **Manual merge gate evidence** — Verified `feat/t04-observability-langfuse` at `6aa554ce57897fb10d53d072d979f3eadacfc38d` on the private repository with default branch `main`. Branch workflows passed on that SHA: CI 47782628725, Security 47782628815 (gitleaks and pip-audit), Evaluation gate 47782628776. No remaining Critical or Major T04 finding. Acceptance documentation is verified independently by CI before fast-forward. T05 authorization starts after the resulting main CI succeeds.

## T05 · Authorized start after P0-A closure

- **Main verification** — Fast-forwarded accepted T04 to `963d6be19b85da645459c4e51d6508fc496bc35b`. The remote SHA matched, repository Private, default branch `main`, and GitHub's default-branch README matched local main. Branch acceptance CI 47783004762, Security 47783004737, Evaluation gate 47783004734. Main CI 47783421700, Security 47783421619 and Evaluation gate 47783421792 all succeeded. Both security jobs passed, and the working tree was clean.
- **Start** — Created `feat/t05-external-http-target` from the verified main. The authorized slice uses PostgreSQL, an authored localhost HTTP fixture and no paid inference or cloud services. Reconciled the stale T04 status in CLAUDE.md.

## T05 · Implementation handback

- **Takeover** — Codex stopped mid-task. Resumed from the uncommitted working tree on `feat/t05-external-http-target` (HEAD `963d6be` equal to main) without discarding anything. The full suite at takeover had 5 failures and 16 errors: three new HTTP security tests had no implementation, two cancel tests failed after a worker change, and the PostgreSQL errors came from a missing database variable in my first launch.
- **Fixes** — Decoded-value secret scan for structured outputs, secret refusal in the rendered request before DNS, object outputs only for extraction cases, and pre-send cancel stop limited to HTTP attempts so the accepted mock behavior is unchanged. Ruff B023 closure fixed.
- **Review** — A focused self-review of `http_target.py`, the worker dispatch path and the validate route. It checked endpoint grammar, address pinning, SNI, redirects, size and encoding limits, credential scope, fencing and telemetry refusal. No further Critical or Major issue found. This is not an independent audit.
- **Verification** — 406 passed, 0 failed, 0 skipped, 89% coverage, Ruff and Alembic clean, documentation consistent. See [acceptance evidence](docs/testing/acceptance_criteria.md#t05-execution-evidence).
- **Cost** — USD 0 inference, USD 0 external service, no external request.
- **Status** — T05 WAITING_CONFIRMATION. Not merged. T06 not started.
- **GitHub Actions** — Commit `fe7303e902c00e1bafdbb6b146d0e03030a9270d` (remote SHA verified): CI 47787517933, Security 47787518125, Evaluation gate 47787517846, all success. This entry is a later docs-only commit.

## T05 · User acceptance and final checks

- **Owner acceptance** — On 2026-12-07 ICT the owner accepted T05 conditional on the final checks, and authorized T06 after main CI.
- **Final checks** — Feature HEAD `8809cfb` matched the remote. CI 47787854535, Security 47787854580 and Evaluation gate 47787854661 succeeded on it. A separate read-only reviewer agent (not the implementing agent, not an external audit) found no Critical or Major issue in destination authorization, DNS pinning, TLS and SNI, address validation, redirect and proxy handling, credential scope, size limits, budget and fencing. Minor notes: a connection failure after `dispatch_started` holds the full reservation (conservative), DNS slot exhaustion is a permanent target error, address classification depends on the Python version. Added a regression test for NAT64, 6to4, mapped, link-local and shared-space addresses.
- **Status** — T05 DONE. Merged to `main` by fast-forward after the manual merge gate.

## T06 · Keyless LLM gateway

- **Start** — Created `feat/t06-real-llm-gateway` from main `e34f4c6` after main CI succeeded for the accepted T05.
- **Research** — OpenRouter documentation read through a fetch agent. Documented behavior, assumptions and open verifications are separated in [the research note](docs/research/openrouter_evaluation.md). The fetch agent did not read the structured outputs or model fallback guides. Nothing was verified live.
- **Implementation** — `llm_gateway.py` (spec, authorization, request builder, strict parser, cost resolution, transport on the T05 egress helpers), prompt assets, price snapshot, migration `0006_t06` (REPORTED, COMPUTED, RECONCILED provenance, immutable `response_meta`), ledger view, report summary, comparison axis, local-only telemetry. ADR-13 records the additive ledger semantics and asks for owner review.
- **Findings from my own tests** — Reported cost was rounded down for fractional micro-USD. The first test caught it and it now rounds up.
- **Review** — Separate read-only agent, no Critical or Major. Fixes listed in the acceptance evidence.
- **Not done** — No live request. The pilot plan, a 6-case synthetic dataset and the exact owner actions are prepared. No key, account or credit exists.
- **Cost** — USD 0 inference, USD 0 external service.
- **Status** — T06 BLOCKED (PENDING_USER_ACTION). Not merged. T07 not started.
- **Security scan** — Gitleaks run 47793625283 flagged two fake fixture credentials (rule generic-api-key) in `tests/` from commit `e1679f7`. They are inert test strings, not secrets. They were renamed so current code no longer matches, and the two historical fingerprints are listed in `.gitleaksignore`. History was not rewritten.

## T06.1 · Pre-pilot hardening and provider readiness

- **Owner direction** — The owner accepted OpenRouter as the first provider. T06 stays BLOCKED (PENDING_USER_ACTION), not accepted. Authorized inference budget stays USD 0.
- **Financial correctness** — The earlier zero-cost settlement for HTTP 401, 402, 403 and 429 was removed. The docs state no billing rule for these and warn of upstream prompt-processing charges, so every failure now keeps cost unknown and the reservation held until an audited reconcile. The T06 workflow tests were rewritten to expect holds and to release one by reconcile. Provider-side `max_price` equal to the price snapshot is now sent. A cost above the reservation now also stops further dispatch (interim rule, no schema change). The full liability design is [ADR-14, PROPOSED](docs/designs/adr-14-budget-breach-proposal.md) and needs the owner's approval before any ledger change.
- **Research** — Missing OpenRouter pages read through a fetch agent. Corrections: `usage.include` is deprecated and cost is returned by default, billing of failed requests is not stated, tokens use each model's native tokenizer so the byte count is not a guaranteed bound, and default routing is not price-weighted. One free unauthenticated `GET /api/v1/models` returned the public catalog (464 models) for candidate metadata and prices. No inference request, no key use. [Research note](docs/research/openrouter_evaluation.md).
- **Candidates and dataset** — Three low-cost candidates from three families, six-case review sheet with two findings for the owner (p-ext-1 plural wording, strict normalization). Dataset status NOT_REVIEWED. Nothing was changed from model output.
- **Test count check** — The earlier chat report said 95 new tests, but 70 unit plus 26 workflow tests is 96. The suite grew from 419 after T05 to 515, which is 96. The 95 was an arithmetic slip in the report, not in the docs.
- **Gitleaks ignore** — The CI log of run 47793625283 listed exactly two findings (rule generic-api-key, `tests/test_llm_gateway.py` line 20 and `tests/test_t06_llm_workflow.py` line 35, both in commit `e1679f7`). `.gitleaksignore` holds exactly those two fingerprints and nothing else.
- **Migration 0006** — Downgrade now refuses with a clear error when real-provider cost evidence exists, instead of failing on a constraint after rewriting the guard. Rollback strategy: roll forward, or restore a database backup taken before the upgrade. The refusal itself is untested because the migration test downgrades an empty database.
- **`.env` observation** — The ignored `.env` already holds the three `EVALOPS_LLM_*` names, but the models line still contains angle-bracket placeholders, which makes the shell fail to source it. I did not read the key, did not edit `.env` and used no key. Tests clear `EVALOPS_LLM_*` before collection.
- **Cost** — USD 0 inference. One free public GET for the catalog.
- **Status** — T06 BLOCKED (PENDING_USER_ACTION), not accepted, not merged.

## T06.2 · Financial accounting completion and live pilot readiness

- **Owner decisions** — OpenRouter with `mistralai/mistral-nemo` and `openai/gpt-4o-mini`, no free models, proposed budget USD 0.01, at most 12 requests, no retry. ADR-14 approved. No live inference approved. T06 stays BLOCKED (PENDING_USER_ACTION).
- **ADR-14** — Migration `0007_t06_overrun`, `overrun_micro`, `OVERRUN` event, unique one-overrun-per-attempt index, admission halt after an overrun, idempotent audited reconciliation, gate `budget-integrity` outcome, baseline refusal, report and API fields (liability, cap, overrun, breach, halted). Two bugs found by my own tests while building it: an autoflush ordering error in the settle path and a missing model index (caught by `alembic check`).
- **Verification** — Independent oracle and PostgreSQL tests for the required cases, migration tests on throw-away databases, a separate read-only review (no Critical or Major). Development database upgraded additively with `alembic upgrade head`. Nothing destructive.
- **Dataset** — `p-ext-1` input gained "Copy the item word exactly as written in the source text." with unchanged ground truth. The pilot prompt now forbids explanation, Markdown and added punctuation. Evaluators unchanged. Ground truth is pinned in `tests/test_t06_pilot_fixture.py`. Status NOT_REVIEWED.
- **Metadata** — Three public GET requests at 2026-12-07T10:17Z (catalog and the two endpoint listings). No inference, no key use. Evidence in `docs/research/data/`. Findings: both models available and unexpired, prices unchanged, Azure endpoint of `gpt-4o-mini` excluded by `require_parameters`, two of five `mistral-nemo` endpoints excluded by `max_price`, data-collection compatibility not verifiable from public metadata.
- **`.env`** — Checked by presence and format only. The endpoint line is correct, the key line is present and well formed, the models line still holds placeholders, the loopback flag is unset. Not edited.
- **Cost** — USD 0 inference. Three free public GET requests.

## T06.3 · Controlled execution and final pilot readiness

- **Owner direction** — ADR-14 evidence accepted. T06 stays BLOCKED (PENDING_USER_ACTION). Build a persistent checkpoint, inspect legacy holds read-only, store provider identity if the response states it, prepare the staged pilot. Authorized inference budget USD 0.
- **Checkpoint** — Migration `0008_t06_checkpoint`: `dispatch_checkpoint`, append-only `checkpoint_resume`, a `PAUSED` job state, and an attempt trigger that enforces the allowance at the database boundary. API: `GET /v1/experiments/{id}/checkpoint` and `POST /v1/experiments/{id}/checkpoint/resume`. Optional immutable `execution.dispatch_limit`. Design in `docs/designs/dispatch-checkpoint.md` and ADR-15.
- **Verification** — 22 checkpoint tests on PostgreSQL with the loopback fixture (restart, lease expiry, crash recovery, racing claims and resumes, duplicate and invalid resumes, cancel, blockers, immutability, mock regression), plus migration up, down and refusal tests for `0008`. A real defect found by review and fixed: the request digest of earlier experiments would have changed, breaking idempotent replays.
- **Legacy hold inspection** — Read-only SQL. The development database has three mock experiments and no provider rows, no overrun and no holds. The 54 leftover test databases hold no provider attempts. Nothing to migrate or reconcile. Docker was stopped (the daemon was down after the night), so I started Docker Desktop and the existing Postgres container. The data volume was untouched.
- **Provider identity** — Stored only when the response states it. Otherwise `unavailable`. No extra request.
- **Preflight** — One public `GET /api/v1/models` at 2026-12-08T02:32Z. Both models listed, prices and supported parameters unchanged. Reservation 12 and 87 micro-USD per request, worst case USD 0.000072 and USD 0.000522 for six, recomputed with the real code. `.env` re-checked by presence and format only. The models line still holds placeholders. Not edited. No credential read or shown. No account or credit change.
- **Cost** — USD 0 inference. One free public GET.
- **Status** — T06 BLOCKED (PENDING_USER_ACTION). Not merged. T07 not started.

## T06.4 · Final preflight and acceptance readiness

- **Owner direction** — ADR-13, ADR-14 and ADR-15 accepted technically. T06 is not accepted. No new feature, no external request, no credential read.
- **Repository** — Branch `feat/t06-real-llm-gateway` at `47b6130`, local equals remote, tree clean. `main` stays `e34f4c6` (accepted T05). Workflows on `47b6130`: CI 47972918433, Security 47972918535, Evaluation gate 47972918498, all success. Repository Private, default branch `main`. Documentation consistency passed.
- **Rehearsal** — Added `tests/test_t06_pilot_rehearsal.py`: the two-model, two-stage pilot executed with the real CLI and API against a loopback fixture (6 + 6 dispatches, pause and resume, ledger, privacy, compatible comparison, stop conditions). It surfaced no defect. It also confirms the operational rule that the second experiment is created only after the first one's stage 1 review, since queued experiments are independent.
- **Dataset** — Checksums, rendered inputs and the exact import request recorded in the review sheet. The dataset checksum depends on the dataset key and title, so the freeze must use the stated request. Nothing imported or frozen outside throw-away test databases.
- **Readiness** — Added the [live verification checklist](docs/testing/t06_live_verification_checklist.md). Pricing snapshot unchanged (2026-12-08). Actual cost, billing unit, `data_collection: deny`, `max_price` and serving provider remain unverified.
- **Cost** — USD 0. No request to any external service in this checkpoint.
- **Status** — T06 BLOCKED (PENDING_USER_ACTION). Not merged. T07 not started.
- **Security scan (open)** — Gitleaks run 47974502781 on `5d5db75` flagged one false positive (rule generic-api-key): the dataset name literal `t06-pilot-rehearsal` at `tests/test_t06_pilot_rehearsal.py` line 120. It is a dataset name, not a secret. The literal is renamed in the next commit, but the finding stays in history. The owner earlier said not to widen the ignore rules, so I did **not** add a fingerprint to `.gitleaksignore`. Security stays red on this branch until the owner decides: allow exactly this one fingerprint, or choose another way. No history rewrite.
- **Security scan (correction)** — The entry above said Security would stay red. That was wrong. The gitleaks action scans only the commits of each push, so after the literal was renamed, run 47975094120 on `2f01486` reported "no leaks found" and Security succeeded without any ignore entry. `.gitleaksignore` is unchanged (still only the two original fingerprints). Run 47974502781 on `5d5db75` remains the one red Security run, caused by a dataset name literal, not a secret. Workflows on `2f01486`: CI 47975094211, Security 47975094120, Evaluation gate 47975094111, all success.

## T06 · Final local closure and acceptance preparation

- **Owner direction** — No new checkpoint or feature. Summarize evidence and limitations, synchronize documents, do not accept or merge. Authorized inference budget USD 0.
- **Dataset** — No explicit human approval was received, so the six cases stay NOT_REVIEWED and were not imported or frozen.
- **Evidence** — Added the [acceptance summary](docs/testing/t06_acceptance_summary.md) with evidence labels. Reran on `545afc3`: 576 passed, 0 failed, 0 skipped, 90% coverage, Ruff and `alembic check` clean, head `0008_t06_checkpoint`. Workflows on `545afc3`: CI 47975577693, Security 47975577665, Evaluation gate 47975577632.
- **Sync** — ADR rows record the owner's technical acceptance of ADR-13 to ADR-15. Removed stale T04 and T05 lines from the handoff. README and task plan wording updated. `.gitleaksignore` unchanged.
- **Cost** — USD 0. No external inference, no account, credential or billing change.

## P0 delivery · Phase A: T06 audit

- **Branch** — `feat/t12-functional-workspace` from `09b42ed` (T12 depends on the unmerged T06). Nothing pushed.
- **Reproduced defect (Major)** — A truncated provider response is settled from its usage. The checkpoint then blocks on `operational_failure`, reconciliation answers `409 not_held`, so no audited action could resume the paused run. Reproduced by test before any change. The same dead end existed for content filter, tool call, empty output, a failure before dispatch (reservation released) and a settled response without a returned model. Earlier reviews had not found it.
- **Fix** — Owner-only `acknowledge` of an attempt whose money is final: actor and reason recorded in the append-once review field, no ledger event, no resend, held attempts refused. `response_evidence_missing` now ignores reviewed attempts. Overrun and model mismatch stay unclearable. `tests/test_t06_blocker_audit.py`, 9 tests.
- **Cost** — USD 0, no provider traffic.

## P0 delivery · Phase B and C: functional workspace (T12)

- **Delivered** — Web workspace (React, Vite, TypeScript) on the same API: overview, analytics, datasets, targets, prompts, experiments, case evidence, traces, advisory judge, human review, baselines, comparisons, gates, settings, audit. Backend: owner and reviewer roles enforced server side, access trail, prompt, target and rubric versions, append-only reviews with optimistic concurrency, budget approvals checked at admission and per dispatch, advisory judge with its own ledger, restricted export. Migrations `0009_t12_workspace` and `0010_t12_review`.
- **Found by browser tests** — Accessible names of form controls included option and hint text (fixed in the shared field component), 12 px horizontal overflow on a narrow screen, and a wrong telemetry field showing zero local observations.
- **Review** — A separate read-only agent (not an external audit) found no Critical and four Major defects: a judge approval was reusable, resuming with an expired approval destroyed the pending cases, analytics showed unknown external billing as zero and lost reconciled money, and the case tab silently covered only the first 100 items. All four fixed with tests, plus the minor items about held and overrun display, approval status, judge approval from the interface, acknowledgement for missing evidence and the audit insert blocking the event loop.
- **Own test mistakes** — The first system-audit run failed because three tests shared one database with another server's worker. Corrected, not a product defect.
- **Result** — 614 passed, 0 failed, 0 skipped (pytest, PostgreSQL). 16 browser tests passed in two consecutive runs before the fixes and once after. No provider traffic.

## P0 delivery · Phase D and E: system audit and delivery

- **System audit** — `tests/system/` (11 black-box tests with real processes and an independent scoring oracle), descriptive performance in three sessions with large variance reported as is, [acceptance matrix](docs/testing/t13_acceptance_matrix.md).
- **Delivery** — README, delivery documents under `docs/delivery/` (architecture, data flow and deployment diagrams, setup, demo, API with generated OpenAPI, testing, security, limitations, technical and performance reports, reproducibility, portfolio and CV text), `scripts/demo.py`, screenshots of mock data.
- **Verification on code build `70e4cc2`** — 614 passed, 0 failed, 0 skipped, 90% coverage, 16 browser tests, Ruff, `alembic check` at `0010_t12_review`, pip-audit 0 vulnerable of 66, npm audit 0, demo reproduced, no local secret values in tracked files or history.
- **Statuses** — T12, T13 and T14 are BLOCKED (PENDING_USER_ACTION), not DONE. T07 to T11 not started. Branch not pushed, nothing merged.
- **Cost** — USD 0. No provider, account, credential or billing action. External downloads only for development tooling (npm packages, a stopped Playwright browser download) and the advisory database query of pip-audit and npm audit.

- **Clean clone** — Fresh clone at `7aee37c`: setup steps, migration, both sign-ins, demo, Ruff, 614 tests, docs check and 16 browser tests passed. The existing PostgreSQL container was reused.
- **Re-review** — A second reviewer agent checked the four fixes: no Critical or Major. Fixed: renewal id not cleared in the interface, case list not refreshing during a run, simulated reconciliations shown as provider-reconciled. Reverified on `859020d`: 614 passed, 90% coverage, 16 browser tests, demo, `alembic check`.

## End-to-end completion · T07 to T11 (2026-12-08)

- **Authorization** — The owner's final completion instruction: implement all official scope including T07 to T11, local commits only, no provider, push, merge, dataset freeze or deployment.
- **Delivered** — Pure methods with 28 hand-derived oracle tests, migrations `0011_t07_t11` and `0012_t10_receipt`, services and routes, workspace pages for analysis, calibration and feedback, synthetic RAG reference application, label and review export, receipts, judge perturbation, rationale scrubbing.
- **Defects found and fixed** — Listed with severities in the [project audit](docs/delivery/final_project_audit.md). The review was by the implementing assistant, not independent.
- **Process note** — A baseline test run started at the beginning of the round overlapped code edits (5 failures) and is not used as evidence.
- **Verification on code build `b29552b`** — 652 passed, 91% coverage, 23 browser tests, Ruff, `alembic check` at `0012_t10_receipt`, demo PASS/FAIL/INCONCLUSIVE, pip-audit 0 of 66, npm audit 0. Empty-volume and clean-clone verification on `05fe2c4` (650 tests, 23 browser tests) with a separate temporary database, then a backup and restore drill. Performance session D.
- **Secret scan** — No local secret value in files or history. gitleaks reports two false positives (test identifiers), one in unpushed commit `7cabbf3`. No ignore rule added, no history rewritten.
- **Statuses** — T07 WAITING_CONFIRMATION, T08 BLOCKED, T09 WAITING_CONFIRMATION, T10 BLOCKED, T11 BLOCKED. Overall PARTIALLY COMPLETE. Nothing marked DONE.
- **External actions and cost** — No provider request, no push. USD 0. Downloaded the gitleaks container image; pip-audit and npm audit queried advisory databases.
- **Correction** — A scan after the documentation commit found a third gitleaks false positive: a made-up string in a redaction test (unpushed commit `eb6d87a`). The literal is assembled at run time from now on. The earlier line saying two is superseded.
- **Final clean verification** — Fresh clone of `caa7f1b` with a new empty volume (separate Compose project): migration to `0012_t10_receipt`, `alembic check`, web build, 652 passed, Ruff, docs check, demo, 23 browser tests. Temporary container and volume removed; the development volume was not touched.

## Pre-acceptance verification and hardening (2026-12-09)

- **Authorization** — The owner's final verification instruction: verify and fix within scope, keyless, no provider, push, merge, dataset freeze, deployment or reset of user data.
- **Start** — HEAD `624e4eb`, clean. It had not had a full run of its own; one was done first on a fresh clone with an empty database: 652 passed, 23 browser tests.
- **Changes** — Code `378d77b`: diagnosis evidence pointers (`diag-v2`), uncertainty display, independent oracles, route permission sweep, migration 0010 recovery script and test, retention limitation test, T07 to T11 review notes and proposals.
- **Verification on `378d77b`** — Fresh clone and empty volume: 666 passed, 0 skipped, 91% coverage, 23 browser tests, typecheck, build, Ruff, docs, `alembic check`, audits, demo and gate steps. Linux arm64 container: 666 passed. Temporary volumes removed. The development database was only read.
- **Secret scan** — Gitleaks 8.24.3: 2 findings in the push range, 3 in history, none a secret, none new. Not remediated: needs an owner decision.
- **Statuses** — Unchanged. Nothing marked DONE. No push, no provider traffic, USD 0. Downloads: development packages and container images.

## Secret-scan false positives allowed (2026-12-09)

- **Authorization** — The owner approved option (a): exactly the three verified fingerprints, no broader exclusion, no push.
- **Change** — `9df782ca7bc72ae9fb21cb2c2400695260b3eb69` adds the three fingerprints, taken from the scan output, to `.gitleaksignore`. Nothing else changed in that commit.
- **Scan** — Gitleaks 8.24.3 offline. Before: 3 findings in full history, 2 in the push range. After: 0 in full history (72 commits) and 0 in the push range (25 commits). A made-up API-key-like string in a throwaway clone was still detected.
- **Correction** — This supersedes the entry above where it says the findings were not remediated.
- **Not verified** — GitHub Actions has not run for this branch, so the Secrets job is not claimed to pass. Pytest and Playwright were not rerun on `9df782c`; the latest full run is on `eb588b7`.
- **Statuses** — Unchanged. Nothing marked DONE. No push or merge.

## Autonomous completion round (2026-12-09)

- **Authorization** — The owner's master execution instruction: implement, fix, test, document and commit locally. No provider request, spend, push, merge, rebase, reset, deployment, pilot dataset import or freeze, or change to user data or credentials.
- **Start** — HEAD `eba056d`, branch `feat/t12-functional-workspace`.

| Commit | Task | What and why | Main files | Tests | Limits left |
|---|---|---|---|---|---|
| `f208380` | T01, T08 | Integrity checked on every read path; a corrupted dataset crashed the worker (reproduced) | `experiments.py`, `judge.py`, `release.py` | `test_integrity_paths.py` | Detection, not repair |
| `a58807d` | T09 | Abstain on records from another execution or timeline (`diag-v3`) | `diagnosis.py`, `research.py` | diagnosis tests | Synthetic application only |
| `fe3261a` | T10 | Erasure through every application copy (ADR-18, migration `0013`) | `erasure.py` | `test_t10_erasure.py` | Not exports, backups, providers. The full suite was not run on this commit |
| `a40b0eb` | T08 | Pairwise studies, adjudication, both-orders judge, more reviewer identities (ADR-19, migration `0014`) | `pairwise.py`, `pairwise_service.py`, `pairs.tsx` | `test_t08_*`, browser | Scripted judge and synthetic labels only |
| `b9da709` | all | mypy on `evalops/`, in CI | 22 modules | full suite | Not strict mode |
| `853e863` | T06 | Non-string `finish_reason` no longer crashes the worker | `llm_gateway.py` | `test_malformed_responses.py` | Real provider behavior unverified |
| `d369ad4` | T11 | Explain dominance (`pareto-v2`) | `pareto.py` | method and browser tests | Point estimates |
| `6a22f02` | CI | Browser journeys as a CI job | `ci.yml` | workflow checks | Not run on GitHub |

- **Corrections made during the round** — A T01 schema assertion failed after `fe3261a` and was found only by the next full run. An automated typing edit briefly required an existing baseline before the first approval; it was caught and reverted before commit, and a similar misplaced guard was caught by four failing tests. The first Gitleaks run read only part of the repository and was discarded.
- **Verification on `6a22f02`** — Fresh clone and empty volume: 701 passed, 0 skipped, 92% coverage, 25 browser tests, typecheck, build, Ruff, mypy, docs, `alembic check` at `0014_t08_pairwise`, audits, demo and gate steps. Linux arm64 container: 701 passed. Gitleaks 8.24.3 offline: 0 findings. Temporary volume removed.
- **Statuses** — Unchanged: T06, T08, T10, T11, T12, T13, T14 BLOCKED; T07, T09 WAITING_CONFIRMATION. Acceptance of this round is pending. Nothing marked DONE.
- **External actions and cost** — No provider request, no push. USD 0. Downloads: development packages and container images; pip-audit and npm audit queried advisory databases.

## T08 judge configuration freeze (2026-12-09)

- **Authorization** — The owner's task for the judge configuration freeze and final head verification: implement locally, test, document, commit locally. No push, merge, rebase, reset, deployment, live provider request, spend, credential change, pilot dataset import or freeze, or access to real held-out labels.
- **Head check** — Branch `feat/t12-functional-workspace`, HEAD `02554f4`, clean tree, 45 commits ahead of `origin/main`, never pushed. `6a22f02..02554f4` is one commit that changes eight Markdown files only; no code, configuration, migration or dependency. The test figures of `6a22f02` therefore apply to the executable code at `02554f4`. The documentation check and the tests that read documents were rerun on `02554f4` and passed.

| Commit | What and why | Main files | Tests | Limits left |
|---|---|---|---|---|
| `6954a81` | Frozen judge configurations, run reference and validation before sending, held-out rules and audit (ADR-20, migration `0015`) | `judge_config.py`, `judge.py`, `research.py`, `research_api.py`, `0015_t08_judge_config.py` | `test_t08_judge_config.py`, `test_t06_migrations.py` | Orders work only; see the design |
| `3a2191d` | Configuration states and choices in the web app; the calibration journey freezes first | `insight.tsx`, `experiments.tsx`, `analysis.tsx`, `pairs.tsx`, `analysis.spec.ts` | 25 browser tests | Chrome only |

- **Found by the audit** — `judge_run` had no database guard; a queued run used the prompt of the moment; the split could be re-chosen after answers were visible; held-out reports were readable by reviewers and unrecorded.
- **Corrections during the work** — A first set of tests used a wrong pricing field and omitted a required abstention reason. An erasure fixture failed intermittently because its random case could fall in the held-out split; it now asks for no held-out items. Erased cases share one placeholder text, so they are matched by family only. Two overlapping verification runs clobbered each other and were stopped; only their own temporary container and volume were removed.
- **Verification on `3a2191d`** — Fresh clone and empty volume: 715 passed, 0 skipped, 92% coverage, 25 browser tests, typecheck, build, Ruff, mypy, documentation check, lock check, `alembic check` at `0015`, demo, gate steps, pip-audit and npm audit clean. The first clean browser run failed with a 60-second timeout in a setup test (11 passed, 13 not run); the rerun passed 25 of 25. Cause not isolated.
- **Statuses** — Unchanged. T08 stays BLOCKED. Nothing marked DONE. Not independently validated, no approved rubric, no human labels.
- **External actions and cost** — No provider request, no push. USD 0. Downloads: development packages and the PostgreSQL image; advisory databases were queried.

## T06 live pilot, stages 1 and 2 (2026-12-09)

- **Authorization** — The owner approved the stage 1 configuration of the pilot plan (two models, six synthetic cases, cap 5000 micro-USD per experiment, a new separate database), then separately and in writing approved stage 2 (resume with 5 more dispatches per experiment). No other provider request was made. Earlier, one read-only credits request was approved and made.
- **What ran** — A new container `evalops-pilot-pg` with its own volume, migrated to `0015_t08_judge_config`. The development database was not touched. Targets validated, dataset imported and frozen in the new database only, estimate checked (reservation 12 and 87 micro-USD), one single-use budget approval per experiment. Stage 1 sent one request per model and paused, the first case being `p-ext-1`. Stage 2 resumed both and ran to COMPLETED.
- **Result** — 12 requests, 12 SETTLED, no retry, no error, no hold, no overrun, no breach. Returned model equals the requested model in 12 of 12. Spend 8 and 64 micro-USD. All applicable metrics PASS. Details and per-item results are in the [live verification checklist](docs/testing/t06_live_verification_checklist.md).
- **Not matching or unverified** — The account balance fell by 0.000017869 USD while the ledger shows 0.000072 USD, cause unknown. mistral-nemo reported no serving provider. Reported and computed cost differ by 1 to 2 micro-USD on 8 of 12 attempts. The optional gate and replay step was not run.
- **Statuses** — Unchanged. T06 stays BLOCKED, waiting for the owner's written decision. Nothing marked DONE. The pilot database and container were kept as evidence. No push.
- **Cost** — About USD 0.000072 recorded by the ledger (12 requests).

## Scan evidence and owner decision pack (2026-12-09)

- **Authorization** — The owner asked for the scan evidence to be recorded and for a decision pack. Documentation only, local commit, no push.
- **Full-history secret scan** — gitleaks 8.24.3 offline in its container, `git` mode, `--network none`: 88 commits, 2.67 MB, no leaks. This covers the 29 commits the CI scan did not. It is local evidence. The earlier 85 of 86 count is still unexplained.
- **Architecture** — The development machine reports `arm64`. This says nothing about the CI runner, whose architecture stays inferred. An earlier statement of the assistant that this confirmed the runner was wrong and is corrected here.
- **Decision pack** — Added [owner decision pack](docs/testing/owner_decision_pack.md): the decisions and inputs only the owner can supply. No status changed.
- **Cost and external actions** — USD 0. No provider request, no push.

## CI verification of fa9ac5e (2026-12-09)

- **Authorization** — The owner permitted the push of `fa9ac5e` and then asked for the CI check and for this record. Read-only GitHub API access, documentation only, local commit, no push.
- **Result** — CI 48234205094, Security 48234205096 and Evaluation gate 48234205164 succeeded on `push`, attempt 1. All jobs succeeded and none was skipped or retried.
- **Limits** — Documentation-only commits. Test counts were not read. The CI Gitleaks scan covers only the pushed range.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request.

## Autonomous QA round (2026-12-10)

- **Authorization** — The owner asked for autonomous testing, defect fixing and documentation within the owner approval boundaries. No push, no paid request, no migration of the development database, no status change.
- **Git** — Branch `feat/t12-functional-workspace`, HEAD `512a941`, one commit ahead of the remote, clean tree. Docker was stopped after a restart and was started again. Containers `evalops-postgres` and `evalops-pilot-pg` were not started.
- **Baseline** — Fresh-clone verification of `512a941` in an isolated Compose project: 715 pytest passed, 25 browser tests passed, static checks, `alembic check`, gate exit codes 0/10/20 and audits clean. Details in the [final acceptance report](docs/testing/final_acceptance_report.md#autonomous-qa-baseline-on-512a941-2026-12-10).
- **Defects** — Documentation: statements that no real provider had been called survived the 2026-12-09 pilot in about a dozen files. Corrected. No code defect was found. One gap in coverage was closed with `tests/test_t08_migration_legacy_runs.py` (upgrade over existing judge runs).
- **Correction of my own test** — The first version of that test sat in a module whose database already held a judge configuration, so the downgrade was refused. That was a fixture-sharing mistake, not a product defect. It was moved to its own module.
- **Not done** — External numerical cross-check of the statistics was refused by the permission policy and not retried. The browser journeys were run but not extended and not visually inspected by screenshots in this round. Owner-gated work (T06 to T14 acceptance, labels, policies, migration of the development database) was not started.
- **Cost and external actions** — USD 0, no provider request. Downloads for the fresh clone: development packages and the PostgreSQL image.

## Autonomous QA round 2 (2026-12-10)

- **Authorization** — The owner asked to continue the remaining QA work. Same boundaries: no push, no paid request, no migration of the development database, no status change.
- **Commits** — `0cd88a2` (visual audit of every page, no Retry on a 404), `f71b2f7` (authentication and reviewer role across every operation), then this record.
- **Verification** — Fresh isolated clone of `f71b2f7`: 718 pytest, 27 browser tests, static checks, audits and release gate clean. Details in the [acceptance report](docs/testing/final_acceptance_report.md#autonomous-qa-round-2-on-f71b2f7-2026-12-10).
- **Defects** — One product defect: a missing record offered a Retry button. Fixed with a browser assertion. One test-design error of mine: the blank-page check ran once before the data had loaded and failed on the overview page at 390 px wide. It now retries. Not a product defect.
- **Not done** — External statistics cross-check (refused earlier by the permission policy), penetration test, Firefox and Safari, owner-gated work. The `Cache-Control` observation is recorded and not changed.
- **Cost and external actions** — USD 0, no provider request.

## CI verification of 49def11 (2026-12-10)

- **Authorization** — The owner permitted the push of seven commits (`fa9ac5e..49def11`) and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48455081952, Security 48455081956 and Evaluation gate 48455082272 succeeded on `push`, attempt 1. All jobs succeeded, none was skipped, cancelled or rerun, and no step was unsuccessful. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, gate exits 10 and 20 as expected.
- **Limits** — pip-audit and Gitleaks were confirmed from job conclusions only. The local baseline ran on `f71b2f7`, not on `49def11`. The totals include earlier tests. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request.

## Pilot budget approval IDs recorded (2026-12-10)

- **Authorization** — The owner asked for the reconciliation of the decision pack and the readiness page, then authorized this correction and one local commit. No push. The pilot container was not started.
- **Finding** — The readiness page listed the recording of the two budget approval IDs as a 24th owner decision. It is an evidence gap under the T12 requirement (IDs must appear in evidence), not a decision. The decision pack keeps its 23 items.
- **Change** — The `(new)` row was removed from the readiness page, two statements about the IDs were corrected, and the IDs were added to the live verification checklist with their sources and the statement that they were not checked against the database.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no database access, no provider request.

## CI verification of 3e8b02c (2026-12-10)

- **Authorization** — The owner permitted the push of `49def11..3e8b02c` (three documentation-only commits) and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48458142933, Security 48458143049 and Evaluation gate 48458142987 succeeded on `push`, attempt 1. All jobs succeeded and no step was unsuccessful. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only, not whole logs. Documentation-only commits. The Gitleaks scan covers the pushed range only. The local baseline is still the one on `f71b2f7`. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 85ecf86 (2026-12-10)

- **Authorization** — The owner permitted the push of `85ecf86` and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48459399739, Security 48459399895 and Evaluation gate 48459399743 succeeded on `push`, attempt 1. All jobs succeeded and no step was unsuccessful. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. The Gitleaks scan covers the pushed range only. The local baseline is still the one on `f71b2f7`. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## Pilot budget approval IDs checked against the database (2026-12-10)

- **Authorization** — The owner allowed the pilot container to be started read only, to check the two budget approval IDs, and then this record and one local commit. No push.
- **What was done** — `evalops-pilot-pg` was started, every session was set read only and only SELECT statements were run, then the container was stopped again. The volume was untouched. Nothing was written, changed or deleted.
- **Result** — Both IDs exist in `budget_approval`, each is linked to one experiment (single use enforced by a unique constraint), the manifests carry the same IDs and `dispatch_limit` 1, the models match the saved request files, no revocation exists, and the 12 attempts are settled. Details in the [live verification checklist](docs/testing/t06_live_verification_checklist.md#budget-approval-ids-of-the-pilot).
- **Limit** — The records show that the approvals exist and are bound to these experiments. They do not show who approved them.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request.

## CI verification of e1d094d (2026-12-10)

- **Authorization** — The owner permitted the pushes of `05b23d0` and `e1d094d` and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48461812836, Security 48461812890 and Evaluation gate 48461812887 succeeded on `push`, attempt 1, with no unsuccessful step. For `05b23d0`: CI 48460468633, Security 48460468641 and Evaluation gate 48460468665, all success. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commits. The Gitleaks scan covers the pushed range only. The local baseline is still the one on `f71b2f7`. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of be0060d (2026-12-10)

- **Authorization** — The owner permitted the push of `be0060d` and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48462924675, Security 48462924843 and Evaluation gate 48462924717 succeeded on `push`, attempt 1, with no unsuccessful step. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. The Gitleaks scan covers the pushed range only. The local baseline is still the one on `f71b2f7`. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## Owner target and licence recorded (2026-12-10)

- **Authorization** — In reply to the assistant's questions the owner chose the MVP as the target for "complete" (T00 to T06 and T12 to T14; T07 to T11 implemented, not accepted), chose the MIT licence and allowed a local commit of the UAT script. No push.
- **Changes** — Added `LICENSE` (MIT; the copyright holder is the Git author name and can be changed before any publication), recorded the decision in ADR-08, the decision pack (D3), the readiness page and the deployment page, and added the [owner UAT script](docs/testing/owner_uat_script.md) with a fresh reviewer test.
- **What this is not** — It accepts no task, publishes nothing and changes no ADR status other than recording the licence the owner chose. The remaining MVP steps are the owner's: the T06 decision, the UAT, an outside reviewer and the written acceptances.
- **Cost** — USD 0, no provider request, no database access.

## CI verification of 6524e3a (2026-12-10)

- **Authorization** — The owner permitted the push of `6524e3a` (with `e0b8206`) and then this record. Read-only GitHub API access, documentation only, one local commit, no push.
- **Result** — CI 48466016740, Security 48466016717 and Evaluation gate 48466016681 succeeded on `push`, attempt 1, with no unsuccessful step. For `12b15d1`: CI 48464075125, Security 48464075085 and Evaluation gate 48464075066, all success. From the logs: pytest 718 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Process gap** — The local secret scan before the push did not run because Docker was stopped, and the push proceeded anyway. A pattern check of the pushed diff and the CI Gitleaks job found nothing. From now on a failed pre-push scan stops the push.
- **Limits** — Result lines only. Documentation-only commits. The Gitleaks scan covers the pushed range only. The local baseline is still the one on `f71b2f7`. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 61f498d (2026-12-10)

- **Authorization** — The owner permitted the push of `61f498d` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48467073082, Security 48467072984 and Evaluation gate 48467072990 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only. The job logs could not be downloaded (HTTP error), so no test counts or gate exit codes are quoted. Documentation-only commit. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 885978e (2026-12-10)

- **Authorization** — The owner permitted the push of `885978e` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48467748885, Security 48467748812 and Evaluation gate 48467748701 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only, logs not read. Documentation-only commit. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of e86efa1 (2026-12-10)

- **Authorization** — The owner permitted the push of `e86efa1` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48468536264, Security 48468536296 and Evaluation gate 48468536323 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only, logs not read. Documentation-only commit. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of e1d6152 (2026-12-10)

- **Authorization** — The owner permitted the push of `e1d6152` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48469851218, Security 48469851356 and Evaluation gate 48469851394 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only, logs not read. Documentation-only commit. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of bb7350b (2026-12-10)

- **Authorization** — The owner permitted the push of `bb7350b` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48471099183, Security 48471099214 and Evaluation gate 48471099184 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only, logs not read. Documentation-only commit. CI success is not acceptance.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 0bff81a (2026-12-10)

- **Authorization** — The owner permitted the push of `0bff81a`, then asked to record this result, push it and check it, and stop. Read-only GitHub API access, documentation only.
- **Result** — CI 48472561268, Security 48472561130 and Evaluation gate 48472561220 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs.
- **Limits** — Job and step conclusions only, logs not read. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history); recording it would need one more commit, without end.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## MVP status recorded in the handoff (2026-12-10)

- **Authorization** — The owner supplied the wording and authorized editing `handoff.md` and `worklog.md` and one documentation-only commit. No push.
- **Change** — `handoff.md` now opens with an MVP status: the technical implementation is complete and the project is in the Owner Acceptance phase; final acceptance, the reconciliation of pilot and billing evidence, the owner UAT, the independent reviewer assessment and the formal acceptance decisions are pending; there is no model-quality conclusion and no EvalBench. It states that 718 pytest tests, 27 browser tests and 92% coverage belong to the baseline `f71b2f7` and the CI run of `6524e3a` and were not measured again on the latest HEAD, that later commits were checked at job-conclusion level only, and that the T06 internal ledger total (0.000072 USD) is not confirmed by provider billing (the OpenRouter balance fell by 0.000017869 USD, unexplained).
- **Checks** — `python scripts/check_docs.py` reported documentation consistent. The test suite was not run again. `docs/testing/final_acceptance_report.md` was read and left unchanged: its 718 and 27 figures are already tied to `f71b2f7` and to the CI runs, and its 701 and 715 figures belong to earlier, separately labelled runs.
- **What this is not** — No task was accepted by the owner, and nothing was marked DONE. It records no UAT or reviewer result.
- **State at the time of writing** — Not yet committed and not pushed.
- **Statuses and cost** — Unchanged. USD 0, no provider request, no database access.

## T11 deterministic report explanation and fresh verification of HEAD (2026-12-10)

- **Authorization** — The owner authorized completing the full scope with ordinary engineering decisions made by the assistant, local commits only, no push, no paid or provider request, no development or pilot database. Everything below ran on disposable databases created for this work.
- **Fresh verification of `d7ed153`** — Fresh clone, new secrets, separate Compose project, empty volume, port 55499, volume removed afterwards. pytest 718 passed, 0 failed, 0 skipped, 92% coverage; Playwright 27 passed in Chrome; Ruff, mypy (38 files), documentation check, `uv lock --check`, `alembic check` at `0015_t08_judge_config`, TypeScript check and production build clean; demo and the five CI gate steps behaved as expected (exits 0, 10, 20); pip-audit clean; npm audit 0 vulnerabilities. This replaces the earlier note that the figures were not measured on the latest HEAD.
- **Change** — `evalops/explain.py` and `GET /v1/analyses/{id}/explain` (ADR-21): cited, deterministic statements about one stored Pareto report. No model, no network, no write verb; it reuses the report read rule, so held-out and blind-label restrictions apply. This is a report explainer, not the model-based assistant, which stays unbuilt because it needs an approved model, egress and budget.
- **Defect found by the new tests and fixed before commit** — The first summary cited the whole `/points` list, so a user-typed run name entered a citation value. Citations now use run ids only. A deliberate break of one citation path made 3 tests fail and the restored code passed.
- **Verification of the change** — Throw-away PostgreSQL (port 55498, own volume). Full suite on the working tree: 731 passed (the 718 above plus 12 pure tests and 1 PostgreSQL test), coverage 92%; Ruff, mypy (39 files) and the documentation check clean. The browser suite was not rerun on the changed tree, because no web file changed.
- **What this is not** — No task was accepted or marked DONE. It adds no model-quality evidence and does not resolve any owner decision.
- **Cost** — USD 0, no provider request. No development database, pilot database or `.env` was touched.

## CI verification of ca075a2 (2026-12-10)

- **Authorization** — The owner permitted the push of `ca075a2` (with `d7ed153`) and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48476948936, Security 48476949115 and Evaluation gate 48476949339 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. The browser suite does not cover the new route. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## T06 billing reconciliation checklist added (2026-12-10)

- **Authorization** — The owner asked for the checklist to be saved as a file and committed locally. No push.
- **Change** — New page [t06_billing_reconciliation_checklist.md](docs/testing/t06_billing_reconciliation_checklist.md): the figures to compare (balance decrease 0.000017869 USD against the ledger's 0.000072 USD), the steps on the OpenRouter Credits and Activity pages, the checks that rule out outside causes, and how to read each outcome. It records no result.
- **What this is not** — It reconciles nothing, accepts nothing and changes no status. The discrepancy stays unexplained. Reading the pilot database for the per-attempt comparison would need the owner's separate permission.
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 857f23f (2026-12-10)

- **Authorization** — The owner permitted the push of `857f23f` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48479414510, Security 48479414594 and Evaluation gate 48479414725 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20. `969cba7` (CI 48478145975, Security 48478145932, Evaluation gate 48478145954) gave the same results.
- **Limits** — Result lines only. Documentation-only commits. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 1f68102 (2026-12-10)

- **Authorization** — The owner permitted the push of `1f68102` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48488470760, Security 48488470699 and Evaluation gate 48488470724 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of a09013f (2026-12-10)

- **Authorization** — The owner permitted the push of `a09013f` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48489358102, Security 48489358079 and Evaluation gate 48489358213 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of b0b148d (2026-12-10)

- **Authorization** — The owner permitted the push of `b0b148d` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48490383505, Security 48490383561 and Evaluation gate 48490383516 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 49a9d16 (2026-12-10)

- **Authorization** — The owner permitted the push of `49a9d16` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48492488020, Security 48492487984 and Evaluation gate 48492488087 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 089ea5e (2026-12-10)

- **Authorization** — The owner permitted the push of `089ea5e` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48493919645, Security 48493919893 and Evaluation gate 48493919670 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of eb685bc (2026-12-10)

- **Authorization** — The owner permitted the push of `eb685bc` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48494929545, Security 48494929379 and Evaluation gate 48494929384 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 172c0ee (2026-12-10)

- **Authorization** — The owner permitted the push of `172c0ee` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48496058442, Security 48496058488 and Evaluation gate 48496058426 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 548fab2 (2026-12-10)

- **Authorization** — The owner permitted the push of `548fab2` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48497390600, Security 48497390709 and Evaluation gate 48497390728 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 71d80d2 (2026-12-10)

- **Authorization** — The owner permitted the push of `71d80d2` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48498311761, Security 48498311591 and Evaluation gate 48498311672 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 9dc267e (2026-12-10)

- **Authorization** — The owner permitted the push of `9dc267e` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48499544454, Security 48499544561 and Evaluation gate 48499544463 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 674ea46 (2026-12-10)

- **Authorization** — The owner permitted the push of `674ea46` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48502723383, Security 48502723395 and Evaluation gate 48502723347 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## CI verification of 8d2c537 (2026-12-10)

- **Authorization** — The owner permitted the push of `8d2c537` and then this record. Read-only GitHub API access, documentation only, one local commit, no push. The local Gitleaks scan of the pushed range ran before the push and found no leaks.
- **Result** — CI 48504175567, Security 48504175324 and Evaluation gate 48504175423 succeeded on `push`, attempt 1, with no unsuccessful step in any of the five jobs. From the logs: pytest 731 passed, coverage 92%, Playwright 27 passed, npm audit 0 vulnerabilities, pip-audit clean, Gitleaks no leaks, gate exits 0, 10 and 20.
- **Limits** — Result lines only. Documentation-only commit. CI success is not acceptance.
- **End of the chain** — The CI of the commit that carries this entry is not recorded in the repository (it is in the Actions history).
- **Statuses and cost** — Unchanged, nothing marked DONE. USD 0, no provider request, no database access.

## T06, T12, T13 and T14 · Owner acceptance (2026-12-10)

- **Owner acceptance** — In the chat of 2026-12-10 the owner stated that the OpenRouter key in `.env` is capped at 2 USD, asked the assistant to decide the UAT, the independent review and the written acceptance ("I approve all"), and, asked what to record, chose to record the **acceptance of T06, T12, T13 and T14**. The owner's acceptance is therefore recorded here. T07 to T11 are **not** accepted.
- **Conditions and waivers, as the owner accepted them** — (1) The owner's own UAT (UAT-01) was not performed; the owner waived it. The assistant cannot perform it for the owner and did not. (2) No independent or third-party review took place; the owner waived it. T13's audit was run by the author and by separate AI reviewer agents only, and T14's fresh-reviewer reproduction (Part B of the UAT script) was not done by another person. (3) The T06 billing discrepancy is accepted as a known, unexplained risk: the balance fell 0.000017869 USD against 0.000072 USD in the ledger, `mistralai/mistral-nemo` reported no serving provider in 6 of 6, reported and computed cost differed by 1 to 2 micro-USD in 8 of 12, and the gate and replay never ran on live evidence. (4) The 2 USD cap on the key is the owner's statement; the assistant cannot read `.env` and did not verify it. It bounds the worst-case exposure of that key and does not explain the discrepancy.
- **What was verified at acceptance** — Fresh clone of `d7ed153`: pytest 718 passed, 92% coverage, Playwright 27 passed, audits clean, gate exits 0, 10 and 20. CI of later commits (731 passed, after the T11 explainer was added) was read from the logs and was green.
- **What this does not accept or claim** — No merge to `main` (the manual merge gate and decision D5 stay with the owner), no deployment, no publication, no EvalBench and no model-quality claim. The pilot is a transport and cost-pipeline check on 6 synthetic cases. The model-based T11 assistant is not built.
- **Status** — T06 DONE, T12 DONE, T13 DONE, T14 DONE (owner acceptance, with the waivers above). T07 to T11 keep their statuses.

## Merge to main and publication: decision and review (2026-12-10)

- **Authorization** — The owner asked to complete the MVP, push everything to `main` and then make the repository public. The owner had already accepted T06, T12, T13 and T14 (entry above) and approved the visibility change as the first condition of the AGENTS.md rule. This entry records the other two conditions before anything is merged or published.
- **Final security check** — Gitleaks over the whole history of all refs (132 commits, 2.9 MB): no findings. No OpenRouter key pattern in any revision. No `.env` tracked (only `.env.example`). No local user path in tracked files. CI Security job (pip-audit, Gitleaks) and the npm audit were green on the last pushed commit. The security surface tests (every `/v1` operation refuses a missing or wrong credential; the reviewer's write set is pinned) pass in CI.
- **Licence and provenance review** — MIT chosen on 2026-12-10 (`LICENSE`, holder name taken from the Git author name). Dependency licences read from the installed metadata: 71 Python packages (MIT, Apache-2.0, BSD, no GPL, AGPL or unknown) and 28 npm packages found in `web/node_modules` (MIT, Apache-2.0, ISC, BSD-3-Clause and two MPL-2.0, used unmodified; no GPL or unknown). The npm scan covers the packages present in `node_modules` and is not a full licence tool run. Provenance rests on the project rule that reference implementations are technical research only and that no code, UI, schema, data or tests were copied; no automated similarity check was run.
- **Personal and financial data that becomes public** — All 132 commits carry the owner's real name and email address as author. Several documents state the owner's OpenRouter balance (5.244 USD before the pilot and after) and spend. The `LICENSE` holder is the owner's name. These are the owner's own data and were disclosed to the owner before the change. History is not rewritten.
- **What reaches `main`** — 94 commits by fast-forward, `e34f4c6` to the branch head. They include T07 to T11 (implemented, not accepted) and development-state documents (handoff, worklog, task plan). AGENTS.md and CLAUDE.md say `main` holds only accepted milestones and that development-state files stay off it; the owner's instruction overrides that for this merge. The README states plainly which tasks are accepted and which are not. The rules about `main` and the remote are updated in this commit.
- **Not part of this decision** — No deployment, no release or tag, no branch protection, no package publication. EvalBench does not exist and no model-quality claim is made anywhere.
- **Cost** — USD 0, no provider request, no database access.

## Merge to main and publication: executed (2026-12-10)

- **Merge** — `main` was fast-forwarded from `e34f4c6` to `a9f0764` (95 commits, no merge commit, no force) and pushed. The local secret scan of the pushed range found nothing. CI on `main` succeeded: CI 48507754653 (731 passed, 92% coverage, Playwright 27 passed), Security 48507754786 and Evaluation gate 48507754539, all on `a9f0764`; the branch run on the same content (CI 48507718953, Security 48507718642, Evaluation gate 48507718585) also succeeded.
- **Publication** — The repository visibility was changed from private to public through the GitHub API after those checks. An unauthenticated request then returned the repository page, the API record (visibility public, licence MIT, default branch `main`) and the raw `LICENSE` on `main`.
- **Outcome for the owner** — The repository, its 132 commits, the owner's name and email as author, and the documents that state the OpenRouter balance are now publicly readable, cached or forkable by others. This cannot be taken back by making the repository private again.
- **Not done** — No branch protection (GitHub offers it for a public repository now; the manual merge gate stays), no release, tag or deployment, no package publication, no change to any task status. EvalBench does not exist and no model-quality claim is made.
- **End of the record chain** — The CI of the commit that carries this entry is not recorded in the repository; it is in the Actions history.
- **Cost** — USD 0, no provider request, no database access.

