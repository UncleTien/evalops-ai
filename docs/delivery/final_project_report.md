# EvalOps AI: final project report

## 1. Overview

EvalOps AI is a solo-built platform for evaluating LLM systems and deciding whether a candidate may replace an approved baseline. This report describes branch `feat/t12-functional-workspace`, code build `6a22f02`.

**Evidence level: keyless, plus one small live pilot.** The pilot (owner-approved, 2026-12-09, 12 requests on six synthetic cases) is not a model-quality result and is not accepted. No real external application has been evaluated and no benchmark has been run.

## 2. Problem

Teams change prompts, models and application code and cannot show what got better or worse, what it cost, or why a release was approved.

## 3. Objectives

Reproducible evaluation over frozen data; case-level evidence; money that cannot be silently overspent or reported as zero; explicit, replayable release decisions; human oversight; and honest statistics that state when evidence is too weak.

## 4. Architecture

Modular monolith, PostgreSQL as store and job queue, one worker with fenced leases, a web workspace and a CLI over the same domain services. [Diagrams](architecture.md), [database](database.md), [decisions](../DECISIONS.md).

## 5. Modules

Datasets, evaluators, runner and ledger, release gates, local tracing, HTTP and model adapters, workspace with roles, approvals, reviews and advisory judge, and five study modules: stability and paired uncertainty, judge calibration and pairwise human evaluation, trace-aware diagnosis, governed feedback, trade-off analysis. [Module audit](final_project_audit.md).

## 6. Workflow

Import → freeze with checksum → configure target and prompt → estimate and cap → (approve budget) → run → inspect cases and traces → review or judge → approve a baseline explicitly → compare → gate → replay and export. Analyses read the same finished evidence and never change it.

## 7. Technology

Python 3.13, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL 16.15, React, TypeScript, Vite, Playwright, uv, Docker Compose, GitHub Actions.

## 8. AI and LLM integration

One provider contract (OpenRouter chat completions) and one HTTP application contract. Exact approved endpoints and models, pinned DNS, no redirects, no retry or fallback for models. Typed handling of timeout, rate limit, refusal, truncation, invalid output and missing usage. Verified against stand-ins only. The judge is a separate, budgeted, advisory run whose output is parsed against a strict schema; case content is data, with no tools.

## 9. Evaluation methodology

- Deterministic metrics: exact match, normalized exact match, schema validity, field accuracy. Missing and failed evidence is never scored as zero quality by guesswork.
- Gates: versioned rules over paired cases; any FAIL fails, otherwise any INCONCLUSIVE.
- Studies: Wilson 95% intervals; exact McNemar with Holm correction; seeded bootstrap over cases or source families, omitted with fewer than five units; strict majority over planned repeats; agreement (exact, Cohen and linear weighted kappa, mean absolute error, Spearman), undefined values left undefined; stage attribution with abstention; Pareto dominance without a composite score.
- [Protocol](../evaluation/evaluation_protocol.md), [metrics](../evaluation/metrics_definition.md). The Engine Verification Suite checks the engine; the EvalBench benchmark does not exist yet.

## 10. Observability

A local span hierarchy written in the same transaction as the business change, allowlisted metadata without prompt or output text, optional explicit export. A telemetry failure never changes a result.

## 11. Security and reliability

Server-side roles, constant-time token comparison, egress deny by default, secrets by alias, redaction of feedback and judge text, database guards for immutability and the ledger, intent before send, fenced recovery, no resend of ambiguous work. [Security guide](security.md).

## 12. Testing results

701 pytest tests passed with 92% coverage, 25 browser tests passed, Ruff, mypy and migration checks clean, dependency audits clean, empty-database and clean-clone verification done. All local. [Acceptance report](../testing/final_acceptance_report.md).

## 13. Performance

Descriptive measurements on one laptop with no approved target. Largest dataset (500 cases): export about 50 to 100 ms, stability about 55 ms, paired analysis about 0.25 s at 2,000 resamples and 1.6 to 2 s at 20,000. Throughput varied up to three times between sessions. [Report](performance_report.md).

## 14. Cost methodology

Integer micro-USD. Worst case reserved before each send from the pinned price table; settlement from reported usage; unknown cost held at the full reservation; cost above the reservation recorded as overrun and dispatch halted. Provenance is kept: simulated, provider reported, computed, reconciled, unknown. The judge has its own ledger. Local accounting is not an invoice and cannot limit a provider's charge. Actual spend of this project's verification: **USD 0** of inference.

## 15. Limitations

[Known limitations](limitations.md). Most important: no real inference; no independent review; one worker; static tokens; pattern-based redaction; synthetic diagnosis; no packaged deployment.

## 16. Future work

Run the approved pilot; collect blind human labels and set thresholds; build the official benchmark; evaluate a permissioned application; user accounts and deployment packaging.

## 17. Completion status

**C. PARTIALLY COMPLETE.**

The required product path (T01 to T05 accepted; T06 and T12 to T14 implemented keyless) and the core of T07 to T11 are implemented and locally verified. It is not classified higher because:

- T08 has the swapped-pair, position, self-preference and adjudication mechanisms (ADR-19), exercised only with a scripted judge and synthetic labels. Its judge configuration is frozen and checksummed before held-out labels open (ADR-20, added after the build above). It still needs an approved rubric, thresholds, independent validation and human labels.
- The optional assistant of T11 was not built. It needs separate approval.
- Packaged deployment does not exist.

Independently of those gaps, external verification (acceptance of the real-provider pilot, a real application, human labels) is blocked. GitHub Actions passed on the pushed commits, as recorded in the final acceptance report. No task from T06 onward is accepted.
