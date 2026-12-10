"""Deterministic temporal correlation for an incident evidence timeline."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from engineering_intelligence.rootcause.events import IncidentCase, NormalizedEvent

_MAX_TIMELINE_EVENTS = 10_000


CorrelationBasis = Literal["matching_revision_and_time", "same_repository_and_time"]


class TimelineError(ValueError):
    """Events cannot safely be correlated to the requested incident."""


@dataclass(frozen=True)
class TimelineEntry:
    """One event included with a transparent correlation basis."""

    event: NormalizedEvent
    correlation_basis: CorrelationBasis


@dataclass(frozen=True)
class IncidentTimeline:
    """A chronological, repository-scoped set of event evidence."""

    incident_id: UUID
    repository_id: UUID
    window_start: datetime
    window_end: datetime
    entries: tuple[TimelineEntry, ...]
    excluded_outside_window_count: int


def build_incident_timeline(
    incident: IncidentCase,
    events: tuple[NormalizedEvent, ...],
    *,
    before: timedelta = timedelta(hours=6),
    after: timedelta = timedelta(hours=2),
) -> IncidentTimeline:
    """Select same-repository events in a fixed window around an incident.

    Matching a revision is marked as stronger correlation evidence but does not
    imply that a commit or deployment caused the incident.
    """
    if before < timedelta(0) or after < timedelta(0):
        raise TimelineError("incident time-window durations must not be negative")
    if len(events) > _MAX_TIMELINE_EVENTS:
        raise TimelineError("timeline request exceeds the 10000-event limit")
    window_start = incident.opened_at - before
    window_end = (incident.resolved_at or incident.opened_at) + after
    if len({event.event_id for event in events}) != len(events):
        raise TimelineError("event IDs must be unique within a timeline request")
    for event in events:
        if event.repository_id != incident.repository_id:
            raise TimelineError("all events must belong to the incident repository")

    selected = [
        event for event in events if window_start <= event.occurred_at <= window_end
    ]
    selected.sort(key=lambda event: (event.occurred_at, event.kind, str(event.event_id)))
    entries = tuple(
        TimelineEntry(
            event=event,
            correlation_basis=(
                "matching_revision_and_time"
                if incident.revision_sha is not None
                and event.revision_sha == incident.revision_sha
                else "same_repository_and_time"
            ),
        )
        for event in selected
    )
    return IncidentTimeline(
        incident_id=incident.incident_id,
        repository_id=incident.repository_id,
        window_start=window_start,
        window_end=window_end,
        entries=entries,
        excluded_outside_window_count=len(events) - len(selected),
    )
