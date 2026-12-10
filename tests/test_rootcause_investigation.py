"""Replay tests for similar incident search and deployment hypotheses."""

from datetime import datetime
import json
from pathlib import Path
import unittest
from uuid import UUID

from engineering_intelligence.rootcause import (
    HistoricalIncident,
    IncidentCase,
    InvestigationError,
    build_incident_timeline,
    find_deployment_hypotheses,
    find_similar_incidents,
    investigate_incident,
    normalize_event,
)


FIXTURE = Path(__file__).parent / "fixtures" / "rootcause_investigation.json"


def _datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _load_fixture():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    repository_id = UUID(data["repository_id"])
    incident_data = data["incident"]
    incident = IncidentCase.create(
        incident_id=UUID(incident_data["incident_id"]),
        repository_id=repository_id,
        title=incident_data["title"],
        opened_at=_datetime(incident_data["opened_at"]),
        resolved_at=_datetime(incident_data["resolved_at"]),
        revision_sha=incident_data["revision_sha"],
    )

    def event_from(source_data):
        return normalize_event(
            event_id=UUID(source_data["event_id"]),
            repository_id=repository_id,
            source=source_data["source"],
            kind=source_data["kind"],
            occurred_at=_datetime(source_data["occurred_at"]),
            summary=source_data["summary"],
            source_reference=source_data["source_reference"],
            revision_sha=source_data["revision_sha"],
        )

    query_events = tuple(event_from(event) for event in data["events"])
    history = []
    for history_data in data["history"]:
        previous = IncidentCase.create(
            incident_id=UUID(history_data["incident_id"]),
            repository_id=repository_id,
            title=history_data["title"],
            opened_at=_datetime(history_data["opened_at"]),
            resolved_at=_datetime(history_data["resolved_at"]),
            revision_sha=history_data["revision_sha"],
        )
        previous_events = tuple(event_from(event) for event in history_data["events"])
        history.append(HistoricalIncident(previous, previous_events))
    return incident, query_events, tuple(history)


class RootCauseInvestigationTests(unittest.TestCase):
    def test_replay_ranks_similar_historical_incidents_with_matching_evidence(self):
        incident, events, history = _load_fixture()

        results = find_similar_incidents(incident, events, history, top_k=3)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].incident.incident_id, history[0].incident.incident_id)
        self.assertGreater(results[0].score, 0)
        self.assertTrue(results[0].revision_match)
        self.assertIn("payment", results[0].shared_terms)
        self.assertEqual(results[0].matched_event_kinds, ("log_error",))
        self.assertEqual(results[0].matched_event_ids, (history[0].events[0].event_id,))
        self.assertEqual(
            results[0].matched_events[0].source_reference,
            history[0].events[0].source_reference,
        )

    def test_integrated_report_returns_candidate_hypotheses_not_cause_claims(self):
        incident, events, history = _load_fixture()

        report = investigate_incident(incident, events, history)

        self.assertEqual(report.conclusion, "no_cause_asserted")
        self.assertEqual(len(report.similar_incidents), 2)
        self.assertEqual(len(report.deployment_hypotheses), 1)
        hypothesis = report.deployment_hypotheses[0]
        self.assertEqual(hypothesis.source_reference, "deploy/10")
        self.assertEqual(hypothesis.supporting_event_ids, (events[0].event_id,))
        self.assertEqual(hypothesis.counterevidence_event_ids, ())
        self.assertTrue(hypothesis.revision_match)
        self.assertEqual(hypothesis.evidence_label, "candidate_lead")
        self.assertEqual(hypothesis.counterevidence_status, "not_evaluated")
        self.assertFalse(hypothesis.causal_conclusion)
        self.assertIn("candidate to inspect", hypothesis.interpretation)

    def test_excludes_future_history_and_rejects_cross_repository_evidence(self):
        incident, events, history = _load_fixture()
        future = IncidentCase.create(
            repository_id=incident.repository_id,
            title="Payment request timeout",
            opened_at=datetime.fromisoformat("2025-04-11T10:00:00+00:00"),
        )
        with_future = history + (HistoricalIncident(future, ()),)

        results = find_similar_incidents(incident, events, with_future)

        self.assertNotIn(future.incident_id, [item.incident.incident_id for item in results])
        with self.assertRaises(InvestigationError):
            find_similar_incidents(incident, events * 5_001, history)
        other_repository = IncidentCase.create(
            repository_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
            title="Payment timeout",
            opened_at=datetime.fromisoformat("2025-03-01T10:00:00+00:00"),
        )
        with self.assertRaises(ValueError):
            find_similar_incidents(
                incident,
                events,
                history + (HistoricalIncident(other_repository, ()),),
            )

        altered_timeline = build_incident_timeline(incident, events)
        with self.assertRaises(InvestigationError):
            find_deployment_hypotheses(future, altered_timeline)


if __name__ == "__main__":
    unittest.main()
