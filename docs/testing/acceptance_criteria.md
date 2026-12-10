# Acceptance criteria and traceability

A00 was verified and accepted by the user in the T01 authorization message. T01 execution evidence appears below. Other implementation checks remain **PLANNED**. P0-A exit requires A fixture/keyless and Langfuse integration evidence separately. P0-B exit requires both adapters, functional workspace, basic judge/review and actual approved pilot evidence. Final audit/delivery follow B. P1/P2 rows apply only when in the release scope. Fixtures use original authored test data and never imply model quality.

| AC | Requirements | Task(s) | Required test IDs | Observable acceptance |
|---|---|---|---|---|
| A00 | R-00 | T00 | DOC-01 DOC-02 DOC-03 DOC-04 DOC-05 | Required Markdown and task pairs exist. Internal links resolve. IDs, DAG, approvals and protocol align. Pinned reference evidence and scope are truthful. Only authorized Markdown delivered. |
| A01 | R-01 | T01 | DATA-01 DATA-02 DATA-03 | Correct JSON/JSONL/CSV become equivalent typed revision, malformed/oversized/duplicate inputs return row evidence, cross-split family leakage flagged, frozen hash reproducible and edits create new version. |
| A02 | R-02 | T01 | EVAL-01 EVAL-02 | Independent oracle cases match exact/schema/field rules, typed errors and denominator behavior. Invalid JSON fails schema and field accuracy is unavailable. |
| A03 | R-03 | T02 T03 T04 T07 | MOCK-01 MOCK-02 MOCK-03 | Mock/no live credentials. Record correct, incorrect, invalid JSON, schema violation, timeout, rate limit, provider error, missing usage, quality regression, budget exhaustion and telemetry failure. Repeat disagreement step T07. Provenance visible in every report and export. |
| A04 | R-04 | T02 | JOB-01 JOB-02 JOB-03 JOB-04 JOB-05 | Same key/payload reuses manifest. Changed payload conflicts. Cancel blocks new sends. Two slots share capped worker. Stale lease cannot write and confirmed unsent work safely reclaims. Ambiguous sends do not auto-repeat. |
| A05 | R-05 | T02 T06 T08 T12 | BUD-01 BUD-02 BUD-03 BUD-04 | Simultaneous authorization respects aggregate cap. Terminal events reconcile once. Crash pre-intent releases or safely reclaims, post-intent ambiguity holds funds pending evidence, and replay cannot debit twice. Retry and judge expenses count. Unknown/partial actual cost tagged, charges after timeout remain visible. Real provider only after approved preflight. |
| A06 | R-06 | T03 | BASE-01 BASE-02 | Green run cannot self-approve. Approval action pins immutable experiment and scope. User actor and predecessor history remain after supersession. Race fails cleanly. |
| A07 | R-07 | T03 | CMP-01 CMP-02 | Known critical case plus recovered/still state IDs visible. Mismatch in checksum, scorer or mode rejected for gate. Missing pair marked with coverage. Targets/revisions differ only by declared axes. |
| A08 | R-08 | T03 | GATE-01 GATE-02 CI-01 | Exact thresholds and reasons replay. PASS=0, FAIL=10, INCONCLUSIVE=20, invocation/config/internal error=30. Known fail wins over incomplete checks. Missing required baseline/data without failure ⇒ nonzero INCONCLUSIVE. Keyless CI uploads sanitized JSON and blocks nonzero. |
| A09 | R-09 | T03 T04 T11 T12 | REP-01 REP-02 REP-03 UI-01 UI-02 UI-03 UI-04 | Human and machine reports agree on case IDs, coverage, timing and costs or unavailable. Trace deep link visible after T04. Keyless A and B UI workflows cover all 15 screen functions, actual pilot and protected interactions from UI. Inspect stale, empty, loading, error and progress states. Pareto checked separately in T11. |
| A10 | R-10 | T04 | OBS-01 OBS-02 OBS-03 | Keyless local hierarchy correlates by IDs. Separate approved Langfuse sandbox verifies exported span/link and failure explicitly shows telemetry status while deterministic score survives. Redacted payload and bounded retries. |
| A11 | R-11 | T05 | HTTP-01 HTTP-02 SEC-01 | Authorized permissioned target validates with same constraints as run. Controlled transport asserts refused destination/redirect paths generate no unauthorized connection. Invalid response and timeout typed. |
| A12 | R-12 | T06 | MODEL-01 MODEL-02 | Versioned prompt/resolved model and schema provenance pinned where available. Unsupported options rejected. Mock transport normalizes usage and errors. Opt-in real contract only upon separate approval. |
| A13 | R-13 | T07 | STAB-01 STAT-01 STAT-02 | Repeat oracle distinguishes quality-flaky/consistent/infra, and matches known binomial/paired-bootstrap effects, counts and seeded replay. Missing pair/cluster assumptions reported. |
| A14 | R-14 | T08 T12 | JUDGE-01 JUDGE-02 HUMAN-01 | B records advisory typed rubric outputs or errors and authenticated append-only human review. P1 adds blindness/holdout/swap evidence and coverage. Agreement matches oracle and claims reflect reviewer count. |
| A15 | R-15 | T09 | TRC-01 TRC-02 | Same attempt compared via both views. Instrumented fault maps to known stage with validated refs. Partial/conflicting trace stays unclassified. |
| A16 | R-16 | T10 | ONLINE-01 ONLINE-02 | No ingestion outside opt-in/consent/retention. Budget cap enforced and expired content processed. Reviewed candidates alone can enter a new version draft on explicit action. |
| A17 | R-17 | T11 | PARETO-01 AGENT-01 | Incompatible cohorts/unknown costs excluded with reason. Ties and dominance match known fixture. If agent approved, its scope is read-only. Core gate runs with agent absent. |
| A18 | R-18 | T01–T14 | SEC-01 SEC-02 SEC-03 UAT-01 | Secrets absent from artifacts. Controls appropriate to target mode, least privilege and audit. Operator can verify workflow. Paid and protected changes remain approval-gated. |
| A19 | R-19 | T13 | SYS-01 SYS-02 SYS-03 SYS-04 PERF-01 BENCH-01 | Clean A/B integration and full UI/CLI E2E, independently derived scorer oracles, compatible gate replay, failure injection and budget, state, security and observability verification. Record workload, latency/throughput/resources and limitations. Required P0 failures or blocked evidence halt acceptance. Real benchmark conditional on approval. |
| A20 | R-20 | T14 | DEL-01 DEL-02 DEL-03 | Fresh setup with approved packaging, keyless demo reproduces evidence, real demo only if approved, docs/diagrams/data manifests agree with build. Benchmark/technical report and CV claims trace to verified evidence with mock/live labels. |
| A21 | R-21 | T01 T12 T13 | PROV-01 PROV-02 PROV-03 PILOT-01 | Independent fixture oracles pass with no API key. Mock artifacts visibly labeled and no cross-suite gate leakage. B pilot has approved budget/provider/endpoint scope and recorded real evidence. EvalBench labeled only on approved frozen benchmark data and authorized real run. |

