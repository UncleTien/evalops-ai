# T03 · Cổng release và CI từ mock

**IN_PROGRESS**. Authorized by the user on 2026-12-07 ICT. The refinements below are the implemented behavior.

- **Objective** — Baseline approvals, paired report, gate CLI/CI, report view.
- **Requirement IDs** — R-03 R-06 R-07 R-08 R-09 R-18.
- **Dependencies** — T02. See [Task Plan](../TASK_PLAN.md).
- **Preconditions and inputs** — Completed baseline candidate and scripted E5 variants. Proposed versioned JSON policy and empty approved registry.
- **Output and deliverables** — Explicit mock baseline approval, per-case change evidence, JSON and human report and CI verdicts.
- **Functional requirements** — Append baseline approval record with actor, immutable run/policy digest and predecessor. Pin baseline revision for comparisons. Join case content digest and task protocol. Gate reducer operates over evidence plus thresholds and persists check reasons. API and CLI use common domain and JSON schema. Thin report view surfaces coverage, case IDs, status and trace link if available.
- **Business rules and failure cases** — Resolve concurrent promotions using expected predecessor. Reject mixed modes or altered cohort/evaluator, unless explicitly registered as a different exploratory view. Refuse secret data in artifacts. CI default mock only. No auto promotion.
- **Non-functional requirements** — repeatable evidence, bounded and visible failure states, sanitized artifacts, and applicability consistent with [BRD](../BRD.md) and [test strategy](../testing/test_strategy.md).
- **Acceptance checks** — A03 A06 A07 A08 A09 A18. See [acceptance matrix](../testing/acceptance_criteria.md).
- **Required tests** — E5 clean/keyless regression/missing baseline or metrics tests, verify compatibility, CI exit 0/10/20/30, JSON and UI parity, old verdict retained after approval supersession, artifact redaction.
- **Approval** — Approve T03 and ADR-03 rules. User separately authorizes mock baseline used in UAT.
- **Out of scope** — capabilities owned by other tasks, publication, unapproved costs and automatic promotion. See [project scope](../PROJECT_SCOPE.md).
- **Documentation updates** — handoff/worklog, task status, and affected contracts or ADRs.

## T00.1 refinement

Core report UI presents status, criteria and evidence and shares gate policy with CLI. T04 completes end-to-end UI acceptance for A.

## T03 implementation refinements

Scope: mock evidence only, keyless, USD 0 actual cost. T04 observability, real targets, advanced statistics and the full dashboard stay out. Requirement IDs are unchanged. CI/CD is part of R-08 ([CI/CD design](../designs/ci_cd_design.md), ADR-11).

- **Baseline approval** — append-only record with scope key, revision, predecessor, experiment, manifest checksum, an immutable evidence snapshot and its digest, actor, reason, purpose (`release-baseline` or `test-fixture-setup`) and timestamp. The request must carry the exact confirmation `approve-baseline` and the expected predecessor. Only a COMPLETED experiment with COMPLETE evidence and no unreconciled cost holds can be approved. Nothing approves automatically. The database trigger also enforces the experiment state, manifest pin and predecessor chain.
- **Comparability** — controlled and must match: evidence version, suite, evidence class, target mode, dataset key and checksum, case ids and content digests, scoring spec version, evaluator version, repeats (gate needs one), max input and output tokens. Declared treatment axes `target` and `prompt` may differ only if the policy lists them in `allowed_changed_axes`. Operational settings (attempts, timeout, concurrency, lease, cap, price table) differ freely and are reported. A different model or scenario is the evaluated variable, not an incompatibility. A metric the candidate never ran is not incompatibility: it is missing evidence (INCONCLUSIVE).
- **Pairing** — by case id within each metric. Classes: regressed (PASS to FAIL), recovered, still passing, still failing, operational regression (valid baseline to TARGET_ERROR, EVALUATOR_ERROR or MISSING), incomparable (baseline not a valid measurement), plus score movement without a status change. Critical cases come from the dataset `critical` flag and are listed by id, including persistent failures. Coverage change, paired delta (recovered minus regressed over valid pairs) and the T01 aggregates for both sides are reported.
- **Gate policy** — versioned JSON, strict schema, immutable once registered (same key and version with different content conflicts). Kinds `fixture` (test data) and `release` (needs `approved_by`, a name the user supplies). No production thresholds are chosen by the project. Rule types: min quality pass rate, max regressed cases, max regression rate, max score drop, min coverage, max coverage drop, no critical regression, max error rate, max simulated cost. A required-evidence check is always added.
- **Verdict** — any FAIL gives FAIL, else any INCONCLUSIVE gives INCONCLUSIVE, else PASS. Threshold comparisons are inclusive and exact on decimal values rounded to 12 places. Unknown cost is INCONCLUSIVE unless a known cost already exceeds the limit. A missing baseline scope is INCONCLUSIVE (exit 20, nothing persisted). An incompatible pair is rejected (API 409, CLI exit 30) and never scored.
- **Release eligibility** — `release_eligible` is true only for PASS with a `release` policy, a `release-baseline` approval and non-mock evidence. All T03 evidence is mock, so it is always false here, with the blockers listed. The gate never promotes a baseline or deploys.
- **Replay** — the report stores the candidate evidence. Replay recomputes verdict and digest from stored baseline evidence, candidate evidence and policy and also checks the live experiment still matches and the baseline evidence digest is intact.
- **Surfaces** — API under `/v1` (policies, baselines, comparisons, gates/evaluate, gate-reports and replay and a view), a CLI with machine-readable JSON, and a thin escaped HTML view. Trace links are shown as unavailable until T04.
