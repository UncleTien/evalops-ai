# Business requirements

EvalOps AI giúp solo developers và AI/release engineers đánh giá model, prompt hoặc app release trên cùng cohort, hiểu case suy giảm, cân đối quality–cost–latency và quyết định CI từ evidence tái lập. Reviewer duyệt Ground Truth, label, baseline và policy theo quyền riêng. Workflow chọn frozen dataset → target/config → estimate & reserve → run → evaluate and trace → review → compare → gate → report/CI.

**CONFIRMED** gồm brief và phạm vi được xác nhận tại T00.1. Priority A/B, functional workspace và hai evaluation suites đã được xác nhận. Chi tiết implementation, limits và data source vẫn cần duyệt. Acceptance/test mapping ở [Acceptance](testing/acceptance_criteria.md).

| ID | Status | Requirement và tín hiệu nghiệm thu | Task |
|---|---|---|---|
| R-00 | CONFIRMED | Documentation-first, evidence-backed reference/competitive research, independent development, approval records, no paid or app work at T00. Audit đầy đủ. | T00 |
| R-01 | PROPOSED | Import JSON/JSONL/CSV có schema/limits, metadata, task/difficulty/critical, Ground Truth, duplicate và review status. Freeze immutable theo version/checksum và split. | T01 |
| R-02 | PROPOSED | Versioned task-specific deterministic evaluators, typed outcome, evidence, N/A và denominator. QA bằng bộ fixture tự tạo. | T01 |
| R-03 | PROPOSED | Target interface và mock deterministic có provenance cho correct/wrong/invalid JSON/schema/timeout/rate limit/provider error/missing usage/inconsistent/regression/budget/telemetry outage qua mock hoặc failure injection. Keyless. | T02–T04,T07 |
| R-04 | PROPOSED | Config snapshot, prompt variables/render validation, batch, bounded concurrency, persisted progress, safe retries, cancellation, bounded concurrency, crash/lease expiry recovery, duplicate dispatch prevention và transaction consistency. | T02 |
| R-05 | PROPOSED | Estimate/rules cho requests, tokens, retries, judge/embedding, atomic concurrent reservations, idempotent settlement và reservation recovery. Cost provenance và unknown. Paid activation theo explicit approval. | T02,T06,T08,T12 |
| R-06 | PROPOSED | Baseline theo scope và revision có explicit user approval. Append-only approvals, immutable experiment và policy evidence. | T03 |
| R-07 | PROPOSED | Case-level paired comparison, critical diffs, compatibility và cohort/missing counts. | T03 |
| R-08 | PROPOSED | Quality Gate as Code, policy version, PASS/FAIL/INCONCLUSIVE, CLI/CI mock chạy keyless, artifact dễ kiểm. Platform CI/CD của chính EvalOps AI (GitHub Actions, ADR-11) tách khỏi AI Evaluation CI/CD, xem [CI/CD design](designs/ci_cd_design.md). | T03 |
| R-09 | PROPOSED | P0-A core report UI và P0-B functional workspace cho import, target/prompt, estimate/run/cancel, review, approvals, compare/gate và export. Descriptive analytics, trace links và UI/CLI parity. | T03,T04,T11,T12 |
| R-10 | PROPOSED | Trace IDs cho experiment/case/generation/evaluator, Langfuse export/score link và degrade có status. Redact by default. | T04 |
| R-11 | PROPOSED | External HTTP adapter cho endpoint được phép, typed mappings, auth secret references, timeout, connection validation, normalized errors và restricted egress. | T05 |
| R-12 | PROPOSED | Direct LLM adapter và configs, capability checks, structure/usage normalization, stable generation identity, optional Langfuse authoring. Provider/model do user chọn. | T06 |
| R-13 | PROPOSED | Repeated evaluation, per-case stability, flaky/infra tách, paired effect và uncertainty với giả định công khai. | T07 |
| R-14 | PROPOSED | Basic advisory Judge và append-only authenticated Human Review ở B, advanced blinded calibration ở P1. | T08,T12 |
| R-15 | PROPOSED | Trace-aware attribution, explicit unavailable evidence, black-box đối chứng cho synthetic reference app. | T09 |
| R-16 | PROPOSED | Online sampled evaluation với opt-in, consent, redaction, retention, cost và review trước dataset revision. | T10 |
| R-17 | PROPOSED | Pareto theo cohort hợp lệ, optional read-only analysis agent tách core. MCP và LangGraph là lựa chọn triển khai P2. | T11 |
| R-18 | CONFIRMED | Protect secrets/logs, approved endpoints, apply least privilege, preserve integrity/audit, protect from untrusted judge inputs, no fabricated Human Review or benchmark, no automatic baseline promotion. | T01–T14 |
| R-19 | CONFIRMED | Independent full-system verification sau P0-B với export evidence, real benchmark khi được duyệt và final acceptance matrix. | T13 |
| R-20 | CONFIRMED | Clean setup, keyless demo, documentation, reproducibility, approved real demo khi có phép và portfolio claims từ actual evidence. | T14 |
| R-21 | CONFIRMED | Engine Verification Suite keyless và EvalBench v1 QA/extraction đo chất lượng thật độc lập. Fixture, mock experiment và real benchmark provenance truy vết được. | T01,T12,T13 |

The status column records the approval state of the requirement text, not implementation. Implementation and acceptance are tracked in [TASK_PLAN](TASK_PLAN.md) and [acceptance criteria](testing/acceptance_criteria.md).

## Non-functional and business rules

- Reproducibility gồm artifacts, hashes và signed-off scope. Provider drift và randomness cần ghi rõ. P0-A demo keyless tái tạo verdict trong clean state. R-00 đến R-10.
- Tính ổn định gồm no duplicate logical outcomes, crash evidence, cancellation stops dispatch, budget checks before send. Báo P50/P95 theo đơn vị và coverage, latency SLO và threshold thật theo môi trường sau khi duyệt. R-04, R-05, R-08, R-09.
- Security/privacy ưu tiên local/private, operator quyền hẹp, defaults không xuất nội dung, giữ credential references, giới hạn tài nguyên, có backup/restore và retention policy trước exposure. R-18.
- Ground Truth, human labels, official freeze và baseline phải có hành động xác nhận của người dùng. Required metric thiếu ⇒ INCONCLUSIVE nếu chưa có known FAIL. Paid calls cần scope duyệt, kể cả retries. R-01, R-05, R-06, R-08, R-14.

## Success, boundaries and open questions

P0-A thành công khi clean fixture → reproducible PASS/FAIL/INCONCLUSIVE, CI chặn verdict ngoài PASS, drill-down tìm đúng critical regression và trace outage được báo mà verdict deterministic còn hợp lệ. P0-B yêu cầu hai target modes, functional workspace, basic human/judge và pilot sau duyệt. T13 và T14 đóng gói acceptance, độc lập với P1/P2. P1 thành công theo từng experiment AC, ghi effects/coverage và hạn chế. Ngoài phạm vi hiện tại gồm public multi-tenancy, generic workflow builder và autonomous release. [Scope](PROJECT_SCOPE.md)

ASSUMPTION: một operator, workload batch nhỏ, dữ liệu synthetic/licensed, local/private. Open decisions về lease/recovery details, trace environment, benchmark domain/language/scale, gate limits/coverage và từng paid provider. [Decisions](DECISIONS.md)
