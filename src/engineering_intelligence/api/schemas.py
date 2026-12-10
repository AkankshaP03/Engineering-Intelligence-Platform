"""Pydantic request and response contracts."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositoryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=200)]


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime


class RevisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit_sha: Annotated[
        str,
        Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"),
    ]


class RevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    repository_id: UUID
    commit_sha: str
    created_at: datetime


class GraphAnalysisResponse(BaseModel):
    """Bounded summary of a graph built for one authorized revision."""

    repository_id: UUID
    commit_sha: str
    snapshot_sha256: str
    module_count: int
    symbol_count: int
    import_edge_count: int
    import_resolution_counts: dict[str, int]
    diagnostic_count: int
