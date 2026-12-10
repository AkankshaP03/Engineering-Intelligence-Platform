"""API and persistence integration tests using an isolated SQLite database."""

import os
import secrets
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from engineering_intelligence.api.app import create_app
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.persistence.catalog import (
    create_repository,
    create_revision,
    get_revision,
)
from engineering_intelligence.persistence.database import Base
from engineering_intelligence.persistence.graphs import (
    get_code_graph,
    save_code_graph,
)
from engineering_intelligence.persistence.models import (
    GraphIndexRow,
    RepositoryRow,
    RevisionRow,
)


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
        self.owner_id = uuid4()
        self.token = secrets.token_urlsafe(48)
        self.checkout_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.checkout_directory.cleanup)
        self.checkout_root = Path(self.checkout_directory.name)
        self.app = create_app(
            self.session_factory,
            api_tokens={self.token: self.owner_id},
            checkout_root=self.checkout_root,
        )
        self.client = TestClient(
            self.app,
            headers={"Authorization": f"Bearer {self.token}"},
        )

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    @staticmethod
    def _git(root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def _create_repository_checkout(self, repository_id: str) -> tuple[Path, str]:
        checkout = self.checkout_root / repository_id
        checkout.mkdir()
        (checkout / "app.py").write_text(
            "from helpers import normalize\n\n"
            "def serve():\n    return normalize('ready')\n",
            encoding="utf-8",
        )
        (checkout / "helpers.py").write_text(
            "def normalize(value):\n    return value.strip()\n",
            encoding="utf-8",
        )
        self._git(checkout, "init", "--quiet")
        self._git(checkout, "config", "user.name", "EIP API test")
        self._git(checkout, "config", "user.email", "eip-api@example.invalid")
        self._git(checkout, "add", "app.py", "helpers.py")
        self._git(checkout, "commit", "--quiet", "-m", "fixture")
        return checkout, self._git(checkout, "rev-parse", "HEAD")

    def test_health_endpoint(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_repository_routes_require_a_valid_bearer_token(self):
        unauthenticated = TestClient(self.app)
        self.addCleanup(unauthenticated.close)
        missing = unauthenticated.post("/repositories", json={"name": "private"})
        invalid = unauthenticated.get(
            f"/repositories/{UUID(int=3)}",
            headers={"Authorization": f"Bearer {secrets.token_urlsafe(48)}"},
        )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(missing.headers["www-authenticate"], "Bearer")
        self.assertEqual(invalid.status_code, 401)

    def test_protected_routes_fail_closed_when_no_tokens_are_configured(self):
        app = create_app(self.session_factory, api_tokens={})
        with TestClient(app) as client:
            response = client.post("/repositories", json={"name": "private"})

        self.assertEqual(response.status_code, 503)
        with self.session_factory() as session:
            count = session.scalar(select(func.count()).select_from(RepositoryRow))
        self.assertEqual(count, 0)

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
        with self.session_factory() as session:
            saved = session.get(RepositoryRow, repository_id)
        self.assertEqual(saved.owner_id, self.owner_id)

        fetched = self.client.get(f"/repositories/{repository_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json(), body)

    def test_another_principal_cannot_read_or_add_revisions_to_repository(self):
        repository = self.client.post(
            "/repositories", json={"name": "owner-private"}
        ).json()
        other_token = secrets.token_urlsafe(48)
        other_app = create_app(
            self.session_factory,
            api_tokens={other_token: uuid4()},
        )
        with TestClient(
            other_app,
            headers={"Authorization": f"Bearer {other_token}"},
        ) as other_client:
            read = other_client.get(f"/repositories/{repository['id']}")
            create_revision = other_client.post(
                f"/repositories/{repository['id']}/revisions",
                json={"commit_sha": "d" * 40},
            )

        self.assertEqual(read.status_code, 404)
        self.assertEqual(create_revision.status_code, 404)
        with self.session_factory() as session:
            revisions = session.scalar(select(func.count()).select_from(RevisionRow))
        self.assertEqual(revisions, 0)

    def test_revision_persistence_requires_repository_owner(self):
        repository = Repository.create("persistence-boundary", owner_id=self.owner_id)
        revision = Revision(repository_id=repository.id, commit_sha="e" * 40)
        other_owner_id = uuid4()

        with self.session_factory() as session:
            create_repository(session, repository)
            unauthorized_create = create_revision(
                session,
                revision,
                owner_id=other_owner_id,
            )
            unauthorized_read = get_revision(
                session,
                repository.id,
                revision.commit_sha,
                owner_id=other_owner_id,
            )
            authorized_create = create_revision(
                session,
                revision,
                owner_id=self.owner_id,
            )
            authorized_read = get_revision(
                session,
                repository.id,
                revision.commit_sha,
                owner_id=self.owner_id,
            )

        self.assertIsNone(unauthorized_create)
        self.assertIsNone(unauthorized_read)
        self.assertIsNotNone(authorized_create)
        self.assertTrue(authorized_create[1])
        self.assertEqual(authorized_read, revision)
        with self.session_factory() as session:
            count = session.scalar(select(func.count()).select_from(RevisionRow))
        self.assertEqual(count, 1)

    def test_graph_endpoint_builds_owner_scoped_revision_bound_summary(self):
        repository = self.client.post(
            "/repositories", json={"name": "graph-api-fixture"}
        ).json()
        _, commit_sha = self._create_repository_checkout(repository["id"])
        registered = self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": commit_sha},
        )
        self.assertEqual(registered.status_code, 201)

        response = self.client.post(
            f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["repository_id"], repository["id"])
        self.assertEqual(body["commit_sha"], commit_sha)
        self.assertEqual(body["module_count"], 2)
        self.assertEqual(body["symbol_count"], 2)
        self.assertEqual(body["import_edge_count"], 1)
        self.assertEqual(body["import_resolution_counts"], {"resolved": 1})
        self.assertEqual(body["diagnostic_count"], 0)
        self.assertNotIn("def normalize", response.text)

        repeated = self.client.post(
            f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json(), body)
        with self.session_factory() as session:
            stored = session.get(
                GraphIndexRow,
                (UUID(repository["id"]), commit_sha),
            )
            graph = get_code_graph(
                session,
                UUID(repository["id"]),
                commit_sha,
                owner_id=self.owner_id,
            )
            self.assertFalse(save_code_graph(session, graph, owner_id=uuid4()))
            index_count = session.scalar(
                select(func.count()).select_from(GraphIndexRow)
            )
        self.assertEqual(index_count, 1)
        self.assertNotIn("return normalize", str(stored.graph_data))

        # A new app instance can read the persisted summary without checkout access.
        reader_app = create_app(
            self.session_factory,
            api_tokens={self.token: self.owner_id},
            checkout_root="",
        )
        with TestClient(
            reader_app,
            headers={"Authorization": f"Bearer {self.token}"},
        ) as reader:
            persisted = reader.get(
                f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
            )
        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(persisted.json(), body)

        other_token = secrets.token_urlsafe(48)
        other_reader_app = create_app(
            self.session_factory,
            api_tokens={other_token: uuid4()},
            checkout_root="",
        )
        with TestClient(
            other_reader_app,
            headers={"Authorization": f"Bearer {other_token}"},
        ) as other_reader:
            unauthorized = other_reader.get(
                f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
            )
        self.assertEqual(unauthorized.status_code, 404)

    def test_graph_endpoint_rejects_an_unregistered_or_unowned_revision(self):
        repository = self.client.post(
            "/repositories", json={"name": "graph-private"}
        ).json()
        other_token = secrets.token_urlsafe(48)
        other_app = create_app(
            self.session_factory,
            api_tokens={other_token: uuid4()},
            checkout_root=self.checkout_root,
        )
        with TestClient(
            other_app,
            headers={"Authorization": f"Bearer {other_token}"},
        ) as other_client:
            response = other_client.post(
                f"/repositories/{repository['id']}/revisions/{'a' * 40}/graph"
            )
        self.assertEqual(response.status_code, 404)

        unregistered = self.client.post(
            f"/repositories/{repository['id']}/revisions/{'a' * 40}/graph"
        )
        self.assertEqual(unregistered.status_code, 404)

    def test_graph_endpoint_fails_closed_when_checkout_root_is_not_configured(self):
        repository = self.client.post(
            "/repositories", json={"name": "graph-no-root"}
        ).json()
        commit_sha = "b" * 40
        self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": commit_sha},
        )
        app = create_app(
            self.session_factory,
            api_tokens={self.token: self.owner_id},
            checkout_root="",
        )
        with TestClient(
            app,
            headers={"Authorization": f"Bearer {self.token}"},
        ) as client:
            response = client.post(
                f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
            )
        self.assertEqual(response.status_code, 503)

    def test_graph_endpoint_rejects_checkout_that_does_not_match_revision(self):
        repository = self.client.post(
            "/repositories", json={"name": "graph-mismatch"}
        ).json()
        _, checkout_sha = self._create_repository_checkout(repository["id"])
        registered_sha = "c" * 40
        self.assertNotEqual(checkout_sha, registered_sha)
        registered = self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": registered_sha},
        )
        self.assertEqual(registered.status_code, 201)

        response = self.client.post(
            f"/repositories/{repository['id']}/revisions/{registered_sha}/graph"
        )
        self.assertEqual(response.status_code, 409)

    def test_graph_endpoint_rejects_checkout_symlink(self):
        repository = self.client.post(
            "/repositories", json={"name": "graph-symlink"}
        ).json()
        checkout, commit_sha = self._create_repository_checkout(repository["id"])
        registered = self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": commit_sha},
        )
        self.assertEqual(registered.status_code, 201)

        outside_root = Path(self.checkout_directory.name).parent / f"outside-{uuid4()}"
        outside_root.mkdir()
        self.addCleanup(shutil.rmtree, outside_root)
        outside_checkout = outside_root / "checkout"
        checkout.rename(outside_checkout)
        os.symlink(outside_checkout, checkout)

        response = self.client.post(
            f"/repositories/{repository['id']}/revisions/{commit_sha}/graph"
        )
        self.assertEqual(response.status_code, 404)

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
