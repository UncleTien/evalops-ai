# T03 · Cổng release và CI từ mock

**PROPOSED design** pending review. It covers Baseline approvals, paired report, gate CLI/CI, report view. [Requirements](../requirements/task-03.md)

## Responsibilities, models and integration

Append baseline approval record with actor, immutable run/policy digest and predecessor. Pin baseline revision for comparisons. Join case content digest and task protocol. Gate reducer operates over evidence plus thresholds and persists check reasons. API and CLI use common domain and JSON schema. Thin report view surfaces coverage, case IDs, status and trace link if available.

**Deliverable and integration boundary** — Explicit mock baseline approval, per-case change evidence, JSON and human report and CI verdicts. Dependencies are T02. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Resolve concurrent promotions using expected predecessor. Reject mixed modes or altered cohort/evaluator, unless explicitly registered as a different exploratory view. Refuse secret data in artifacts. CI default mock only. No auto promotion.

**Verification approach** — E5 clean/keyless regression/missing baseline or metrics tests, verify compatibility, CI exit 0/10/20/30, JSON and UI parity, old verdict retained after approval supersession, artifact redaction. Track each verdict against A03 A06 A07 A08 A09 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T03 and ADR-03 rules. User separately authorizes mock baseline used in UAT. Strict compatibility and explicit missing states may halt releases that need a new cohort or policy, while keeping verdicts reviewable.

## T00.1 refinement

Mount shared report evidence views and baseline/gate controls according to [UI design](ui_ux_design.md).
