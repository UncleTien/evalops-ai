"""T02 execution models: experiments, jobs, work items, attempts and the budget ledger."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from evalops.database import Base

JOB_TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED")
ITEM_TERMINAL = ("SETTLED", "AMBIGUOUS", "BUDGET_BLOCKED", "CANCELLED")


class Experiment(Base):
    """Immutable manifest. All mutable execution state lives in Job, WorkItem, Attempt and the ledger."""

    __tablename__ = "experiment"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_experiment_idempotency_key"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict] = mapped_column(JSONB)
    manifest_checksum: Mapped[str] = mapped_column(String(64))
    dataset_version_id: Mapped[UUID] = mapped_column(ForeignKey("dataset_version.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (Index("ix_job_state_lease", "state", "lease_expires_at"),)

    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True)
    state: Mapped[str] = mapped_column(String(16), default="QUEUED")
    lease_owner: Mapped[str | None] = mapped_column(String(80))
    fence: Mapped[int] = mapped_column(BigInteger, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terminal_reason: Mapped[str | None] = mapped_column(String(64))
    completion: Mapped[str | None] = mapped_column(String(8))


class WorkItem(Base):
    __tablename__ = "work_item"
    __table_args__ = (
        UniqueConstraint("experiment_id", "case_id", "repeat_index", "stage", name="uq_work_item_logical_key"),
        Index("ix_work_item_experiment_state", "experiment_id", "state"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    case_id: Mapped[str] = mapped_column(String(80))
    repeat_index: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(16), default="target")
    state: Mapped[str] = mapped_column(String(16), default="PENDING")
    evaluation: Mapped[list | None] = mapped_column(JSONB)
    final_attempt_id: Mapped[UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Attempt(Base):
    __tablename__ = "attempt"
    __table_args__ = (
        UniqueConstraint("work_item_id", "attempt_no", name="uq_attempt_number"),
        Index("ix_attempt_experiment", "experiment_id"),
        Index("ix_attempt_state", "state"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    work_item_id: Mapped[UUID] = mapped_column(ForeignKey("work_item.id", ondelete="RESTRICT"))
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16), default="INTENT")
    fence: Mapped[int] = mapped_column(BigInteger)
    reserved_micro: Mapped[int] = mapped_column(BigInteger)
    request_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    target_status: Mapped[str | None] = mapped_column(String(8))
    error_class: Mapped[str | None] = mapped_column(String(32))
    output: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[dict | None] = mapped_column(JSONB)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cost_micro: Mapped[int | None] = mapped_column(BigInteger)
    cost_provenance: Mapped[str | None] = mapped_column(String(12))
    reconciliation: Mapped[dict | None] = mapped_column(JSONB)
    response_meta: Mapped[dict | None] = mapped_column(JSONB)


class MockProviderReceipt(Base):
    """Simulated provider-side record. Only the scripted mock writes it. Real adapters have no such table."""

    __tablename__ = "mock_provider_receipt"

    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("attempt.id", ondelete="RESTRICT"), primary_key=True)
    response: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BudgetAccount(Base):
    __tablename__ = "budget_account"

    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True)
    cap_micro: Mapped[int] = mapped_column(BigInteger)
    reserved_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    spent_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    held_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    overrun_micro: Mapped[int] = mapped_column(BigInteger, default=0)


class BudgetEvent(Base):
    __tablename__ = "budget_event"
    __table_args__ = (Index("ix_budget_event_experiment", "experiment_id", "id"),
                      Index("uq_budget_event_one_overrun", "attempt_id", unique=True, postgresql_where=text("kind = 'OVERRUN'")))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    attempt_id: Mapped[UUID | None] = mapped_column(ForeignKey("attempt.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(16))
    d_reserved: Mapped[int] = mapped_column(BigInteger, default=0)
    d_spent: Mapped[int] = mapped_column(BigInteger, default=0)
    d_held: Mapped[int] = mapped_column(BigInteger, default=0)
    d_overrun: Mapped[int] = mapped_column(BigInteger, default=0)
    provenance: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DispatchCheckpoint(Base):
    """Persistent staged-execution allowance. The limit comes from the immutable manifest, the allowance only grows
    through an audited resume."""

    __tablename__ = "dispatch_checkpoint"

    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True)
    dispatch_limit: Mapped[int] = mapped_column(Integer)
    allowance: Mapped[int] = mapped_column(Integer)
    resumes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CheckpointResume(Base):
    __tablename__ = "checkpoint_resume"
    __table_args__ = (UniqueConstraint("experiment_id", "resume_no", name="uq_checkpoint_resume_no"),
                      UniqueConstraint("experiment_id", "idempotency_key", name="uq_checkpoint_resume_key"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    resume_no: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(200))
    dispatched_at_resume: Mapped[int] = mapped_column(Integer)
    allowance_before: Mapped[int] = mapped_column(Integer)
    allowance_after: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
