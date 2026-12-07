"""PostgreSQL registry models and transactional operations."""

import os
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from evalops.datasets import PreparedImport, digest


def database_url() -> str:
    url = os.environ.get("EVALOPS_DATABASE_URL", "")
    validate_database_url(url)
    return url


def validate_database_url(url: str) -> None:
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Set a PostgreSQL psycopg URL in EVALOPS_DATABASE_URL")
    if not make_url(url).database:
        raise ValueError("Configure an explicit PostgreSQL database name")


@dataclass(frozen=True, repr=False)
class Settings:
    database_url: str
    operator_token: str

    def __post_init__(self) -> None:
        validate_database_url(self.database_url)
        if len(self.operator_token) < 32 or any(ch.isspace() for ch in self.operator_token):
            raise ValueError("EVALOPS_OPERATOR_TOKEN must be a dedicated token of at least 32 characters")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(database_url(), os.environ.get("EVALOPS_OPERATOR_TOKEN", ""))


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    __tablename__ = "dataset"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DatasetVersion(Base):
    __tablename__ = "dataset_version"
    __table_args__ = (
        UniqueConstraint("dataset_key", "version", name="uq_dataset_version_number"),
        CheckConstraint("version > 0", name="ck_dataset_version_positive"),
        CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="ck_dataset_version_checksum"),
        CheckConstraint(
            "(state = 'DRAFT' AND frozen_at IS NULL) OR (state = 'FROZEN' AND frozen_at IS NOT NULL)",
            name="ck_dataset_version_lifecycle",
        ),
        CheckConstraint(
            """jsonb_typeof(manifest) = 'object'
                AND (manifest->>'dataset_key' = dataset_key) IS TRUE
                AND (manifest->>'suite' = 'engine-verification') IS TRUE
                AND (manifest->>'review_status' = 'UNREVIEWED') IS TRUE
                AND (jsonb_typeof(manifest->'cases') = 'array') IS TRUE""",
            name="ck_dataset_version_manifest",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_key: Mapped[str] = mapped_column(ForeignKey("dataset.key", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(6), default="DRAFT")
    manifest: Mapped[dict] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def add_version(session: Session, key: str, prepared: PreparedImport) -> DatasetVersion:
    session.execute(insert(Dataset).values(key=key).on_conflict_do_nothing())
    session.execute(select(Dataset.key).where(Dataset.key == key).with_for_update()).scalar_one()
    previous = session.scalar(select(func.max(DatasetVersion.version)).where(DatasetVersion.dataset_key == key))
    revision = DatasetVersion(
        dataset_key=key, version=(previous or 0) + 1,
        manifest=prepared.manifest, checksum=prepared.checksum,
    )
    session.add(revision)
    session.flush()
    return revision


def verify_integrity(revision: DatasetVersion) -> bool:
    try:
        return digest(revision.manifest) == revision.checksum
    except ValueError:
        return False
