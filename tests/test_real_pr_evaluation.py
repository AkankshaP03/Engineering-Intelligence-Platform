"""Real-PR evaluation: held-out test edits, ground truth split, scoring, aggregation."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from engineering_intelligence.changeguard.pr_review import repository_identity
from engineering_intelligence.evaluation.real_prs import (
    RealPullRequestResult,
    aggregate,
    evaluate_commits,
    hold_out_test_edits,
    split_test_edits,
)
from engineering_intelligence.ingestion.snapshot import snapshot_from_contents
from engineering_intelligence.integrations.github import (
    PullRequest,
    RepositoryName,
    fetch_pull_request_commits,
)


def _snapshot(files: dict[str, str]):
    return snapshot_from_contents({path: text.encode() for path, text in files.items()})


class HoldOutTests(unittest.TestCase):
    def setUp(self):
        self.base = _snapshot(
            {
                "pkg/core.py": "def f():\n    return 1\n",
                "tests/test_core.py": "def test_f():\n    pass\n",
                "tests/test_other.py": "def test_o():\n    pass\n",
                "tests/test_gone.py": "def test_g():\n    pass\n",
            }
        )
        self.head = _snapshot(
            {
                "pkg/core.py": "def f():\n    return 2\n",
                "tests/test_core.py": "def test_f():\n    assert True\n",
                "tests/test_other.py": "def test_o():\n    pass\n",
                "tests/test_new.py": "def test_n():\n    pass\n",
            }
        )

    def test_split_separates_edited_deleted_and_added_tests(self):
        split = split_test_edits(self.base, self.head)

        self.assertEqual(split.edited_existing, ("tests/test_core.py", "tests/test_gone.py"))
        self.assertEqual(split.added, ("tests/test_new.py",))

    def test_hold_out_keeps_source_changes_and_restores_base_tests(self):
        held_out = {f.path: f.content for f in hold_out_test_edits(self.base, self.head).files}

        self.assertEqual(held_out["pkg/core.py"], b"def f():\n    return 2\n")
        self.assertEqual(held_out["tests/test_core.py"], b"def test_f():\n    pass\n")
        self.assertIn("tests/test_gone.py", held_out)
        self.assertNotIn("tests/test_new.py", held_out)
        self.assertEqual(split_test_edits(self.base, hold_out_test_edits(self.base, self.head)).edited_existing, ())


def _result(**overrides):
    values = dict(
        repository="octo/demo",
        number=1,
        title="t",
        merge_base_sha="a" * 40,
        head_sha="b" * 40,
        changed_source_files=1,
        edited_tests=(),
        added_tests=(),
        predicted_tests=(),
        hits=(),
        precision=0.0,
        recall=0.0,
        coverage_gap_cases=0,
        broad_impact_cases=0,
        seconds=0.1,
    )
    values.update(overrides)
    return RealPullRequestResult(**values)


class AggregateTests(unittest.TestCase):
    def test_micro_and_macro_metrics_skip_unscorable_prs(self):
        results = [
            _result(edited_tests=("t1", "t2"), predicted_tests=("t1", "t3"), hits=("t1",), recall=0.5),
            _result(edited_tests=("t4",), predicted_tests=(), recall=0.0),
            _result(added_tests=("t5",), predicted_tests=("t6",)),
        ]
        summary = aggregate(results)

        self.assertEqual((summary.pull_requests, summary.scorable), (3, 2))
        self.assertAlmostEqual(summary.micro_recall, 1 / 3)
        self.assertAlmostEqual(summary.micro_precision, 1 / 2)
        self.assertAlmostEqual(summary.macro_recall, 0.25)
        self.assertEqual(summary.prs_with_hit, 1)
        self.assertEqual(summary.prs_with_no_prediction, 1)


class EvaluateCommitsTests(unittest.TestCase):
    def _git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.origin), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout.strip()

    def _commit(self, files: dict[str, str], message: str) -> str:
        for relative, content in files.items():
            path = self.origin / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self._git("add", "--all")
        self._git("commit", "--quiet", "-m", message)
        return self._git("rev-parse", "HEAD")

    def test_predicts_existing_test_without_seeing_the_pr_test_edit(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name)
        self.origin = workspace / "origin"
        self.origin.mkdir()
        self._git("init", "--quiet", "--initial-branch=main")
        self._git("config", "user.name", "EIP test")
        self._git("config", "user.email", "eip-test@example.invalid")
        base = self._commit(
            {
                "pkg/__init__.py": "",
                "pkg/service.py": "def run(value):\n    return value + 1\n",
                "pkg/other.py": "def idle():\n    return 0\n",
                "tests/test_service.py": "from pkg.service import run\n\ndef test_run():\n    assert run(1) == 2\n",
                "tests/test_other.py": "from pkg.other import idle\n\ndef test_idle():\n    assert idle() == 0\n",
            },
            "base",
        )
        self._git("checkout", "--quiet", "-b", "feature")
        head = self._commit(
            {
                "pkg/service.py": "def run(value):\n    return value + 2\n",
                "tests/test_service.py": "from pkg.service import run\n\ndef test_run():\n    assert run(1) == 3\n",
                # A test that imports the changed module only in the PR head must not count.
                "tests/test_other.py": (
                    "from pkg.other import idle\nfrom pkg.service import run\n\n"
                    "def test_idle():\n    assert idle() == run(-2)\n"
                ),
                "tests/test_added.py": "from pkg.service import run\n\ndef test_new():\n    assert run(0) == 2\n",
            },
            "feature",
        )
        self._git("update-ref", "refs/pull/3/head", head)
        name = RepositoryName.parse("octo/demo")
        pull_request = PullRequest(
            repository=name,
            number=3,
            title="Bump",
            state="closed",
            html_url="https://github.com/octo/demo/pull/3",
            base_ref="main",
            base_sha=base,
            head_sha=head,
            changed_files=4,
        )
        git_dir, merge_base_sha = fetch_pull_request_commits(
            workspace / "cache", pull_request, remote_url=str(self.origin), allow_local_remote=True
        )

        result = evaluate_commits(git_dir, repository_identity(name), pull_request, merge_base_sha)

        self.assertEqual(result.edited_tests, ("tests/test_other.py", "tests/test_service.py"))
        self.assertEqual(result.added_tests, ("tests/test_added.py",))
        self.assertEqual(result.predicted_tests, ("tests/test_service.py",))
        self.assertEqual(result.hits, ("tests/test_service.py",))
        self.assertEqual((result.precision, result.recall), (1.0, 0.5))
        self.assertEqual(result.changed_source_files, 1)


if __name__ == "__main__":
    unittest.main()
