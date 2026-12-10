"""Extract Python module, symbol, import, and source-range facts with ``ast``."""

import ast
import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.ingestion.snapshot import RepositorySnapshot


@dataclass(frozen=True)
class ParsedSymbol:
    """A class or function declaration with a qualified name and line range."""

    kind: Literal["class", "function"]
    name: str
    qualified_name: str
    start_line: int
    end_line: int
    is_async: bool = False
    ast_sha256: str = ""


@dataclass(frozen=True)
class ImportedName:
    """One imported name and its optional alias."""

    name: str
    alias: str | None


@dataclass(frozen=True)
class ImportReference:
    """An import statement, including its relative level and lexical scope."""

    module: str | None
    names: tuple[ImportedName, ...]
    relative_level: int
    line: int
    scope: str | None


@dataclass(frozen=True)
class CallReference:
    """A direct name call with its enclosing function scope."""

    called_name: str
    line: int
    scope: str
    is_shadowed: bool = False


@dataclass(frozen=True)
class ParseDiagnostic:
    """A syntax/encoding failure for one file; no source text is retained."""

    path: str
    line: int | None
    column: int | None
    message: str


@dataclass(frozen=True)
class ParsedModule:
    """Structural facts extracted from one Python source file."""

    path: str
    module_name: str
    start_line: int
    end_line: int
    symbols: tuple[ParsedSymbol, ...]
    imports: tuple[ImportReference, ...]
    source_sha256: str
    test_calls: tuple[CallReference, ...] = ()
    imported_calls: tuple[CallReference, ...] = ()


