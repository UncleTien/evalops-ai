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

Implemented: stage record contract bound to attempt and application identity, rules `diag-v1` with abstention, synthetic application in `examples/rag_reference/`.

**Open** — Evidence is synthetic. Records join by idempotency key rather than trace context propagation. Evidence: [final acceptance report](../testing/final_acceptance_report.md).
