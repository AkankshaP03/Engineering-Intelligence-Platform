"""Authenticated ChangeGuard API tests over persisted graph revisions."""

import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from engineering_intelligence.api.app import create_app
from engineering_intelligence.persistence.database import Base


class ChangeImpactApiTests(unittest.TestCase):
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
        self.temp_root = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_root.cleanup)
        self.root = Path(self.temp_root.name)
        self.checkout_root = self.root / "checkouts"
        self.checkout_root.mkdir()
        self.client = TestClient(
            create_app(
                self.session_factory,
                api_tokens={self.token: self.owner_id},
                checkout_root=self.checkout_root,
            ),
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

    def _create_checkout(self, repository_id: str) -> tuple[Path, str]:
        checkout = self.checkout_root / repository_id
        checkout.mkdir()
        (checkout / "app.py").write_text(
            "from helpers import normalize\n\n"
            "def serve():\n    return normalize('ready')\n",
            encoding="utf-8",
        )
        (checkout / "billing.py").write_text(
            "from helpers import normalize\n\ndef get_total():\n    return normalize('ready')\n",
            encoding="utf-8",
        )
        (checkout / "orders.py").write_text(
            "from billing import get_total\n\ndef submit():\n    return get_total()\n",
            encoding="utf-8",
        )
        helpers = checkout / "helpers.py"
        helpers.write_text(
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.post('/normalize')\n"
            "@app.put('/normalize')\n"
            "def normalize(value):\n    return value.strip()\n",
            encoding="utf-8",
        )
        docs = checkout / "docs" / "api.md"
        docs.parent.mkdir(parents=True)
        docs.write_text("Use `helpers.normalize` for input cleanup.\n", encoding="utf-8")
        test_file = checkout / "tests" / "test_helpers.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text(
            "from helpers import normalize\n\n"
            "def test_normalize():\n    assert normalize(' x ') == 'x'\n\n"
            "from app import serve\n\n"
            "def test_serve():\n    assert serve() == 'ready'\n\n"
            "from orders import submit\n\n"
            "def test_submit():\n    assert submit() == 'ready'\n",
            encoding="utf-8",
        )
        self._git(checkout, "init", "--quiet")
        self._git(checkout, "config", "user.name", "EIP ChangeGuard test")
        self._git(checkout, "config", "user.email", "eip-changeguard@example.invalid")
        self._git(checkout, "add", "app.py", "helpers.py", "billing.py", "orders.py", "docs/api.md", "tests/test_helpers.py")
        self._git(checkout, "commit", "--quiet", "-m", "base fixture")
        return checkout, self._git(checkout, "rev-parse", "HEAD")

    def _register_and_index(self, repository_id: str, commit_sha: str):
        registered = self.client.post(
            f"/repositories/{repository_id}/revisions",
            json={"commit_sha": commit_sha},
        )
        self.assertEqual(registered.status_code, 201)
        indexed = self.client.post(
            f"/repositories/{repository_id}/revisions/{commit_sha}/graph"
        )
        self.assertEqual(indexed.status_code, 200)

    def test_change_impact_returns_bounded_static_evidence_for_owned_revisions(self):
        repository = self.client.post(
            "/repositories", json={"name": "changeguard-api-fixture"}
        ).json()
        checkout, base_sha = self._create_checkout(repository["id"])
        self._register_and_index(repository["id"], base_sha)

        (checkout / "helpers.py").write_text(
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.post('/normalize')\n"
            "@app.put('/normalize')\n"
            "def normalize(value):\n    return value.strip().lower()\n",
            encoding="utf-8",
        )
        self._git(checkout, "add", "helpers.py")
        self._git(checkout, "commit", "--quiet", "-m", "change normalize")
        head_sha = self._git(checkout, "rev-parse", "HEAD")
        self._register_and_index(repository["id"], head_sha)

        response = self.client.post(
            f"/repositories/{repository['id']}/change-impact",
            json={"base_commit_sha": base_sha, "head_commit_sha": head_sha},
        )

        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["repository_id"], repository["id"])
        self.assertEqual(report["base_commit_sha"], base_sha)
        self.assertEqual(report["head_commit_sha"], head_sha)
        self.assertEqual(report["evidence_scope"], "static_graph_evidence")
        self.assertEqual(report["changed_file_count"], 1)
        self.assertEqual(report["changed_files"][0]["base_path"], "helpers.py")
        self.assertEqual(report["changed_files"][0]["head_path"], "helpers.py")
        self.assertEqual(report["changed_files"][0]["change"], "modified")
        self.assertGreater(report["changed_files"][0]["base_size_bytes"], 0)
        self.assertEqual(report["changed_module_count"], 1)
        self.assertEqual(report["changed_modules"][0]["path"], "helpers.py")
        self.assertEqual(report["changed_modules"][0]["change"], "modified")
        self.assertEqual(report["changed_symbol_count"], 1)
        self.assertEqual(report["changed_symbols"][0]["qualified_name"], "normalize")
        self.assertEqual(report["changed_symbols"][0]["change"], "modified")
        self.assertEqual(report["import_impact_count"], 6)
        self.assertEqual(len(report["import_impacts"]), 6)
        self.assertFalse(report["truncated"])
        self.assertEqual(
            {item["revision_side"] for item in report["import_impacts"]},
            {"base", "head"},
        )
        self.assertEqual(report["test_candidate_count"], 1)
        self.assertEqual(report["test_candidates"][0]["test_path"], "tests/test_helpers.py")
        self.assertEqual(
            report["test_candidates"][0]["evidence_scope"],
            "direct_static_test_import",
        )
        self.assertEqual(report["symbol_test_candidate_count"], 1)
        self.assertEqual(
            report["symbol_test_candidates"][0]["changed_symbol"], "normalize"
        )
        self.assertEqual(
            report["symbol_test_candidates"][0]["evidence_scope"],
            "direct_static_symbol_test_import",
        )
        self.assertEqual(
            report["symbol_test_candidates"][0]["base_import_lines"], [1]
        )
        self.assertEqual(
            report["symbol_test_candidates"][0]["head_import_lines"], [1]
        )
        self.assertEqual(report["test_call_candidate_count"], 1)
        self.assertEqual(
            report["test_call_candidates"][0]["changed_symbol"], "normalize"
        )
        self.assertEqual(
            report["test_call_candidates"][0]["evidence_scope"],
            "direct_static_test_call",
        )
        self.assertEqual(report["test_call_candidates"][0]["head_call_lines"], [4])
        self.assertEqual(report["test_call_path_candidate_count"], 1)
        path_candidate = report["test_call_path_candidates"][0]
        self.assertEqual(path_candidate["intermediate_module_path"], "app.py")
        self.assertEqual(path_candidate["intermediate_symbol"], "serve")
        self.assertEqual(path_candidate["changed_symbol"], "normalize")
        self.assertEqual(path_candidate["head_test_call_lines"], [9])
        self.assertEqual(path_candidate["head_intermediate_call_lines"], [4])
        self.assertEqual(
            path_candidate["evidence_scope"], "one_hop_static_test_call_path"
        )
        self.assertEqual(report["test_call_two_hop_candidate_count"], 1)
        two_hop = report["test_call_two_hop_candidates"][0]
        self.assertEqual(two_hop["test_path"], "tests/test_helpers.py")
        self.assertEqual(two_hop["first_intermediate_module_path"], "orders.py")
        self.assertEqual(two_hop["first_intermediate_symbol"], "submit")
        self.assertEqual(two_hop["second_intermediate_module_path"], "billing.py")
        self.assertEqual(two_hop["second_intermediate_symbol"], "get_total")
        self.assertEqual(two_hop["changed_symbol"], "normalize")
        self.assertEqual(two_hop["base_test_import_lines"], [11])
        self.assertEqual(two_hop["head_test_import_lines"], [11])
        self.assertEqual(two_hop["base_test_call_lines"], [14])
        self.assertEqual(two_hop["head_test_call_lines"], [14])
        self.assertEqual(two_hop["base_first_intermediate_import_lines"], [1])
        self.assertEqual(two_hop["head_first_intermediate_import_lines"], [1])
        self.assertEqual(two_hop["base_first_intermediate_call_lines"], [4])
        self.assertEqual(two_hop["head_first_intermediate_call_lines"], [4])
        self.assertEqual(two_hop["base_second_intermediate_import_lines"], [1])
        self.assertEqual(two_hop["head_second_intermediate_import_lines"], [1])
        self.assertEqual(two_hop["base_second_intermediate_call_lines"], [4])
        self.assertEqual(two_hop["head_second_intermediate_call_lines"], [4])
        self.assertEqual(two_hop["evidence_scope"], "two_hop_static_test_call_path")
        self.assertEqual(report["api_candidate_count"], 2)
        api_candidates = report["api_candidates"]
        self.assertEqual(
            {(item["method"], item["route_path"]) for item in api_candidates},
            {("POST", "/normalize"), ("PUT", "/normalize")},
        )
        self.assertTrue(all(item["handler_symbol"] == "normalize" for item in api_candidates))
        api_by_method = {item["method"]: item for item in api_candidates}
        self.assertEqual(api_by_method["POST"]["base_route_lines"], [3])
        self.assertEqual(api_by_method["POST"]["head_route_lines"], [3])
        self.assertEqual(api_by_method["PUT"]["base_route_lines"], [4])
        self.assertEqual(api_by_method["PUT"]["head_route_lines"], [4])
        self.assertTrue(all(item["evidence_scope"] == "static_route_decorator_handler" for item in api_candidates))
        self.assertEqual(report["documentation_candidate_count"], 1)
        doc_candidate = report["documentation_candidates"][0]
        self.assertEqual(doc_candidate["documentation_path"], "docs/api.md")
        self.assertEqual(doc_candidate["changed_symbol"], "normalize")
        self.assertEqual(doc_candidate["base_reference_lines"], [1])
        self.assertEqual(doc_candidate["head_reference_lines"], [1])
        self.assertEqual(
            doc_candidate["evidence_scope"], "explicit_doc_code_span_reference"
        )
        limited = self.client.post(
            f"/repositories/{repository['id']}/change-impact?limit=1",
            json={"base_commit_sha": base_sha, "head_commit_sha": head_sha},
        )
        self.assertEqual(limited.status_code, 200)
        self.assertEqual(len(limited.json()["import_impacts"]), 1)
        self.assertEqual(len(limited.json()["changed_files"]), 1)
        self.assertEqual(len(limited.json()["api_candidates"]), 1)
        self.assertEqual(len(limited.json()["documentation_candidates"]), 1)
        self.assertTrue(limited.json()["truncated"])

        other_token = secrets.token_urlsafe(48)
        other_client = TestClient(
            create_app(
                self.session_factory,
                api_tokens={other_token: uuid4()},
                checkout_root=self.checkout_root,
            ),
            headers={"Authorization": f"Bearer {other_token}"},
        )
        self.addCleanup(other_client.close)
        unauthorized = other_client.post(
            f"/repositories/{repository['id']}/change-impact",
            json={"base_commit_sha": base_sha, "head_commit_sha": head_sha},
        )
        self.assertEqual(unauthorized.status_code, 404)

    def test_change_impact_reports_persisted_documentation_rename_and_added_config(self):
        repository = self.client.post(
            "/repositories", json={"name": "changeguard-file-manifest"}
        ).json()
        checkout, base_sha = self._create_checkout(repository["id"])
        self._register_and_index(repository["id"], base_sha)

        (checkout / "docs" / "api.md").rename(checkout / "docs" / "guide.md")
        (checkout / "settings.yaml").write_text("mode: safe\n", encoding="utf-8")
        self._git(checkout, "add", "--all")
        self._git(checkout, "commit", "--quiet", "-m", "move guide and add config")
        head_sha = self._git(checkout, "rev-parse", "HEAD")
        self._register_and_index(repository["id"], head_sha)

        response = self.client.post(
            f"/repositories/{repository['id']}/change-impact",
            json={"base_commit_sha": base_sha, "head_commit_sha": head_sha},
        )

        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["changed_file_count"], 2)
        self.assertEqual(
            {
                (item["base_path"], item["head_path"], item["change"])
                for item in report["changed_files"]
            },
            {
                ("docs/api.md", "docs/guide.md", "renamed"),
                (None, "settings.yaml", "added"),
            },
        )

    def test_change_impact_requires_full_registered_and_indexed_revisions(self):
        repository = self.client.post(
            "/repositories", json={"name": "changeguard-missing-graph"}
        ).json()
        base_sha = "1" * 40
        head_sha = "2" * 40
        self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": base_sha},
        )
        self.client.post(
            f"/repositories/{repository['id']}/revisions",
            json={"commit_sha": head_sha},
        )

        abbreviated = self.client.post(
            f"/repositories/{repository['id']}/change-impact",
            json={"base_commit_sha": "123abc", "head_commit_sha": head_sha},
        )
        missing_graph = self.client.post(
            f"/repositories/{repository['id']}/change-impact",
            json={"base_commit_sha": base_sha, "head_commit_sha": head_sha},
        )
        self.assertEqual(abbreviated.status_code, 422)
        self.assertEqual(missing_graph.status_code, 404)


if __name__ == "__main__":
    unittest.main()
