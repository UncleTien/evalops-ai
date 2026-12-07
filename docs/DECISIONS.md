# Architecture decision records

Approval evidence for the **APPROVED** rows is the user's T00.1 review, 2026-12-07 ICT, §§2–4 and §7. The status covers the exact scope in that row. Open design choices are recorded independently in the next table. T00 acceptance and permission to start T01 are separate user actions.

| ID | Status | Decision and exact approval scope | Reason and consequences |
|---|---|---|---|
| ADR-01 | APPROVED | Python modular monolith, FastAPI, Pydantic, PostgreSQL, SQLAlchemy, Alembic, React, Vite, TypeScript, single background worker and database-backed job queue. | A shared domain implementation with durable state. One DB service to operate. |
| ADR-02 | APPROVED | Langfuse as observability integration. | Reuse trace inspection. The credentialless Core Engine path still needs its own acceptance evidence. |
| ADR-03 | APPROVED | Custom Evaluation Engine, JSON-based Quality Gates, PASS/FAIL/INCONCLUSIVE verdicts and explicit baseline approval. | Release evidence and approval can be reproduced from persisted inputs. |
| ADR-04 | APPROVED | Engine Verification Suite and EvalBench v1 are separate. Initial EvalBench task types are QA and structured information extraction. | Prevents engine oracle results from being mistaken for model quality evidence. |
| ADR-05 | APPROVED | Mock-first and an extensible P0 Checkpoint B with at least one approved provider adapter. | Enables keyless development and requires real platform validation for product P0. |
| ADR-06 | PROPOSED | Controlled HTTP details described below. | Endpoint permission and scope remain separate approvals. |
| ADR-07 | PROPOSED | Measurement and calibration details described below. | Pre-register methods before confirmatory comparisons. |
| ADR-08 | APPROVED in part | Local Git and Private GitHub workflow approved in the repository initialization messages. Original-project license remains open. | Clean history and auditable artifact provenance. |
| ADR-09 | APPROVED | Independent implementation. Reference source, data, UI and test cases excluded from reuse. | Reference evidence remains pinned and bounded by source/test scope. |
| ADR-10 | APPROVED | Docker Compose PostgreSQL for local development: one service, named volume, loopback-only port, healthcheck, secrets from an ignored `.env`. Approved in the T02 authorization message (2026-12-07 ICT). No Redis, Celery or Langfuse deployment. PostgreSQL 16.15 accepted in the T03 authorization message instead of 16.9. Image pinned to `postgres:16.15-alpine@sha256:721873c34ceb9f8d8fc265984940dc982404c105f19ad51be9fdc5970a6080ea` (index digest verified pullable with amd64 and arm64 manifests, server reports 16.15). | One reproducible dev database. Test databases `evalops_test_*` stay separate from `evalops_dev`. The floating tag `16.15-alpine` has since been rebuilt upstream, so the digest, not the tag, is the identity. |
| ADR-11 | APPROVED | GitHub Actions for Platform CI/CD and a keyless AI evaluation gate, authorized in the T03 message (2026-12-07 ICT). Scope: lint, tests on an ephemeral PostgreSQL service, security scans, mock evaluation gate with exit codes 0/10/20/30. Out of scope until separately approved: deploys, image or package publishing, GitHub Releases, scheduled runs, paid services, public visibility. | See [CI/CD design](designs/ci_cd_design.md). Branch protection is unavailable on the current plan. |

## Open design choices and evidence required

| Related ADR | Open proposal | Alternative, trade-off and approval boundary |
|---|---|---|
| ADR-01 | Transactional claim/lease, fencing, work-item identity and conservative budget recovery in [Architecture](ARCHITECTURE.md). | Compare lock granularity and stale-worker behavior on PostgreSQL. Lease TTL, heartbeat, isolation, thresholds and recovery details remain proposed until verified. |
| ADR-02 | Stable IDs, local credentialless sink and Langfuse-compatible export contract. Actual export verification uses an approved isolated Langfuse environment. | SDK vs OTLP, hosted vs private and retention/redaction remain open. Offline evidence validates correlation and mapping. Actual integration evidence validates export and deep links. |
| ADR-03 | Immutable manifests, gate precedence, comparison policy, minimum coverage and critical cases. | Approve threshold values, allowed treatment axes and any future judge gate separately. Keep advisory Basic Judge for B. |
| ADR-04 | Hand-authored or licensed datasets, split by source family, versioned approval. | Public benchmarks improve comparison but require license and contamination review. Size/domain/language/sources/difficulty/labels and official freeze remain open. |
| ADR-05 | One direct SDK pilot, one model by default, immutable prompt snapshots, conservative spend bounds. | LiteLLM/OpenRouter remain options if capability or routing evidence warrants. Provider/model, terms, prices, inference approval, judge choice and cap remain open. |
| ADR-06 | Operator-granted allowlisted HTTPS, constrained request/response mapping, no redirects, restricted egress. | Fixed integration connector is narrower and easier to test. Deployment topology, exact endpoints, data and secret access require approval before calls. |
| ADR-07 | Paired case/cluster methods and advanced held-out judge calibration. | Descriptive deltas alone are simpler and sufficient for B. Statistical effects, sample size, margins, rubric scales and reviewer availability remain open. |
| ADR-08 | Original-project license and deployment remain open. Git workflow below is approved for Private development. | Public release needs a later security, license and dataset provenance review plus user approval. |

## Local Git preparation plan

1. After authorization, initialize a local repository with a proposed `main` default branch. Before staging, inspect the working tree and define ignore policy. Candidate exclusions include `.DS_Store`, local env files other than a sanitized example, Python caches and virtualenv, `node_modules`, build/test outputs, DB files/volumes, logs and ad hoc run exports. Ignore patterns supplement review of staged contents. [Git ignore documentation](https://git-scm.com/docs/gitignore)
2. Commit a documented `.env.example` with names, placeholder values, required/optional status and environment-specific scope when setting up implementation. Store actual secrets outside version control with runtime references. Keep credentials, private dataset paths and telemetry raw payloads out of logs and artifacts. Review index and history policy before publication.
3. Version schemas, manifests, checksums, synthetic fixtures and approved redistributable benchmark subsets when size and rights permit. Keep raw/private/restricted or large artifacts in access-controlled storage with retention, checksums and a sanitized manifest. Publish only approved reports and enumerated datasets with their own metadata and rights.
4. On explicit commit authorization, stage an inspected docs baseline and then small task-scoped commits containing the implementation, tests and corresponding docs. Keep generated outputs out by default. Remote creation, push and deployment require separate permission.
5. For original software, consider **MIT** for a short permissive license or **Apache-2.0** if explicit patent terms are preferred. Confirm software, docs and dataset licensing before adding grant text. License selection does not change the independent implementation boundary. [MIT](https://opensource.org/license/mit) · [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) · [GitHub guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)


## GitHub workflow decision

The user explicitly authorized the Private repository, accurate commits, task branches and push to the verified destination. Accepted milestones go to `main`. Feature branches can be backed up while awaiting acceptance. Use meaningful Conventional Commits. Existing working tree evidence could not recover the complete T00 tree, so the first commit is the current project snapshot, on the T01 feature branch. Establish `main` after T01 acceptance. Preserve history and check remote branch hashes after push. [Working rules](../AGENTS.md#git-và-github)
