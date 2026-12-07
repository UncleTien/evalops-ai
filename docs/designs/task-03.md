# T03 · Cổng release và CI từ mock

**Authorized design**, implemented in T03. The refinements below record the exact behavior. It covers Baseline approvals, paired report, gate CLI/CI, report view. [Requirements](../requirements/task-03.md)

## Responsibilities, models and integration

Append baseline approval record with actor, immutable run/policy digest and predecessor. Pin baseline revision for comparisons. Join case content digest and task protocol. Gate reducer operates over evidence plus thresholds and persists check reasons. API and CLI use common domain and JSON schema. Thin report view surfaces coverage, case IDs, status and trace link if available.

**Deliverable and integration boundary** — Explicit mock baseline approval, per-case change evidence, JSON and human report and CI verdicts. Dependencies are T02. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Resolve concurrent promotions using expected predecessor. Reject mixed modes or altered cohort/evaluator, unless explicitly registered as a different exploratory view. Refuse secret data in artifacts. CI default mock only. No auto promotion.

**Verification approach** — E5 clean/keyless regression/missing baseline or metrics tests, verify compatibility, CI exit 0/10/20/30, JSON and UI parity, old verdict retained after approval supersession, artifact redaction. Track each verdict against A03 A06 A07 A08 A09 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T03 and ADR-03 rules. User separately authorizes mock baseline used in UAT. Strict compatibility and explicit missing states may halt releases that need a new cohort or policy, while keeping verdicts reviewable.

## T00.1 refinement

Mount shared report evidence views and baseline/gate controls according to [UI design](ui_ux_design.md).

## T03 implementation refinements

- **Modules** — `regression.py` and `gates.py` are pure (no database, clock or randomness). `release.py` is the shared service for the API and the CLI. `release_models.py` and migration `0003_t03` hold append-only tables with triggers. `cli.py`, `report_html.py` and the T03 routes in `api.py` are thin adapters. Aggregates reuse the T01 `aggregate`.
- **Evidence snapshot** — canonical JSON built once from a finished experiment: manifest checksum, dataset identity, case digests and critical flags, scoring versions, controls, axes, per-case per-metric results, cost and job state, with a digest. Target output text is never copied into it.
- **Idempotency** — one report per (baseline approval, candidate, policy). Re-evaluation returns the stored report.
- **Test oracle** — gate tests use hand-written evidence and hand-worked verdicts, not output from the production snapshot builder.
