"""Repository and immutable revision identities.

These types contain domain invariants only. API and persistence concerns belong
in adapters so RepoGraph, ChangeGuard, and RootCause can share the same facts.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Optional
from uuid import UUID, uuid4


_GIT_OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_datetime(value: datetime, field_name: str) -> None:
    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone")


@dataclass(frozen=True)
class Repository:
    """A logical repository tracked by the platform."""

    id: UUID
    name: str
    created_at: datetime = field(default_factory=_utc_now)
    owner_id: Optional[UUID] = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID):
            raise ValueError("id must be a UUID")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        if self.name != self.name.strip():
            raise ValueError("name must not have leading or trailing whitespace")
        if self.owner_id is not None and not isinstance(self.owner_id, UUID):
            raise ValueError("owner_id must be a UUID when provided")
        _require_aware_datetime(self.created_at, "created_at")

    @classmethod
    def create(
        cls,
        name: str,
        repository_id: Optional[UUID] = None,
        created_at: Optional[datetime] = None,
        owner_id: Optional[UUID] = None,
    ) -> "Repository":
        """Create a repository with a generated ID and normalized name."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")

        return cls(
            id=repository_id or uuid4(),
            name=name.strip(),
            created_at=created_at or _utc_now(),
            owner_id=owner_id,
        )


@dataclass(frozen=True)
class Revision:
    """An immutable Git commit associated with one logical repository."""

    repository_id: UUID
    commit_sha: str
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not isinstance(self.repository_id, UUID):
            raise ValueError("repository_id must be a UUID")
        if not isinstance(self.commit_sha, str) or not _GIT_OBJECT_ID.fullmatch(
            self.commit_sha
        ):
            raise ValueError(
                "commit_sha must be a full 40-character SHA-1 or "
                "64-character SHA-256 Git object ID in lowercase hex"
            )
        _require_aware_datetime(self.created_at, "created_at")
