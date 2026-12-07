# T01 · Freeze và kiểm chứng dataset

Authorized in the user T01 message. Acceptance remains separate.

- **Objective** — Import, frozen fixture, scorer deterministic.
- **Requirement IDs** — R-01 R-02 R-18 R-21.
- **Dependencies** — T00. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Confirmed stack direction, task schema and original test fixture. QA + extraction contracts.
- **Output and deliverables** — Import preview all formats and atomic commit. Review/dedupe report, canonical hash, freeze version and evaluate fixed outputs.
- **Functional requirements** — DatasetRevision (id, version, split provenance, checksum, state), case id and content digest, EvalSpec immutable. File adapter converts formats into typed canonical records and previews row/field errors. Object-key canonicalization and stable IDs. Preserve semantically meaningful array order. POST imports and freeze. Scorer pure function receives expected, context, output, schema and spec version.
- **Business rules and failure cases** — Reject oversized or invalid batch, duplicate IDs, split-family overlap, unapproved official freeze and freeze race. Exact duplicates reported, near duplicates flagged for review. No remote schema fetching or secret content in errors.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A01 A02 A18 A21. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Import order/key order and format equivalence, confidence in row diagnostics, retry/concurrent freeze, canonical digest changes and manual oracle for valid/invalid outputs, N/A and malformed expected.
- **Approval** — Approve T01/ADR-01 and fixture scope. Official dataset requires separate ADR-04 and user freeze.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

Use candidates and independently calculated oracle cases for Engine Verification Suite. Official EvalBench data, labels and freeze require separate approval.
