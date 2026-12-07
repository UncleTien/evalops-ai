"""ADR-14: record provider liability above a reservation as an explicit overrun."""

import sqlalchemy as sa
from alembic import op

revision = "0007_t06_overrun"
down_revision = "0006_t06"
branch_labels = None
depends_on = None

SHAPE_OLD = """CASE kind
    WHEN 'RESERVE' THEN d_reserved > 0 AND d_spent = 0 AND d_held = 0
    WHEN 'SETTLE' THEN d_reserved < 0 AND d_spent >= 0 AND d_spent <= -d_reserved AND d_held = 0
    WHEN 'RELEASE' THEN d_reserved < 0 AND d_spent = 0 AND d_held = 0
    WHEN 'HOLD' THEN d_reserved < 0 AND d_spent = 0 AND d_held = -d_reserved
    WHEN 'HOLD_SETTLE' THEN d_reserved = 0 AND d_held < 0 AND d_spent >= 0 AND d_spent <= -d_held
    WHEN 'HOLD_RELEASE' THEN d_reserved = 0 AND d_held < 0 AND d_spent = 0
    ELSE FALSE END"""
SHAPE_NEW = """CASE kind
    WHEN 'RESERVE' THEN d_reserved > 0 AND d_spent = 0 AND d_held = 0 AND d_overrun = 0
    WHEN 'SETTLE' THEN d_reserved < 0 AND d_spent >= 0 AND d_spent <= -d_reserved AND d_held = 0 AND d_overrun = 0
    WHEN 'RELEASE' THEN d_reserved < 0 AND d_spent = 0 AND d_held = 0 AND d_overrun = 0
    WHEN 'HOLD' THEN d_reserved < 0 AND d_spent = 0 AND d_held = -d_reserved AND d_overrun = 0
    WHEN 'HOLD_SETTLE' THEN d_reserved = 0 AND d_held < 0 AND d_spent >= 0 AND d_spent <= -d_held AND d_overrun = 0
    WHEN 'HOLD_RELEASE' THEN d_reserved = 0 AND d_held < 0 AND d_spent = 0 AND d_overrun = 0
    WHEN 'OVERRUN' THEN d_reserved = 0 AND d_spent = 0 AND d_held = 0 AND d_overrun > 0
    ELSE FALSE END"""


GUARD = ("NEW.held_micro <> 0 THEN", "NEW.held_micro <> 0 OR NEW.overrun_micro <> 0 THEN")
APPLY = ("held_micro = held_micro + NEW.d_held",
         "held_micro = held_micro + NEW.d_held,\n                   overrun_micro = overrun_micro + NEW.d_overrun")


def _rewrite(forward: bool) -> None:
    bind = op.get_bind()
    for function, (before, after) in (("guard_budget_account", GUARD), ("apply_budget_event", APPLY)):
        source, target = (before, after) if forward else (after, before)
        definition = bind.execute(sa.text(f"SELECT pg_get_functiondef('{function}'::regproc)")).scalar_one()
        if source not in definition:
            raise RuntimeError(f"{function} has an unexpected definition")
        op.execute(definition.replace(source, target))


def upgrade() -> None:
    op.add_column("budget_account", sa.Column("overrun_micro", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("budget_event", sa.Column("d_overrun", sa.BigInteger(), nullable=False, server_default="0"))
    op.drop_constraint("ck_budget_account_nonnegative", "budget_account", type_="check")
    op.create_check_constraint("ck_budget_account_nonnegative", "budget_account",
                               "cap_micro > 0 AND reserved_micro >= 0 AND spent_micro >= 0 AND held_micro >= 0 "
                               "AND overrun_micro >= 0")
    op.drop_constraint("ck_budget_event_shape", "budget_event", type_="check")
    op.create_check_constraint("ck_budget_event_shape", "budget_event", SHAPE_NEW)
    # One overrun per attempt: a repeated settlement or reconciliation cannot record the excess twice.
    op.create_index("uq_budget_event_one_overrun", "budget_event", ["attempt_id"], unique=True,
                    postgresql_where=sa.text("kind = 'OVERRUN'"))
    _rewrite(True)


def downgrade() -> None:
    """Refused once any overrun was recorded: the liability must not be discarded. Roll forward or restore a backup."""
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT (SELECT count(*) FROM budget_event WHERE d_overrun <> 0) "
                            "+ (SELECT count(*) FROM budget_account WHERE overrun_micro <> 0)")).scalar_one():
        raise RuntimeError("0007_t06_overrun downgrade refused: recorded provider overrun exists")
    _rewrite(False)
    op.drop_index("uq_budget_event_one_overrun", "budget_event")
    op.drop_constraint("ck_budget_event_shape", "budget_event", type_="check")
    op.create_check_constraint("ck_budget_event_shape", "budget_event", SHAPE_OLD)
    op.drop_constraint("ck_budget_account_nonnegative", "budget_account", type_="check")
    op.create_check_constraint("ck_budget_account_nonnegative", "budget_account",
                               "cap_micro > 0 AND reserved_micro >= 0 AND spent_micro >= 0 AND held_micro >= 0")
    op.drop_column("budget_event", "d_overrun")
    op.drop_column("budget_account", "overrun_micro")
