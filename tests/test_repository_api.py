"""API and persistence integration tests using an isolated SQLite database."""

import unittest
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from engineering_intelligence.api.app import create_app
from engineering_intelligence.persistence.database import Base
from engineering_intelligence.persistence.models import RevisionRow


class RepositoryApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )
        self.app = create_app(self.session_factory)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def test_health_endpoint(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_create_and_read_repository(self):
        created = self.client.post(
            "/repositories",
            json={"name": "  payments-service  "},
        )

        self.assertEqual(created.status_code, 201)
        body = created.json()
        repository_id = UUID(body["id"])
        self.assertEqual(body["name"], "payments-service")
        self.assertTrue(body["created_at"].endswith("Z") or body["created_at"].endswith("+00:00"))

        fetched = self.client.get(f"/repositories/{repository_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json(), body)

    def test_rejects_blank_and_unexpected_repository_fields(self):
        blank = self.client.post("/repositories", json={"name": "   "})
        extra = self.client.post(
            "/repositories",
            json={"name": "orders", "owner_id": "untrusted"},
        )

        self.assertEqual(blank.status_code, 422)
        self.assertEqual(extra.status_code, 422)

    def test_create_revision_and_repeat_is_idempotent(self):
        repository = self.client.post(
            "/repositories",
            json={"name": "payments"},
        ).json()
        repository_id = repository["id"]
        commit_sha = "a" * 40

        first = self.client.post(
            f"/repositories/{repository_id}/revisions",
            json={"commit_sha": commit_sha},
        )
        second = self.client.post(
            f"/repositories/{repository_id}/revisions",
            json={"commit_sha": commit_sha},
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertTrue(first.json()["created_at"].endswith("Z") or first.json()["created_at"].endswith("+00:00"))

        fetched = self.client.get(
            f"/repositories/{repository_id}/revisions/{commit_sha}"
        )
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json(), first.json())

    def test_invalid_revision_hash_is_rejected_without_persistence(self):
        repository = self.client.post(
            "/repositories",
            json={"name": "payments"},
        ).json()

        response = self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": "abc123"},
        )

        self.assertEqual(response.status_code, 422)
        with self.session_factory() as session:
            count = session.scalar(select(func.count()).select_from(RevisionRow))
        self.assertEqual(count, 0)

    def test_revision_for_missing_repository_returns_404(self):
        response = self.client.post(
            f"/repositories/{UUID(int=1)}/revisions",
            json={"commit_sha": "b" * 40},
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_repository_and_revision_return_404(self):
        repository_id = UUID(int=2)
        repo_response = self.client.get(f"/repositories/{repository_id}")
        revision_response = self.client.get(
            f"/repositories/{repository_id}/revisions/{'c' * 40}"
        )

        self.assertEqual(repo_response.status_code, 404)
        self.assertEqual(revision_response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
