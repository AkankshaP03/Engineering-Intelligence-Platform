"""Tests for shared repository and revision domain invariants."""

from dataclasses import FrozenInstanceError
from datetime import datetime
import unittest
from uuid import UUID

from engineering_intelligence.domain.repositories import Repository, Revision


class RepositoryTests(unittest.TestCase):
    def test_create_generates_identity_and_normalizes_name(self):
        repository = Repository.create("  payments-service  ")

        self.assertIsInstance(repository.id, UUID)
        self.assertEqual(repository.name, "payments-service")
        self.assertIsNotNone(repository.created_at.tzinfo)

    def test_create_rejects_blank_name(self):
        for name in ("", "   ", None):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    Repository.create(name)

    def test_repository_requires_timezone_aware_creation_time(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            Repository.create("payments", created_at=datetime(2026, 1, 1))

    def test_repository_rejects_non_datetime_creation_time(self):
        with self.assertRaisesRegex(ValueError, "must be a datetime"):
            Repository.create("payments", created_at="not-a-datetime")

    def test_repository_is_immutable(self):
        repository = Repository.create("payments")

        with self.assertRaises(FrozenInstanceError):
            repository.name = "orders"


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.repository = Repository.create("payments")

    def test_accepts_full_sha1_and_sha256_ids(self):
        for commit_sha in ("a" * 40, "b" * 64):
            with self.subTest(length=len(commit_sha)):
                revision = Revision(self.repository.id, commit_sha)
                self.assertEqual(revision.repository_id, self.repository.id)
                self.assertEqual(revision.commit_sha, commit_sha)

    def test_rejects_abbreviated_or_malformed_commit_ids(self):
        invalid_ids = ("abc1234", "g" * 40, "A" * 40, "a" * 41)

        for commit_sha in invalid_ids:
            with self.subTest(commit_sha=commit_sha):
                with self.assertRaisesRegex(ValueError, "full 40-character"):
                    Revision(self.repository.id, commit_sha)

    def test_revision_requires_repository_uuid(self):
        with self.assertRaisesRegex(ValueError, "repository_id"):
            Revision("payments", "a" * 40)

    def test_revision_requires_timezone_aware_creation_time(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            Revision(
                self.repository.id,
                "a" * 40,
                created_at=datetime(2026, 1, 1),
            )

    def test_revision_is_immutable(self):
        revision = Revision(self.repository.id, "a" * 40)

        with self.assertRaises(FrozenInstanceError):
            revision.commit_sha = "b" * 40


if __name__ == "__main__":
    unittest.main()
