"""T04 local trace evidence (the keyless sink) and external export state. PostgreSQL stays the source of truth."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, ForeignKeyConstraint, Identity, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from evalops.database import Base


class Observation(Base):
    """One span or event of the trace of an experiment. Ids are derived from business ids, so a repeat is a no-op."""

    __tablename__ = "observation"
    __table_args__ = (Index("ix_observation_experiment", "experiment_id", "seq"),)

    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiment.id", ondelete="RESTRICT"), primary_key=True)
    observation_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    trace_id: Mapped[str] = mapped_column(String(32))
    parent_observation_id: Mapped[str | None] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(80))
    level: Mapped[str] = mapped_column(String(8), default="DEFAULT")
    status_code: Mapped[str | None] = mapped_column(String(48))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attributes: Mapped[dict] = mapped_column(JSONB)
    redactions: Mapped[int] = mapped_column(Integer, default=0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TelemetryExport(Base):
    __tablename__ = "telemetry_export"
    __table_args__ = (
        ForeignKeyConstraint(["experiment_id", "observation_id"], ["observation.experiment_id", "observation.observation_id"],
                             ondelete="RESTRICT"),
        Index("ix_telemetry_export_status", "experiment_id", "status"),
    )

    experiment_id: Mapped[UUID] = mapped_column(primary_key=True)
    observation_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_class: Mapped[str | None] = mapped_column(String(32))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    destination: Mapped[str | None] = mapped_column(String(255))
    project_id: Mapped[str | None] = mapped_column(String(80))
    trace_id: Mapped[str | None] = mapped_column(String(32))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    readback_detail: Mapped[str | None] = mapped_column(String(48))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
