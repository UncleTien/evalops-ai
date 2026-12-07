# T05 · Đánh giá application qua HTTP

**PROPOSED design** pending review. It covers Restricted black-box HTTP adapter. [Requirements](../requirements/task-05.md)

## Responsibilities, models and integration

Versioned HTTPS origin, method, field mapping, response contract, decision on idempotency and secret reference. POST targets/{id}/validate uses same security profile as worker. Approved deny-by-default outbound layer validates destination and disables redirects. Trace capability off by default.

**Deliverable and integration boundary** — Same run/report supports HTTP mode. Validation, normalized errors and permissioned egress evidence. Dependencies are T04. See [System architecture](../ARCHITECTURE.md) for shared API/error conventions and ownership.

## Error, security and verification

No arbitrary egress/private access. Require permission, restrict size/duration and headers, use transport fixtures. Retries only safe contract. Keep quality versus transport failures in separate fields.

**Verification approach** — Controlled transport and egress tests for disallowed destinations/redirects, TLS failure, limits, mapping/type failures, timeout and loss of auth. Assert blocked traffic is never dispatched. Track each verdict against A11 A18 in [Acceptance](../testing/acceptance_criteria.md).

## Trade-offs and decisions

Approve T05 implementation, proposed ADR-06 controls, network boundary and exact endpoint. No live service calls implied. Strict egress narrows hosting options and requires network validation. Target contracts keep connection checks within the same boundary.

## T00.1 refinement

Keep a single allowlisted profile for B. HTTP target compares in the same workflow and permission system as direct models. Trace-aware instrumented integration remains P1.
