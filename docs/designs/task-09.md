# T09 · Chẩn đoán trace-aware

**WAITING_CONFIRMATION**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. It covers Synthetic RAG reference application and E6 failure report. [Requirements](../requirements/task-09.md)

## Responsibilities, models and integration

Propagate verified trace context or link. Schema for stage status, evidence pointer, provenance and timestamps, versioned cause rules for retrieval/context/generation/tool/parser. Pair views by case/attempt and apply blinded rules against known scenarios.

**Deliverable and integration boundary** — Evidence-based attribution and coverage report with matched black-box and trace-aware views. Dependencies are T12. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Missing, late, conflicting context or invalid app identity yields abstain/partial. Distinguish observation from causal proof. Synthetic reference data authored independently on task approval.

**Verification approach** — Trace link integrity, delayed/partial trace, missing stages and contradictory evidence. Known injected safe failures attributed correctly within registered limits. Unexpected cases abstain. Track each verdict against A15 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T09, instrumentation and harmless synthetic corpus. Any paid generation needs separate consent. Synthetic stage evidence allows controlled verification and limits generalization to real systems.

## T00.1 refinement

Reuse T05 adapter through T12 and T04 trace identities.

## Implementation (2026-12-08)

Implemented: stage record contract bound to attempt and application identity, rules `diag-v3` with abstention, synthetic application in `examples/rag_reference/`.

**Open** — Evidence is synthetic. Records join by idempotency key rather than trace context propagation. Evidence: [final acceptance report](../testing/final_acceptance_report.md).

## Verification (review of 2026-12-09)

Every combination of the five stages (absent, five statuses, conflicting) was checked: no attribution from conflicting or missing evidence, and none past an unobserved or failing earlier stage. A defect was found and fixed: when a stage had several records, only the pointer that arrived last was cited, so a conflict showed one side (`diag-v2`). A `diag-v1` report stored earlier now replays as different, which is correct because the rules changed.

**Correlation limits.** A record is accepted when its attempt belongs to the experiment and its application identity equals the declared target and revision. The `trace_id` is stored but not checked against any trace, `observed_at` is not compared with the attempt window, and the application's honesty is assumed. The report covers repeat 0 and the final attempt of each case. Results come from a synthetic application whose faults and rules share an author: they say nothing about diagnostic accuracy elsewhere.

## Trace consistency (2026-12-09, `diag-v3`)

The attribution abstains when the stage records of one attempt do not hang together: more than one trace id (`mixed_trace_ids`), a trace id also used by another attempt (`trace_id_shared_with_another_attempt`), or a timestamp more than five minutes outside the attempt window (`outside_attempt_window`). A report stored under an earlier rule version replays as different, and the replay answer names both versions. The trace id is not matched to a distributed tracing system.
