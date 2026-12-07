# T02 · Thực thi mock có ledger

**IN_PROGRESS**. Authorized by the user on 2026-12-07 ICT. Refinements below are the implemented behavior.

- **Objective** — Keyless runner, job state và budget ledger.
- **Requirement IDs** — R-03 R-04 R-05 R-18.
- **Dependencies** — T01. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Frozen fixture, prompt template and bounds. Mock price table/version. Approved DB/worker design.
- **Output and deliverables** — Stable keyless run results, budget preflight/reconcile, scenario provenance, cancel and crash evidence.
- **Functional requirements** — Manifest pins config, prompt digest and evaluator versions. POST estimate/create/cancel and GET progress. Transaction writes manifest/work items, worker fence and attempt reservations. Transport returns capability-aware evidence. Snapshot pins scenario and repeat index. Atomic compare-and-reserve across worker slots.
- **Business rules and failure cases** — Stub targets never use network. Distinguish timeout, rate limit, errors and missing usage. Cancellation stops new dispatches, attempts in flight reconcile. Ambiguous sends retain hold. Repeated create with changed body conflicts.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A04 A05 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Mock scenarios. Delivery races and bound tests. Idempotency, progress without duplicate result, bounded retry, interrupt and no redispatch of ambiguous attempts, mock measured versus unknown dollars.
- **Approval** — Approve T02. Mock USD remains synthetic. Paid activation deferred.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

JOB-04 and JOB-05 cover worker death, lease expiration, old-worker fencing and transactions across duplicate admission, cancellation and concurrent execution. BUD-04 verifies recovery across unsent, ambiguous and settled states.

## T02 implementation refinements

Authorized scope only: scripted mock, keyless, USD 0 actual cost. Baseline registry, comparison, gates, Langfuse, HTTP and model targets stay out of scope.

- **Manifest** — immutable row, no timestamps inside. It pins the dataset version, checksum and per-case digests, scoring spec and evaluator versions, metrics, prompt template and digest, target adapter, capabilities, scenario and its digest, execution bounds, price table and digest, budget cap and provenance. Identical requests give identical `manifest_checksum` whatever the idempotency key.
- **Metric applicability** — every requested metric must apply to at least one case, otherwise 422. Inapplicable case/metric pairs are scored `N/A` by the T01 evaluator.
- **Money** — integer micro-USD. Reservations and estimates round up. Cost classes are simulated, estimated upper bound, reserved, held unknown and actual billed (always 0).
- **Budget exhaustion** — a work item whose worst-case reservation exceeds the available balance is `BUDGET_BLOCKED`, never sent, and scored MISSING. The experiment ends `COMPLETED` with `completion=PARTIAL` and `terminal_reason=budget_exhausted`. Creation is rejected only if the cap cannot fund one attempt.
- **Unknown cost** — a missing usage report, a timeout or a provider/execution error without usage keeps the full reservation as a hold (`UNKNOWN` provenance). A hold is resolved only by recovery proof or an audited reconcile call. A `rate_limit` response reports explicit zero usage and is a known zero simulated cost.
- **Retries** — `provider_error`, `rate_limit` and `timeout` retry up to `max_attempts`. Each retry has its own attempt identity and reservation. A timed-out attempt keeps its hold. `execution_error` does not retry.
- **Recovery rule** — an attempt left in `INTENT` by a dead owner is settled from the mock provider's receipt, released if the provider has no record, or, for a target without receipt lookup, held as `AMBIGUOUS` and its work item is not resent. The experiment then ends `INTERRUPTED`.
- **Mock provider receipt** — the scripted mock models a provider that dedupes on the attempt id and refuses an attempt already abandoned. This is an ASSUMPTION about the mock only. Real adapters need their own idempotency evidence before any resend (T05/T06).
- **API** — cancel takes an empty JSON body `{}`. `Idempotency-Key` header is required on create. Reconcile is an operator action recorded on the attempt and in the ledger.
