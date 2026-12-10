"""Normalization and replay tests for the initial RootCause timeline."""

from datetime import datetime, timedelta, timezone
import unittest
from uuid import uuid4

from engineering_intelligence.rootcause import (
    IncidentCase,
    TimelineError,
    build_incident_timeline,
    normalize_event,
)


class RootCauseTimelineTests(unittest.TestCase):
    def setUp(self):
        self.repository_id = uuid4()
        self.other_repository_id = uuid4()
        self.opened = datetime(2025, 4, 10, 12, tzinfo=timezone.utc)
        self.commit_sha = "a" * 40
        self.incident = IncidentCase.create(
            repository_id=self.repository_id,
            opened_at=self.opened,
            resolved_at=self.opened + timedelta(hours=1),
            title="Checkout errors increased",
            revision_sha=self.commit_sha,
        )

    def _event(
        self,
        kind,
        source,
        occurred_at,
        *,
        repository_id=None,
        revision_sha=None,
        reference="event-123",
        event_id=None,
        summary="Service event",
    ):
        return normalize_event(
            repository_id=repository_id or self.repository_id,
            source=source,
            kind=kind,
            occurred_at=occurred_at,
            summary=summary,
            source_reference=reference,
            revision_sha=revision_sha,
            event_id=event_id,
        )

    def test_normalizes_summaries_redacts_common_secrets_and_bounds_text(self):
        event = self._event(
            "log_error",
            "logs",
            self.opened,
            summary="Auth failed\nBearer abc.def api_key=super-secret",
        )
        long_event = self._event(
            "ci_failure", "ci", self.opened, summary="x" * 500
        )

        self.assertNotIn("abc.def", event.summary)
        self.assertNotIn("super-secret", event.summary)
        self.assertIn("[REDACTED]", event.summary)
        self.assertLessEqual(len(long_event.summary), 300)
        self.assertNotIn("super-secret", repr(event))

    def test_creates_a_sorted_timeline_and_labels_revision_matches(self):
        deployment = self._event(
            "deployment",
            "deployment",
            self.opened - timedelta(minutes=30),
            revision_sha=self.commit_sha,
            reference="deploy/7",
        )
        failure = self._event(
            "ci_failure",
            "ci",
            self.opened + timedelta(minutes=15),
            revision_sha="b" * 40,
            reference="run/8",
        )
        log_error = self._event(
            "log_error",
            "logs",
            self.opened - timedelta(hours=7),
            reference="log/9",
        )

        timeline = build_incident_timeline(
            self.incident,
            (failure, log_error, deployment),
            before=timedelta(hours=1),
            after=timedelta(hours=1),
        )

        self.assertEqual(
            [entry.event.kind for entry in timeline.entries],
            ["deployment", "ci_failure"],
        )
        self.assertEqual(
            [entry.correlation_basis for entry in timeline.entries],
            ["matching_revision_and_time", "same_repository_and_time"],
        )
        self.assertEqual(timeline.excluded_outside_window_count, 1)
        self.assertEqual(timeline.window_start, self.opened - timedelta(hours=1))
        self.assertEqual(timeline.window_end, self.opened + timedelta(hours=2))

    def test_includes_events_at_window_boundaries(self):
        start_event = self._event(
            "commit", "git", self.opened - timedelta(hours=6), reference="commit/1"
        )
        end_event = self._event(
            "incident_resolved",
            "incident",
            self.opened + timedelta(hours=3),
            reference="incident/2",
        )

        timeline = build_incident_timeline(self.incident, (start_event, end_event))

        self.assertEqual(len(timeline.entries), 2)
        self.assertEqual(timeline.excluded_outside_window_count, 0)

    def test_rejects_cross_repository_duplicate_and_invalid_event_evidence(self):
        cross_repo = self._event(
            "deployment",
            "deployment",
            self.opened,
            repository_id=self.other_repository_id,
        )
        duplicate = self._event("log_error", "logs", self.opened)

        with self.assertRaises(TimelineError):
            build_incident_timeline(self.incident, (cross_repo,))
        with self.assertRaises(TimelineError):
            build_incident_timeline(self.incident, (duplicate, duplicate))
        with self.assertRaises(TimelineError):
            build_incident_timeline(self.incident, (duplicate,) * 10_001)
        with self.assertRaises(TimelineError):
            build_incident_timeline(self.incident, (), before=timedelta(seconds=-1))
        with self.assertRaises(ValueError):
            self._event("ci_failure", "logs", self.opened)
        with self.assertRaises(ValueError):
            self._event("commit", "git", self.opened, revision_sha="abcd")
        with self.assertRaises(ValueError):
            self._event("log_error", "logs", self.opened, summary="x" * 10_001)
        with self.assertRaises(ValueError):
            normalize_event(
                repository_id=self.repository_id,
                source="git",
                kind="commit",
                occurred_at=datetime(2025, 4, 10, 12),
                summary="Commit",
                source_reference="commit/3",
            )

    def test_rejects_incident_resolved_before_it_opens(self):
        with self.assertRaises(ValueError):
            IncidentCase.create(
                repository_id=self.repository_id,
                opened_at=self.opened,
                resolved_at=self.opened - timedelta(seconds=1),
                title="Invalid interval",
            )


if __name__ == "__main__":
    unittest.main()
