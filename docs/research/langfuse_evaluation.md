# Langfuse evaluation for T04

Researched 2026-12-07 ICT from primary sources (Langfuse documentation pages fetched that day as markdown, PyPI JSON, upstream Git tags). **VERIFIED** means read from the source below. **UNVERIFIED** means no environment was available to test it.

## Verified facts

| Topic | Fact | Source |
|---|---|---|
| Python SDK | `langfuse` 5.3.0 (released 2026-12-02), requires Python `>=3.11,<4`, so 3.13 is supported. Depends on `opentelemetry-api/sdk/exporter-otlp-proto-http >=1.45`, `httpx`, `pydantic`, `backoff`, `wrapt`. | https://pypi.org/pypi/langfuse/json |
| SDK and server | Python SDK v5 requires Langfuse server v4 (self-hosted `>= 4.59.0`). Python SDK v4 works with v3 servers `>= 3.63.0`. | https://langfuse.com/docs/observability/sdk/python/overview |
| SDK behavior | Background asynchronous export. `flush()` returns nothing per span, so per-span delivery cannot be read from the SDK. Errors are caught and logged. | same page |
| OTLP ingestion | Endpoint `{base}/api/public/otel/v1/traces`. Basic auth with public and secret key. Header `x-langfuse-ingestion-version: 4` for real-time ingestion. HTTP/JSON and HTTP/protobuf are supported, gRPC is not. | https://langfuse.com/integrations/native/opentelemetry |
| Attribute mapping | `langfuse.observation.type` (span, event, evaluator, generation, ...), `langfuse.observation.level`, `langfuse.observation.status_message`, `langfuse.observation.metadata.*`, `langfuse.trace.name`, `langfuse.trace.metadata.*`. | same page |
| Legacy ingestion | `POST /api/public/ingestion` stops accepting anything except scores on Langfuse Cloud on 2026-11-16, so new integrations must use OTLP. | SDK overview page |
| Masking | The Python SDK offers `mask_otel_spans` (export stage). Masking is a hook you write, not a guarantee. | https://langfuse.com/docs/observability/sdk/python/advanced-usage |
| Cloud pricing | Hobby is free with 50k units per month, 30 days data access, no credit card. Core is $29 per month (100k units, 90 days). Data retention management is Pro and above. | https://langfuse.com/pricing and https://langfuse.com/docs/data-retention |
| Self-hosting | Docker Compose runs seven services on one machine. Documented VM size: at least 4 cores, 16 GiB memory, 100 GiB disk. No high availability or backup. Compose is for local use or a single test VM. | https://langfuse.com/docs/deployment/local |
| Third-party action | `gitleaks/gitleaks-action` v3.0.0 uses the GITLEAKS-ACTION end-user licence. No licence key is needed for a personal account (needed for organizations). SARIF artifact upload is controlled by `GITLEAKS_ENABLE_UPLOAD_ARTIFACT`. | https://github.com/gitleaks/gitleaks-action |

## Not verified

- That Langfuse accepts exactly our OTLP/JSON payload and shows the hierarchy as intended. Our payload is validated against the official OTLP protobuf schema and a local stub only.
- The read-back endpoint shape used for CONFIRMED (`GET /api/public/traces/{id}` returning `observations[].id`).
- Real latency, rate limits and unit counting. A billable unit is a trace, observation or score, so one experiment of this size is about 40 units (38 observations in the CI fixture).
- Region data residency details beyond what the pricing page states.

## Additional facts verified for T04.1 (2026-12-07)

- Read-back: the legacy trace and observation read APIs are deprecated. Observations API v2 is `GET /api/public/v2/observations` with `traceId`, bounded `fromStartTime` and `toStartTime`, `fields` groups (`core`, `basic`, `metadata`, ...), `limit` up to 1,000 and cursor pagination through `meta.cursor`. Rows return `id`, `traceId`, `projectId`, `parentObservationId`, `type`, `name`, `level`, `statusMessage`. Direct OpenTelemetry exporters that do not send `x-langfuse-ingestion-version: 4` can be delayed up to 15 minutes on v2 endpoints, ours sends it. A page can be empty while a cursor is present.
- Billable units count traces, observations, scores (and facet results) at ingestion. Units are not reduced by deletion or retention.
- API rate limits are per organization and per resource bucket (tracing, general API).
- Still unverified until the controlled run: observation id equals our span id, the exact row shape, the delay before data is readable, and unit counting.

The controlled run is planned in [the integration plan](../testing/langfuse_integration_plan.md).

## Options

| Option | Fit for a solo localhost demo | Cost and risk |
|---|---|---|
| Keyless local evidence only (implemented, default) | Complete for A, no data leaves the machine | No Langfuse UI |
| Langfuse Cloud Hobby | Quickest real integration, no Docker load, UI included | Data leaves the machine, 30 day access window, free tier limits are the published ones, needs a user-created account |
| Self-hosted Docker Compose | No data egress, full control | 7 services, 16 GiB RAM and 100 GiB disk recommended, would compete with the Docker PostgreSQL on one laptop, more operations |

## Recommendation

1. Keep the keyless local evidence as the default and the CI path. It is done.
2. For the one required integration proof (A10) use **Langfuse Cloud Hobby with a dedicated project and synthetic fixtures only**, metadata-only data policy, keys supplied through environment variables. It avoids a 16 GiB self-hosted stack, and the volume (tens of units) is far below the published 50k.
3. Revisit self-hosting only if data must never leave the machine or the cloud limits do not suit a demo.

## Decision SDK versus OTLP

The Python SDK v5 was evaluated and not adopted for T04 (ADR-12). It exports in a background thread, so a delivered span cannot be told from a lost one, which conflicts with the rule "do not report export success silently". It also keeps global client state, adds a hard dependency chain and cannot take our deterministic ids and explicit timestamps as simply. Direct OTLP/HTTP JSON gives a synchronous outcome per batch, uses only `httpx`, and stays inside what Langfuse documents. The SDK remains a valid later option.

## What the user must prepare (nothing was created or sent)

1. Choose the environment (Cloud Hobby recommended) and create the account and a dedicated project yourself.
2. Approve the data policy: metadata only, synthetic fixtures, no prompts or outputs, no personal data, retention per the plan, accept that metadata leaves this machine.
3. Create API keys for that project. Put them only in the local shell environment or `.env`, never in chat, Git or CI: `EVALOPS_LANGFUSE_BASE_URL`, `EVALOPS_LANGFUSE_PUBLIC_KEY`, `EVALOPS_LANGFUSE_SECRET_KEY`, `EVALOPS_LANGFUSE_PROJECT_ID` (for deep links) and `EVALOPS_TELEMETRY_EGRESS_APPROVED=true`. Without the approval flag the exporter refuses every non-loopback host.
4. Approve one verification run: `python -m evalops.cli telemetry export --experiment <id> --confirm`, which sends about 40 units and reads the trace back.
