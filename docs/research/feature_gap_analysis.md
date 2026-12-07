# Feature gap analysis

Các khoảng trống dưới đây mô tả workflow và bằng chứng EvalOps AI dự định tự kiểm. Chưa đo availability hoặc superiority theo toàn bộ thị trường. Xem [reference](reference_project_analysis.md), [competitive comparison](competitive_analysis.md) và [scope](../PROJECT_SCOPE.md).

| Existing capability | Proposed evidence | Technical value and complexity | Priority |
|---|---|---|---|
| Reference case comparisons, Promptfoo assertions, Langfuse offline eval | Re-run gate from same manifest, reviewed baseline ID and policy hash, export decisive cases | Auditable CI contract. Medium, DB/report tests | P0 |
| Reference first-pass promotion and previous-run fallback | Explicit approval history and INCONCLUSIVE for unavailable required evidence | Prevent verdict from drifting as runs accumulate. Low/medium | P0 |
| Langfuse/Phoenix trace UI | Authoritative frozen run linked to exported trace, terminal state truthful during outage | Debug from case to observation. Medium integration, no custom trace store | P0 |
| Reference HTTP and scripted demo, multi-provider gateways | Uniform target envelope, mode provenance and activation bounds | Compare like-for-like within declared cohorts. Medium/high network and metering | P0-B actual network/model |
| Reference repeats and aggregate z-test | Distinguish quality variability from infrastructure loss and use paired case-level effects/intervals | Stability and uncertainty on controlled cohorts. Medium | P1 |
| Platform evaluators and human annotation | Blinded judge calibration with held-out checks, order reversal and rubric versioning | Quantifies judge reliability with caveats. High reviewer and API cost | P0-B basic review/judge, P1 calibration |
| Ragas/Phoenix trace metrics | Compare black-box and evidence-based diagnosis on same synthetic app runs | Measures diagnostic coverage, audit attribution. Medium/high instrumentation | P1 |
| Online eval, reports, optional agent | Reviewed failure snapshots, Pareto views or read-only summaries if evidence warrants | Optional. Privacy, spend and feature upkeep | P2 |

Baseline approval, matched case evidence and a keyless release gate carry the portfolio demo. E5 verifies product correctness. E3/E6 test research hypotheses independently when their prerequisites are met.
