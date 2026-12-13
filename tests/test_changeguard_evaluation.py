"""Reproducible labeled fixture for static test-impact candidates."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.evaluation import (
    evaluate_candidates,
    evaluate_test_impact,
)
from engineering_intelligence.graph import build_import_graph, compare_graphs
from engineering_intelligence.graph.imports import CodeGraph
from engineering_intelligence.ingestion import snapshot_git_revision
from engineering_intelligence.parsing import parse_snapshot


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "changeguard_test_impact.json"
API_DOCS_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "changeguard_api_docs.json"
PR_IMPACTS_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "changeguard_pr_impacts.json"
CALL_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "changeguard_test_calls.json"
EDGE_CASE_FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "changeguard_test_impact_edge_cases.json"
)


@unittest.skipUnless(shutil.which("git"), "Git is required for ChangeGuard fixture")
class ChangeGuardEvaluationTests(unittest.TestCase):
    @staticmethod
    def _git(root: Path, *arguments: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip()

    @staticmethod
    def _write_files(root: Path, files: dict[str, str]) -> None:
        for relative_path, content in files.items():
            target = root / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    def _build_graph(self, root: Path, repository: Repository) -> CodeGraph:
        revision = Revision(repository.id, self._git(root, "rev-parse", "HEAD"))
        snapshot = snapshot_git_revision(root, repository, revision)
        return build_import_graph(repository, revision, parse_snapshot(snapshot))

    def test_labeled_fixture_measures_direct_test_import_candidates(self):
        fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP evaluation")
            self._git(root, "config", "user.email", "eip-eval@example.invalid")
            self._write_files(root, fixture["base_files"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base fixture")
            repository = Repository.create("changeguard-test-impact-eval", repository_id=uuid4())
            base = self._build_graph(root, repository)

            self._write_files(root, fixture["head_changes"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "change payment logic")
            head = self._build_graph(root, repository)
            report = compare_graphs(base, head)

        candidate_paths = {item.test_path for item in report.test_candidates}
        symbol_candidate_paths = {
            item.test_path for item in report.symbol_test_candidates
        }
        metrics = evaluate_test_impact(
            candidate_paths,
            fixture["relevant_test_paths"],
        )

        self.assertEqual(candidate_paths, {"tests/test_checkout.py", "tests/test_receipt.py"})
        self.assertEqual(metrics.true_positives, 1)
        self.assertEqual(metrics.false_positives, 1)
        self.assertEqual(metrics.false_negatives, 1)
        self.assertEqual(metrics.precision, 0.5)
        self.assertEqual(metrics.recall, 0.5)
        self.assertEqual(metrics.f1, 0.5)

        symbol_metrics = evaluate_test_impact(
            symbol_candidate_paths,
            fixture["relevant_test_paths"],
        )
        self.assertEqual(symbol_candidate_paths, {"tests/test_checkout.py"})
        self.assertEqual(symbol_metrics.true_positives, 1)
        self.assertEqual(symbol_metrics.false_positives, 0)
        self.assertEqual(symbol_metrics.false_negatives, 1)
        self.assertEqual(symbol_metrics.precision, 1.0)
        self.assertEqual(symbol_metrics.recall, 0.5)
        self.assertEqual(symbol_metrics.f1, 2 / 3)

    def _report_for_case(self, fixture: dict) -> object:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP evaluation")
            self._git(root, "config", "user.email", "eip-eval@example.invalid")
            self._write_files(root, fixture["base_files"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base fixture")
            repository = Repository.create(
                f"changeguard-{fixture['name']}", repository_id=uuid4()
            )
            base = self._build_graph(root, repository)
            self._write_files(root, fixture["head_changes"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "change API handler")
            head = self._build_graph(root, repository)
            return compare_graphs(base, head)

    def test_labeled_fixture_measures_api_and_documentation_impact(self):
        fixture = json.loads(API_DOCS_FIXTURE_PATH.read_text(encoding="utf-8"))
        report = self._report_for_case(fixture)
        api_paths = {f"{item.method} {item.route_path}" for item in report.api_candidates}
        docs_paths = {item.documentation_path for item in report.documentation_candidates}
        api_metrics = evaluate_test_impact(api_paths, fixture["relevant_api_routes"])
        docs_metrics = evaluate_test_impact(
            docs_paths, fixture["relevant_documentation_paths"]
        )

        self.assertEqual(api_paths, set(fixture["expected_api_candidates"]))
        self.assertEqual(docs_paths, set(fixture["expected_documentation_candidates"]))
        self.assertEqual(
            (api_metrics.true_positives, api_metrics.false_positives, api_metrics.false_negatives),
            (1, 0, 0),
        )
        self.assertEqual((api_metrics.precision, api_metrics.recall), (1.0, 1.0))
        self.assertEqual(
            (docs_metrics.true_positives, docs_metrics.false_positives, docs_metrics.false_negatives),
            (1, 0, 0),
        )
        self.assertEqual((docs_metrics.precision, docs_metrics.recall), (1.0, 1.0))

    def test_multiscenario_pr_fixture_measures_api_and_documentation_signals(self):
        fixture = json.loads(PR_IMPACTS_FIXTURE_PATH.read_text(encoding="utf-8"))
        aggregate = {
            "api": {"candidates": set(), "labels": set()},
            "documentation": {"candidates": set(), "labels": set()},
        }
        for case in fixture["cases"]:
            with self.subTest(case=case["name"]):
                report = self._report_for_case(case)
                api_candidates = {
                    f"{item.method} {item.route_path}" for item in report.api_candidates
                }
                docs_candidates = {
                    item.documentation_path
                    for item in report.documentation_candidates
                }
                self.assertEqual(api_candidates, set(case["expected_api_candidates"]))
                self.assertEqual(
                    docs_candidates, set(case["expected_documentation_candidates"])
                )
                for name, candidates, labels in (
                    ("api", api_candidates, case["relevant_api_routes"]),
                    (
                        "documentation",
                        docs_candidates,
                        case["relevant_documentation_paths"],
                    ),
                ):
                    aggregate[name]["candidates"].update(
                        f"{case['name']}::{candidate}" for candidate in candidates
                    )
                    aggregate[name]["labels"].update(
                        f"{case['name']}::{label}" for label in labels
                    )

        for name, values in aggregate.items():
            with self.subTest(signal=name):
                metrics = evaluate_candidates(
                    values["candidates"], values["labels"]
                )
                self.assertEqual(
                    (metrics.true_positives, metrics.false_positives, metrics.false_negatives),
                    (3, 0, 0),
                )
                self.assertEqual(
                    (metrics.precision, metrics.recall, metrics.f1), (1.0, 1.0, 1.0)
                )

    def test_test_call_evidence_filters_imports_without_direct_calls(self):
        fixture = json.loads(CALL_FIXTURE_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._git(root, "init", "--quiet")
            self._git(root, "config", "user.name", "EIP evaluation")
            self._git(root, "config", "user.email", "eip-eval@example.invalid")
            self._write_files(root, fixture["base_files"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "base fixture")
            repository = Repository.create("changeguard-test-call-eval", repository_id=uuid4())
            base = self._build_graph(root, repository)

            self._write_files(root, fixture["head_changes"])
            self._git(root, "add", "--all")
            self._git(root, "commit", "--quiet", "-m", "change payment logic")
            head = self._build_graph(root, repository)
            report = compare_graphs(base, head)

        labels = fixture["relevant_test_paths"]
        module_metrics = evaluate_test_impact(
            (candidate.test_path for candidate in report.test_candidates), labels
        )
        symbol_metrics = evaluate_test_impact(
            (candidate.test_path for candidate in report.symbol_test_candidates), labels
        )
        call_metrics = evaluate_test_impact(
            (candidate.test_path for candidate in report.test_call_candidates), labels
        )
        path_metrics = evaluate_test_impact(
            (candidate.test_path for candidate in report.test_call_path_candidates),
            labels,
        )
        combined_call_metrics = evaluate_test_impact(
            {
                candidate.test_path for candidate in report.test_call_candidates
            }
            | {
                candidate.test_path for candidate in report.test_call_path_candidates
            },
            labels,
        )

        self.assertEqual(module_metrics.false_positives, 2)
        self.assertEqual(symbol_metrics.false_positives, 1)
        self.assertEqual(call_metrics.true_positives, 1)
        self.assertEqual(call_metrics.false_positives, 0)
        self.assertEqual(call_metrics.false_negatives, 1)
        self.assertEqual(call_metrics.precision, 1.0)
        self.assertEqual(call_metrics.recall, 0.5)
        self.assertEqual(call_metrics.f1, 2 / 3)
        self.assertEqual(path_metrics.true_positives, 1)
        self.assertEqual(path_metrics.false_positives, 0)
        self.assertEqual(path_metrics.false_negatives, 1)
        self.assertEqual(path_metrics.precision, 1.0)
        self.assertEqual(path_metrics.recall, 0.5)
        self.assertEqual(path_metrics.f1, 2 / 3)
        self.assertEqual(combined_call_metrics.precision, 1.0)
        self.assertEqual(combined_call_metrics.recall, 1.0)
        self.assertEqual(combined_call_metrics.f1, 1.0)
        self.assertEqual(
            {
                candidate.test_path
                for candidate in report.test_call_candidates
            },
            {"tests/test_checkout.py"},
        )
        self.assertEqual(
            {
                candidate.test_path
                for candidate in report.test_call_path_candidates
            },
            {"tests/test_billing.py"},
        )

    def test_multiscenario_corpus_measures_alias_shadow_and_path_depth(self):
        baseline = json.loads(CALL_FIXTURE_PATH.read_text(encoding="utf-8"))
        edge_cases = json.loads(EDGE_CASE_FIXTURE_PATH.read_text(encoding="utf-8"))
        fixtures = [
            {"name": "direct_and_one_hop", **baseline},
            *edge_cases["cases"],
        ]
        signal_totals = {
            signal: {"tp": 0, "fp": 0, "fn": 0}
            for signal in ("module", "symbol", "direct_call", "one_hop", "two_hop", "combined")
        }
        stage17_totals = {
            signal: {"tp": 0, "fp": 0, "fn": 0}
            for signal in ("module", "symbol", "direct_call", "one_hop", "combined")
        }

        for fixture in fixtures:
            with self.subTest(case=fixture["name"]), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self._git(root, "init", "--quiet")
                self._git(root, "config", "user.name", "EIP evaluation")
                self._git(root, "config", "user.email", "eip-eval@example.invalid")
                self._write_files(root, fixture["base_files"])
                self._git(root, "add", "--all")
                self._git(root, "commit", "--quiet", "-m", "base fixture")
                repository = Repository.create(
                    f"changeguard-{fixture['name']}", repository_id=uuid4()
                )
                base = self._build_graph(root, repository)

                self._write_files(root, fixture["head_changes"])
                self._git(root, "add", "--all")
                self._git(root, "commit", "--quiet", "-m", "change target")
                head = self._build_graph(root, repository)
                report = compare_graphs(base, head)

            candidates = {
                "module": {item.test_path for item in report.test_candidates},
                "symbol": {
                    item.test_path for item in report.symbol_test_candidates
                },
                "direct_call": {
                    item.test_path for item in report.test_call_candidates
                },
                "one_hop": {
                    item.test_path for item in report.test_call_path_candidates
                },
                "two_hop": {
                    item.test_path for item in report.test_call_two_hop_candidates
                },
            }
            candidates["combined"] = (
                candidates["direct_call"] | candidates["one_hop"] | candidates["two_hop"]
            )
            expected = {
                signal: set(paths)
                for signal, paths in fixture["expected_candidate_paths"].items()
            }
            self.assertEqual(candidates, expected)

            for signal, paths in candidates.items():
                metrics = evaluate_test_impact(
                    paths,
                    fixture["relevant_test_paths"],
                )
                signal_totals[signal]["tp"] += metrics.true_positives
                signal_totals[signal]["fp"] += metrics.false_positives
                signal_totals[signal]["fn"] += metrics.false_negatives

            stage17_paths = fixture.get(
                "stage17_baseline_candidate_paths",
                fixture["expected_candidate_paths"],
            )
            for signal, paths in stage17_paths.items():
                if signal not in stage17_totals:
                    continue
                metrics = evaluate_test_impact(
                    paths,
                    fixture["relevant_test_paths"],
                )
                stage17_totals[signal]["tp"] += metrics.true_positives
                stage17_totals[signal]["fp"] += metrics.false_positives
                stage17_totals[signal]["fn"] += metrics.false_negatives

        expected_totals = {
            "module": (2, 3, 2),
            "symbol": (2, 2, 2),
            "direct_call": (2, 0, 2),
            "one_hop": (1, 0, 3),
            "two_hop": (1, 0, 3),
            "combined": (4, 0, 0),
        }
        expected_metrics = {
            "module": (0.4, 0.5, 4 / 9),
            "symbol": (0.5, 0.5, 0.5),
            "direct_call": (1.0, 0.5, 2 / 3),
            "one_hop": (1.0, 0.25, 0.4),
            "two_hop": (1.0, 0.25, 0.4),
            "combined": (1.0, 1.0, 1.0),
        }
        for signal, totals in signal_totals.items():
            with self.subTest(signal=signal):
                self.assertEqual(
                    (totals["tp"], totals["fp"], totals["fn"]),
                    expected_totals[signal],
                )
                precision = totals["tp"] / (totals["tp"] + totals["fp"])
                recall = totals["tp"] / (totals["tp"] + totals["fn"])
                f1 = 2 * precision * recall / (precision + recall)
                for actual, expected_metric in zip(
                    (precision, recall, f1), expected_metrics[signal]
                ):
                    self.assertAlmostEqual(actual, expected_metric)

        self.assertEqual(
            {
                signal: (totals["tp"], totals["fp"], totals["fn"])
                for signal, totals in stage17_totals.items()
            },
            {
                "module": (2, 3, 2),
                "symbol": (2, 2, 2),
                "direct_call": (2, 1, 2),
                "one_hop": (1, 0, 3),
                "combined": (3, 1, 1),
            },
        )


if __name__ == "__main__":
    unittest.main()
