# T06 live inference pilot plan

**Status: PREPARED, NOT EXECUTED.** No live request has been made. No live request is allowed until the owner approves the provider, two models, the dataset review, the financial semantics and the budget below. Authorized inference budget today: USD 0. Nothing here is an authorization.

## Purpose

Verify the real provider integration end to end: request contract, returned model, usage, cost unit, error handling, ledger settlement, evidence and replay. The pilot does **not** rank models. Six cases support no quality conclusion and the report states that.

## Scope proposed for approval

| Item | Proposal |
|---|---|
| Provider | OpenRouter chat completions, one adapter. |
| Models | The owner picks two of the three candidates below. |
| Dataset | [Six synthetic cases](t06_pilot_dataset_review.md), status NOT_REVIEWED. Not EvalBench. |
| Prompt | `pilot-qa` version 1, system "Answer with the shortest correct answer only. No explanation.", template `{input}`. |
| Metrics | `normalized-exact-match` (QA), `schema-validity`, `field-accuracy` (extraction). |
| Requests | 6 per model, one attempt each, no retry. At most 12 inference requests. |
| Limits | `max_output_tokens` 64 (sent to the provider as `max_tokens`), timeout 20 s, `temperature` 0, `seed` 7 (recorded, no determinism claim). `max_input_tokens` 320 is a **local** check only (see below). |
| Routing | `allow_fallbacks: false`, `require_parameters: true`, `data_collection: deny` and `max_price` equal to the price snapshot. |
| Not requested | No `GET /api/v1/generation`, no endpoint listing, no model fallbacks, no streaming, no tools. |

## Candidate models (public catalog, `GET /api/v1/models`, verified 2026-12-07)

Source for every price: <https://openrouter.ai/api/v1/models>, the public catalog read with no key. The slug, price and supported parameters are copied from it. All three are non-reasoning text models, not `:free`, with no `expiration_date` and no conditional price overrides listed. All list `max_tokens`, `temperature`, `seed`, `response_format` and `structured_outputs` as supported, so `require_parameters` can be satisfied at the model level. Endpoint-level support and whether `data_collection: deny` leaves an endpoint available are **not verified** (the docs say support is per endpoint).

| | A | B | C |
|---|---|---|---|
| Exact slug | `mistralai/mistral-nemo` | `meta-llama/llama-3.1-8b-instruct` | `openai/gpt-4o-mini` |
| Family | Mistral (open weight) | Meta Llama 3 (open weight) | OpenAI GPT (proprietary) |
| Input USD per million tokens | 0.029 | 0.05 | 0.15 |
| Output USD per million tokens | 0.03 | 0.08 | 0.60 |
| Context | 131,072 | 131,072 | 128,000 |
| Tokenizer (catalog) | Mistral | Llama3 | GPT |
| JSON output | `response_format`, `structured_outputs` | same | same |
| Known limitations | Several hosts at different prices, so `max_price` may exclude some. Catalog default temperature 0.3, overridden to 0. | Small 8B model, expect formatting slips. Several hosts. | Moderated (`content_filter` possible). Whether `deny` leaves an endpoint is unknown. Highest price of the three. |
| Worst case, 6 cases | USD 0.000072 | USD 0.000132 | USD 0.000522 |
| Expected, 6 cases (rough) | about USD 0.00002 | about USD 0.00002 | about USD 0.00009 |

Alternates seen in the same catalog: `google/gemma-3-4b-it` (Google, 0.05 / 0.10) and `qwen/qwen3-30b-a3b-instruct-2507` (Alibaba, 0.10 / 0.30). I have not chosen any model.

## Cost method and bounds

Worst case per attempt is `ceil(320 × p_in) + ceil(64 × p_out)` in micro-USD using the price in micro-USD per million tokens, exactly what `POST /v1/experiments/estimate` reports. For the three candidates that is 12, 22 and 87 micro-USD, so six cases cost at most 72, 132 and 522 micro-USD. Any two of them total at most 654 micro-USD, which is **USD 0.000654**. The expected figure assumes about 44 input tokens (characters divided by 4 plus framing) and about 6 output tokens for QA and 22 for extraction per case, with each request rounded up. It is a rough estimate, not a measurement.

**Proposed maximum total budget: USD 0.05 as you proposed, which is about 76 times the worst case of any pair. I recommend a lower hard cap of USD 0.01 (still over 15 times the worst case), because the real exposure of the pilot is the provider account's own minimum, not our inference cost.** I have not verified OpenRouter's minimum credit purchase or any fee on credits. That is your decision and is outside this repository's ledger. Either figure is only a proposal.

Factors that could make the real cost differ:

1. Native tokenization and chat-template tokens add a few tokens per request, and the provider's count may exceed our local bound. A larger cost is held, flagged and stops further dispatch.
2. Several hosts serve the same model at different prices. `max_price` caps this at the snapshot.
3. Failed or empty responses may still be charged for prompt processing. The ledger holds them at the full reservation until you reconcile them.
4. A model that emits hidden reasoning would bill it as output. The candidates are non-reasoning.
5. Provider cost rounding, the unconfirmed credit-to-USD relation and any per-request fee not shown in the catalog.
6. The catalog price can change before the run. The snapshot must be re-read on the day of the run.

## What the input limit really enforces

`max_input_tokens` is **not** a provider parameter and the provider will not reject a long prompt on our behalf. The gateway refuses to send a request whose local bound (UTF-8 bytes plus 16 per message plus 16) exceeds the limit, and that bound is only a heuristic because billing uses each model's own tokenizer. The six pilot prompts have a bound between 165 and 221, all under 320. The provider's `max_tokens` (64) is the only limit the provider itself applies. The pilot compares reported prompt tokens with the bound to learn how far apart they are.

## Expected evidence

Per attempt: requested and returned model, finish reason, generation id, token usage, reported cost, computed cost and their difference, wall latency and error class. Per run: spend by provenance, holds, operational error rate, tokens, cost per evaluated case and evaluation results. A manual balance check before and after the run confirms the cost unit and any unexplained hold. Traces stay in PostgreSQL.

## Environment variables

```
EVALOPS_LLM_APPROVED_ENDPOINTS=https://openrouter.ai/api/v1/chat/completions
EVALOPS_LLM_APPROVED_MODELS=<exact slug 1>,<exact slug 2>
EVALOPS_LLM_API_KEY_OPENROUTER=<key>
```

`EVALOPS_LLM_ALLOW_LOOPBACK` stays unset. Replace the angle-bracket placeholders with the real values and do not paste the key in chat. A value containing `<` or `>` makes the shell fail to source `.env`.

## Execution steps after approval

1. `POST /v1/llm-targets/validate` for each model. No provider traffic.
2. Import and freeze the reviewed dataset after your approval.
3. `POST /v1/experiments/estimate`, confirm the worst case is within the approved budget and the price snapshot is the one you approved.
4. Run one model, read the report and the ledger, then run the next.
5. Reconcile every hold by hand and record the results and the balance check in the [acceptance evidence](acceptance_criteria.md). Stop on any unexpected spend, authentication failure or error class outside this plan.
