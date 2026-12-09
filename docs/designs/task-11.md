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

## Verification and assistant scope proposal (review of 2026-12-09)

Pareto verified with local fixtures: dominance and ties against brute force, unknown objective excluded with its reason, runs outside the first selected run's cohort excluded (the cohort includes target mode and evidence class, so mock and real runs never share a frontier). Limits: latency P95 is over successful attempts only, so timeouts do not make a run look slower; with few attempts P95 is simply the largest value; quality is a mean over scored results under the chosen minimum coverage.

**Proposed assistant scope, not approved and not built.** Purpose: answer questions about one stored analysis or gate report that the user selects. Allowed: read that artifact and the case identifiers, statuses and aggregate numbers it cites. Excluded: case inputs and outputs unless separately approved, credentials, feedback content, blind-study material, and every write (experiments, baselines, gates, reviews, labels, datasets). Every statement cites a report id and field; no citation means no answer. Report text is untrusted data, never instructions. The gate and runner must work without it. Needs: owner approval of the use case, model, data egress and budget, an ADR for the tool interface, and tests proving that no write route is reachable with its credential.

## Inspectable dominance (2026-12-09, `pareto-v2`)

Each dominated run lists, per dominating run, the objectives where that run is better and where the two are equal, and says when their Wilson quality intervals overlap. Dominance still compares point estimates and no overall ranking is produced. A stored `pareto-v1` report replays as different and names both versions. The optional assistant stays a proposal: it needs its own authorization.
