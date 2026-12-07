"""T03 persistence: append-only baseline approvals, gate policies and gate reports."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from evalops.database import Base


class BaselineApproval(Base):
    __tablename__ = "baseline_approval"
    __table_args__ = (
        UniqueConstraint("scope_key", "revision", name="uq_baseline_scope_revision"),
        Index("uq_baseline_one_successor", "predecessor_id", unique=True,
              postgresql_where=text("predecessor_id IS NOT NULL")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    scope_key: Mapped[str] = mapped_column(String(80))
    revision: Mapped[int] = mapped_column(Integer)
    predecessor_id: Mapped[UUID | None] = mapped_column(ForeignKey("baseline_approval.id", ondelete="RESTRICT"))
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    manifest_checksum: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict] = mapped_column(JSONB)
    evidence_digest: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(24))
    actor: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GatePolicyRow(Base):
    __tablename__ = "gate_policy"
    __table_args__ = (UniqueConstraint("policy_key", "version", name="uq_gate_policy_version"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    policy_key: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(8))
    body: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GateReport(Base):
    __tablename__ = "gate_report"
    __table_args__ = (UniqueConstraint("baseline_approval_id", "candidate_experiment_id", "policy_id",
                                       name="uq_gate_report_inputs"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    baseline_approval_id: Mapped[UUID] = mapped_column(ForeignKey("baseline_approval.id", ondelete="RESTRICT"))
    candidate_experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"))
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("gate_policy.id", ondelete="RESTRICT"))
    candidate_evidence: Mapped[dict] = mapped_column(JSONB)
    verdict: Mapped[str] = mapped_column(String(12))
    exit_code: Mapped[int] = mapped_column(Integer)
    release_eligible: Mapped[bool] = mapped_column(Boolean)
    report: Mapped[dict] = mapped_column(JSONB)
    report_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
