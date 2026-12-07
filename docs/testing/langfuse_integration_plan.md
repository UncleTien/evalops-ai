# Controlled Langfuse integration plan (T04.1)

**Status: LIVE EXPORT AND READ-BACK VERIFIED.** The user approved the controlled T04.2 plan on 2026-12-07 ICT. The user confirmed Langfuse Cloud Japan (JP) as the approved region on 2026-12-07 ICT. Local preflight passed. The authenticated JP Usage & Billing UI showed Hobby Free and 0 of 50,000 units used before export. The authenticated project lookup confirmed the configured key pair belongs to the dedicated EvalOps AI project. Facts from [the research note](../research/langfuse_evaluation.md), checked again on 2026-12-07 against the Langfuse documentation (billable units, API limits, public API, OpenTelemetry endpoint).

## Scope and data policy

| Item | Value |
|---|---|
| Environment | Langfuse Cloud Hobby (free plan, no card), one dedicated EvalOps AI project. Created and owned by the user. |
| Exact destination | The sole user-approved origin for this run is `https://jp.cloud.langfuse.com`. Both `EVALOPS_LANGFUSE_BASE_URL` and `EVALOPS_TELEMETRY_APPROVED_DESTINATION` must match it exactly. [Langfuse Cloud Japan](https://langfuse.com/japan) |
| Project identity | The project id from the Langfuse URL (`/project/<id>`), set as `EVALOPS_LANGFUSE_PROJECT_ID`. Required, stored with every delivered observation and checked against the remote project on read-back. |
| Data | Synthetic fixture `tests/fixtures/t03_cases.json` only, scripted mock target, USD 0. Metadata only. No prompt, output, personal, customer, BC55 or other-project data, no credentials or headers. |
| Automatic export | None. Export is the explicit command below, for one experiment. |

## Synthetic experiment

Frozen dataset `t03_cases.json` (6 cases, 2 critical flags), metrics `exact-match` and `schema-validity`, `max_attempts` 2, scenario: all correct except `qa-b` timeout then correct, `qa-c` incorrect, `qa-d` execution error, `ext-b` schema violation. It covers a timeout, an execution error, a retry with its own attempt identity, a wrong answer, a schema violation and evaluator spans.

Expected local evidence, derived by hand and asserted by `test_the_planned_synthetic_experiment_has_the_hand_derived_observation_count`:

| Kind | Count |
|---|---|
| experiment (root) | 1 |
| job.claim | 1 |
| case spans | 6 |
| attempt spans | 7 (qa-b has two) |
| evaluation spans | 6 (4 exact-match, 2 schema-validity) |
| events | 17 (7 budget.reserve, 9 settle/hold/timeout/error, 1 retry) |
| **Total observations** | **38**, in 1 trace |

Expected remote shape: 1 trace and 38 observations. Types SPAN for experiment, job, case and attempt, EVALUATOR for evaluation, EVENT for events. Two ERROR levels (the execution-error attempt and its event), WARNING for the timeout, the held cost and the target-error evaluation.

## Limits (the run stops at any of them and asks)

| Limit | Value |
|---|---|
| Export POST requests | at most 1 expected (38 observations fit one batch of 50), hard stop at 3 |
| Read-back GET requests | at most 6 (`EVALOPS_TELEMETRY_READBACK_REQUESTS`), 3 seconds apart, then stop |
| Retries | at most 5 attempts per observation, one attempt per pass, no automatic loops |
| Estimated units | 1 trace + 38 observations = about 39 billable units (traces, observations and scores count). Not an observed figure |
| Worst case | 3 export passes re-sending the same deterministic ids, counted as 3 x 39 = 117 units, about 0.2% of the published 50,000 monthly units of the Hobby plan |
| External service cost | USD 0 expected. No paid plan, no overage on Hobby. Rate limits apply per organization to the tracing and general API buckets (see the Langfuse API limits page) |
| Inference cost | USD 0 |

## Procedure after local preflight and Hobby quota verification

1. `python -m evalops.cli telemetry export --experiment <id> --preflight` prints destination, project, counts, planned request count and the payload policy check. Nothing is sent.
2. Verify the key pair's project scope with `GET /api/public/projects`. For the JP run, this reserved one of six GETs, leaving at most five for Observations API v2.
3. `python -m evalops.cli telemetry export --experiment <id> --confirm` sends one batch, records the HTTP outcome, then reads back with the Observations API v2 (bounded) and compares id, project, trace, type, name, parent and level.
4. Compare local and remote counts and hierarchy, view the trace in the Langfuse UI if browser tooling is available, and record sanitized evidence in the acceptance file.
5. Statuses used: `NOT_EXPORTED`, `SUBMITTED` (2xx), `CONFIRMED` (matching remote observation), `PARTIAL`, `MISMATCH`, `FAILED`. A 2xx is never reported as CONFIRMED.

## What the user must prepare

1. In Langfuse Cloud create an account (or sign in), a new **organization if needed** on the Hobby plan, and one project named for EvalOps AI. Do not enter payment details.
2. In the project, open **Settings, API Keys** and create a key pair. Copy the public key (`pk-lf-...`) and secret key (`sk-lf-...`).
3. The project id is the value in the browser address after `/project/`.
4. Put the values in the ignored local `.env`, never in chat, Git or CI:
   ```
   EVALOPS_LANGFUSE_BASE_URL=https://jp.cloud.langfuse.com
   EVALOPS_TELEMETRY_APPROVED_DESTINATION=https://jp.cloud.langfuse.com
   EVALOPS_LANGFUSE_PUBLIC_KEY=pk-lf-...
   EVALOPS_LANGFUSE_SECRET_KEY=sk-lf-...
   EVALOPS_LANGFUSE_PROJECT_ID=...
   ```
5. Verify in the JP organization that the project runs on Hobby and at least 117 free units remain in the current period. Keep keys in the local file. Before export, match the configured project ID with the dedicated project in JP.


## T04.2 execution record

Historical preflight on `81b7b21` (2026-12-07 ICT) found `.env` ignored and untracked, with mode 0600. The base URL, destination approval, project ID, public key and secret key were absent from both the file and process environment. At that checkpoint, project ownership, selected origin and Hobby headroom were unverified. Vendor contract review used the [pricing page](https://langfuse.com/pricing), [Public API documentation](https://langfuse.com/docs/api-and-data-platform/features/public-api) and [OTLP integration documentation](https://langfuse.com/integrations/native/opentelemetry). Those sources describe the service, and do not attest to the missing project.

JP preflight on `ecb03e4` found both URL settings already correct and all five settings present. The loader accepted the configured project ID and the exact JP destination, rejected mixed-region settings, and resolved to six read-back requests at three-second intervals. Local dry run on the original synthetic experiment used PostgreSQL and sent nothing.

| Check | Expected | Actual / status |
|---|---|---|
| Dedicated project, allowed origin, project keys and free capacity | Configured, exact destination match | **PASS**. Both URL variables matched JP. The configured project ID matched the authenticated project UI and the project-scoped keys returned only that project. Hobby Free showed enough headroom. |
| Controlled run and outgoing payload | One mock experiment with metadata-only policy | **Local PASS** for the existing mock run. Zero payload policy violations and one planned POST. |
| Trace and observation counts | One trace, 38 observations | **Local PASS**, 1 trace, 38 unique closed observations, 1 root and 0 orphan parents. JP read-back returned exactly 1 trace and 38 observations with 1 root. |
| Service requests and usage | One POST expected, at most 3 POST and 6 GET. 39 estimated units, max estimated 117 | **1 POST, 5 read-back GETs, 1 project-identity GET** (6 GETs total), all HTTP 200. 39 estimated units. Actual billable units: `NOT_MEASURED`. |
| Submission/read-back and identity | Confirm hierarchy, project, IDs, timing, simulated labels and deep link | **CONFIRMED** for 38/38 by Observations API v2, with zero missing, extra, mismatched or truncated results. The authenticated JP UI opened the deep link and showed the experiment root, hierarchy, target and evaluator spans, timeout and error. All 38 observations had a start/end timestamp pair. The timeout span displayed actual wall duration separately from simulated latency, with mock-simulated provenance. |
| Live before/after business evidence | Identical execution, evaluation and budget state | **PASS** across the JP export. |
| Live gate verdict and digest before/after | Compare a gate snapshot on both sides of the live export if available | **NOT_RUN**. The first gate evaluation followed live export. Post-export fixture gate was FAIL (exit 10), `release_eligible=false`. Replay reproduced digest `71f67eff1ccfbf20bd047aacb8876d1596e342d4d064e004b34167f58b65eaae`. |
| Local gate verdict and digest before/after | Same gate report, verdict, digest and business evidence after actual HTTP export and read-back against the loopback stub | **PASS**. PostgreSQL regression requires every baseline and candidate observation to reach CONFIRMED, then compares snapshots and checks replay and mock release eligibility. |
| Cost | USD 0 inference and service cost | **USD 0 incurred by this checkpoint** |

The prior overhead benchmark remains 0.355 s OFF and 0.535 s ON (about 50.7%, approximately 10 ms per work item) on the mock workload. [T13 follow-up](../designs/task-13.md#telemetry-overhead-follow-up) tracks a real-inference measurement separately.
