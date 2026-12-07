# T00 · Khởi tạo tài liệu

T00 and T00.1 are documentation-only. T00 acceptance remains pending.

- **Objective** — Research, Markdown và audit.
- **Requirement IDs** — R-00.
- **Dependencies** — None. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Brief, empty workspace, pinned source và official docs.
- **Output and deliverables** — Hai bộ evidence: source/test reference và proposals có traceability. Ghi các runtime claims UNVERIFIED.
- **Functional requirements** — Kiểm full tree và read-only source, source/version ledger, links và dependency graph. Tiến độ nằm trong handoff, lịch sử append-only trong worklog.
- **Business rules and failure cases** — No implementation and no official data, preserve Git state and costs. Bot/user approval provenance independent.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A00. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Kiểm Markdown links, status, test/requirement IDs, DAG và policy.
- **Approval** — User đã cho phép nghiên cứu và docs. T00.1 xác nhận một phần kiến trúc và scope. Chờ nghiệm thu T00.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

T00.1 acceptance additionally covers A/B consistency, narrow ADR approval, UI and final delivery coverage, Git preparation and preserved reference evidence.
