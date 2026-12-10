# T06 billing reconciliation checklist (owner)

This page is for the owner. It lists how to compare the OpenRouter account with the T06 pilot ledger. It makes no provider request and records no result. The open finding it addresses is item 7 of the [live verification checklist](t06_live_verification_checklist.md). Nothing here accepts T06.

## What is being compared

| Source | Value |
|---|---|
| Account balance before stage 1 | 5.244221182 USD |
| Account balance after stage 2 | 5.244203313 USD |
| Balance decrease | 0.000017869 USD (17.869 micro-USD) |
| Internal ledger, 12 requests | 0.000072 USD (72 micro-USD) |
| Ledger by model | mistral-nemo 8 micro-USD, gpt-4o-mini 64 micro-USD (6 requests each) |

The balance fell about four times less than the ledger. The ledger uses the cost the provider reported in each response, so the provider's own response reports more than the balance decrease. The cause is unknown. Do not read the ledger as confirmed by provider billing.

## Before starting

- [ ] Make no request through the OpenRouter account while reading, so the balance stays still.
- [ ] Do not paste an API key into chat or into a file. Only the key name shown on the page is needed.

## Step 1. Read the current balance

- [ ] Open the Credits page. Record the balance, the unit shown, the number of decimals shown and the **time of reading**.
- [ ] Subtract it from 5.244203313 USD. A lower balance means spending after the pilot (see step 4).

## Step 2. Read each request on the Activity page

- [ ] Filter the dates 2026-12-09 and 2026-12-10 and the key used for the pilot.
- [ ] Exactly **12 requests** should appear: 6 for `mistralai/mistral-nemo` and 6 for `openai/gpt-4o-mini`. Record any missing or extra request.
- [ ] For each request record the time, model, serving provider, input and output tokens and the **cost shown**.
- [ ] Sum the cost by model and compare with 8 and 64 micro-USD.

## Step 3. Compare with the ledger request by request

- [ ] The assistant can export the reported and computed cost of every attempt from the pilot database. This needs the owner's permission to start the pilot container read-only (every session set to `default_transaction_read_only = on`, SELECT only), as for the approval ID check.
- [ ] Compare each request: time, tokens, cost.

## Step 4. Rule out causes outside the pilot

- [ ] Was the pilot key used for anything else? Were there other requests on the account in that period?
- [ ] When were the before and after balances written down? The page may update with a delay.
- [ ] How many decimals does the page show? Record the displayed precision.
- [ ] Was there a top-up, refund or credit in that period?

## Step 5. Reading the result

| What is found | What it means | Next step |
|---|---|---|
| Activity sums to about 72 micro-USD, the balance fell only 17.9 | The shown fees agree with the ledger, but the balance moves differently (rounding, delay, batching) | Record "unexplained, no charge above the ledger". Decision A1 can still rest on there being no overcharge |
| Activity sums to about 17.9 micro-USD | The cost reported in the responses is higher than the fee charged | Record that the REPORTED cost does not match billing, and update the evidence documents |
| A request is missing or extra | A request outside the pilot, or a recording error | Stop and report. Do not accept A1 before it is explained |
| The balance is far below 5.244203313 USD | Other spending | Reconcile by time before concluding |

## What to return to the assistant

The current balance with the time of reading, the 12 Activity rows (time, model, provider, tokens, cost) or the sum by model, and the answers of step 4. **Do not send an API key.**

The assistant then compares, records the result in item 7 of the live verification checklist and updates decisions A1 and A2 of the [owner decision pack](owner_decision_pack.md). It records only what has numbers behind it. Accepting T06 stays the owner's decision, recorded in the worklog.
