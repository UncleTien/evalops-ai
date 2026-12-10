# T06 live inference pilot plan

**Status: EXECUTED on 2026-12-09 (stage 1 and stage 2), not accepted.** The owner approved each stage in writing. 12 requests were made and 72 micro-USD were recorded; results and open items are in the [live verification checklist](t06_live_verification_checklist.md). The text below is the plan as written before the run and is kept for reference. Any new live request needs a new approval. The provider and models are chosen. Live execution still needs the owner's written confirmation of the final dataset, the pricing snapshot, account readiness and the go decision for each stage. Nothing here is an authorization.

## Approved technical decisions (owner, T06.2)

Provider OpenRouter. Models `mistralai/mistral-nemo` and `openai/gpt-4o-mini`. No `:free` model. Proposed pilot budget USD 0.01. At most 12 inference requests (6 cases per model), no automatic retry.

## Purpose

Verify the real provider integration end to end: request contract, routing, returned model, usage, cost unit, error handling, the overrun-aware ledger, evidence and replay. It does **not** rank models. Six cases support no quality conclusion.

## Pricing refresh before stage 1 (2026-12-08T02:32Z)

One more unauthenticated `GET /api/v1/models`, no inference, no other request. Both slugs are still listed with no `expiration_date`. The prices, `max_tokens`, `temperature`, `seed` and `response_format` support are identical to the 2026-12-07 values below (the catalog grew from 464 to 469 models). Endpoint-level metadata was not fetched again. Rebuilt locally with the real code (no network): the estimate gives a reservation of 12 micro-USD per request for `mistral-nemo` (72 for six, USD 0.000072) and 87 per request for `gpt-4o-mini` (522 for six, USD 0.000522) at a cap of 5,000 micro-USD, both fully funded, and each request body carries `max_tokens` 64, `stream` false and exactly the routing block `allow_fallbacks: false`, `require_parameters: true`, `data_collection: deny` and `max_price` equal to the snapshot (0.029 and 0.03, or 0.15 and 0.6). No model fallback list is sent.

**Verification status, kept separate.** *Documented:* routing fields, `max_price` units, the cost field, billing of failures. *Fixture-verified:* our request body, parsing, settlement, ledger, checkpoint and resume against a loopback server written from the documented shapes. *Live-verified:* nothing. The price snapshot and the endpoint list are public metadata, not proof that a request will be routed or billed as expected.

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

## Cost plan (prices of 2026-12-07, re-confirmed 2026-12-08)

Worst case per request is `ceil(320 × p_in) + ceil(64 × p_out)` micro-USD, exactly the reservation the ledger holds. Expected cost assumes the six prompts count about 47, 45, 46, 44, 71 and 58 input tokens (characters divided by 4, plus framing), and 5 output tokens for QA and 22 for extraction, with each request rounded up to a micro-USD.

| | `mistral-nemo` | `gpt-4o-mini` | Both |
|---|---|---|---|
| Reservation per request | 12 micro-USD | 87 micro-USD | |
| Conservative worst case, 6 requests | USD 0.000072 | USD 0.000522 | USD 0.000594 |
| Expected, 6 requests (rough) | about USD 0.000019 | about USD 0.000089 | about USD 0.000108 |

**What bounds the spend, and what does not.** The 64-token output limit is enforced by the provider. The 320-token input limit is only a local estimate: the provider bills with each model's own tokenizer, and the six rendered prompts have a local bound between 192 and 303. The ledger refuses any request above the estimate and records any provider cost above a reservation as an overrun, then stops. **USD 0.01 is not a guaranteed provider spending limit.** It is a budget for our ledger. The only provider-side limits are the 64-token output cap, `max_price`, the 12-request count and whatever limit the OpenRouter account or key carries. The owner decides whether to set a credit limit on the key and how much credit to buy, and I have not verified OpenRouter's minimum purchase or any fee on credits.

Per-experiment cap proposed: USD 0.005 each, so the two together stay within USD 0.01. Both are far above their worst cases.

Factors that can make the cost differ: native tokenization and chat-template tokens, endpoint choice within `max_price`, a possible charge for prompt processing on a failed request, provider rounding of the reported cost, the unconfirmed credit-to-USD relation, and a price change before the run (the snapshot must be re-read on the day).

## Staged execution (persistent checkpoint, implemented and keyless-tested)

Each experiment is created with `execution.dispatch_limit: 1` and `concurrency: 1`. The first request is the only one the database allows. The job then **pauses** and stays paused through a worker restart, lease expiry or recovery. Nothing continues until an explicit, audited resume. See the [checkpoint design](../designs/dispatch-checkpoint.md).

**Stage 1 (up to 2 requests).** Create the two experiments (one per model), run each. Each sends exactly its first case (`p-qa-1`) and pauses. Review for each model: response contract and finish reason, the returned model against the requested one, the serving provider (if the response states it), usage against the local estimate, reported cost against computed cost and the reservation, the evaluator result, the ledger and the privacy evidence (no prompt, output or key in the report or traces). `GET /v1/experiments/{id}/checkpoint` lists blockers. A wrong answer is an evaluation result and does not block.

**Stage 2 (up to 10 more requests).** Only after your written approval, `POST /v1/experiments/{id}/checkpoint/resume` with `additional_dispatches: 5` and `expected_dispatched: 1` for each model, then run the worker. Each experiment then sends its five remaining cases and completes. The dataset, prompt, models, limits and manifests do not change between stages, and no duplicate experiment is created to get around the checkpoint.

