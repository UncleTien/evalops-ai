# Portfolio summary

## EvalOps AI

A self-hosted platform that decides, with reproducible evidence, whether a candidate AI system may replace an approved baseline. Designed and built independently from its own requirements and verification plan, with AI coding assistants.

**What it does:** freezes evaluation datasets by checksum, runs scripted, HTTP or model targets under a budget ledger, scores each case deterministically, compares a candidate with an explicitly approved baseline, applies versioned gate policies, and replays every verdict. A web workspace adds human review, an advisory judge, budget approvals and an audit trail.

**Engineering highlights, each backed by tests in this repository**

- Crash-safe execution: fenced leases and intent-before-send, so a killed worker never resends a request (verified by killing the process mid-request).
- Money-safe accounting: integer micro-USD, append-only ledger enforced by database triggers, unknown cost held rather than assumed free, cost above a reservation recorded as an overrun that halts dispatch.
- Staged execution: a database-enforced dispatch checkpoint with audited, idempotent resume.
- Deny-by-default egress: exact allowlists, DNS pinning with TLS identity checks, no redirects.
- Replayable releases: canonical checksums and pure gate functions give the same digest from the CLI and the API.

**Stack:** Python 3.13, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL 16, React, TypeScript, Vite, Playwright, Docker, GitHub Actions.

**Evidence level:** keyless, plus one small live pilot. Verification uses fixtures, scripted mocks and loopback stand-ins. The single live pilot (12 requests to two models on six synthetic cases) is not a quality result and is not accepted. No real application was evaluated, and no benchmark was run.

## CV-ready description

> **EvalOps AI — LLM evaluation and release-reliability platform** (personal project)
> - Built a self-hosted evaluation and release-gate platform (Python, FastAPI, PostgreSQL, React/TypeScript) with versioned datasets, deterministic scoring, baseline comparison and replayable PASS/FAIL/INCONCLUSIVE gates.
> - Designed crash-safe job execution (fenced leases, intent-before-send) and an append-only budget ledger with database-enforced invariants, including overrun handling and a persistent dispatch checkpoint.
> - Implemented a provider-aware model gateway and HTTP target adapter with deny-by-default, DNS-pinned egress, verified against local stand-ins.
> - Verified with 650+ automated tests (91% statement coverage), browser end-to-end tests and a black-box system audit; all keyless.

Use only the claims above. Do not describe model quality results, production traffic, throughput capacity or sustained real-provider operation: there is no evidence for them. The only real-provider evidence is the small pilot described above.

## Talking points

1. Why unknown cost is held instead of recorded as zero, and what an overrun means.
2. How a paused run once became impossible to resume, how it was reproduced first, and the narrow fix.
3. Why the judge and human reviews are stored beside results and never feed the gate.
4. What would be needed to claim the first real result: owner-approved data, models, budget and a live verification checklist.
