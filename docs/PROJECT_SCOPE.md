# Project scope

T00.1 confirms the two P0 checkpoints and priority groups below. Task details, narrower implementation cuts and acceptance mechanics remain proposed. [BRD](BRD.md) · [Task Plan](TASK_PLAN.md)

| Priority | Deliverables | Dependencies and complexity |
|---|---|---|
| **P0-A · Core Engine** | Dataset import/version/freeze, deterministic engine, mock target, runner/job lifecycle, budget ledger, explicitly approved baseline, case regression, JSON gates, CLI/CI, Langfuse integration and core report UI. T01–T04. | Medium/high because crash boundaries, fencing and budget consistency need independent verification. Complete the keyless dataset-to-report workflow with a local trace sink and mock target. Verify actual Langfuse transport and deep links in a separate approved integration environment. |
| **P0-B · Functional AI Platform** | Direct LLM with ≥1 approved provider, controlled HTTP, immutable prompt snapshot or versioning, basic LLM Judge and Human Review, model/app comparisons, functional dashboard and approved real inference pilot. T05, T06, T12. | High. A independently accepted before integration. HTTP needs authorized endpoint and egress. Live calls need provider/model, price/usage, data permissions and budget. T12 integrates both target modes and reviewer flow. |
| **P1 · Advanced Evaluation & Reliability** | Repeats, flaky detection, paired statistics, advanced Judge–Human calibration, trace-aware RAG and advanced failure analysis. T07–T09. | Adds repeat cost, trace instrumentation and held-out reviewer capacity. Core product acceptance can proceed after B independently. |
| **P2 · Optional Extensions** | Online evaluation, feedback loop, Pareto, read-only analysis agent. MCP and LangGraph are optional implementation candidates. T10–T11. | Consent/retention, valid cohort and useful agent workflow are prerequisites. Neither technology is a dependency of the core. |
| **P0 delivery** | Independent system evaluation and acceptance (T13), followed by docs, deployment/demo instructions and portfolio handoff (T14). | Start after B. P1/P2 are outside the dependency path. |
| **Out of scope** | Public multi-tenancy, multi-region/K8s, training/fine-tuning, arbitrary egress, replacing Langfuse, unvalidated composite leaderboard and automatic promotion/release. | Keeps evidence and operation manageable. |

## Proposed cuts that preserve B

- One approved provider and initially one model. Compare model configurations or prompt snapshots within a compatible cohort and app versions within an app cohort. Cross-mode comparison is permitted only if scope and evidence are compatible. Real inference pilot must finish with recorded evidence before B can pass. A separately approved pilot dataset can prove functionality while official EvalBench is pending.
- One bounded HTTP contract and one authorized app endpoint for acceptance. Trace-aware RAG stays P1. B Judge uses one advisory rubric, typed output and no tool access. Human Review uses one append-only review flow. Agreement and bias studies stay P1.
- Group dashboard functions into existing pages and reuse shared filters and evidence panels. Trace inspection uses local status and Langfuse deep links. P0 Analytics is descriptive. [UI design](designs/ui_ux_design.md)

If approval, pricing, actual trace export or safe HTTP topology is unavailable, record the affected checkpoint evidence as BLOCKED or incomplete and preserve the scope. A keyless demo establishes Engine acceptance evidence. P0 product completion requires B. T13 validates integrated behavior and T14 delivers the verified package. Changes to confirmed scope require review and synchronization of BRD, ADRs, tests and handoff.
