"""T07-T11 persistence. Guards live in migration 0011."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from evalops.database import Base

TS = DateTime(timezone=True)


def _fk(target: str) -> ForeignKey:
    return ForeignKey(target, ondelete="RESTRICT")


class AnalysisReport(Base):
    __tablename__ = "analysis_report"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(24))
    config: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class StageEvidence(Base):
    __tablename__ = "stage_evidence"
    __table_args__ = (UniqueConstraint("attempt_id", "stage", "status", "evidence_pointer", name="uq_stage_evidence"),
                      Index("ix_stage_evidence_experiment", "experiment_id"))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[UUID] = mapped_column(_fk("experiment.id"))
    attempt_id: Mapped[UUID] = mapped_column(_fk("attempt.id"))
    app_identity: Mapped[str] = mapped_column(String(170))
    trace_id: Mapped[str] = mapped_column(String(64))
    stage: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(20))
    evidence_pointer: Mapped[str] = mapped_column(String(160))
    observed_at: Mapped[datetime] = mapped_column(TS)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ContentErasure(Base):
    """Audit record of one erasure. Holds counts and ids, never content. Guards live in migration 0013."""

    __tablename__ = "content_erasure"
    __table_args__ = (UniqueConstraint("feedback_item_id", name="uq_content_erasure_item"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    feedback_item_id: Mapped[UUID] = mapped_column(_fk("feedback_item.id"))
    source: Mapped[str] = mapped_column(String(8))
    actor: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(300))
    detail: Mapped[dict] = mapped_column(JSONB)
    xact: Mapped[int] = mapped_column(BigInteger, server_default=text("txid_current()"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PairStudy(Base):
    """T08 blind comparison of two runs of one dataset version. Guards live in migration 0014."""

    __tablename__ = "pair_study"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120))
    experiment_a: Mapped[UUID] = mapped_column(_fk("experiment.id"))
    experiment_b: Mapped[UUID] = mapped_column(_fk("experiment.id"))
    criteria: Mapped[list] = mapped_column(JSONB)
    thresholds: Mapped[dict] = mapped_column(JSONB)
    items: Mapped[list] = mapped_column(JSONB)
    seed: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PairLabel(Base):
    __tablename__ = "pair_label"
    __table_args__ = (UniqueConstraint("study_id", "case_id", "reviewer", name="uq_pair_label"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    study_id: Mapped[UUID] = mapped_column(_fk("pair_study.id"))
    case_id: Mapped[str] = mapped_column(String(80))
    reviewer: Mapped[str] = mapped_column(String(120))
    preference: Mapped[str] = mapped_column(String(12))
    swapped: Mapped[bool] = mapped_column(Boolean)
    scores: Mapped[dict] = mapped_column(JSONB)
    comment: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PairAdjudication(Base):
    __tablename__ = "pair_adjudication"
    __table_args__ = (UniqueConstraint("study_id", "case_id", name="uq_pair_adjudication"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    study_id: Mapped[UUID] = mapped_column(_fk("pair_study.id"))
    case_id: Mapped[str] = mapped_column(String(80))
    adjudicator: Mapped[str] = mapped_column(String(120))
    preference: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class CalibrationStudy(Base):
    __tablename__ = "calibration_study"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120))
    judge_run_id: Mapped[UUID] = mapped_column(_fk("judge_run.id"))
    seed: Mapped[int] = mapped_column(Integer)
    held_out_percent: Mapped[int] = mapped_column(Integer)
    items: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class CalibrationLabel(Base):
    __tablename__ = "calibration_label"
    __table_args__ = (UniqueConstraint("study_id", "work_item_id", "reviewer", name="uq_calibration_label"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    study_id: Mapped[UUID] = mapped_column(_fk("calibration_study.id"))
    work_item_id: Mapped[UUID] = mapped_column(_fk("work_item.id"))
    reviewer: Mapped[str] = mapped_column(String(120))
    score: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class FeedbackPolicy(Base):
    __tablename__ = "feedback_policy"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_feedback_policy"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(300))
    sample_percent: Mapped[int] = mapped_column(Integer)
    retention_days: Mapped[int] = mapped_column(Integer)
    daily_limit: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class FeedbackItem(Base):
    __tablename__ = "feedback_item"
    __table_args__ = (UniqueConstraint("policy_id", "source_digest", name="uq_feedback_source"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    policy_id: Mapped[UUID] = mapped_column(_fk("feedback_policy.id"))
    source_digest: Mapped[str] = mapped_column(String(64))
    consent_ref: Mapped[str] = mapped_column(String(160))
    input: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)
    redactions: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))
    expected_answer: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    decision_reason: Mapped[str | None] = mapped_column(String(300))
    proposed_version_id: Mapped[UUID | None] = mapped_column(_fk("dataset_version.id"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(TS)
    copies_expire: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class FeedbackReceipt(Base):
    __tablename__ = "feedback_receipt"
    __table_args__ = (UniqueConstraint("policy_id", "source_digest", name="uq_feedback_receipt"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    policy_id: Mapped[UUID] = mapped_column(_fk("feedback_policy.id"))
    source_digest: Mapped[str] = mapped_column(String(64))
    sampled: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
