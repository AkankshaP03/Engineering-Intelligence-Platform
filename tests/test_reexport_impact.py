"""Package re-export test impact and the broad-impact review case."""

import unittest

from engineering_intelligence.changeguard.review import (
    BROAD_IMPACT_TEST_FILES,
    build_review_test_cases,
)
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph import build_import_graph, compare_graphs
from engineering_intelligence.ingestion import RepositorySnapshot
from engineering_intelligence.ingestion.snapshot import snapshot_from_contents
from engineering_intelligence.parsing import parse_snapshot


REPOSITORY = Repository.create("octo/demo")


def _graph(files: dict[str, str], sha: str):
    raw = snapshot_from_contents({path: text.encode() for path, text in files.items()})
    snapshot = RepositorySnapshot(
        files=raw.files,
        sha256=raw.sha256,
        total_bytes=raw.total_bytes,
        repository_id=REPOSITORY.id,
        revision_sha=sha,
    )
    revision = Revision(repository_id=REPOSITORY.id, commit_sha=sha)
    return build_import_graph(REPOSITORY, revision, parse_snapshot(snapshot))


def _report(base: dict[str, str], changes: dict[str, str]):
    head = {**base, **changes}
    return compare_graphs(_graph(base, "a" * 40), _graph(head, "b" * 40))


PACKAGE = {
    "pkg/__init__.py": (
        "from pkg._models import Model as Model\n"
        "from pkg._client import *\n"
        "from pkg import sub\n"
    ),
    "pkg/_models.py": "class Model:\n    def value(self):\n        return 1\n",
    "pkg/_client.py": "__all__ = ['Client']\n\nclass Client:\n    pass\n\ndef helper():\n    return 0\n",
    "pkg/sub/__init__.py": "from pkg.sub._deep import deep as renamed\n",
    "pkg/sub/_deep.py": "def deep():\n    return 1\n",
}
MODEL_CHANGE = {"pkg/_models.py": "class Model:\n    def value(self):\n        return 2\n"}


def _pairs(report):
    return {
        (item.test_path, item.exported_name, item.changed_module_path, item.changed_symbol)
        for item in report.reexport_test_candidates
    }


class ReexportImpactTests(unittest.TestCase):
    def test_from_package_import_follows_explicit_reexport(self):
        report = _report(
            {**PACKAGE, "tests/test_a.py": "from pkg import Model\n\ndef test_a():\n    Model()\n"},
            MODEL_CHANGE,
        )

        self.assertEqual(_pairs(report), {("tests/test_a.py", "Model", "pkg/_models.py", "Model")})
        self.assertEqual(report.reexport_test_candidates[0].head_reference_lines, (1,))

    def test_module_attribute_read_follows_star_and_aliased_reexports(self):
        tests = {
            "tests/test_b.py": "import pkg\n\ndef test_b():\n    pkg.Client()\n",
            "tests/test_c.py": "import pkg.sub as s\n\ndef test_c():\n    assert s.renamed() == 1\n",
        }
        report = _report(
            {**PACKAGE, **tests},
            {
                "pkg/_client.py": "__all__ = ['Client']\n\nclass Client:\n    x = 1\n\ndef helper():\n    return 0\n",
                "pkg/sub/_deep.py": "def deep():\n    return 2\n",
            },
        )

        self.assertEqual(
            _pairs(report),
            {
                ("tests/test_b.py", "Client", "pkg/_client.py", "Client"),
                ("tests/test_c.py", "renamed", "pkg/sub/_deep.py", "deep"),
            },
        )
        line = {item.test_path: item.head_reference_lines for item in report.reexport_test_candidates}
        self.assertEqual(line["tests/test_b.py"], (4,))

    def test_unrelated_names_locals_and_direct_imports_are_not_reexport_evidence(self):
        tests = {
            # Uses a name the change did not touch.
            "tests/test_d.py": "import pkg\n\ndef test_d():\n    pkg.Client()\n",
            # ``client`` is a local variable, not the module binding.
            "tests/test_e.py": "def test_e(client):\n    client.Model()\n",
            # Direct import of the declaring module is a symbol-import signal.
            "tests/test_f.py": "from pkg._models import Model\n\ndef test_f():\n    Model()\n",
        }
        report = _report({**PACKAGE, **tests}, MODEL_CHANGE)

        self.assertEqual(_pairs(report), set())
        self.assertIn("tests/test_f.py", {item.test_path for item in report.symbol_test_candidates})

    def test_package_definition_shadows_and_cycles_terminate(self):
        files = {
            "pkg/__init__.py": "from pkg.a import *\n\nclass Model:\n    pass\n",
            "pkg/a.py": "from pkg.b import *\n",
            "pkg/b.py": "from pkg.a import *\nfrom pkg._models import Model\n",
            "pkg/_models.py": "class Model:\n    pass\n",
            "tests/test_g.py": "import pkg\n\ndef test_g():\n    pkg.Model()\n    pkg.Missing()\n",
        }
        report = _report(files, {"pkg/_models.py": "class Model:\n    x = 1\n"})

        self.assertEqual(_pairs(report), set())

    def test_scoped_import_only_matches_reads_in_that_scope(self):
        test = (
            "def test_inner():\n    import pkg\n    pkg.Model()\n\n"
            "def test_outer():\n    pkg.Model()\n"
        )
        report = _report({**PACKAGE, "tests/test_h.py": test}, MODEL_CHANGE)

        self.assertEqual(report.reexport_test_candidates[0].head_reference_lines, (3,))


class BroadImpactCaseTests(unittest.TestCase):
    def test_hub_declaration_collapses_to_one_case_and_keeps_other_signals(self):
        count = BROAD_IMPACT_TEST_FILES + 1
        tests = {
            f"tests/test_{index:02d}.py": "import pkg\n\ndef test_x():\n    pkg.Model()\n"
            for index in range(count)
        }
        tests["tests/test_direct.py"] = "from pkg._models import Model\n\ndef test_d():\n    Model()\n"
        report = _report({**PACKAGE, **tests}, MODEL_CHANGE)

        cases = build_review_test_cases(report)
        broad = [case for case in cases if case.area == "broad_impact"]
        test_targets = [case.target for case in cases if case.area == "test"]

        self.assertEqual(len(broad), 1)
        self.assertEqual(broad[0].target, "pkg/_models.py::Model")
        self.assertIn(f"{count} test files", broad[0].suggested_check)
        self.assertEqual(test_targets, ["tests/test_direct.py"])
        self.assertFalse(any(case.area == "coverage_gap" for case in cases))

    def test_below_threshold_produces_per_file_cases(self):
        tests = {
            f"tests/test_{index:02d}.py": "import pkg\n\ndef test_x():\n    pkg.Model()\n"
            for index in range(BROAD_IMPACT_TEST_FILES)
        }
        cases = build_review_test_cases(_report({**PACKAGE, **tests}, MODEL_CHANGE))

        self.assertEqual(sum(case.area == "test" for case in cases), BROAD_IMPACT_TEST_FILES)
        self.assertFalse(any(case.area == "broad_impact" for case in cases))


if __name__ == "__main__":
    unittest.main()
