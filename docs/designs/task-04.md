# T04 · Theo dõi trace từ report

**Authorized design** for the keyless sink and the adapter. Refinements below are implemented. It covers Trace hierarchy, export status và Langfuse drill-down. [Requirements](../requirements/task-04.md)

## Responsibilities, models and integration

Root/case/generation/evaluator observation IDs stored with immutable outcome. bounded outbox keyed by event identity. Exporter status pending/exported/unavailable and redacted metadata. Trace artifacts reference provider trace ID, local result IDs remain valid during outage.

**Deliverable and integration boundary** — Stable links and export coverage. Keyless A UAT with local sink and separate actual Langfuse integration evidence in an approved environment. Dependencies are T03. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

Credential aliases runtime only. Instrumentation uses allowlisted fields. Exporter failure and secret scrub isolated. No missing trace as success. Rate/cap on retries and outbox.

**Verification approach** — Mock sink hierarchy and outage. Approved remote sandbox validates IDs and report deep link. Catch secret payload and duplicate export. Report and gate replay match original deterministic evidence after outage. Track each verdict against A03 A09 A10 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T04, ADR-02 and selected private Langfuse environment/data fields if using credentials or external export. External export introduces availability and retention risks. Bounded retries and local evidence let keyless CI remain reproducible.

## T00.1 refinement

Keyless uses a credentialless local sink with the same mapping and trace IDs. Require an additional Langfuse integration result for T04 acceptance. [UI design](ui_ux_design.md)

## T04 implementation refinements

Modules: `telemetry.py` (ids, allowlist, redaction, `Recorder`), `instrument.py` (the trace shape and the only call sites), `telemetry_models.py` and migration `0004_t04` (`observation`, `telemetry_export`), `telemetry_export.py` (config, OTLP JSON builder, sink, bounded export, read-back, status), plus worker, API, CLI and report wiring. The worker calls `self.trace.*` inside the same transactions as its business writes. Tables are written only by those calls.

```mermaid
flowchart LR
  W[Worker transaction] -->|same transaction, savepoint| O[(observation)]
  W --> B[(business tables)]
  O --> X[export pass]
  X -->|OTLP/HTTP JSON, optional| L[Langfuse]
  X --> E[(telemetry_export)]
  O --> R[report and gate view]
  E --> R
```

Failure matrix: sink down, timeout, 401, 429, 5xx, partial rejection and connection errors only change `telemetry_export`. A recorder failure only changes `Recorder.failures` and leaves a gap that the report shows as `missing` or fewer observations. Worker restart: spans are closed by the new owner and recovery adds an event, never a success. Duplicate export: rows already `SUBMITTED` are skipped and ids are deterministic. Shutdown: nothing is buffered in memory, so there is nothing to flush.

Trade-off: writing evidence in the business transaction gives atomicity with the outcome but adds a few inserts per attempt, accepted for a single-worker system. Alternatives (SDK, collector, in-memory queue) are in [the research note](../research/langfuse_evaluation.md).

## T04.1 refinements

Authorization, provenance and read-back are implemented as described in the [requirements](../requirements/task-04.md). The export unit of work is: preflight (payload policy), at most one POST per batch, record destination and outcome per row, then an explicit bounded read-back that upgrades rows to CONFIRMED or MISMATCH. The read-back compares ids, project and structure, not just the existence of the trace root. The controlled run is described in the [integration plan](../testing/langfuse_integration_plan.md).

Trade-offs kept: observation writes stay in the business transaction (atomicity with the outcome over lowest lock time), measured by `scripts/bench_telemetry.py`. Export remains explicit and never automatic.


## T04.2 execution boundary

The controlled cloud run is approved for one dedicated eligible Hobby project, a single synthetic experiment and metadata-only telemetry, within the [documented budget](../testing/langfuse_integration_plan.md#limits-the-run-stops-at-any-of-them-and-asks). The user approved Langfuse Cloud Japan. The controlled execution verified project identity and Hobby quota before sending one metadata-only batch. Observations v2 confirmed all 38 observations. Deep links use the destination and project recorded in successful delivery provenance. Local/stub proof does not satisfy A10 actual Langfuse evidence. No compatibility change was made.
