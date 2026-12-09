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

## Mechanisms verified and data lifecycle (review of 2026-12-09)

Verified with local fixtures only: consent reference and rights confirmation required, pattern redaction before storage, credential-like content refused, per-policy daily limit, sampling receipt without content, expiry by the worker and by the read, decide and propose paths, no transition into a frozen dataset.

| Copy | Written when | Removed by expiry | Can be removed on request |
| --- | --- | --- | --- |
| Original item: input, output, context, expected answer | Submission and approval | Yes, set to NULL. A tombstone keeps consent reference, source digest, redaction count, decision, actor and reason | No deletion route exists |
| Dataset draft version created by a proposal | Explicit owner proposal | **No** | **No.** A version, even a draft, can be neither edited nor deleted |
| Frozen dataset version, and experiments run on it (outputs, judge rationales, reviews) | Later explicit actions | **No** | **No.** Immutable by design |
| Exports and database backups | Operator actions | **No** | Outside the application |

Also: setting a column to NULL does not erase the old row version from PostgreSQL storage or write-ahead logs at once. Expiry runs only while the worker runs or the feedback routes are used. `consent_ref` is refused only if it contains an email address. The decision reason and the dataset title are text typed by a person.

**Consequence for a privacy policy.** A promise of deletion after retention, or on request, cannot be kept for content that was proposed into a dataset. Before real data is accepted the owner must decide: forbid promotion of personal data, accept and disclose permanent retention of promoted cases, or approve a design for erasable dataset content (this changes the immutability contract and needs an ADR). No policy is assumed here.
