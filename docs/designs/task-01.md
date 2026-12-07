# T01 · Freeze và kiểm chứng dataset

Design for authorized T01. See the implementation contract below. [Requirements](../requirements/task-01.md)

## Responsibilities, models and integration

DatasetRevision (id, version, split provenance, checksum, state), case id and content digest, EvalSpec immutable. File adapter converts formats into typed canonical records and previews row/field errors. Object-key canonicalization and stable IDs. Preserve semantically meaningful array order. POST imports and freeze. Scorer pure function receives expected, context, output, schema and spec version.

**Deliverable and integration boundary** — Import preview all formats and atomic commit. Review/dedupe report, canonical hash, freeze version and evaluate fixed outputs. Dependencies are T00. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Reject oversized or invalid batch, duplicate IDs, split-family overlap, unapproved official freeze and freeze race. Exact duplicates reported, near duplicates flagged for review. No remote schema fetching or secret content in errors.

**Verification approach** — Import order/key order and format equivalence, confidence in row diagnostics, retry/concurrent freeze, canonical digest changes and manual oracle for valid/invalid outputs, N/A and malformed expected. Track each verdict against A01 A02 A18 A21 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T01/ADR-01 and fixture scope. Official dataset requires separate ADR-04 and user freeze. Canonical forms and a single import pipeline reduce format drift. Review thresholds and domain features affect duplicate false positives.

## T00.1 refinement

Tag datasets and reports with suite/purpose. Record source and split metadata even for approved fixtures. Define expected result before scorer execution.

## T01 implementation contract

- The private API implements `POST /v1/datasets/imports` with explicit `preview` or `commit`, dataset index/detail and version retrieval, checksum-guarded freeze, and `POST /v1/evaluations/deterministic` on captured fixture evidence. A local operator token protects data routes. Request bodies and batches are bounded. Errors expose stable codes, request IDs and row/field references with no submitted values.
- Imports form a single transaction. A successful commit appends one new draft version. The registry locks the parent row for contiguous allocation. An empty/invalid/oversized batch, duplicate case ID, exact input/context duplicate or dev/test source-family overlap rejects the whole batch. Near duplicates warn across families and splits using normalized token-set Jaccard ≥ 0.9 with at least four distinct tokens. The threshold is a heuristic.
- Persist each version and its cases as one bounded JSONB manifest. It pins suite, manifest/scoring-spec versions, dataset key, title, metadata, unreviewed provenance, and cases sorted by ID. Case digests cover typed case payloads including context, expected, split, difficulty and metadata. Metadata keys are canonicalized, while nested arrays retain order and strings retain Unicode and whitespace. Explicit JSON null is preserved and default nullable fields normalize to null. Version number, UUID, state and timestamps are outside the digest. The digest uses RFC 8785 serialization and SHA-256. Numerics that cannot round-trip in the safe integer domain are rejected.
- A version only transitions from DRAFT to FROZEN on the same checksum. Database triggers reject mutation and deletion of version content and reject TRUNCATE. An expected-checksum conflict returns 409. Concurrent retries on the same checksum return the same version and UTC freeze timestamp. Reads and scoring recheck integrity. Content revisions require a new import. DDL-capable database administrators remain inside the trust boundary.
- Extraction uses inline Draft 2020-12 schemas, without references or regex keywords in T01. Field scoring uses explicit JSON Pointer paths. Unlisted fields do not count in that denominator. Schema validity handles extra keys according to the schema. JSON numbers are one type for comparison, with booleans kept distinct. Results pin metric/version, numerator, denominator, score and status. Unsupported manifest scoring versions are rejected. Coverage and case-macro aggregates are derived separately from operational and missing statuses.
