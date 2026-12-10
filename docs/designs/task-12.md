# T12 · Functional workspace and pilot design

**DONE** (owner acceptance 2026-12-10, with waivers recorded in the worklog). [Requirements](../requirements/task-12.md) · [Screen and API contracts](ui_ux_design.md)

Extend the runner's per-attempt pipeline with an advisory evaluator stage after typed target output. The manifest pins one rubric and model adapter, metering rules and applicable dataset. Judge receives scoped evidence and returns rubric score, rationale and evidence identifiers under a versioned output schema. Timeouts, refusals and invalid output produce evaluator error or unavailable status. Each judge attempt has its own reservation and settlement. No tools or side effects.

Store review events with authenticated actor, case/result identity, rubric revision, rationale, timestamp and predecessor. Supersession adds a new event with optimistic concurrency. Model and application results share a normalized envelope, while mode, suite and target IDs define compatibility. B comparisons report coverage and case changes without requiring statistical inference.

Estimate precedes activation. Validate freshness and proof of authorizations at admission and re-check per dispatch. Render stale approval, cap reached and interrupted run states without losing existing evidence. A local replay uses approved stored evidence to recompute the report. Pilot report records material coverage, target/adapter and prompt versions, typed errors, telemetry state, expected versus actual cost and provenance. [Protocol](../evaluation/evaluation_protocol.md)

## Implementation record and deviations

| Design | Implemented | Why |
|---|---|---|
| Judge as a stage in the per-attempt pipeline, pinned in the experiment manifest | A separate **judge run** over a finished experiment, with its own rubric snapshot, checksum, budget, ledger, lease and crash recovery, processed by the same worker | Leaves the accepted runner, evidence snapshot and gate contracts unchanged and makes the advisory nature structural (ADR-16) |
| Authorization with permissions per scope | Two static roles, owner and reviewer, enforced centrally | Single-operator private scope |
| `/targets/{id}/versions`, `/prompts/{id}/versions` | `POST /targets` and `POST /prompts` create the next version | Fewer routes, same immutability |
| `/baseline-approvals`, `/gate-evaluations`, `/reports/{id}`, `/experiments/{id}/results`, `/traces` | The existing `/baselines`, `/gates/evaluate`, `/gate-reports/{id}`, `/report`, `/cases`, `/telemetry` | Accepted contracts are not renamed for the interface |
| Stored comparisons (`GET /comparisons/{id}`) | Comparisons computed on request. Gate reports are stored | Nothing consumes a stored comparison |
| Analytics by cohort query parameter | All cohorts of recent completed runs, filtered by kind in the page | Small scale |

Not implemented: judge calibration (T08), statistics (T07), live push updates, user accounts. A budget approval is required for real-provider and external-cost runs. `EVALOPS_REQUIRE_BUDGET_APPROVAL=1` extends it to local fixtures.
