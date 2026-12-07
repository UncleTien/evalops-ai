# T05 · Đánh giá application qua HTTP

**WAITING_CONFIRMATION**, within the authorized T05 scope. It covers Restricted black-box HTTP adapter. [Requirements](../requirements/task-05.md)

## Responsibilities, models and integration

Versioned HTTPS origin, method, field mapping, response contract, decision on idempotency and secret reference. POST targets/{id}/validate uses same security profile as worker. Approved deny-by-default outbound layer validates destination and disables redirects. Trace capability off by default.

**Deliverable and integration boundary** — Same run/report supports HTTP mode. Validation, normalized errors and permissioned egress evidence. Dependencies are T04. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

No arbitrary egress/private access. Require permission, restrict size/duration and headers, use transport fixtures. Retries only safe contract. Keep quality versus transport failures in separate fields.

**Verification approach** — Controlled transport and egress tests for disallowed destinations/redirects, TLS failure, limits, mapping/type failures, timeout and loss of auth. Assert blocked traffic is never dispatched. Track each verdict against A11 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

ADR-06 authorizes implementation and controlled localhost verification. Any exact live endpoint and dataset permission require separate authorization. Strict egress narrows hosting options and requires network validation. Target contracts keep connection checks within the same boundary.

## T00.1 refinement

Keep a single allowlisted profile for B. HTTP target compares in the same workflow and permission system as direct models. Trace-aware instrumented integration remains P1.

## T05 v1 contract and implementation plan

The owner authorized the controlled HTTP implementation and local fixture verification after T04 and main CI. Live endpoint access, paid use and release approval require distinct authorization. The runner snapshots an inline versioned target profile. An operator validates the same profile with `POST /v1/targets/{target_id}/validate`, which checks local runtime authorization and resolves permitted addresses without sending case data or initiating a paid request. The worker repeats authorization and DNS checks at dispatch.

| Item | v1 contract |
|---|---|
| Identity | `external-http` adapter version `1`, a stable `target_id` and a `revision`. The profile is pinned and checksummed in the experiment manifest. The policy must permit target-axis changes for app revision comparisons. |
| Request and response | A single JSON POST per case and repeat. One strict top-level request field maps the rendered input. One strict top-level response field maps a string (QA or extraction JSON text) or a JSON object (serialized for the existing extraction evaluator). Optional `usage` contains integer `input_tokens` and `output_tokens`. Extra response fields are ignored. |
| Approval and credentials | `EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS` contains exact endpoints granted by the operator. No manifest can add to this list. Resolve Bearer credentials only through `EVALOPS_HTTP_TARGET_TOKEN_<ALIAS>`, scoped to the exact endpoints listed in `EVALOPS_HTTP_TARGET_TOKEN_ENDPOINTS_<ALIAS>`. Snapshot the alias. Values stay in the runtime environment. Endpoint IDs, paths and mappings are non-sensitive configuration. |
| Destination policy | Require an HTTPS DNS endpoint or the separately enabled HTTP fixture exception for exact loopback literals with an explicit port. Reject userinfo, query, fragment, encoded/ambiguous path forms and redirect responses. Resolve the approved hostname, reject the entire address set if any answer is non-public, and connect to the checked numeric IP with the original TLS server name and Host. Ignore proxy environment. |
| Bounds | Single POST per attempt, no redirects, no automatic HTTP retries. Keep existing worker concurrency/fencing and dispatch-intent rules. The adapter enforces the attempt's wall deadline and fixed request/streamed response byte caps. Reject compressed responses to keep the byte limit meaningful. A successful response requires `application/json` (parameters allowed). Defaults: 64 KiB request, 128 KiB streamed response, and a three-second DNS deadline for validation. |
| Cost classification | `evaluation-only` stores optional usage as reported, leaves actual cost unknown and uses a conservative ledger reservation as a local dispatch-control unit. That reservation is no estimate of a remote invoice. `fixture-accounted` is restricted to the approved local fixture and settles a simulated price only when valid usage exists. Missing usage keeps the existing hold. |
| Ambiguous execution | Network errors and timeouts may occur after processing. No external automatic retry or receipt lookup in v1. Optional `idempotency_header` sends the stable attempt ID. It is a documented target capability and does not imply exactly-once delivery or authorize a resend. Stale intents are resolved as ambiguous under the existing recovery rules. |
| Evidence | Report verified localhost traffic as synthetic HTTP evidence, retain operational errors separately from scorer results, and keep all T05 evidence ineligible for release. Local spans record identifiers, elapsed wall time and sanitized status classes. T05 telemetry stays local. The exporter refuses HTTP target evidence in this checkpoint. |

The network trust boundary includes operator deployment configuration, the local resolver and the platform's routing. Numeric address pinning removes the second DNS lookup at the HTTP transport. A deployment network policy remains necessary to constrain routes controlled outside the application. A timed-out platform DNS lookup can finish in the background. The process admits at most four resolver operations, and a timed-out attempt cannot dispatch. TLS identity validation uses the original hostname. [HTTPX SNI extension](https://www.python-httpx.org/advanced/extensions/)

Implementation order: specify and test the endpoint and transport contract, wire the immutable profile through admission, dispatch, settlement and report, then exercise localhost transport and PostgreSQL lifecycle with an authored oracle. The final review checks egress, timeout, cancellation, recovery, metadata and compatibility before the acceptance run.

### Failure and accounting boundaries

- A refused endpoint, invalid or revoked credential, DNS refusal, or request rejected before POST releases the proven-unsent reservation. A timeout, interrupted transport, malformed response and target HTTP error conservatively preserve the reservation as unknown when the target may have processed the call.
- Fixture accounting uses the existing simulated price table and the same transactional reserve, settle, release and hold operations as the Core Engine. An evaluation-only estimate uses that reservation formula as dispatch control. Its numeric limit and reserved amount are ledger units and carry no claim about the external invoice. The report returns null for `actual_billed_micro` and `actual_billed_usd`.
- Cancellation blocks additional admission. The worker checks fencing and cancellation again before POST after DNS. A POST already admitted can complete and settle once. A recovery owner never resends a stale HTTP intent. Without a receipt it holds that attempt as ambiguous, and fencing blocks late local settlement.
- Preflight verifies configuration and DNS policy. It does not certify live reachability, host behavior or remote idempotency. T05 verification is synthetic localhost HTTP plus controlled DNS/TLS transport tests. No live external AI application, HTTPS interoperability with an actual provider or real price contract was exercised.
