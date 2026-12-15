"""Persistence operations for repository and revision domain records."""

from typing import Optional, Tuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.persistence.models import RepositoryRow, RevisionRow


def _to_repository(row: RepositoryRow) -> Repository:
    return Repository(
        id=row.id,
        name=row.name,
        created_at=row.created_at,
        owner_id=row.owner_id,
    )


def _to_revision(row: RevisionRow) -> Revision:
    return Revision(
        repository_id=row.repository_id,
        commit_sha=row.commit_sha,
        created_at=row.created_at,
    )


def create_repository(session: Session, repository: Repository) -> Repository:
    """Persist a validated repository domain record."""
    row = RepositoryRow(
        id=repository.id,
        owner_id=repository.owner_id,
        name=repository.name,
        created_at=repository.created_at,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _to_repository(row)


def get_repository(
    session: Session,
    repository_id: UUID,
    *,
    owner_id: UUID,
) -> Optional[Repository]:
    """Return a repository only when it belongs to ``owner_id``.

    The owner is mandatory so that no caller can perform an unscoped lookup by
    omitting it. Rows without an owner are never returned.
    """
    if not isinstance(owner_id, UUID):
        raise TypeError("owner_id must be a UUID")
    row = session.scalar(
        select(RepositoryRow).where(
            RepositoryRow.id == repository_id,
            RepositoryRow.owner_id == owner_id,
        )
    )
    return _to_repository(row) if row is not None else None


def create_revision(
    session: Session,
    revision: Revision,
    *,
    owner_id: UUID,
) -> Optional[Tuple[Revision, bool]]:
    """Create a revision idempotently; return the record and whether it was new."""
    owned_repository_id = session.scalar(
        select(RepositoryRow.id).where(
            RepositoryRow.id == revision.repository_id,
            RepositoryRow.owner_id == owner_id,
        )
    )
    if owned_repository_id is None:
        return None

    identity = (revision.repository_id, revision.commit_sha)
    existing = session.get(RevisionRow, identity)
    if existing is not None:
        return _to_revision(existing), False

    row = RevisionRow(
        repository_id=revision.repository_id,
        commit_sha=revision.commit_sha,
        created_at=revision.created_at,
    )
    session.add(row)

    try:
        session.commit()
    except IntegrityError:
        # A concurrent request may have inserted the same revision after our
        # initial lookup. Treat that race the same as a normal duplicate.
        session.rollback()
        existing = session.get(RevisionRow, identity)
        if existing is None:
            raise
        return _to_revision(existing), False

    session.refresh(row)
    return _to_revision(row), True


def get_revision(
    session: Session,
    repository_id: UUID,
    commit_sha: str,
    *,
    owner_id: UUID,
) -> Optional[Revision]:
    """Return a revision only when its repository belongs to the principal."""
    row = session.scalar(
        select(RevisionRow)
        .join(RepositoryRow, RevisionRow.repository_id == RepositoryRow.id)
        .where(
            RevisionRow.repository_id == repository_id,
            RevisionRow.commit_sha == commit_sha,
            RepositoryRow.owner_id == owner_id,
        )
    )
    return _to_revision(row) if row is not None else None
