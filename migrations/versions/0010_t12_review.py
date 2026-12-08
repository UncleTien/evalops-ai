"""T12 review fixes: a judge approval is single use, and an expired experiment approval can be renewed."""

import sqlalchemy as sa
from alembic import op

revision = "0010_t12_review"
down_revision = "0009_t12_workspace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("uq_judge_run_approval", "judge_run", ["approval_id"], unique=True,
                    postgresql_where=sa.text("approval_id IS NOT NULL"))
    # An experiment may be bound to further approvals over time (renewal). Each approval stays single use.
    op.drop_constraint("experiment_approval_pkey", "experiment_approval", type_="primary")
    op.create_primary_key("experiment_approval_pkey", "experiment_approval", ["experiment_id", "approval_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT count(*) FROM (SELECT experiment_id FROM experiment_approval GROUP BY experiment_id "
                            "HAVING count(*) > 1) renewed")).scalar_one():
        raise RuntimeError("0010_t12_review downgrade refused: renewed approvals exist")
    op.drop_constraint("experiment_approval_pkey", "experiment_approval", type_="primary")
    op.create_primary_key("experiment_approval_pkey", "experiment_approval", ["experiment_id"])
    op.drop_index("uq_judge_run_approval", "judge_run")
