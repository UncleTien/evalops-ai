# T02 internal technical review

Internal review by a separate read-only agent plus mutation checks. It is **not** an external independent audit.

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Major, reproduced | Recovery looked up the mock receipt, found none, then the old owner's send landed before the abandon, so the attempt was abandoned and resent (two sends for one item). | Fixed. The abandon re-reads the receipt under the attempt row lock that the provider write also takes and settles instead. Regression `test_send_racing_with_recovery_is_settled_not_resent`. Reverting the fix makes it fail. |
| 2 | Major, reproduced | `lease_ttl_seconds` below the attempt timeout made every send refused and the job loop forever with a growing fence. | Fixed. Create rejects `lease_ttl_seconds * 1000 < 3 * attempt_timeout_ms` (422). Test `test_lease_shorter_than_three_attempt_timeouts_is_rejected`. |
| 3 | Minor, reproduced | `BUDGET_BLOCKED` was decided against transient in-flight reservations, so the result depended on slot timing. | Fixed. Admission waits when only other reservations are in the way and blocks only when `cap - spent - held < reservation`. Test `test_budget_blocking_only_when_the_budget_is_truly_short`. |
| 4 | Major (design), reasoned | A job with held or unknown cost reports `COMPLETED/COMPLETE`. | Mitigated. `budget.unreconciled_holds` is exposed on every budget view and report. `completion` still describes work items only. This is a documented semantic, see limitations. |
| 5 | Minor | Docstring said every write re-checks the fence, but the worker's own pre-send abandon does not. | Docstring corrected. The abandon is conditional on the attempt still being INTENT. |
| 6 | Minor | Lock order is not literally uniform (item then account vs attempt then account then item). | Not a defect found. No deadlock constructed. Safety rests on the job row lock serializing fenced paths and one open attempt per item. Design doc wording to be read that way. |
| 7 | Minor | Cancelling a QUEUED job revalidated the dataset and could fail. | Fixed. Cancel parses pinned cases without the integrity gate. |
| 8 | Minor | `AssertionError` for an exhausted pending item could poison-loop a job. | Fixed. The item is settled as TARGET_ERROR. Believed unreachable today. |
| 9 | Minor | Heartbeat TTL could be None for a corrupt manifest. | Accepted. The manifest is immutable and validated at creation. |

Areas reviewed with no defect found: atomic claim, `_lock_job` fencing, ledger conservation and DB checks, idempotent create, cancel race, T01 evaluator reuse, trigger consistency.

## Mutation checks

Each mutation of `worker.py` was applied alone and the T02 suites run. All were detected: fence check removed, release skipped on abandon, unknown usage settled as zero, budget pre-check removed, ambiguous attempts resent, send-allowed check removed, and the receipt re-check removed (finding 1).
