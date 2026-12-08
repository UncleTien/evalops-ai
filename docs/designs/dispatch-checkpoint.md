# Persistent dispatch checkpoint (staged execution)

**Status: IMPLEMENTED (T06.3), keyless.** Migration `0008_t06_checkpoint`. Decision record: ADR-15.

## Purpose

A paid or otherwise sensitive experiment must be able to run a first slice, stop durably, and continue only after a person reviews that slice. The stop cannot depend on API timing, on a manual cancel, or on a worker process staying alive.

## Contract

- **Manifest.** `execution.dispatch_limit` (optional integer, at least 1) is part of the immutable, checksummed manifest. The key is absent when unset, so every earlier manifest, request digest and evidence snapshot is byte-identical. Mock and HTTP targets can use it too.
- **Persistent state.** `dispatch_checkpoint` holds `dispatch_limit`, the current `allowance` (starts equal to the limit) and a `resumes` counter. `checkpoint_resume` is an append-only audit of each resume: number, actor, reason, dispatched count, allowance before and after, idempotency key and request digest.
- **Admission boundary in the database.** A `BEFORE INSERT` trigger on `attempt` locks the checkpoint row and counts the experiment's attempts that are not `ABANDONED_UNSENT`. It refuses the insert when the count has reached the allowance. Concurrent inserts serialize on the row lock, and an attempt cannot move back from `ABANDONED_UNSENT` (the existing attempt guard forbids it). The worker checks the same bound earlier so it pauses cleanly. The trigger is the backstop that holds even if the worker were wrong.
- **Pause.** When the allowance is reached and cases remain, the worker moves the job `RUNNING → PAUSED`, clears the lease, closes its job span with status `checkpoint_paused` and leaves the experiment trace open. A `PAUSED` job cannot be claimed, so a worker restart, a competing worker or lease expiry cannot start it. If a worker died holding the only allowed attempt, the next claim recovers that attempt as ambiguous (never resent), counts it, and pauses.
- **States.** `PAUSED` is a non-terminal job state beside `QUEUED`, `RUNNING`, `CANCEL_REQUESTED`, `COMPLETED`, `FAILED`, `CANCELLED` and `INTERRUPTED`. Pending cases in a paused experiment stay `PENDING`. They are not failures and the job has no completion value. A paused experiment is not finished evidence: it cannot become a baseline or a gate candidate (`experiment_not_finished`).
- **Resume.** `POST /v1/experiments/{id}/checkpoint/resume` with the operator token, an `Idempotency-Key` header and `{actor, reason, additional_dispatches, expected_dispatched, confirm: "resume-checkpoint"}`. One transaction locks the job then the checkpoint and checks that the job is `PAUSED`, that `expected_dispatched` equals the current count (a stale review is refused), that there are no blockers, and that the request does not exceed the pending cases. It raises the allowance by exactly `additional_dispatches`, writes the audit row and moves the job `PAUSED → QUEUED`. The worker then dispatches at most that many more and pauses again.
- **Idempotency.** The same key with the same body returns the recorded result (200) with no second increase. The same key with a different body is `409 idempotency_conflict`. A new key after the allowance was raised is `409 not_paused` or `checkpoint_state_changed`. Racing resumes raise the allowance once.
- **Blockers (resume refused with `resume_blocked_<reason>`).** `overrun` (any recorded overrun or liability above the cap), `unreconciled_holds` (unknown or ambiguous cost not yet reconciled), `operational_failure` (an attempt ended in a provider or transport error, a timeout or ambiguity and was not reconciled), `model_mismatch` (a returned model that is not the requested model or a dated snapshot of it) and `response_evidence_missing` (a successful provider response without a returned model or usage). A wrong answer is an evaluation result and is never a blocker. A held attempt is cleared by reconciliation (open money). An attempt whose money is already final (a settled but rejected output such as truncated, filtered, tool call or empty, a failure before dispatch with the reservation released, or a settled response without a returned model) is cleared by `POST /v1/experiments/{id}/attempts/{attempt}/acknowledge` with `{reason, confirm: "acknowledge-attempt"}`. It records actor and reason, writes no ledger event, changes no outcome, never resends and refuses held attempts. `overrun` and `model_mismatch` have no acknowledgement: cancel is the only way out.
- **Cancel.** Cancelling a paused experiment cancels its pending cases (not failed), moves the job to `CANCELLED` with `terminal_reason: cancelled_while_paused` and completion `PARTIAL`, and closes the trace. Resume afterwards is `409 experiment_cancelled`.
- **Visibility.** `GET /v1/experiments/{id}/checkpoint`, plus a `checkpoint` block in the experiment view and the report (limit, allowance, dispatched, remaining allowance, pending cases, state, resumes, blockers, audit). It is absent for experiments without a checkpoint. `experiment run` in the CLI exits 40 when it stops at a checkpoint.

## Invariants preserved

Budget admission, reservation and the overrun halt are unchanged and run after the checkpoint check inside the same transaction. Lease, fencing and recovery rules are unchanged: a resume re-queues the job and the next claim advances the fence. The lock order stays job, then checkpoint, then work item, then budget account. The dispatch limit is immutable. The allowance can only grow through an audited resume, and the database rejects any other change.

## Migration, compatibility and rollback

`0008` adds two tables, the attempt trigger, the `PAUSED` job state (check constraint and the job guard rewritten from its live definition) and nothing else. Existing rows are untouched and no existing experiment has a checkpoint. Downgrade is refused once any checkpoint, resume record or paused job exists, because they are execution evidence. Rollback strategy: roll forward, or restore the backup taken before the upgrade. Rolling back an empty database is allowed and tested.

## Known limits

No automatic resume. No separate acknowledgement object for a blocker other than reconciling the attempt. `ABANDONED_UNSENT` attempts do not count against the allowance by design, since nothing was sent.
