"""PostgreSQL registry models and transactional operations."""

import os
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, select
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
    reviewer_token: str | None = None
    reviewer_name: str = "reviewer"
    # Further (name, token) pairs, so agreement between several people can be measured.
    additional_reviewers: tuple[tuple[str, str], ...] = ()

    def reviewers(self) -> tuple[tuple[str, str], ...]:
        first = ((self.reviewer_name, self.reviewer_token),) if self.reviewer_token else ()
        return first + self.additional_reviewers

    def __post_init__(self) -> None:
        validate_database_url(self.database_url)
        for name, token in (("EVALOPS_OPERATOR_TOKEN", self.operator_token), ("EVALOPS_REVIEWER_TOKEN", self.reviewer_token)):
            if token is not None and (len(token) < 32 or any(ch.isspace() for ch in token)):
                raise ValueError(f"{name} must be a dedicated token of at least 32 characters")
        if self.reviewer_token == self.operator_token:
            raise ValueError("The reviewer token must differ from the operator token")
        if not 1 <= len(self.reviewer_name.strip()) <= 80 or self.reviewer_name == "owner":
            raise ValueError("EVALOPS_REVIEWER_NAME must name the reviewer and cannot be 'owner'")
        names, tokens = [], [self.operator_token]
        for name, token in self.reviewers():
            if not 1 <= len(name.strip()) <= 80 or name in ("owner", "retention"):
                raise ValueError("Every reviewer needs a name of at most 80 characters that is not reserved")
            if len(token) < 32 or any(ch.isspace() for ch in token):
                raise ValueError("Every reviewer needs a dedicated token of at least 32 characters")
            names.append(name)
            tokens.append(token)
        if len(set(names)) != len(names) or len(set(tokens)) != len(tokens):
            raise ValueError("Reviewer names and tokens must each be unique")

    @classmethod
    def from_env(cls) -> "Settings":
        pairs = [entry.partition("=") for entry in os.environ.get("EVALOPS_ADDITIONAL_REVIEWERS", "").split(";") if entry.strip()]
        return cls(database_url(), os.environ.get("EVALOPS_OPERATOR_TOKEN", ""),
                   os.environ.get("EVALOPS_REVIEWER_TOKEN") or None, os.environ.get("EVALOPS_REVIEWER_NAME") or "reviewer",
                   tuple((name.strip(), token.strip()) for name, _, token in pairs))


def required[T](value: T | None) -> T:
    """A row or value that a foreign key or an earlier check guarantees. Fails loudly if that is ever false."""
    if value is None:
        raise LookupError("a referenced row or value is missing")
    return value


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
