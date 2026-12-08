"""T10: content-free receipt of every consented submission and its sampling decision."""

import sqlalchemy as sa
from alembic import op

revision = "0012_t10_receipt"
down_revision = "0011_t07_t11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feedback_receipt",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("policy_id", sa.Uuid(), sa.ForeignKey("feedback_policy.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_digest", sa.String(64), nullable=False),
        sa.Column("sampled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("policy_id", "source_digest", name="uq_feedback_receipt"),
    )
    op.execute("CREATE TRIGGER feedback_receipt_guard_rows BEFORE UPDATE OR DELETE ON feedback_receipt "
               "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
    op.execute("CREATE TRIGGER feedback_receipt_guard_truncate BEFORE TRUNCATE ON feedback_receipt "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")


def downgrade() -> None:
    """Refused once a receipt exists. Roll forward or restore a backup."""
    if op.get_bind().execute(sa.text("SELECT count(*) FROM feedback_receipt")).scalar_one():
        raise RuntimeError("0012_t10_receipt downgrade refused: receipts exist")
    op.drop_table("feedback_receipt")