DOC-01 inventory and scope. DOC-02 Markdown links and task/requirement/AC coverage. DOC-03 DAG/approval status. DOC-04 protocol, comparability and metric ownership review. DOC-05 evidence/source audit. Marks reflect actual documented checks, not future test executions. See [Task Plan](../TASK_PLAN.md).


## Final acceptance disposition

| Stage | Minimum evidence | Accountability |
|---|---|---|
| P0-A exit | A01–A10 applicable to A, A18 and A21 fixture subset. Clean keyless UI/CLI and separate actual Langfuse integration proof. | T04 assembles results from T01–T04. |
| P0-B exit | A05, A09, A11, A12, A14, A18 and A21 relevant B cases, including actual approved pilot and functional dashboard for both target kinds. | T12 retains policy/target/prompt/usage/approval metadata and prior A evidence. |
| Final system gate | A19 plus applicable A/B requirements. All required results present. Optional authorized EvalBench is separately recorded. | T13 produces the final matrix with exact expected/actual evidence and records owner acceptance. |
| Delivery gate | A20, audited build, clean setup and reproducible keyless demo. Optional real demo and external publication separately approved. | T14 signs off docs and claims against actual evidence. |

## T01 execution evidence

Environment is Python 3.13.11 and an isolated real PostgreSQL 16.9 cluster. Dev migration is `0001_t01 (head)`. Fresh PostgreSQL suite returned **60 passed, 0 failed, 0 skipped, 0 not run**, with one upstream test-client deprecation warning. The user accepted T01 on 2026-12-07 ICT based on the reported evidence (internal audit only, no external independent audit).

| Requirement and AC | Expected | Actual T01 evidence | Verification |
|---|---|---|---|
| R-01 / A01 · DATA-01–03 | Strict JSON/JSONL/CSV, semantic equivalence, stable digest, atomic import, immutable frozen revision | 24 import tests plus same-checksum CSV/JSON API roundtrip, numeric and metadata digest changes, stale/concurrent freeze, distinct concurrent versions, SQL mutation rejection, rollback on DB constraint and integrity mismatch rejection | PASS for T01 |
| R-02 / A02 · EVAL-01–02 | Independent numeric/status oracle, typed failure and separate denominators | 23 evaluation tests. 18 hand-computed scenarios plus empty/missing, NFC equivalence, invalid references and macro/coverage checks. 0.5 quality pass rate, 0.5 coverage and 0.75 field macro mean confirmed on controls. | PASS for T01 |
| R-18 / A18 · T01 subset | Authorized access, safe error diagnostics, fixture provenance, database integrity | API auth refused invalid token. Safe 422 diagnostics omitted submitted secret marker. Direct SQL update/delete/truncate failed. Test datastore has independent migration and rollback checks. | PASS for T01 subset |
| R-21 / A21 · PROV-01 and version/suite checks | Original verification fixtures with labels separated from model claims | Fixtures and API outputs identify Engine Verification Suite. Registry records UNREVIEWED. Scoring spec is pinned and an unsupported version is rejected. Official EvalBench and real pilot are assigned to later tasks. | PASS for T01 subset |

Exact tests and commands are recorded in [worklog](../../worklog.md). [Fixture provenance](../../tests/fixtures/README.md)

### Pre-acceptance audit addendum

The baseline was re-run on a fresh PostgreSQL database and reproduced 60/60. The expanded suite on a second clean database passed 74/74 with no skip or failure. Findings, behavior evidence and remaining limits are recorded in the [pre-acceptance audit](t01_pre_acceptance_audit.md). Acceptance requirements remain as stated above. T01 was accepted by the user.


