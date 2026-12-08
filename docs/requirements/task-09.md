# T09 · Chẩn đoán trace-aware

**WAITING_CONFIRMATION**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. Pending task authorization.

- **Objective** — Synthetic RAG reference application and E6 failure report.
- **Requirement IDs** — R-15 R-18.
- **Dependencies** — T12. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Permissioned HTTP fixture, trace contract T04 via dependency, labeled synthetic stage faults.
- **Output and deliverables** — Evidence-based attribution and coverage report with matched black-box and trace-aware views.
- **Functional requirements** — Propagate verified trace context or link. Schema for stage status, evidence pointer, provenance and timestamps, versioned cause rules for retrieval/context/generation/tool/parser. Pair views by case/attempt and apply blinded rules against known scenarios.
- **Business rules and failure cases** — Missing, late, conflicting context or invalid app identity yields abstain/partial. Distinguish observation from causal proof. Synthetic reference data authored independently on task approval.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A15 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Trace link integrity, delayed/partial trace, missing stages and contradictory evidence. Known injected safe failures attributed correctly within registered limits. Unexpected cases abstain.
- **Approval** — Approve T09, instrumentation and harmless synthetic corpus. Any paid generation needs separate consent.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

P1 extends controlled app HTTP evidence already available in B with an instrumented RAG corpus and controlled attribution evidence.
