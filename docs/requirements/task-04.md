# T04 · Theo dõi trace từ report

**DONE** after owner acceptance and final verification. The keyless sink and adapter were authorized in T04. The user accepted T04.1 local hardening and approved the one-experiment, metadata-only T04.2 integration. The dedicated Langfuse Cloud Japan project passed the Hobby/quota preflight. Actual export, read-back and the authenticated deep link verified A10 for the planned synthetic run. [Execution record](../testing/langfuse_integration_plan.md#t042-execution-record)

- **Objective** — Trace hierarchy, export status và Langfuse drill-down.
- **Requirement IDs** — R-03 R-09 R-10 R-18.
- **Dependencies** — T03. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Run/report IDs, redacted local sink and approved Langfuse project/account if needed.
- **Output and deliverables** — Stable links and export coverage. Keyless A UAT with local sink and separate actual Langfuse integration evidence in an approved environment.
- **Functional requirements** — Root/case/generation/evaluator observation IDs stored with immutable outcome. bounded outbox keyed by event identity. Exporter status pending/exported/unavailable and redacted metadata. Trace artifacts reference provider trace ID, local result IDs remain valid during outage.
- **Business rules and failure cases** — Credential aliases runtime only. Instrumentation uses allowlisted fields. Exporter failure and secret scrub isolated. No missing trace as success. Rate/cap on retries and outbox.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A09 A10 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — Mock sink hierarchy and outage. Approved remote sandbox validates IDs and report deep link. Catch secret payload and duplicate export. Report and gate replay match original deterministic evidence after outage.
- **Approval** — Approve T04, ADR-02 and selected private Langfuse environment/data fields if using credentials or external export.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

Run the entire A workflow from a clean environment with no paid inference or API key. Run separate Langfuse export and link verification in an approved isolated environment.

## T04 implementation refinements

- **Local sink** — the `observation` table is the keyless sink and the local trace evidence. It is written through the caller's session in the same transaction as the business change it describes, so a rollback or crash removes both. Every write is inside a savepoint, failures are counted and swallowed, and a second layer in `instrument.py` catches instrumentation bugs. Business state stays in PostgreSQL only. Observations are append-only apart from closing an open one once.
- **Identity** — one trace per experiment. `trace_id` and span ids are SHA-256 prefixes of business ids (`experiment`, `job` fence, `work_item`, `attempt`, per-metric evaluation, named events), so a repeated write is a no-op, retries have their own ids and two experiments cannot share an id. There is no ambient context object, parents come from business ids, which is why concurrent slots cannot mix.
- **Hierarchy** — `experiment` → `job.claim` (one per owner/fence), `case:<id>` work item → `target.dispatch` (attempt) with `budget.*` and `target.*` and `recovery.*` events, and `evaluate:<metric>` for scored metrics (inapplicable metrics are not traced). Events for cancellation and budget blocking hang off the experiment or the work item. Mock execution is a span with `evalops.simulated=true`, never a generation, with simulated usage and cost labelled as such.
- **Timestamps** — the worker's wall clock when each stage committed. `evalops.duration_ms.wall` is end minus start of that span and `evalops.latency_ms.simulated` is the scripted latency. A span the owner never closed is closed by the next owner or at finalization with a WARNING and a reason.
- **Data policy** — metadata only, enforced by an allowlist of typed keys, a charset rule, a secret scan (patterns plus the live token and passwords) and rejection of nested values. Prompt and output text, exception messages, headers and URLs are never stored. Raw content capture is not implemented. It would need an explicit setting and an approved data policy.
- **Export** — OTLP/HTTP JSON to `{base}/api/public/otel/v1/traces` with Basic auth. Only closed observations are exported, in batches, with at most one attempt per row per pass, exponential backoff from 2 seconds capped at 300, five attempts, then `FAILED_TERMINAL`. `SUBMITTED` means a 2xx answer, `CONFIRMED` means a read-back found the span, and the two are never conflated. No Langfuse link is shown unless a project id is configured and something was delivered, and the report says whether the link was verified. Export is explicit (API or CLI), never a side effect of a run.
- **Egress guard** — superseded by the T04.1 rules below.
- **Surfaces** — `GET /v1/experiments/{id}/telemetry`, `POST .../telemetry/export`, a `telemetry` block in the experiment report and in the gate report with the T03 HTML view, and CLI `telemetry show` and `telemetry export`. The gate verdict and its digest never depend on telemetry.
- **Honest limits** — export is at-least-once with idempotent ids, not exactly-once. A crash between a business commit and an export leaves rows to export later. Local evidence older than T04 does not exist (reported as `missing`). The cap is 5000 observations per experiment for export rows. Actual Langfuse behavior is unverified.

## T04.1 refinements (user decision: Langfuse Cloud Hobby for one controlled verification)

- **Destination authorization** — a global flag is not authorization. A non-loopback destination needs `https`, an origin with no userinfo, path, query, fragment or odd characters, `EVALOPS_TELEMETRY_APPROVED_DESTINATION` equal to that exact origin and a project id. Loopback stubs need none. The sink refuses to send if the request origin differs from the approved one, redirects are never followed, `trust_env` stays off, and credentials exist only in the Basic header sent to the approved origin.
- **Provenance** — each delivered observation row stores the destination, project id, trace id and submission time (never credentials). Links are built from those rows, only when delivery is complete to a single destination. A configuration change later cannot redirect an old link. Confirmation only considers rows delivered to the currently configured destination.
- **Read-back** — Observations API v2 (the legacy trace read API is deprecated) with `traceId`, a bounded time window, field groups `core,basic,metadata`, cursor pagination within a page cap and at most 1 to 10 requests with bounded polling. A remote observation is CONFIRMED only when id, trace, project, type, name, parent and level match the local evidence. Disagreements are `MISMATCH` with a reason code, missing ones stay `SUBMITTED`. Overall status vocabulary: `NOT_EXPORTED`, `SUBMITTED`, `CONFIRMED`, `PARTIAL`, `MISMATCH`, `FAILED`.
- **Payload policy** — before every send the serialized payload is scanned for live secrets, credential shapes and any dataset input, expected answer, prompt template or target output text. A violation refuses the export and sends nothing. `telemetry export --preflight` shows the plan without sending.
- **Timing** — evaluator spans start and end around the real evaluator call (wall clock, with microsecond duration). `latency_ms.simulated` is scripted target latency and stays labelled simulated.
- **Overhead** — observation inserts add measurable time on the mock workload. See the acceptance record for numbers and the remaining limitation.
