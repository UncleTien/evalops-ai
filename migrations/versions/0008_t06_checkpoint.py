"""T06.3 persistent dispatch checkpoint: PAUSED jobs, dispatch allowance and an audited resume."""

import sqlalchemy as sa
from alembic import op

revision = "0008_t06_checkpoint"
down_revision = "0007_t06_overrun"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
OLD_RUNNING = "(OLD.state = 'RUNNING' AND NEW.state IN ('RUNNING','CANCEL_REQUESTED','COMPLETED','FAILED','INTERRUPTED'))"
NEW_RUNNING = ("(OLD.state = 'RUNNING' AND NEW.state IN ('RUNNING','CANCEL_REQUESTED','COMPLETED','FAILED','INTERRUPTED','PAUSED'))\n"
               "                OR (OLD.state = 'PAUSED' AND NEW.state IN ('PAUSED','QUEUED','CANCELLED'))")


def _rewrite_job_guard(forward: bool) -> None:
    definition = op.get_bind().execute(sa.text("SELECT pg_get_functiondef('guard_job'::regproc)")).scalar_one()
    source, target = (OLD_RUNNING, NEW_RUNNING) if forward else (NEW_RUNNING, OLD_RUNNING)
    if source not in definition:
        raise RuntimeError("guard_job has an unexpected definition")
    op.execute(definition.replace(source, target))


def upgrade() -> None:
    op.create_table(
        "dispatch_checkpoint",
        sa.Column("experiment_id", sa.Uuid(), sa.ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("dispatch_limit", sa.Integer(), nullable=False),
        sa.Column("allowance", sa.Integer(), nullable=False),
        sa.Column("resumes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("dispatch_limit >= 1 AND allowance >= dispatch_limit AND resumes >= 0",
                           name="ck_checkpoint_bounds"),
    )
    op.create_table(
        "checkpoint_resume",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("experiment_id", sa.Uuid(), sa.ForeignKey("experiment.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("resume_no", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("dispatched_at_resume", sa.Integer(), nullable=False),
        sa.Column("allowance_before", sa.Integer(), nullable=False),
        sa.Column("allowance_after", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("experiment_id", "resume_no", name="uq_checkpoint_resume_no"),
        sa.UniqueConstraint("experiment_id", "idempotency_key", name="uq_checkpoint_resume_key"),
        sa.CheckConstraint("length(trim(actor)) > 0 AND length(trim(reason)) > 0 AND allowance_after > allowance_before",
                           name="ck_checkpoint_resume_audit"),
    )
    op.execute("""
        CREATE FUNCTION guard_dispatch_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION 'Dispatch checkpoints are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.allowance <> NEW.dispatch_limit OR NEW.resumes <> 0 THEN
                    RAISE EXCEPTION 'A checkpoint starts at its dispatch limit' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF NEW.experiment_id <> OLD.experiment_id OR NEW.dispatch_limit <> OLD.dispatch_limit
               OR NEW.created_at <> OLD.created_at OR NEW.allowance <= OLD.allowance OR NEW.resumes <> OLD.resumes + 1 THEN
                RAISE EXCEPTION 'A checkpoint changes only by one audited resume that raises the allowance'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER dispatch_checkpoint_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON dispatch_checkpoint "
               "FOR EACH ROW EXECUTE FUNCTION guard_dispatch_checkpoint()")
    op.execute("CREATE TRIGGER dispatch_checkpoint_guard_truncate BEFORE TRUNCATE ON dispatch_checkpoint "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_dispatch_checkpoint()")
    op.execute("CREATE TRIGGER checkpoint_resume_guard_rows BEFORE UPDATE OR DELETE ON checkpoint_resume "
               "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
    op.execute("CREATE TRIGGER checkpoint_resume_guard_truncate BEFORE TRUNCATE ON checkpoint_resume "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")
    # The admission boundary. Whatever the application does, an attempt cannot be created beyond the allowance.
    op.execute("""
        CREATE FUNCTION enforce_dispatch_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE allowed integer; used integer;
        BEGIN
            SELECT allowance INTO allowed FROM dispatch_checkpoint WHERE experiment_id = NEW.experiment_id FOR UPDATE;
            IF NOT FOUND THEN
                RETURN NEW;
            END IF;
            SELECT count(*) INTO used FROM attempt
             WHERE experiment_id = NEW.experiment_id AND state <> 'ABANDONED_UNSENT';
            IF used >= allowed THEN
                RAISE EXCEPTION 'The dispatch checkpoint allows % attempts and % exist', allowed, used
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER attempt_dispatch_checkpoint BEFORE INSERT ON attempt "
               "FOR EACH ROW EXECUTE FUNCTION enforce_dispatch_checkpoint()")
    op.drop_constraint("ck_job_state", "job", type_="check")
    op.create_check_constraint(
        "ck_job_state", "job",
        "state IN ('QUEUED','RUNNING','CANCEL_REQUESTED','PAUSED','COMPLETED','FAILED','CANCELLED','INTERRUPTED')")
    _rewrite_job_guard(True)


def downgrade() -> None:
    """Refused once any checkpoint exists: its allowance and resume audit are execution evidence. Roll forward or
    restore the backup taken before the upgrade."""
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT (SELECT count(*) FROM dispatch_checkpoint) + (SELECT count(*) FROM checkpoint_resume)"
                            " + (SELECT count(*) FROM job WHERE state = 'PAUSED')")).scalar_one():
        raise RuntimeError("0008_t06_checkpoint downgrade refused: checkpoint evidence exists")
    _rewrite_job_guard(False)
    op.drop_constraint("ck_job_state", "job", type_="check")
    op.create_check_constraint(
        "ck_job_state", "job",
        "state IN ('QUEUED','RUNNING','CANCEL_REQUESTED','COMPLETED','FAILED','CANCELLED','INTERRUPTED')")
    op.execute("DROP TRIGGER attempt_dispatch_checkpoint ON attempt")
    op.execute("DROP FUNCTION enforce_dispatch_checkpoint()")
    op.drop_table("checkpoint_resume")
    op.drop_table("dispatch_checkpoint")
    op.execute("DROP FUNCTION guard_dispatch_checkpoint()")