## T02 execution evidence

Environment: Python 3.13, PostgreSQL 16.15 in Docker (`postgres:16-alpine`, the 16.9 pull stalled), head migration `0002_t02`. Full suite on a new database: **147 passed, 0 failed, 0 skipped, 0 not run**, one upstream test-client deprecation warning. That is 74 T01 and 73 T02 tests (17 unit, 15 registry/database, 14 runner, 27 recovery/concurrency). The T02 suites passed repeatedly (six consecutive runs) after the review fixes. Expected values are hand computed in the tests. Cost is simulated only: USD 0 actual inference. The user accepted T02 on 2026-12-07 ICT based on the reported evidence (internal technical review and mutation checks only, no external independent audit).

| AC | Expected | Actual T02 evidence | Status |
|---|---|---|---|
| A03 mock scenarios | Correct, incorrect, invalid JSON, schema violation, timeout, rate limit, provider error, missing usage, budget exhaustion are reproducible, provenance visible, no network | Every scenario has a unit test (network socket calls monkeypatched to fail) and an end-to-end result in the hand-computed oracle. Reports label `mock-simulated` and `simulated` usage, latency and cost. Quality regression and telemetry failure are T03/T04. | PASS for T02 subset |
| A04 jobs | Same key and payload reuse the manifest, changed payload conflicts, cancel blocks new sends, slots share the cap, stale lease cannot write, proven unsent work is reclaimed, ambiguous sends not repeated | Sequential and 8-thread idempotent create, 409 on change, cancel before start and with an attempt in flight, 4 slots, 12-thread claim race, stale worker fenced on admit, settle, finalize and heartbeat, nine crash-point cases, no resend without proof, racing recovery regression | PASS for T02 subset |
| A05 budget | Aggregate cap holds under concurrent authorization, terminal events reconcile once, crash states recover or hold, replay cannot debit twice, unknown cost tagged, charges after timeout visible | 8-thread reservation race admits exactly 3 of 330/110, DB CHECK rejects oversubscription and malformed events, double settle applies once, retries reserve separately, unknown and timeout cost held at full reservation, reconcile audited once. Judge and real-provider cost are later tasks. | PASS for T02 subset |
| A18 subset | No secrets in artifacts, operator auth, safe errors, paid actions gated | `.env` ignored, example has placeholders, 401 on bad token, structured error codes, no paid call exists | PASS for T02 subset |

Exact commands are in the [worklog](../../worklog.md). Review: [T02 technical review](t02_technical_review.md).

### Known limitations

- The mock provider receipt and its "dedupe on attempt id" behavior is an ASSUMPTION about the mock. No exactly-once claim applies to a real provider.
- `completion=COMPLETE` describes work items. Unresolved holds are reported separately as `unreconciled_holds`.
- One worker process is the supported topology. Lease expiry in tests is simulated by setting the lease time in SQL.
- Mock prices are synthetic. PostgreSQL 16.15 was used, not 16.9. The T01 migration-head assertion was updated to `0002_t02`.


## T03 execution evidence

The user accepted T03 on 2026-12-07 ICT based on the reported evidence (internal review only, no external independent audit). This is not a claim of continuous delivery or deployment.

**Local** (PostgreSQL 16.15 in Docker, Python 3.13): 231 passed, 0 failed, 0 skipped, 0 not run (74 T01, 73 T02, 84 T03: 53 pure gate and regression, 18 PostgreSQL release and API, 2 CLI and harness, 11 workflow policy). Ruff clean, `alembic check` clean, line coverage 87.6% measured with no threshold (the CLI runs in subprocesses and is not counted).

**GitHub Actions** (executed, not only validated): run ids and results are listed in the worklog and the final report. First push `42a7800`: CI 47746317024, Security 47746317043 and Evaluation gate 47746317113 all concluded `success`, with 224/224 tests, PostgreSQL 16.15, head `0003_t03`, 0 skipped, gitleaks and pip-audit clean (26 packages) and artifacts present. Review-fix commit `429572a`: CI 47747398529 (231/231, 0 skipped, PostgreSQL 16.15, head `0003_t03`, coverage 87.6%), Security 47747398581 (gitleaks and pip-audit clean) and Evaluation gate 47747398630 (PASS, FAIL, INCONCLUSIVE reports produced and the expected exit codes confirmed) all `success`. Run URLs: https://github.com/UncleTien/evalops-ai/actions/runs/<id>.

