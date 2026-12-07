"""T01 dataset registry and append-only version guard."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_t01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "dataset_version",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("dataset_key", sa.String(80), sa.ForeignKey("dataset.key", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(6), nullable=False),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("frozen_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("dataset_key", "version", name="uq_dataset_version_number"),
        sa.CheckConstraint("version > 0", name="ck_dataset_version_positive"),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="ck_dataset_version_checksum"),
        sa.CheckConstraint(
            "(state = 'DRAFT' AND frozen_at IS NULL) OR (state = 'FROZEN' AND frozen_at IS NOT NULL)",
            name="ck_dataset_version_lifecycle",
        ),
        sa.CheckConstraint(
            """jsonb_typeof(manifest) = 'object'
                AND (manifest->>'dataset_key' = dataset_key) IS TRUE
                AND (manifest->>'suite' = 'engine-verification') IS TRUE
                AND (manifest->>'review_status' = 'UNREVIEWED') IS TRUE
                AND (jsonb_typeof(manifest->'cases') = 'array') IS TRUE""",
            name="ck_dataset_version_manifest",
        ),
    )
    op.execute("""
        CREATE FUNCTION protect_dataset_version() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'TRUNCATE' OR TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Dataset versions are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'A version is first created as a draft' USING ERRCODE = '23514';
                END IF;
            ELSIF OLD.state IS DISTINCT FROM 'DRAFT'
                OR NEW.state IS DISTINCT FROM 'FROZEN'
                OR NEW.frozen_at IS NULL
                OR (NEW.id, NEW.dataset_key, NEW.version, NEW.manifest, NEW.checksum, NEW.created_at)
                    IS DISTINCT FROM
                   (OLD.id, OLD.dataset_key, OLD.version, OLD.manifest, OLD.checksum, OLD.created_at) THEN
                RAISE EXCEPTION 'Only an unchanged draft can be frozen' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$;
    """)
    op.execute("""
        CREATE TRIGGER dataset_version_guard_rows
        BEFORE INSERT OR UPDATE OR DELETE ON dataset_version
        FOR EACH ROW EXECUTE FUNCTION protect_dataset_version();
    """)
    op.execute("""
        CREATE TRIGGER dataset_version_guard_truncate
        BEFORE TRUNCATE ON dataset_version
        FOR EACH STATEMENT EXECUTE FUNCTION protect_dataset_version();
    """)


def downgrade() -> None:
    op.drop_table("dataset_version")
    op.execute("DROP FUNCTION protect_dataset_version()")
    op.drop_table("dataset")
