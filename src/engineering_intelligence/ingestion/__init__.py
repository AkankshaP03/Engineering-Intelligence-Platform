"""Safe, deterministic repository snapshot ingestion."""

from engineering_intelligence.ingestion.snapshot import (
    FileSnapshot,
    IngestionError,
    IngestionLimitExceeded,
    IngestionLimits,
    InvalidRepositoryRoot,
    RepositorySnapshot,
    snapshot_paths,
    snapshot_repository,
)
from engineering_intelligence.ingestion.revision import (
    GitOperationError,
    RevisionCheckoutMismatch,
    snapshot_git_commit,
    snapshot_git_revision,
)

__all__ = [
    "FileSnapshot",
    "GitOperationError",
    "IngestionError",
    "IngestionLimitExceeded",
    "IngestionLimits",
    "InvalidRepositoryRoot",
    "RepositorySnapshot",
    "RevisionCheckoutMismatch",
    "snapshot_paths",
    "snapshot_repository",
    "snapshot_git_commit",
    "snapshot_git_revision",
]