| AC | Expected | Actual T03 evidence | Status |
|---|---|---|---|
| A06 baseline | A green run cannot self-approve. Approval pins the immutable experiment and scope. Actor and predecessor history remain after supersession. A race fails cleanly | No code path approves without the explicit request and confirmation phrase. Evidence snapshot and manifest checksum pinned. Revision 2 keeps revision 1 and old reports are flagged superseded. 6 concurrent promotions give one 201 and five 409. Direct SQL cannot update, delete, fork or skip revisions, or approve an unfinished experiment | PASS for T03 |
| A07 comparison | Critical case and recovered or still-failing ids visible. Checksum, scorer or mode mismatch rejected. Missing pairs carry coverage. Targets differ only by declared axes | Hand-made evidence covers every pair class, critical ids, eight controlled mismatches (rejected, exit 30), axis rules, partial and missing-row candidates | PASS for T03 |
| A08 gate | Exact thresholds and reasons replay. PASS 0, FAIL 10, INCONCLUSIVE 20, error 30. Known fail beats incomplete checks. Missing baseline or data without failure gives nonzero INCONCLUSIVE. Keyless CI uploads sanitized JSON and blocks nonzero | Boundary tests at 0.75 and decimal drops, reducer truth table, replay identical, real CLI exit codes, GitHub gate run proved 0, 10 and 20 and uploaded JSON and HTML | PASS for T03 |
| A09 report | Machine and human reports agree. Trace link after T04 | HTML rendered from the same dict as the JSON, parity of verdict, rule and case ids, escaping test. Trace link shown as unavailable (T04) | PASS for the T03 subset |
| A03 / A18 subset | Mock only, secrets absent, no paid call | No model or network, ephemeral CI credentials and masked token, artifact leak check and report secret test | PASS for T03 subset |

### Known limitations (T03)

- Internal review only, not an external audit. Branch protection could not be enabled on the current plan. Branch required checks are therefore not enforced by GitHub.
- All evidence is mock. `release_eligible` is always false in T03, and a `release` policy's `approved_by` is self-declared by the operator token holder because no release-policy approval flow exists yet.
- Gate supports one repeat. Operational settings (attempts, timeout, concurrency, price table) differ without blocking and are listed as informational. Statistics beyond counts and deltas belong to T07.
- The CI artifact leak check searches only for the token, database URL and password strings. The gitleaks action also uploads its own SARIF artifact with its default retention. Action SHAs were taken from the repositories' tag refs at the time of writing.


## T04 execution evidence

**Local**: 283 passed, 0 failed, 0 skipped, 0 not run on PostgreSQL 16.15 (74 T01, 73 T02, 84 T03, 52 T04 including two workflow policy tests). Ruff clean, `alembic check` clean, head `0004_t04`, line coverage 88% measured without a threshold (CLI subprocesses are not counted). GitHub Actions on `d5275c6`: CI 47752879011 (283/283, 0 skipped, PostgreSQL 16.15, head `0004_t04`, coverage 88.3%), Security 47752879072 (gitleaks and pip-audit over 66 packages clean, no SARIF artifact uploaded) and Evaluation gate 47752879076 (PASS, FAIL, INCONCLUSIVE and the keyless telemetry smoke test) all `success`. The artifacts contain `telemetry-baseline.json` and `telemetry-pass.json`.

**Environment**: keyless. No Langfuse environment, account or credential exists. Nothing was exported anywhere. The Python SDK was evaluated and not used (ADR-12).

| AC | Expected | Actual | Status |
|---|---|---|---|
| A10 OBS-01 local hierarchy | Keyless hierarchy correlates by ids | Hand-derived oracle: 30 observations for the 6-case fixture, stable ids, correct parents, concurrency isolation, retries, timeout, evaluator error, cancellation, recovery and rollback | PASS (local sink) |
| A10 OBS-02 telemetry failure | Deterministic score survives, status is explicit | Always-failing, partial, disabled, intermittent and DB-error recorders leave job, ledger and evaluations identical. Missing trace reported as `missing`. Outage leaves business state unchanged and export `RETRY` with an error class | PASS (local sink and stub) |
| A10 OBS-03 redaction and bounded retries | Redacted payload, bounded retries | Allowlist, secret scan, nested drop, end-to-end scan of stored traces, schema-valid OTLP, backoff, terminal states, no cap, no duplicate sends | PASS (contract tests, stub receiver) |
| A10 OBS-04 actual Langfuse | A separate approved Langfuse sandbox verifies exported span and link | NOT_RUN: no approved environment. Needs the user's decisions listed in [the research note](../research/langfuse_evaluation.md) | **PENDING_USER_ACTION** |
| A09 report parity | Human and machine reports agree. Trace link visible after T04 | Experiment and gate reports and the HTML view carry trace id, local evidence and export state. A Langfuse deep link appears only after full delivery and is labelled verified or unverified | PASS for local evidence. Deep link NOT_RUN |
| A03 telemetry failure | Recorded as a mock scenario | Covered by OBS-02 | PASS |
| A18 | Secrets absent from artifacts, minimum permissions | No credentials in traces or CI artifacts, workflows still `contents: read`, SARIF artifact upload disabled, dependency audit covers dev tools | PASS for the T04 subset |

### Known limitations (T04)

- Actual Langfuse compatibility, span-to-observation mapping, the read-back shape and unit counting are unverified.
- Export is at-least-once with deterministic ids, explicit (API or CLI), not automatic. Superseded in T04.1: egress is authorized per exact destination and links come from stored delivery provenance.
- Traces exist only for experiments run after T04. Observation inserts run inside the worker transactions and lengthen them slightly. Evaluator span durations are not meaningful.
- Internal review only, not an external audit.

## P0-A checkpoint verification (Checkpoint A, Core Engine)

Vertical slice exercised by tests and by the CI evaluation gate: frozen dataset, scripted mock target, experiment runner, budget ledger, deterministic evaluation, trace evidence, explicitly approved fixture baseline, regression, quality gate, report and CLI/CI.

