# T13 · Independent system audit design

**DONE** (owner acceptance 2026-12-10; the independent review was waived by the owner and not performed, see the worklog). [Requirements](../requirements/task-13.md)

Use a clean candidate build pinned by artifact and migration digests. Execute integration and end-to-end suites through public entry points. Derive oracle values and failure expectations independently of production evaluator code. Record evidence for expected/cancelled/infra failures, stale leases, duplicate receipts, missing pricing, cap saturation, denied egress, sanitized traces and gate compatibility. Use controlled endpoints and transport fixtures.

Verify both UI and CLI artifact identity. Run keyless A from clean storage. Check B through authorized real pilot evidence and a permissioned app run. Measure queue wait, successful and error latency distributions, throughput, worker concurrency, CPU/memory and DB volume for a registered environment, N, job mix and replication count. Compare with approved acceptance thresholds or mark measurements descriptive if thresholds have not been set. Include denominators and coverage.

Final matrix stores requirement, checkpoint, test ID, environment, mode, build/data/policy hashes, expected versus actual, verdict, evidence location, limitations and reviewer action. A required BLOCKED/SKIP/FAIL stays open. Run EvalBench only with benchmark, provider and budget approvals, and otherwise record separately as not run. [Acceptance](../testing/acceptance_criteria.md)


## Telemetry overhead follow-up

With separate authorization for a real-inference workload, measure telemetry OFF and ON for the same model, dataset, concurrency and workload settings. Hold admission and retry policy constant. Report median duration, tail latency and per-item overhead alongside provider variance. Keep these results separate from T04's mock medians of 0.355 s OFF and 0.535 s ON (about 50.7%, or approximately 10 ms per work item). No real-inference test has run.
