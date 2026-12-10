# Owner decision pack

> **Update of 2026-12-10.** After this page was written the owner accepted T06, T12, T13 and T14 (recorded in the worklog), waived the owner UAT and the independent review (neither was performed) and accepted the T06 billing discrepancy as an unexplained risk. Rows below that say these tasks are awaiting acceptance describe the state before that decision. T07 to T11 are still not accepted, and merge, deployment and publication review remain undecided.

This page lists what only the owner can decide or supply before the remaining tasks can be accepted. It decides nothing. No task changes status until the owner records a decision in the worklog. Statuses below are read from [TASK_PLAN](../TASK_PLAN.md) and [DECISIONS](../DECISIONS.md) and must be re-checked when this page is used.

## How to answer

For each item reply with the item number and one of: **ACCEPT**, **REJECT**, **CHANGE** (say what), or **DEFER**. An acceptance is recorded in the worklog with the date and the exact scope. The assistant never marks a task DONE.

## A. Real-provider evidence (T06, T12)

| # | Decision | Evidence to read | Open points |
|---|---|---|---|
| A1 | Accept T06 (live provider path)? | [Live verification checklist](t06_live_verification_checklist.md), [pilot plan](llm_pilot_plan.md), [T06 acceptance summary](t06_acceptance_summary.md) | The pilot ran 12 requests with no error. The account balance fell by 0.000017869 USD while the ledger recorded 0.000072 USD (check the OpenRouter billing page and say whether the difference is acceptable). mistral-nemo reported no serving provider. The optional gate and replay step was not run. Six synthetic cases say nothing about quality. |
| A2 | Is the mistral-nemo model acceptable without a reported serving provider, or must it be replaced? | Checklist item 3 | Replacing it needs a new approved model list and a new pilot. |
| A3 | Approve the optional fixture baseline and comparison in the pilot database (checklist item 13)? | Checklist item 13 | It is a baseline approval in a disposable database, not a promotion for a real scope. |
| A4 | Approve the official EvalBench scope (size, domain, language, sources, labels, freeze)? | ADR-04, [pilot dataset review](t06_pilot_dataset_review.md) | None exists. The engine fixtures and the pilot cases are not EvalBench. |

## B. Statistics and judge calibration (T07, T08)

| # | Decision | Evidence to read | Open points |
|---|---|---|---|
| B1 | Confirm ADR-07 (measurement and calibration methods, pre-registered)? Status: PROPOSED. | [ADR-07](../DECISIONS.md), [task 07 design](../designs/task-07.md) | Sample size, margins, rubric scales and reviewer availability are open. |
| B2 | Accept T07 (stability and paired uncertainty)? Status: WAITING_CONFIRMATION. | [task 07 requirements](../requirements/task-07.md) | Depends on B1. |
| B3 | Approve a rubric and the agreement thresholds. | ADR-19, ADR-20, [task 08 design](../designs/task-08.md) | No rubric or threshold is approved. The owner sets the numbers. |
| B4 | Supply real human labels and reviewers. | [Task 08 requirements](../requirements/task-08.md) | Everything so far uses a scripted judge and synthetic labels. The assistant cannot produce labels. |
| B5 | Approve a paid judge model and budget, if a live judge is wanted. | ADR-20 | Separate from the pilot approval. Held-out labels open only after the configuration is frozen. |
| B6 | Review the ADR-20 freeze rules and decide whether to cap confirmation configurations per held-out set. | [ADR-20](../DECISIONS.md) | A harmless code refactor invalidates frozen configurations, because the source hash is part of the snapshot. |
| B7 | Arrange an independent validation of the calibration. | [Limitations](../delivery/limitations.md) | No human or third-party review has taken place. |

## C. Diagnosis, feedback, trade-offs (T09 to T11)

| # | Decision | Evidence to read | Open points |
|---|---|---|---|
| C1 | Accept T09 (trace-aware diagnosis)? Status: WAITING_CONFIRMATION. | [task 09 requirements](../requirements/task-09.md) | Only a synthetic reference application was used. A permissioned real application does not exist. |
| C2 | Decide privacy, consent, retention and cost policy for online feedback (T10). | [Task 10 requirements](../requirements/task-10.md), ADR-18 | Product and legal review was requested. Erasure does not reach exports, backups, write-ahead logs or provider retention. |
| C3 | Accept T10 once C2 is decided and T08 is done. | | Blocked by T08 and T09. |
| C4 | Accept T11 (trade-off report), and decide separately whether the optional read-only assistant is wanted. | [Task 11 requirements](../requirements/task-11.md) | Depends on T06 and T07. |

## D. Delivery (T12 to T14)

| # | Decision | Evidence to read | Open points |
|---|---|---|---|
| D1 | Run owner acceptance testing (UAT) of the workspace. | [Acceptance matrix](t13_acceptance_matrix.md), [demo](../delivery/demo.md) | UAT-01 has not been done. Chrome only. |
| D2 | Accept T12, then T13, then T14. | [Final acceptance report](final_acceptance_report.md) | T13 and T14 need an independent system evaluation. All reviewers so far were AI agents. No penetration test. |
| D3 | Choose the original-project license. | ADR-08 | **Decided by the owner on 2026-12-10: MIT** (`LICENSE` added). Public release still needs a security and dataset provenance review, which is not decided. |
| D4 | Decide on deployment, TLS, backups and retention. | [Deployment](../delivery/deployment.md), [limitations](../delivery/limitations.md) | None is packaged. Deployment needs explicit approval. |
| D5 | Decide when and whether to merge `feat/t12-functional-workspace` into `main`. | | `main` holds only accepted milestones. The branch has unaccepted tasks. |

## E. Housekeeping the owner may choose

| # | Item | Note |
|---|---|---|
| E1 | Migrate the development database from `0012_t10_receipt` to head `0015_t08_judge_config`. | It touches development data and needs approval. |
| E2 | Keep or remove the pilot container `evalops-pilot-pg` and its volume. | Kept as evidence. Removal is destructive. |
| E3 | Confirm the CI runner architecture. | Needs a one-line workflow change and a push. Still inferred from logs. |

## Suggested order

A1 to A3 (evidence already exists), then B1 and B2, then D1 (UAT). B3 to B5 need real people and decide how much of T08, T10 and T11 can ever be accepted.
