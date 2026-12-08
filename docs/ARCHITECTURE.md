# System architecture

The stack and architecture direction are **APPROVED** within the precise [ADR scope](DECISIONS.md). Interface, deployment, queue and policy mechanics below remain **PROPOSED**. Single operator, batch-first, private deployment, modular monolith. API/CLI, worker and report share one domain implementation. Postgres owns evidence and release decisions. Langfuse owns detailed traces. Evaluations stay available if telemetry fails.

```mermaid
flowchart LR
  H[Operator and reviewers] --> UI[Core report A and functional web workspace B]
  CI[CI mock runner] --> API[EvalOps API or local CLI]
  UI --> API
  API --> DB[(PostgreSQL)]
  DB <--> W[Single worker]
  W --> T[Versioned target adapter]
  T --> M[Scripted mock P0-A]
  T --> HTTP[Allowlisted HTTP P0-B]
  T --> L[Direct model gateway P0-B]
  W --> E[Versioned evaluators]
  W --> O[Telemetry exporter]
  O --> F[Langfuse]
  HTTP -. Instrumented app P1 .-> F
  API --> G[Approval comparison and gate domain]
  G --> DB
```

## Execution and failure

```mermaid
stateDiagram-v2
  [*] --> QUEUED
  QUEUED --> RUNNING
  QUEUED --> CANCELLED
  RUNNING --> COMPLETED
  RUNNING --> FAILED
  RUNNING --> CANCEL_REQUESTED
  RUNNING --> INTERRUPTED
  CANCEL_REQUESTED --> CANCELLED
  CANCEL_REQUESTED --> INTERRUPTED
```

Freeze validates schema, split, provenance and review per dataset purpose. Snapshot resolves dataset revision/hash, ordered case membership, target version, adapter version, capability contract, resolved prompt and schema, inference params, evaluator versions, policy version, budget approval, pricing digest, seed/case order, code/build digest. Jobs pin release baseline if used. Model adapter renders prompt and normalizes output/usage. HTTP adapter maps input into an approved contract and normalizes response, with trace context only for instrumented endpoints. Both return typed target evidence including mode, provider/version if known, structured output or safe error, request duration, usage provenance and identifiers. Mock uses scenario and repeat index for reproducible change.

API validates and atomically stores manifest, job and work items. Caller-supplied idempotency key is scoped to caller and payload digest. Reuse with different payload gives 409. Worker claims with transactional lock/lease and fence, commits before outbound calls and updates case results incrementally. Unique logical key is experiment + case + repeat + stage. Attempts append separately. Completion waits for planned items to settle. COMPLETED may include quality failures and terminal execution errors. FAILED is run-level failure. Cancellation stops authorization of new dispatches and reconciles in-flight outcomes. On restart reclaim proven unsent work and mark unsafe ambiguous sends INTERRUPTED. Ambiguous provider outcomes require reconciliation and no automatic resend. Generic paid resume is deferred.

### Queue concurrency and recovery

| Failure boundary | Proposed invariant and verification |
|---|---|
| Creation retry / concurrent clients | Unique scoped idempotency key and payload digest. Same payload returns same job. A changed payload conflicts. Manifest, work items and admission commit together or roll back together. Test concurrent duplicate requests and failure mid-transaction. |
| Claim and lease expiration | Claim commits a new fencing token with expiry. Heartbeats extend only a current lease. Late worker cannot write terminal evidence or authorize a new send. Test expiry, takeover and stale heartbeats/late responses. |
| Crash before dispatch intent | Reclaim work only when persistent evidence establishes no send could start. Retry admission with one logical outcome. |
| Crash after durable intent | Intent and worst-case reservation commit atomically before network send. Intent alone cannot prove send or no send. Preserve hold and reconcile, unless authoritative proof or an approved provider idempotency contract permits recovery. No generic exactly-once network guarantee. |
| Duplicate dispatch and settlement | Unique attempt identity and state transition prevent two dispatch authorizations for one attempt. A deliberate retry receives its own identity and reservation. Deduplicate receipts on attempt/provider receipt ID. Settle ledger and committed result together, using an audited reconciliation path for late receipts. |
| Cancellation race | Lock against dispatch admission. Stop future authorizations, retain holds for in-flight claims, persist partial evidence and terminal reason. After intent commits, a send may already be in flight. |
| Concurrent execution / rollback | Single worker may execute multiple bounded slots. Check shared balance and admission under one transaction. DB lock conflict/rollback releases tentative admission. The provider call stays outside the transaction. Verify conservation of reserved/settled/released amounts across crash, retry and restart. |

