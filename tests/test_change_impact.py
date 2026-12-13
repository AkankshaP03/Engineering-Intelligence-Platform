"""Tests for deterministic, revision-to-revision impact analysis."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph import ImpactAnalysisError, compare_graphs
from engineering_intelligence.graph.imports import CodeGraph
from engineering_intelligence.ingestion import snapshot_git_revision
from engineering_intelligence.parsing import parse_snapshot
from engineering_intelligence.graph import build_import_graph


@unittest.skipUnless(shutil.which("git"), "Git is required for impact fixtures")
class ChangeImpactTests(unittest.TestCase):
    def _git(self, root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip()

    def _write(self, root: Path, path: str, content: str) -> None:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def _graph(self, root: Path, repository: Repository) -> tuple[Revision, CodeGraph]:
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        parsed = parse_snapshot(snapshot_git_revision(root, repository, revision))
        return revision, build_import_graph(repository, revision, parsed)

    def test_reports_body_change_and_importers_in_both_revisions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP test")
            self._git(root, "config", "user.email", "eip-test@example.invalid")
            self._write(root, "pkg/worker.py", "def run():\n    return 1\n")
            self._write(root, "consumer.py", "from pkg.worker import run\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base")
            repository = Repository.create("fixture")
            base_revision, base = self._graph(root, repository)

            self._write(root, "pkg/worker.py", "def run():\n    return 2\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "change worker")
            head_revision, head = self._graph(root, repository)

            report = compare_graphs(base, head)

        self.assertEqual(report.base_commit_sha, base_revision.commit_sha)
        self.assertEqual(report.head_commit_sha, head_revision.commit_sha)
        self.assertEqual([(item.path, item.change) for item in report.changed_modules], [
            ("pkg/worker.py", "modified")
        ])
        self.assertEqual(
            [(item.qualified_name, item.change) for item in report.changed_symbols],
            [("run", "modified")],
        )
        self.assertEqual(
            [(item.revision_side, item.importer_path, item.changed_module_path)
             for item in report.import_impacts],
            [
                ("base", "consumer.py", "pkg/worker.py"),
                ("head", "consumer.py", "pkg/worker.py"),
            ],
        )

    def test_reports_api_and_explicit_documentation_impact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP test")
            self._git(root, "config", "user.email", "eip-test@example.invalid")
            self._write(
                root,
                "api.py",
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                "@app.get('/items')\n"
                "def list_items():\n    return 1\n",
            )
            self._write(root, "other.py", "def list_items():\n    return 0\n")
            self._write(
                root,
                "docs/api.md",
                "Use `api.list_items` for this route.\n"
                "An unqualified `list_items` mention is ambiguous.\n",
            )
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base")
            repository = Repository.create("fixture")
            _, base = self._graph(root, repository)

            self._write(
                root,
                "api.py",
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                "@app.get('/items')\n"
                "def list_items():\n    return 2\n",
            )
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "change endpoint")
            _, head = self._graph(root, repository)
            report = compare_graphs(base, head)

        self.assertEqual(len(report.api_candidates), 1)
        api_candidate = report.api_candidates[0]
        self.assertEqual(
            (api_candidate.method, api_candidate.route_path), ("GET", "/items")
        )
        self.assertEqual(api_candidate.handler_path, "api.py")
        self.assertEqual(api_candidate.handler_symbol, "list_items")
        self.assertEqual(api_candidate.base_route_lines, (3,))
        self.assertEqual(api_candidate.head_route_lines, (3,))
        self.assertEqual(api_candidate.base_handler_lines, (3,))
        self.assertEqual(api_candidate.head_handler_lines, (3,))
        self.assertEqual(len(report.documentation_candidates), 1)
        doc_candidate = report.documentation_candidates[0]
        self.assertEqual(doc_candidate.documentation_path, "docs/api.md")
        self.assertEqual(doc_candidate.changed_module_path, "api.py")
        self.assertEqual(doc_candidate.changed_symbol, "list_items")
        self.assertEqual(doc_candidate.base_reference_lines, (1,))
        self.assertEqual(doc_candidate.head_reference_lines, (1,))

    def test_reports_removed_importer_as_base_revision_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP test")
            self._git(root, "config", "user.email", "eip-test@example.invalid")
            self._write(root, "pkg/worker.py", "def run():\n    return 1\n")
            self._write(root, "consumer.py", "from pkg.worker import run\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base")
            repository = Repository.create("fixture")
            _, base = self._graph(root, repository)

            self._write(root, "pkg/worker.py", "def run():\n    return 2\n")
            self._write(root, "consumer.py", "value = 1\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "remove dependency")
            _, head = self._graph(root, repository)

            report = compare_graphs(base, head)

        self.assertEqual(
            [(item.revision_side, item.importer_path) for item in report.import_impacts],
            [("base", "consumer.py")],
        )

    def test_ignores_formatting_only_symbol_change_and_reports_added_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP test")
            self._git(root, "config", "user.email", "eip-test@example.invalid")
            self._write(root, "module.py", "def old():\n    return 1\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base")
            repository = Repository.create("fixture")
            _, base = self._graph(root, repository)

            self._write(root, "module.py", "def old( ):\n    return 1\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "rename function")
            _, formatted = self._graph(root, repository)
            formatting_report = compare_graphs(base, formatted)

            self._write(root, "module.py", "def new( ):\n    return 1\n")
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "rename function")
            _, head = self._graph(root, repository)
            report = compare_graphs(formatted, head)

        self.assertEqual(formatting_report.changed_modules[0].change, "modified")
        self.assertEqual(formatting_report.changed_symbols, ())
        self.assertEqual(
            [(item.qualified_name, item.change) for item in report.changed_symbols],
            [("new", "added"), ("old", "removed")],
        )

    def test_rejects_graphs_from_different_repositories(self):
        left = CodeGraph(Repository.create("left").id, "a" * 40, "x", (), (), ())
        right = CodeGraph(Repository.create("right").id, "b" * 40, "y", (), (), ())
        with self.assertRaises(ImpactAnalysisError):
            compare_graphs(left, right)


if __name__ == "__main__":
    unittest.main()
