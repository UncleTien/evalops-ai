# T06 live provider verification checklist

**Status: NOT_RUN.** This is the evidence the owner needs before accepting T06. Nothing in it is verified against the real provider. Fixture results prove only that our code handles the documented shapes. A box is ticked only from a recorded live observation, with its source (report field, ledger row or account page) written next to it.

Run order: stage 1 for each model (one request each), review this checklist, then stage 2 only on written approval. Stop and keep the experiment paused at the first unchecked "stop if" item.

| # | Evidence | Where to read it | Pass condition | Stop if | Live result |
|---|---|---|---|---|---|
| 1 | Request count | provider request log in the report (`attempts_sent`), `GET /checkpoint` `dispatched` | Stage 1: 1 per model. Total at most 12. No retry | More than allowed, or an attempt count above 1 for a case | Met. 6 attempts per model (12 total), 1 per case, no retry. Stage 1 sent 1 per model, stage 2 sent 5 per model after written approval. |
| 2 | Requested and returned model | attempt `response_meta.requested_model`, `returned_model` | Returned model equals the request or a dated snapshot of it | Different model, or no returned model | Met. Returned model equals the requested model for 12 of 12 attempts (`mistralai/mistral-nemo`, `openai/gpt-4o-mini`), no dated snapshot suffix. |
| 3 | Serving provider identity | `response_meta.serving_provider` and `provider_identity` | `reported` with a plausible provider. `unavailable` is recorded as a limitation, not guessed | A provider that violates the routing policy | gpt-4o-mini: `reported` (OpenAI). mistral-nemo: `unavailable` for 6 of 6, recorded as a limitation, not guessed. |
| 4 | Routing configuration actually honored | request body (fixture shows what we send), response provider, any routing error | One endpoint within `max_price`, no fallback, `data_collection: deny` accepted | An error that says no endpoint satisfies the policy (then stop, do not relax it), or a provider that looks unrelated to the request | Met for what is observable. Request carried `allow_fallbacks: false`, `data_collection: deny`, `require_parameters: true` and `max_price` equal to the snapshot. No routing error. The serving provider of mistral-nemo cannot be checked. |
| 5 | Usage evidence | attempt `usage` (`prompt_tokens`, `completion_tokens`) | Both present as integers. Prompt tokens compared with the local estimate and the reservation | Usage missing, or prompt tokens above the local bound by a large factor | Met. Usage reported as integers for 12 of 12 (mistral-nemo 267 in / 37 out, gpt-4o-mini 300 in / 26 out). Not compared one by one with the local estimate beyond the reservation never being exceeded. |
| 6 | Cost evidence | `response_meta.cost` (`reported_micro`, `computed_micro`, `difference_micro`) | A reported cost is present. Its unit matches the account page (credit equals USD). Difference from the computed value is small and explained | Cost missing, a unit mismatch, or a cost above the reservation (overrun) | Met with a note. Reported cost present for 12 of 12 and below the reservation. Reported minus computed differs by 1 to 2 micro-USD in 6 of 6 mistral-nemo attempts and 2 of 6 gpt-4o-mini attempts (rounding, flagged `cost_mismatch`). |
| 7 | Billing unit and balance | OpenRouter account balance before and after (written by the owner) | The balance change equals the ledger spend to within rounding | An unexplained charge or a larger change than the ledger shows | NOT matched. Balance fell from 5.244221182 to 5.244203313 USD (0.000017869) while the ledger recorded 72 micro-USD (0.000072). Re-read after a pause with the same value. Cause unknown (rounding or delayed account accounting). Recorded as unexplained, not resolved. |
| 8 | Error behavior | any non-2xx status, `error_class`, hold in the ledger | None expected. If one occurs: typed, held, reconciled by hand with the account evidence, and whether it was billed is recorded | Any unexpected operational failure | None occurred. No non-2xx status, no error class, no hold. |
| 9 | Evaluation result | per-case `evaluation` | Scored by the existing evaluators. A wrong answer is a result, not a failure. Formatting misses (a period, Markdown) are recorded as such | Truncation, empty output, content filter, or a malformed response | Met. All applicable metrics PASS for both models (2 extraction and 4 QA cases each). No truncation, empty output or malformed response. Descriptive only, not a ranking. |
| 10 | Financial ledger | report `budget`, `GET /budget` events | `reserved` 0, `held` 0, `overrun` 0, `budget_breach` false, ledger consistent, spend equals the sum of attempt costs | Any overrun, breach or unreconciled hold | Met. `reserved` 0, `held` 0, `overrun` 0, `budget_breach` false, ledger consistent. Spend 8 and 64 micro-USD, equal to the sum of attempt costs. |
| 11 | Checkpoint state | `GET /checkpoint` | Stage 1: `PAUSED`, allowance 1, blockers empty. After approval and resume: allowance 6, six dispatches, `COMPLETED` | A blocker, or a state other than expected | Met. Stage 1: PAUSED, allowance 1, no blockers. After resume: allowance 6, 6 dispatched, COMPLETED, 1 resume each. |
| 12 | Privacy and credential isolation | report, traces and logs searched for the key and for the prompts | No key, no prompt or output text in telemetry, nothing exported to Langfuse | Any hit | Met in the pilot database. The key appears 0 times in a full dump of the pilot database and 0 times in the API logs. 0 observations contain case text. 0 telemetry exports. Nothing was sent to Langfuse. Chat output and CLI output were not searched byte by byte. |
| 13 | Gate and replay | optional fixture baseline and comparison between the two models | Compatible, `release_eligible` false, identical replay | A digest mismatch | Not run. The optional fixture baseline and comparison were not created. |

