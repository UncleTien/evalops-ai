# T11 · Báo cáo trade-off và trợ lý tùy chọn

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. Pending task authorization.

- **Objective** — Cohort Pareto report. Optional read-only assistant.
- **Requirement IDs** — R-09 R-17 R-18.
- **Dependencies** — T06 T07. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Comparable E1/E2 evidence (or synthetic test data), complete cost and response-time coverage. Agent requires separate use case.
- **Output and deliverables** — Quality–cost–latency frontier with denominator, uncertainty and actual vs simulated markers. Optional read-only evidence report.
- **Functional requirements** — Dominance on registered metric directions in same compatibility cohort and policy. Report artifact pins coverage cohort and analyzed hashes. Optional tool contract retrieves scoped redacted report evidence only, e.g. MCP. Human handles suggested actions.
- **Business rules and failure cases** — Unknown cost or incompatible cohorts excluded with reasons. Assistant cannot modify truth, baseline, gate or release. Dependency-free gate/runner.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A09 A17 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Dominance ties and unknown cases, permissions and no write operations, keyless core passes with assistant absent. Cite report records in generated summaries.
- **Approval** — Approve T11 after useful cohort exists. Separate authorization for agent subfeature and paid analysis.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

MCP and LangGraph are optional P2 candidates. No release dependency.
