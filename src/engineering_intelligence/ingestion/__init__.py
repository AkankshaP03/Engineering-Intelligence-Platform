"""Safe, deterministic repository snapshot ingestion."""

from engineering_intelligence.ingestion.snapshot import (
    FileSnapshot,
    IngestionError,
    IngestionLimitExceeded,
    IngestionLimits,
    InvalidRepositoryRoot,
    RepositorySnapshot,
    snapshot_repository,
)

__all__ = [
    "FileSnapshot",
    "IngestionError",
    "IngestionLimitExceeded",
    "IngestionLimits",
    "InvalidRepositoryRoot",
    "RepositorySnapshot",
    "snapshot_repository",
]
