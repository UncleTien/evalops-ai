# T02 · Thực thi mock có ledger

**PROPOSED**. Pending task authorization.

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
