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

*Historical record.* This table states what the review of 2026-12-09 found at that time. "Not enforced" in its last row is not the current state. The freeze was added later the same day and is described in [Judge configuration freeze (ADR-20)](#judge-configuration-freeze-2026-12-09-adr-20), which gives the current enforcement and its limits.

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
| Judge configuration locked before held-out labels | Enforced in the application by ADR-20, see the section below. Not independent validation |

**Reference rule.** Two or more identical usable labels are `agreed`. A disagreement stays `unresolved` until adjudicated. One label is `single_reviewer` and is not used as a reference.

**What a reviewer cannot see on these pages:** which run produced a side, other labels, comments, judge opinions and the report, until every case is labelled. A reviewer with read access can still look outputs up in run reports, so blinding relies on the reviewer not doing that. The owner is never blind.

**Data and cost.** Items are the cases with an output in both runs at repeat 0. A pairwise judge run makes two calls per case and needs its own approval for a real provider. Only the scripted mock judge has been run.

**Method limits.** Kappa depends on prevalence. The Wilson interval on first-position share treats the two calls of a case as independent. Self-preference measures a difference, not its cause. All labels used in tests are synthetic.

**Owner decisions still open.** Rubrics and anchors, thresholds, number of cases and reviewers, who adjudicates, which model families, budget.

## Judge configuration freeze (2026-12-09, ADR-20)

**What could change after labels or outputs were visible (audit before the change).** The run `profile`, rubric and checksum could be rewritten by SQL because `judge_run` had no guard. A queued run used whatever prompt the code held when the worker picked it up, and the worker never compared the stored checksum. A calibration study was created after the judge had answered, with any seed and held-out share, so the split could be shopped. The owner could create a held-out report for any run, repeatedly, and reviewers could read it. Nothing recorded who read held-out labels. Labels shown as calibration data in one study could be held-out data in another.

**What a configuration holds.** Provider and model (requested name, and a flag that the provider may change the model behind the name), the validated profile (endpoint, credential alias, temperature, seed, pricing; never a secret), routing, rubric version with criteria, scale and checksum, the system prompt, the request template rendered with placeholders, token and time limits and no retries, the scoring schema and a digest of the code that builds the request and reads the answer, the comparison method version, the presentation and order policy (pairwise: every case in both orders, the stored preference names the candidate), the adjudication rules and their code digest, the perturbation, and for single-answer judges the split method, seed and held-out share. The server builds this from the owner's few inputs, so no prompt text is accepted from a client.

| State | Meaning | Allowed next |
|---|---|---|
| `DRAFT` | Can be revised. Cannot be run | Revise, freeze |
| `FROZEN` | Immutable. At most one per key. Time and actor from the database clock and credential | Run, supersede by freezing a later version |
| `SUPERSEDED` | Immutable. Kept for history and replay. Cannot start new runs | None |

Freezing needs the checksum the owner reviewed (mismatch is 409), is idempotent for the same checksum, refuses an older draft once a newer version is frozen, and writes the supersede and freeze audit events in the same transaction. Triggers refuse changes to a frozen row, a backdated time, deletion and truncation.

**What a run stores.** `judge_config_id` and `config_checksum`. The database refuses a run that claims a configuration whose state, checksum, profile, rubric or perturbation differ, and refuses later changes to the run's identity columns and to a settled opinion. The worker calls the same validation before sending: the stored snapshot must still hash to its checksum and the running code must still build the identical snapshot. Otherwise the run fails with `judge_config_checksum_mismatch` or `judge_config_drift` and nothing is sent.

**Held-out rules.**

| Rule | Error |
|---|---|
| A report that shows held-out labels needs a run of a frozen configuration | `held_out_requires_frozen_judge_config` |
| The study uses the split frozen in the configuration. A seed or share sent for such a run must match | `split_differs_from_frozen_config` |
| Labels for the same cases must not have been shown by any stored calibration report created before the freeze. Cases are matched by input text and by dataset and source family, so a new dataset version or experiment with the same cases does not help | `held_out_labels_seen_before_freeze` |
| Only the owner reads, replays or exports a report that shows held-out labels, and each access, denial and refusal is an audit event | `held_out_owner_only` |

Reports record the configuration and how many other configurations were already evaluated on the same cases. A pairwise report records whether the configuration was frozen before the first label of the study. A study has no held-out split in the pairwise design, so no pairwise guarantee is given. Reports made before this change replay unchanged.

**Model aliases.** A provider name such as `vendor/model` can resolve to different weights over time. The snapshot stores the requested name, and each judge attempt keeps the name the provider returned; the configuration view lists the returned names. Prefer a dated model identifier when the provider offers one.

**Acceptance states, kept apart.**

| State | Now |
|---|---|
| Configuration freeze implemented | Yes (`0015`, `judge_config.py`) |
| Configuration freeze tested | Yes, with synthetic fixtures and the scripted judge, see [final acceptance report](../testing/final_acceptance_report.md) |
| Judge independently validated | No |
| Human rubric approved | No |
| Human labels available | No |

**Source-code hashes are a conservative drift control.** A configuration includes digests of the source of the functions that build the request, read the answer, compute agreement, split cases and adjudicate. They detect that the running implementation differs from the one that was frozen. They also change after a harmless refactor, such as renaming a variable, reformatting or adding a comment inside one of those functions. The affected frozen versions then fail validation (`judge_config_drift`) and cannot start runs until a new version is frozen. A changed digest shows that the source text differs, not that behaviour differs, so the control may refuse a configuration whose behaviour is unchanged. Frozen versions and the runs and reports that used them stay readable and replayable. Not implemented: explicit immutable identifiers for the scoring engine and the adjudication logic, or immutable build artifacts, with the source digests kept as supporting evidence. That would be a possible later improvement and would need its own decision.

**Remaining leakage risks.** Whoever labels also knows their own labels, and the owner is never blind. Judge opinions are visible to the owner without labels, so a configuration can be tuned on opinions. Several frozen configurations can each be evaluated on the same held-out cases; this is disclosed in each report and not capped. Near-duplicate cases with different text and families are not recognised. Pairwise labels and the decision history are not part of the exposure check. A database administrator can disable triggers. Exposure is read from stored reports, so labels read through direct database access are invisible. None of this makes a judge accurate or unbiased.