Items 2 to 8 are the provider behaviors that are only documented today: the credit-to-USD relation, whether failures are billed, the effect of `max_price` and `data_collection: deny`, the token counting basis (native tokenizer) and whether the serving provider is reported. They stay unverified until the boxes above are filled from the live run.

Acceptance still needs the owner's written decision. This checklist does not accept T06.

## Note after the workspace was added

A non-loopback model run now also needs an owner **budget approval** inside the application (`POST /v1/budget-approvals`, or *Approve this budget* in the workspace) for exactly the pilot configuration, including `dispatch_limit`. Create it after the dataset is frozen. The `experiment run` request then carries `budget.approval_id`.


## Live result, 2026-12-09

Owner-approved pilot, run against a separate disposable database (PostgreSQL 16.15 container `evalops-pilot-pg`, migration head `0015_t08_judge_config`), not the development database. Provider OpenRouter. Pricing snapshot `openrouter-2026-12-09`, read from the public models list the same day (mistral-nemo 0.029 in / 0.03 out, gpt-4o-mini 0.15 / 0.60 USD per million tokens). Dataset: the six synthetic cases of `tests/fixtures/t06_pilot_cases.json`. Prompt `pilot-qa` v1, checksum `394686905063bbf0616ccd8cc611777a469ba72c21da7688af443365ff62d22c`. Cap 5000 micro-USD per experiment, single-use budget approval per experiment.

| Experiment | Stage 1 | Stage 2 (after written approval) | Spend | Largest attempt vs reservation |
|---|---|---|---|---|
| mistral-nemo | 1 request, PAUSED | 5 requests, COMPLETED | 8 micro-USD | 2 / 12 |
| gpt-4o-mini | 1 request, PAUSED | 5 requests, COMPLETED | 64 micro-USD | 17 / 87 |

Total 12 requests, 72 micro-USD recorded, against a worst case of about 594. Model B was created only after model A's first request had been reviewed. Account balance before stage 1: 5.244221182 USD. After stage 2: 5.244203313 USD.

### Budget approval IDs of the pilot

The task 12 requirement asks for the actual approval IDs to appear in the evidence. Each experiment ran under one single-use budget approval created for its exact request (cap 5000 micro-USD, 6 dispatches).

| Experiment | Model | Budget approval ID |
|---|---|---|
| mistral-nemo | `mistralai/mistral-nemo` | `b1ba4375-c156-4ffc-83d4-c5537604c3b2` |
| gpt-4o-mini | `openai/gpt-4o-mini` | `9fd5f8b3-0cca-4a3b-9301-410b9660f106` |

**Sources.** The output of the approval requests during the run on 2026-12-09, and the request files that were passed to the command line run (`budget.approval_id`), which agree with it and show which model each ID belongs to. The request files sit in a temporary working folder, so they are not durable evidence. The IDs identify records in that disposable database only.

**Checked against the database (2026-12-10, read only).** With the owner's permission the pilot container was started for this check only, with every session set to read-only (`default_transaction_read_only = on`) and only SELECT statements run, then stopped again. Findings: both IDs exist in `budget_approval` (scope `experiment`, cap 5000 micro-USD, at most 6 requests, actor `owner`, created 2026-12-09 05:01:51 and 05:02:11 UTC, valid for two hours); each is linked to exactly one experiment in `experiment_approval`, and the unique constraint `uq_approval_single_use` makes a second use impossible; the manifest of each experiment records the same `approval_id` and `dispatch_limit` 1; the manifests and the 12 attempts name the same models (`mistralai/mistral-nemo` for `b1ba4375-…`, `openai/gpt-4o-mini` for `9fd5f8b3-…`), and requested equals returned model in 12 of 12; there is no revocation record; the two experiments hold 6 settled attempts each (8 and 64 micro-USD). **What this does not show.** The database proves that the approvals exist and are bound to these experiments. It does not prove who approved them: the actor `owner` is assigned from the access token, and the owner's decision to run the pilot was given in the conversation, outside the application. The choice of the provider, models, dataset and stages was the owner's written approval in the conversation, which is not an application record.

**Open items.** The balance change does not match the ledger (item 7). The serving provider of mistral-nemo is not reported (item 3). Item 13 was not run. The evidence is descriptive for 6 synthetic cases and says nothing about model quality. **This does not accept T06.** T06 stays BLOCKED until the owner records a written decision.
