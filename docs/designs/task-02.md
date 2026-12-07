# T02 · Thực thi mock có ledger

**Authorized design**, implemented in T02. Refinements below record the exact behavior. It covers Keyless runner, job state và budget ledger. [Requirements](../requirements/task-02.md)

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

## T02 implementation refinements

- **Modules** — `execution.py` (models), `budget.py` (money and ledger operations), `targets.py` (contract and scripted mock), `experiments.py` (manifest, create, cancel, report), `worker.py` (queue, lease, dispatch, recovery), routes in `api.py`, migration `0002_t02`.
- **Queue** — claim is one `UPDATE ... WHERE experiment_id = (SELECT ... FOR UPDATE SKIP LOCKED)`. The fence token increases on every claim. Every worker write locks the job row and requires the same fence, the same owner and an unexpired lease measured by the database clock. A background heartbeat extends only a current lease. The send step is refused if the remaining lease is shorter than the attempt timeout.
- **Dispatch admission** — one transaction: job lock, work item lock, balance compare-and-reserve under the account row lock, attempt `INTENT`, `RESERVE` event, item `IN_FLIGHT`. The target call happens outside any transaction. Settlement is one transaction: attempt outcome, ledger event, evaluation and item state.
- **Database guards** — triggers enforce job and work item transitions, immutable terminal rows, append-only attempts and ledger events, immutable experiments (frozen dataset and checksum required at insert) and a budget account that changes only through ledger events. Check constraints reject oversubscription (`reserved + spent + held <= cap`).
- **Lock order** — job, then work item or attempt, then budget account. Every path uses the same order.
- **Evaluation** — the T01 `evaluate` and `aggregate` are called as they are. An evaluator exception becomes an `EVALUATOR_ERROR` result. Items that never produced output are scored with MISSING evidence.
- **Limits** — one worker process is the supported topology. Concurrency uses bounded threads inside it. No exactly-once guarantee for external effects. Lease timing relies on the database clock and a lease TTL longer than the attempt timeout.
