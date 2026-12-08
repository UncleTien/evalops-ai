# T08 · Advanced Judge–Human Calibration

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. It covers Extend the T12 review and judge flows with held-out calibration. [Requirements](../requirements/task-08.md)

## Responsibilities, models and integration

Append review with actor, blinded assignment, revision target, rubric/criterion and typed score. Judge adapter has versioned structured schema and evidence refs with no tools/write permissions. One reviewer has judge–reviewer agreement. Split calibration and test.

**Deliverable and integration boundary** — Review event export, adjudication when applicable, exact agreement/κ or weighted κ, MAE, Spearman and bias checks selected by scale. Dependencies are T07 T12. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Invalid judge output becomes error, unsafe rationale redacted, confidentiality by reviewer roles. Approval snapshot only by actual human. Separately record position, verbosity, self-preference and rubric experiments.

**Verification approach** — Reviewer permissions and immutable events, held-out split/no leakage, parser, mixed N/A, swapped pairs/ties, zero denominator, known κ and frozen calibration report. Track each verdict against A05 A14 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T08, rubric, blinded labels and thresholds. Separate paid judge approval and external data permission. Blinding, held-out labels and duplicate judgments improve calibration evidence at the cost of review and inference.

## T00.1 refinement

Reuse T12 rubric and review ledger. Keep advanced calibration results separate from advisory P0-B scores.

## Implementation (2026-12-08)

Implemented: blind assignment, append-only labels, split by source family, agreement measures, verbosity, test-retest and rubric comparisons, label export (`calibration.py`).

**Open** — Blocked: no approved rubric or thresholds and no human labels. Not built: pairwise position swap, self-preference study, adjudication. Evidence: [final acceptance report](../testing/final_acceptance_report.md).
