# ADR-14 proposal: provider cost above the reservation (budget breach)

**Status: APPROVED by the owner (T06.2) and IMPLEMENTED in migration `0007_t06_overrun`.** The original proposal text follows, then the implementation notes at the end.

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

## Implementation notes (T06.2)

- **Schema.** `budget_account.overrun_micro` (non-negative), `budget_event.d_overrun`, event kind `OVERRUN` (`d_reserved = d_spent = d_held = 0`, `d_overrun > 0`), every other kind requires `d_overrun = 0`, and a partial unique index allows one `OVERRUN` per attempt. The trigger that applies events to the account and the empty-start guard were rewritten from the live function definitions. The oversubscription CHECK `reserved + spent + held <= cap` is unchanged, so admission invariants are preserved.
- **Accounting.** When a provider cost `C` exceeds the reservation `R`: `SETTLE` records `spent = R`, then `OVERRUN` records `C - R`. `attempt.cost_micro = C`, so spent plus overrun equals the actual cost with no double counting. Reconciling a held attempt above its hold writes `HOLD_SETTLE` (spent = hold) and `OVERRUN` (excess), provenance `RECONCILED`. Mock and HTTP modes keep their old rule: a reconcile above the hold is refused.
- **Terms in the API.** `liability_micro = spent + held + overrun` (reserved in-flight money is exposure, not yet liability). `reservation_overrun` is `overrun > 0`. `budget_breach` is `liability > cap`. `dispatch_halted` is `overrun > 0`. `available_micro` subtracts overrun.
- **Admission.** Under the account row lock, nothing is admitted while `overrun > 0` and otherwise only if the reservation fits in the available budget. Attempts already in flight still settle and each records its own overrun.
- **Reconciliation.** Audited, once per attempt. The identical request (same actual and reason) returns the recorded result with no new event. A different request gets 409. Concurrent identical requests record the excess once.
- **Gate.** An experiment with a recorded overrun adds a `budget-integrity` outcome with status INCONCLUSIVE, only when the overrun is positive and only for model targets, so no historical report digest changes. FAIL keeps precedence. A baseline from such an experiment is refused (`baseline_has_budget_breach`).
- **Downgrade.** `0007` refuses to downgrade once any overrun exists. Rollback strategy: roll forward, or restore the backup taken before the upgrade. Rolling back an empty overrun history is allowed and tested. `0006` refuses once real-provider evidence exists (tested).
- **Not done.** A dedicated acknowledgement of an overrun (clearing `dispatch_halted`) does not exist. A halted experiment stays halted, which is the conservative choice. Account-level, cross-experiment caps are out of scope.