| Exit criterion (acceptance matrix) | Status |
|---|---|
| A01 to A08 and A18, A21 fixture subset | PASS in T01 to T03, re-run in the 283-test suite |
| A09 report and trace link | PASS for local report evidence and authenticated JP deep link |
| A10 keyless local hierarchy | PASS |
| A10 actual Langfuse integration proof, required separately for P0-A exit | **PASS** on Langfuse Cloud Japan, 38/38 observations confirmed. See [T04.2](#t042-controlled-integration-preflight). |

Result: **local keyless vertical slice and controlled JP export/read-back verified**. P0-A is ACCEPTED following the owner's conditional approval and completed final checks. See the T04.2 record for live business invariance and the fixture gate replay.


## T04.1 pre-integration hardening evidence

**Local** (PostgreSQL 16.15 digest-pinned, head `0005_t041`): 352 passed, 0 failed, 0 skipped, 0 not run. That is the 289 earlier tests plus 63 new ones for destination authorization, redirects, credential isolation, provenance, read-back, payload policy, evaluator timing and migration. Ruff and `alembic check` clean. Line coverage 88% (CLI subprocesses excluded). Review: [T04.1 technical review](t041_technical_review.md). GitHub Actions on `1f0cb75`: CI 47767236444 (352/352, 0 skipped, PostgreSQL 16.15, head `0005_t041`, coverage 88.6%), Security 47767236464 and Evaluation gate 47767236394, all `success`, keyless.

| Item | Expected | Actual | Status |
|---|---|---|---|
| Destination-specific authorization | Exact approved origin, HTTPS, no extra URL parts, no global flag, no credential forwarding | 20 rejection cases, redirects not followed and not forwarded, proxies ignored, sink refuses a mismatched origin | PASS (local) |
| Export provenance and links | Destination, project, trace, time stored. Links from the stored destination | Stored per row, a configuration change leaves old links and blocks cross-destination confirmation | PASS (local) |
| Read-back | Compare id, project, structure. 2xx is not confirmation. Bounded polling | Observations API v2 contract tested with local stubs: mismatches, missing, duplicates, pagination, polling, exact request budget, failures | PASS (stub contract), **NOT_RUN against Langfuse** |
| Evaluator timing | Real evaluator duration, not insert time | A 50 ms evaluator yields at least 50 ms spans inside the parent. Simulated target latency stays separate | PASS |
| Persistence overhead | Measured, no redesign without evidence | `scripts/bench_telemetry.py`, 5 runs of 18 items with 4 slots on this machine: median 0.355 s without and 0.535 s with local trace evidence (ratio 1.5, about 10 ms per item on a workload with microsecond mock calls). Observation writes stay one insert per observation. Lock hold time was not measured separately | Measured, limitation recorded |
| Actual Langfuse integration (A10) | Export, read back, compare, deep link | **NOT_RUN** during T04.1 preflight. Prepared in [the plan](langfuse_integration_plan.md) | PENDING_USER_ACTION |

Remaining limitations: unverified compatibility with the real Langfuse service (id mapping, response shape, ingestion delay, unit counting), overhead on a real inference workload is unmeasured, texts under 3 characters are not scanned in payloads, mixed destinations after a destination change are reported but not merged.


## T04.2 controlled integration preflight

The user accepted T04.1 local hardening and approved the single-run integration plan. JP preflight, project-scoped authentication and Hobby headroom passed. The live run used metadata-only export and read-back. The historical local PASS results remain scoped to the keyless sink and stub.

| AC | Expected | Actual | Status | Evidence |
|---|---|---|---|---|
| A10 OBS-04 | Actual Langfuse submission and read-back for one trace and 38 observations | One trace and 38/38 observations confirmed in JP, with matching hierarchy. One POST, five read-back GETs and one project-identity GET. | PASS | [Preflight and request counts](langfuse_integration_plan.md#t042-execution-record) |
| A09 link | Working link to the matching project and trace | Stored delivery provenance points to JP. The authenticated UI opened the trace in the dedicated project. | PASS | [Execution record](langfuse_integration_plan.md#t042-execution-record) |
| A18 outbound privacy | Metadata-only payload and exact approved destination | The exact approved JP origin and the outgoing metadata-only payload passed the export policy. No raw prompts or outputs exported. | PASS for controlled export | [Scope and data policy](langfuse_integration_plan.md#scope-and-data-policy) |
| P0-A | Complete vertical slice with real export/read-back and no business or gate changes | Local before/after gate verdict and digest matched across full export and confirmation on a loopback stub. JP before/after business evidence matched. The JP candidate's gate was first computed after export (FAIL, exit 10, replay matched, release ineligible). Live gate before/after is NOT_RUN. | PASS for controlled vertical slice | [Checkpoint evidence](#p0-a-checkpoint-verification-checkpoint-a-core-engine) |

T04.2 local regression re-run: **352 passed, 0 failed, 0 skipped**, 88.6% statement coverage and 88.1% combined coverage on PostgreSQL Docker. Migration `0005_t041`, Alembic drift, Ruff, and documentation consistency checks passed. These are local results. [Commands and evidence](../../worklog.md#t042--controlled-integration-preflight)

## T05 execution evidence

All results are local and synthetic: a localhost HTTP fixture, controlled DNS/TLS test doubles and PostgreSQL 16.15 on Docker. No real external application, LLM or paid service was called. Inference and external service cost are USD 0. Keyless and no Langfuse or HTTP target settings in the test process.

| Criterion | Expected | Actual | Status |
|---|---|---|---|
| A11 validation parity | Preflight uses the worker's authorization and DNS policy | `POST /v1/targets/{id}/validate` and dispatch share `_authorized` and `_resolve`. The worker repeats both and revoked authorization stops before POST. | PASS (local) |
| A11 refused destinations | Disallowed destination, redirect, userinfo, private or mixed DNS answers never connect | Controlled transport tests assert zero dispatched requests. Redirects are returned as `http_redirect` and not followed. | PASS (local) |
| A11 typed failures | Timeout, TLS, size, encoding, content type, mapping and usage errors are typed | Parametrized contract tests and a stream cap test. HTTP errors are never retried automatically. | PASS (local) |
| A18 credentials | Credential scoped to its endpoint and never persisted or echoed | Alias scoped by endpoint list. A runtime secret in the rendered prompt is rejected before DNS. A secret in a decoded output value or key (including JSON-escaped forms) rejects the response. | PASS (local) |
| Budget semantics | Unsent releases, ambiguous holds, unknown cost never zero | Workflow tests on PostgreSQL for evaluation-only and fixture-accounted modes, timeout before dispatch, stale dispatch hold with fencing, cancel before POST. | PASS (local) |
| Telemetry privacy | HTTP evidence stays local | Exporter refuses HTTP-mode experiments (`http_target_telemetry_local_only`). | PASS (local) |

Review findings fixed in this checkpoint: (1) a structured response containing a runtime secret with a quote character passed the check because the JSON serialization escaped it, now scanned on decoded values and keys; (2) a rendered prompt containing a runtime secret could reach the target, now refused before DNS; (3) an object output was accepted for a QA case, now only for extraction; (4) the new pre-send cancel check also cancelled admitted mock attempts and broke the T02 and T04 contract, now limited to HTTP attempts. Regression tests cover each.

Local run: **406 passed, 0 failed, 0 skipped**, 89% statement coverage (3182 statements), Ruff, Alembic (no new operations) and documentation consistency passed. GitHub Actions results are recorded in the [worklog](../../worklog.md#t05--implementation-handback).

## T06 execution evidence (keyless)

All results are local: a loopback provider fixture written from the documented OpenRouter response shapes, controlled transport doubles and PostgreSQL 16.15. **No live provider request, key, credit or spend exists.** Inference and external service cost are USD 0. The real-provider contract check (A12 opt-in) is NOT_RUN and needs the owner's approval ([pilot plan](llm_pilot_plan.md)).

| Criterion | Expected | Actual | Status |
|---|---|---|---|
| A12 prompt and model provenance | Exact prompt version, checksum, requested and returned model, price snapshot pinned | Manifest stores the prompt asset and canonical checksum (version or system change alters it), the pricing snapshot and the profile digest. Each attempt stores requested and returned model, finish reason and generation id. | PASS (local) |
| A12 unsupported options rejected | Unknown fields, models, templates, variables | Strict contract rejects 15 malformed profiles. Unapproved model, endpoint and missing credential are refused at create and validate with nothing sent. Unknown template variables, a prompt without a version and missing context are refused. | PASS (local) |
| A12 usage and error normalization | Success, missing usage or cost, auth, rate limit, provider error, timeout, truncation, malformed, leak | Workflow and unit tests cover each, with typed classes. HTTP 200 with an error body, empty output or truncation is not a correct answer. | PASS (local) |
| A05 cost accounting | Reported vs computed vs unknown kept apart, unknown held, never zero, cap respected | REPORTED 12 and COMPUTED 10 hand-checked, difference kept. Missing usage, every non-2xx status (including 400, 401, 402, 403, 404, 429), error body, malformed, timeout and a cost above the reservation are held. No status is assumed cost-free. A held attempt is released only by an audited reconcile. Reported cost rounds up. | PASS (local) |
| A05 budget invariants | Atomic admission, exact cap, concurrency, cancel, recovery | Cap below one reservation refused. A 160-micro cap runs one case and blocks three. After a cost above the reservation, further dispatch stops (interim, ADR-14 proposal). Concurrent admission under a tight cap never oversubscribes. Cancel before POST releases. A stale dispatch is held and never resent. Independent SQL ledger checks run on every case. | PASS (local) |
| Retry and idempotency | No automatic retry, no exactly-once claim | One POST per case even with `max_attempts` 3. No idempotency header. | PASS (local) |
| A18 credentials and privacy | Key only as Bearer, absent elsewhere, metadata-only local telemetry | The key is absent from reports, manifest, telemetry and errors. Prompts, outputs and system text are absent from telemetry. The exporter refuses `llm` evidence. A key echoed in provider metadata is dropped. | PASS (local) |
| Evaluation compatibility | Same scorers, comparable by model axis, never release eligible | Model comparison is compatible with the target axis allowed, gate FAIL (exit 10) replays identically, `release_eligible` false, a release baseline is refused. | PASS (local) |
| Real contract check | Live provider behavior | NOT_RUN. Cost unit, rejection billing, routing availability and token basis are unverified. | PENDING_USER_ACTION |

Review: a separate read-only reviewer agent (not an external audit) found no Critical or Major issue. Fixed from its notes (and later, in T06.1, no status settles at zero): provider metadata is secret-scanned, prompt rendering is single pass (a case input containing `{context}` is no longer substituted). Accepted residual risks: a cost above the reservation is held at the reservation (the ledger cannot record spend above a hold, the figure stays in `response_meta`, and ADR-14 is proposed to fix it), a malformed 200 discards billed usage and holds pessimistically, a computed cost depends on the owner's price snapshot, the 0006 downgrade fails if real-provider rows exist.

## T06.2 financial accounting evidence (ADR-14, keyless)

All local: PostgreSQL 16.15, a loopback provider fixture and an independent oracle (`oracle()` in `tests/test_t06_financial.py`, written from the ADR and not calling production code). No provider request, no key use, USD 0.

| Criterion | Expected | Actual | Status |
|---|---|---|---|
| Actual below, equal to, above the reservation (within cap and above cap) and unknown | Account equals the oracle for each path | Five paths match: 12 per request, 160 per request, 3 × 12 + 200, 1,000,000, and four holds. Overrun, liability and breach flags match. | PASS (local) |
| No double counting | Spent plus overrun equals actual cost, one overrun per attempt | `check_ledger` (SQL from raw rows) holds in every test. A second `OVERRUN` for an attempt, a wrongly shaped event and a direct account update are rejected by the database. | PASS (local) |
| Overrun versus breach | Reservation overrun below the cap is not a breach | `over-last`: overrun 40, liability 236, breach false. `over-cost`: liability 1,000,000, breach true. | PASS (local) |
| Dispatch after an overrun | No new admission, in-flight requests still settle | Sequential run: 1 request, 3 blocked. Four concurrent requests all in flight: four overruns recorded, ledger consistent. | PASS (local) |
| Reconciliation | Audited, idempotent, concurrent-safe | Overrun recorded once. The identical request returns the same record with no new event. A different actual or reason gets 409. Four racing identical requests record one overrun. | PASS (local) |
| Failure handling | Cancel, crash, late settlement, recovery | Cancel after an overrun keeps liability and cancels the rest. A crash after the request is recovered as a hold, not resent, then reconciled with an overrun. A stale worker records nothing. | PASS (local) |
| Gate | An overrun cannot PASS. A FAIL stays FAIL | Overrun alone gives INCONCLUSIVE (exit 20). With a failing critical rule the verdict is FAIL (exit 10) and the report lists `budget-integrity` INCONCLUSIVE. Replays are identical. A baseline from an overrun run is refused. | PASS (local) |
| Backward compatibility | Historical rows and digests unchanged | Mock and earlier provider rows read as zero overrun after `0007` up, down and up. New evidence keys appear only for model targets, and the new outcome only when an overrun exists. | PASS (local) |
| Migrations | Guards on real rows, safe rollback | `0007` rolls back and forward over provider rows and refuses once an overrun exists. `0006` refuses with `REPORTED` rows. Both run on throw-away test databases. The development database was upgraded additively only. | PASS (local) |

Review: a separate read-only agent (not an external audit) found no Critical or Major defect. Minor items: the per-event audit list lacked the overrun delta (fixed, with a test) and a hold flagged by the older interim rule would not halt dispatch (no such persisted run exists in the development database, which I did not scan beyond its migration state).

## T06.3 staged execution evidence (keyless)

All local: PostgreSQL 16.15 and the loopback provider fixture. No provider request, no key use, USD 0.

| Criterion | Expected | Actual | Status |
|---|---|---|---|
| Limit enforced at the database boundary | Only the first attempt is admitted, whatever the worker does | Experiment with `dispatch_limit` 1: one request, job `PAUSED`, lease cleared, three of four cases `PENDING`. A raw SQL insert of a second attempt is refused by the trigger. Three concurrent inserts for one free slot: one succeeds, two are refused. | PASS (local) |
| No bypass by restart, expiry or competing workers | A paused job cannot be claimed | Restarted workers and four racing claims return nothing. A lease expiry has nothing to take over. A worker that died holding the only allowed attempt is recovered as an ambiguous hold, not resent, and the job pauses with zero requests sent. | PASS (local) |
| Audited, idempotent resume | Actor, reason, audit row, one increase | Resume raises the allowance by exactly the request and records actor, reason, dispatched count and allowance before and after. The same key and body replays with no second increase. The same key with another body is 409. A new key after the increase is 409. Four racing resumes: one 202, three 409. | PASS (local) |
| Invalid or unauthorized resume | Rejected, no change | Wrong token 401. Wrong confirmation, more than the pending cases, a stale `expected_dispatched`, zero dispatches, empty reason and a missing key are all refused. A resume on an experiment with no checkpoint or before the first pause is 409. | PASS (local) |
| Valid resume | Runs exactly the remaining cases, total within the limit | Two staged resumes (1 then 2 more, then the last 2) send each case once, four requests in total, job `COMPLETED` and `COMPLETE`, no span left open. | PASS (local) |
| Cancel and states | Pending cases are cancelled not failed, resume refused | Cancel while paused: pending cases `CANCELLED`, job `CANCELLED` with `cancelled_while_paused`, trace closed. Resume then 409. A paused or cancelled-while-paused experiment cannot become a baseline. | PASS (local) |
| Resume policy | Block on overrun, holds, operational failure, model mismatch, missing evidence. Not on a wrong answer | Each blocker refuses resume with its own code. Reconciling an attempt clears its blockers. A wrong extraction answer is scored as an evaluation failure and does not block. Model match accepts the same model or a dated snapshot only. | PASS (local) |
| Immutability | Manifest unchanged, rows append-only | The manifest checksum is identical before and after pause and resume. The limit cannot be changed, the allowance cannot be lowered or raised without an audited resume, audit rows cannot be edited. Old create requests still replay (their digest is unchanged). | PASS (local) |
| Existing behavior | Mock and HTTP unaffected | Experiments without a limit have no checkpoint, no manifest key and no new API field. A mock experiment can use the limit and pauses after two attempts. The existing suite passes unchanged. | PASS (local) |
| Provider identity | Response value or "unavailable", never inferred | `serving_provider` is the sanitized response `provider` with `provider_identity: reported`. Missing, malformed, non-string or secret-like values give `unavailable`. The requested model, the requested routing and the returned model are stored separately. | PASS (fixture) |
| Legacy holds (ADR-14 follow-up) | Count affected rows | Read-only inspection of `evalops_dev` (0008): 3 experiments, all mock; 0 attempts with `response_meta`, 0 REPORTED, COMPUTED or RECONCILED events, 0 overrun events, 0 holds, 0 accounts with overrun, 0 checkpoints. The 54 leftover `evalops_test_*` databases (5 have the provider column): 0 provider attempts, 0 legacy flagged holds, 0 overrun events. A rebuilt legacy-style hold reconciles into a recorded overrun. | VERIFIED: none affected |
| Live behavior | Real provider | NOT_RUN | PENDING_USER_ACTION |

Review: a separate read-only agent (not an external audit) found no Critical or Major issue. Fixed from its notes: the request digest of earlier experiments is preserved (an old idempotent create still replays), a reconciled attempt no longer blocks resume forever, model matching no longer accepts a different model that shares a prefix, and `experiment run` exits 40 when it stops at a checkpoint. Accepted: a pause takes precedence over the `ambiguous_dispatch` terminal reason (the ambiguous items stay in the evidence), and attempts marked "not dispatched" count against the allowance, which is conservative.

## T06.4 final preflight and acceptance readiness (keyless)

Repository check: branch `feat/t06-real-llm-gateway` at `47b6130`, equal to its remote, clean tree before this checkpoint. `main` is `e34f4c6` (accepted T05) and contains no T06 commit. CI 47972918433, Security 47972918535 and Evaluation gate 47972918498 succeeded on `47b6130`. Repository Private, default branch `main`.

| Check | Result | Status |
|---|---|---|
| Rehearsal of the planned pilot with the real CLI and API against a loopback fixture | Two models on the same six-case dataset, one dispatch then pause per experiment (exit 40), explicit resume, six dispatches each, twelve in total, no retry, concurrency 1. A seventh attempt is refused by the database. | PASS (fixture) |
| Request contract | Every request body is checked: model, two messages, `max_tokens` 64, `stream` false, temperature 0, seed 7, routing block with `max_price` from the snapshot, Bearer credential. | PASS (fixture) |
| Financial evidence | Reservation 12 and 87 micro-USD per request. Spend recomputed with Decimal equals the ledger. No hold, no overrun, no breach. Actual provider cost unverified. | PASS (fixture), live NOT_RUN |
| Compatible evaluation | Same dataset, prompt, scoring and execution. Comparison compatible with only the target axis changed. | PASS (fixture) |
| Stop conditions | A model-mismatch issue keeps the first experiment paused, refuses resume and leaves the second experiment uncreated. | PASS (fixture) |
| Cross-experiment behavior | Two queued experiments run independently. Sequential creation and per-experiment `experiment run` are the control. | PASS, documented |
| Privacy | The credential is absent from every table, report and trace. No prompt text in telemetry. Export is refused for model targets. | PASS (fixture) |
| Dataset review | Six cases, checksums and rendered inputs ready. Not reviewed, not frozen. | PENDING_USER_ACTION |
| Live provider verification | [Checklist](t06_live_verification_checklist.md) prepared, every box open. | NOT_RUN |

Local regression for this checkpoint is recorded in the [worklog](../../worklog.md#t064--final-preflight-and-acceptance-readiness).

## T06 closure preparation

The consolidated evidence, its labels (VERIFIED_LOCAL, VERIFIED_FIXTURE, DOCUMENTED, NOT_RUN), limitations and blockers are in the [T06 acceptance summary](t06_acceptance_summary.md). T06 stays BLOCKED (PENDING_USER_ACTION) and is not accepted. The pilot dataset stays NOT_REVIEWED.

## P0 delivery evidence (T12 to T14)

Per-criterion verdicts, environment, build and limitations are in the [T13 acceptance matrix](t13_acceptance_matrix.md). Disposition: **NOT ACCEPTED**. P0-B is BLOCKED because no permissioned real application has been run and the owner has not accepted the real provider pilot. (That sentence described the audited build `859020d`, before the T06 pilot of 2026-12-09, whose results are in the [live verification checklist](t06_live_verification_checklist.md).)

## T07 to T11 and final verification

Per-criterion method, evidence, result and limitation for A01 to A21 are in the [final acceptance report](final_acceptance_report.md). Disposition: **NOT ACCEPTED**.
