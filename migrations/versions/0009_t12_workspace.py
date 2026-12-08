"""T12 workspace: audit trail, prompt and target versions, budget approvals, reviews and the advisory judge."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_t12_workspace"
down_revision = "0008_t06_checkpoint"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
APPEND_ONLY = ("audit_event", "prompt_version", "target_version", "rubric_version", "budget_approval",
               "budget_revocation", "experiment_approval", "review_event", "judge_budget_event")


def _pk() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def _fk(target: str) -> sa.ForeignKey:
    return sa.ForeignKey(target, ondelete="RESTRICT")


def _now(name: str = "created_at") -> sa.Column:
    return sa.Column(name, TS, nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "audit_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("subject_type", sa.String(32), nullable=False),
        sa.Column("subject_id", sa.String(128), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        _now("at"),
    )
    op.create_table(
        "prompt_version", _pk(),
        sa.Column("prompt_id", sa.String(80), nullable=False), sa.Column("version", sa.String(80), nullable=False),
        sa.Column("system", sa.Text()), sa.Column("template", sa.Text(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False), sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),
    )
    op.create_table(
        "target_version", _pk(),
        sa.Column("target_key", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False), sa.Column("profile", postgresql.JSONB(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False), sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.UniqueConstraint("target_key", "version", name="uq_target_version"),
        sa.CheckConstraint("mode IN ('mock','http','llm')", name="ck_target_version_mode"),
    )
    op.create_table(
        "rubric_version", _pk(),
        sa.Column("rubric_key", sa.String(80), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("criteria", sa.Text(), nullable=False), sa.Column("scale_min", sa.Integer(), nullable=False),
        sa.Column("scale_max", sa.Integer(), nullable=False), sa.Column("pass_score", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False), sa.Column("created_by", sa.String(120), nullable=False), _now(),
        sa.UniqueConstraint("rubric_key", "version", name="uq_rubric_version"),
        sa.CheckConstraint("scale_min < scale_max AND pass_score BETWEEN scale_min AND scale_max", name="ck_rubric_scale"),
    )
    op.create_table(
        "budget_approval", _pk(),
        sa.Column("scope", sa.String(12), nullable=False), sa.Column("subject_digest", sa.String(64), nullable=False),
        sa.Column("estimate_digest", sa.String(64), nullable=False), sa.Column("cap_micro", sa.BigInteger(), nullable=False),
        sa.Column("max_requests", sa.Integer(), nullable=False), sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False), sa.Column("expires_at", TS, nullable=False), _now(),
        sa.CheckConstraint("scope IN ('experiment','judge') AND cap_micro > 0 AND max_requests > 0", name="ck_approval_bounds"),
    )
    op.create_table(
        "budget_revocation",
        sa.Column("approval_id", sa.Uuid(), _fk("budget_approval.id"), primary_key=True),
        sa.Column("actor", sa.String(120), nullable=False), sa.Column("reason", sa.String(200), nullable=False), _now(),
    )
    op.create_table(
        "experiment_approval",
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), primary_key=True),
        sa.Column("approval_id", sa.Uuid(), _fk("budget_approval.id"), nullable=False), _now(),
        sa.UniqueConstraint("approval_id", name="uq_approval_single_use"),
    )
    op.create_table(
        "review_event", _pk(),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("work_item_id", sa.Uuid(), _fk("work_item.id"), nullable=False),
        sa.Column("rubric_id", sa.Uuid(), _fk("rubric_version.id"), nullable=False),
        sa.Column("rubric_key", sa.String(80), nullable=False),
        sa.Column("verdict", sa.String(8), nullable=False), sa.Column("score", sa.Integer()),
        sa.Column("rationale", sa.Text(), nullable=False), sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("predecessor_id", sa.Uuid(), _fk("review_event.id")), _now(),
        sa.CheckConstraint("verdict IN ('PASS','FAIL','UNSURE') AND length(trim(rationale)) > 0", name="ck_review_content"),
    )
    op.create_index("uq_review_one_successor", "review_event", ["predecessor_id"], unique=True,
                    postgresql_where=sa.text("predecessor_id IS NOT NULL"))
    op.create_index("uq_review_one_root", "review_event", ["work_item_id", "rubric_key"], unique=True,
                    postgresql_where=sa.text("predecessor_id IS NULL"))
    op.create_table(
        "judge_run", _pk(),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("rubric_id", sa.Uuid(), _fk("rubric_version.id"), nullable=False),
        sa.Column("profile", postgresql.JSONB(), nullable=False), sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("approval_id", sa.Uuid(), _fk("budget_approval.id")),
        sa.Column("state", sa.String(16), nullable=False), sa.Column("terminal_reason", sa.String(48)),
        sa.Column("fence", sa.Integer(), nullable=False, server_default="0"), sa.Column("lease_expires_at", TS),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("cap_micro", sa.BigInteger(), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("spent_micro", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("held_micro", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("overrun_micro", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(120), nullable=False), _now(), sa.Column("finished_at", TS),
        sa.CheckConstraint("state IN ('QUEUED','RUNNING','COMPLETED','FAILED','CANCELLED')", name="ck_judge_state"),
        sa.CheckConstraint("cap_micro > 0 AND reserved_micro >= 0 AND spent_micro >= 0 AND held_micro >= 0 "
                           "AND overrun_micro >= 0 AND reserved_micro + spent_micro + held_micro <= cap_micro",
                           name="ck_judge_budget"),
    )
    op.create_table(
        "judge_attempt", _pk(),
        sa.Column("judge_run_id", sa.Uuid(), _fk("judge_run.id"), nullable=False),
        sa.Column("work_item_id", sa.Uuid(), _fk("work_item.id"), nullable=False),
        sa.Column("state", sa.String(12), nullable=False), sa.Column("status", sa.String(20)),
        sa.Column("score", sa.Integer()), sa.Column("rationale", sa.Text()), sa.Column("evidence_refs", postgresql.JSONB()),
        sa.Column("usage", postgresql.JSONB()), sa.Column("response_meta", postgresql.JSONB()),
        sa.Column("reserved_micro", sa.BigInteger(), nullable=False), sa.Column("cost_micro", sa.BigInteger()),
        sa.Column("cost_provenance", sa.String(12)), _now(), sa.Column("settled_at", TS),
        sa.UniqueConstraint("judge_run_id", "work_item_id", name="uq_judge_attempt_item"),
        sa.CheckConstraint("state IN ('INTENT','DONE','AMBIGUOUS')", name="ck_judge_attempt_state"),
        sa.CheckConstraint("status IS NULL OR status IN ('SCORED','REFUSED','TIMEOUT','INVALID_OUTPUT','EVALUATOR_ERROR',"
                           "'UNAVAILABLE','BUDGET_BLOCKED')", name="ck_judge_attempt_status"),
    )
    op.create_table(
        "judge_budget_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("judge_run_id", sa.Uuid(), _fk("judge_run.id"), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), _fk("judge_attempt.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("d_reserved", sa.BigInteger(), nullable=False), sa.Column("d_spent", sa.BigInteger(), nullable=False),
        sa.Column("d_held", sa.BigInteger(), nullable=False), sa.Column("d_overrun", sa.BigInteger(), nullable=False),
        _now(),
        sa.CheckConstraint("kind IN ('RESERVE','SETTLE','HOLD','RELEASE','OVERRUN')", name="ck_judge_event_kind"),
        sa.UniqueConstraint("attempt_id", "kind", name="uq_judge_event_once"),
    )
    op.execute("""
        CREATE FUNCTION apply_judge_budget_event() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE judge_run SET reserved_micro = reserved_micro + NEW.d_reserved, spent_micro = spent_micro + NEW.d_spent,
                   held_micro = held_micro + NEW.d_held, overrun_micro = overrun_micro + NEW.d_overrun
             WHERE id = NEW.judge_run_id;
            RETURN NULL;
        END $$;
    """)
    op.execute("CREATE TRIGGER judge_budget_event_apply AFTER INSERT ON judge_budget_event "
               "FOR EACH ROW EXECUTE FUNCTION apply_judge_budget_event()")
    for table in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        op.execute(f"CREATE TRIGGER {table}_guard_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")


def downgrade() -> None:
    """Refused once any decision evidence exists: reviews, approvals, rubrics, judge runs, prompt and target versions.

    The access trail (audit_event) does not block a rollback, it is dropped with the schema. Back up first."""
    bind = op.get_bind()
    tables = ("prompt_version", "target_version", "rubric_version", "budget_approval", "review_event",
              "judge_run")
    total = bind.execute(sa.text("SELECT " + " + ".join(f"(SELECT count(*) FROM {t})" for t in tables))).scalar_one()
    if total:
        raise RuntimeError("0009_t12_workspace downgrade refused: workspace evidence exists")
    for table in ("judge_budget_event", "judge_attempt", "judge_run", "review_event", "experiment_approval",
                  "budget_revocation", "budget_approval", "rubric_version", "target_version", "prompt_version",
                  "audit_event"):
        op.drop_table(table)
    op.execute("DROP FUNCTION apply_judge_budget_event()")
