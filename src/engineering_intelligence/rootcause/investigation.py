"""Historical incident retrieval and cautious deployment investigation leads."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from engineering_intelligence.retrieval.lexical import tokenize
from engineering_intelligence.rootcause.events import IncidentCase, NormalizedEvent
from engineering_intelligence.rootcause.timeline import (
    IncidentTimeline,
    TimelineError,
    build_incident_timeline,
)


_STOPWORDS = frozenset(
    {"a", "an", "and", "after", "before", "for", "in", "is", "of", "the", "to", "was", "with"}
)
_MAX_HISTORY_CASES = 500


class InvestigationError(ValueError):
    """Historical or current evidence cannot be compared safely."""


@dataclass(frozen=True)
class HistoricalIncident:
    """An incident and its normalized evidence retained for local comparison."""

    incident: IncidentCase
    events: tuple[NormalizedEvent, ...]

    def __post_init__(self) -> None:
        if len(self.events) > 10_000:
            raise ValueError("historical incident exceeds the 10000-event limit")
        if len({event.event_id for event in self.events}) != len(self.events):
            raise ValueError("historical incident event IDs must be unique")
        if any(event.repository_id != self.incident.repository_id for event in self.events):
            raise ValueError("historical event belongs to a different repository")


@dataclass(frozen=True)
class SimilarIncident:
    """A prior incident ranked by lexical overlap with auditable matching facts."""

    incident: IncidentCase
    score: float
    shared_terms: tuple[str, ...]
    matched_event_ids: tuple[UUID, ...]
    matched_events: tuple[NormalizedEvent, ...]
    matched_event_kinds: tuple[str, ...]
    revision_match: bool | None


def _terms(incident: IncidentCase, events: tuple[NormalizedEvent, ...]) -> Counter[str]:
    text = [incident.title]
    text.extend(
        event.summary
        for event in events
        if event.kind in {"log_error", "ci_failure", "deployment"}
    )
    return Counter(token for token in tokenize(" ".join(text)) if token not in _STOPWORDS)


def find_similar_incidents(
    incident: IncidentCase,
    query_events: tuple[NormalizedEvent, ...],
    history: tuple[HistoricalIncident, ...],
    *,
    top_k: int = 5,
) -> tuple[SimilarIncident, ...]:
    """Rank earlier same-repository incidents with weighted lexical Jaccard.

    The score measures term overlap only. It is a retrieval ranking signal, not
    a probability that two incidents share a root cause.
    """
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k <= 0:
        raise InvestigationError("top_k must be a positive integer")
    if len(history) > _MAX_HISTORY_CASES:
        raise InvestigationError("history exceeds the 500-incident limit")
    if len(query_events) > 10_000:
        raise InvestigationError("query exceeds the 10000-event limit")
    if len({item.incident.incident_id for item in history}) != len(history):
        raise InvestigationError("historical incident IDs must be unique")
    if any(event.repository_id != incident.repository_id for event in query_events):
        raise InvestigationError("query events must belong to the incident repository")
    if len({event.event_id for event in query_events}) != len(query_events):
        raise InvestigationError("query event IDs must be unique")

    query_terms = _terms(incident, query_events)
    candidates: list[tuple[tuple[float, int, int, datetime, str], SimilarIncident]] = []
    for historical in history:
        previous = historical.incident
        if previous.repository_id != incident.repository_id:
            raise InvestigationError("history contains another repository")
        if previous.incident_id == incident.incident_id or previous.opened_at >= incident.opened_at:
            continue
        previous_terms = _terms(previous, historical.events)
        union = query_terms.keys() | previous_terms.keys()
        denominator = sum(max(query_terms[term], previous_terms[term]) for term in union)
        if not denominator:
            continue
        shared = tuple(sorted(query_terms.keys() & previous_terms.keys()))
        numerator = sum(min(query_terms[term], previous_terms[term]) for term in shared)
        score = numerator / denominator
        if score <= 0:
            continue
        query_kind_set = {event.kind for event in query_events}
        matched_events = tuple(
            event for event in historical.events
            if event.kind in query_kind_set
            and any(term in query_terms for term in tokenize(event.summary))
        )
        matched_kinds = tuple(sorted({event.kind for event in matched_events}))
        revision_match = (
            previous.revision_sha == incident.revision_sha
            if previous.revision_sha is not None and incident.revision_sha is not None
            else None
        )
        result = SimilarIncident(
            incident=previous,
            score=score,
            shared_terms=shared,
            matched_event_ids=tuple(sorted((event.event_id for event in matched_events), key=str)),
            matched_events=matched_events,
            matched_event_kinds=matched_kinds,
            revision_match=revision_match,
        )
        sort_key = (
            -score,
            -(revision_match is True),
            -len(matched_kinds),
            -previous.opened_at.timestamp(),
            str(previous.incident_id),
        )
        candidates.append((sort_key, result))
    candidates.sort(key=lambda item: item[0])
    return tuple(result for _, result in candidates[:top_k])


@dataclass(frozen=True)
class DeploymentHypothesis:
    """A cautious deployment hypothesis, supported by temporal evidence."""

    rank: int
    event_id: UUID
    source_reference: str
    occurred_at: datetime
    elapsed_seconds_before_incident: float
    revision_match: bool | None
    interpretation: str
    supporting_event_ids: tuple[UUID, ...]
    counterevidence_event_ids: tuple[UUID, ...]
    evidence_label: Literal["candidate_lead"] = "candidate_lead"
    counterevidence_status: Literal["not_evaluated"] = "not_evaluated"
    causal_conclusion: Literal[False] = False


def find_deployment_hypotheses(
    incident: IncidentCase,
    timeline: IncidentTimeline,
) -> tuple[DeploymentHypothesis, ...]:
    """Return pre-incident deployment leads, ranking exact SHA matches first."""
    if timeline.incident_id != incident.incident_id:
        raise InvestigationError("timeline belongs to a different incident")
    if timeline.repository_id != incident.repository_id:
        raise InvestigationError("timeline belongs to a different repository")

    deployments = [
        entry.event
        for entry in timeline.entries
        if entry.event.kind == "deployment" and entry.event.occurred_at < incident.opened_at
    ]
    deployments.sort(
        key=lambda event: (
            -(
                incident.revision_sha is not None
                and event.revision_sha == incident.revision_sha
            ),
            -(event.occurred_at.timestamp()),
            str(event.event_id),
        )
    )
    leads: list[DeploymentHypothesis] = []
    for rank, event in enumerate(deployments, start=1):
        revision_match = (
            event.revision_sha == incident.revision_sha
            if event.revision_sha is not None and incident.revision_sha is not None
            else None
        )
        leads.append(
            DeploymentHypothesis(
                rank=rank,
                event_id=event.event_id,
                source_reference=event.source_reference,
                occurred_at=event.occurred_at,
                elapsed_seconds_before_incident=(incident.opened_at - event.occurred_at).total_seconds(),
                revision_match=revision_match,
                interpretation=(
                    "This deployment preceded incident opening and is a candidate to inspect. "
                    + (
                        "Its full commit SHA matches the incident revision."
                        if revision_match is True
                        else "Its full commit SHA differs from the incident revision."
                        if revision_match is False
                        else "No full commit SHA is available for comparison."
                    )
                ),
                supporting_event_ids=(event.event_id,),
                counterevidence_event_ids=(),
            )
        )
    return tuple(leads)


@dataclass(frozen=True)
class RootCauseInvestigation:
    """Deterministic investigation evidence, not a generated root-cause claim."""

    incident_id: UUID
    repository_id: UUID
    timeline: IncidentTimeline
    similar_incidents: tuple[SimilarIncident, ...]
    deployment_hypotheses: tuple[DeploymentHypothesis, ...]
    conclusion: Literal["no_cause_asserted"] = "no_cause_asserted"


def investigate_incident(
    incident: IncidentCase,
    events: tuple[NormalizedEvent, ...],
    history: tuple[HistoricalIncident, ...],
    *,
    top_k: int = 5,
) -> RootCauseInvestigation:
    """Build timeline, historical matches, and deployment leads in one report."""
    try:
        timeline = build_incident_timeline(incident, events)
    except TimelineError as error:
        raise InvestigationError(str(error)) from error
    return RootCauseInvestigation(
        incident_id=incident.incident_id,
        repository_id=incident.repository_id,
        timeline=timeline,
        similar_incidents=find_similar_incidents(incident, events, history, top_k=top_k),
        deployment_hypotheses=find_deployment_hypotheses(incident, timeline),
    )
