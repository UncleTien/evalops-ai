# Handoff

- **Checkpoint** — T00 to T03 DONE. **T04 BLOCKED** on the user's Langfuse credentials, on `feat/t04-observability-langfuse`, not merged. T04.1 hardening is complete locally: destination-specific authorization, delivery provenance and links, read-back against the Observations API v2, payload policy preflight, real evaluator timing. The actual Langfuse integration (A10) has NOT been run. P0-A is not complete. T05 onward NOT_STARTED.
- **Evidence** — Local 352 passed, 0 skipped on PostgreSQL 16.15, head `0005_t041`. [Acceptance](docs/testing/acceptance_criteria.md#t041-pre-integration-hardening-evidence) · [T04.1 review](docs/testing/t041_technical_review.md) · [Integration plan](docs/testing/langfuse_integration_plan.md)
- **T04.2** — User accepted the T04.1 local hardening and authorized the controlled plan. All five Langfuse settings are absent from the local environment. No controlled experiment was created and no Langfuse request was made. Actual A10 and P0-A remain unverified.
- **User action open** — Configure all five settings in the ignored `.env` for the dedicated eligible Hobby project. [Exact settings and limits](docs/testing/langfuse_integration_plan.md#what-the-user-must-prepare). Keep keys local.
- **Rules** — Manual merge gate in AGENTS.md. No GitHub branch protection (Free plan). Repository Private, default branch `main`.
- **Next action** — Resume T04.2 after configuration is available and verified. Do not start T05 or T06.
