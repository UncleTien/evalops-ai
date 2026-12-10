# Project task plan

Dependency-based, no calendar deadlines. T00 is DONE following explicit user acceptance in the T01 authorization message. T01 is DONE following explicit user acceptance in the T02 authorization message (2026-12-07 ICT). T02 is DONE following explicit user acceptance in the T03 authorization message (2026-12-07 ICT). T03 is DONE following explicit user acceptance in the T04 authorization message (2026-12-07 ICT). T04 is DONE and P0-A is ACCEPTED following the owner's conditional acceptance and the completed final checks. The controlled Langfuse Cloud Japan run verified external A10 evidence. T05 is DONE following explicit conditional user acceptance in the T06 authorization message (2026-12-07 ICT), after the final acceptance checks. T06 is BLOCKED (PENDING_USER_ACTION): the keyless implementation is complete and awaits the owner's decision. The owner-approved live pilot ran on 2026-12-09 (12 requests, results in the live verification checklist, with open items), and acceptance is not recorded. The owner's end-to-end completion authorization (2026-12-08) covered T07–T11: T07 is WAITING_CONFIRMATION, T08 is BLOCKED (rubric, human labels and thresholds; the pairwise design was implemented on 2026-12-09, ADR-19), T09 is WAITING_CONFIRMATION, T10 is BLOCKED (no approved data policy) and T11 is BLOCKED (no real cohort, assistant not approved). The owner authorized P0 delivery on 2026-12-08: T12 is BLOCKED (implementation complete and keyless verified, the real pilot is not approved), T13 is BLOCKED (audit executed, required real-pilot rows open) and T14 is BLOCKED (delivery package prepared, depends on accepted T13 evidence). T10/T11 are optional P2. Allowed statuses PROPOSED, NOT_STARTED, READY, IN_PROGRESS, BLOCKED, WAITING_CONFIRMATION, DONE. DONE requires verified evidence and user acceptance.

| Task ID | Task Name | Objective | Dependencies | Deliverables and detailed plan | Priority | Status |
|---|---|---|---|---|---|---|
| T00 | Khởi tạo tài liệu | Research, Markdown và audit | — | [Requirements](requirements/task-00.md) · [Design](designs/task-00.md) | Initialization | DONE |
| T01 | Freeze và kiểm chứng dataset | Import, frozen fixture, scorer deterministic | T00 | [Requirements](requirements/task-01.md) · [Design](designs/task-01.md) | P0-A | DONE |
| T02 | Thực thi mock có ledger | Keyless runner, job state và budget ledger | T01 | [Requirements](requirements/task-02.md) · [Design](designs/task-02.md) | P0-A | DONE |
| T03 | Cổng release và CI từ mock | Baseline approvals, paired report, gate CLI/CI, report view | T02 | [Requirements](requirements/task-03.md) · [Design](designs/task-03.md) | P0-A | DONE |
| T04 | Theo dõi trace từ report | Keyless Core Engine UAT, trace correlation và Langfuse integration | T03 | [Requirements](requirements/task-04.md) · [Design](designs/task-04.md) | P0-A | DONE |
| T05 | Đánh giá application qua HTTP | Restricted black-box HTTP adapter | T04 | [Requirements](requirements/task-05.md) · [Design](designs/task-05.md) | P0-B | DONE |
| T06 | Đánh giá model qua gateway | One approved direct model adapter. Integrate a second only with research justification | T04 | [Requirements](requirements/task-06.md) · [Design](designs/task-06.md) | P0-B | BLOCKED |
| T07 | Đo stability và paired uncertainty | Repeated mock runs, paired inference và stability report | T12 | [Requirements](requirements/task-07.md) · [Design](designs/task-07.md) | P1 | WAITING_CONFIRMATION |
| T08 | Advanced Judge–Human Calibration | Held-out calibration, agreement và bias tests | T07 T12 | [Requirements](requirements/task-08.md) · [Design](designs/task-08.md) | P1 | BLOCKED |
| T09 | Chẩn đoán trace-aware | Synthetic RAG reference application and E6 failure report | T12 | [Requirements](requirements/task-09.md) · [Design](designs/task-09.md) | P1 | WAITING_CONFIRMATION |
| T10 | Online feedback có kiểm duyệt | Opt-in sampled feedback and reviewed dataset promotion proposal | T08 T09 | [Requirements](requirements/task-10.md) · [Design](designs/task-10.md) | P2 | BLOCKED |
| T11 | Báo cáo trade-off và trợ lý tùy chọn | Cohort Pareto report. Optional read-only assistant | T06 T07 | [Requirements](requirements/task-11.md) · [Design](designs/task-11.md) | P2 | BLOCKED |
| T12 | Functional workspace và pilot | Basic Judge/Human Review, dashboard và pilot thực | T05 T06 | [Requirements](requirements/task-12.md) · [Design](designs/task-12.md) | P0-B | BLOCKED |
| T13 | Independent System Evaluation & End-to-End Audit | Xác minh toàn hệ thống và đóng gói evidence nghiệm thu | T12 | [Requirements](requirements/task-13.md) · [Design](designs/task-13.md) | P0 delivery | BLOCKED |
| T14 | Final Documentation, Demo & Portfolio Delivery | Bàn giao hệ thống đã kiểm chứng | T13 | [Requirements](requirements/task-14.md) · [Design](designs/task-14.md) | P0 delivery | BLOCKED |

```mermaid
flowchart LR
  T00 --> T01 --> T02 --> T03 --> T04
  T04 --> T05 --> T12
  T04 --> T06 --> T12
  T12 --> T13 --> T14
  T12 --> T07 --> T08
  T12 --> T08
  T12 --> T09
  T08 --> T10
  T09 --> T10
  T06 --> T11
  T07 --> T11
```

T04 closes the candidate P0-A evidence path once the keyless workflow and separate Langfuse integration checks pass. T05 and T06 are independent branches with separate approvals. T12 closes the candidate P0-B evidence path with both target modes, workspace and approved real pilot. T13 and T14 can proceed after P0-B without P1/P2. Each task requires user authorization and later acceptance. Follow the [Git and GitHub workflow](../AGENTS.md#git-và-github) for feature backups and approved milestones. [Scope](PROJECT_SCOPE.md) · [Acceptance](testing/acceptance_criteria.md) · [Handoff](../handoff.md)
