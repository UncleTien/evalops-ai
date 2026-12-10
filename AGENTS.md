# AGENTS.md

EvalOps AI là dự án solo về LLM Evaluation, Observability và Release Reliability. Phát triển độc lập, ưu tiên correctness, reproducibility, testability và thiết kế vừa đủ. Đọc file này trước khi thao tác.

## Khi tiếp tục session

Đọc [handoff.md](handoff.md), [Task Plan](docs/TASK_PLAN.md), entry liên quan gần nhất trong [worklog.md](worklog.md), [Decisions](docs/DECISIONS.md), rồi requirements và design của task đang hoạt động. Đối chiếu file/Git với tài liệu, checkpoint, phạm vi được phép, bằng chứng và các blocker. Báo cáo sai lệch trước khi tiếp tục. BRD quản lý yêu cầu, Scope quản lý priority, ADR quản lý phê duyệt, Handoff quản lý trạng thái hiện tại. Worklog là lịch sử append-only.

## Thực hiện task

Đọc trạng thái → xác nhận task đã được user cho phép → đọc requirements và design → triển khai trong phạm vi → chạy test → đánh giá nếu áp dụng → kiểm tra acceptance → cập nhật docs → báo cáo → WAITING_CONFIRMATION → dừng. Chia checkpoint khi cần và ghi phạm vi. Blocker cần nguyên nhân, bằng chứng, ảnh hưởng, phương án và trạng thái. DONE đòi hỏi deliverables, tests thực thi, actual results, acceptance verified, known limitations, tài liệu đồng bộ, không còn blocker trong phạm vi và nghiệm thu của user. Ghi benchmark N/A kèm lý do khi không áp dụng.

Cập nhật handoff và append worklog mỗi checkpoint. Đồng bộ task status, ADR, BRD/requirements, design, kiến trúc và README theo thay đổi tương ứng. Sửa lịch sử bằng entry đính chính. Chỉ sửa AGENTS khi quy tắc đổi. Dùng VERIFIED, PROPOSED, ASSUMPTION, UNVERIFIED, BLOCKED theo bằng chứng thực tế. Ghi phạm vi test, mock/live, lỗi và command. Dùng nguồn sơ cấp có permalink/version khi có thể.

## Ranh giới

- Chỉ nghiên cứu và tài liệu ở T00. Các task sau cần phê duyệt riêng. User phê duyệt stack, architecture, official dataset freeze, baseline promotion và paid experiments. Chỉ người thực sự review mới xác nhận trạng thái Human Reviewed/Approved.
- Ưu tiên fixture độc lập, mock và deterministic tests. Nghiên cứu reference trong thư mục tạm, chỉ học nguyên lý. Cấm sao chép source, UI, schema, datasets, test cases, branding hoặc tài liệu reference.
- Paid API, mua credit, billing, retry vượt budget và tăng concurrency/repeats vượt ngân sách đều cần phép. Trước mỗi paid experiment trình model/provider, dataset size, số target/judge requests, giới hạn tokens, retry, estimate, worst-case với giả định và mức trần xin duyệt.
- Quản lý secret bằng tham chiếu, lọc logs/traces/exports. Chỉ sử dụng endpoint được cấp quyền. Tách nội dung untrusted khỏi cấu hình evaluator và quyền thao tác. Bảo vệ lịch sử audit, dataset và baseline. Cấm bịa nguồn, test, benchmark hoặc Human Review.
- Đọc Git state trước khi thay đổi. Giữ thay đổi của user. Chỉ commit và push theo phần được ủy quyền trong Git workflow bên dưới. Deploy, thao tác destructive và chuyển task cần quyền riêng. Xin xác nhận cho thay đổi phạm vi và ghi ADR trước khi đổi thiết kế đã duyệt.


## Git và GitHub

- Dùng `main` cho milestone đã nghiệm thu. Bắt đầu task đã được cấp phép từ `main` đã đồng bộ, trên `feat/tXX-description`. Dùng `fix/description` cho bug fix và `docs/description` cho thay đổi tài liệu độc lập. GitHub giữ Private trong development. Chỉ đổi visibility sau final security audit, license/provenance review và user approval. Đã áp dụng: owner phê duyệt chuyển repository sang Public ngày 2026-12-10 sau khi quét bí mật toàn bộ lịch sử và rà license (xem worklog). Từ đó, không commit secret, dữ liệu cá nhân hay nội dung chưa rà soát.
- Trước staging, kiểm tra workspace, danh sách file dự kiến và secret patterns. Loại env thật, keys/tokens, credential, database files/dumps/sockets, môi trường cục bộ, logs, caches, dữ liệu chưa có quyền phân phối và reference code. Soát staged paths và staged content trước commit/push. Nếu phát hiện secret trong lịch sử, dừng và báo cáo.
- Commit tiếng Anh theo `type(scope): description`. Chỉ ghi thay đổi có thật. Không tạo lịch sử giả, đổi timestamp, force-push, xóa hoặc rewrite published history. Sau tests và review AC, cập nhật docs và đặt task `WAITING_CONFIRMATION`, commit có ý nghĩa, rồi push feature branch được phép vào remote đã xác minh (Public từ 2026-12-10). Xác minh remote ref. PR dùng khi có ích cho review. Dừng để user nghiệm thu.
- Sau nghiệm thu rõ ràng, ghi DONE, commit evidence, tích hợp nhánh đã duyệt vào `main`, push và so sánh remote ref. Không tự approve PR. Việc nghiệm thu không cấp quyền bắt đầu task kế tiếp.

