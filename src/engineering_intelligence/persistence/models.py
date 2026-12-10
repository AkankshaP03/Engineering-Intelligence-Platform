"""SQLAlchemy models for repository and revision records."""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from engineering_intelligence.persistence.database import Base


class UTCDateTime(TypeDecorator[datetime]):
    """Store aware timestamps and normalize SQLite's naive results to UTC."""

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(DateTime(timezone=True))

    def process_bind_param(
        self,
        value: Optional[datetime],
        dialect,
    ) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value.astimezone(timezone.utc)

    def process_result_value(
        self,
        value: Optional[datetime],
        dialect,
    ) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class RepositoryRow(Base):
    """Persistence representation of a logical repository."""

    __tablename__ = "repositories"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    owner_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class RevisionRow(Base):
    """Persistence representation of a commit belonging to a repository."""

    __tablename__ = "revisions"

    repository_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        primary_key=True,
    )
    commit_sha: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class GraphIndexRow(Base):
    """Revision-bound extracted graph metadata; source bytes are not stored."""

    __tablename__ = "graph_indexes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["repository_id", "commit_sha"],
            ["revisions.repository_id", "revisions.commit_sha"],
            ondelete="CASCADE",
        ),
    )

    repository_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    commit_sha: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    graph_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    indexed_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
