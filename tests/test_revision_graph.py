"""Commit verification and revision-scoped import-graph integration tests."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph import RevisionGraphError, build_import_graph
from engineering_intelligence.ingestion import (
    IngestionLimitExceeded,
    IngestionLimits,
    RevisionCheckoutMismatch,
    snapshot_git_revision,
    snapshot_repository,
)
from engineering_intelligence.parsing import parse_snapshot


@unittest.skipUnless(shutil.which("git"), "Git is required for revision binding tests")
class RevisionBoundGraphTests(unittest.TestCase):
    def _git(self, root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip()

    def _repository(
        self,
        files: dict[str, str],
        *,
        object_format: str = "sha1",
    ) -> tuple[Path, Repository, Revision]:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self._git(root, "init", "--quiet", f"--object-format={object_format}")
        self._git(root, "config", "user.name", "EIP test")
        self._git(root, "config", "user.email", "eip-test@example.invalid")
        for relative_path, content in files.items():
            path = root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self._git(root, "add", "--all")
        self._git(root, "commit", "--quiet", "-m", "fixture")
        repository = Repository.create("fixture")
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        return root, repository, revision

    def test_revision_snapshot_matches_git_tree_and_propagates_identity(self):
        root, repository, revision = self._repository(
            {
                "pkg/__init__.py": "",
                "pkg/module.py": "def run():\n    return 1\n",
                "README.md": "tracked documentation\n",
            }
        )

        snapshot = snapshot_git_revision(root, repository, revision)
        parsed = parse_snapshot(snapshot)

        self.assertEqual(snapshot.repository_id, repository.id)
        self.assertEqual(snapshot.revision_sha, revision.commit_sha)
        self.assertEqual(parsed.repository_id, repository.id)
        self.assertEqual(parsed.revision_sha, revision.commit_sha)
        self.assertEqual(parsed.snapshot_sha256, snapshot.sha256)
        self.assertEqual(
            [(item.path, item.sha256) for item in parsed.files],
            [(item.path, item.sha256) for item in snapshot.files],
        )
        self.assertEqual([module.module_name for module in parsed.modules], ["pkg", "pkg.module"])

    def test_revision_snapshot_supports_sha256_git_repositories(self):
        root, repository, revision = self._repository(
            {"app.py": "value = 1\n"},
            object_format="sha256",
        )

        snapshot = snapshot_git_revision(root, repository, revision)

        self.assertEqual(len(revision.commit_sha), 64)
        self.assertEqual(snapshot.revision_sha, revision.commit_sha)

    def test_git_tree_metadata_is_bounded(self):
        root, repository, revision = self._repository({"app.py": "value = 1\n"})

        with self.assertRaises(IngestionLimitExceeded):
            snapshot_git_revision(
                root,
                repository,
                revision,
                limits=IngestionLimits(max_git_metadata_bytes=1),
            )

    def test_rejects_wrong_head_modified_and_missing_tracked_source(self):
        root, repository, revision = self._repository({"app.py": "value = 1\n"})

        (root / "app.py").write_text("value = 2\n", encoding="utf-8")
        with self.assertRaises(RevisionCheckoutMismatch):
            snapshot_git_revision(root, repository, revision)

        (root / "app.py").write_text("value = 1\n", encoding="utf-8")
        (root / "app.py").unlink()
        with self.assertRaises(RevisionCheckoutMismatch):
            snapshot_git_revision(root, repository, revision)

        (root / "app.py").write_text("value = 1\n", encoding="utf-8")
        (root / "app.py").write_text("value = 3\n", encoding="utf-8")
        self._git(root, "add", "--all")
        self._git(root, "commit", "--quiet", "-m", "second")
        with self.assertRaises(RevisionCheckoutMismatch):
            snapshot_git_revision(root, repository, revision)

    def test_ignores_untracked_and_gitignored_working_tree_files(self):
        root, repository, revision = self._repository(
            {".gitignore": ".pytest_cache/\n", "app.py": "value = 1\n"}
        )
        cache = root / ".pytest_cache"
        cache.mkdir()
        (cache / "README.md").write_text("generated\n", encoding="utf-8")
        (root / "extra.py").write_text("untracked = True\n", encoding="utf-8")

        snapshot = snapshot_git_revision(root, repository, revision)

        self.assertEqual([item.path for item in snapshot.files], ["app.py"])

    def test_rejects_tracked_file_replaced_by_symlink(self):
        root, repository, revision = self._repository(
            {"app.py": "value = 1\n", "other.py": "value = 1\n"}
        )
        (root / "app.py").unlink()
        (root / "app.py").symlink_to(root / "other.py")

        with self.assertRaises(RevisionCheckoutMismatch):
            snapshot_git_revision(root, repository, revision)

    def test_resolves_imports_in_src_layout_without_src_package(self):
        root, repository, revision = self._repository(
            {
                "src/pkg/__init__.py": "",
                "src/pkg/models.py": "def build():\n    return 1\n",
                "tests/test_models.py": "from pkg.models import build\nimport pkg\n",
            }
        )

        graph = build_import_graph(
            repository, revision, parse_snapshot(snapshot_git_revision(root, repository, revision))
        )

        targets = {
            (edge.requested_module, edge.target_path, edge.resolution_status)
            for edge in graph.import_edges
        }
        self.assertIn(("pkg.models", "src/pkg/models.py", "resolved"), targets)
        self.assertIn(("pkg", "src/pkg/__init__.py", "resolved"), targets)

    def test_rejects_revision_from_a_different_logical_repository(self):
        root, repository, revision = self._repository({"app.py": "value = 1\n"})
        other_repository = Repository.create("other")

        with self.assertRaises(RevisionCheckoutMismatch):
            snapshot_git_revision(
                root,
                other_repository,
                revision,
            )

    def test_builds_resolved_relative_absolute_and_unresolved_import_edges(self):
        root, repository, revision = self._repository(
            {
                "pkg/__init__.py": "",
                "pkg/helper.py": "class Thing:\n    pass\n",
                "pkg/main.py": (
                    "import pkg.helper as helper\n"
                    "from .helper import Thing as Alias\n"
                    "import external_package\n"
                ),
            }
        )
        parsed = parse_snapshot(snapshot_git_revision(root, repository, revision))

        graph = build_import_graph(repository, revision, parsed)

        self.assertEqual(graph.repository_id, repository.id)
        self.assertEqual(graph.commit_sha, revision.commit_sha)
        self.assertEqual(graph.snapshot_sha256, parsed.snapshot_sha256)
        self.assertEqual(len(graph.modules), 3)
        self.assertEqual(
            [(edge.requested_module, edge.resolution_status) for edge in graph.import_edges],
            [
                ("pkg.helper", "resolved"),
                ("pkg.helper", "resolved"),
                ("external_package", "not_in_snapshot"),
            ],
        )
        self.assertEqual(graph.import_edges[0].target_path, "pkg/helper.py")
        self.assertEqual(graph.import_edges[1].target_path, "pkg/helper.py")
        self.assertEqual(graph.import_edges[1].imported_names, (("Thing", "Alias"),))
        self.assertEqual(graph.import_edges[1].import_module, "helper")
        self.assertEqual(graph.import_edges[1].relative_level, 1)
        self.assertEqual(graph.import_edges[0].source_line, 1)

    def test_ambiguous_module_names_and_invalid_relative_imports_are_visible(self):
        root, repository, revision = self._repository(
            {
                "clash.py": "value = 1\n",
                "clash/__init__.py": "value = 2\n",
                "pkg/main.py": "import clash\nfrom ...outside import Item\n",
            }
        )
        graph = build_import_graph(
            repository,
            revision,
            parse_snapshot(snapshot_git_revision(root, repository, revision)),
        )

        self.assertEqual(
            [edge.resolution_status for edge in graph.import_edges],
            ["ambiguous", "invalid_relative_import"],
        )
        self.assertIsNone(graph.import_edges[0].target_path)
        self.assertEqual(graph.import_edges[1].requested_module, "")
        self.assertEqual(graph.import_edges[1].import_module, "outside")
        self.assertEqual(graph.import_edges[1].relative_level, 3)

    def test_graph_builder_rejects_unbound_or_cross_revision_parse_results(self):
        root, repository, revision = self._repository({"app.py": "import os\n"})
        unbound = parse_snapshot(snapshot_repository(root))

        with self.assertRaises(RevisionGraphError):
            build_import_graph(repository, revision, unbound)

        bound = parse_snapshot(snapshot_git_revision(root, repository, revision))
        other_revision = Revision(repository.id, "f" * len(revision.commit_sha))
        with self.assertRaises(RevisionGraphError):
            build_import_graph(repository, other_revision, bound)


if __name__ == "__main__":
    unittest.main()
