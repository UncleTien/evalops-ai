# T12 · Functional workspace và pilot

**DONE** (owner acceptance 2026-12-10, with waivers recorded in the worklog; the status text that follows is the earlier one). Authorized by the owner on 2026-12-08. The workspace is implemented and keyless verified. The real pilot and acceptance are outstanding.

- **Requirement IDs** — R-05 R-09 R-14 R-18 R-21.
- **Dependencies** — T05 T06. Both build on accepted A. [Task Plan](../TASK_PLAN.md)
- **Inputs** — Working controlled HTTP and direct model adapters, frozen fixture or separately approved pilot dataset, versioned prompt and rubric, authorized actors and budget.
- **Outputs** — Functional web workspace, advisory Basic Judge, authenticated Human Review, model/app comparison and actual pilot report.
- **Workflow** — From UI import/freeze → configure/pin → estimate → run/cancel → inspect/annotate → explicitly approve baseline → compare/gate → export. Compatible model and app cohorts independently demonstrated. Both real-capable target modes must work. At least one real provider pilot must complete following approved preflight.
- **Rules** — Persist actor, rubric version, criteria, typed judgment, deterministic evidence, audit and usage. Exclude mixed/incompatible cohorts from release gates. Enforce permissions and cap on server. Human review event requires an actual reviewer and does not implicitly update official labels or baseline.
- **Acceptance checks** — A05 A09 A14 A18 A21. Exercise UI-01–UI-04, JUDGE-01, HUMAN-01, PILOT-01, PROV-01–PROV-03 and security cases. [Acceptance](../testing/acceptance_criteria.md)
- **Approval** — Authorize T12, exact provider/model, endpoint, judge and rubric, data rights and budget before real pilot. Actual approval IDs must appear in evidence.
- **Boundaries** — Held-out agreement and bias studies are T08. Trace-aware analysis is T09. Official EvalBench approval is independent.
