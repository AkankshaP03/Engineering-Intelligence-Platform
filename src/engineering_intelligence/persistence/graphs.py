"""Owner-scoped persistence for revision-bound code graphs."""

from dataclasses import asdict
from datetime import datetime, timezone
import json
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from engineering_intelligence.graph.imports import (
    CodeGraph,
    FileNode,
    ImportEdge,
    ModuleNode,
)
from engineering_intelligence.parsing.python_ast import (
    AttributeReference,
    MemberRead,
    CallReference,
    DocumentationReference,
    ParseDiagnostic,
    ParsedSymbol,
    RouteReference,
)
from engineering_intelligence.persistence.models import (
    GraphIndexRow,
    RepositoryRow,
    RevisionRow,
)


MAX_GRAPH_JSON_BYTES = 32_000_000
# Version 1 is the current artifact shape. Artifacts written before versioning
# have no field and are decoded with the same optional-field defaults.
GRAPH_SCHEMA_VERSION = 1


class GraphPersistenceLimitExceeded(ValueError):
    """Serialized graph metadata is too large to persist safely."""


class UnsupportedGraphSchema(ValueError):
    """A stored graph artifact uses a schema version this code cannot read."""


def _encode_graph(graph: CodeGraph) -> dict:
    payload = asdict(graph)
    payload["repository_id"] = str(graph.repository_id)
    payload["schema_version"] = GRAPH_SCHEMA_VERSION
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    if len(encoded.encode("utf-8")) > MAX_GRAPH_JSON_BYTES:
        raise GraphPersistenceLimitExceeded(
            "extracted graph metadata exceeds the persistence size limit"
        )
    # JSON round-tripping normalizes tuples into JSON arrays before SQLAlchemy's
    # JSON type serializes the payload for the selected database dialect.
    return json.loads(encoded)


def _decode_graph(row: GraphIndexRow) -> CodeGraph:
    payload = row.graph_data
    version = payload.get("schema_version", 0)
    if not isinstance(version, int) or not 0 <= version <= GRAPH_SCHEMA_VERSION:
        raise UnsupportedGraphSchema(
            f"graph artifact schema version {version!r} is not supported"
        )
    modules = tuple(
        ModuleNode(
            **{
                **module,
                "symbols": tuple(
                    ParsedSymbol(**{**symbol, "bases": tuple(symbol.get("bases", ()))})
                    for symbol in module["symbols"]
                ),
                "test_calls": tuple(
                    CallReference(**call) for call in module.get("test_calls", [])
                ),
                "imported_calls": tuple(
                    CallReference(**call) for call in module.get("imported_calls", [])
                ),
                "routes": tuple(
                    RouteReference(**route) for route in module.get("routes", [])
                ),
                "member_reads": tuple(
                    MemberRead(**read) for read in module.get("member_reads", [])
                ),
                "attribute_references": tuple(
                    AttributeReference(**reference)
                    for reference in module.get("attribute_references", [])
                ),
            }
        )
        for module in payload["modules"]
    )
    edges = tuple(
        ImportEdge(
            **{
                **edge,
                "imported_names": tuple(tuple(item) for item in edge["imported_names"]),
            }
        )
        for edge in payload["import_edges"]
    )
    diagnostics = tuple(
        ParseDiagnostic(**diagnostic) for diagnostic in payload["diagnostics"]
    )
    return CodeGraph(
        repository_id=UUID(payload["repository_id"]),
        commit_sha=payload["commit_sha"],
        snapshot_sha256=row.snapshot_sha256,
        modules=modules,
        import_edges=edges,
        diagnostics=diagnostics,
        documentation_references=tuple(
            DocumentationReference(**reference)
            for reference in payload.get("documentation_references", [])
        ),
        file_manifest_complete=payload.get("file_manifest_complete", False),
        files=tuple(FileNode(**item) for item in payload.get("files", [])),
    )


def save_code_graph(session: Session, graph: CodeGraph, *, owner_id: UUID) -> bool:
    """Upsert a graph only when its registered revision belongs to ``owner_id``."""
    authorized_revision = session.scalar(
        select(RevisionRow.commit_sha)
        .join(RepositoryRow, RevisionRow.repository_id == RepositoryRow.id)
        .where(
            RevisionRow.repository_id == graph.repository_id,
            RevisionRow.commit_sha == graph.commit_sha,
            RepositoryRow.owner_id == owner_id,
        )
    )
    if authorized_revision is None:
        return False

    payload = _encode_graph(graph)
    identity = (graph.repository_id, graph.commit_sha)
    row = session.get(GraphIndexRow, identity)
    if row is None:
        row = GraphIndexRow(
            repository_id=graph.repository_id,
            commit_sha=graph.commit_sha,
            snapshot_sha256=graph.snapshot_sha256,
            graph_data=payload,
            indexed_at=datetime.now(timezone.utc),
        )
        session.add(row)
    else:
        row.snapshot_sha256 = graph.snapshot_sha256
        row.graph_data = payload
        row.indexed_at = datetime.now(timezone.utc)

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        row = session.get(GraphIndexRow, identity)
        if row is None:
            raise
        row.snapshot_sha256 = graph.snapshot_sha256
        row.graph_data = payload
        row.indexed_at = datetime.now(timezone.utc)
        session.commit()
    return True


def get_code_graph(
    session: Session,
    repository_id: UUID,
    commit_sha: str,
    *,
    owner_id: UUID,
) -> Optional[CodeGraph]:
    """Load a graph only when the principal owns its parent repository."""
    row = session.scalar(
        select(GraphIndexRow)
        .join(RepositoryRow, GraphIndexRow.repository_id == RepositoryRow.id)
        .where(
            GraphIndexRow.repository_id == repository_id,
            GraphIndexRow.commit_sha == commit_sha,
            RepositoryRow.owner_id == owner_id,
        )
    )
    return _decode_graph(row) if row is not None else None
