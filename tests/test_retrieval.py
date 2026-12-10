"""Deterministic BM25 indexing, citation, and metric tests."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.evaluation import RetrievalCase, evaluate_retrieval
from engineering_intelligence.ingestion import snapshot_git_revision, snapshot_repository
from engineering_intelligence.retrieval import RetrievalIndexError, build_bm25_index, tokenize


FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "retrieval_baseline"


@unittest.skipUnless(shutil.which("git"), "Git is required for bound retrieval tests")
class RetrievalTests(unittest.TestCase):
    def _git(self, root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip()

    def _index(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self._git(root, "init", "--quiet")
        self._git(root, "config", "user.name", "EIP retrieval test")
        self._git(root, "config", "user.email", "eip-retrieval@example.invalid")
        for source in FIXTURE_ROOT.rglob("*"):
            if source.is_file() and source.name != "evaluation.json":
                relative = source.relative_to(FIXTURE_ROOT)
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        self._git(root, "add", "--all")
        self._git(root, "commit", "--quiet", "-m", "retrieval fixture")
        repository = Repository.create("retrieval-fixture")
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        snapshot = snapshot_git_revision(root, repository, revision)
        return build_bm25_index(snapshot), repository, revision

    def test_tokenizer_preserves_identifiers_and_splits_code_terms(self):
        terms = tokenize("RepositorySnapshot source_file SHA256")
        self.assertIn("repositorysnapshot", terms)
        self.assertIn("repository", terms)
        self.assertIn("snapshot", terms)
        self.assertIn("source", terms)
        self.assertIn("file", terms)

    def test_retrieval_returns_revision_path_line_and_deterministic_rank(self):
        index, repository, revision = self._index()
        query = "verify full commit sha reject abbreviated hash"

        results = index.search(query, k=3)
        repeated = index.search(query, k=3)

        self.assertEqual(results, repeated)
        self.assertEqual(results[0].document.path, "src/api/commit_validation.py")
        self.assertEqual(results[0].document.line_start, 1)
        self.assertEqual(results[0].document.repository_id, repository.id)
        self.assertEqual(results[0].document.revision_sha, revision.commit_sha)
        self.assertIn("validate_full_commit_sha", results[0].document.text)
        self.assertGreater(results[0].score, 0)

    def test_chunks_preserve_exact_line_provenance_and_overlap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP test")
            self._git(root, "config", "user.email", "eip-test@example.invalid")
            (root / "long.md").write_text(
                "\n".join(f"line_{number}" for number in range(1, 101)), encoding="utf-8"
            )
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "long fixture")
            repository = Repository.create("long-fixture")
            revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
            snapshot = snapshot_git_revision(root, repository, revision)

        index = build_bm25_index(snapshot, chunk_lines=80, overlap_lines=15)
        self.assertEqual(
            [(doc.line_start, doc.line_end) for doc in index.documents],
            [(1, 80), (66, 100)],
        )

    def test_unbound_snapshot_and_invalid_chunking_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "module.py").write_text("value = 1\n", encoding="utf-8")
            unbound = snapshot_repository(directory)
        with self.assertRaises(RetrievalIndexError):
            build_bm25_index(unbound)

        index, _, _ = self._index()
        with self.assertRaises(RetrievalIndexError):
            index.search("repo", k=0)
        with self.assertRaises(RetrievalIndexError):
            build_bm25_index(
                snapshot_git_revision(*self._identity_fixture()),
                chunk_lines=10,
                overlap_lines=10,
            )

    def _identity_fixture(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self._git(root, "init", "--quiet")
        self._git(root, "config", "user.name", "EIP test")
        self._git(root, "config", "user.email", "eip-test@example.invalid")
        (root / "module.py").write_text("value = 1\n", encoding="utf-8")
        self._git(root, "add", "--all")
        self._git(root, "commit", "--quiet", "-m", "identity fixture")
        repository = Repository.create("identity-fixture")
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        return root, repository, revision

    def test_labeled_fixture_reports_ranking_metrics(self):
        index, _, _ = self._index()
        dataset = json.loads((FIXTURE_ROOT / "evaluation.json").read_text(encoding="utf-8"))
        cases = tuple(
            RetrievalCase(case["query"], tuple(case["relevant_paths"]))
            for case in dataset["cases"]
        )

        metrics = evaluate_retrieval(index, cases, k=dataset["k"])

        self.assertEqual(metrics.query_count, 3)
        self.assertEqual(metrics.k, 3)
        self.assertEqual(metrics.precision_at_k, 4 / 9)
        self.assertEqual(metrics.recall_at_k, 1.0)
        self.assertEqual(metrics.hit_at_k, 1.0)
        self.assertEqual(metrics.mrr_at_k, 1.0)
        self.assertEqual(metrics.ndcg_at_k, 1.0)
        self.assertGreaterEqual(metrics.mean_latency_ms, 0)


if __name__ == "__main__":
    unittest.main()
