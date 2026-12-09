# Database design, initialization and migrations

PostgreSQL 16. Models are in `evalops/*models.py`, `database.py`, `execution.py`; the schema is created only by Alembic.

```mermaid
erDiagram
  dataset ||--o{ dataset_version : has
  dataset_version ||--o{ experiment : pins
  experiment ||--|| job : runs
  experiment ||--|| budget_account : funds
  experiment ||--o{ work_item : contains
  work_item ||--o{ attempt : tries
  attempt ||--o{ budget_event : moves
  experiment ||--o{ baseline_approval : approved_as
  baseline_approval ||--o{ gate_report : compared_by
  work_item ||--o{ review_event : reviewed_by
  experiment ||--o{ judge_run : judged_by
  judge_run ||--o{ judge_attempt : scores
  judge_config ||--o{ judge_run : frozen_for
  judge_run ||--o{ calibration_study : studied_by
  calibration_study ||--o{ calibration_label : collects
  attempt ||--o{ stage_evidence : traced_by
  feedback_policy ||--o{ feedback_item : stores
  feedback_policy ||--o{ feedback_receipt : counts
  experiment ||--o{ pair_study : compared_in
  pair_study ||--o{ pair_label : collects
  pair_study ||--o{ pair_adjudication : settles
  feedback_item ||--o| content_erasure : erased_by
```

`analysis_report` stores each analysis with its configuration, result and digest. `audit_event`, `prompt_version`, `target_version`, `rubric_version`, `budget_approval`, `observation` and `dispatch_checkpoint` complete the schema.

## Rules enforced by the database

- Frozen datasets and experiment manifests cannot change.
- Budget and judge accounts change only through ledger events; oversubscription is refused by constraint.
- Job, attempt, checkpoint and feedback states move only along allowed transitions.
- Reviews, approvals, audit events, analyses, stage records, labels, adjudications, studies, policies and receipts are append-only. The one exception is an audited redaction of a content column (ADR-18).
- A judge configuration moves only `DRAFT` to `FROZEN` to `SUPERSEDED`, its content and checksum are immutable from the freeze on, its freeze and supersede times come from the database clock, and at most one version per key is `FROZEN`. A judge run's configuration columns and a settled judge opinion cannot change, and a run that names a configuration must match a frozen one.
- Feedback content can only be removed, never rewritten, and a row is never deleted.

A database superuser can disable triggers. They protect against application bugs and ordinary access, not against an administrator.

## Initialize an empty database

```sh
test -f .env || .venv/bin/python scripts/gen_env.py
docker compose up -d postgres
set -a; . ./.env; set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic check
```

## Migrations

| Revision | Adds |
|---|---|
| `0001_t01` | dataset registry and freeze guard |
| `0002_t02` | experiments, jobs, attempts, ledger |
| `0003_t03` to `0005_t041` | baselines and gates, observations, export hardening |
| `0006_t06` to `0008_t06_checkpoint` | provider cost provenance, overrun, dispatch checkpoint |
| `0009_t12_workspace`, `0010_t12_review` | workspace records, judge, approvals. 0010 can refuse an obsolete development database, see [recovery](limitations.md#migration-0010-and-duplicated-judge-approvals) |
| `0011_t07_t11` | analyses, stage evidence, calibration, feedback, judge perturbation, attempt index |
| `0012_t10_receipt` | submission receipts |
| `0013_t10_erasure` | `content_erasure` audit records, guards that admit only audited redaction (ADR-18). Downgrade refused after any erasure |
| `0014_t08_pairwise` | pairwise studies, labels, adjudications, both-orders judge columns. Downgrade refused once a study or pairwise judge run exists |
| `0015_t08_judge_config` | frozen judge configurations, guards on judge runs and settled opinions, run reference columns. Downgrade refused once a configuration exists |

Migrations apply in order and only add. A downgrade is refused once it would discard evidence: roll forward, or restore a backup. For a new migration, add models, import the module in `migrations/env.py`, write the revision with its guards and a refusing downgrade, update `HEAD` in `tests/test_t06_migrations.py`, and run `alembic check`.

## Backup and restore

```sh
docker compose exec -T postgres pg_dump -U evalops -Fc evalops_dev > backup.dump
docker compose exec -T postgres createdb -U evalops evalops_restored
docker compose exec -T postgres pg_restore -U evalops -d evalops_restored --exit-on-error < backup.dump
```

Restore into a new database, check it, then point `EVALOPS_DATABASE_URL` at it. A dump holds case content and outputs: store it like the data it contains. Expired feedback removed after a backup is still present in that backup.
