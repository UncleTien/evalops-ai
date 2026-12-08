# Security guide

Scope: a private, single-machine deployment bound to loopback. It has not been penetration tested or audited by a third party.

| Control | What is enforced | Where it is verified |
|---|---|---|
| Authentication | Bearer tokens of at least 32 characters, compared in constant time | `tests/system` SYS-09 |
| Roles | Owner: everything. Reviewer: read, compare, estimate, replay, add reviews, label blind and decide on feedback. Enforced on the server for every direct request | `tests/test_t12_workspace.py`, browser tests |
| Approvals | Real-provider runs need a matching, fresh, single-use budget approval, re-checked before each dispatch | `tests/test_t12_workspace.py` |
| Egress | Deny by default. Exact approved endpoints and models, DNS answers validated and pinned, no redirects, no proxy, size and time bounds | `tests/test_http_target.py`, `tests/test_llm_gateway.py` |
| Secrets | Referenced by alias, read from the environment at dispatch. Never returned to the browser, never stored. Runtime secrets are refused in prompts and in target outputs | gateway tests, SYS-10 |
| Telemetry | Metadata only with an allowlist and secret scan. Export is explicit. Model and application evidence is never exported | telemetry tests |
| Integrity | Frozen datasets, manifests, approvals, reviews, ledger and audit rows are protected by database triggers | migration and workflow tests |
| Web | Content Security Policy `default-src 'self'`, no inline scripts or styles, output escaped, exports are downloads and owner only | SYS-09, browser tests |
| Blind labelling | While labels are owed, a reviewer cannot read any judge run of that experiment or reports built on it | `tests/test_t07_t11_workflow.py` |
| Feedback privacy | Consent and rights required, pattern redaction before storage, credentials refused, expiry removes content, rows cannot be rewritten or deleted | same |
| Audit | Accepted and denied changes by authenticated actors are recorded | `tests/test_t12_workspace.py` |
| Supply chain | Locked Python and npm dependencies, pip-audit and npm audit, gitleaks in CI, pinned actions and database image | CI workflows |

## Operating rules

- Keep `.env` private (the generator sets mode 600). Never paste keys into chat, issues or logs.
- Give the application the narrowest provider key you can, with a credit limit set at the provider. The local budget is not an external spending limit.
- Treat dataset content and model or application output as untrusted data.
- Do not expose the API beyond loopback without TLS, a reverse proxy and a review of this list.

## Known gaps

Two static tokens instead of user accounts, no token rotation or session expiry, no rate limiting, no encryption at rest beyond the host's, retention only for feedback items (not for experiments, datasets or backups), and the audit trail records route-level access rather than full payloads.
