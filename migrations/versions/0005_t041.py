"""T04.1 export destination provenance and read-back mismatch status."""

import sqlalchemy as sa
from alembic import op

revision = "0005_t041"
down_revision = "0004_t04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("telemetry_export", sa.Column("destination", sa.String(255)))
    op.add_column("telemetry_export", sa.Column("project_id", sa.String(80)))
    op.add_column("telemetry_export", sa.Column("trace_id", sa.String(32)))
    op.add_column("telemetry_export", sa.Column("submitted_at", sa.DateTime(timezone=True)))
    op.add_column("telemetry_export", sa.Column("confirmed_at", sa.DateTime(timezone=True)))
    op.add_column("telemetry_export", sa.Column("readback_detail", sa.String(48)))
    op.drop_constraint("ck_export_status", "telemetry_export", type_="check")
    op.create_check_constraint(
        "ck_export_status", "telemetry_export",
        "status IN ('PENDING','RETRY','SUBMITTED','CONFIRMED','FAILED_TERMINAL','MISMATCH')")
    # Rows delivered before provenance existed (none outside tests) get an explicit legacy marker, not invented data.
    op.execute("""
        UPDATE telemetry_export SET destination = 'legacy-unknown', submitted_at = updated_at,
            trace_id = left(encode(sha256(convert_to('evalops:trace:' || experiment_id::text, 'UTF8')), 'hex'), 32)
        WHERE status IN ('SUBMITTED', 'CONFIRMED') AND destination IS NULL""")
    op.create_check_constraint(
        "ck_export_provenance", "telemetry_export",
        "status NOT IN ('SUBMITTED','CONFIRMED','MISMATCH') OR (destination IS NOT NULL AND trace_id IS NOT NULL AND submitted_at IS NOT NULL)")


def downgrade() -> None:
    op.execute("UPDATE telemetry_export SET status = 'SUBMITTED' WHERE status = 'MISMATCH'")
    op.drop_constraint("ck_export_provenance", "telemetry_export", type_="check")
    op.drop_constraint("ck_export_status", "telemetry_export", type_="check")
    op.create_check_constraint("ck_export_status", "telemetry_export",
                               "status IN ('PENDING','RETRY','SUBMITTED','CONFIRMED','FAILED_TERMINAL')")
    for column in ("readback_detail", "confirmed_at", "submitted_at", "trace_id", "project_id", "destination"):
        op.drop_column("telemetry_export", column)
