# Handoff

- **Checkpoint** — T00 to T03 DONE. **T04 BLOCKED** (partially complete) on `feat/t04-observability-langfuse`, not merged. Implemented and verified locally: trace evidence in PostgreSQL, redaction, OTLP exporter with SUBMITTED and CONFIRMED status, API, CLI and report integration. NOT done: the required actual Langfuse integration proof (A10), which needs the user's environment and data-policy approval. P0-A is not complete. T05 onward NOT_STARTED.
- **Evidence** — Local 283 passed, 0 skipped on PostgreSQL 16.15, head `0004_t04`. GitHub Actions runs are in the worklog. [Acceptance](docs/testing/acceptance_criteria.md#t04-execution-evidence) · [Review](docs/testing/t04_technical_review.md) · [Langfuse research](docs/research/langfuse_evaluation.md)
- **User decisions open** — Langfuse environment (Cloud Hobby recommended), data policy, account and keys, approval of one export run. Nothing was created or sent.
- **Rules** — Manual merge gate in AGENTS.md. No GitHub branch protection (Free plan, user decision). Repository Private. Default branch is `main`.
- **Next action** — User review of T04 and the Langfuse environment decision. Do not start T05 or T06 without authorization.
