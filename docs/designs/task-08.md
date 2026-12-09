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

## Missing acceptance criteria (review of 2026-12-09)

Against A14, the T08 requirement and the [evaluation protocol](../evaluation/evaluation_protocol.md):

| Item | State |
| --- | --- |
| Approved rubric with criterion anchors, approved thresholds | Missing. Owner decision |
| Real human labels | None exist |
| Pairwise A/B swap with ties | Not built |
| Source-family self-preference | Not built |
| Adjudication between independent reviewers | Not built. Only one reviewer identity exists and the owner is never blind |
| Criterion-specific scores (correctness, relevance, faithfulness, instruction following) | Not built. A rubric has one criteria text and one score |
| Uncertainty on agreement measures | Not built. Point values and coverage only |
| Judge configuration locked before held-out labels are evaluated | Not enforced. The owner can report on either split at any time |

## Proposal awaiting owner approval (not implemented)

It adds a judge mode, tables and a reviewer identity model, so it changes the contract and needs approval and an ADR.

**Position swap.** A pairwise judge run takes two finished experiments of one compatibility cohort. Each shared case is judged twice, as (A, B) and as (B, A), with the verdict `first`, `second` or `tie`, mapped back to the experiment. Report: swap consistency (same mapped verdict in both orders, ties included), tie rate, and the share of non-tie verdicts that chose the first position with a Wilson interval. A failed or invalid call leaves the pair incomplete and counted. Cost is two calls per case and repeat, with its own approval.

**Self-preference.** Needs outputs from the judge's own model family and from at least one other family, identities hidden from judge and reviewers, and blind human pairwise labels on the same pairs. Measure the judge's preference rate for its own family minus the human rate, paired by case, with a source-family cluster bootstrap interval and an exact McNemar test on the discordant pairs. Without the human reference, a preference cannot be separated from better quality.

**Adjudication.** At least two blind reviewers with separate credentials, and an adjudicator who is neither. Append-only adjudication event: item, adjudicator, score, reason. Human-human agreement is computed on the labels as first given. The adjudicated score is only the reference for judge agreement.

**Data requirements.** Approved rubric, permissioned outputs, split by source family fixed before labelling, number of cases chosen before looking at results. For scale only: at an observed agreement of 0.8 the Wilson 95% half-width is about 0.14 with 30 independent cases, 0.08 with 100 and 0.055 with 200.

**Limitations that would remain.** Kappa depends on label prevalence. Verbosity padding is a single fixed template. A study describes one judge model, prompt, rubric and data domain, and a provider can change a model behind the same name.

**Owner decisions.** Rubric and anchors, scale, thresholds, number of cases and reviewers, who adjudicates, which model families, budget.
