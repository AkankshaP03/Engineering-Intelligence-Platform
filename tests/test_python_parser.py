"""Golden-style fixtures for the first, Python-only parser."""

import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.ingestion import snapshot_repository
from engineering_intelligence.parsing import parse_snapshot


class PythonParserTests(unittest.TestCase):
    def test_extracts_direct_name_calls_only_inside_test_functions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test_path = root / "tests" / "test_calls.py"
            test_path.parent.mkdir()
            test_path.write_text(
                "from service import run as execute\n"
                "def test_work():\n"
                "    execute()\n"
                "    def helper():\n"
                "        execute()\n"
                "    helper()\n"
                "def ordinary_function():\n"
                "    execute()\n",
                encoding="utf-8",
            )

            module = parse_snapshot(snapshot_repository(root)).modules[0]

        self.assertEqual(
            [(call.called_name, call.line, call.scope) for call in module.test_calls],
            [("execute", 3, "test_work"), ("helper", 6, "test_work")],
        )
        self.assertEqual(
            [(call.called_name, call.line, call.scope) for call in module.imported_calls],
            [
                ("execute", 3, "test_work"),
                ("execute", 5, "test_work.helper"),
                ("execute", 8, "ordinary_function"),
            ],
        )
        self.assertEqual(
            [call.is_shadowed for call in module.test_calls], [False, True]
        )

    def test_marks_function_arguments_and_assignments_as_shadowing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test_path = root / "tests" / "test_shadowing.py"
            test_path.parent.mkdir()
            test_path.write_text(
                "from service import run\n"
                "def test_argument(run):\n"
                "    run()\n"
                "def test_assignment():\n"
                "    run()\n"
                "    run = lambda: None\n",
                encoding="utf-8",
            )

            modules = parse_snapshot(snapshot_repository(root)).modules

        calls = [call for module in modules for call in module.test_calls]
        self.assertEqual([call.is_shadowed for call in calls], [True, True])

    def test_extracts_modules_nested_symbols_decorators_and_async_functions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "pkg" / "worker.py"
            module_path.parent.mkdir()
            module_path.write_text(
                "import os\n"
                "from ..shared import Client as API\n"
                "\n"
                "@factory\n"
                "class Worker:\n"
                "    @trace\n"
                "    async def run(self):\n"
                "        def local():\n"
                "            return 1\n"
                "        return local()\n",
                encoding="utf-8",
            )

            parsed = parse_snapshot(snapshot_repository(root))

            self.assertEqual(parsed.diagnostics, ())
            self.assertEqual(len(parsed.modules), 1)
            module = parsed.modules[0]
            self.assertEqual(module.path, "pkg/worker.py")
            self.assertEqual(module.module_name, "pkg.worker")
            self.assertEqual((module.start_line, module.end_line), (1, 10))
            self.assertEqual(
                [symbol.qualified_name for symbol in module.symbols],
                ["Worker", "Worker.run", "Worker.run.local"],
            )
            self.assertEqual(
                [(symbol.start_line, symbol.end_line) for symbol in module.symbols],
                [(4, 10), (6, 10), (8, 9)],
            )
            self.assertTrue(module.symbols[1].is_async)
            self.assertFalse(module.symbols[0].is_async)
            self.assertEqual(module.imports[0].names[0].name, "os")
            self.assertEqual(module.imports[1].module, "shared")
            self.assertEqual(module.imports[1].relative_level, 2)
            self.assertEqual(module.imports[1].names[0].alias, "API")

    def test_imports_inside_functions_keep_their_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "loader.py").write_text(
                "def load():\n    import pathlib as pl\n",
                encoding="utf-8",
            )

            module = parse_snapshot(snapshot_repository(root)).modules[0]

            self.assertEqual(module.imports[0].scope, "load")
            self.assertEqual(module.imports[0].names[0].name, "pathlib")
            self.assertEqual(module.imports[0].names[0].alias, "pl")

    def test_syntax_error_is_reported_without_blocking_other_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "good.py").write_text("def works():\n    return True\n", encoding="utf-8")
            (root / "bad.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

            parsed = parse_snapshot(snapshot_repository(root))

            self.assertEqual([module.path for module in parsed.modules], ["good.py"])
            self.assertEqual(len(parsed.diagnostics), 1)
            self.assertEqual(parsed.diagnostics[0].path, "bad.py")
            self.assertEqual(parsed.diagnostics[0].line, 1)
            self.assertNotIn("broken", parsed.diagnostics[0].message)

    def test_ignores_non_python_files_and_results_are_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "pkg"
            package.mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            (root / "README.md").write_text("not Python", encoding="utf-8")

            snapshot = snapshot_repository(root)
            first = parse_snapshot(snapshot)
            second = parse_snapshot(snapshot)

            self.assertEqual(first, second)
            self.assertEqual(len(first.modules), 1)
            self.assertEqual(first.modules[0].module_name, "pkg")
            self.assertEqual(first.modules[0].end_line, 1)
            self.assertEqual(first.modules[0].symbols, ())
            self.assertEqual(first.modules[0].imports, ())


if __name__ == "__main__":
    unittest.main()
