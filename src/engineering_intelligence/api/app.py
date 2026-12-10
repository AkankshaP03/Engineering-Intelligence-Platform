"""FastAPI application for repository and revision records."""

from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Response, status
from sqlalchemy.orm import Session, sessionmaker

from engineering_intelligence.api.security import (
    AuthenticatedPrincipal,
    authentication_dependency,
)
from engineering_intelligence.api.schemas import (
    RepositoryCreate,
    RepositoryResponse,
    RevisionCreate,
    RevisionResponse,
)
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.persistence.catalog import (
    create_repository,
    create_revision,
    get_repository,
    get_revision,
)
from engineering_intelligence.persistence.database import SessionLocal, get_session


def create_app(
    session_factory: sessionmaker = SessionLocal,
    *,
    api_tokens: dict[str, UUID] | None = None,
) -> FastAPI:
    """Create the API with an injectable session factory for tests."""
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
        repository = get_repository(session, repository_id, owner_id=principal.owner_id)
        if repository is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository not found",
            )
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
        repository = get_repository(session, repository_id, owner_id=principal.owner_id)
        if repository is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository not found",
            )

        revision = Revision(
            repository_id=repository_id,
            commit_sha=payload.commit_sha,
        )
        result = create_revision(session, revision, owner_id=principal.owner_id)
        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository not found",
            )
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
        repository = get_repository(session, repository_id, owner_id=principal.owner_id)
        if repository is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository not found",
            )
        # Apply the same full-hash rule to path parameters as request bodies.
        try:
            revision = Revision(
                repository_id=repository_id,
                commit_sha=commit_sha,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        saved = get_revision(
            session,
            revision.repository_id,
            revision.commit_sha,
            owner_id=principal.owner_id,
        )
        if saved is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Revision not found",
            )
        return RevisionResponse.model_validate(saved)

    return app


app = create_app()