**Totals.** At most 12 requests, no retry, concurrency 1, `max_tokens` 64, local input estimate limit 320, timeout 20 seconds.

Resume request (template, the key must be new and unique per resume):

```
POST /v1/experiments/<id>/checkpoint/resume    Idempotency-Key: <unique, 8+ chars>
{"actor": "<you>", "reason": "<why stage 1 is acceptable>", "additional_dispatches": 5,
 "expected_dispatched": 1, "confirm": "resume-checkpoint"}
```

Experiment request (template, one per model, `<dataset>` is the frozen dataset version id, prices as verified below):

```
{"name": "t06 pilot <model>", "dataset_version_id": "<dataset>",
 "metrics": ["normalized-exact-match", "schema-validity", "field-accuracy"],
 "prompt": <contents of tests/fixtures/t06_pilot_prompt.json>,
 "target": {"adapter": "llm-gateway", "adapter_version": "1", "provider": "openrouter", "model": "<slug>",
            "credential_alias": "OPENROUTER", "temperature": 0, "seed": 7,
            "pricing": {"version": "openrouter-2026-12-08", "source": "https://openrouter.ai/api/v1/models",
                        "verified_on": "2026-12-08", "input_usd_per_million_tokens": "<in>",
                        "output_usd_per_million_tokens": "<out>"}},
 "execution": {"repeats": 1, "max_attempts": 1, "concurrency": 1, "max_input_tokens": 320, "max_output_tokens": 64,
               "attempt_timeout_ms": 20000, "lease_ttl_seconds": 60, "dispatch_limit": 1},
 "budget": {"cap_micro_usd": 5000}}
```

## Local rehearsal result (keyless, no provider)

[`tests/test_t06_pilot_rehearsal.py`](../../tests/test_t06_pilot_rehearsal.py) runs the whole plan against a loopback fixture with the real CLI and API: both experiments on one dataset, `dispatch_limit` 1, concurrency 1, one attempt per case, stage 1 pauses at one request per experiment (exit code 40), explicit resume, then the same request and key continue to six dispatches each and twelve in total. It checks every request body and routing block against values written in the test, the reservation (12 and 87 micro-USD), the spend recomputed with Decimal from the price snapshot, the returned model and serving provider fields, evaluation results, ledger invariants, a compatible comparison between the two models, credential and prompt absence from every table and trace, local-only telemetry, and that a seventh attempt is refused by the database. A model-mismatch issue in the first experiment keeps it paused and blocks resume while the second experiment does not exist. The script also shows that two queued experiments are independent (a worker on the global queue gives the second its first request without any review of the first), so **the plan creates the second experiment only after the first one's stage 1 is reviewed, and runs each experiment by its own `experiment run` command, which claims only that experiment.** None of this is live evidence.

## Stop conditions

The pilot stays paused or stops, and I do not change the model, relax privacy or raise a budget to continue, if any of these appears: a reservation overrun, a budget breach, an unknown financial liability, an unexpected provider response, a returned model that is not the requested model or a dated snapshot of it, a routing policy violation, a privacy concern, missing usage or cost evidence, or an unexpected operational failure. The resume itself is refused automatically for a recorded overrun, an unreconciled hold, an unreconciled operational failure, a model mismatch or missing response evidence. A model answering a case wrongly is an evaluation result. It is distinct from a provider contract failure (an error class, a missing field, a malformed or truncated response) and does not stop the pilot.

## Expected evidence

Per attempt: requested and returned model, finish reason, generation id, token usage, reported and computed cost, difference, wall latency, error class. Per run: liability, spend by provenance, overrun and breach state, holds, error rate, tokens, cost per evaluated case, evaluation results, gate replay. A manual balance check before and after confirms the cost unit and explains every hold.

## Environment configuration

Re-checked on 2026-12-08 by presence and format only (no value displayed or read into the report): the approved endpoint line is exactly the OpenRouter chat completions URL, the key line is present and has the expected shape, the loopback flag is unset, and **the models line still contains the two angle-bracket placeholders** (so it is not the two selected slugs). I did not edit `.env`. Required content:

```
EVALOPS_LLM_APPROVED_ENDPOINTS=https://openrouter.ai/api/v1/chat/completions
EVALOPS_LLM_APPROVED_MODELS=mistralai/mistral-nemo,openai/gpt-4o-mini
EVALOPS_LLM_API_KEY_OPENROUTER=<keep your existing key>
```

Leave `EVALOPS_LLM_ALLOW_LOOPBACK` unset. The credential alias in the target profile is `OPENROUTER`. A value containing `<` or `>` makes the shell fail when sourcing `.env`.

## Evidence to record

Use the [live verification checklist](t06_live_verification_checklist.md). It lists, per item, where to read the value and when to stop.

## Steps after you approve

1. `POST /v1/llm-targets/validate` for each model. It sends no HTTP request to the provider but does resolve the provider's DNS name, so it needs your approval like any other egress.
2. Import and freeze the reviewed dataset (an owner-approved action).
3. `POST /v1/experiments/estimate` and compare with the approved budget and snapshot.
4. Create both experiments with `dispatch_limit` 1, run stage 1, review, then resume for stage 2 only after your written approval.
5. Reconcile every hold by hand and record results and the balance check in the [acceptance evidence](acceptance_criteria.md). Stop on any condition listed above.

## Budget approval (added with the workspace)

The server refuses a real-provider run without a matching budget approval. Before stage 1, create one approval per experiment for the exact request (it binds data, prompt, target, limits, price snapshot and cap, is single use and expires), then put its id in `budget.approval_id`. If it expires while paused, resume with a renewed approval for the same configuration.
