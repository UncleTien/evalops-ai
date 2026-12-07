# T07 · Đo stability và paired uncertainty

**PROPOSED design** pending review. It covers Repeated mock runs, paired inference và stability report. [Requirements](../requirements/task-07.md)

## Responsibilities, models and integration

Versioned aggregation and stats configuration, stable case-repeat index and seeded bootstrap resampling across pairs/clusters. Generate report stratified by quality and execution instability. Reuse T02 reservations for extra requests.

**Deliverable and integration boundary** — Repeat-level evidence, case stability, b/c counts, paired effect/CI and coverage. Dependencies are T12. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Exclude invalid scores explicitly, record incomplete repeats. Small/no discordance output with sample and method limitations, no p-value-based promotion.

**Verification approach** — Quality+infra mixed outcomes and missing denominator, matched examples, clustered resampling reproducibility, minimum coverage and test oracle. Track each verdict against A03 A13 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T07 and ADR-07 methods. Approve k and cap before any paid extension. A stronger statistical protocol uses more samples and costs more. Cases with sparse evidence stay descriptive.

## T00.1 refinement

Use T12 evidence contract with repeat index and pinned aggregation versions.