### Budget and storage

Monetary USD decimal or integer micro-units. Preflight upper bound uses capped input/output, requests including retries and judge/embedding, supported pricing snapshot and provider guarantees. Per dispatch transaction checks spend + unresolved reservations + worst-case next attempt ≤ approved cap plus independent token/request/concurrency limits. Persist dispatch marker and reserve before network send. Release confirmed unused reservation and reconcile known spend exactly once. Keep conservative holds for ambiguous charge, stop future dispatch when enforcement evidence is insufficient. An in-flight request may still bill after cancel or timeout. Promise a hard external cap only if provider enforces and the charging contract covers all usage. Mock charge evidence and live billing remain distinct.

Store dataset/version/case, target config version, optional prompt snapshot, experiment manifest, work item, attempt, evaluation, budget events, telemetry link/status, review events, baseline approval/supersession, comparison and gate report. Frozen objects immutable by application paths and checked at DB boundary. Append audit events with actor, scope, verb, timestamp, artifact hash/reason. Store only necessary domain evidence under retention policy. Secrets use runtime references. Redacted report evidence hashes point to immutable records. Receipt mismatch is an error.

### Release, review and trace

A maintains a keyless end-to-end path using a local sink and the same trace IDs, export mapping and status model. P0-A was accepted with separate keyless and controlled JP evidence. T04.2 confirmed transport, export and the deep link. Local PostgreSQL and loopback HTTP tests verify gate invariance through export and read-back. [Execution record](testing/langfuse_integration_plan.md#t042-execution-record) UI fallback always exposes case evidence and trace status. B adds actual HTTP/model evidence, immutable prompt revision capture and an authorized pilot. T13 audits both checkpoints and T14 packages delivery.


```mermaid
flowchart TD
  D[Frozen dataset and config] --> X[Run model or app]
  X --> E[Versioned evaluator evidence]
  X --> O[Trace correlation and export status]
  E --> H[Optional human review events]
  E --> C[Compare compatible case pairs]
  H -. Explicit policy consumes pinned review snapshot .-> C
  A[Operator approves exact baseline revision] --> C
  C --> G[Evaluate pinned gate policy]
  G --> R[Report and CI exit]
  O --> R
```

**Implemented in T04 (ADR-12):** local trace evidence in PostgreSQL, deterministic ids, an OTLP/HTTP JSON exporter with SUBMITTED and CONFIRMED status, metadata-only policy, see [T04 design](designs/task-04.md). The actual Langfuse integration is not yet verified. Trace hierarchy experiment → case/repeat → generation/evaluation. Persist local IDs and export status linked to attempt. Retry sanitized records in bounded outbox keyed by observation identity, and record terminal export failures. P1 external apps propagate W3C trace context or provide verified links with trace/span provenance. Missing, partial, complete and conflicting trace evidence are explicit. Offline evaluation uses a frozen workflow. Online observability collects runtime telemetry. Online evaluation scores selected runtime data and requires prior governance. Black-box uses input/output, trace-aware uses validated observation evidence. Target outputs, documents and judged content are data only. Judge runs carry no write or tool privileges.

Basic Judge in B is one typed versioned advisory rubric, with scoped cost, structured validation and no tool access. Use explicit applicability, coverage and evaluator error states. It does not control release. P1 adds calibration. Human reviews are append-only signed-in events with criterion/rubric/version, score, coverage and comment. Revisions refer to prior events. Raw target/evaluator outcomes stay available. Baseline operates in declared comparison scope with append-only explicit approval. Comparison pins manifest checksum, case digest, scoring version, repetition and allowed treatment axes, and reports omissions. Gate consumes immutable evidence, deterministic rule order, coverage and absolute thresholds. Known violation ⇒ FAIL. Otherwise a missing required input ⇒ INCONCLUSIVE. All configured required checks met ⇒ PASS. Empty policy rejected. [Protocol](evaluation/evaluation_protocol.md)

## Proposed API and deployment

Versioned JSON API under `/v1`. POST `/datasets/imports` preview/commit, POST `/dataset-versions/{id}/freeze` with expected revision and approval as applicable, POST `/experiments/estimate`, POST `/experiments` (202 + Location), GET `/experiments/{id}` and paginated `/cases`, POST `/experiments/{id}/cancel`, POST `/baseline-approvals`, POST `/comparisons`, GET `/reports/{id}`. P0-B adds external target validation, prompt snapshots, Basic Judge and Human Review through the same API. Full UI endpoint inventory, scope and states are in [UI design](designs/ui_ux_design.md). Stable error envelope has code, safe message, field references, request ID. Validation 422, auth 401/403, state/idempotency conflict 409. CLI consumes same domain policy. Versioned JSON report and human summary. Polling is sufficient for progress.

Private local dev, dedicated CI fixture environment, optional private deployment with one API and one worker process from same codebase, DB migrations/backup/restore, TLS for network traffic, protected routes and separate Langfuse account/environment. No public adapter-enabled service planned. T05 resolves credential aliases at runtime for validation and dispatch. Exact endpoint and credential-scope allowlists block unapproved routes. Its HTTPS transport validates DNS answers, connects to a pinned numeric address with the original TLS hostname, and bounds redirects, response bytes, deadlines and calls. An explicit loopback fixture exception supports keyless CI. [T05 contract and trust boundaries](designs/task-05.md#t05-v1-contract-and-implementation-plan). Trace payload allowlist/redaction, explicit retention, scoped identities with minimal permissions. CI uses mock only by default, least permissions, trusted event for secrets and pinned action SHAs. [SSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), [CI security](https://docs.github.com/en/actions/reference/security/secure-use)

| Decision area | Approved direction and proposed details | Considered alternatives and costs |
|---|---|---|
| Backend | Python, FastAPI, Pydantic, SQLAlchemy and Alembic | CLI-only loses API/demo workflow. Raw SQL is sufficient for some transitions but increases mapping/manual schema work. |
| DB/workers | PostgreSQL durable queue, one bounded worker, short transactions | SQLite simpler local setup with serialized writes. In-process jobs lose durable scheduling. Redis/Celery adds operations and DB/broker consistency questions at current scope. [PostgreSQL](https://www.postgresql.org/docs/current/sql-select.html), [SQLite](https://www.sqlite.org/wal.html) |
| UI | React/Vite + TypeScript, thin app on API. Style and charts on demand | Core report UI in A and functional workspace in B. Next.js useful if server rendering is needed. Separate Node runtime adds work here. |
| Model | Mock in A and one approved provider in B. Thin target interface and proposed direct SDK | Direct SDK supports precise capabilities/usage. LiteLLM reduces boilerplate across providers. OpenRouter adds routing and data terms. |
| Obs/eval | Langfuse and optionally OTel. Custom deterministic core and versioned metric adapters | Phoenix alternative, DeepEval/Ragas opt-in. SDK/version/availability/rate limits need pilot. |
| Tests & deploy | pytest, targeted Playwright, GitHub Actions, optional Docker Compose after approval | Local commands first. Docker Compose adds DB setup convenience with path and volumes to maintain. |

Limits include one worker, no guaranteed exact replay for hosted generations, incomplete provider cost visibility, conditional trace completeness, and dataset-size-dependent uncertainty. Load and security outcomes require validation. [Decisions](DECISIONS.md)

## T06 model gateway boundary

A model target is a third target mode (`llm`) beside `mock` and `http`. It reuses the T05 egress layer, the worker dispatch, fencing and recovery, and the budget ledger. Provider-specific code stays in one module. The manifest freezes the prompt snapshot, the price snapshot and the requested model. Attempts store the returned model, finish reason and cost basis in an immutable `response_meta`. Cost provenance extends the ledger additively (REPORTED, COMPUTED, RECONCILED) and keeps unknown cost held at the full reservation. A provider cost above a reservation is recorded in full: the reservation part is settled and the excess is an `OVERRUN` event that raises the account overrun, counts as liability, is never available budget and halts further dispatch (ADR-14). Staged execution is a persistent, database-enforced dispatch checkpoint with a `PAUSED` job state and an audited resume ([design](designs/dispatch-checkpoint.md)). [Design](designs/task-06.md)

## T12 workspace boundary

The web workspace is static files served by the API and holds no business rule. Every protected rule (roles, approvals, confirmations, compatibility, budget) is enforced by the server. Budget approvals bind to an exact configuration and estimate and are re-checked inside each admission transaction. The advisory judge is a separate run with its own ledger and never writes work items or evidence snapshots. Human reviews are append-only beside results. [Diagrams](delivery/architecture.md) · [ADR-16](DECISIONS.md)
