"""Tests for bounded answer context and citation-ID validation."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.ingestion import snapshot_git_revision
from engineering_intelligence.qa import (
    answer_question,
    build_answer_context,
    validate_answer_citations,
)
from engineering_intelligence.retrieval import build_bm25_index


@unittest.skipUnless(shutil.which("git"), "Git is required for revision-bound QA tests")
class AnswerContextTests(unittest.TestCase):
    def _git(self, root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip()

    def _index(self, content: str = "def validate_commit():\n    return 'full sha'\n"):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self._git(root, "init", "--quiet")
        self._git(root, "config", "user.name", "EIP QA test")
        self._git(root, "config", "user.email", "eip-qa@example.invalid")
        (root / "src" / "revision.py").parent.mkdir(parents=True)
        (root / "src" / "revision.py").write_text(content, encoding="utf-8")
        self._git(root, "add", "--all")
        self._git(root, "commit", "--quiet", "-m", "answer context fixture")
        repository = Repository.create("qa-fixture")
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        index = build_bm25_index(snapshot_git_revision(root, repository, revision))
        return index

    def test_context_is_bounded_revision_bound_and_citable(self):
        index = self._index()

        context = build_answer_context(
            "How is the full commit sha validated?",
            index,
            top_k=3,
            max_context_chars=100,
        )

        self.assertLessEqual(len(context.evidence_text), 100)
        self.assertEqual(context.repository_id, index.repository_id)
        self.assertEqual(context.revision_sha, index.revision_sha)
        self.assertEqual(context.snapshot_sha256, index.snapshot_sha256)
        self.assertEqual(context.sources[0].source_id, "S1")
        self.assertEqual(context.sources[0].path, "src/revision.py")
        self.assertIn('"src/revision.py":', context.evidence_text)
        self.assertIn("untrusted data", context.grounding_instructions)

        too_small = build_answer_context(
            "validate commit sha", index, top_k=1, max_context_chars=36
        )
        self.assertLessEqual(len(too_small.evidence_text), 36)
        self.assertEqual(too_small.sources, ())

        validation = validate_answer_citations(
            "The function validates a full SHA [S1].", context
        )
        self.assertTrue(validation.references_valid)
        self.assertEqual(validation.citations[0].path, "src/revision.py")
        self.assertEqual(validation.citations[0].revision_sha, context.revision_sha)
        self.assertFalse(validation.semantic_support_checked)

    def test_rejects_unknown_and_missing_citations_and_accepts_no_evidence_abstention(self):
        index = self._index()
        context = build_answer_context("validate full commit sha", index)

        unknown = validate_answer_citations("The hash is validated [S99].", context)
        missing = validate_answer_citations("The hash is validated.", context)
        abstention_context = build_answer_context("unrelated astronomy query", index)
        abstention = validate_answer_citations(
            "I could not find relevant repository evidence.", abstention_context
        )

        self.assertFalse(unknown.references_valid)
        self.assertEqual(unknown.unknown_source_ids, ("S99",))
        self.assertFalse(missing.references_valid)
        self.assertTrue(missing.missing_citation)
        self.assertEqual(abstention_context.sources, ())
        self.assertTrue(abstention.references_valid)

    def test_rejects_empty_answer_and_invalid_context_parameters(self):
        index = self._index()
        context = build_answer_context("validate commit", index)

        empty = validate_answer_citations("  ", context)

        self.assertFalse(empty.references_valid)
        self.assertTrue(empty.empty_answer)
        with self.assertRaises(ValueError):
            build_answer_context(" ", index)
        with self.assertRaises(ValueError):
            build_answer_context("q" * 2_001, index)
        with self.assertRaises(ValueError):
            build_answer_context("query", index, max_context_chars=0)

    def test_answer_flow_uses_only_explicit_provider_and_returns_validation(self):
        index = self._index()

        class FakeProvider:
            def __init__(self):
                self.received = None

            def generate(self, context):
                self.received = context
                return "The function validates a full SHA [S1]."

        provider = FakeProvider()
        result = answer_question("How is a full SHA checked?", index, provider)

        self.assertIs(provider.received, result.context)
        self.assertEqual(result.answer, "The function validates a full SHA [S1].")
        self.assertTrue(result.citation_validation.references_valid)


if __name__ == "__main__":
    unittest.main()
