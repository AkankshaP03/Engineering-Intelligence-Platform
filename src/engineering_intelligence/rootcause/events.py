"""Small, source-neutral, privacy-conscious incident event records."""

from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Literal
from uuid import UUID, uuid4


EventSource = Literal["incident", "logs", "ci", "deployment", "git"]
EventKind = Literal[
    "incident_opened",
    "incident_resolved",
    "log_error",
    "ci_failure",
    "deployment",
    "commit",
]

_SOURCE_FOR_KIND: dict[EventKind, EventSource] = {
    "incident_opened": "incident",
    "incident_resolved": "incident",
    "log_error": "logs",
    "ci_failure": "ci",
    "deployment": "deployment",
    "commit": "git",
}
_MAX_SUMMARY_INPUT_CHARS = 10_000
_FULL_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_REFERENCE = re.compile(r"[A-Za-z0-9._:/#-]{1,160}\Z")
_KEY_VALUE_SECRET = re.compile(
    r"(?i)\b(authorization|api[_-]?key|access[_-]?token|token|password|secret)"
    r"\s*[:=]\s*([^\s,;]+)"
)
_BEARER_SECRET = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_TOKEN_SECRET = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
)


def _require_aware(value: datetime, name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")


def _clean_summary(summary: str) -> str:
    if not isinstance(summary, str):
        raise ValueError("summary must be text")
    if len(summary) > _MAX_SUMMARY_INPUT_CHARS:
        raise ValueError("summary input exceeds the 10000-character limit")
    # Remove control characters, collapse multiline input, and redact common
    # credential forms. This is minimization, not comprehensive secret scanning.
    clean = "".join(
        " " if ord(character) < 32 or ord(character) == 127 else character
        for character in summary
    )
    clean = " ".join(clean.split())
    clean = _KEY_VALUE_SECRET.sub(r"\1=[REDACTED]", clean)
    clean = _BEARER_SECRET.sub("Bearer [REDACTED]", clean)
    clean = _TOKEN_SECRET.sub("[REDACTED]", clean)
    clean = clean[:300].strip()
    if not clean:
        raise ValueError("summary must contain text")
    return clean


@dataclass(frozen=True)
class NormalizedEvent:
    """A compact event fact with repository, time, and source provenance."""

    event_id: UUID
    repository_id: UUID
    source: EventSource
    kind: EventKind
    occurred_at: datetime
    summary: str = field(repr=False)
    source_reference: str = field(repr=False)
    revision_sha: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, UUID) or not isinstance(self.repository_id, UUID):
            raise ValueError("event and repository IDs must be UUIDs")
        _require_aware(self.occurred_at, "occurred_at")
        if self.kind not in _SOURCE_FOR_KIND or _SOURCE_FOR_KIND[self.kind] != self.source:
            raise ValueError("event kind is not valid for its source")
        if self.summary != _clean_summary(self.summary):
            raise ValueError("summary must be normalized before constructing an event")
        if not isinstance(self.source_reference, str) or not _REFERENCE.fullmatch(
            self.source_reference
        ):
            raise ValueError("source_reference must be a short, URL-safe identifier")
        if self.revision_sha is not None and not _FULL_SHA.fullmatch(self.revision_sha):
            raise ValueError("revision_sha must be a full lowercase Git object ID")


def normalize_event(
    *,
    repository_id: UUID,
    source: EventSource,
    kind: EventKind,
    occurred_at: datetime,
    summary: str,
    source_reference: str,
    revision_sha: str | None = None,
    event_id: UUID | None = None,
) -> NormalizedEvent:
    """Normalize one adapter-supplied event without retaining its raw payload."""
    return NormalizedEvent(
        event_id=event_id or uuid4(),
        repository_id=repository_id,
        source=source,
        kind=kind,
        occurred_at=occurred_at,
        summary=_clean_summary(summary),
        source_reference=source_reference,
        revision_sha=revision_sha,
    )


@dataclass(frozen=True)
class IncidentCase:
    """The incident anchor used to select an investigation time window."""

    incident_id: UUID
    repository_id: UUID
    opened_at: datetime
    title: str = field(repr=False)
    resolved_at: datetime | None = None
    revision_sha: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.incident_id, UUID) or not isinstance(self.repository_id, UUID):
            raise ValueError("incident and repository IDs must be UUIDs")
        _require_aware(self.opened_at, "opened_at")
        if self.resolved_at is not None:
            _require_aware(self.resolved_at, "resolved_at")
            if self.resolved_at < self.opened_at:
                raise ValueError("resolved_at must not precede opened_at")
        clean_title = _clean_summary(self.title)
        if clean_title != self.title:
            raise ValueError("title must be normalized before constructing an incident")
        if self.revision_sha is not None and not _FULL_SHA.fullmatch(self.revision_sha):
            raise ValueError("revision_sha must be a full lowercase Git object ID")

    @classmethod
    def create(
        cls,
        *,
        repository_id: UUID,
        opened_at: datetime,
        title: str,
        resolved_at: datetime | None = None,
        revision_sha: str | None = None,
        incident_id: UUID | None = None,
    ) -> "IncidentCase":
        """Build an incident anchor with a bounded, normalized title."""
        return cls(
            incident_id=incident_id or uuid4(),
            repository_id=repository_id,
            opened_at=opened_at,
            title=_clean_summary(title),
            resolved_at=resolved_at,
            revision_sha=revision_sha,
        )
