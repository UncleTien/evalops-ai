"""T06 real provider cost provenance and immutable response metadata."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_t06"
down_revision = "0005_t041"
branch_labels = None
depends_on = None

NEW_OLD = (("NEW.cost_micro, NEW.cost_provenance)", "NEW.cost_micro, NEW.cost_provenance, NEW.response_meta)"),
           ("OLD.cost_micro, OLD.cost_provenance) THEN", "OLD.cost_micro, OLD.cost_provenance, OLD.response_meta) THEN"))


def _rewrite_guard(forward: bool) -> None:
    definition = op.get_bind().execute(sa.text("SELECT pg_get_functiondef('guard_attempt'::regproc)")).scalar_one()
    for old, new in NEW_OLD:
        source, target = (old, new) if forward else (new, old)
        if source not in definition:
            raise RuntimeError("guard_attempt has an unexpected definition")
        definition = definition.replace(source, target)
    op.execute(definition)


def upgrade() -> None:
    op.add_column("attempt", sa.Column("response_meta", postgresql.JSONB()))
    op.drop_constraint("ck_attempt_cost_provenance", "attempt", type_="check")
    op.drop_constraint("ck_attempt_cost_known", "attempt", type_="check")
    op.create_check_constraint("ck_attempt_cost_provenance", "attempt",
                               "cost_provenance IS NULL OR cost_provenance IN ('SIMULATED','UNKNOWN','REPORTED','COMPUTED')")
    op.create_check_constraint(
        "ck_attempt_cost_known", "attempt",
        "cost_micro IS NULL OR (cost_micro >= 0 AND cost_provenance IN ('SIMULATED','REPORTED','COMPUTED'))")
    op.drop_constraint("ck_budget_event_provenance", "budget_event", type_="check")
    op.create_check_constraint("ck_budget_event_provenance", "budget_event",
                               "provenance IN ('SIMULATED','UNKNOWN','NONE','REPORTED','COMPUTED','RECONCILED')")
    _rewrite_guard(True)


def downgrade() -> None:
    """Refuses to run once real-provider rows exist. Roll forward or restore a backup instead: the provenance
    values and response metadata are financial evidence and must not be discarded or relabelled."""
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT (SELECT count(*) FROM attempt WHERE cost_provenance IN ('REPORTED','COMPUTED') OR response_meta IS NOT NULL)"
        " + (SELECT count(*) FROM budget_event WHERE provenance IN ('REPORTED','COMPUTED','RECONCILED'))")).scalar_one()
    if rows:
        raise RuntimeError("0006_t06 downgrade refused: real-provider cost evidence exists")
    _rewrite_guard(False)
    op.drop_constraint("ck_budget_event_provenance", "budget_event", type_="check")
    op.create_check_constraint("ck_budget_event_provenance", "budget_event", "provenance IN ('SIMULATED','UNKNOWN','NONE')")
    op.drop_constraint("ck_attempt_cost_known", "attempt", type_="check")
    op.drop_constraint("ck_attempt_cost_provenance", "attempt", type_="check")
    op.create_check_constraint("ck_attempt_cost_provenance", "attempt", "cost_provenance IS NULL OR cost_provenance IN ('SIMULATED','UNKNOWN')")
    op.create_check_constraint("ck_attempt_cost_known", "attempt",
                               "cost_micro IS NULL OR (cost_micro >= 0 AND cost_provenance = 'SIMULATED')")
    op.drop_column("attempt", "response_meta")
