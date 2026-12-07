# ADR-14 proposal: provider cost above the reservation (budget breach)

**Status: PROPOSED. Not implemented. Needs the owner's approval before any schema or ledger change.**

## Problem

The ledger admits a request only if a worst-case reservation fits under the cap. When the provider later reports a cost above that reservation, today the attempt is held at the reservation and the true amount is only stored in `attempt.response_meta`. The ledger therefore understates real liability, and the reconcile route rejects an actual above the hold. Two further gaps: a breach does not stop later dispatches in the schema (only the interim worker rule below), and real exposure cannot be summed from the ledger.

## Terms

| Term | Meaning |
|---|---|
| Admission limit | `cap_micro`. A new request is admitted only if its reservation fits. |
| Reserved | Worst case held while a request is in flight. |
| Settled | Provider cost known and not above its reservation. |
| Held | Cost unknown or ambiguous, kept at the reservation. |
| Liability | Provider-reported or reconciled cost, including any part above the reservation. |
| Overrun | `liability − reservation` for one attempt, when positive. |
| Budget breach | `settled + held + overrun` for the experiment exceeds the cap, or any overrun exists. |
| Outstanding reconciliation | A hold or an overrun that no operator has reviewed. |

## Proposal

1. Add `budget_account.overrun_micro` (default 0, not negative) and a ledger event kind `OVERRUN` with a new delta column `d_overrun`. An attempt whose reported cost `C` exceeds reservation `R` writes `SETTLE` with `d_spent = R` (unchanged) and `OVERRUN` with `d_overrun = C − R`. Spent plus overrun then equals the true liability. The account is updated only by the existing ledger trigger.
2. Replace the oversubscription CHECK with `reserved + spent + held <= cap` unchanged for admission, and a separate non-negative `overrun_micro`. Overrun may legitimately push total liability above the cap. The view reports `breach: true` and `liability_micro = spent + held + overrun`.
3. Admission policy: while `overrun_micro > 0`, the worker admits no new request for that experiment (remaining items become `BUDGET_BLOCKED`, evidence stays `PARTIAL`). The owner clears it by reconciling with an audited note, which cannot reduce the recorded overrun below the reported cost. A cross-experiment account cap is out of scope.
4. Reconcile route: `actual` may exceed the hold when it records an overrun, with provenance `RECONCILED`, instead of the current 409.
5. The report shows liability, overrun, breach and outstanding reconciliation separately from spent and held, and the gate treats a breach as `INCONCLUSIVE` at best.

## Interim behavior already in this branch (no schema change)

When a provider cost above a reservation is observed, the attempt is held at the reservation, flagged `exceeds_reservation` in `response_meta`, and the worker admits no further request for that experiment. This stops exposure growth but still does not record the overrun in the ledger.

## Migration impact and compatibility

One migration `0007`: add `overrun_micro` and `d_overrun` (defaults 0), a new event kind, the relaxed CHECK and trigger update. Existing rows get zero overrun, so every existing experiment, evidence digest and gate report keeps its meaning. Existing invariants (account equals the sum of events, no oversubscription of reserved, spent and held) stay and the new column is in the same equality check. Downgrade is refused when any `overrun` exists, as in `0006`. Evidence snapshots gain an `overrun_micro` field. Old snapshots have none and are read as zero.

## Test strategy

Independent SQL checks that account equals the event sums including overrun, that reserved, spent and held never exceed the cap, that the overrun equals reported minus reservation, that admission stops after a breach and concurrent workers cannot slip a request past it, that reconcile of an overrun is audited and cannot be repeated, that old snapshots and gate replays are unchanged, and a migration up, down and refused-down test with data.

## Decision requested

Approve, change or reject the proposal. Until then the interim stop rule applies and the pilot's tiny worst case (see the pilot plan) makes a breach very unlikely.
