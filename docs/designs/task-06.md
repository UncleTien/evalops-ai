# T06 · Đánh giá model qua gateway

**DONE** (owner acceptance 2026-12-10, with waivers recorded in the worklog): keyless implementation complete and the live pilot run on 2026-12-09. It covers One approved direct model adapter. Integrate a second only with research justification. [Requirements](../requirements/task-06.md)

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

## T06 v1 contract and implementation

| Item | v1 contract |
|---|---|
| Identity | `llm-gateway` adapter version `1`, `provider: openrouter`, a requested `model` slug and the profile digest in the manifest. Provider-specific code is limited to the request builder, response parser, status table and routing block in [llm_gateway.py](../../evalops/llm_gateway.py). |
| Request | Chat completions with `model`, `messages` (optional system plus one user message), `max_tokens`, `stream: false` and an optional `temperature`, `seed` and `json_object` format. Routing is fixed to no fallback, `require_parameters`, `data_collection: deny` and `max_price` equal to the price snapshot, plus `zdr` when asked. Nothing else is exposed. Temperature and seed are recorded, never assumed deterministic. |
| Authorization | Exact endpoint in `EVALOPS_LLM_APPROVED_ENDPOINTS`, exact model in `EVALOPS_LLM_APPROVED_MODELS`, key in `EVALOPS_LLM_API_KEY_<ALIAS>`, loopback HTTP only with `EVALOPS_LLM_ALLOW_LOOPBACK=1`. The same checks run at create, validate (`POST /v1/llm-targets/validate`, no provider traffic) and just before the POST. The T05 egress layer provides DNS pinning, SNI, no redirects, no proxy and size caps. |
| Prompt | `prompt` asset with `prompt_id`, `version`, optional `system` and `template`. Variables are limited to `{input}` and `{context}`. A template using `{context}` is refused when a case has none. The manifest stores the snapshot and its canonical checksum, which is the prompt axis for comparisons. A model target requires an asset. |
| Pricing | Operator `pricing` snapshot (version, source URL, verification date, USD per million input and output tokens) stored in the manifest. The estimate returns the worst case before anything runs. |
| Reservation | `ceil(max_input_tokens × p_in) + ceil(max_output_tokens × p_out)`. A request whose conservative input bound (UTF-8 bytes plus framing) exceeds `max_input_tokens` is refused before dispatch and the reservation is released. |
| Settlement | Reported cost (rounded up to a micro-USD) when present, else computed from reported usage. Provenance `REPORTED` or `COMPUTED`, the difference kept in `response_meta`. Missing usage, an error body in a 200 response, a malformed response, a 5xx and a timeout leave cost unknown and hold the full reservation. A cost above the reservation is settled up to the reservation and the excess is recorded as an overrun, so the full actual cost is in the ledger. Overrun halts further dispatch and the report shows liability, cap, overrun and breach ([ADR-14](adr-14-budget-breach-proposal.md)). No HTTP status is assumed cost-free: 400, 401, 402, 403, 404, 429 and all other failures are typed for diagnosis and held until an owner reconciles them. The only zero cost accepted is a zero reported by the provider for a 2xx response. |
| Outcomes | Truncated output, content filter and empty output are operational errors (`TARGET_ERROR`), distinct from a wrong answer. HTTP 200 is never treated as a correct answer. |
| Staged execution | Optional `execution.dispatch_limit` in the manifest. A database trigger caps attempts at a persistent allowance, the job pauses in the `PAUSED` state, and only an audited, idempotent `POST /v1/experiments/{id}/checkpoint/resume` raises the allowance. See the [checkpoint design](dispatch-checkpoint.md). |
| Provider identity | The response value of `provider`, sanitized, stored as `serving_provider` with `provider_identity: reported`. Otherwise `unavailable`. Never inferred from the catalog or the requested model. The requested routing policy is stored separately. |
| Retries | None. `max_attempts` is forced to 1, there is no `Idempotency-Key` and the provider documents none. A stale attempt is held, never resent. |
| Evidence | `evidence_class` is `llm-real-inference`, or `llm-fixture-synthetic` for a loopback fixture. It is never release eligible. A baseline from it needs `test-fixture-setup`. Telemetry stays local with only the model slug and finish reason added to the allowlist. The exporter refuses it. |

## Local audit (2026-12-09)

Read again: request construction, deadlines, typed statuses, response parsing, usage, cost provenance, redaction, retry and idempotency. No request was sent to any provider.

**Found and fixed.** A response whose `finish_reason` was an array or object raised `TypeError`, which is not the adapter's contract error and would have stopped the worker with an open dispatch intent. It is now `llm_response_contract` with unknown cost held. `tests/test_malformed_responses.py` replaces every field of a stand-in completion and application response with wrong JSON types.

**Unchanged by design.** No automatic retry and no provider fallback. Provider idempotency is not assumed. A returned model that differs from the requested one is recorded, not rejected. The input token bound assumes at least one byte per token.

**Still unverified.** Everything that depends on the real provider: billing units, routing flags, error bodies, token counting.
