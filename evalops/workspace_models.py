"""T12 persistence. Guards (append-only, ledger application) live in migration 0009."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from evalops.database import Base

TS = DateTime(timezone=True)


def _fk(target: str) -> ForeignKey:
    return ForeignKey(target, ondelete="RESTRICT")


def _created() -> Mapped[datetime]:
    return mapped_column(TS, server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(12))
    action: Mapped[str] = mapped_column(String(48))
    subject_type: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(128))
    detail: Mapped[dict] = mapped_column(JSONB)
    at: Mapped[datetime] = _created()


class PromptVersion(Base):
    __tablename__ = "prompt_version"
    __table_args__ = (UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    prompt_id: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(80))
    system: Mapped[str | None] = mapped_column(Text)
    template: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()


class TargetVersion(Base):
    __tablename__ = "target_version"
    __table_args__ = (UniqueConstraint("target_key", "version", name="uq_target_version"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    target_key: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(8))
    profile: Mapped[dict] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()


class RubricVersion(Base):
    __tablename__ = "rubric_version"
    __table_args__ = (UniqueConstraint("rubric_key", "version", name="uq_rubric_version"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rubric_key: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    criteria: Mapped[str] = mapped_column(Text)
    scale_min: Mapped[int] = mapped_column(Integer)
    scale_max: Mapped[int] = mapped_column(Integer)
    pass_score: Mapped[int] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()


class BudgetApproval(Base):
    __tablename__ = "budget_approval"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    scope: Mapped[str] = mapped_column(String(12))
    subject_digest: Mapped[str] = mapped_column(String(64))
    estimate_digest: Mapped[str] = mapped_column(String(64))
    cap_micro: Mapped[int] = mapped_column(BigInteger)
    max_requests: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(TS)
    created_at: Mapped[datetime] = _created()


class BudgetRevocation(Base):
    __tablename__ = "budget_revocation"
    approval_id: Mapped[UUID] = mapped_column(_fk("budget_approval.id"), primary_key=True)
    actor: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class ExperimentApproval(Base):
    __tablename__ = "experiment_approval"
    __table_args__ = (UniqueConstraint("approval_id", name="uq_approval_single_use"),)
    experiment_id: Mapped[UUID] = mapped_column(_fk("experiment.id"), primary_key=True)
    approval_id: Mapped[UUID] = mapped_column(_fk("budget_approval.id"), primary_key=True)
    created_at: Mapped[datetime] = _created()


class ReviewEvent(Base):
    __tablename__ = "review_event"
    __table_args__ = (
        Index("uq_review_one_successor", "predecessor_id", unique=True, postgresql_where=text("predecessor_id IS NOT NULL")),
        Index("uq_review_one_root", "work_item_id", "rubric_key", unique=True, postgresql_where=text("predecessor_id IS NULL")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    experiment_id: Mapped[UUID] = mapped_column(_fk("experiment.id"))
    work_item_id: Mapped[UUID] = mapped_column(_fk("work_item.id"))
    rubric_id: Mapped[UUID] = mapped_column(_fk("rubric_version.id"))
    rubric_key: Mapped[str] = mapped_column(String(80))
    verdict: Mapped[str] = mapped_column(String(8))
    score: Mapped[int | None] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(12))
    predecessor_id: Mapped[UUID | None] = mapped_column(_fk("review_event.id"))
    created_at: Mapped[datetime] = _created()


class JudgeConfig(Base):
    """T08 versioned judge configuration. Guards live in migration 0015."""

    __tablename__ = "judge_config"
    __table_args__ = (
        UniqueConstraint("config_key", "version", name="uq_judge_config_version"),
        Index("uq_judge_config_one_frozen", "config_key", unique=True, postgresql_where=text("state = 'FROZEN'")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    config_key: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(12))
    content: Mapped[dict] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()
    frozen_by: Mapped[str | None] = mapped_column(String(120))
    frozen_at: Mapped[datetime | None] = mapped_column(TS)
    superseded_by_id: Mapped[UUID | None] = mapped_column(_fk("judge_config.id"))
    superseded_at: Mapped[datetime | None] = mapped_column(TS)


class JudgeRun(Base):
    __tablename__ = "judge_run"
    __table_args__ = (Index("uq_judge_run_approval", "approval_id", unique=True, postgresql_where=text("approval_id IS NOT NULL")),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    experiment_id: Mapped[UUID] = mapped_column(_fk("experiment.id"))
    rubric_id: Mapped[UUID] = mapped_column(_fk("rubric_version.id"))
    profile: Mapped[dict] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    approval_id: Mapped[UUID | None] = mapped_column(_fk("budget_approval.id"))
    state: Mapped[str] = mapped_column(String(16), default="QUEUED")
    terminal_reason: Mapped[str | None] = mapped_column(String(48))
    fence: Mapped[int] = mapped_column(Integer, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(TS)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    perturbation: Mapped[str] = mapped_column(String(12), default="none")
    pair_experiment_id: Mapped[UUID | None] = mapped_column(_fk("experiment.id"))  # set for pairwise runs
    judge_config_id: Mapped[UUID | None] = mapped_column(_fk("judge_config.id"))  # unset for exploratory runs
    config_checksum: Mapped[str | None] = mapped_column(String(64))
    cap_micro: Mapped[int] = mapped_column(BigInteger)
    reserved_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    spent_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    held_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    overrun_micro: Mapped[int] = mapped_column(BigInteger, default=0)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(TS)


class JudgeAttempt(Base):
    __tablename__ = "judge_attempt"
    __table_args__ = (UniqueConstraint("judge_run_id", "work_item_id", "swapped", name="uq_judge_attempt_item"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    judge_run_id: Mapped[UUID] = mapped_column(_fk("judge_run.id"))
    work_item_id: Mapped[UUID] = mapped_column(_fk("work_item.id"))
    state: Mapped[str] = mapped_column(String(12))
    status: Mapped[str | None] = mapped_column(String(20))
    score: Mapped[int | None] = mapped_column(Integer)
    swapped: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    preference: Mapped[str | None] = mapped_column(String(4))
    rationale: Mapped[str | None] = mapped_column(Text)
    evidence_refs: Mapped[list | None] = mapped_column(JSONB)
    usage: Mapped[dict | None] = mapped_column(JSONB)
    response_meta: Mapped[dict | None] = mapped_column(JSONB)
    reserved_micro: Mapped[int] = mapped_column(BigInteger)
    cost_micro: Mapped[int | None] = mapped_column(BigInteger)
    cost_provenance: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[datetime] = _created()
    settled_at: Mapped[datetime | None] = mapped_column(TS)


class JudgeBudgetEvent(Base):
    __tablename__ = "judge_budget_event"
    __table_args__ = (UniqueConstraint("attempt_id", "kind", name="uq_judge_event_once"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    judge_run_id: Mapped[UUID] = mapped_column(_fk("judge_run.id"))
    attempt_id: Mapped[UUID] = mapped_column(_fk("judge_attempt.id"))
    kind: Mapped[str] = mapped_column(String(8))
    d_reserved: Mapped[int] = mapped_column(BigInteger, default=0)
    d_spent: Mapped[int] = mapped_column(BigInteger, default=0)
    d_held: Mapped[int] = mapped_column(BigInteger, default=0)
    d_overrun: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = _created()
