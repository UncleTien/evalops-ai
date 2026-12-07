# EvalOps AI

**Unified LLM Evaluation, Observability & Release Reliability Platform**

EvalOps AI là dự án portfolio AI Engineering về câu hỏi phát hành cụ thể: candidate có giữ được chất lượng baseline trên cùng benchmark và trong giới hạn lỗi, latency, cost đã chấp nhận? Nền tảng dự kiến đánh giá trực tiếp LLM và ứng dụng AI, liên kết case lỗi với evidence, đồng thời xuất verdict có thể chạy lại trong CI.

**Trạng thái ngày 2026-12-07:** T00, T01 và T02 DONE (user acceptance). T03 (baseline registry, regression engine, quality gate, CI/CD) WAITING_CONFIRMATION. Official EvalBench, target thật và Langfuse thuộc các checkpoint sau.

![CI](https://github.com/UncleTien/evalops-ai/actions/workflows/ci.yml/badge.svg) ![Security](https://github.com/UncleTien/evalops-ai/actions/workflows/security.yml/badge.svg) ![Evaluation gate](https://github.com/UncleTien/evalops-ai/actions/workflows/evaluation-gate.yml/badge.svg)

Badge lấy trạng thái thật từ GitHub Actions. Repository Private nên badge chỉ hiển thị khi đã đăng nhập GitHub.

## Thiết kế đề xuất

P0-A Core Engine chạy keyless từ dataset đã freeze đến mock evaluation, trace correlation, baseline có duyệt, gate và report. P0-B Functional AI Platform cần direct LLM qua một provider đã duyệt, controlled HTTP, prompt snapshots, basic Judge/Human Review, web workspace và real pilot đã duyệt ngân sách. P1 bổ sung repeats, paired statistics, advanced calibration và trace-aware RAG. P2 dành cho online feedback, Pareto và trợ lý read-only tùy chọn. Final audit và portfolio delivery theo sau P0-B, độc lập với P1/P2.

Kiến trúc đã xác nhận về định hướng là Python modular monolith, FastAPI/Pydantic, PostgreSQL/SQLAlchemy/Alembic, React/Vite/TypeScript, một background worker và DB-backed queue, Langfuse, custom evaluation và JSON gate.

## Tài liệu

- [AGENTS](AGENTS.md), [Handoff](handoff.md), [Worklog](worklog.md)
- [BRD](docs/BRD.md), [Scope](docs/PROJECT_SCOPE.md), [Task Plan](docs/TASK_PLAN.md), [Architecture](docs/ARCHITECTURE.md), [Decisions](docs/DECISIONS.md)
- [Reference analysis](docs/research/reference_project_analysis.md), [Competitive analysis](docs/research/competitive_analysis.md), [Feature gaps](docs/research/feature_gap_analysis.md), [Sources](docs/research/references.md)
- [Benchmark design](docs/evaluation/benchmark_design.md), [Evaluation protocol](docs/evaluation/evaluation_protocol.md), [Metrics](docs/evaluation/metrics_definition.md), [Experiment plan](docs/evaluation/experiment_plan.md)
- [Test strategy](docs/testing/test_strategy.md), [Acceptance & traceability](docs/testing/acceptance_criteria.md)
- [Functional workspace UX](docs/designs/ui_ux_design.md)
- `docs/requirements/` và `docs/designs/` có cặp tài liệu cho từng task trong [Task Plan](docs/TASK_PLAN.md).

Nghiên cứu kiến trúc và quy trình từ [abhishekharis/ai-evalops](https://github.com/abhishekharis/ai-evalops) và các tài liệu sơ cấp được dẫn trong Sources. EvalOps AI sẽ tự thiết kế và triển khai. Giới hạn nghiên cứu hiện tại gồm dependency runtime của reference, không có số đo benchmark và chưa có provider/model hay data source được duyệt.

## Chạy local (T01 + T02)

Cần Python 3.13, uv và Docker Engine (Docker Compose v2). PostgreSQL dev chạy trong container `evalops-postgres`, dữ liệu nằm trong named volume `evalops_pgdata`, port chỉ bind `127.0.0.1:55433`.

```sh
uv sync --locked --no-install-project
.venv/bin/python scripts/gen_env.py      # tạo .env (mode 600) với mật khẩu và operator token ngẫu nhiên, không ghi đè .env có sẵn
docker compose up -d postgres            # chờ trạng thái healthy: docker compose ps
set -a; . ./.env; set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current      # 0002_t02 (head)
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
.venv/bin/python -m evalops.worker       # terminal khác: một background worker (cần cùng biến môi trường)
```

`.env` bị Git bỏ qua. `.env.example` chỉ có tên biến và placeholder. Image được ghim bằng version và digest (`postgres:16.15-alpine@sha256:7218…`, ADR-10). Có thể ghi đè bằng `EVALOPS_POSTGRES_IMAGE`. Nếu đã có `.env` cũ, đặt thêm `EVALOPS_POSTGRES_PASSWORD` và URL tương ứng theo `.env.example`. Dừng service bằng `docker compose stop postgres`. Không dùng `docker compose down -v` vì lệnh đó xóa volume dữ liệu. Data directory PostgreSQL native cũ (nếu còn) không bị chương trình này chạm tới.

Gửi `Authorization: Bearer <operator_token>` qua API local. Xem request shape tại `/docs`. Không đưa token vào Git, report, command history hoặc ảnh demo.

| API | Contract |
|---|---|
| `POST /v1/datasets/imports` | JSON có `dataset_key`, `title`, `format`, `content`, tùy chọn `metadata` và `mode`. Preview trả 200 với checksum/warnings. Commit atomic trả 201 với version mới. |
| `GET /v1/datasets`, `GET /v1/datasets/{dataset_key}` | Tìm dataset và lịch sử version theo `limit`/`offset`. |
| `GET /v1/dataset-versions/{id}` | Đọc manifest, metadata và kết quả kiểm checksum. |
| `POST /v1/dataset-versions/{id}/freeze` | Gửi `expected_checksum`. Mismatch trả 409. Retry cùng checksum trả cùng frozen version. |
| `POST /v1/evaluations/deterministic` | Gửi `dataset_version_id`, `metrics` và `evidence` theo case ID. Nhận frozen fixture versions và trả per-case results, coverage, macro mean và status counts. |

JSON import dùng array. JSONL dùng một object mỗi dòng nonblank. CSV cần header `id,task_type,input,expected,split,source_family`, có thể thêm `context,critical,difficulty,metadata`. Các ô `expected`, `critical` và `metadata` dùng JSON. Dùng fixture dưới `tests/fixtures` để xem QA/extraction contracts. Giới hạn 500 dòng và 1.000.000 byte cho nội dung import. Lỗi trả code và vị trí khi áp dụng. [T01 design](docs/designs/task-01.md)

### T02: mock experiment, job queue và budget ledger

Tất cả dưới `/v1`, cần Bearer operator token. POST body là JSON (kể cả cancel: gửi `{}`). Kết quả mock luôn gắn `evidence_class: mock-simulated`, không phải chất lượng model. Tiền tệ là USD, lưu bằng số nguyên micro-USD, hiển thị bằng chuỗi decimal chính xác. T02 không gọi mạng hay LLM, `actual_billed_micro` luôn bằng 0.

| API | Contract |
|---|---|
| `POST /v1/experiments/estimate` | Cùng body với create. Trả cận trên chi phí (`worst_case_total_micro`), `fully_funded`, số attempt cap có thể tài trợ. Không ghi gì vào database. |
| `POST /v1/experiments` | Header `Idempotency-Key` bắt buộc. Body: `name`, `dataset_version_id` (phải FROZEN), `metrics`, `target` (scripted-mock + `scenario`, `receipt_lookup`), `execution`, `budget.cap_micro_usd`. 202 + `Location`. Cùng key và cùng body trả 200 cùng experiment. Body khác trả 409 `idempotency_conflict`. Cap nhỏ hơn một attempt trả 422 `budget_below_one_attempt`. |
| `GET /v1/experiments/{id}` | Manifest bất biến, checksum, job state, tiến độ, tóm tắt budget. |
| `GET /v1/experiments/{id}/cases` | Work item phân trang kèm attempts, output, usage, latency, cost và provenance, evaluation. |
| `GET /v1/experiments/{id}/budget` | Số dư và toàn bộ ledger events. |
| `GET /v1/experiments/{id}/report` | Evidence tổng hợp cho T03: dataset identity, evaluator version, aggregates theo metric và repeat, cases, budget. |
| `POST /v1/experiments/{id}/cancel` | QUEUED thành CANCELLED ngay. RUNNING thành CANCEL_REQUESTED: dừng dispatch mới, attempt đang bay vẫn được settle. Gọi lại là idempotent. |
| `POST /v1/experiments/{id}/attempts/{attempt_id}/reconcile` | Operator giải quyết một hold (timeout, ambiguous, usage không báo). `actual_micro_usd` bỏ trống nghĩa là xác nhận không bị tính phí. Chỉ một lần cho mỗi attempt. |

Scenario kinds: `correct`, `incorrect`, `fixed`, `invalid_json`, `schema_violation`, `missing_usage`, `timeout`, `execution_error`, `provider_error`, `rate_limit`. Scenario chọn script theo `case_id`, `repeat_index` và số attempt nên kết quả lặp lại được. Ví dụ body nằm trong `tests/t02_helpers.py`.

Job state: `QUEUED → RUNNING → COMPLETED | FAILED | INTERRUPTED`, `RUNNING → CANCEL_REQUESTED → CANCELLED | INTERRUPTED`, `QUEUED → CANCELLED`. `COMPLETED` có `completion` `COMPLETE` hoặc `PARTIAL` (budget cạn). `INTERRUPTED` nghĩa là còn dispatch mơ hồ không thể chứng minh, không gửi lại tự động.


### T03: baseline, regression và release gate

Hai pipeline khác nhau: **Platform CI/CD** kiểm tra mã nguồn EvalOps AI, **AI Evaluation CI/CD** dùng EvalOps AI làm cổng release cho ứng dụng AI. Chi tiết, branch protection và lộ trình: [CI/CD design](docs/designs/ci_cd_design.md).

| API | Contract |
|---|---|
| `POST /v1/gate-policies`, `GET /v1/gate-policies/{key}/{version}` | Đăng ký policy JSON có version, bất biến. `kind` là `fixture` (dữ liệu test) hoặc `release` (cần `approved_by` do người dùng cung cấp). Dự án không tự chọn ngưỡng production. |
| `POST /v1/baselines`, `GET /v1/baselines/{scope}`, `GET /v1/baseline-approvals/{id}` | Approval append-only: cần `actor`, `reason`, `purpose`, `expected_predecessor_id` và `confirm: "approve-baseline"`. Chỉ experiment COMPLETED/COMPLETE mới được duyệt. Không bao giờ tự động duyệt. Race trả 409 `predecessor_conflict`. |
| `POST /v1/comparisons` | So sánh theo case và kiểm tra compatibility, không ghi dữ liệu. |
| `POST /v1/gates/evaluate` | `scope_key` hoặc `baseline_approval_id`, `candidate_experiment_id`, `policy_key`, `policy_version`. Trả report có `verdict`, `exit_code`, từng rule với expected/actual, reasons, missing evidence. Cùng đầu vào trả lại report cũ. Cặp không tương thích trả 409 `incompatible_comparison`. Chưa có baseline trả INCONCLUSIVE. |
| `GET /v1/gate-reports/{id}`, `POST .../replay`, `GET .../view` | Đọc, tính lại từ evidence bất biến, và xem HTML. |

CLI (`python -m evalops.cli`, JSON trên stdout): `dataset load`, `policy register`, `experiment run`, `baseline approve`, `gate evaluate --json-out --html-out`, `gate replay`. Exit code: **0 PASS, 10 FAIL, 20 INCONCLUSIVE, 30 cấu hình sai, so sánh bị từ chối hoặc lỗi hệ thống**. Chỉ 0 là release gate thành công. PASS với policy `fixture` trên evidence mock luôn có `release_eligible: false` kèm lý do.

Chạy cổng keyless local giống CI: `.venv/bin/python scripts/ci_release_gate.py setup --out /tmp/gate && .venv/bin/python scripts/ci_release_gate.py gate pass --out /tmp/gate`. Lint: `.venv/bin/ruff check .`.

### Chạy test

Test dùng **database PostgreSQL mới, trống, tên bắt đầu bằng `evalops_test`**. Suite T02 tự tạo và xóa database `evalops_test_t02_*` trên server của `EVALOPS_DATABASE_URL` (cần quyền CREATE DATABASE, container dev đã có). Suite T01 cần `EVALOPS_TEST_DATABASE_URL` trỏ tới database trống mới, tạo bằng script.

```sh
set -a; . ./.env; set +a
.venv/bin/python -m pytest -m 'not postgres' -q
export EVALOPS_TEST_DATABASE_URL=$(.venv/bin/python scripts/new_test_db.py)
.venv/bin/python -m pytest -q
```

Mỗi lần chạy full suite cần database test trống mới. CI chạy cùng lệnh với PostgreSQL service tạm thời. [Fixture provenance và oracle](tests/fixtures/README.md)


## Git workflow

`main` lưu các milestone đã nghiệm thu. Task được cấp phép dùng nhánh `feat/tXX-description` từ `main` đã đồng bộ. Dùng `fix/description` và `docs/description` khi phù hợp. Commits theo Conventional Commits tiếng Anh. Soát workspace và index trước commit, kiểm chứng test và acceptance criteria, rồi push nhánh được phép lên GitHub Private để review. Sau xác nhận của người dùng, ghi DONE và mới tích hợp vào `main`. Điều kiện chuyển Public gồm final security audit, license/provenance review và phê duyệt riêng. [Chi tiết quy trình](AGENTS.md#git-và-github)