@dataclass(frozen=True)
class ParsedSnapshot:
    """Successful module parses and independent per-file diagnostics."""

    modules: tuple[ParsedModule, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    snapshot_sha256: str
    repository_id: UUID | None
    revision_sha: str | None


def _is_test_module(path: str) -> bool:
    source_path = PurePosixPath(path)
    if source_path.suffix.lower() != ".py":
        return False
    return (
        any(part.lower() in {"test", "tests"} for part in source_path.parts[:-1])
        or source_path.name.startswith("test_")
        or source_path.name.endswith("_test.py")
    )


def _module_name(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _start_line(node: ast.AST) -> int:
    line = getattr(node, "lineno", 1)
    decorators = getattr(node, "decorator_list", ())
    if decorators:
        line = min(line, *(decorator.lineno for decorator in decorators))
    return line


def _end_line(node: ast.AST) -> int:
    return getattr(node, "end_lineno", None) or getattr(node, "lineno", 1)


class _PythonFactsVisitor(ast.NodeVisitor):
    def __init__(self, *, collect_test_calls: bool) -> None:
        self.symbols: list[ParsedSymbol] = []
        self.imports: list[ImportReference] = []
        self.test_calls: list[CallReference] = []
        self.name_calls: list[CallReference] = []
        self.collect_test_calls = collect_test_calls
        self.scope: list[str] = []

    def _qualified_name(self, name: str) -> str:
        return ".".join((*self.scope, name))

    def _add_symbol(
        self,
        node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        *,
        kind: Literal["class", "function"],
        is_async: bool = False,
    ) -> None:
        self.symbols.append(
            ParsedSymbol(
                kind=kind,
                name=node.name,
                qualified_name=self._qualified_name(node.name),
                start_line=_start_line(node),
                end_line=_end_line(node),
                is_async=is_async,
                ast_sha256=hashlib.sha256(
                    ast.dump(node, include_attributes=False).encode("utf-8")
                ).hexdigest(),
            )
        )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add_symbol(node, kind="class")
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._add_symbol(node, kind="function")
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._add_symbol(node, kind="function", is_async=True)
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.append(
            ImportReference(
                module=None,
                names=tuple(ImportedName(item.name, item.asname) for item in node.names),
                relative_level=0,
                line=node.lineno,
                scope=".".join(self.scope) or None,
            )
        )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(
            ImportReference(
                module=node.module,
                names=tuple(ImportedName(item.name, item.asname) for item in node.names),
                relative_level=node.level,
                line=node.lineno,
                scope=".".join(self.scope) or None,
            )
        )

    def visit_Call(self, node: ast.Call) -> None:
        if self.scope and isinstance(node.func, ast.Name):
            reference = CallReference(
                called_name=node.func.id,
                line=node.lineno,
                scope=".".join(self.scope),
            )
            self.name_calls.append(reference)
            if self.collect_test_calls and self.scope[-1].startswith("test"):
                self.test_calls.append(reference)
        self.generic_visit(node)


class _FunctionBindingsVisitor(ast.NodeVisitor):
    """Collect conservative local bindings per function scope."""

    def __init__(self) -> None:
        self.scope_parts: list[str] = []
        self.function_scopes: list[str] = []
        self.bindings: dict[str, set[str]] = {}

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if self.function_scopes:
            self.bindings[self.function_scopes[-1]].add(node.name)
        self.scope_parts.append(node.name)
        previous_functions = self.function_scopes
        self.function_scopes = []
        self.generic_visit(node)
        self.function_scopes = previous_functions
        self.scope_parts.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self.function_scopes:
            self.bindings[self.function_scopes[-1]].add(node.name)
        self.scope_parts.append(node.name)
        scope = ".".join(self.scope_parts)
        self.function_scopes.append(scope)
        local_names = self.bindings.setdefault(scope, set())
        arguments = node.args
        local_names.update(
            argument.arg
            for argument in (
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
            )
        )
        if arguments.vararg is not None:
            local_names.add(arguments.vararg.arg)
        if arguments.kwarg is not None:
            local_names.add(arguments.kwarg.arg)
        for statement in node.body:
            self.visit(statement)
        self.function_scopes.pop()
        self.scope_parts.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Name(self, node: ast.Name) -> None:
        if self.function_scopes and isinstance(node.ctx, ast.Store):
            self.bindings[self.function_scopes[-1]].add(node.id)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        # Lambda parameters and bodies have their own lexical scope. The call
        # matcher does not resolve that scope, so do not fold it into a parent.
        return


def _parse_module(path: str, content: bytes) -> tuple[ParsedModule | None, ParseDiagnostic | None]:
    try:
        tree = ast.parse(content, filename=path, mode="exec", type_comments=True)
    except SyntaxError as error:
        return None, ParseDiagnostic(
            path=path,
            line=error.lineno,
            column=error.offset,
            message=error.msg,
        )
    except UnicodeError:
        return None, ParseDiagnostic(
            path=path,
            line=None,
            column=None,
            message="source encoding could not be decoded",
        )

    visitor = _PythonFactsVisitor(collect_test_calls=_is_test_module(path))
    visitor.visit(tree)
    binding_visitor = _FunctionBindingsVisitor()
    binding_visitor.visit(tree)

    def annotate_shadowing(call: CallReference) -> CallReference:
        return CallReference(
            called_name=call.called_name,
            line=call.line,
            scope=call.scope,
            is_shadowed=call.called_name
            in binding_visitor.bindings.get(call.scope, set()),
        )

    visitor.symbols.sort(key=lambda item: (item.start_line, item.end_line, item.qualified_name))
    visitor.imports.sort(key=lambda item: (item.line, item.scope or ""))
    test_calls = tuple(
        annotate_shadowing(call)
        for call in sorted(
            visitor.test_calls,
            key=lambda item: (item.line, item.scope, item.called_name),
        )
    )
    imported_bindings = {
        (item.alias or item.name, import_ref.scope)
        for import_ref in visitor.imports
        for item in import_ref.names
    }
    imported_calls = tuple(
        annotate_shadowing(call)
        for call in sorted(
            (
                call
                for call in visitor.name_calls
                if (call.called_name, None) in imported_bindings
                or (call.called_name, call.scope) in imported_bindings
            ),
            key=lambda item: (item.line, item.scope, item.called_name),
        )
    )
    line_count = max(1, len(content.splitlines()))
    return (
        ParsedModule(
            path=path,
            module_name=_module_name(path),
            start_line=1,
            end_line=line_count,
            symbols=tuple(visitor.symbols),
            imports=tuple(visitor.imports),
            source_sha256=hashlib.sha256(content).hexdigest(),
            test_calls=test_calls,
            imported_calls=imported_calls,
        ),
        None,
    )


def parse_snapshot(snapshot: RepositorySnapshot) -> ParsedSnapshot:
    """Parse Python files in ``snapshot`` while isolating per-file failures."""
    modules: list[ParsedModule] = []
    diagnostics: list[ParseDiagnostic] = []

    for file in snapshot.files:
        if PurePosixPath(file.path).suffix.lower() not in {".py", ".pyi"}:
            continue
        module, diagnostic = _parse_module(file.path, file.content)
        if diagnostic is not None:
            diagnostics.append(diagnostic)
        elif module is not None:
            modules.append(module)

    modules.sort(key=lambda item: item.path)
    diagnostics.sort(key=lambda item: (item.path, item.line or 0, item.column or 0))
    return ParsedSnapshot(
        modules=tuple(modules),
        diagnostics=tuple(diagnostics),
        snapshot_sha256=snapshot.sha256,
        repository_id=snapshot.repository_id,
        revision_sha=snapshot.revision_sha,
    )
