# T06 live inference pilot plan

**Status: PREPARED, NOT EXECUTED.** No inference request has been made. Authorized inference budget today: USD 0. The owner selected the provider and models, but live execution still needs the owner's confirmation of the final dataset, the pricing snapshot, account readiness and the go decision. Nothing here is an authorization.

## Approved technical decisions (owner, T06.2)

Provider OpenRouter. Models `mistralai/mistral-nemo` and `openai/gpt-4o-mini`. No `:free` model. Proposed pilot budget USD 0.01. At most 12 inference requests (6 cases per model), no automatic retry.

## Purpose

Verify the real provider integration end to end: request contract, routing, returned model, usage, cost unit, error handling, the overrun-aware ledger, evidence and replay. It does **not** rank models. Six cases support no quality conclusion.

## Metadata verification (public GET only, 2026-12-07T10:17Z)

Three unauthenticated GET requests, no inference: `GET /api/v1/models`, `GET /api/v1/models/mistralai/mistral-nemo/endpoints` and `GET /api/v1/models/openai/gpt-4o-mini/endpoints`. Evidence: [reduced JSON](../research/data/openrouter_candidates_2026-12-07.json). Both slugs are listed, have no `expiration_date`, and the catalog prices equal those of the previous check.

| | `mistralai/mistral-nemo` | `openai/gpt-4o-mini` |
|---|---|---|
| Family | Mistral, open weight | OpenAI GPT, proprietary |
| Catalog price per million tokens, input / output | USD 0.029 / 0.03 | USD 0.15 / 0.60 |
| Endpoints (provider, quantization, input / output USD per million) | Io Net fp8 0.0175 / 0.0228 · DeepInfra fp8 flex 0.0232 / 0.024 · DeepInfra fp8 0.029 / 0.03 · Parasail fp8 0.03 / 0.03 · NextBit int4 0.03 / 0.03 | Azure 0.15 / 0.60 · OpenAI 0.15 / 0.60 |
| Endpoints that satisfy `max_price` of the catalog price | Io Net, DeepInfra flex, DeepInfra (3 of 5). Parasail and NextBit are priced above 0.029 input and are excluded | Both |
| Endpoints that list `max_tokens`, `temperature`, `seed` (what we send, so what `require_parameters: true` requires) | All five | **OpenAI only.** The Azure endpoint lists `max_completion_tokens` instead of `max_tokens`, so it is excluded |
| `response_format` / `structured_outputs` | Not used by the pilot (plain text). Io Net does not list `response_format` | Not used by the pilot |
| Extra pricing dimensions in the metadata | Cache-read prices on some endpoints, none are used by a request without caching | `input_cache_read` only |
| Tokenizer (catalog) | Mistral | GPT |

Findings and what they mean:

1. **Both models can be routed** with no fallback and `require_parameters: true`, because at least one endpoint satisfies every parameter we send and the price limit.
2. **Data collection `deny` cannot be verified from public metadata.** The endpoint objects carry no data-policy field. Whether `deny` leaves an endpoint depends on the provider policies and the account privacy setting. If none remains, the request fails and the pilot stops. This is the main open risk for `openai/gpt-4o-mini`.
3. **`max_price` semantics are documented, not live-verified**: a maximum price in USD per million tokens, applied to the endpoint that serves the request. With the catalog price as the limit, `mistral-nemo` excludes two of five endpoints. If the unit were misread the request would fail rather than overspend, and that outcome would stop the pilot.
4. **Fixed routing never selects a model fallback.** The adapter sends no `models` array, `allow_fallbacks: false`, and no `order` or `only`, so within the allowed endpoints OpenRouter still picks among them. The returned `model` and the generation id are recorded, but the serving provider name is not stored (a documented follow-up).
5. No additional fee or pricing dimension applies to a text request without caching, tools or web search.

If either model were unavailable I would report it and propose a replacement. None was needed. I have not substituted any model.

## Scope

| Item | Value |
|---|---|
| Dataset | [Six synthetic cases](t06_pilot_dataset_review.md), including the wording fix for p-ext-1. Status NOT_REVIEWED. Not EvalBench. |
| Prompt | [`pilot-qa` version 1](../../tests/fixtures/t06_pilot_prompt.json), checksum `394686905063bbf0616ccd8cc611777a469ba72c21da7688af443365ff62d22c`. |
| Metrics | `normalized-exact-match` (QA), `schema-validity` and `field-accuracy` (extraction). Evaluator unchanged. |
| Requests | 6 per model, one attempt each, at most 12. No retry. |
| Limits | `max_output_tokens` 64 (sent as `max_tokens`, a provider limit). Timeout 20 s. `temperature` 0, `seed` 7. `max_input_tokens` 320 is a **local estimate** limit, not a provider limit. |
| Routing | `allow_fallbacks: false`, `require_parameters: true`, `data_collection: deny`, `max_price` equal to the snapshot price. |
| Not requested | No `GET /api/v1/generation`, no streaming, tools, plugins or fallbacks. |

