"""Local bearer-token authentication and repository principal identity."""

from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from typing import Mapping
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """The configured principal associated with a valid API token."""

    owner_id: UUID


@dataclass(frozen=True)
class _TokenRecord:
    digest: bytes = field(repr=False)
    owner_id: UUID


def _token_mapping(api_tokens: Mapping[str, UUID] | None) -> Mapping[str, UUID]:
    if api_tokens is not None:
        return api_tokens
    raw = os.environ.get("EIP_API_TOKENS", "")
    if not raw:
        return {}
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("EIP_API_TOKENS must be a JSON object") from error
    if not isinstance(decoded, dict):
        raise ValueError("EIP_API_TOKENS must be a JSON object")
    mapping: dict[str, UUID] = {}
    for token, owner in decoded.items():
        try:
            mapping[token] = UUID(owner)
        except (TypeError, ValueError, AttributeError) as error:
            raise ValueError("EIP_API_TOKENS values must be principal UUIDs") from error
    return mapping


def _token_records(api_tokens: Mapping[str, UUID] | None) -> tuple[_TokenRecord, ...]:
    records: list[_TokenRecord] = []
    for token, owner_id in _token_mapping(api_tokens).items():
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError("API bearer tokens must contain at least 32 characters")
        if not isinstance(owner_id, UUID):
            raise ValueError("API token principals must be UUIDs")
        records.append(
            _TokenRecord(
                digest=hashlib.sha256(token.encode("utf-8")).digest(),
                owner_id=owner_id,
            )
        )
    return tuple(records)


def authentication_dependency(api_tokens: Mapping[str, UUID] | None):
    """Create a fail-closed dependency for the configured token registry."""
    token_records = _token_records(api_tokens)
    bearer = HTTPBearer(auto_error=False)

    def require_principal(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> AuthenticatedPrincipal:
        if not token_records:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="API authentication is not configured",
            )
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Bearer authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        presented = hashlib.sha256(credentials.credentials.encode("utf-8")).digest()
        principal: AuthenticatedPrincipal | None = None
        for record in token_records:
            if hmac.compare_digest(presented, record.digest):
                principal = AuthenticatedPrincipal(record.owner_id)
        if principal is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return principal

    return require_principal
