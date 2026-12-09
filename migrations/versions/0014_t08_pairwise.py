"""T08: blind pairwise studies with per-criterion scores and adjudication, and pairwise judging in both orders."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_t08_pairwise"
down_revision = "0013_t10_erasure"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
TEXT_COLUMNS = {"pair_label": "comment", "pair_adjudication": "reason"}
KINDS = ("stability", "paired", "pareto", "diagnosis", "calibration", "judge-consistency")


def _kinds(kinds: tuple[str, ...]) -> None:
    op.drop_constraint("ck_analysis_kind", "analysis_report")
    op.create_check_constraint("ck_analysis_kind", "analysis_report", f"kind IN ({','.join(repr(k) for k in kinds)})")


def _fk(target: str) -> sa.ForeignKey:
    return sa.ForeignKey(target, ondelete="RESTRICT")


def _created() -> sa.Column:
    return sa.Column("created_at", TS, nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "pair_study",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("experiment_a", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("experiment_b", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("criteria", postgresql.JSONB(), nullable=False),
        sa.Column("thresholds", postgresql.JSONB(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        _created(),
        sa.CheckConstraint("experiment_a <> experiment_b", name="ck_pair_study_two_runs"),
    )
    op.create_table(
        "pair_label",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("study_id", sa.Uuid(), _fk("pair_study.id"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("reviewer", sa.String(120), nullable=False),
        sa.Column("preference", sa.String(12), nullable=False),
        sa.Column("swapped", sa.Boolean(), nullable=False),
        sa.Column("scores", postgresql.JSONB(), nullable=False),
        sa.Column("comment", sa.String(500)),
        _created(),
        sa.UniqueConstraint("study_id", "case_id", "reviewer", name="uq_pair_label"),
        sa.CheckConstraint("preference IN ('a','b','tie','cannot_judge')", name="ck_pair_label_preference"),
    )
    op.create_table(
        "pair_adjudication",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("study_id", sa.Uuid(), _fk("pair_study.id"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("adjudicator", sa.String(120), nullable=False),
        sa.Column("preference", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        _created(),
        sa.UniqueConstraint("study_id", "case_id", name="uq_pair_adjudication"),
        sa.CheckConstraint("preference IN ('a','b','tie','cannot_judge')", name="ck_pair_adjudication_preference"),
    )
    for table in ("pair_study", *TEXT_COLUMNS):
        column = TEXT_COLUMNS.get(table)
        if column:
            op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE ON {table} FOR EACH ROW "
                       f"WHEN (NOT evalops_redaction(to_jsonb(OLD), to_jsonb(NEW), '{column}')) EXECUTE FUNCTION guard_append_only()")
            op.execute(f"CREATE TRIGGER {table}_guard_writes BEFORE DELETE ON {table} "
                       "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        else:
            op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE OR DELETE ON {table} "
                       "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        op.execute(f"CREATE TRIGGER {table}_guard_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")
    _kinds((*KINDS, "pairwise"))
    op.add_column("judge_run", sa.Column("pair_experiment_id", sa.Uuid(), _fk("experiment.id")))
    op.add_column("judge_attempt", sa.Column("swapped", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("judge_attempt", sa.Column("preference", sa.String(4)))
    op.drop_constraint("uq_judge_attempt_item", "judge_attempt")
    op.create_unique_constraint("uq_judge_attempt_item", "judge_attempt", ["judge_run_id", "work_item_id", "swapped"])
    op.create_check_constraint("ck_judge_attempt_preference", "judge_attempt", "preference IS NULL OR preference IN ('a','b','tie')")


def downgrade() -> None:
    """Refused once a study or a pairwise judge run exists. Roll forward or restore a backup."""
    count = op.get_bind().execute(sa.text(
        "SELECT (SELECT count(*) FROM pair_study) + (SELECT count(*) FROM judge_run WHERE pair_experiment_id IS NOT NULL)"))
    if count.scalar_one():
        raise RuntimeError("0014_t08_pairwise downgrade refused: pairwise evidence exists")
    _kinds(KINDS)
    op.drop_constraint("ck_judge_attempt_preference", "judge_attempt")
    op.drop_constraint("uq_judge_attempt_item", "judge_attempt")
    op.create_unique_constraint("uq_judge_attempt_item", "judge_attempt", ["judge_run_id", "work_item_id"])
    op.drop_column("judge_attempt", "preference")
    op.drop_column("judge_attempt", "swapped")
    op.drop_column("judge_run", "pair_experiment_id")
    for table in ("pair_adjudication", "pair_label", "pair_study"):
        op.drop_table(table)
