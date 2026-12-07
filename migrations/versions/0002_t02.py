"""T02 experiment registry, job queue and budget ledger with database-level guards."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_t02"
down_revision = "0001_t01"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def _fk(target: str) -> sa.ForeignKey:
    return sa.ForeignKey(target, ondelete="RESTRICT")


def upgrade() -> None:
    op.create_table(
        "experiment",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.Column("manifest_checksum", sa.String(64), nullable=False),
        sa.Column("dataset_version_id", sa.Uuid(), _fk("dataset_version.id"), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("idempotency_key", name="uq_experiment_idempotency_key"),
        sa.CheckConstraint("request_digest ~ '^[a-f0-9]{64}$' AND manifest_checksum ~ '^[a-f0-9]{64}$'",
                           name="ck_experiment_digests"),
        sa.CheckConstraint("jsonb_typeof(manifest) = 'object'", name="ck_experiment_manifest"),
    )
    op.create_table(
        "job",
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), primary_key=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("lease_owner", sa.String(80)),
        sa.Column("fence", sa.BigInteger(), nullable=False),
        sa.Column("lease_expires_at", TS),
        sa.Column("heartbeat_at", TS),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", TS),
        sa.Column("finished_at", TS),
        sa.Column("cancel_requested_at", TS),
        sa.Column("terminal_reason", sa.String(64)),
        sa.Column("completion", sa.String(8)),
        sa.CheckConstraint(
            "state IN ('QUEUED','RUNNING','CANCEL_REQUESTED','COMPLETED','FAILED','CANCELLED','INTERRUPTED')",
            name="ck_job_state"),
        sa.CheckConstraint("fence >= 0", name="ck_job_fence"),
        sa.CheckConstraint("completion IS NULL OR completion IN ('COMPLETE','PARTIAL')", name="ck_job_completion"),
        sa.CheckConstraint(
            "(state IN ('COMPLETED','FAILED','CANCELLED','INTERRUPTED')) = (finished_at IS NOT NULL)",
            name="ck_job_finished"),
    )
    op.create_index("ix_job_state_lease", "job", ["state", "lease_expires_at"])
    op.create_table(
        "work_item",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("repeat_index", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("evaluation", postgresql.JSONB()),
        sa.Column("final_attempt_id", sa.Uuid()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("experiment_id", "case_id", "repeat_index", "stage", name="uq_work_item_logical_key"),
        sa.CheckConstraint("repeat_index >= 0", name="ck_work_item_repeat"),
        sa.CheckConstraint(
            "state IN ('PENDING','IN_FLIGHT','SETTLED','AMBIGUOUS','BUDGET_BLOCKED','CANCELLED')",
            name="ck_work_item_state"),
        sa.CheckConstraint(
            "state IN ('PENDING','IN_FLIGHT') OR evaluation IS NOT NULL", name="ck_work_item_evaluated"),
    )
    op.create_index("ix_work_item_experiment_state", "work_item", ["experiment_id", "state"])
    op.create_table(
        "attempt",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("work_item_id", sa.Uuid(), _fk("work_item.id"), nullable=False),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("fence", sa.BigInteger(), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("settled_at", TS),
        sa.Column("target_status", sa.String(8)),
        sa.Column("error_class", sa.String(32)),
        sa.Column("output", sa.Text()),
        sa.Column("usage", postgresql.JSONB()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("cost_micro", sa.BigInteger()),
        sa.Column("cost_provenance", sa.String(12)),
        sa.Column("reconciliation", postgresql.JSONB()),
        sa.UniqueConstraint("work_item_id", "attempt_no", name="uq_attempt_number"),
        sa.CheckConstraint("attempt_no > 0 AND reserved_micro > 0", name="ck_attempt_positive"),
        sa.CheckConstraint("state IN ('INTENT','SETTLED','AMBIGUOUS','ABANDONED_UNSENT')", name="ck_attempt_state"),
        sa.CheckConstraint("target_status IS NULL OR target_status IN ('OK','ERROR','TIMEOUT')",
                           name="ck_attempt_target_status"),
        sa.CheckConstraint("cost_provenance IS NULL OR cost_provenance IN ('SIMULATED','UNKNOWN')",
                           name="ck_attempt_cost_provenance"),
        sa.CheckConstraint("cost_micro IS NULL OR (cost_micro >= 0 AND cost_provenance = 'SIMULATED')",
                           name="ck_attempt_cost_known"),
    )
    op.create_index("ix_attempt_state", "attempt", ["state"])
    op.create_table(
        "mock_provider_receipt",
        sa.Column("attempt_id", sa.Uuid(), _fk("attempt.id"), primary_key=True),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "budget_account",
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), primary_key=True),
        sa.Column("cap_micro", sa.BigInteger(), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), nullable=False),
        sa.Column("spent_micro", sa.BigInteger(), nullable=False),
        sa.Column("held_micro", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("cap_micro > 0 AND reserved_micro >= 0 AND spent_micro >= 0 AND held_micro >= 0",
                           name="ck_budget_account_nonnegative"),
        sa.CheckConstraint("reserved_micro + spent_micro + held_micro <= cap_micro",
                           name="ck_budget_account_no_oversubscription"),
    )
    op.create_table(
        "budget_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("experiment_id", sa.Uuid(), _fk("experiment.id"), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), _fk("attempt.id")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("d_reserved", sa.BigInteger(), nullable=False),
        sa.Column("d_spent", sa.BigInteger(), nullable=False),
        sa.Column("d_held", sa.BigInteger(), nullable=False),
        sa.Column("provenance", sa.String(12), nullable=False),
        sa.Column("note", sa.String(80)),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("provenance IN ('SIMULATED','UNKNOWN','NONE')", name="ck_budget_event_provenance"),
        sa.CheckConstraint(
            """CASE kind
                WHEN 'RESERVE' THEN d_reserved > 0 AND d_spent = 0 AND d_held = 0
                WHEN 'SETTLE' THEN d_reserved < 0 AND d_spent >= 0 AND d_spent <= -d_reserved AND d_held = 0
                WHEN 'RELEASE' THEN d_reserved < 0 AND d_spent = 0 AND d_held = 0
                WHEN 'HOLD' THEN d_reserved < 0 AND d_spent = 0 AND d_held = -d_reserved
                WHEN 'HOLD_SETTLE' THEN d_reserved = 0 AND d_held < 0 AND d_spent >= 0 AND d_spent <= -d_held
                WHEN 'HOLD_RELEASE' THEN d_reserved = 0 AND d_held < 0 AND d_spent = 0
                ELSE FALSE END""",
            name="ck_budget_event_shape"),
        sa.CheckConstraint("kind = 'RESERVE' OR attempt_id IS NOT NULL", name="ck_budget_event_attempt"),
    )
    op.create_index("ix_budget_event_experiment", "budget_event", ["experiment_id", "id"])
    _guards()


def _guards() -> None:
    op.execute("""
        CREATE FUNCTION guard_experiment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NOT EXISTS (SELECT 1 FROM dataset_version d WHERE d.id = NEW.dataset_version_id
                               AND d.state = 'FROZEN' AND d.checksum = NEW.manifest #>> '{dataset,checksum}') THEN
                    RAISE EXCEPTION 'An experiment requires a frozen dataset version with a matching checksum'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Experiments are immutable' USING ERRCODE = '23514';
        END $$;
    """)
    op.execute("CREATE TRIGGER experiment_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON experiment "
               "FOR EACH ROW EXECUTE FUNCTION guard_experiment()")
    op.execute("CREATE TRIGGER experiment_guard_truncate BEFORE TRUNCATE ON experiment "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_experiment()")

    op.execute("""
        CREATE FUNCTION guard_job() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION 'Jobs are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'QUEUED' OR NEW.fence <> 0 THEN
                    RAISE EXCEPTION 'A job starts QUEUED with fence 0' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.state IN ('COMPLETED','FAILED','CANCELLED','INTERRUPTED') THEN
                RAISE EXCEPTION 'A terminal job is immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.experiment_id <> OLD.experiment_id OR NEW.created_at <> OLD.created_at
               OR NEW.fence < OLD.fence THEN
                RAISE EXCEPTION 'Invalid job update' USING ERRCODE = '23514';
            END IF;
            IF NOT (
                (OLD.state = 'QUEUED' AND NEW.state IN ('QUEUED','RUNNING','CANCELLED'))
                OR (OLD.state = 'RUNNING' AND NEW.state IN ('RUNNING','CANCEL_REQUESTED','COMPLETED','FAILED','INTERRUPTED'))
                OR (OLD.state = 'CANCEL_REQUESTED' AND NEW.state IN ('CANCEL_REQUESTED','CANCELLED','INTERRUPTED'))
            ) THEN
                RAISE EXCEPTION 'Illegal job transition % to %', OLD.state, NEW.state USING ERRCODE = '23514';
            END IF;
            IF OLD.state = 'QUEUED' AND NEW.state = 'RUNNING' AND NEW.fence <> OLD.fence + 1 THEN
                RAISE EXCEPTION 'A claim must advance the fence by one' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER job_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON job "
               "FOR EACH ROW EXECUTE FUNCTION guard_job()")
    op.execute("CREATE TRIGGER job_guard_truncate BEFORE TRUNCATE ON job "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_job()")

    op.execute("""
        CREATE FUNCTION guard_work_item() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION 'Work items are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'PENDING' THEN
                    RAISE EXCEPTION 'A work item starts PENDING' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.experiment_id, NEW.case_id, NEW.repeat_index, NEW.stage)
               IS DISTINCT FROM (OLD.experiment_id, OLD.case_id, OLD.repeat_index, OLD.stage) THEN
                RAISE EXCEPTION 'Work item identity is immutable' USING ERRCODE = '23514';
            END IF;
            IF OLD.state IN ('SETTLED','AMBIGUOUS','BUDGET_BLOCKED','CANCELLED') THEN
                RAISE EXCEPTION 'A terminal work item is immutable' USING ERRCODE = '23514';
            END IF;
            IF NOT (
                (OLD.state = 'PENDING' AND NEW.state IN ('PENDING','IN_FLIGHT','BUDGET_BLOCKED','CANCELLED'))
                OR (OLD.state = 'IN_FLIGHT' AND NEW.state IN ('PENDING','SETTLED','AMBIGUOUS','CANCELLED'))
            ) THEN
                RAISE EXCEPTION 'Illegal work item transition % to %', OLD.state, NEW.state USING ERRCODE = '23514';
            END IF;
            IF EXISTS (SELECT 1 FROM job j WHERE j.experiment_id = NEW.experiment_id
                       AND j.state IN ('COMPLETED','FAILED','CANCELLED','INTERRUPTED')) THEN
                RAISE EXCEPTION 'The job is terminal' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER work_item_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON work_item "
               "FOR EACH ROW EXECUTE FUNCTION guard_work_item()")
    op.execute("CREATE TRIGGER work_item_guard_truncate BEFORE TRUNCATE ON work_item "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_work_item()")

    op.execute("""
        CREATE FUNCTION guard_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION 'Attempts are append-only' USING ERRCODE = '23514';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'INTENT' THEN
                    RAISE EXCEPTION 'An attempt starts as INTENT' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id, NEW.work_item_id, NEW.experiment_id, NEW.attempt_no, NEW.fence, NEW.reserved_micro,
                NEW.request_digest, NEW.created_at)
               IS DISTINCT FROM (OLD.id, OLD.work_item_id, OLD.experiment_id, OLD.attempt_no, OLD.fence,
                OLD.reserved_micro, OLD.request_digest, OLD.created_at) THEN
                RAISE EXCEPTION 'Attempt identity and reservation are immutable' USING ERRCODE = '23514';
            END IF;
            IF OLD.state = 'INTENT' AND NEW.state IN ('SETTLED','AMBIGUOUS','ABANDONED_UNSENT') THEN
                RETURN NEW;
            END IF;
            -- A held (ambiguous or unknown-cost) attempt may be reconciled exactly once. Nothing else changes.
            IF OLD.state = NEW.state AND OLD.reconciliation IS NULL AND NEW.reconciliation IS NOT NULL
               AND (NEW.target_status, NEW.error_class, NEW.output, NEW.usage, NEW.latency_ms, NEW.settled_at,
                    NEW.cost_micro, NEW.cost_provenance)
                   IS NOT DISTINCT FROM
                   (OLD.target_status, OLD.error_class, OLD.output, OLD.usage, OLD.latency_ms, OLD.settled_at,
                    OLD.cost_micro, OLD.cost_provenance) THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Illegal attempt update from %', OLD.state USING ERRCODE = '23514';
        END $$;
    """)
    op.execute("CREATE TRIGGER attempt_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON attempt "
               "FOR EACH ROW EXECUTE FUNCTION guard_attempt()")
    op.execute("CREATE TRIGGER attempt_guard_truncate BEFORE TRUNCATE ON attempt "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_attempt()")

    op.execute("""
        CREATE FUNCTION guard_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('UPDATE','DELETE','TRUNCATE') THEN
                RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
    """)
    for table in ("budget_event", "mock_provider_receipt"):
        op.execute(f"CREATE TRIGGER {table}_guard_rows BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_append_only()")
        op.execute(f"CREATE TRIGGER {table}_guard_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()")

    # The account changes only through ledger events: the AFTER INSERT trigger below runs one trigger level
    # deep, so a direct UPDATE (depth 1) is rejected.
    op.execute("""
        CREATE FUNCTION guard_budget_account() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.reserved_micro <> 0 OR NEW.spent_micro <> 0 OR NEW.held_micro <> 0 THEN
                    RAISE EXCEPTION 'A budget account starts empty' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            ELSIF TG_OP = 'UPDATE' THEN
                IF pg_trigger_depth() < 2 OR NEW.cap_micro <> OLD.cap_micro
                   OR NEW.experiment_id <> OLD.experiment_id THEN
                    RAISE EXCEPTION 'The budget account changes only through ledger events' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Budget accounts are append-only' USING ERRCODE = '23514';
        END $$;
    """)
    op.execute("CREATE TRIGGER budget_account_guard_rows BEFORE INSERT OR UPDATE OR DELETE ON budget_account "
               "FOR EACH ROW EXECUTE FUNCTION guard_budget_account()")
    op.execute("CREATE TRIGGER budget_account_guard_truncate BEFORE TRUNCATE ON budget_account "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_budget_account()")
    op.execute("""
        CREATE FUNCTION apply_budget_event() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE budget_account
               SET reserved_micro = reserved_micro + NEW.d_reserved,
                   spent_micro = spent_micro + NEW.d_spent,
                   held_micro = held_micro + NEW.d_held
             WHERE experiment_id = NEW.experiment_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Unknown budget account' USING ERRCODE = '23503';
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("CREATE TRIGGER budget_event_apply AFTER INSERT ON budget_event "
               "FOR EACH ROW EXECUTE FUNCTION apply_budget_event()")


def downgrade() -> None:
    for table in ("budget_event", "budget_account", "mock_provider_receipt", "attempt", "work_item", "job",
                  "experiment"):
        op.drop_table(table)
    for function in ("apply_budget_event", "guard_budget_account", "guard_append_only", "guard_attempt",
                     "guard_work_item", "guard_job", "guard_experiment"):
        op.execute(f"DROP FUNCTION {function}()")