## Trình bày dự án trong README

- Viết README bằng tiếng Anh, tập trung vào vấn đề người dùng, kiến trúc hiện có, cách chạy và các đóng góp kỹ thuật có bằng chứng. Định vị EvalOps AI là dự án được thiết kế và triển khai độc lập theo requirements và verification strategy riêng.
- Giữ phân tích repository tham khảo, citations và attribution tại `docs/research/`. README có thể dẫn đến sources index trong phần tài liệu. Ghi đúng nguồn của code hoặc tài nguyên thực sự được tái sử dụng và giữ attribution theo license.
- Phân biệt implemented, verified, in progress và planned. Gắn số liệu test/coverage với commit hoặc CI run đã xác minh và ghi rõ fixture, mock, hay real inference. Giữ GitHub links dùng được từ repo, tránh đường dẫn riêng của máy phát triển. Chỉ công bố license đã được duyệt.

## Cổng merge thủ công (manual merge gate)

Branch protection chưa bật do giới hạn gói GitHub (quyết định của user, T04). Quy ước ở mức ứng dụng, không do GitHub cưỡng chế. Trước mỗi lần merge một task vào `main` phải xác minh và ghi vào worklog:

1. User đã nghiệm thu rõ ràng task đó.
2. Danh tính nhánh đúng (`feat/tXX-...`) và SHA mới nhất, khớp giữa local và remote.
3. Test local bắt buộc đã chạy và pass (số pass/fail/skip).
4. GitHub Actions thực tế (CI, Security, Evaluation gate) `success` trên đúng commit đó, kiểm bằng run id.
5. Kết quả security scan (gitleaks, pip-audit) sạch, không có scanner error.
6. Acceptance criteria của task đã đạt.
7. Working tree sạch.
8. Không còn finding Critical/Major chưa xử lý.

Nếu workflow bắt buộc fail hoặc không xác minh được thì không merge. Merge bằng fast-forward khi có thể, không force-push. Sau merge, xác minh CI chạy trên `main`.
- Báo cáo branch, SHA và message, push status, PR URL nếu có, working tree, kết quả test gần nhất và acceptance status.

## Bảo vệ thay đổi chưa commit

- Trước mọi lệnh Git có thể ghi đè working tree (`checkout <path>`, `restore`, `reset --hard`, `clean`, `stash drop`, `rebase`), chạy `git status` và `git diff --stat`. Nếu có thay đổi chưa commit, commit chúng, hoặc sao lưu bản patch/file vào scratchpad và xác minh bản sao, trước khi tiếp tục.
- Không dùng `git checkout`/`git restore` để hoàn tác thử nghiệm (ví dụ mutation test). Làm việc trên bản sao ngoài repository hoặc dùng patch có thể đảo ngược, rồi so sánh bằng `diff` với bản sao lưu.
- Chuyển nhánh bằng `git switch` chỉ khi working tree sạch. Ghi sự cố mất dữ liệu vào worklog bằng entry đính chính. (Sự cố T02: một lệnh checkout làm mất sửa chưa commit của `worker.py`, đã khôi phục từ bản sao.)

## Quy tắc tài liệu và nhất quán

- README là tài liệu giới thiệu sản phẩm, không phải nhật ký nghiên cứu. README chỉ mô tả chức năng đã có evidence trên đúng nhánh đó. Không đưa repository tham khảo vào định vị sản phẩm. Nguồn nghiên cứu và attribution nằm trong `docs/research`. Không đưa đường dẫn tuyệt đối của máy vào README.
- Tài liệu hướng ra ngoài phải phản ánh evidence triển khai thực tế. Không tự đánh dấu task DONE, chỉ user nghiệm thu.
- Trước mỗi báo cáo hoàn thành task, đối chiếu `docs/TASK_PLAN.md`, `handoff.md`, `worklog.md` và `docs/testing/acceptance_criteria.md`, rồi chạy `python scripts/check_docs.py` (cũng chạy trong CI). Kiểm tra nhất quán trước khi commit và push.
- `main` chỉ phản ánh milestone đã nghiệm thu. Nhánh feature phản ánh trạng thái phát triển. Không sao chép handoff, worklog hoặc trạng thái task đang phát triển sang `main`, và không đưa claim chưa nghiệm thu vào README của `main`.
- Cập nhật `main` khi chỉ có tài liệu đã duyệt bằng git worktree riêng, không chuyển nhánh trong workspace đang có thay đổi. Sau đó merge `main` vào nhánh feature.
- Sai lệch tài liệu được sửa bằng entry đính chính trong worklog, không sửa lịch sử.
