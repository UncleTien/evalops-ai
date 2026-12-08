# T07 · Đo stability và paired uncertainty

**WAITING_CONFIRMATION**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. Pending task authorization.

- **Objective** — Repeated mock runs, paired inference và stability report.
- **Requirement IDs** — R-03 R-13 R-18.
- **Dependencies** — T12. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Scripted repeat outcomes and hand-derived paired/cluster examples. Real comparisons require T06 and paid approval.
- **Output and deliverables** — Repeat-level evidence, case stability, b/c counts, paired effect/CI and coverage.
- **Functional requirements** — Versioned aggregation and stats configuration, stable case-repeat index and seeded bootstrap resampling across pairs/clusters. Generate report stratified by quality and execution instability. Reuse T02 reservations for extra requests.
- **Business rules and failure cases** — Exclude invalid scores explicitly, record incomplete repeats. Small/no discordance output with sample and method limitations, no p-value-based promotion.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A13 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Quality+infra mixed outcomes and missing denominator, matched examples, clustered resampling reproducibility, minimum coverage and test oracle.
- **Approval** — Approve T07 and ADR-07 methods. Approve k and cap before any paid extension.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

P1 runs after B. It is not a dependency of full-system acceptance.
