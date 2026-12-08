# T11 · Báo cáo trade-off và trợ lý tùy chọn

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. It covers Cohort Pareto report. Optional read-only assistant. [Requirements](../requirements/task-11.md)

## Responsibilities, models and integration

Dominance on registered metric directions in same compatibility cohort and policy. Report artifact pins coverage cohort and analyzed hashes. Optional tool contract retrieves scoped redacted report evidence only, e.g. MCP. Human handles suggested actions.

**Deliverable and integration boundary** — Quality–cost–latency frontier with denominator, uncertainty and actual vs simulated markers. Optional read-only evidence report. Dependencies are T06 T07. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Unknown cost or incompatible cohorts excluded with reasons. Assistant cannot modify truth, baseline, gate or release. Dependency-free gate/runner.

**Verification approach** — Dominance ties and unknown cases, permissions and no write operations, keyless core passes with assistant absent. Cite report records in generated summaries. Track each verdict against A09 A17 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T11 after useful cohort exists. Separate authorization for agent subfeature and paid analysis. A narrowly scoped comparable report is simpler and independently verifiable. Add agent interaction only if reviewer value justifies its complexity.

## T00.1 refinement

Evaluate MCP for scoped retrieval and LangGraph only if multi-step state is needed. Require separate task approval for agent activation.

## Implementation (2026-12-08)

Implemented: Pareto report over one cohort with exclusions, coverage, intervals and provenance (`pareto.py`).

**Open** — Blocked: no real comparable cohort. The optional assistant was not built and needs separate approval. Evidence: [final acceptance report](../testing/final_acceptance_report.md).
