# T06 · Đánh giá model qua gateway

**PROPOSED design** pending review. It covers One approved direct model adapter. Integrate a second only with research justification. [Requirements](../requirements/task-06.md)

## Responsibilities, models and integration

Thin adapter normalizes deliberate provider choice, model identity, structured response/error/usage. Capability guard rejects unsupported config. Prompt resolved by exact version, render variables validated and hash snapshotted. Langfuse prompts optional pilot. Disable hidden retries or account for them in advance.

**Deliverable and integration boundary** — Gateway conformance test and snapshot of model execution metadata, representative pilot only if separately approved. Dependencies are T04. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Keys via secret refs. Disable unintended routing/fallback. Required costs unknown ⇒ unapproved preflight or blocked dispatch. Ambiguous retries reconcile.

**Verification approach** — Transport mocks for schema, capability, retry/limits and pricing, vendor contract check only with permission, inspect capture of resolved model/version and cost provenance. Track each verdict against A05 A12 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Authorize T06 and choose the provider/model under approved ADR-05 direction. Separate approval for each paid request set, including provider/model and max budget. Direct SDK integration requires per-provider code. Routing libraries save code across providers if cost and capability evidence remains precise.

## T00.1 refinement

Start with one approved provider and model, plus a versioned target/prompt contract. Live activation, billing and data handling require explicit scope.
