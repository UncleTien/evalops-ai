# Handoff

- **Checkpoint** — T00 to T03 DONE. **T04 BLOCKED** on the user's Langfuse credentials, on `feat/t04-observability-langfuse`, not merged. T04.1 hardening is complete locally: destination-specific authorization, delivery provenance and links, read-back against the Observations API v2, payload policy preflight, real evaluator timing. The actual Langfuse integration (A10) has NOT been run. P0-A is not complete. T05 onward NOT_STARTED.
- **Evidence** — Local 352 passed, 0 skipped on PostgreSQL 16.15, head `0005_t041`. [Acceptance](docs/testing/acceptance_criteria.md#t041-pre-integration-hardening-evidence) · [T04.1 review](docs/testing/t041_technical_review.md) · [Integration plan](docs/testing/langfuse_integration_plan.md)
- **User actions open** — Create the Langfuse Cloud Hobby project and API keys, put the five values in the ignored `.env` (see the plan), then confirm the plan so the controlled export and read-back can run. No credentials were requested in chat and none exist in the repository.
- **Rules** — Manual merge gate in AGENTS.md. No GitHub branch protection (Free plan). Repository Private, default branch `main`.
- **Next action** — Wait for the user's credentials and confirmation. Do not start T05 or T06.
