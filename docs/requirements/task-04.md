# T04 · Theo dõi trace từ report

**PROPOSED**. Pending task authorization.

- **Objective** — Trace hierarchy, export status và Langfuse drill-down.
- **Requirement IDs** — R-03 R-09 R-10 R-18.
- **Dependencies** — T03. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Run/report IDs, redacted local sink and approved Langfuse project/account if needed.
- **Output and deliverables** — Stable links and export coverage. Keyless A UAT with local sink and separate actual Langfuse integration evidence in an approved environment.
- **Functional requirements** — Root/case/generation/evaluator observation IDs stored with immutable outcome. bounded outbox keyed by event identity. Exporter status pending/exported/unavailable and redacted metadata. Trace artifacts reference provider trace ID, local result IDs remain valid during outage.
- **Business rules and failure cases** — Credential aliases runtime only. Instrumentation uses allowlisted fields. Exporter failure and secret scrub isolated. No missing trace as success. Rate/cap on retries and outbox.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A09 A10 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Mock sink hierarchy and outage. Approved remote sandbox validates IDs and report deep link. Catch secret payload and duplicate export. Report and gate replay match original deterministic evidence after outage.
- **Approval** — Approve T04, ADR-02 and selected private Langfuse environment/data fields if using credentials or external export.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

Run the entire A workflow from a clean environment with no paid inference or API key. Run separate Langfuse export and link verification in an approved isolated environment.
