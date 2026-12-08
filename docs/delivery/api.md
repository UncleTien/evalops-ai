# API reference

Versioned JSON API under `/v1`. Every request needs `Authorization: Bearer <token>`. The role comes from the token. The full machine-readable contract is [openapi.json](openapi.json), generated from the application. A running server also serves `/docs`.

Errors use one envelope: `{"error": {"code", "message", "request_id", "issues"}}`. 401 unknown token, 403 role or approval refused, 404 unknown object, 409 stale or conflicting state, 413 body too large, 422 invalid input.

State-changing creation of experiments and checkpoint resumes require an `Idempotency-Key` header. Protected actions require an explicit confirmation field (`approve-baseline`, `approve-budget`, `resume-checkpoint`, `acknowledge-attempt`) or an expected checksum or predecessor.

| Method | Path | Allowed roles |
|---|---|---|
| `GET` | `/v1/analytics` | owner, reviewer |
| `GET` | `/v1/audit-events` | owner |
| `GET` | `/v1/baseline-approvals/{approval_id}` | owner, reviewer |
| `POST` | `/v1/baselines` | owner |
| `GET` | `/v1/baselines` | owner, reviewer |
| `GET` | `/v1/baselines/{scope_key}` | owner, reviewer |
| `GET` | `/v1/budget-approvals` | owner, reviewer |
| `POST` | `/v1/budget-approvals` | owner |
| `POST` | `/v1/budget-approvals/judge` | owner |
| `POST` | `/v1/budget-approvals/{approval_id}/revoke` | owner |
| `POST` | `/v1/comparisons` | owner, reviewer |
| `GET` | `/v1/dataset-versions/{version_id}` | owner, reviewer |
| `POST` | `/v1/dataset-versions/{version_id}/freeze` | owner |
| `GET` | `/v1/datasets` | owner, reviewer |
| `POST` | `/v1/datasets/imports` | owner |
| `GET` | `/v1/datasets/{dataset_key}` | owner, reviewer |
| `POST` | `/v1/evaluations/deterministic` | owner |
| `POST` | `/v1/experiments` | owner |
| `GET` | `/v1/experiments` | owner, reviewer |
| `POST` | `/v1/experiments/estimate` | owner, reviewer |
| `GET` | `/v1/experiments/{experiment_id}` | owner, reviewer |
| `POST` | `/v1/experiments/{experiment_id}/attempts/{attempt_id}/acknowledge` | owner |
| `POST` | `/v1/experiments/{experiment_id}/attempts/{attempt_id}/reconcile` | owner |
| `GET` | `/v1/experiments/{experiment_id}/budget` | owner, reviewer |
| `POST` | `/v1/experiments/{experiment_id}/cancel` | owner |
| `GET` | `/v1/experiments/{experiment_id}/cases` | owner, reviewer |
| `GET` | `/v1/experiments/{experiment_id}/checkpoint` | owner, reviewer |
| `POST` | `/v1/experiments/{experiment_id}/checkpoint/resume` | owner |
| `GET` | `/v1/experiments/{experiment_id}/export` | owner |
| `GET` | `/v1/experiments/{experiment_id}/judge-runs` | owner, reviewer |
| `GET` | `/v1/experiments/{experiment_id}/report` | owner, reviewer |
| `GET` | `/v1/experiments/{experiment_id}/telemetry` | owner, reviewer |
| `POST` | `/v1/experiments/{experiment_id}/telemetry/export` | owner |
| `GET` | `/v1/experiments/{experiment_id}/work-items/{work_item_id}` | owner, reviewer |
| `POST` | `/v1/gate-policies` | owner |
| `GET` | `/v1/gate-policies` | owner, reviewer |
| `GET` | `/v1/gate-policies/{policy_key}/{version}` | owner, reviewer |
| `GET` | `/v1/gate-reports` | owner, reviewer |
| `GET` | `/v1/gate-reports/{report_id}` | owner, reviewer |
| `POST` | `/v1/gate-reports/{report_id}/replay` | owner, reviewer |
| `GET` | `/v1/gate-reports/{report_id}/view` | owner, reviewer |
| `POST` | `/v1/gates/evaluate` | owner |
| `POST` | `/v1/judge-runs` | owner |
| `POST` | `/v1/judge-runs/estimate` | owner, reviewer |
| `POST` | `/v1/judge-runs/{run_id}/cancel` | owner |
| `POST` | `/v1/llm-targets/validate` | owner |
| `GET` | `/v1/me` | owner, reviewer |
| `GET` | `/v1/overview` | owner, reviewer |
| `POST` | `/v1/prompt-versions/{version_id}/preview` | owner, reviewer |
| `GET` | `/v1/prompts` | owner, reviewer |
| `POST` | `/v1/prompts` | owner |
| `POST` | `/v1/reviews` | owner, reviewer |
| `GET` | `/v1/rubrics` | owner, reviewer |
| `POST` | `/v1/rubrics` | owner |
| `GET` | `/v1/settings` | owner, reviewer |
| `GET` | `/v1/targets` | owner, reviewer |
| `POST` | `/v1/targets` | owner |
| `POST` | `/v1/targets/{target_id}/validate` | owner |
