# T06 live inference pilot plan

**Status: PREPARED, NOT EXECUTED.** No provider account, key, credit or request exists. No live request is allowed until the owner approves the provider, models, dataset, price snapshot and maximum budget below. Authorized inference budget today: USD 0.

## Purpose

Verify the real provider integration end to end (request contract, returned model, usage, cost units, error handling, ledger settlement, evidence and replay). The pilot does **not** rank models. Six cases cannot support a quality conclusion and the report carries that statement.

## Proposed scope for approval

| Item | Proposal |
|---|---|
| Provider | OpenRouter, chat completions, one adapter. |
| Models | **Owner's choice.** Selection criteria: a non-reasoning text model (reasoning tokens count inside `max_tokens`), routable with `data_collection: deny` and `allow_fallbacks: false`, at least two models from different vendors if a comparison is wanted, and one inexpensive model is enough for the first contact. A `:free` model gives USD 0 cost but is limited to 20 requests per minute and a daily cap, which this plan stays under. |
| Price snapshot | The owner (or an approved read-only `GET /api/v1/models` call, counted as one extra request) supplies per-million-token USD prices with the source URL and verification date. No price is assumed here. |
| Dataset | [`tests/fixtures/t06_pilot_cases.json`](../../tests/fixtures/t06_pilot_cases.json): 6 hand-authored synthetic cases (4 QA, 2 extraction), no customer, BC55 or third-party data. It is not EvalBench and is not an official freeze. |
| Prompt | `pilot-qa` version 1: system "Answer with the shortest correct answer only. No explanation.", template `{input}`. |
| Metrics | `normalized-exact-match` (QA), `schema-validity`, `field-accuracy` (extraction). |
| Requests | 6 per model, one attempt each, 1 repeat. 12 for two models. No retry. |
| Limits | `max_input_tokens` 320, `max_output_tokens` 64, attempt timeout 20 s, `temperature` 0, `seed` fixed (recorded, not a determinism claim). |
| Extra requests | None. Optional: one `GET /api/v1/models` for prices and one `GET /api/v1/generation?id=` per model to cross-check cost, only if the owner approves it. |

## Cost bounds

Worst case per attempt is `ceil(320 × p_in / 1e6) + ceil(64 × p_out / 1e6)` in micro-USD with prices in micro-USD per million tokens, which the estimate endpoint reports exactly before anything runs. For one model: `6 × per_attempt`.

Illustration only (invented prices, not a quote): at USD 1 per million input tokens and USD 4 per million output tokens an attempt is at most 320 + 256 = 576 micro-USD, so one model is at most USD 0.003456 and two models USD 0.006912.

**Proposed maximum approved budget: USD 0.05 in total across the pilot**, with each experiment capped at its own worst case rounded up. The owner confirms or lowers this after supplying prices. Expected cost is far below the worst case because the answers are short. A reservation is held until usage is known, so the cap must cover at least one worst-case attempt plus the spend so far for every case to run. Otherwise remaining cases are blocked, not sent.

## Expected evidence

Per attempt: requested and returned model, finish reason, generation id, token usage, reported cost, computed cost and their difference, wall latency, error class. Per run: spend by provenance, held holds, operational error rate, tokens, cost per evaluated case, evaluation results from the existing scorers, trace evidence kept local, gate replay identical. A manual balance check before and after confirms the cost unit and the cost-free rejection assumptions in the [research note](../research/openrouter_evaluation.md#assumptions-the-pilot-must-confirm).

## Data and privacy policy

Synthetic prompts only. Traces stay in PostgreSQL and are not exported to Langfuse. The key lives only in the ignored `.env` as `EVALOPS_LLM_API_KEY_<ALIAS>`. Telemetry, reports and logs carry no prompt, output or key. Provider-side retention follows `data_collection: deny` and, if the owner wants it, `zdr: true`.

## Exact user actions

1. Choose provider confirmation (OpenRouter), the model slugs, and whether a `:free` model is acceptable.
2. Create the account and API key yourself. Do not paste the key in chat. Decide whether to buy credits (not required for `:free`).
3. Put these in the ignored `.env`:

```
EVALOPS_LLM_APPROVED_ENDPOINTS=https://openrouter.ai/api/v1/chat/completions
EVALOPS_LLM_APPROVED_MODELS=<slug1>,<slug2>
EVALOPS_LLM_API_KEY_OPENROUTER=<key>
```
4. Provide per-million-token prices, the source URL and the verification date for each model, or approve the one read-only price lookup.
5. Approve in writing: provider, model slugs, this dataset, the retry policy (none), request counts (6 per model) and the maximum budget.

## Execution steps after approval

1. `POST /v1/llm-targets/validate` for each model (no provider traffic).
2. Import and freeze the pilot dataset (freeze is an owner-approved action here).
3. `POST /v1/experiments/estimate` and confirm the worst case is within the approved budget.
4. Run one model, read the report, check the ledger, then run the next.
5. Record balance before and after, and the results, in the [acceptance evidence](acceptance_criteria.md). Stop on any unexpected spend, auth failure or error class not in this plan.
