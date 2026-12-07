# OpenRouter as the first provider adapter (T06 research)

Research date 2026-12-07. Sources are the official OpenRouter documentation pages listed per row. **Nothing here was verified against the live service.** No account, key, credit or request exists. Each statement is labeled **D** (documented), **A** (assumption made by the adapter, to be checked by the approved pilot) or **V** (verified by a local fixture, which proves only that our adapter handles the documented shape).

## Contract facts and how the adapter treats them

| Topic | Statement | Label | Adapter behavior |
|---|---|---|---|
| Endpoint and auth | `POST https://openrouter.ai/api/v1/chat/completions`, header `Authorization: Bearer <key>` ([overview](https://openrouter.ai/docs/api-reference/overview)) | D | Exact approved endpoint, key resolved from `EVALOPS_LLM_API_KEY_<ALIAS>` at dispatch only, sent only as the Bearer header. |
| Request fields | `model`, `messages`, `max_tokens` (reasoning plus visible output on most providers), `temperature` 0–2, `seed`, `response_format`, `stream`, `provider` ([parameters](https://openrouter.ai/docs/api_reference/parameters.md)) | D | Only these are sent. `temperature`, `seed` and `json_object` are optional. No tools, plugins, `models` fallback list or `route`. |
| Unsupported parameters | Non-supported parameters are ignored and the rest forwarded. `provider.require_parameters` changes this ([provider routing](https://openrouter.ai/docs/features/provider-routing)) | D | `require_parameters: true` is always sent so an ignored parameter becomes an error, not a silent change. |
| Routing and fallback | `allow_fallbacks` defaults to true. `data_collection` allow or deny, `zdr` boolean | D | `allow_fallbacks: false` and `data_collection: "deny"` always sent. `zdr: true` only when the profile asks for it. The returned model and provider are recorded. |
| Determinism | "Determinism is not guaranteed for some models" for `seed` ([overview](https://openrouter.ai/docs/api-reference/overview)) | D | `temperature` and `seed` are recorded as requested settings. No claim of deterministic output is made anywhere. |
| Response | `id`, `model` (model used), `choices[].finish_reason` normalized to `tool_calls`, `stop`, `length`, `content_filter`, `error`, `native_finish_reason`, `usage.prompt_tokens`, `completion_tokens`, `total_tokens`, optional `cost` | D | Strict parse. Exactly one choice, a known finish reason and integer token counts are required. Anything else is a typed contract error. |
| Usage cost | The `usage.cost` field is documented as optional and "in credits". The generation endpoint documents `total_cost` in USD ([generation](https://openrouter.ai/docs/api/api-reference/generations/get-request-&-usage-metadata-for-a-generation.md)) | D / A | **Assumption: one credit equals one USD.** The adapter prefers the reported cost, always computes a second figure from the pinned price snapshot and keeps the difference as evidence. Unit confirmation is a pilot objective. `usage: {include: true}` is not in the pages read and is not sent. |
| Pricing | `GET /api/v1/models` returns per-token USD strings in `pricing.prompt` and `pricing.completion`. Models carry `expiration_date` ([models](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties.md)) | D | Prices come from an operator-supplied, dated snapshot stored in the manifest. The adapter never looks prices up, so a later change cannot alter an experiment. |
| Errors | `{"error": {"code", "message", "metadata"}}`. HTTP 400, 401, 402, 403, 408, 429, 502, 503. Errors during generation can arrive as HTTP 200 with a top-level `error` or `choices[0].error` ([errors](https://openrouter.ai/docs/api_reference/errors-and-debugging.md)) | D | 200 with an error body is `llm_provider_error` and the cost stays unknown. Only 401, 402, 403 and 429 are treated as rejected before processing and settled at zero (assumption **A**, below). A 400 or 404 is typed but its cost stays unknown, because it can be relayed from an upstream provider. |
| Rate limits | Free models (`:free`) 20 requests per minute and 50 or 1000 per day depending on credits. 429 may carry `Retry-After` ([limits](https://openrouter.ai/docs/api-reference/limits)) | D | A 429 is typed `llm_rate_limited` and is not retried. |
| Timeouts | 408, 504 and 524 exist. No numeric timeout is stated | D | The attempt wall deadline is ours. A client timeout leaves cost unknown and holds the full reservation. |
| Retries and idempotency | No idempotency key is documented. The service itself falls back across providers on 5xx and rate limits unless disabled | D | No automatic retry. No `Idempotency-Key` header. `allow_fallbacks: false`. A resend after an ambiguous attempt is never made by the worker. |
| Privacy | `data_collection: "deny"` restricts to providers that do not collect data. `zdr` restricts to zero-data-retention endpoints. Plugins and tools are outside ZDR enforcement ([ZDR](https://openrouter.ai/docs/guides/features/zdr.md)) | D | Synthetic data only in the pilot. No plugins or tools are sent. Whether `deny` leaves a given model available is not known until the pilot. |
| Reconciliation | `GET /api/v1/generation?id=gen-...` returns total cost, token counts, finish reason and provider name | D | **Not used in T06.** Operator reconciliation of a held attempt stays manual through the existing audited route. Automating it is a possible later step. |
| Model availability | Slugs can expire. No versioning policy was found | D / A | The requested slug and the returned `model` are both stored on every attempt. A drift between them is visible evidence. |

## Assumptions the pilot must confirm

1. A credit equals one USD, so `usage.cost` can be read as USD.
2. Statuses 401, 402, 403 and 429 are returned before any generation and are never billed. If this is wrong, those attempts would be under-recorded. The pilot request set is small and the account balance before and after is compared.
3. Token counts in `usage` match the provider's billing basis, including reasoning tokens inside `max_tokens`.
4. With `allow_fallbacks: false`, `require_parameters: true` and `data_collection: "deny"`, the chosen models remain routable. A 404 or 503 here is a finding, not a failure to hide.
5. The conservative input bound (UTF-8 bytes plus 16 tokens of framing per message plus 16) is at or above the provider's prompt token count. This holds for byte-level BPE vocabularies. A violation would show as a held attempt with `cost_exceeds_reservation`, never as silent overspend.

## Adapter contract (extensible)

`LlmTargetSpec` is versioned (`adapter: llm-gateway`, `adapter_version: 1`) and names a `provider`. The provider-specific parts are the request body builder, `parse_completion`, the status classification and the routing block. Everything else is shared: the T05 egress layer (exact approved endpoint, DNS pinning, SNI, no redirects, size caps), the prompt snapshot, the price snapshot, the worker lease and fencing, the budget ledger and the evaluators. A second provider needs a new `Literal` for `provider`, its own parser and status table and a new row in this document. None is added now. LiteLLM and a direct vendor SDK remain alternatives. A routing library would hide the returned-model and cost evidence this project needs to record exactly.

## Recommendation

Use OpenRouter as the first adapter, because one documented contract covers several models and reports usage, returned model and optional cost. Keep the adapter thin and strict. The first live contact is a small, separately approved pilot ([plan](../testing/llm_pilot_plan.md)). Model choice, price snapshot and budget are the owner's decisions.
