# T13 · Independent System Evaluation & End-to-End Audit

**DONE** (owner acceptance 2026-12-10, with waivers recorded in the worklog; the status text that follows is the earlier one). The keyless audit was executed ([matrix](../testing/t13_acceptance_matrix.md)). Rows that need a real pilot or application are open. No human or third-party review has taken place.

- **Requirement IDs** — R-18 R-19 R-21.
- **Dependencies** — T12. P0-A and P0-B evidence required. P1/P2 have no prerequisite role.
- **Inputs** — Candidate build/revisions, predeclared workload and environments, approved core policy, independently specified Engine Verification Suite, traces and actual pilot receipts. An official EvalBench run requires its own approvals.
- **Outputs** — Full-system acceptance matrix and signed-off disposition, reproducible commands and hashes, raw evidence pointers, sanitized reports, measured latency/throughput/resource usage, benchmark report if run, risks and known limitations.
- **Verification** — Integration and UI/CLI E2E, independent expected values for evaluators and aggregation, baseline/regression/gate replay, crash/cancel/failure injection, budget integrity, data lineage/migrations, Langfuse and outage handling, controlled security verification, performance measurement and authorized real benchmark if available.
- **Acceptance checks** — A18 A19 A21. A19 records a pass/fail/blocked/not-applicable outcome per row with justification and actual result. Required P0 failures or missing evidence block recommendation. Optional EvalBench absence is labeled without reclassifying pilot evidence.
- **Approval** — User authorizes audit, performance criteria/workload and any new spend or external access. Owner independently accepts evidence. [Test strategy](../testing/test_strategy.md)
