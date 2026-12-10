# T06 · Đánh giá model qua gateway

**DONE** (owner acceptance 2026-12-10, with waivers recorded in the worklog; the status text that follows is the earlier one). The owner authorized T06 on 2026-12-07 ICT. The keyless implementation is complete. A live pilot was approved and run by the owner on 2026-12-09 (2 models, 12 requests, 72 micro-USD, a separate database); the results are in the [live verification checklist](../testing/t06_live_verification_checklist.md) and the task awaits the owner's decision. Financial semantics follow [ADR-14](../designs/adr-14-budget-breach-proposal.md) (approved and implemented). Staged execution follows the [checkpoint design](../designs/dispatch-checkpoint.md). See the [pilot plan](../testing/llm_pilot_plan.md).

- **Objective** — One approved direct model adapter. Integrate a second only with research justification.
- **Requirement IDs** — R-05 R-12 R-18.
- **Dependencies** — T04. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Mock gateway contract, approved provider/model/capabilities, price source and prompt revision.
- **Output and deliverables** — Gateway conformance test and snapshot of model execution metadata, representative pilot only if separately approved.
- **Functional requirements** — Thin adapter normalizes deliberate provider choice, model identity, structured response/error/usage. Capability guard rejects unsupported config. Prompt resolved by exact version, render variables validated and hash snapshotted. Langfuse prompts optional pilot. Disable hidden retries or account for them in advance.
- **Business rules and failure cases** — Keys via secret refs. Disable unintended routing/fallback. Required costs unknown ⇒ unapproved preflight or blocked dispatch. Ambiguous retries reconcile.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A05 A12 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Transport mocks for schema, capability, retry/limits and pricing, vendor contract check only with permission, inspect capture of resolved model/version and cost provenance.
- **Approval** — Authorize T06 and choose the provider/model under approved ADR-05 direction. Separate approval for each paid request set, including provider/model and max budget.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

P0-B requires at least one approved provider adapter with an immutable prompt revision, typed outcomes and traceable usage. T12 owns the authorized pilot evidence.
