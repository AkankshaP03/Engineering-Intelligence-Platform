"""Method-use test impact: class hierarchy, member reads, and their limits."""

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


REPOSITORY = Repository.create("octo/framework")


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
    return compare_graphs(_graph(base, "a" * 40), _graph({**base, **changes}, "b" * 40))


# Framework shaped like Flask: a public subclass re-exported by the package,
# whose base lives in a private module and inherits from a further base.
FRAMEWORK = {
    "fw/__init__.py": "from fw.app import App as App\n",
    "fw/core/__init__.py": "",
    "fw/core/scaffold.py": "class Scaffold:\n    def route(self, rule):\n        return rule\n",
    "fw/core/base.py": (
        "from fw.core import scaffold\n\n"
        "class BaseApp(scaffold.Scaffold):\n"
        "    def add_rule(self, rule):\n        return rule\n\n"
        "    def __init__(self):\n        self.rules = []\n"
    ),
    "fw/app.py": "from fw.core.base import BaseApp\n\nclass App(BaseApp):\n    pass\n",
}
ADD_RULE_CHANGE = {
    "fw/core/base.py": (
        "from fw.core import scaffold\n\n"
        "class BaseApp(scaffold.Scaffold):\n"
        "    def add_rule(self, rule):\n        return rule.strip()\n\n"
        "    def __init__(self):\n        self.rules = []\n"
    ),
}
FIXTURE_TEST = (
    "import fw\nimport pytest\n\n"
    "@pytest.fixture\ndef app():\n    return fw.App()\n\n"
    "def test_rule(app):\n    assert app.add_rule(' x ') == 'x'\n"
)


def _methods(report):
    return {
        (item.test_path, item.changed_class, item.changed_method, item.reached_class)
        for item in report.method_test_candidates
    }


class MethodImpactTests(unittest.TestCase):
    def test_fixture_method_call_reaches_changed_base_class_method(self):
        report = _report({**FRAMEWORK, "tests/test_rules.py": FIXTURE_TEST}, ADD_RULE_CHANGE)

        self.assertEqual(_methods(report), {("tests/test_rules.py", "BaseApp", "add_rule", "App")})
        item = report.method_test_candidates[0]
        self.assertEqual(item.changed_module_path, "fw/core/base.py")
        self.assertEqual(item.reached_class_path, "fw/app.py")
        self.assertEqual(item.head_member_lines, (9,))

    def test_hierarchy_resolves_module_attribute_bases_two_levels_up(self):
        change = {"fw/core/scaffold.py": "class Scaffold:\n    def route(self, rule):\n        return rule + '/'\n"}
        test = "from fw import App\n\ndef test_route():\n    assert App().route('a') == 'a/'\n"
        report = _report({**FRAMEWORK, "tests/test_route.py": test}, change)

        self.assertEqual(_methods(report), {("tests/test_route.py", "Scaffold", "route", "App")})

    def test_no_evidence_without_class_reach_name_read_or_for_dunders(self):
        tests = {
            # Reads the method name but never reaches the class hierarchy.
            "tests/test_other.py": "def test_x(thing):\n    thing.add_rule('a')\n",
            # Reaches the class but never reads the changed method name.
            "tests/test_unused.py": "import fw\n\ndef test_y():\n    fw.App().rules\n",
        }
        report = _report({**FRAMEWORK, **tests}, ADD_RULE_CHANGE)
        self.assertEqual(_methods(report), set())

        init_change = {
            "fw/core/base.py": FRAMEWORK["fw/core/base.py"].replace("self.rules = []", "self.rules = [1]"),
        }
        dunder_test = "import fw\n\ndef test_z():\n    fw.App().__init__()\n"
        report = _report({**FRAMEWORK, "tests/test_init.py": dunder_test}, init_change)
        self.assertEqual(_methods(report), set())

    def test_method_case_ranks_above_package_export_and_suppresses_gap(self):
        report = _report({**FRAMEWORK, "tests/test_rules.py": FIXTURE_TEST}, ADD_RULE_CHANGE)
        cases = build_review_test_cases(report)

        test_case = next(case for case in cases if case.target == "tests/test_rules.py")
        self.assertEqual(test_case.strongest_signal, "test uses changed method of a class it reaches")
        self.assertIn("via subclass `App`", test_case.evidence[0].detail)
        self.assertFalse(any(case.area == "coverage_gap" for case in cases))

    def test_common_method_name_across_many_tests_becomes_broad_case(self):
        tests = {f"tests/test_{index:02d}.py": FIXTURE_TEST for index in range(BROAD_IMPACT_TEST_FILES + 1)}
        cases = build_review_test_cases(_report({**FRAMEWORK, **tests}, ADD_RULE_CHANGE))

        broad = [case for case in cases if case.area == "broad_impact"]
        self.assertEqual([case.target for case in broad], ["fw/core/base.py::BaseApp.add_rule"])
        self.assertFalse(any(case.area == "test" for case in cases))

    def test_class_cycles_terminate(self):
        files = {
            "fw/__init__.py": "",
            "fw/a.py": "from fw.b import B\n\nclass A(B):\n    def go(self):\n        return 1\n",
            "fw/b.py": "from fw.a import A\n\nclass B(A):\n    pass\n",
            "tests/test_cycle.py": "from fw.b import B\n\ndef test_go():\n    B().go()\n",
        }
        change = {"fw/a.py": files["fw/a.py"].replace("return 1", "return 2")}

        self.assertEqual(_methods(_report(files, change)), {("tests/test_cycle.py", "A", "go", "B")})


if __name__ == "__main__":
    unittest.main()
