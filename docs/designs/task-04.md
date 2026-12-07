# T04 · Theo dõi trace từ report

**PROPOSED design** pending review. It covers Trace hierarchy, export status và Langfuse drill-down. [Requirements](../requirements/task-04.md)

## Responsibilities, models and integration

Root/case/generation/evaluator observation IDs stored with immutable outcome. bounded outbox keyed by event identity. Exporter status pending/exported/unavailable and redacted metadata. Trace artifacts reference provider trace ID, local result IDs remain valid during outage.

**Deliverable and integration boundary** — Stable links and export coverage. Keyless A UAT with local sink and separate actual Langfuse integration evidence in an approved environment. Dependencies are T03. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Credential aliases runtime only. Instrumentation uses allowlisted fields. Exporter failure and secret scrub isolated. No missing trace as success. Rate/cap on retries and outbox.

**Verification approach** — Mock sink hierarchy and outage. Approved remote sandbox validates IDs and report deep link. Catch secret payload and duplicate export. Report and gate replay match original deterministic evidence after outage. Track each verdict against A03 A09 A10 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T04, ADR-02 and selected private Langfuse environment/data fields if using credentials or external export. External export introduces availability and retention risks. Bounded retries and local evidence let keyless CI remain reproducible.

## T00.1 refinement

Keyless uses a credentialless local sink with the same mapping and trace IDs. Require an additional Langfuse integration result for T04 acceptance. [UI design](ui_ux_design.md)
