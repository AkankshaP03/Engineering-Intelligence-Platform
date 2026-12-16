"""FastAPI application for repository and revision records."""

from collections import Counter
import os
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, sessionmaker

from engineering_intelligence.api.security import (
    AuthenticatedPrincipal,
    authentication_dependency,
)
from engineering_intelligence.api.schemas import (
    ChangeImpactRequest,
    ChangeImpactResponse,
    ApiImpactResponse,
    DocumentationImpactResponse,
    FileChangeResponse,
    GraphAnalysisResponse,
    ImportImpactResponse,
    ModuleChangeResponse,
    MethodTestImpactResponse,
    RepositoryCreate,
    ReexportTestImpactResponse,
    RepositoryResponse,
    RevisionCreate,
    RevisionResponse,
    SymbolChangeResponse,
    SymbolTestImpactResponse,
    TestImpactResponse,
    TestCallImpactResponse,
    TestCallPathImpactResponse,
    TestCallTwoHopImpactResponse,
)
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph import (
    CodeGraph,
    ImpactAnalysisError,
    build_import_graph,
    compare_graphs,
)
from engineering_intelligence.ingestion import (
    IngestionError,
    IngestionLimitExceeded,
    snapshot_git_revision,
)
from engineering_intelligence.parsing import parse_snapshot
from engineering_intelligence.persistence.catalog import (
    create_repository,
    create_revision,
    get_repository,
    get_revision,
)
from engineering_intelligence.persistence.database import SessionLocal, get_session
from engineering_intelligence.persistence.graphs import (
    GraphPersistenceLimitExceeded,
    UnsupportedGraphSchema,
    get_code_graph,
    save_code_graph,
)


# One row per ChangeGuard evidence signal: report attribute, response count
# field, and response item model. Each signal stays a separate, labeled list;
# this table only removes repeated count/clip/truncation code.
_CHANGE_IMPACT_SIGNALS = (
    ("changed_files", "changed_file_count", FileChangeResponse),
    ("changed_modules", "changed_module_count", ModuleChangeResponse),
    ("changed_symbols", "changed_symbol_count", SymbolChangeResponse),
    ("import_impacts", "import_impact_count", ImportImpactResponse),
    ("test_candidates", "test_candidate_count", TestImpactResponse),
    ("symbol_test_candidates", "symbol_test_candidate_count", SymbolTestImpactResponse),
    ("test_call_candidates", "test_call_candidate_count", TestCallImpactResponse),
    (
        "test_call_path_candidates",
        "test_call_path_candidate_count",
        TestCallPathImpactResponse,
    ),
    (
        "test_call_two_hop_candidates",
        "test_call_two_hop_candidate_count",
        TestCallTwoHopImpactResponse,
    ),
    ("api_candidates", "api_candidate_count", ApiImpactResponse),
    (
        "documentation_candidates",
        "documentation_candidate_count",
        DocumentationImpactResponse,
    ),
    (
        "reexport_test_candidates",
        "reexport_test_candidate_count",
        ReexportTestImpactResponse,
    ),
    (
        "method_test_candidates",
        "method_test_candidate_count",
        MethodTestImpactResponse,
    ),
)


def _not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _require_owned_repository(
    session: Session, repository_id: UUID, principal: AuthenticatedPrincipal
) -> Repository:
    repository = get_repository(session, repository_id, owner_id=principal.owner_id)
    if repository is None:
        raise _not_found("Repository not found")
    return repository


def _validated_revision(
    repository_id: UUID, commit_sha: str, *, detail: str | None = None
) -> Revision:
    """Apply the domain full-hash rule to path parameters as well as bodies."""
    try:
        return Revision(repository_id=repository_id, commit_sha=commit_sha)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail or str(exc),
        ) from exc


def _load_graph(
    session: Session,
    repository_id: UUID,
    commit_sha: str,
    principal: AuthenticatedPrincipal,
) -> CodeGraph | None:
    try:
        return get_code_graph(
            session, repository_id, commit_sha, owner_id=principal.owner_id
        )
    except UnsupportedGraphSchema as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stored graph uses an unsupported schema; re-index the revision",
        ) from exc


