# T05 · Đánh giá application qua HTTP

**DONE**. Accepted by the owner (conditional acceptance, final checks completed 2026-12-07 ICT). Evidence is synthetic localhost HTTP. Real endpoints require separate permission. Verification uses the local HTTP fixture and USD 0 budgets. Real endpoints require separate permission.

- **Objective** — Restricted black-box HTTP adapter.
- **Requirement IDs** — R-11 R-18.
- **Dependencies** — T04. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Allowlisted, operator-approved topology and controlled integration endpoint with mapping contract.
- **Output and deliverables** — Same run/report supports HTTP mode. Validation, normalized errors and permissioned egress evidence.
- **Functional requirements** — Versioned HTTPS origin, method, field mapping, response contract, decision on idempotency and secret reference. POST targets/{id}/validate uses same security profile as worker. Approved deny-by-default outbound layer validates destination and disables redirects. Trace capability off by default.
- **Business rules and failure cases** — No arbitrary egress/private access. Require permission, restrict size/duration and headers, use transport fixtures. Retries only safe contract. Keep quality versus transport failures in separate fields.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A11 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Controlled transport and egress tests for disallowed destinations/redirects, TLS failure, limits, mapping/type failures, timeout and loss of auth. Assert blocked traffic is never dispatched.
- **Approval** — Approve T05 implementation, proposed ADR-06 controls, network boundary and exact endpoint. No live service calls implied.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

P0-B accepts a bounded permissioned external application contract, including a successful control run and app-version comparison on a compatible cohort.
