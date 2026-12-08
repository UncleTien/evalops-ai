# T10 · Online feedback có kiểm duyệt

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. Pending task authorization.

- **Objective** — Opt-in sampled feedback and reviewed dataset promotion proposal.
- **Requirement IDs** — R-16 R-18.
- **Dependencies** — T08 T09. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Approved data purpose, consent, retention and budget. Calibrated offline evidence and trace ingestion.
- **Output and deliverables** — Governed sampling and quarantined candidates, review and explicit new-version draft.
- **Functional requirements** — Versioned sampling policy and separate online receipt, redaction before export/persist, retention expiry, reviewer consent evidence and candidate queue. Approved items can be proposed for next dataset version with new checksum. Online scores stay outside offline release gate.
- **Business rules and failure cases** — Unconsented/missing rights filtered. Redaction/retention failures block use. Sampling metadata for bias comparisons and hard spend boundaries.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A16 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Policy enforcement and privacy gates, expired data removal, no automatic transfer into frozen dataset, budget exhaustion and review path.
- **Approval** — Task approval and explicit privacy, retention, consent and cost policy. Freeze only user-approved dataset changes.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.
