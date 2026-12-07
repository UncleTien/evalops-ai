"""T04 local trace evidence and external export state."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_t04"
down_revision = "0003_t03"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "observation",
        sa.Column("experiment_id", sa.Uuid(), sa.ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("observation_id", sa.String(16), primary_key=True),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("trace_id", sa.String(32), nullable=False),
        sa.Column("parent_observation_id", sa.String(16)),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("level", sa.String(8), nullable=False),
        sa.Column("status_code", sa.String(48)),
        sa.Column("start_time", TS, nullable=False),
        sa.Column("end_time", TS),
        sa.Column("attributes", postgresql.JSONB(), nullable=False),
        sa.Column("redactions", sa.Integer(), nullable=False),
        sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("seq", name="uq_observation_seq"),
        sa.CheckConstraint("trace_id ~ '^[a-f0-9]{32}$' AND observation_id ~ '^[a-f0-9]{16}$'", name="ck_observation_ids"),
        sa.CheckConstraint("parent_observation_id IS NULL OR parent_observation_id ~ '^[a-f0-9]{16}$'", name="ck_observation_parent"),
        sa.CheckConstraint("level IN ('DEFAULT','WARNING','ERROR')", name="ck_observation_level"),
        sa.CheckConstraint("kind IN ('experiment','job','work_item','attempt','evaluation','event')", name="ck_observation_kind"),
        sa.CheckConstraint("end_time IS NULL OR end_time >= start_time", name="ck_observation_times"),
        sa.CheckConstraint("jsonb_typeof(attributes) = 'object'", name="ck_observation_attributes"),
    )
    op.create_index("ix_observation_experiment", "observation", ["experiment_id", "seq"])
    op.create_table(
        "telemetry_export",
        sa.Column("experiment_id", sa.Uuid(), primary_key=True),
        sa.Column("observation_id", sa.String(16), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_class", sa.String(32)),
        sa.Column("next_attempt_at", TS),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["experiment_id", "observation_id"], ["observation.experiment_id", "observation.observation_id"],
                                ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('PENDING','RETRY','SUBMITTED','CONFIRMED','FAILED_TERMINAL')", name="ck_export_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_export_attempts"),
    )
    op.create_index("ix_telemetry_export_status", "telemetry_export", ["experiment_id", "status"])
    # Evidence is immutable apart from closing an open observation once. Identity, parentage and start never change.
    op.execute("""
        CREATE FUNCTION guard_observation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION 'Observations are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                RETURN NEW;
            END IF;
            IF OLD.end_time IS NOT NULL
               OR (NEW.experiment_id, NEW.observation_id, NEW.seq, NEW.trace_id, NEW.parent_observation_id, NEW.kind,
                   NEW.name, NEW.start_time)
                  IS DISTINCT FROM
                  (OLD.experiment_id, OLD.observation_id, OLD.seq, OLD.trace_id, OLD.parent_observation_id, OLD.kind,
                   OLD.name, OLD.start_time) THEN
                RAISE EXCEPTION 'An observation can only be closed once' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER observation_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON observation "
               "FOR EACH ROW EXECUTE FUNCTION guard_observation()")
    op.execute("CREATE TRIGGER observation_guard_truncate BEFORE TRUNCATE ON observation "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_observation()")


def downgrade() -> None:
    op.drop_table("telemetry_export")
    op.drop_table("observation")
    op.execute("DROP FUNCTION guard_observation()")
