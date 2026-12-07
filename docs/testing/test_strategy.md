# Test strategy

**PROPOSED** for implementation. This document defines required verification. T00 executed documentation checks and selected reference static tests only. Project test and experiment results will be recorded in [worklog](../../worklog.md).

| Tier | Scope and evidence |
|---|---|
| Unit | Canonicalization and equivalent formats, formula oracles, status/denominator distinctions, duplicate detection, gate truth table, error/usage normalization, paired statistical examples, retry policy. Unit tests run deterministic and keyless. |
| DB integration | Real DB engine of approved stack, migration up/restore or recovery, empty and existing revisions, immutable snapshots, booking atomically across concurrent transactions, split integrity, worker fencing/idempotency, pre-send and post-send crash boundaries, deadlocks and rollback. |
| Contract | Validate API schema/status/idempotency, typed error envelope, mock/HTTP/model adapters using controlled transports, budget meters, artifact schema and trace mappings. Keep application HTTP and live provider in separate suites. |
| End to end | From import and freeze candidate fixture through run, explicit approved mock baseline, comparison, CI/CLI exits and report view. Targeted Playwright for run detail and accessibility semantics. T04 adds approved Langfuse observation export test and outage handling. |
| Regression | Gold fixture set with PASS/FAIL/INCONCLUSIVE, comparison/cost/coverage invariants, cross-version provenance and record immutability. Snapshot only stable evidence fields. Store exact code/config digest with results. |
| Failure injection | Mock wrong/malformed output, missing usage, timeout/rate limit/provider errors, scorer/worker crash, cancellation and over-budget, telemetry outage. Outcomes must signal correct domain failures and no unintended request. |
| Security | Scoped operators and read-only reviewers, secret-redacted reports and traces, denied destinations and redirect refusal via controlled transport, non-network schema validation, limits, invalid mappings, untrusted content kept as data, CI fork and secret isolation. External resources require permission. |
| Live provider | Separate opt-in suite. No key needed in default CI. Pin provider/model, config, budget and actual usage in report. Quality claims only from the real-run evidence and approved score scope. |
| User acceptance | Operator manually checks dataset/freeze lineage, approves a specific mock baseline, sees correct critical regression and missing evidence, follows approved trace link, and reproduces the verdict from replay. Confirm each task independently. |

Every test result names suite/test ID, mode (doc, mock, local integration, remote observational, paid), command, input hashes where relevant, expected/actual, timestamp, pass/fail/skip reason. A skip does not satisfy a required acceptance check. Require all applicable checks, no blocking gap and user sign-off for DONE. Model calibration and confidence claims use [protocol](../evaluation/evaluation_protocol.md). Link to [test IDs and expected outcomes](acceptance_criteria.md).

## P0-A queue and budget recovery matrix

| Test | Inject or assert | Expected evidence |
|---|---|---|
| JOB-01 | Same scoped idempotency key concurrently, then reuse with altered payload | One manifest/job/work item set and stable identity. Changed payload conflicts. |
| JOB-02 | Cancel before claim and race cancellation vs admission | No new authorization after cancel commits. In-flight reservations and partial outcomes remain visible. |
| JOB-03 | Worker crash or lease expiry before intent, stale heartbeat/late write after replacement | Reclaim only known unsent work. Reject stale fence and duplicate settlement. |
| JOB-04 | Crash immediately after intent or response without committed result | Conservative hold and explicit interrupted/reconciliation path. No blind resend. |
| JOB-05 | Database rollback on partial admission/finalization with multiple slots | Atomic job, result and ledger invariants. Bounded concurrency and no overbooking. |
| BUD-04 | Unsent release, ambiguous hold, settled receipt replay and budget recovery after restart | Reserved/settled/released amounts conserve exactly. No duplicate debit. Unknown actual spend stays labeled. |

## Independent full-system acceptance

T13 runs after P0-B. Verify the independent oracle for dataset validation, scorer, aggregation, denominator and missing/error states. Run full PostgreSQL integration, UI and CLI E2E, baseline/gate replay, controlled failure and security verification, clean data/migration integrity and both offline trace correlation and actual Langfuse integration. Exercise live evidence through the approved B pilot, and run EvalBench only when approved independently. Record performance setup, job mix, latency, throughput, CPU/memory and DB footprint, plus material limitations. The [final matrix](acceptance_criteria.md#final-acceptance-disposition) requires actual evidence and owner acceptance. T14 independently repeats clean setup and demo steps. P1/P2 may be validated later.


## T04 trace and telemetry verification

| Test | Assert | Tier |
|---|---|---|
| OBS-01 | Hierarchy, stable ids, parentage and counts against a hand-derived oracle. Retries, timeouts, evaluator errors, cancellation, recovery and rollback leave correct, non-success evidence | Local sink on PostgreSQL |
| OBS-02 | Context isolation with 4 slots and two concurrent experiments. Telemetry failure (always, partial, disabled, intermittent, DB error) leaves business results identical | Local sink, failure injection |
| OBS-03 | Redaction (unit and end to end), OTLP payload validated against the official protobuf schema, export status machine, backoff, terminal states, read-back, egress guard | Contract tests with httpx transports and a local HTTP stub. **Not an actual Langfuse integration.** |
| OBS-04 | Actual Langfuse export, read-back and deep link | NOT_RUN: prepared in the [integration plan](langfuse_integration_plan.md), waits for the user's credentials and confirmation |
| OBS-05 | Destination authorization, provenance, read-back comparison, payload policy, evaluator timing | Contract tests with local stubs (`tests/test_t041_integration_contract.py`) |

## T03 CI and gate verification

| Test | Assert | Evidence |
|---|---|---|
| GATE-01 | Rule truth table, boundaries, precedence, invalid policies | `tests/test_t03_gates.py` (hand-made evidence) |
| GATE-02 | Replay, idempotent evaluation, policy versioning | `tests/test_t03_release.py` |
| BASE-01 | No self-approval, explicit actor and confirmation, only complete experiments | `tests/test_t03_release.py` |
| BASE-02 | Concurrent promotion has one winner, history and supersession keep old verdicts, append-only at the database | `tests/test_t03_release.py` |
| CMP-01 / CMP-02 | Controlled mismatches rejected, declared axes allowed only by policy, missing metric is INCONCLUSIVE | `tests/test_t03_gates.py`, `tests/test_t03_release.py` |
| CI-01 | CLI exit codes 0/10/20/30 on a real database | `tests/test_t03_cli.py` |
| CI-02 | Workflow configuration policy (pinned SHAs, permissions, triggers, no skips, no paid services) | `tests/test_t03_workflows.py`. Static only. |
| CI-03 | GitHub-executed runs for CI, security and evaluation gate | Recorded in the [acceptance evidence](acceptance_criteria.md#t03-execution-evidence) with run ids |

Local pass, workflow configuration validated, workflow executed and workflow passed are reported separately.

### T05 controlled external HTTP verification

Normal pytest clears inherited target and telemetry configuration before collection. Default HTTPX transports are loopback-only in the regression process. HTTP transport tests inject resolver and transport behavior for HTTPS, exact authorization, certificate error classification, bounds and forbidden destinations. Real HTTP fixture tests bind only to an ephemeral `127.0.0.1` port, drive PostgreSQL through the existing runner, and derive expected scores and ledger movements independently. Existing GitHub CI runs this suite without external credentials. The fixture asserts quality change and operational failure separately, checks report replay and release ineligibility, and checks both cancellation boundaries and stale fencing.
