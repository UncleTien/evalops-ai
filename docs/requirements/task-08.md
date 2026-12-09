# T08 · Advanced Judge–Human Calibration

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. Pending task authorization.

- **Objective** — Extend the T12 review and judge flows with held-out calibration.
- **Requirement IDs** — R-05 R-14 R-18.
- **Dependencies** — T07 T12. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Reviewed rubric version, blinded fixture categories, reviewers and approved judge budget if live.
- **Output and deliverables** — Review event export, adjudication when applicable, exact agreement/κ or weighted κ, MAE, Spearman and bias checks selected by scale.
- **Functional requirements** — Append review with actor, blinded assignment, revision target, rubric/criterion and typed score. Judge adapter has versioned structured schema and evidence refs with no tools/write permissions. One reviewer has judge–reviewer agreement. Split calibration and test.
- **Business rules and failure cases** — Invalid judge output becomes error, unsafe rationale redacted, confidentiality by reviewer roles. Approval snapshot only by actual human. Separately record position, verbosity, self-preference and rubric experiments.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A05 A14 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Reviewer permissions and immutable events, held-out split/no leakage, parser, mixed N/A, swapped pairs/ties, zero denominator, known κ and frozen calibration report.
- **Approval** — Approve T08, rubric, blinded labels and thresholds. Separate paid judge approval and external data permission.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

P1 adds blinded held-out agreement, reliability and bias studies to Basic Judge/Human Review already required at T12.

## Pairwise scope (2026-12-09)

Pairwise preference, per-criterion scores, abstention, adjudication, agreement uncertainty, owner-set thresholds and a both-orders judge were added under the owner's completion instruction. See ADR-19 and the [design](../designs/task-08.md#pairwise-evaluation-2026-12-09-adr-19). Acceptance still needs an approved rubric and real human labels.

## Configuration freeze scope (2026-12-09)

The judge configuration is frozen, versioned and checksummed before held-out labels are evaluated, and an invalid order of work is refused. See ADR-20 and the [design](../designs/task-08.md#judge-configuration-freeze-2026-12-09-adr-20). This is an engineering control. The approved rubric, thresholds, independent validation and real human labels remain owner inputs.
