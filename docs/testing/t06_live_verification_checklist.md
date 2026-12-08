# T06 live provider verification checklist

**Status: NOT_RUN.** This is the evidence the owner needs before accepting T06. Nothing in it is verified against the real provider. Fixture results prove only that our code handles the documented shapes. A box is ticked only from a recorded live observation, with its source (report field, ledger row or account page) written next to it.

Run order: stage 1 for each model (one request each), review this checklist, then stage 2 only on written approval. Stop and keep the experiment paused at the first unchecked "stop if" item.

| # | Evidence | Where to read it | Pass condition | Stop if | Live result |
|---|---|---|---|---|---|
| 1 | Request count | provider request log in the report (`attempts_sent`), `GET /checkpoint` `dispatched` | Stage 1: 1 per model. Total at most 12. No retry | More than allowed, or an attempt count above 1 for a case | |
| 2 | Requested and returned model | attempt `response_meta.requested_model`, `returned_model` | Returned model equals the request or a dated snapshot of it | Different model, or no returned model | |
| 3 | Serving provider identity | `response_meta.serving_provider` and `provider_identity` | `reported` with a plausible provider. `unavailable` is recorded as a limitation, not guessed | A provider that violates the routing policy | |
| 4 | Routing configuration actually honored | request body (fixture shows what we send), response provider, any routing error | One endpoint within `max_price`, no fallback, `data_collection: deny` accepted | An error that says no endpoint satisfies the policy (then stop, do not relax it), or a provider that looks unrelated to the request | |
| 5 | Usage evidence | attempt `usage` (`prompt_tokens`, `completion_tokens`) | Both present as integers. Prompt tokens compared with the local estimate and the reservation | Usage missing, or prompt tokens above the local bound by a large factor | |
| 6 | Cost evidence | `response_meta.cost` (`reported_micro`, `computed_micro`, `difference_micro`) | A reported cost is present. Its unit matches the account page (credit equals USD). Difference from the computed value is small and explained | Cost missing, a unit mismatch, or a cost above the reservation (overrun) | |
| 7 | Billing unit and balance | OpenRouter account balance before and after (written by the owner) | The balance change equals the ledger spend to within rounding | An unexplained charge or a larger change than the ledger shows | |
| 8 | Error behavior | any non-2xx status, `error_class`, hold in the ledger | None expected. If one occurs: typed, held, reconciled by hand with the account evidence, and whether it was billed is recorded | Any unexpected operational failure | |
| 9 | Evaluation result | per-case `evaluation` | Scored by the existing evaluators. A wrong answer is a result, not a failure. Formatting misses (a period, Markdown) are recorded as such | Truncation, empty output, content filter, or a malformed response | |
| 10 | Financial ledger | report `budget`, `GET /budget` events | `reserved` 0, `held` 0, `overrun` 0, `budget_breach` false, ledger consistent, spend equals the sum of attempt costs | Any overrun, breach or unreconciled hold | |
| 11 | Checkpoint state | `GET /checkpoint` | Stage 1: `PAUSED`, allowance 1, blockers empty. After approval and resume: allowance 6, six dispatches, `COMPLETED` | A blocker, or a state other than expected | |
| 12 | Privacy and credential isolation | report, traces and logs searched for the key and for the prompts | No key, no prompt or output text in telemetry, nothing exported to Langfuse | Any hit | |
| 13 | Gate and replay | optional fixture baseline and comparison between the two models | Compatible, `release_eligible` false, identical replay | A digest mismatch | |

Items 2 to 8 are the provider behaviors that are only documented today: the credit-to-USD relation, whether failures are billed, the effect of `max_price` and `data_collection: deny`, the token counting basis (native tokenizer) and whether the serving provider is reported. They stay unverified until the boxes above are filled from the live run.

Acceptance still needs the owner's written decision. This checklist does not accept T06.

## Note after the workspace was added

A non-loopback model run now also needs an owner **budget approval** inside the application (`POST /v1/budget-approvals`, or *Approve this budget* in the workspace) for exactly the pilot configuration, including `dispatch_limit`. Create it after the dataset is frozen. The `experiment run` request then carries `budget.approval_id`.
