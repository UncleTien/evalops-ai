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
