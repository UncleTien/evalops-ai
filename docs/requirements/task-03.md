# T03 · Cổng release và CI từ mock

**PROPOSED**. Pending task authorization.

- **Objective** — Baseline approvals, paired report, gate CLI/CI, report view.
- **Requirement IDs** — R-03 R-06 R-07 R-08 R-09 R-18.
- **Dependencies** — T02. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Completed baseline candidate and scripted E5 variants. Proposed versioned JSON policy and empty approved registry.
- **Output and deliverables** — Explicit mock baseline approval, per-case change evidence, JSON and human report and CI verdicts.
- **Functional requirements** — Append baseline approval record with actor, immutable run/policy digest and predecessor. Pin baseline revision for comparisons. Join case content digest and task protocol. Gate reducer operates over evidence plus thresholds and persists check reasons. API and CLI use common domain and JSON schema. Thin report view surfaces coverage, case IDs, status and trace link if available.
- **Business rules and failure cases** — Resolve concurrent promotions using expected predecessor. Reject mixed modes or altered cohort/evaluator, unless explicitly registered as a different exploratory view. Refuse secret data in artifacts. CI default mock only. No auto promotion.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A06 A07 A08 A09 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — E5 clean/keyless regression/missing baseline or metrics tests, verify compatibility, CI exit 0/10/20/30, JSON and UI parity, old verdict retained after approval supersession, artifact redaction.
- **Approval** — Approve T03 and ADR-03 rules. User separately authorizes mock baseline used in UAT.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

Core report UI presents status, criteria and evidence and shares gate policy with CLI. T04 completes end-to-end UI acceptance for A.
