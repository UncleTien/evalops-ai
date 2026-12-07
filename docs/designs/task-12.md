# T12 · Functional workspace and pilot design

**PROPOSED**. [Requirements](../requirements/task-12.md) · [Screen and API contracts](ui_ux_design.md)

Extend the runner's per-attempt pipeline with an advisory evaluator stage after typed target output. The manifest pins one rubric and model adapter, metering rules and applicable dataset. Judge receives scoped evidence and returns rubric score, rationale and evidence identifiers under a versioned output schema. Timeouts, refusals and invalid output produce evaluator error or unavailable status. Each judge attempt has its own reservation and settlement. No tools or side effects.

Store review events with authenticated actor, case/result identity, rubric revision, rationale, timestamp and predecessor. Supersession adds a new event with optimistic concurrency. Model and application results share a normalized envelope, while mode, suite and target IDs define compatibility. B comparisons report coverage and case changes without requiring statistical inference.

Estimate precedes activation. Validate freshness and proof of authorizations at admission and re-check per dispatch. Render stale approval, cap reached and interrupted run states without losing existing evidence. A local replay uses approved stored evidence to recompute the report. Pilot report records material coverage, target/adapter and prompt versions, typed errors, telemetry state, expected versus actual cost and provenance. [Protocol](../evaluation/evaluation_protocol.md)
