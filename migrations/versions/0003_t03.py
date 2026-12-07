"""T03 baseline approvals, gate policies and gate reports, append-only with database-level guards."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_t03"
down_revision = "0002_t02"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
HEX = "'^[a-f0-9]{64}$'"


def upgrade() -> None:
    op.create_table(
        "baseline_approval",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("scope_key", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("predecessor_id", sa.Uuid(), sa.ForeignKey("baseline_approval.id", ondelete="RESTRICT")),
        sa.Column("experiment_id", sa.Uuid(), sa.ForeignKey("experiment.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("manifest_checksum", sa.String(64), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("evidence_digest", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("approved_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("scope_key", "revision", name="uq_baseline_scope_revision"),
        sa.CheckConstraint("revision > 0", name="ck_baseline_revision"),
        sa.CheckConstraint(f"manifest_checksum ~ {HEX} AND evidence_digest ~ {HEX}", name="ck_baseline_digests"),
        sa.CheckConstraint("purpose IN ('release-baseline','test-fixture-setup')", name="ck_baseline_purpose"),
        sa.CheckConstraint("length(trim(actor)) > 0 AND length(trim(reason)) > 0", name="ck_baseline_provenance"),
    )
    op.create_index("uq_baseline_one_successor", "baseline_approval", ["predecessor_id"], unique=True,
                    postgresql_where=sa.text("predecessor_id IS NOT NULL"))
    op.create_table(
        "gate_policy",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("policy_key", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("policy_key", "version", name="uq_gate_policy_version"),
        sa.CheckConstraint(f"checksum ~ {HEX}", name="ck_gate_policy_checksum"),
        sa.CheckConstraint("kind IN ('fixture','release')", name="ck_gate_policy_kind"),
    )
    op.create_table(
        "gate_report",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("baseline_approval_id", sa.Uuid(), sa.ForeignKey("baseline_approval.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("candidate_experiment_id", sa.Uuid(), sa.ForeignKey("experiment.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_id", sa.Uuid(), sa.ForeignKey("gate_policy.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("candidate_evidence", postgresql.JSONB(), nullable=False),
        sa.Column("verdict", sa.String(12), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=False),
        sa.Column("release_eligible", sa.Boolean(), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=False),
        sa.Column("report_digest", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("baseline_approval_id", "candidate_experiment_id", "policy_id", name="uq_gate_report_inputs"),
        sa.CheckConstraint(
            "(verdict = 'PASS' AND exit_code = 0) OR (verdict = 'FAIL' AND exit_code = 10) "
            "OR (verdict = 'INCONCLUSIVE' AND exit_code = 20)", name="ck_gate_report_exit_code"),
        sa.CheckConstraint("NOT (release_eligible AND verdict <> 'PASS')", name="ck_gate_report_release"),
        sa.CheckConstraint(f"report_digest ~ {HEX}", name="ck_gate_report_digest"),
    )
    op.execute("""
        CREATE FUNCTION guard_baseline_approval() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE pred baseline_approval%ROWTYPE; job_row job%ROWTYPE;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                RAISE EXCEPTION 'Baseline approvals are append-only' USING ERRCODE = '23514';
            END IF;
            SELECT * INTO job_row FROM job WHERE experiment_id = NEW.experiment_id;
            IF NOT FOUND OR job_row.state <> 'COMPLETED' OR job_row.completion IS DISTINCT FROM 'COMPLETE' THEN
                RAISE EXCEPTION 'Only a completed experiment with complete evidence can be a baseline'
                    USING ERRCODE = '23514';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM experiment e WHERE e.id = NEW.experiment_id
                           AND e.manifest_checksum = NEW.manifest_checksum
                           AND NEW.evidence->>'manifest_checksum' = e.manifest_checksum) THEN
                RAISE EXCEPTION 'Baseline evidence must pin the experiment manifest' USING ERRCODE = '23514';
            END IF;
            IF NEW.predecessor_id IS NULL THEN
                IF NEW.revision <> 1 OR EXISTS (SELECT 1 FROM baseline_approval b WHERE b.scope_key = NEW.scope_key) THEN
                    RAISE EXCEPTION 'The first approval of a scope has no predecessor and revision 1'
                        USING ERRCODE = '23514';
                END IF;
            ELSE
                SELECT * INTO pred FROM baseline_approval WHERE id = NEW.predecessor_id;
                IF NOT FOUND OR pred.scope_key <> NEW.scope_key OR NEW.revision <> pred.revision + 1
                   OR EXISTS (SELECT 1 FROM baseline_approval b WHERE b.scope_key = NEW.scope_key
                              AND b.revision > pred.revision) THEN
                    RAISE EXCEPTION 'The predecessor must be the current approval of the scope' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER baseline_approval_guard BEFORE INSERT OR UPDATE OR DELETE ON baseline_approval "
               "FOR EACH ROW EXECUTE FUNCTION guard_baseline_approval()")
    op.execute("CREATE TRIGGER baseline_approval_guard_truncate BEFORE TRUNCATE ON baseline_approval "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")
    for table in ("gate_policy", "gate_report"):
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        op.execute(f"CREATE TRIGGER {table}_guard_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")


def downgrade() -> None:
    for table in ("gate_report", "gate_policy", "baseline_approval"):
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_baseline_approval()")