def _graph_analysis_response(graph: CodeGraph) -> GraphAnalysisResponse:
    return GraphAnalysisResponse(
        repository_id=graph.repository_id,
        commit_sha=graph.commit_sha,
        snapshot_sha256=graph.snapshot_sha256,
        module_count=len(graph.modules),
        symbol_count=sum(len(module.symbols) for module in graph.modules),
        import_edge_count=len(graph.import_edges),
        import_resolution_counts=dict(
            Counter(edge.resolution_status for edge in graph.import_edges)
        ),
        diagnostic_count=len(graph.diagnostics),
    )


def create_app(
    session_factory: sessionmaker = SessionLocal,
    *,
    api_tokens: dict[str, UUID] | None = None,
    checkout_root: str | os.PathLike[str] | None = None,
) -> FastAPI:
    """Create the API with injectable persistence and checkout configuration."""
    app = FastAPI(
        title="Engineering Intelligence Platform",
        version="0.1.0",
        description=(
            "Local development API for shared repository and revision records."
        ),
    )

    def request_session():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = request_session
    require_principal = authentication_dependency(api_tokens)
    configured_checkout_root = (
        str(checkout_root)
        if checkout_root is not None
        else os.environ.get("EIP_REPOSITORY_CHECKOUT_ROOT")
    )

    @app.get("/health", tags=["system"])
    def health():
        return {"status": "ok"}

    @app.post(
        "/repositories",
        response_model=RepositoryResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["repositories"],
    )
    def post_repository(
        payload: RepositoryCreate,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        repository = Repository.create(payload.name, owner_id=principal.owner_id)
        saved = create_repository(session, repository)
        return RepositoryResponse.model_validate(saved)

    @app.get(
        "/repositories/{repository_id}",
        response_model=RepositoryResponse,
        tags=["repositories"],
    )
    def read_repository(
        repository_id: UUID,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        repository = _require_owned_repository(session, repository_id, principal)
        return RepositoryResponse.model_validate(repository)

    @app.post(
        "/repositories/{repository_id}/revisions",
        response_model=RevisionResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["revisions"],
    )
    def post_revision(
        repository_id: UUID,
        payload: RevisionCreate,
        response: Response,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        _require_owned_repository(session, repository_id, principal)

        revision = Revision(
            repository_id=repository_id,
            commit_sha=payload.commit_sha,
        )
        result = create_revision(session, revision, owner_id=principal.owner_id)
        if result is None:
            raise _not_found("Repository not found")
        saved, created = result
        if not created:
            response.status_code = status.HTTP_200_OK
        return RevisionResponse.model_validate(saved)

    @app.get(
        "/repositories/{repository_id}/revisions/{commit_sha}",
        response_model=RevisionResponse,
        tags=["revisions"],
    )
    def read_revision(
        repository_id: UUID,
        commit_sha: str,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        _require_owned_repository(session, repository_id, principal)
        revision = _validated_revision(repository_id, commit_sha)
        saved = get_revision(
            session,
            revision.repository_id,
            revision.commit_sha,
            owner_id=principal.owner_id,
        )
        if saved is None:
            raise _not_found("Revision not found")
        return RevisionResponse.model_validate(saved)

    @app.get(
        "/repositories/{repository_id}/revisions/{commit_sha}/graph",
        response_model=GraphAnalysisResponse,
        tags=["repograph"],
    )
    def read_repository_graph(
        repository_id: UUID,
        commit_sha: str,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        revision = _validated_revision(
            repository_id, commit_sha, detail="A full commit SHA is required"
        )
        graph = _load_graph(session, repository_id, revision.commit_sha, principal)
        if graph is None:
            raise _not_found("Graph index not found")
        return _graph_analysis_response(graph)

    @app.post(
        "/repositories/{repository_id}/revisions/{commit_sha}/graph",
        response_model=GraphAnalysisResponse,
        tags=["repograph"],
    )
    def analyze_repository_graph(
        repository_id: UUID,
        commit_sha: str,
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        repository = _require_owned_repository(session, repository_id, principal)
        revision = _validated_revision(
            repository_id, commit_sha, detail="A full commit SHA is required"
        )
        registered_revision = get_revision(
            session,
            repository_id,
            revision.commit_sha,
            owner_id=principal.owner_id,
        )
        if registered_revision is None:
            raise _not_found("Revision not found")
        if not configured_checkout_root:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Repository checkout storage is not configured",
            )

        try:
            trusted_root = Path(configured_checkout_root).expanduser().resolve(strict=True)
            if not trusted_root.is_dir():
                raise OSError("configured checkout root is not a directory")
            checkout = trusted_root / str(repository_id)
            if checkout.is_symlink():
                raise OSError("repository checkout must not be a symlink")
            checkout = checkout.resolve(strict=True)
            if not checkout.is_relative_to(trusted_root) or not checkout.is_dir():
                raise OSError("repository checkout is outside the configured root")
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository checkout is unavailable",
            ) from exc

        try:
            snapshot = snapshot_git_revision(checkout, repository, registered_revision)
            parsed = parse_snapshot(snapshot)
            graph = build_import_graph(repository, registered_revision, parsed)
        except IngestionLimitExceeded as exc:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Repository exceeds the configured analysis limits",
            ) from exc
        except IngestionError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Repository checkout does not match the registered revision",
            ) from exc
        try:
            saved = save_code_graph(session, graph, owner_id=principal.owner_id)
        except GraphPersistenceLimitExceeded as exc:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Extracted graph exceeds the configured persistence limit",
            ) from exc
        if not saved:
            raise _not_found("Revision not found")
        return _graph_analysis_response(graph)

    @app.post(
        "/repositories/{repository_id}/change-impact",
        response_model=ChangeImpactResponse,
        tags=["changeguard"],
    )
    def analyze_change_impact(
        repository_id: UUID,
        payload: ChangeImpactRequest,
        limit: int = Query(default=100, ge=1, le=200),
        principal: AuthenticatedPrincipal = Depends(require_principal),
        session: Session = Depends(get_session),
    ):
        _require_owned_repository(session, repository_id, principal)
        base_revision = _validated_revision(
            repository_id,
            payload.base_commit_sha,
            detail="Full commit SHAs are required",
        )
        head_revision = _validated_revision(
            repository_id,
            payload.head_commit_sha,
            detail="Full commit SHAs are required",
        )

        registered = [
            get_revision(
                session,
                repository_id,
                revision.commit_sha,
                owner_id=principal.owner_id,
            )
            for revision in (base_revision, head_revision)
        ]
        if any(item is None for item in registered):
            raise _not_found("Revision not found")

        base_graph, head_graph = (
            _load_graph(session, repository_id, item.commit_sha, principal)
            for item in registered
        )
        if base_graph is None or head_graph is None:
            raise _not_found("Graph index not found for one or both revisions")

        try:
            report = compare_graphs(base_graph, head_graph)
        except ImpactAnalysisError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Stored graphs cannot be compared",
            ) from exc

        signal_fields: dict[str, object] = {}
        truncated = False
        for attribute, count_field, item_model in _CHANGE_IMPACT_SIGNALS:
            items = getattr(report, attribute)
            signal_fields[count_field] = len(items)
            signal_fields[attribute] = [
                item_model.model_validate(item, from_attributes=True)
                for item in items[:limit]
            ]
            truncated = truncated or len(items) > limit

        return ChangeImpactResponse(
            repository_id=report.repository_id,
            base_commit_sha=report.base_commit_sha,
            head_commit_sha=report.head_commit_sha,
            base_snapshot_sha256=base_graph.snapshot_sha256,
            head_snapshot_sha256=head_graph.snapshot_sha256,
            truncated=truncated,
            **signal_fields,
        )

    return app


app = create_app()
