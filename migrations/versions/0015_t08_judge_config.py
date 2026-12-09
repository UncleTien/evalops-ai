"""T08: frozen judge configurations, and database guards on the judge evidence that references them."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015_t08_judge_config"
down_revision = "0014_t08_pairwise"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "judge_config",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("config_key", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("frozen_by", sa.String(120)),
        sa.Column("frozen_at", TS),
        sa.Column("superseded_by_id", sa.Uuid(), sa.ForeignKey("judge_config.id", ondelete="RESTRICT")),
        sa.Column("superseded_at", TS),
        sa.UniqueConstraint("config_key", "version", name="uq_judge_config_version"),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="ck_judge_config_checksum"),
        sa.CheckConstraint(
            "(state = 'DRAFT' AND frozen_at IS NULL AND frozen_by IS NULL AND superseded_at IS NULL) OR "
            "(state = 'FROZEN' AND frozen_at IS NOT NULL AND frozen_by IS NOT NULL AND superseded_at IS NULL) OR "
            "(state = 'SUPERSEDED' AND frozen_at IS NOT NULL AND frozen_by IS NOT NULL AND superseded_at IS NOT NULL "
            "AND superseded_by_id IS NOT NULL)", name="ck_judge_config_lifecycle"),
    )
    op.create_index("uq_judge_config_one_frozen", "judge_config", ["config_key"], unique=True,
                    postgresql_where=sa.text("state = 'FROZEN'"))
    # The times come from the database, so a freeze cannot be backdated before a held-out report.
    op.execute("""
        CREATE FUNCTION guard_judge_config() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'DRAFT' THEN RAISE EXCEPTION 'a judge configuration starts as DRAFT'; END IF;
                RETURN NEW;
            END IF;
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'judge configurations are never deleted'; END IF;
            IF (NEW.id, NEW.config_key, NEW.version, NEW.created_by, NEW.created_at)
               IS DISTINCT FROM (OLD.id, OLD.config_key, OLD.version, OLD.created_by, OLD.created_at) THEN
                RAISE EXCEPTION 'judge configuration identity is immutable';
            END IF;
            IF OLD.state = 'DRAFT' AND NEW.state = 'DRAFT' THEN RETURN NEW; END IF;
            IF (NEW.content, NEW.checksum) IS DISTINCT FROM (OLD.content, OLD.checksum) THEN
                RAISE EXCEPTION 'a frozen judge configuration is immutable';
            END IF;
            IF OLD.state = 'DRAFT' AND NEW.state = 'FROZEN' THEN
                NEW.frozen_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF OLD.state = 'FROZEN' AND NEW.state = 'SUPERSEDED'
               AND (NEW.frozen_by, NEW.frozen_at) IS NOT DISTINCT FROM (OLD.frozen_by, OLD.frozen_at) THEN
                NEW.superseded_at := clock_timestamp();
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'invalid judge configuration transition % -> %', OLD.state, NEW.state;
        END $$;
    """)
    op.execute("CREATE TRIGGER judge_config_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON judge_config "
               "FOR EACH ROW EXECUTE FUNCTION guard_judge_config()")
    op.execute("CREATE TRIGGER judge_config_guard_truncate BEFORE TRUNCATE ON judge_config "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")

    op.add_column("judge_run", sa.Column("judge_config_id", sa.Uuid(),
                                         sa.ForeignKey("judge_config.id", ondelete="RESTRICT")))
    op.add_column("judge_run", sa.Column("config_checksum", sa.String(64)))
    op.create_check_constraint("ck_judge_run_config", "judge_run", "(judge_config_id IS NULL) = (config_checksum IS NULL)")
    op.execute("""
        CREATE FUNCTION guard_judge_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.judge_config_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM judge_config c WHERE c.id = NEW.judge_config_id AND c.state = 'FROZEN'
                       AND c.checksum = NEW.config_checksum AND c.content->'profile' = NEW.profile
                       AND c.content->'rubric'->>'id' = NEW.rubric_id::text
                       AND c.content->'parameters'->>'perturbation' = NEW.perturbation) THEN
                    RAISE EXCEPTION 'a judge run must match a frozen judge configuration';
                END IF;
                RETURN NEW;
            END IF;
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'judge runs are never deleted'; END IF;
            IF (NEW.experiment_id, NEW.rubric_id, NEW.profile, NEW.checksum, NEW.perturbation, NEW.pair_experiment_id,
                NEW.judge_config_id, NEW.config_checksum, NEW.created_by, NEW.created_at)
               IS DISTINCT FROM (OLD.experiment_id, OLD.rubric_id, OLD.profile, OLD.checksum, OLD.perturbation,
                OLD.pair_experiment_id, OLD.judge_config_id, OLD.config_checksum, OLD.created_by, OLD.created_at) THEN
                RAISE EXCEPTION 'the configuration of a judge run is immutable';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER judge_run_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON judge_run "
               "FOR EACH ROW EXECUTE FUNCTION guard_judge_run()")
    # A settled opinion cannot be rewritten. The rationale stays editable for audited erasure.
    op.execute("""
        CREATE FUNCTION guard_judge_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND (OLD.settled_at IS NULL OR
               (NEW.judge_run_id, NEW.work_item_id, NEW.swapped, NEW.status, NEW.score, NEW.preference, NEW.settled_at)
               IS NOT DISTINCT FROM
               (OLD.judge_run_id, OLD.work_item_id, OLD.swapped, OLD.status, OLD.score, OLD.preference, OLD.settled_at))
            THEN RETURN NEW; END IF;
            RAISE EXCEPTION 'a settled judge opinion is immutable';
        END $$;
    """)
    op.execute("CREATE TRIGGER judge_attempt_guard_rows BEFORE UPDATE OR DELETE ON judge_attempt "
               "FOR EACH ROW EXECUTE FUNCTION guard_judge_attempt()")


def downgrade() -> None:
    """Refused once a configuration exists. Roll forward or restore a backup."""
    if op.get_bind().execute(sa.text("SELECT count(*) FROM judge_config")).scalar_one():
        raise RuntimeError("0015_t08_judge_config downgrade refused: judge configurations exist")
    op.execute("DROP TRIGGER judge_attempt_guard_rows ON judge_attempt")
    op.execute("DROP TRIGGER judge_run_guard_rows ON judge_run")
    op.execute("DROP FUNCTION guard_judge_attempt()")
    op.execute("DROP FUNCTION guard_judge_run()")
    op.drop_constraint("ck_judge_run_config", "judge_run")
    op.drop_column("judge_run", "config_checksum")
    op.drop_column("judge_run", "judge_config_id")
    op.drop_table("judge_config")
    op.execute("DROP FUNCTION guard_judge_config()")
