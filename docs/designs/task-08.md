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

## Pairwise evaluation (2026-12-09, ADR-19)

This closes the engineering rows of the table above. The owner rows (approved rubric and thresholds, real human labels) stay open.

| Item | Now |
| --- | --- |
| Criterion-specific scores | A study takes one to eight rubric versions. Every non-abstaining label scores both sides on each |
| Pairwise A/B swap with ties | Reviewers get a balanced half of the sides swapped. The judge answers each case in both orders; a tie is a valid answer |
| Abstention | `cannot_judge` with a required reason and no scores |
| Adjudication | A case whose labels differ, decided once, with a reason, by an identity that did not label it |
| Several reviewers | `EVALOPS_REVIEWER_*` plus `EVALOPS_ADDITIONAL_REVIEWERS` |
| Uncertainty | Source-family cluster bootstrap for exact agreement and kappa, with `small_sample` and too-few-units limitations |
| Thresholds | Optional, per study, set by the owner at creation. `NO_THRESHOLD_SET`, `MET`, `NOT_MET` or `INSUFFICIENT`, judged on the weakest reviewer pair |
| Self-preference | Judge rate minus human-reference rate for the candidate the operator declares as the judge's family, with interval and exact McNemar |
| Audit | Decision history for the owner; reports pin label and adjudication cutoffs and replay |
| Judge configuration locked before held-out labels | Still not enforced |

**Reference rule.** Two or more identical usable labels are `agreed`. A disagreement stays `unresolved` until adjudicated. One label is `single_reviewer` and is not used as a reference.

**What a reviewer cannot see on these pages:** which run produced a side, other labels, comments, judge opinions and the report, until every case is labelled. A reviewer with read access can still look outputs up in run reports, so blinding relies on the reviewer not doing that. The owner is never blind.

**Data and cost.** Items are the cases with an output in both runs at repeat 0. A pairwise judge run makes two calls per case and needs its own approval for a real provider. Only the scripted mock judge has been run.

**Method limits.** Kappa depends on prevalence. The Wilson interval on first-position share treats the two calls of a case as independent. Self-preference measures a difference, not its cause. All labels used in tests are synthetic.

**Owner decisions still open.** Rubrics and anchors, thresholds, number of cases and reviewers, who adjudicates, which model families, budget.
