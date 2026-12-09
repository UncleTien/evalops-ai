# API reference

Versioned JSON API under `/v1`. Every request needs `Authorization: Bearer <token>`. The role comes from the token. The full machine-readable contract is [openapi.json](openapi.json), generated from the application. A running server also serves `/docs`.

Errors use one envelope: `{"error": {"code", "message", "request_id", "issues"}}`. 401 unknown token, 403 role or approval refused, 404 unknown object, 409 stale or conflicting state, 413 body too large, 422 invalid input.

State-changing creation of experiments and checkpoint resumes require an `Idempotency-Key` header. Protected actions require an explicit confirmation field (`approve-baseline`, `approve-budget`, `resume-checkpoint`, `acknowledge-attempt`, `create-draft`) or an expected checksum or predecessor.

| Method | Path | Allowed roles |
|---|---|---|
| `GET` | `/v1/analyses` | owner, reviewer |
| `POST` | `/v1/analyses/calibration` | owner |
| `POST` | `/v1/analyses/diagnosis` | owner |
| `POST` | `/v1/analyses/judge-consistency` | owner |
| `POST` | `/v1/analyses/paired` | owner |
| `POST` | `/v1/analyses/pairwise` | owner |
| `POST` | `/v1/analyses/pareto` | owner |
| `POST` | `/v1/analyses/stability` | owner |
| `GET` | `/v1/analyses/{report_id}` | owner, reviewer |
| `GET` | `/v1/analyses/{report_id}/export` | owner |
| `POST` | `/v1/analyses/{report_id}/replay` | owner, reviewer |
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
| `POST` | `/v1/calibration-studies` | owner |
| `GET` | `/v1/calibration-studies` | owner, reviewer |
| `GET` | `/v1/calibration-studies/{study_id}/assignment` | owner, reviewer |
| `POST` | `/v1/calibration-studies/{study_id}/labels` | owner, reviewer |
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
| `POST` | `/v1/experiments/{experiment_id}/stage-evidence` | owner |
| `GET` | `/v1/experiments/{experiment_id}/telemetry` | owner, reviewer |
| `POST` | `/v1/experiments/{experiment_id}/telemetry/export` | owner |
| `GET` | `/v1/experiments/{experiment_id}/work-items/{work_item_id}` | owner, reviewer |
| `POST` | `/v1/feedback/items` | owner |
| `GET` | `/v1/feedback/items` | owner, reviewer |
| `POST` | `/v1/feedback/items/{item_id}/decision` | owner, reviewer |
| `GET` | `/v1/feedback/items/{item_id}/erasure` | owner, reviewer |
| `POST` | `/v1/feedback/items/{item_id}/erasure` | owner |
| `POST` | `/v1/feedback/policies` | owner |
| `GET` | `/v1/feedback/policies` | owner, reviewer |
| `POST` | `/v1/feedback/proposals` | owner |
| `POST` | `/v1/gate-policies` | owner |
| `GET` | `/v1/gate-policies` | owner, reviewer |
| `GET` | `/v1/gate-policies/{policy_key}/{version}` | owner, reviewer |
| `GET` | `/v1/gate-reports` | owner, reviewer |
| `GET` | `/v1/gate-reports/{report_id}` | owner, reviewer |
| `POST` | `/v1/gate-reports/{report_id}/replay` | owner, reviewer |
| `GET` | `/v1/gate-reports/{report_id}/view` | owner, reviewer |
| `POST` | `/v1/gates/evaluate` | owner |
| `POST` | `/v1/judge-configs` | owner |
| `GET` | `/v1/judge-configs` | owner |
| `GET` | `/v1/judge-configs/{config_id}` | owner |
| `POST` | `/v1/judge-configs/{config_id}/freeze` | owner |
| `POST` | `/v1/judge-configs/{config_id}/revise` | owner |
| `POST` | `/v1/judge-runs` | owner |
| `POST` | `/v1/judge-runs/estimate` | owner, reviewer |
| `POST` | `/v1/judge-runs/{run_id}/cancel` | owner |
| `POST` | `/v1/llm-targets/validate` | owner |
| `GET` | `/v1/me` | owner, reviewer |
| `GET` | `/v1/overview` | owner, reviewer |
| `POST` | `/v1/pair-studies` | owner |
| `GET` | `/v1/pair-studies` | owner, reviewer |
| `POST` | `/v1/pair-studies/{study_id}/adjudications` | owner, reviewer |
| `GET` | `/v1/pair-studies/{study_id}/assignment` | owner, reviewer |
| `GET` | `/v1/pair-studies/{study_id}/disputes` | owner, reviewer |
| `GET` | `/v1/pair-studies/{study_id}/events` | owner |
| `POST` | `/v1/pair-studies/{study_id}/labels` | owner, reviewer |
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

## Study endpoints (T07 to T11)

- **Analyses** create a stored report from finished evidence: `stability`, `paired`, `pareto`, `diagnosis`, `calibration`, `judge-consistency`, `pairwise`. `replay` rebuilds it and compares digests. A reviewer cannot read judge-based reports while they still owe blind labels.
- **Stage evidence** accepts records only for attempts of that experiment with the application identity `target_id@revision` from its manifest.
- **Calibration** assignment returns input, reference and output only. A label belongs to the token and cannot be changed.
- **Pairwise studies** compare two finished runs over one dataset. Reviewers label, abstain and adjudicate; only the owner creates studies and reads the decision history. A judge run with `pair_experiment_id` answers each case in both orders.
- **Judge configurations** (`/v1/judge-configs`, owner only, reads included): create a draft (the server builds the snapshot), `revise` a draft, `freeze` with `expected_checksum`, list and read with `state` (`DRAFT`, `FROZEN`, `SUPERSEDED`), `problem` (set when the stored snapshot or the running code no longer matches) and the provider-returned model names. `POST /v1/judge-runs` takes `judge_config_id` instead of `rubric_id`, `profile` and `perturbation`. Without it the run is exploratory. A calibration study for a frozen run takes its seed and held-out share from the configuration. A calibration report that shows held-out labels needs a frozen run (409 `held_out_requires_frozen_judge_config`, `held_out_labels_seen_before_freeze`, `split_differs_from_frozen_config`) and is readable only by the owner (403 `held_out_owner_only`). Access, denial and refusal are audit events (`held_out_access`, `held_out_denied`, `held_out_refused`).
- **Erasure** (`/v1/feedback/items/{id}/erasure`) previews the scope with `GET`; `POST` needs the owner and `confirm: erase-content`.
- **Feedback** stores nothing without a policy, a consent reference and a rights confirmation.