## Cost plan (prices of 2026-12-07)

Worst case per request is `ceil(320 × p_in) + ceil(64 × p_out)` micro-USD, exactly the reservation the ledger holds. Expected cost assumes the six prompts count about 47, 45, 46, 44, 71 and 58 input tokens (characters divided by 4, plus framing), and 5 output tokens for QA and 22 for extraction, with each request rounded up to a micro-USD.

| | `mistral-nemo` | `gpt-4o-mini` | Both |
|---|---|---|---|
| Reservation per request | 12 micro-USD | 87 micro-USD | |
| Conservative worst case, 6 requests | USD 0.000072 | USD 0.000522 | USD 0.000594 |
| Expected, 6 requests (rough) | about USD 0.000019 | about USD 0.000089 | about USD 0.000108 |

**What bounds the spend, and what does not.** The 64-token output limit is enforced by the provider. The 320-token input limit is only a local estimate: the provider bills with each model's own tokenizer, and the six rendered prompts have a local bound between 192 and 303. The ledger refuses any request above the estimate and records any provider cost above a reservation as an overrun, then stops. **USD 0.01 is not a guaranteed provider spending limit.** It is a budget for our ledger. The only provider-side limits are the 64-token output cap, `max_price`, the 12-request count and whatever limit the OpenRouter account or key carries. The owner decides whether to set a credit limit on the key and how much credit to buy, and I have not verified OpenRouter's minimum purchase or any fee on credits.

Per-experiment cap proposed: USD 0.005 each, so the two together stay within USD 0.01. Both are far above their worst cases.

Factors that can make the cost differ: native tokenization and chat-template tokens, endpoint choice within `max_price`, a possible charge for prompt processing on a failed request, provider rounding of the reported cost, the unconfirmed credit-to-USD relation, and a price change before the run (the snapshot must be re-read on the day).

## Staged execution

Stage 1 per model: send only the first request and inspect it before continuing. Check the returned `model`, finish reason, token counts against the local estimate, reported cost against the computed cost and the reservation, the response and error shapes, and that no secret or prompt appears in the report or traces. Stage 2: the remaining five cases of that model. Then the second model the same way. The total stays at 12 requests.

The current worker has no built-in checkpoint. Until one exists, the supported control is manual: run one model at a time and cancel the experiment through `POST /v1/experiments/{id}/cancel` after the first attempt appears. A cancel does not stop a request that was already admitted. A built-in "stop after N dispatches" worker option would make this reliable. It is **not implemented** and needs the owner's decision.

Dispatch stops for any of these: a recorded overrun, a routing mismatch (returned model differs from the requested one in a way the owner did not expect), a privacy concern, an unexpected error class, a cost above the estimate by more than the owner accepts, or an incompatible response.

## Expected evidence

Per attempt: requested and returned model, finish reason, generation id, token usage, reported and computed cost, difference, wall latency, error class. Per run: liability, spend by provenance, overrun and breach state, holds, error rate, tokens, cost per evaluated case, evaluation results, gate replay. A manual balance check before and after confirms the cost unit and explains every hold.

## Environment configuration

Checked by presence and format only (no value displayed). Result today: the approved endpoint line is correct, the key line is present and well formed, the models line still holds the two placeholders, and the loopback flag is unset. Required content:

```
EVALOPS_LLM_APPROVED_ENDPOINTS=https://openrouter.ai/api/v1/chat/completions
EVALOPS_LLM_APPROVED_MODELS=mistralai/mistral-nemo,openai/gpt-4o-mini
EVALOPS_LLM_API_KEY_OPENROUTER=<keep your existing key>
```

Leave `EVALOPS_LLM_ALLOW_LOOPBACK` unset. The credential alias in the target profile is `OPENROUTER`. A value containing `<` or `>` makes the shell fail when sourcing `.env`.

## Steps after you approve

1. `POST /v1/llm-targets/validate` for each model (no provider traffic).
2. Import and freeze the reviewed dataset (an owner-approved action).
3. `POST /v1/experiments/estimate` and compare with the approved budget and snapshot.
4. Stage 1 then stage 2 for the first model, review, then the second model.
5. Reconcile every hold by hand and record results and the balance check in the [acceptance evidence](acceptance_criteria.md). Stop on any condition listed above.
