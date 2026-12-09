# T10 · Online feedback có kiểm duyệt

**BLOCKED**. Implemented keyless on 2026-12-08 under the owner's completion authorization, not accepted. It covers Opt-in sampled feedback and reviewed dataset promotion proposal. [Requirements](../requirements/task-10.md)

## Responsibilities, models and integration

Versioned sampling policy and separate online receipt, redaction before export/persist, retention expiry, reviewer consent evidence and candidate queue. Approved items can be proposed for next dataset version with new checksum. Online scores stay outside offline release gate.

**Deliverable and integration boundary** — Governed sampling and quarantined candidates, review and explicit new-version draft. Dependencies are T08 T09. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Unconsented/missing rights filtered. Redaction/retention failures block use. Sampling metadata for bias comparisons and hard spend boundaries.

**Verification approach** — Policy enforcement and privacy gates, expired data removal, no automatic transfer into frozen dataset, budget exhaustion and review path. Track each verdict against A16 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Task approval and explicit privacy, retention, consent and cost policy. Freeze only user-approved dataset changes. Sampling limits cost but introduces selection bias. Explicit review and retention require operational effort.

## Implementation (2026-12-08)

Implemented: versioned policy, content-free receipts, consent and rights, redaction, daily limit, expiry, review with human ground truth, draft proposal (`feedback.py`).

**Open** — Blocked: no approved purpose, consent, retention or cost policy, so it must not receive real data. No bias analysis beyond counts. Evidence: [final acceptance report](../testing/final_acceptance_report.md).

## Data lifecycle and erasure (2026-12-09, ADR-18)

| Copy | Written when | Retention expiry | Deletion request |
| --- | --- | --- | --- |
| Item: input, output, context, expected answer | Submission, approval | Set to NULL, tombstone kept | Same, decision reason replaced |
| Dataset version, draft or frozen | Explicit proposal | Case replaced by a tombstone, for proposals made from migration `0013` on | Case replaced, for any version holding the case id |
| Attempt output and mock receipt, judge rationale, review rationale, calibration comment, calibration report comments | Later work over a copy | Follows the dataset copy | Removed or replaced |
| Experiment manifest content digests, scores, statuses, counts | Run | Kept (no text) | Kept (no text) |
| Downloaded exports, backups, write-ahead log, old row versions, copies with a changed case id, anything a target or provider retained | Outside the application | Not reached | Not reached |

Request: `GET` then `POST /v1/feedback/items/{id}/erasure` (owner, reason, `confirm: erase-content`). Refused while a run or judge run over a copy is active; expiry then waits for the next pass. A version that held erased content is refused with `dataset_content_erased` for new experiments, judging, analyses, baselines and gates. To keep the other cases, import them again as a new version.

Copies made before `0013` are never rewritten by expiry (`copies_expire` is false): erasing them needs an explicit request.

**Still open.** No approved purpose, consent text, retention period or cost policy, so T10 must not receive real data. Whether a digest of erased text may remain is a legal question. Redaction on the way in is pattern based.
