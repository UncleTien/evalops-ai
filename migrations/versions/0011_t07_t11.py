"""T07-T11: stored analysis artifacts, stage evidence, calibration studies, online feedback and an attempt index."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011_t07_t11"
down_revision = "0010_t12_review"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
APPEND_ONLY = ("analysis_report", "stage_evidence", "calibration_study", "calibration_label", "feedback_policy")


def _fk(target: str) -> sa.ForeignKey:
    return sa.ForeignKey(target, ondelete="RESTRICT")


def _now(name: str = "created_at") -> sa.Column:
    return sa.Column(name, TS, nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    # Ledger views, analytics and checkpoints all read attempts by experiment.
    op.create_index("ix_attempt_experiment", "attempt", ["experiment_id"])
    op.add_column("judge_run", sa.Column("perturbation", sa.String(12), nullable=False, server_default="none"))
    op.create_check_constraint("ck_judge_perturbation", "judge_run", "perturbation IN ('none','verbose')")
    op.create_table(
        "analysis_report",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.CheckConstraint("kind IN ('stability','paired','pareto','diagnosis','calibration','judge-consistency')",
                           name="ck_analysis_kind"),
    )
    op.create_table(
        "stage_evidence",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), _fk("attempt.id"), nullable=False),
        sa.Column("app_identity", sa.String(170), nullable=False),
        sa.Column("trace_id", sa.String(64), nullable=False),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("evidence_pointer", sa.String(160), nullable=False),
        sa.Column("observed_at", TS, nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.UniqueConstraint("attempt_id", "stage", "status", "evidence_pointer", name="uq_stage_evidence"),
        sa.CheckConstraint("stage IN ('retrieval','context','generation','tool','parser')", name="ck_stage_name"),
        sa.CheckConstraint("status IN ('ok','empty','error','missed_evidence','dropped_evidence')", name="ck_stage_status"),
    )
    op.create_index("ix_stage_evidence_experiment", "stage_evidence", ["experiment_id"])
    op.create_table(
        "calibration_study",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("judge_run_id", sa.Uuid(), _fk("judge_run.id"), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("held_out_percent", sa.Integer(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.CheckConstraint("held_out_percent BETWEEN 0 AND 100", name="ck_calibration_split"),
    )
    op.create_table(
        "calibration_label",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("study_id", sa.Uuid(), _fk("calibration_study.id"), nullable=False),
        sa.Column("work_item_id", sa.Uuid(), _fk("work_item.id"), nullable=False),
        sa.Column("reviewer", sa.String(120), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(500)), _now(),
        sa.UniqueConstraint("study_id", "work_item_id", "reviewer", name="uq_calibration_label"),
    )
    op.create_table(
        "feedback_policy",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(300), nullable=False),
        sa.Column("sample_percent", sa.Integer(), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.UniqueConstraint("name", "version", name="uq_feedback_policy"),
        sa.CheckConstraint("sample_percent BETWEEN 0 AND 100 AND retention_days BETWEEN 1 AND 365 AND daily_limit BETWEEN 1 AND 10000",
                           name="ck_feedback_policy"),
    )
    op.create_table(
        "feedback_item",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("policy_id", sa.Uuid(), _fk("feedback_policy.id"), nullable=False),
        sa.Column("source_digest", sa.String(64), nullable=False),
        sa.Column("consent_ref", sa.String(160), nullable=False),
        sa.Column("input", sa.Text()), sa.Column("output", sa.Text()), sa.Column("context", sa.Text()),
        sa.Column("redactions", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("expected_answer", sa.Text()),
        sa.Column("decided_by", sa.String(120)), sa.Column("decided_at", TS), sa.Column("decision_reason", sa.String(300)),
        sa.Column("proposed_version_id", sa.Uuid(), _fk("dataset_version.id")),
        _now(), sa.Column("expires_at", TS, nullable=False),
        sa.UniqueConstraint("policy_id", "source_digest", name="uq_feedback_source"),
        sa.CheckConstraint("status IN ('QUARANTINED','APPROVED','REJECTED','PROMOTED','EXPIRED')", name="ck_feedback_status"),
    )
    # Content can only disappear, never change. Decisions move forward only. Rows are never deleted.
    op.execute("""
        CREATE FUNCTION guard_feedback_item() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE','TRUNCATE') THEN
                RAISE EXCEPTION 'Feedback items keep a tombstone' USING ERRCODE = '23514';
            END IF;
            IF (NEW.input IS NOT NULL AND NEW.input IS DISTINCT FROM OLD.input)
               OR (NEW.output IS NOT NULL AND NEW.output IS DISTINCT FROM OLD.output)
               OR (NEW.context IS NOT NULL AND NEW.context IS DISTINCT FROM OLD.context)
               OR NEW.consent_ref <> OLD.consent_ref OR NEW.policy_id <> OLD.policy_id
               OR NEW.source_digest <> OLD.source_digest OR NEW.expires_at <> OLD.expires_at THEN
                RAISE EXCEPTION 'Feedback content and provenance are immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.status <> OLD.status AND NOT (
                (OLD.status = 'QUARANTINED' AND NEW.status IN ('APPROVED','REJECTED','EXPIRED'))
                OR (OLD.status = 'APPROVED' AND NEW.status IN ('PROMOTED','EXPIRED'))
                OR (OLD.status IN ('REJECTED','PROMOTED') AND NEW.status = 'EXPIRED')) THEN
                RAISE EXCEPTION 'Illegal feedback transition % to %', OLD.status, NEW.status USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER feedback_item_guard_rows BEFORE UPDATE OR DELETE ON feedback_item "
               "FOR EACH ROW EXECUTE FUNCTION guard_feedback_item()")
    op.execute("CREATE TRIGGER feedback_item_guard_truncate BEFORE TRUNCATE ON feedback_item "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_feedback_item()")
    for table in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        op.execute(f"CREATE TRIGGER {table}_guard_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")


def downgrade() -> None:
    """Refused once any analysis, label, stage record or feedback item exists. Roll forward or restore a backup."""
    tables = ("analysis_report", "stage_evidence", "calibration_study", "feedback_policy", "feedback_item")
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT " + " + ".join(f"(SELECT count(*) FROM {t})" for t in tables))).scalar_one():
        raise RuntimeError("0011_t07_t11 downgrade refused: analysis or feedback evidence exists")
    for table in ("feedback_item", "feedback_policy", "calibration_label", "calibration_study", "stage_evidence",
                  "analysis_report"):
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_feedback_item()")
    op.drop_constraint("ck_judge_perturbation", "judge_run", type_="check")
    op.drop_column("judge_run", "perturbation")
    op.drop_index("ix_attempt_experiment", "attempt")
