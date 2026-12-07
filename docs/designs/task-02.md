# T02 · Thực thi mock có ledger

**PROPOSED design** pending review. It covers Keyless runner, job state và budget ledger. [Requirements](../requirements/task-02.md)

## Responsibilities, models and integration

Manifest pins config, prompt digest and evaluator versions. POST estimate/create/cancel and GET progress. Transaction writes manifest/work items, worker fence and attempt reservations. Transport returns capability-aware evidence. Snapshot pins scenario and repeat index. Atomic compare-and-reserve across worker slots.

**Deliverable and integration boundary** — Stable keyless run results, budget preflight/reconcile, scenario provenance, cancel and crash evidence. Dependencies are T01. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Stub targets never use network. Distinguish timeout, rate limit, errors and missing usage. Cancellation stops new dispatches, attempts in flight reconcile. Ambiguous sends retain hold. Repeated create with changed body conflicts.

**Verification approach** — Mock scenarios. Delivery races and bound tests. Idempotency, progress without duplicate result, bounded retry, interrupt and no redispatch of ambiguous attempts, mock measured versus unknown dollars. Track each verdict against A03 A04 A05 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T02. Mock USD remains synthetic. Paid activation deferred. Durability and atomicity require a transactional DB and recovery tests. Automatic recovery is limited to known-safe work.

## T00.1 refinement

Persist claim/lease fences, job idempotency and dispatch intent separately. Reserve budget atomically with intent. Reclaim proven unsent work. Hold uncertain amounts during reconciliations. Verify ledger and terminal writes atomically. [Queue design](../ARCHITECTURE.md)
