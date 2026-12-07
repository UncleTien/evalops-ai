# EvalOps AI

**Unified LLM Evaluation, Observability & Release Reliability Platform**

EvalOps AI là dự án portfolio AI Engineering về câu hỏi phát hành cụ thể: candidate có giữ được chất lượng baseline trên cùng benchmark và trong giới hạn lỗi, latency, cost đã chấp nhận? Nền tảng dự kiến đánh giá trực tiếp LLM và ứng dụng AI, liên kết case lỗi với evidence, đồng thời xuất verdict có thể chạy lại trong CI.

**Trạng thái ngày 2026-12-07:** T00 DONE. T01 DONE (user acceptance, 2026-12-07) và cung cấp dataset registry và deterministic evaluation API cho Engine Verification Suite. Official EvalBench, target execution và release pipeline thuộc các checkpoint sau.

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

## Chạy T01 local

Cần Python 3.13, uv và PostgreSQL local. Tạo database dev `evalops_dev` với quyền chạy migrations, rồi cài dependencies từ lockfile vào `.venv`.

```sh
uv sync --locked --no-install-project
cp .env.example .env
```

Điền `EVALOPS_DATABASE_URL` trong `.env` với URL PostgreSQL local và `EVALOPS_OPERATOR_TOKEN` bằng token riêng tối thiểu 32 ký tự. Có thể dùng `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))'` để tạo token. Giữ `.env` trên máy cục bộ với quyền file phù hợp. File `.env.example` chỉ chứa cấu hình mẫu. Với Unix socket non-default, URL có dạng `postgresql+psycopg:///evalops_dev?host=/path/to/socket&port=55432`. Đặt URL trong dấu nháy nếu sử dụng `.env` như shell script.

```sh
set -a
. ./.env
set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
```

Gửi `Authorization: Bearer <operator_token>` qua API local. Xem request shape tại `/docs`. Không đưa token vào Git, report, command history hoặc ảnh demo.

| API | Contract |
|---|---|
| `POST /v1/datasets/imports` | JSON có `dataset_key`, `title`, `format`, `content`, tùy chọn `metadata` và `mode`. Preview trả 200 với checksum/warnings. Commit atomic trả 201 với version mới. |
| `GET /v1/datasets`, `GET /v1/datasets/{dataset_key}` | Tìm dataset và lịch sử version theo `limit`/`offset`. |
| `GET /v1/dataset-versions/{id}` | Đọc manifest, metadata và kết quả kiểm checksum. |
| `POST /v1/dataset-versions/{id}/freeze` | Gửi `expected_checksum`. Mismatch trả 409. Retry cùng checksum trả cùng frozen version. |
| `POST /v1/evaluations/deterministic` | Gửi `dataset_version_id`, `metrics` và `evidence` theo case ID. Nhận frozen fixture versions và trả per-case results, coverage, macro mean và status counts. |

JSON import dùng array. JSONL dùng một object mỗi dòng nonblank. CSV cần header `id,task_type,input,expected,split,source_family`, có thể thêm `context,critical,difficulty,metadata`. Các ô `expected`, `critical` và `metadata` dùng JSON. Dùng fixture dưới `tests/fixtures` để xem QA/extraction contracts. Giới hạn 500 dòng và 1.000.000 byte cho nội dung import. Lỗi trả code và vị trí khi áp dụng. [T01 design](docs/designs/task-01.md)

### Chạy test

Tạo **database PostgreSQL mới, trống và dùng riêng cho test**, tên bắt đầu bằng `evalops_test`. Suite migration có bước downgrade trong database này. Đặt `EVALOPS_TEST_DATABASE_URL` riêng với database dev.

```sh
.venv/bin/python -m pytest -m 'not postgres' -q
EVALOPS_TEST_DATABASE_URL=postgresql+psycopg:///evalops_test_t01 .venv/bin/python -m pytest -q
```

Mỗi lần chạy full suite cần database test trống mới. [Fixture provenance và oracle](tests/fixtures/README.md)


## Git workflow

`main` lưu các milestone đã nghiệm thu. Task được cấp phép dùng nhánh `feat/tXX-description` từ `main` đã đồng bộ. Dùng `fix/description` và `docs/description` khi phù hợp. Commits theo Conventional Commits tiếng Anh. Soát workspace và index trước commit, kiểm chứng test và acceptance criteria, rồi push nhánh được phép lên GitHub Private để review. Sau xác nhận của người dùng, ghi DONE và mới tích hợp vào `main`. Điều kiện chuyển Public gồm final security audit, license/provenance review và phê duyệt riêng. [Chi tiết quy trình](AGENTS.md#git-và-github)
