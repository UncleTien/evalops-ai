"""T10: audited erasure of feedback-derived content from copies that are otherwise immutable.

The existing guard functions are unchanged. Each row guard on a content table is split: inserts and deletes are guarded
as before, and updates are guarded unless the row change is a redaction. A redaction is accepted only when it changes
nothing but the content column and happens in the same transaction as a new `content_erasure` record."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_t10_erasure"
down_revision = "0012_t10_receipt"
branch_labels = None
depends_on = None

# table -> (content column, guard function, other guarded events)
CONTENT = {
    "dataset_version": ("manifest", "protect_dataset_version", "INSERT OR DELETE"),
    "attempt": ("output", "guard_attempt", "INSERT OR DELETE"),
    "mock_provider_receipt": ("response", "guard_append_only", "DELETE"),
    "review_event": ("rationale", "guard_append_only", "DELETE"),
    "calibration_label": ("comment", "guard_append_only", "DELETE"),
    "analysis_report": ("result", "guard_append_only", "DELETE"),
}


def upgrade() -> None:
    op.create_table(
        "content_erasure",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("feedback_item_id", sa.Uuid(), sa.ForeignKey("feedback_item.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        sa.Column("xact", sa.BigInteger(), nullable=False, server_default=sa.text("txid_current()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("feedback_item_id", name="uq_content_erasure_item"),
        sa.CheckConstraint("source IN ('request','expiry')", name="ck_content_erasure_source"),
    )
    op.execute("CREATE TRIGGER content_erasure_guard_rows BEFORE UPDATE OR DELETE ON content_erasure "
               "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
    op.execute("CREATE TRIGGER content_erasure_guard_truncate BEFORE TRUNCATE ON content_erasure "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")
    # False for everything promoted before this migration: retention never silently rewrites existing datasets.
    op.add_column("feedback_item", sa.Column("copies_expire", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""
        CREATE FUNCTION evalops_redaction(old_row jsonb, new_row jsonb, content text) RETURNS boolean
        LANGUAGE sql STABLE AS $$
            SELECT (new_row - content) = (old_row - content) AND EXISTS (
                SELECT 1 FROM content_erasure e
                 WHERE e.id::text = current_setting('evalops.erasure', true) AND e.xact = txid_current())
        $$;
    """)
    for table, (column, guard, events) in CONTENT.items():
        op.execute(f"DROP TRIGGER {table}_guard_rows ON {table}")
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE ON {table} FOR EACH ROW "
                   f"WHEN (NOT evalops_redaction(to_jsonb(OLD), to_jsonb(NEW), '{column}')) EXECUTE FUNCTION {guard}()")
        op.execute(f"CREATE TRIGGER {table}_guard_writes BEFORE {events} ON {table} "
                   f"FOR EACH ROW EXECUTE FUNCTION {guard}()")


def downgrade() -> None:
    """Refused once anything has been erased. Roll forward or restore a backup."""
    if op.get_bind().execute(sa.text("SELECT count(*) FROM content_erasure")).scalar_one():
        raise RuntimeError("0013_t10_erasure downgrade refused: erasure records exist")
    for table, (_, guard, events) in CONTENT.items():
        op.execute(f"DROP TRIGGER {table}_guard_writes ON {table}")
        op.execute(f"DROP TRIGGER {table}_guard_rows ON {table}")
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE {events} OR UPDATE ON {table} "
                   f"FOR EACH ROW EXECUTE FUNCTION {guard}()")
    op.execute("DROP FUNCTION evalops_redaction(jsonb, jsonb, text)")
    op.drop_column("feedback_item", "copies_expire")
    op.drop_table("content_erasure")
