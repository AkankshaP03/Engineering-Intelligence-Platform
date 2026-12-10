"""Persistence operations for repository and revision domain records."""

from typing import Tuple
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
    owner_id: UUID | None = None,
):
    """Return a repository record, optionally scoped to its owner."""
    if owner_id is None:
        row = session.get(RepositoryRow, repository_id)
    else:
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
) -> Tuple[Revision, bool]:
    """Create a revision idempotently; return the record and whether it was new."""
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
):
    """Return a revision domain record, or None when it does not exist."""
    row = session.get(RevisionRow, (repository_id, commit_sha))
    return _to_revision(row) if row is not None else None
